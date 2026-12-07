"""Opt-in session read and transactionally linked projection for the PostgreSQL proof."""

import asyncio
import hmac
import json

from aiohttp import web

from postgres_journal import literal


SNAPSHOT_SCHEMA = """
CREATE TABLE http_session_projection (
    guild_id bigint NOT NULL,
    category text NOT NULL,
    session_no integer NOT NULL,
    collected_at text NOT NULL,
    limit_per_user integer NOT NULL,
    maps jsonb NOT NULL CHECK (jsonb_typeof(maps) = 'array'),
    PRIMARY KEY (guild_id, category, session_no),
    FOREIGN KEY (guild_id, category, session_no)
        REFERENCES managed_session(guild_id, category, session_no)
);
CREATE TABLE http_active_session (
    guild_id bigint NOT NULL,
    category text NOT NULL,
    session_no integer NOT NULL,
    is_open boolean NOT NULL DEFAULT true,
    observation bigint NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, category),
    FOREIGN KEY (guild_id, category, session_no)
        REFERENCES http_session_projection(guild_id, category, session_no)
);
"""


class PostgresSnapshot:
    def __init__(self, query, guild_id):
        if type(guild_id) is not int or guild_id <= 0:
            raise ValueError("Guild identity must be a positive integer")
        self.query = query
        self.guild_id = guild_id

    def activate(self, category, session_no, *, collected_at, limit_per_user, maps):
        self.query(self.activation_sql(category, session_no, collected_at=collected_at,
                                       limit_per_user=limit_per_user, maps=maps))

    def activation_sql(self, category, session_no, *, collected_at, limit_per_user, maps):
        if (type(session_no) is not int or not 0 < session_no < 2**31
                or type(limit_per_user) is not int or not 0 <= limit_per_user < 2**31):
            raise ValueError("Invalid projection metadata")
        identity = f"{self.guild_id}, {literal(category)}, {session_no}"
        return f"""
            INSERT INTO http_session_projection
                (guild_id, category, session_no, collected_at, limit_per_user, maps)
            VALUES ({identity}, {literal(collected_at)}, {limit_per_user}, {literal(json.dumps(maps))}::jsonb)
            ON CONFLICT DO NOTHING;
            INSERT INTO http_active_session (guild_id, category, session_no)
            VALUES ({identity}) ON CONFLICT (guild_id, category)
            DO UPDATE SET session_no = EXCLUDED.session_no
            WHERE http_active_session.session_no < EXCLUDED.session_no;
        """

    def read(self, category):
        result = self.query(f"""
            SELECT json_build_object(
                'category', session.category, 'threadId', session.thread_id,
                'sessionNo', session.session_no, 'collectedAt', projection.collected_at,
                'limitPerUser', projection.limit_per_user, 'maps', projection.maps
            )
            FROM http_active_session active
            JOIN http_session_projection projection USING (guild_id, category, session_no)
            JOIN managed_session session USING (guild_id, category, session_no)
            WHERE active.guild_id = {self.guild_id} AND active.category = {literal(category)} AND active.is_open;
        """)
        return json.loads(result) if result else None


class SessionSnapshot:
    def __init__(self, *, service_token, normalize_category, read):
        if not service_token:
            raise ValueError("Snapshot proof requires a service token")
        self.authorization = f"Bearer {service_token}".encode()
        self.normalize_category = normalize_category
        self.read = read

    async def __call__(self, request):
        raw = request.match_info.get("category") or request.query.get("categoryType") or request.query.get("category") or ""
        category = self.normalize_category(raw)
        if not category:
            return web.json_response({"error": "missing_category",
                                      "hint": "Use ?categoryType=p4 or /session/P4"}, status=400)
        supplied = (request.headers.get("Authorization") or "").strip().encode()
        if not hmac.compare_digest(supplied, self.authorization):
            return web.json_response({"error": "unauthorized"}, status=401)
        snapshot = await asyncio.to_thread(self.read, category)
        if snapshot is None:
            return web.json_response({"error": "no_active_session", "category": category}, status=404)
        return web.json_response(snapshot)
