"""Rehearse cutover and rollback with a disposable PostgreSQL database."""

import argparse
import asyncio
import json
from pathlib import Path
import sys
import time
import unittest

HERE = Path(__file__).resolve().parent
sys.path.extend((str(HERE / "http-proof"), str(HERE.parents[2] / "map-system-legacy" / "xero-3")))
sys.dont_write_bytecode = True

from discord_history_fixture import FakeDiscordThread, message, user
from discord_ingestion import DiscordIngestion, INGESTION_SCHEMA, ThreadBinding
from helpers import session_export
from postgres_journal import literal
from run_proof import run
from session_snapshot import PostgresSnapshot, SNAPSHOT_SCHEMA


def exercise(query):
    query(SNAPSHOT_SCHEMA)
    query(INGESTION_SCHEMA)
    query((HERE / "migration_rehearsal.sql").read_text(encoding="utf-8"))

    class Rehearsal(unittest.IsolatedAsyncioTestCase):
        async def seed(self, guild_id):
            bot = user(16, "Fixture Bot", bot=True)
            reviewer = user(17, "Fixture Reviewer")
            thread = FakeDiscordThread(guild=guild_id, channel=21, thread=31, messages=[
                message(1, bot, "Session #50 started"),
                message(2, reviewer, "@123456"),
                message(3, reviewer, "@654321"),
            ])
            baseline = await session_export.collect_session_maps(thread=thread, category_code="P4",
                                                                  bot_user_id=bot.id)
            marker = await session_export.get_session_marker_state(thread=thread, bot_user_id=bot.id)
            shadow = {key: baseline[key] for key in ("category", "threadId", "maps", "limitPerUser")}
            shadow["sessionNo"] = marker["last_session_no"]
            ingestor = DiscordIngestion(query, session_export, ThreadBinding(guild_id, 21, 31, 41, bot.id, "P4"))
            self.assertEqual(await ingestor.ingest(thread), "applied")
            await asyncio.to_thread(query, f"INSERT INTO rehearsal_writer_gate VALUES ({guild_id},'P4','legacy',1);")
            return shadow

        def switch_sql(self, guild, epoch, target, shadow=None):
            return (f"SELECT rehearsal_switch({guild},'P4',{epoch},{literal(target)},"
                    f"{literal(json.dumps(shadow))}::jsonb);")

        async def switch(self, guild, epoch, target, shadow=None):
            return await asyncio.to_thread(query, self.switch_sql(guild, epoch, target, shadow))

        def claim_sql(self, guild, writer, epoch, stage="direct"):
            return f"SELECT * FROM rehearsal_claim({guild},'P4',{literal(writer)},{epoch},50,{literal(stage)},repeat('a',64));"

        async def claim(self, guild, writer, epoch, stage="direct"):
            raw = await asyncio.to_thread(query, self.claim_sql(guild, writer, epoch, stage))
            return raw.split("|", 2)

        async def test_cutover_requires_shadow_parity_and_fences_old_writer(self):
            shadow = await self.seed(60)
            self.assertEqual(await self.switch(60, 1, "hub", shadow), "invalid_transition")
            self.assertEqual(await self.switch(60, 1, "paused"), "paused")
            self.assertEqual((await self.claim(60, "legacy", 1))[0], "writer_fenced")
            self.assertEqual(await self.switch(60, 2, "hub", {**shadow, "maps": shadow["maps"][::-1]}),
                             "shadow_mismatch")
            self.assertEqual(await self.switch(60, 2, "hub", None), "shadow_mismatch")
            self.assertEqual(await self.switch(60, 2, "hub", shadow), "activated")
            self.assertEqual((await self.claim(60, "hub", 2))[0], "writer_fenced")
            self.assertEqual((await self.claim(60, "legacy", 3))[0], "writer_fenced")
            self.assertEqual((await self.claim(60, "hub", 3))[0], "claimed")

        async def test_rollback_waits_for_reconciliation_and_replays_existing_intent(self):
            shadow = await self.seed(61)
            self.assertEqual(await self.switch(61, 1, "paused"), "paused")
            self.assertEqual(await self.switch(61, 2, "hub", shadow), "activated")
            outcome, token, _ = await self.claim(61, "hub", 3)
            self.assertEqual(outcome, "claimed")
            session = await asyncio.to_thread(query, "SELECT id FROM managed_session WHERE guild_id=61;")
            remote = {"messageId": 123, "sessionNo": 50}
            self.assertEqual(await asyncio.to_thread(query, f"""
                SELECT mark_ambiguous({session},'direct',{literal(token)}::uuid);
            """), "t")
            self.assertEqual(await self.switch(61, 3, "paused"), "paused")
            self.assertEqual((await self.claim(61, "hub", 3, "votecrew_queue"))[0], "writer_fenced")
            self.assertEqual((await self.claim(61, "legacy", 4, "votecrew_queue"))[0], "writer_fenced")
            self.assertEqual(await self.switch(61, 4, "legacy", shadow), "unresolved_publication")
            self.assertEqual(await asyncio.to_thread(query, f"""
                SELECT complete_publication({session},'direct','00000000-0000-0000-0000-000000000000',
                                            123,{literal(json.dumps(remote))}::jsonb);
            """), "f")
            self.assertEqual(await self.switch(61, 4, "legacy", shadow), "unresolved_publication")
            self.assertEqual(await asyncio.to_thread(query, f"""
                SELECT complete_publication({session},'direct',{literal(token)}::uuid,
                                            123,{literal(json.dumps(remote))}::jsonb);
            """), "t")
            self.assertEqual(await self.switch(61, 4, "legacy", {**shadow, "sessionNo": 51}), "shadow_mismatch")
            self.assertEqual(await self.switch(61, 4, "legacy", shadow), "activated")
            self.assertEqual((await self.claim(61, "hub", 3))[0], "writer_fenced")
            disposition, new_token, response = await self.claim(61, "legacy", 5)
            self.assertEqual((disposition, new_token, json.loads(response)), ("replay", "", remote))
            self.assertEqual((await self.claim(61, "legacy", 5, "votecrew_queue"))[0], "claimed")

        async def wait_event(self, application, predicate):
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                running = await asyncio.to_thread(query, f"""
                    SELECT EXISTS (SELECT FROM pg_stat_activity
                        WHERE application_name={literal(application)} AND {predicate});
                """)
                if running == "t":
                    return
                await asyncio.sleep(0.05)
            self.fail(f"Did not observe expected database wait for {application}")

        async def test_pause_serializes_with_in_flight_legacy_claim(self):
            shadow = await self.seed(62)
            claim = asyncio.create_task(asyncio.to_thread(
                query, "BEGIN;" + self.claim_sql(62, "legacy", 1) + "SELECT pg_sleep(4); COMMIT;",
                "rehearsal-claim",
            ))
            pause = None
            try:
                await self.wait_event("rehearsal-claim", "wait_event='PgSleep'")
                pause = asyncio.create_task(asyncio.to_thread(
                    query, self.switch_sql(62, 1, "paused"), "rehearsal-pause",
                ))
                await self.wait_event("rehearsal-pause", "wait_event_type='Lock'")
                self.assertFalse(pause.done())
            finally:
                claim_result = await claim
                if pause is not None:
                    pause_result = await pause
            self.assertEqual(claim_result.split("|", 1)[0], "claimed")
            self.assertEqual(pause_result, "paused")
            self.assertEqual(await self.switch(62, 2, "hub", shadow), "unresolved_publication")
            self.assertEqual((await self.claim(62, "legacy", 1, "votecrew_queue"))[0], "writer_fenced")

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Rehearsal)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", required=True, type=Path)
    args = parser.parse_args()
    run(args.pg_bin.resolve(), exercise)
