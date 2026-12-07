"""Disposable PostgreSQL ingestion tests using actual legacy parser functions."""

import asyncio
import unittest

from discord_history_fixture import FakeDiscordThread, message, user
from discord_ingestion import DiscordIngestion, ThreadBinding
from postgres_journal import PostgresJournal
from recovery import intent_digest
from session_snapshot import PostgresSnapshot
from staging_finalization import finalize_fixture
from staging_rollover import advance_fixture, phase
from staging_publication import (
    StagingPublicationError, matches_review, publish_and_recover, require_publication_permissions, review_message,
)


BOT = user(16, "Fixture Bot", bot=True)
PLAYER = user(17, "First")
SECOND = user(18, "Second")


def suite(query, session_export):
    class DiscordIngestionTests(unittest.IsolatedAsyncioTestCase):
        def setup_ingestion(self, guild, messages, *, history_limit=5000):
            binding = ThreadBinding(guild, 21, 31, 41, BOT.id, "4")
            thread = FakeDiscordThread(guild=guild, channel=21, thread=31, messages=messages)
            return (thread, PostgresSnapshot(query, guild),
                    DiscordIngestion(query, session_export, binding, history_limit=history_limit))

        async def test_refresh_duplicate_limit_edit_delete_and_restart(self):
            thread, snapshots, ingest = self.setup_ingestion(16, [
                message(1, BOT, "-# Session #50 started"),
                message(2, PLAYER, "@123456"),
                message(3, PLAYER, "@123456"),
                message(4, SECOND, "@123456"),
                message(5, SECOND, "Session #999 finished"),
                message(1000, SECOND, ""),
            ])
            observed = {}
            self.assertEqual(await ingest.ingest(thread, observe=observed.update), "applied")
            self.assertEqual(observed, {"humanMessagesAfterStart": 5, "messagesWithText": 4,
                                        "messagesWithMapCodes": 3})
            first = await asyncio.to_thread(snapshots.read, "P4")
            self.assertEqual((first["sessionNo"], first["threadId"], first["limitPerUser"]), (50, 31, 4))
            self.assertEqual([(entry["submitter"], entry["ignored"]) for entry in first["maps"]],
                             [("First", False), ("Second", True)])
            self.assertIn("/16/31/4", first["maps"][1]["reason"])
            self.assertEqual(thread.history_calls, 1)

            older = FakeDiscordThread(guild=16, channel=21, thread=31, messages=thread.messages)
            older.captured, older.release = asyncio.Event(), asyncio.Event()
            slow_scan = asyncio.create_task(ingest.ingest(older))
            try:
                await asyncio.wait_for(older.captured.wait(), timeout=5)
                thread.messages.extend(message(pos, PLAYER, f"@12346{pos}") for pos in range(6, 10))
                self.assertEqual(await ingest.ingest(thread), "applied")
            finally:
                older.release.set()
            self.assertEqual(await slow_scan, "stale")
            over = await asyncio.to_thread(snapshots.read, "P4")
            self.assertEqual(len(over["maps"]), 6)
            self.assertTrue(all(entry["ignored"] for entry in over["maps"]))
            self.assertEqual(over["maps"][0]["reason"], "Posted more than 4 maps")

            # Edit one submission and remove a different map. Fresh history is authoritative.
            thread.messages[-2].content = "@654321"
            thread.messages.pop()
            thread.locked = True
            restarted = DiscordIngestion(query, session_export, ingest.binding)
            self.assertEqual(await restarted.ingest(thread), "applied")
            refreshed = await asyncio.to_thread(snapshots.read, "P4")
            self.assertEqual([entry["mapCode"] for entry in refreshed["maps"]],
                             ["@123456", "@123456", "@123466", "@123467", "@654321"])
            self.assertFalse(refreshed["maps"][0]["ignored"])
            self.assertEqual(await restarted.ingest(thread), "applied")
            self.assertEqual(await asyncio.to_thread(snapshots.read, "P4"), refreshed)
            self.assertEqual(await asyncio.to_thread(query, """
                SELECT channel_id,thread_id,panel_message_id,locked,archived
                FROM managed_session WHERE guild_id=16 AND session_no=50
            """), "21|31|41|t|f")

        async def test_untrusted_markers_incomplete_history_and_permission_failure_do_not_publish(self):
            thread, snapshots, ingest = self.setup_ingestion(17, [
                message(1, PLAYER, "Session #99 started"),
                message(2, BOT, "Session #50 started"),
                message(3, PLAYER, "@123456"),
            ], history_limit=2)
            self.assertEqual(await ingest.ingest(thread), "applied")
            original = await asyncio.to_thread(snapshots.read, "P4")
            thread.messages.extend([message(4, PLAYER, "Session #99 started"), message(5, SECOND, "@654321")])
            self.assertEqual(await ingest.ingest(thread), "no_trusted_start")
            thread.failure = PermissionError("Synthetic channel history denial")
            with self.assertRaises(PermissionError):
                await ingest.ingest(thread)
            thread.guild.id = 99
            with self.assertRaisesRegex(ValueError, "trusted binding"):
                await ingest.ingest(thread)
            self.assertEqual(await asyncio.to_thread(snapshots.read, "P4"), original)

        async def test_closed_session_survives_stale_scan_and_same_thread_rollover(self):
            initial = [message(1, BOT, "Session #50 started"), message(2, PLAYER, "@123456")]
            thread, snapshots, ingest = self.setup_ingestion(18, initial)
            await ingest.ingest(thread)
            thread.captured, thread.release = asyncio.Event(), asyncio.Event()
            delayed = asyncio.create_task(ingest.ingest(thread))
            try:
                await asyncio.wait_for(thread.captured.wait(), timeout=5)
                current = FakeDiscordThread(guild=18, channel=21, thread=31, messages=[
                    *initial, message(3, BOT, "Session #50 finished"),
                ])
                current.archived = True
                self.assertEqual(await ingest.ingest(current), "applied")
                self.assertIsNone(await asyncio.to_thread(snapshots.read, "P4"))
                self.assertEqual(await asyncio.to_thread(query, """
                    SELECT archived FROM managed_session WHERE guild_id=18 AND session_no=50
                """), "t")
            finally:
                thread.release.set()
            self.assertEqual(await delayed, "stale")
            self.assertEqual(await ingest.ingest(thread), "stale")
            current.messages.extend([message(4, BOT, "Session #51 started"), message(5, PLAYER, "@654321")])
            current.archived = False
            self.assertEqual(await ingest.ingest(current), "applied")
            following = await asyncio.to_thread(snapshots.read, "P4")
            self.assertEqual((following["sessionNo"], following["threadId"], following["maps"][0]["mapCode"]),
                             (51, 31, "@654321"))
            self.assertEqual(await ingest.ingest(thread), "stale")
            self.assertEqual(await asyncio.to_thread(snapshots.read, "P4"), following)

        async def test_staging_publication_checks_permissions_and_recovers_receipt_without_resend(self):
            import re
            from types import SimpleNamespace
            from helpers import submission_facade

            with self.assertRaisesRegex(StagingPublicationError, "send_messages_in_threads"):
                require_publication_permissions(SimpleNamespace(
                    view_channel=True, read_message_history=True, send_messages_in_threads=False))
            checks = require_publication_permissions(SimpleNamespace(
                view_channel=True, read_message_history=True, send_messages_in_threads=True))
            self.assertTrue(all(checks.values()))

            source, _, ingestion = self.setup_ingestion(27, [
                message(100, BOT, "Session #2 started"),
                message(101, PLAYER, "@999999"),
            ])
            await ingestion.ingest(source)
            attempts, remote = [], []

            class TestThread:
                async def send(self, content, *, nonce, allowed_mentions):
                    attempts.append(nonce)
                    normalized = re.sub(r"<a?:([A-Za-z0-9_]+):[0-9]+>", r":\1:", content)
                    remote.append(message(102, BOT, normalized))
                    return message(999, BOT, content)  # The returned receipt is deliberately unused.

                async def history(self, **kwargs):
                    for entry in remote:
                        if entry.id > kwargs["after"].id:
                            yield entry

            def journal():
                return PostgresJournal(query, guild_id=27, category="P4", session_no=2, thread_id=31, stage="direct")

            digest = intent_digest({"fixture": "single-real-publication-protocol"})
            marker, content = review_message(submission_facade, category="P4", session_no=2,
                                             map_code="@999999", digest=digest)
            self.assertIn("<:P22:", content)
            options = {"bot_id": BOT.id, "start_id": 100, "marker": marker, "content": content, "digest": digest}
            thread = TestThread()
            with self.assertRaisesRegex(StagingPublicationError, "Nenhuma mensagem foi enviada"):
                await publish_and_recover(thread, journal, recover_only=True, **options)
            self.assertEqual(attempts, [])
            result = await publish_and_recover(thread, journal, **options)
            self.assertEqual(result, {"sendAttempts": 1, "simulatedLostAck": True, "matchingMessages": 1,
                                      "recovered": True, "receiptReplayed": True})
            replay = await publish_and_recover(thread, journal, recover_only=True, **options)
            self.assertEqual((replay["sendAttempts"], replay["matchingMessages"]), (0, 1))
            self.assertEqual(attempts, [digest[:24]])
            normalized = remote[0].content
            self.assertNotEqual(normalized, content)
            self.assertTrue(matches_review(content, normalized))
            self.assertFalse(matches_review(content, normalized.replace("@999999", "@123456")))
            self.assertFalse(matches_review(content, normalized.replace(":P22:", ":other:")))
            self.assertFalse(matches_review(content, normalized.replace(":P22:", "<:P22:1234>")))
            self.assertEqual(await asyncio.to_thread(query, """
                SELECT receipt::jsonb ->> 'id' FROM http_step
                JOIN managed_session ON managed_session.id = http_step.session_id
                WHERE guild_id=27 AND name='publish';
            """), "102")

        async def test_staging_rollover_sends_two_markers_and_is_safe_to_repeat(self):
            thread, snapshots, ingest = self.setup_ingestion(19, [
                message(1, BOT, "Session #1 started"), message(2, PLAYER, "@123456"),
            ])
            sent, reports = [], []

            async def write(content, **_):
                sent.append(content)
                thread.messages.append(message(len(thread.messages) + 1, BOT, content))

            async def refresh():
                await ingest.ingest(thread)
                return await asyncio.to_thread(phase, query, 19, "P4")

            thread.send = write
            await advance_fixture(thread, refresh, reports.append)
            self.assertEqual(sent, ["Session #1 finished", "Session #2 started"])
            self.assertEqual(reports, [
                {"phase": "before-rollover", "sessionNo": 1, "isOpen": True, "mapCount": 1},
                {"phase": "closed", "sessionNo": 1, "isOpen": False, "mapCount": 1},
                {"phase": "new-session", "sessionNo": 2, "isOpen": True, "mapCount": 0},
            ])
            await advance_fixture(thread, refresh, reports.append)
            self.assertEqual(reports[-1]["phase"], "already-rolled-over")
            self.assertEqual(len(sent), 2)
            thread.messages.append(message(5, PLAYER, "@654321"))
            self.assertEqual((await refresh())["mapCount"], 1)
            current = await asyncio.to_thread(snapshots.read, "P4")
            self.assertEqual((current["threadId"], current["sessionNo"], current["maps"][0]["mapCode"]),
                             (31, 2, "@654321"))

        async def test_staging_full_finalization_verifies_four_receipts_and_replays(self):
            from helpers import submission_facade

            _, snapshots, ingestion = self.setup_ingestion(28, [])
            sent = []

            class FinalizationThread(FakeDiscordThread):
                async def send(self, content, *, nonce, allowed_mentions):
                    sent.append(nonce)
                    self.messages.append(message(len(self.messages) + 1, BOT, content))

                async def history(self, *, limit, oldest_first, after=None):
                    entries = [entry for entry in self.messages if after is None or entry.id > after.id]
                    for entry in sorted(entries, key=lambda item: item.id, reverse=not oldest_first)[:limit]:
                        yield entry

            thread = FinalizationThread(guild=28, channel=21, thread=31, messages=[
                message(1, BOT, "Session #2 started"), message(2, PLAYER, "@999999"),
            ])

            def journal():
                return PostgresJournal(query, guild_id=28, category="P4", session_no=2, thread_id=31, stage="direct")

            stages = []
            options = {"ingestor": ingestion, "snapshots": snapshots, "journal_factory": journal,
                       "formatter": submission_facade, "collector": session_export, "session_no": 2,
                       "map_code": "@999999", "report": stages.append}
            first = await finalize_fixture(thread, **options)
            self.assertEqual(first, {"sessionNo": 2, "nextSessionNo": 3, "reviewParts": 2,
                                     "verifiedSteps": 4, "sendAttempts": 4, "aggregateReplayed": False,
                                     "nextMapCount": 0})
            self.assertEqual([item["phase"] for item in stages], ["publish", "publish_2", "close", "auto_next"])
            self.assertTrue(all(item["simulatedLostAck"] and item["receiptReplayed"] for item in stages))
            self.assertEqual(len(set(sent)), 4)
            replay = await finalize_fixture(thread, **options)
            self.assertTrue(replay["aggregateReplayed"])
            self.assertEqual(replay["sendAttempts"], 0)
            self.assertEqual(len(sent), 4)
            current = await asyncio.to_thread(snapshots.read, "P4")
            self.assertEqual((current["sessionNo"], current["threadId"], current["maps"]), (3, 31, []))

    return unittest.defaultTestLoader.loadTestsFromTestCase(DiscordIngestionTests)
