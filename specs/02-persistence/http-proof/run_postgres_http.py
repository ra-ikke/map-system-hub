"""Run transport tests and PostgreSQL-backed HTTP recovery in a disposable cluster."""

import argparse
import asyncio
from contextvars import ContextVar
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient

from bridge import create_app
from discord_ingestion import INGESTION_SCHEMA
from ingestion_cases import suite as ingestion_suite
from postgres_journal import PostgresJournal, SCHEMA
from recovery import ConflictingIntent, Publication
from review_access import ReviewAuthorizer, Reviewer
from review_replay import ReviewReplay
from session_snapshot import PostgresSnapshot, SessionSnapshot, SNAPSHOT_SCHEMA
from test_http import AUTH, BASELINE_ONLY, HttpTests, JUMP, legacy
from test_recovery import FakeDiscord
from helpers import session_export

sys.path.append(str(Path(__file__).resolve().parents[1]))
from run_proof import run


def exercise(query):
    if BASELINE_ONLY:
        raise RuntimeError("PostgreSQL HTTP tests require the FastAPI bridge")
    query(SCHEMA)
    query(SNAPSHOT_SCHEMA)
    query(INGESTION_SCHEMA)
    query("""
        INSERT INTO managed_session
            (guild_id, category, session_no, channel_id, thread_id, panel_message_id, locked, archived)
        VALUES (11,'P4',20,21,31,41,false,false), (11,'P4',21,21,31,41,false,false),
               (11,'P4',22,21,31,41,false,false), (11,'P4',23,21,31,41,false,false),
               (12,'P4',23,22,32,42,false,false), (11,'P4',24,21,31,41,false,false),
               (11,'P4',25,21,31,41,false,false),
               (11,'P4',40,21,31,41,false,false), (11,'P4',41,21,31,41,false,false),
               (11,'P4',42,21,31,41,false,false);
    """)

    def bind(*, guild_id=11, category="P4", session_no=23, thread_id=31, stage="direct"):
        return PostgresJournal(query, guild_id=guild_id, category=category, session_no=session_no,
                               thread_id=thread_id, stage=stage)

    class PostgresHttpTests(HttpTests):
        async def test_session_projection_remains_consistent_during_rollover_and_rollback(self):
            snapshots = PostgresSnapshot(query, guild_id=11)

            def projection(number, code):
                return snapshots.activation_sql("P4", number, collected_at=f"fixture-{number}",
                                                limit_per_user=3, maps=[{"mapCode": code}])

            await asyncio.to_thread(query, projection(40, "@400000"))
            reader = SessionSnapshot(service_token="fixture-service", normalize_category=legacy.normalize_category_code,
                                     read=snapshots.read)
            app = create_app(legacy, self.baseline.app["bot"], session_snapshot=reader)

            async def verify(client, number, code):
                result = await client.get("/session/P4", headers=AUTH)
                self.assertEqual(result.status_code, 200)
                snapshot = result.json()
                self.assertEqual((snapshot["threadId"], snapshot["sessionNo"], snapshot["collectedAt"], snapshot["maps"]),
                                 (31, number, f"fixture-{number}", [{"mapCode": code}]))

            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://snapshot") as client:
                await verify(client, 40, "@400000")
                rollover = asyncio.create_task(asyncio.to_thread(
                    query, "BEGIN;" + projection(41, "@410000") + "SELECT pg_sleep(4); COMMIT;",
                    "snapshot-rollover",
                ))
                try:
                    deadline = time.monotonic() + 3
                    while time.monotonic() < deadline:
                        waiting = await asyncio.to_thread(query, """
                            SELECT EXISTS (SELECT FROM pg_stat_activity
                                WHERE application_name='snapshot-rollover' AND wait_event='PgSleep');
                        """)
                        if waiting == "t":
                            break
                        await asyncio.sleep(0.05)
                    else:
                        self.fail("Rollover transaction did not enter the pre-commit hold")
                    await asyncio.gather(*(verify(client, 40, "@400000") for _ in range(3)))
                    self.assertFalse(rollover.done(), "Reads must finish before the rollover commits")
                finally:
                    await rollover
                await verify(client, 41, "@410000")
                await asyncio.to_thread(query, "BEGIN;" + projection(42, "@420000") + "ROLLBACK;")
                await verify(client, 41, "@410000")
                await asyncio.to_thread(query, projection(40, "@499999"))
                await verify(client, 41, "@410000")
            with self.assertRaisesRegex(RuntimeError, "foreign key"):
                await asyncio.to_thread(query, """
                    UPDATE http_active_session SET session_no = 42 WHERE guild_id=11 AND category='P4';
                """)

        async def test_postgres_http_retry_across_all_steps(self):
            for session_no, step in enumerate(("publish", "close", "auto_next"), start=20):
                with self.subTest(step=step):
                    self.fakes["_find_panel_message_and_meta"].return_value = (None, {"current_no": session_no})
                    await self.verify_http_recovery(
                        lambda details: bind(category=details["category_code"],
                                             session_no=details["session_no"],
                                             thread_id=details["thread_id"]),
                        step, session_no=session_no, across_instances=True,
                    )
            self.assertEqual(await asyncio.to_thread(
                query, """SELECT count(*) FROM http_step JOIN managed_session ON id = session_id
                          WHERE session_no BETWEEN 20 AND 22 AND receipt IS NOT NULL"""), "9")

        async def test_concurrent_postgres_step_claim(self):
            journal, replica = await asyncio.gather(asyncio.to_thread(bind), asyncio.to_thread(bind))
            key = journal.key
            self.assertTrue(await asyncio.to_thread(journal.register, key, "a" * 64))
            self.assertTrue(await asyncio.to_thread(replica.register, replica.key, "a" * 64))
            outcomes = await asyncio.gather(
                asyncio.to_thread(journal.claim, key, "publish"),
                asyncio.to_thread(replica.claim, replica.key, "publish"),
            )
            self.assertCountEqual(outcomes, [(True, None), (False, None)])
            remote = FakeDiscord()
            with self.assertRaises(ConflictingIntent):
                await asyncio.to_thread(Publication(replica, remote).run, replica.key, {"auto_next": True})
            self.assertEqual(remote.attempts, [])

        async def test_managed_identity_rejects_stale_thread_and_isolates_guilds_and_stages(self):
            direct = await asyncio.to_thread(bind, session_no=22)
            queue = await asyncio.to_thread(bind, stage="votecrew_queue")
            other_guild = await asyncio.to_thread(bind, guild_id=12, thread_id=32)
            self.assertEqual(len({direct.key, queue.key, other_guild.key}), 3)
            with self.assertRaisesRegex(LookupError, "observed thread"):
                await asyncio.to_thread(bind, guild_id=12, thread_id=31)
            with self.assertRaisesRegex(ValueError, "managed session"):
                await asyncio.to_thread(queue.register, other_guild.key, "b" * 64)
            with self.assertRaisesRegex(RuntimeError, "foreign key"):
                await asyncio.to_thread(query, f"""
                    INSERT INTO http_step (session_id, stage, name)
                    VALUES ({queue.session_id}, 'votecrew_final', 'publish');
                """)
            for journal in (queue, other_guild):
                self.assertTrue(await asyncio.to_thread(journal.register, journal.key, "b" * 64))
                self.assertEqual(await asyncio.to_thread(journal.claim, journal.key, "publish"),
                                 (True, None))

        async def test_postgres_replays_exact_http_response_after_rollover(self):
            remote = FakeDiscord(lost_reply="close")
            operation = ContextVar("review_operation")
            completed_responses = []
            binder = unittest.mock.Mock(side_effect=bind)
            active = AsyncMock(return_value=True)
            roles = {7: {65}, 8: {65}, 9: set()}
            tokens = {"fixture-reviewer": Reviewer(7, 11), "fixture-rotated": Reviewer(7, 11),
                      "fixture-delegate": Reviewer(8, 11), "fixture-no-role": Reviewer(9, 11),
                      "fixture-other-guild": Reviewer(7, 12)}
            resolve_token = AsyncMock(side_effect=tokens.get)
            fetch_role_ids = AsyncMock(side_effect=lambda guild_id, actor: roles.get(actor))
            authorizer = ReviewAuthorizer(guild_id=11, allowed_role_ids={65},
                                          resolve_token=resolve_token, fetch_role_ids=fetch_role_ids)

            async def invoke(handler, request, journal, digest, auto_next):
                payload = await request.json()
                self.assertEqual(payload["session"]["reviewerUserId"], "7")
                self.assertNotIn("userToken", payload)
                self.assertNotIn("reviewerName", payload)
                marker = operation.set((journal, digest, auto_next))
                try:
                    response = await handler(request)
                finally:
                    operation.reset(marker)
                if response.status == 200:
                    completed_responses.append((response.status, response.headers["Content-Type"], response.body))
                return response

            async def publish(**kwargs):
                self.assertEqual((kwargs["category_code"], kwargs["session_no"], kwargs["thread_id"]),
                                 ("P4", 24, 31))
                journal, digest, auto_next = operation.get()
                await asyncio.to_thread(Publication(journal, remote).run_claimed,
                                        journal.key, digest, auto_next=auto_next)
                return SimpleNamespace(jump_url=JUMP)

            def app():
                replay = ReviewReplay(service_token="fixture-service",
                                      normalize_category=legacy.normalize_category_code,
                                      bind=binder, is_active=active, invoke=invoke,
                                      reviewer_authorizer=authorizer)
                return create_app(legacy, self.baseline.app["bot"], review_replay=replay)

            async def lose_response(scope, receive, send):
                async def fail_on_start(message):
                    if message["type"] == "http.response.start":
                        raise ConnectionError("Synthetic client disconnected after commit")
                    await send(message)
                await first_app(scope, receive, fail_on_start)

            self.fakes["_find_panel_message_and_meta"].return_value = (None, {"current_no": 24})
            finalization = self.fakes["_finalize_review_post"]
            first_app = app()
            payload = {"schemaVersion": 1, "session": {"sessionNo": 24, "threadId": "31", "reviewerUserId": "7"},
                       "items": [], "userToken": "fixture-reviewer", "reviewerName": "Untrusted display name"}
            path = "/session/P4/review"
            alias = "/session/review?categoryType=4"
            with patch.object(legacy, "post_review_results_and_close_thread", new=publish):
                async with AsyncClient(transport=ASGITransport(app=first_app), base_url="http://first") as first:
                    with self.assertLogs(legacy.logger, level="ERROR"):
                        failed = await first.post(path, headers=AUTH, json=payload)
                    self.assertEqual((failed.status_code, failed.json()), (500, {"error": "failed_to_post"}))
                    unresolved = await asyncio.to_thread(query, """
                        SELECT status FROM publication JOIN managed_session ON id = session_id
                        WHERE guild_id=11 AND session_no=24 AND stage='direct';
                    """)
                    self.assertEqual(unresolved, "claimed")
                async with AsyncClient(transport=ASGITransport(app=lose_response), base_url="http://first") as lost:
                    with self.assertRaisesRegex(ConnectionError, "after commit"):
                        await lost.post(path, headers=AUTH, json=payload)
                self.fakes["_find_panel_message_and_meta"].return_value = (None, {"current_no": 25})
                active.return_value = False
                async with AsyncClient(transport=ASGITransport(app=app()), base_url="http://replica") as replica:
                    calls = binder.call_count
                    denied = await replica.post(alias, json=payload)
                    self.assertEqual((denied.status_code, denied.json()), (401, {"error": "unauthorized"}))
                    missing = await replica.post(alias, headers=AUTH, json={**payload, "session": {"threadId": "31"}})
                    self.assertEqual((missing.status_code, missing.json()),
                                     (400, {"error": "missing_stable_session_identity"}))
                    for token, claimed, status, error in (
                        ("fixture-invalid", "7", 401, "reviewer_auth_required"),
                        ("fixture-other-guild", "7", 403, "reviewer_guild_mismatch"),
                        ("fixture-reviewer", "8", 403, "reviewer_identity_mismatch"),
                        ("fixture-no-role", "9", 403, "reviewer_role_required"),
                    ):
                        response = await replica.post(alias, headers=AUTH, json={
                            **payload, "userToken": token, "session": {**payload["session"], "reviewerUserId": claimed},
                        })
                        self.assertEqual((response.status_code, response.json()), (status, {"error": error}))
                    roles[7] = set()
                    revoked = await replica.post(alias, headers=AUTH, json=payload)
                    self.assertEqual((revoked.status_code, revoked.json()), (403, {"error": "reviewer_role_required"}))
                    roles[7] = {65}
                    role_lookup = fetch_role_ids.side_effect
                    fetch_role_ids.side_effect = TimeoutError
                    try:
                        unavailable = await replica.post(alias, headers=AUTH, json=payload)
                    finally:
                        fetch_role_ids.side_effect = role_lookup
                    self.assertEqual((unavailable.status_code, unavailable.json()),
                                     (503, {"error": "reviewer_authorization_unavailable"}))
                    self.assertEqual(binder.call_count, calls)
                    replayed = await replica.post(alias, headers=AUTH,
                                                  json={**payload, "userToken": "fixture-rotated"})
                    another_reviewer = await replica.post(alias, headers=AUTH, json={
                        **payload, "userToken": "fixture-delegate",
                        "session": {**payload["session"], "reviewerUserId": "8"},
                    })
                    self.assertEqual((another_reviewer.status_code, another_reviewer.json()),
                                     (409, {"error": "publication_conflict"}))
                    conflict = await replica.post(alias + "&autoNext=false", headers=AUTH, json=payload)
                    stale = await replica.post(path, headers=AUTH, json={
                        **payload, "session": {"sessionNo": 25, "threadId": "31"},
                    })
            self.assertEqual((replayed.status_code, replayed.headers["Content-Type"], replayed.content),
                             completed_responses[0])
            self.assertEqual(replayed.json()["sessionNo"], 24)
            self.assertEqual((conflict.status_code, conflict.json()), (409, {"error": "publication_conflict"}))
            self.assertEqual((stale.status_code, stale.json()), (409, {"error": "session_is_not_active"}))
            self.assertEqual(remote.attempts, ["publish", "close", "auto_next"])
            finalization.assert_awaited_once()
            self.assertEqual(active.await_count, 3)

        async def test_completion_needs_receipts_for_every_requested_step(self):
            journal = await asyncio.to_thread(bind, session_no=25, stage="votecrew_final")
            digest = "c" * 64
            self.assertEqual(await asyncio.to_thread(journal.begin_http, digest), "claimed")
            await asyncio.to_thread(journal.claim, journal.key, "publish")
            await asyncio.to_thread(journal.confirm, journal.key, "publish", '{"id": 101}')
            await asyncio.to_thread(journal.claim, journal.key, "close")
            await asyncio.to_thread(journal.confirm, journal.key, "close", '{"id": 102}')
            saved = {"status": 200, "body": "7b7d", "content_type": "application/json"}
            blocked = await asyncio.to_thread(journal.finish_http, digest, saved, auto_next=True)
            self.assertIsNone(blocked)
            await asyncio.to_thread(journal.claim, journal.key, "auto_next")
            await asyncio.to_thread(journal.confirm, journal.key, "auto_next", '{"id": 103}')
            self.assertEqual(await asyncio.to_thread(journal.finish_http, digest, saved, auto_next=True), saved)

    suite = unittest.TestSuite((unittest.defaultTestLoader.loadTestsFromTestCase(PostgresHttpTests),
                                ingestion_suite(query, session_export)))
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True)
    run(parser.parse_args().pg_bin.resolve(), exercise)
