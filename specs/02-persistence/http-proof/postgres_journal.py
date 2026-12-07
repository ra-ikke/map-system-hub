"""Test-only PostgreSQL journal using the disposable cluster's psql runner."""

import json


SCHEMA = """
CREATE TABLE http_step (
    session_id bigint NOT NULL,
    stage text NOT NULL,
    name text NOT NULL CHECK (name IN ('publish', 'publish_2', 'close', 'auto_next')),
    receipt text,
    PRIMARY KEY (session_id, stage, name),
    FOREIGN KEY (session_id, stage) REFERENCES publication(session_id, stage)
);
"""


def literal(value):
    # The proof's psql runner accepts SQL only. Hex encoding keeps data out of SQL syntax.
    return f"convert_from(decode('{value.encode('utf-8').hex()}','hex'),'UTF8')"


class PostgresJournal:
    def __init__(self, query, *, guild_id, category, session_no, thread_id, stage):
        if any(type(value) is not int or value <= 0 for value in (guild_id, session_no, thread_id)):
            raise ValueError("Session identity must use positive integers")
        if stage not in {"direct", "votecrew_queue", "votecrew_final"}:
            raise ValueError("Unsupported publication stage")
        self.query = query
        session = query(f"""
            SELECT id FROM managed_session
            WHERE guild_id = {guild_id} AND category = {literal(category)}
              AND session_no = {session_no} AND thread_id = {thread_id};
        """)
        if not session:
            raise LookupError("No managed session matches the observed thread")
        self.session_id = int(session)
        self.stage = stage
        self.key = f"session:{self.session_id}:{stage}"

    def _require_key(self, key):
        if key != self.key:
            raise ValueError("Publication key must come from the managed session")

    def begin_http(self, digest):
        return self.query(f"""
            SELECT outcome FROM claim_publication({self.session_id}, {literal(self.stage)}, {literal(digest)});
        """)

    def register(self, key, digest):
        self._require_key(key)
        outcome = self.begin_http(digest)
        if outcome == "replay":
            raise ValueError("Completed publication requires aggregate response replay")
        return outcome in {"claimed", "reconcile"}

    def lookup_http(self, digest):
        raw = self.query(f"""
            SELECT json_build_object('digest', intent_digest, 'status', status, 'result', result)
            FROM publication WHERE session_id = {self.session_id} AND stage = {literal(self.stage)};
        """)
        if not raw:
            return None
        row = json.loads(raw)
        if row["digest"] != digest:
            return "conflict"
        if row["status"] == "completed":
            return row["result"]
        return None

    def finish_http(self, digest, result, *, auto_next, multipart=False):
        steps = ["publish", "close"]
        if auto_next:
            steps.append("auto_next")
        if multipart:
            steps.append("publish_2")
        required = ", ".join(literal(step) for step in steps)
        count = len(steps)
        saved = literal(json.dumps(result))
        parent = f"session_id = {self.session_id} AND stage = {literal(self.stage)}"
        self.query(f"""
            WITH verified AS (
                SELECT count(*) AS step_count,
                       max((receipt::jsonb ->> 'id')::bigint) FILTER (WHERE name = 'publish') AS message_id
                FROM http_step WHERE {parent} AND name IN ({required}) AND receipt IS NOT NULL
            )
            UPDATE publication
            SET status = 'completed', message_id = verified.message_id, result = {saved}::jsonb
            FROM verified
            WHERE {parent} AND intent_digest = {literal(digest)} AND status IN ('claimed', 'ambiguous')
              AND verified.step_count = {count} AND verified.message_id > 0;
        """)
        return self.lookup_http(digest)

    def claim(self, key, name):
        self._require_key(key)
        parent = f"session_id = {self.session_id} AND stage = {literal(self.stage)}"
        where = f"{parent} AND name = {literal(name)}"
        # Separate statements give the SELECT a fresh READ COMMITTED snapshot after
        # waiting on an in-flight INSERT. The psql call commits before returning.
        rows = self.query(f"""
            WITH inserted AS (
                INSERT INTO http_step (session_id, stage, name)
                SELECT session_id, stage, {literal(name)}
                FROM publication WHERE {parent} AND status <> 'completed' FOR SHARE
                ON CONFLICT DO NOTHING RETURNING 1
            ) SELECT EXISTS (SELECT FROM inserted);
            SELECT COALESCE(encode(convert_to(receipt, 'UTF8'), 'hex'), '-') FROM http_step WHERE {where};
        """).splitlines()
        if len(rows) != 2:
            raise LookupError("No active publication exists for step claim")
        claimed, receipt = rows
        return claimed == "t", None if receipt == "-" else bytes.fromhex(receipt).decode()

    def confirm(self, key, name, verified):
        self._require_key(key)
        where = (f"session_id = {self.session_id} AND stage = {literal(self.stage)} "
                 f"AND name = {literal(name)}")
        receipt = self.query(f"""
            UPDATE http_step SET receipt = {literal(verified)} WHERE {where} AND receipt IS NULL;
            SELECT encode(convert_to(receipt, 'UTF8'), 'hex') FROM http_step WHERE {where};
        """)
        return bytes.fromhex(receipt).decode()
