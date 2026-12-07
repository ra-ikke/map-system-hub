"""Disposable PostgreSQL ingestion using the read-only legacy Discord collector."""

import asyncio
from dataclasses import dataclass
import json

from postgres_journal import literal


INGESTION_SCHEMA = """
CREATE SEQUENCE http_session_observation;

CREATE FUNCTION apply_session_observation(
    p_guild bigint, p_category text, p_session integer, p_channel bigint,
    p_thread bigint, p_panel bigint, p_locked boolean, p_archived boolean,
    p_open boolean, p_observation bigint, p_collected text, p_limit integer, p_maps jsonb
) RETURNS boolean LANGUAGE plpgsql AS $$
DECLARE
    previous http_active_session%ROWTYPE;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(p_guild::text || ':' || p_category, 0));
    SELECT * INTO previous FROM http_active_session
        WHERE guild_id = p_guild AND category = p_category;
    IF FOUND AND (p_observation <= previous.observation OR p_session < previous.session_no
        OR (p_session = previous.session_no AND NOT previous.is_open AND p_open)) THEN
        RETURN false;
    END IF;

    INSERT INTO managed_session
        (guild_id, category, session_no, channel_id, thread_id, panel_message_id, locked, archived)
    VALUES (p_guild, p_category, p_session, p_channel, p_thread, p_panel, p_locked, p_archived)
    ON CONFLICT (guild_id, category, session_no) DO UPDATE
        SET locked = EXCLUDED.locked, archived = EXCLUDED.archived
        WHERE (managed_session.channel_id, managed_session.thread_id, managed_session.panel_message_id)
            = (EXCLUDED.channel_id, EXCLUDED.thread_id, EXCLUDED.panel_message_id);
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Conflicting Discord resource IDs for this managed session';
    END IF;

    INSERT INTO http_session_projection (guild_id, category, session_no, collected_at, limit_per_user, maps)
    VALUES (p_guild, p_category, p_session, p_collected, p_limit, p_maps)
    ON CONFLICT (guild_id, category, session_no) DO UPDATE
        SET collected_at = EXCLUDED.collected_at,
            limit_per_user = EXCLUDED.limit_per_user, maps = EXCLUDED.maps
        WHERE (http_session_projection.limit_per_user, http_session_projection.maps)
           IS DISTINCT FROM (EXCLUDED.limit_per_user, EXCLUDED.maps);

    INSERT INTO http_active_session (guild_id, category, session_no, is_open, observation)
    VALUES (p_guild, p_category, p_session, p_open, p_observation)
    ON CONFLICT (guild_id, category) DO UPDATE SET session_no = EXCLUDED.session_no,
        is_open = EXCLUDED.is_open, observation = EXCLUDED.observation;
    RETURN true;
END;
$$;
"""


@dataclass(frozen=True)
class ThreadBinding:
    guild: int
    channel: int
    thread: int
    panel: int
    bot_user: int
    category: str

    def __post_init__(self):
        ids = self.guild, self.channel, self.thread, self.panel, self.bot_user
        if any(type(value) is not int or not 0 < value < 2**63 for value in ids):
            raise ValueError("A managed thread requires valid positive Discord IDs")


class CapturedThread:
    def __init__(self, thread, messages):
        self.id = thread.id
        self.guild = thread.guild
        self.parent_id = thread.parent_id
        self.locked = thread.locked
        self.archived = thread.archived
        self.messages = tuple(sorted(messages, key=lambda message: message.id))

    async def history(self, *, limit, oldest_first):
        source = self.messages if oldest_first else tuple(reversed(self.messages))
        for message in source[:limit]:
            yield message


class DiscordIngestion:
    def __init__(self, query, collector, binding, *, history_limit=5000):
        if not 0 < history_limit <= 5000:
            raise ValueError("Invalid Discord history window")
        self.query = query
        self.collector = collector
        self.binding = binding
        self.history_limit = history_limit

    async def ingest(self, thread, *, observe=None):
        binding = self.binding
        if (thread.guild.id, thread.parent_id, thread.id) != (binding.guild, binding.channel, binding.thread):
            raise ValueError("Discord thread does not match the trusted binding")
        category = self.collector.normalize_category_code(binding.category)
        if not category:
            raise ValueError("Missing managed category")
        observation = int(await asyncio.to_thread(self.query, "SELECT nextval('http_session_observation');"))
        locked, archived = thread.locked, thread.archived
        messages = [message async for message in thread.history(limit=self.history_limit, oldest_first=False)]
        captured = CapturedThread(thread, messages)
        options = {"thread": captured, "history_limit": self.history_limit, "bot_user_id": binding.bot_user}
        marker = await self.collector.get_session_marker_state(**options)
        number = marker["last_session_no"]
        if not marker["has_start"] or type(number) is not int or not 0 < number < 2**31:
            return "no_trusted_start"
        if observe is not None:
            human, visible, candidates = 0, 0, 0
            start = marker["last_start_message_id"]
            end = marker["last_end_message_id"]
            for message in captured.messages:
                if message.id <= start or (end is not None and message.id >= end) or message.author.bot:
                    continue
                human += 1
                visible += bool(message.content.strip())
                candidates += bool(self.collector.extract_map_codes(message.content))
            observe({"humanMessagesAfterStart": human, "messagesWithText": visible,
                     "messagesWithMapCodes": candidates})
        data = await self.collector.collect_session_maps(category_code=category, **options)
        open_session = "true" if marker["is_active"] else "false"
        changed = await asyncio.to_thread(self.query, f"""
            SELECT apply_session_observation(
                {binding.guild}, {literal(category)}, {number}, {binding.channel},
                {binding.thread}, {binding.panel}, {str(bool(locked)).lower()},
                {str(bool(archived)).lower()}, {open_session}, {observation},
                {literal(data['collectedAt'])}, {data['limitPerUser']}, {literal(json.dumps(data['maps']))}::jsonb
            );
        """)
        return "applied" if changed == "t" else "stale"
