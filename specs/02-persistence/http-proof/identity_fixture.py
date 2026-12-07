"""Synthetic active pointer and PostgreSQL journal for the native identity proof."""

import asyncio
from contextvars import ContextVar
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from discord_history_fixture import FakeDiscordThread, message, user
from discord_ingestion import DiscordIngestion, INGESTION_SCHEMA, ThreadBinding
from postgres_journal import PostgresJournal, SCHEMA
from recovery import Publication
from review_replay import ReviewReplay
from session_snapshot import PostgresSnapshot, SessionSnapshot, SNAPSHOT_SCHEMA
from test_http import JUMP, legacy
from test_recovery import FakeDiscord

from helpers import session_export


async def configure_identity(fixture, query):
    query(SCHEMA)
    query(SNAPSHOT_SCHEMA)
    query(INGESTION_SCHEMA)
    snapshots = PostgresSnapshot(query, guild_id=11)
    binding = ThreadBinding(11, 21, 31, 41, 11, "P4")
    source_bot = user(11, "Fixture Bot", bot=True)
    player = user(22, "Fixture Player")
    thread = FakeDiscordThread(guild=11, channel=21, thread=31, messages=[
        message(1, source_bot, "Session #30 started"),
        message(2, player, "@123456"),
    ])
    ingestor = DiscordIngestion(query, session_export, binding)
    remote = FakeDiscord()
    in_flight = ContextVar("review_operation")

    fixture.assertEqual(await ingestor.ingest(thread), "applied")

    def bind(**details):
        return PostgresJournal(query, guild_id=11, stage="direct", **details)

    async def active(category, number, thread_id):
        snapshot = await asyncio.to_thread(snapshots.read, category)
        return snapshot is not None and (snapshot["threadId"], snapshot["sessionNo"]) == (thread_id, number)

    async def invoke(handler, request, journal, digest, auto_next):
        token = in_flight.set((journal, digest, auto_next))
        try:
            return await handler(request)
        finally:
            in_flight.reset(token)

    async def publish(**details):
        fixture.assertEqual((details["category_code"], details["thread_id"], details["session_no"]),
                            ("P4", 31, 30))
        journal, digest, auto_next = in_flight.get()
        await asyncio.to_thread(Publication(journal, remote).run_claimed, journal.key, digest, auto_next=auto_next)
        return SimpleNamespace(jump_url=JUMP)

    async def finalize(**kwargs):
        fixture.assertTrue(await active("P4", 30, 31))
        thread.messages.extend([
            message(3, source_bot, "Session #30 finished"),
            message(4, source_bot, "Session #31 started"),
            message(5, player, "@654321"),
        ])
        fixture.assertEqual(await ingestor.ingest(thread), "applied")
        return {"auto_next_ok": True, "auto_next_thread_id": 31, "auto_next_session_no": 31}

    async def find_panel(_bot, *, category_code):
        snapshot = await asyncio.to_thread(snapshots.read, category_code)
        return None, {"current_no": snapshot["sessionNo"] if snapshot else None}

    fixture.fakes["_find_panel_message_and_meta"].side_effect = find_panel
    fixture.enterContext(patch.object(legacy, "post_review_results_and_close_thread", new=publish))
    finalization = fixture.enterContext(patch.object(legacy, "_finalize_review_post", new=AsyncMock(side_effect=finalize)))
    fixture.enterContext(patch.dict("os.environ", {"SESSION_API_AUTO_CREATE_NEXT_SESSION": "1"}))

    def verify():
        fixture.assertEqual(remote.attempts, ["publish", "close", "auto_next"])
        finalization.assert_awaited_once()
        result = query("""SELECT status FROM publication JOIN managed_session ON id = session_id
                          WHERE guild_id=11 AND session_no=30 AND stage='direct'""")
        fixture.assertEqual(result, "completed")

    replay = ReviewReplay(service_token="fixture-service", normalize_category=legacy.normalize_category_code,
                          bind=bind, is_active=active, invoke=invoke)
    reader = SessionSnapshot(service_token="fixture-service", normalize_category=legacy.normalize_category_code,
                             read=snapshots.read)
    return reader, replay, verify
