"""Differential HTTP tests with real aiohttp and ASGI transports."""

import asyncio
from contextlib import ExitStack
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from aiohttp.test_utils import TestClient, TestServer
import discord
from recovery import Publication, SQLiteJournal
from test_recovery import FakeDiscord

BASELINE_ONLY = os.getenv("MAP_HUB_BASELINE_ONLY") == "1"
if not BASELINE_ONLY:
    from httpx import ASGITransport, AsyncClient
    from bridge import create_app
    from session_snapshot import SessionSnapshot

sys.dont_write_bytecode = True
sys.path.append(str(Path(__file__).resolve().parents[4] / "map-system-legacy" / "xero-3"))
os.environ.update(PYTHON_DOTENV_DISABLED="1", DISCORD_TOKEN="fixture-only", PRIVATE_SERVER_IDS="123")
from app import session_api as legacy


JUMP = "https://example.invalid/thread"
IMAGE = "https://example.invalid/render.png"
SESSION = {"category": "P4", "threadId": 31, "maps": [], "limitPerUser": 3,
           "collectedAt": "2026-01-01T00:00:00Z"}
REVIEW = {"ok": True, "category": "P4", "threadId": 31, "sessionNo": 9, "jumpUrl": JUMP,
          "autoNext": {"ok": False, "threadId": None, "sessionNo": None}}
AUTH = {"Authorization": "Bearer fixture-service"}


class HttpTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        stack = self.enterContext(ExitStack())
        stack.enter_context(patch.dict(os.environ, {
            "SESSION_API_ENABLED": "1", "SESSION_API_TOKEN": "fixture-service",
        }))
        thread = Mock(spec=discord.Thread, id=31, jump_url=JUMP)
        user = SimpleNamespace(id=7, name="Reviewer", display_name="Reviewer", display_avatar=None)
        bot = SimpleNamespace(user=SimpleNamespace(id=11), fetch_channel=AsyncMock(return_value=thread))
        role = SimpleNamespace(id=17, name="MapCrew", is_default=lambda: False)
        member = SimpleNamespace(display_name="Reviewer", display_avatar=None, roles=[role])
        bot.get_guild = Mock(return_value=SimpleNamespace(get_member=Mock(return_value=member)))

        async def resolve(_bot, token):
            if token == "fixture-user":
                return user, {"created_at": "fixture-time", "guild_id": 11}, None
            return None, None, "invalid_token" if token else "missing_token"

        fakes = {
            "_resolve_user_from_token": resolve,
            "_find_current_thread_id": AsyncMock(return_value=31),
            "get_session_marker_state": AsyncMock(return_value={"is_active": True}),
            "collect_session_maps": AsyncMock(return_value=SESSION),
            "_find_panel_message_and_meta": AsyncMock(return_value=(None, {"current_no": 9})),
            "get_category_thread": AsyncMock(return_value=thread),
            "post_review_results_and_close_thread": AsyncMock(return_value=thread),
            "_finalize_review_post": AsyncMock(return_value={}),
            "fetch_map": AsyncMock(return_value=SimpleNamespace(xml="<C/>", map_type="", maker="Mapper")),
            "draw_map_url": AsyncMock(return_value=IMAGE),
            "draw_map_png": AsyncMock(return_value=b"fixture-image"),
            "resolve_discussion_category_code": lambda category: category,
            "create_discussion": AsyncMock(return_value={"success": True, "thread": thread,
                                                        "map_data": {"code": "@123456", "author": "Mapper"}}),
        }
        for name, fake in fakes.items():
            stack.enter_context(patch.object(legacy, name, new=fake))
        with patch.object(legacy.web, "TCPSite") as site:
            site.return_value.start = AsyncMock()
            runner = await legacy.start_session_api(bot)
        self.addAsyncCleanup(runner.cleanup)
        self.baseline = TestClient(TestServer(runner.app))
        await self.baseline.start_server()
        self.addAsyncCleanup(self.baseline.close)
        if not BASELINE_ONLY:
            self.bridge = AsyncClient(transport=ASGITransport(app=create_app(legacy, bot)), base_url="http://fixture")
            self.addAsyncCleanup(self.bridge.aclose)
        self.fakes = fakes
        self.user_string = str(user)

    async def compare(self, method, path, status, expected, *, headers=None, body=None):
        async with self.baseline.request(method, path, data=body, headers=headers) as baseline:
            legacy_status = baseline.status
            legacy_type = baseline.headers.get("Content-Type")
            legacy_body = await baseline.read()
        self.assertEqual(legacy_status, status)
        self.assertEqual(json.loads(legacy_body) if isinstance(expected, dict) else legacy_body, expected)
        if BASELINE_ONLY:
            return
        adapted = await self.bridge.request(method, path, content=body, headers=headers)
        self.assertEqual((adapted.status_code, adapted.headers.get("Content-Type")),
                         (legacy_status, legacy_type))
        self.assertEqual(adapted.status_code, status)
        if isinstance(expected, dict):
            self.assertEqual(adapted.json(), expected)
            self.assertEqual(adapted.json(), json.loads(legacy_body))
        else:
            self.assertEqual(adapted.content, expected)
            self.assertEqual(adapted.content, legacy_body)

    async def test_session_aliases_and_query_precedence(self):
        for path in ("/session?categoryType=4&categoryType=5", "/session/4?categoryType=5"):
            await self.compare("GET", path, 200, SESSION, headers=AUTH)
            self.fakes["_find_current_thread_id"].assert_awaited_with(unittest.mock.ANY, category_code="P4")
        await self.compare("GET", "/session/4", 401, {"error": "unauthorized"})

    @unittest.skipIf(BASELINE_ONLY, "Requires the FastAPI bridge dependencies")
    async def test_session_snapshot_is_opt_in_and_authenticates_before_read(self):
        read = Mock(return_value={**SESSION, "sessionNo": 30})
        snapshot = SessionSnapshot(service_token="fixture-service", normalize_category=legacy.normalize_category_code,
                                   read=read)
        app = create_app(legacy, self.baseline.app["bot"], session_snapshot=snapshot)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://fixture") as client:
            denied = await client.get("/session/P4")
            self.assertEqual(denied.status_code, 401)
            read.assert_not_called()
            first = await client.get("/session/P4", headers=AUTH)
            read.assert_called_once_with("P4")
            self.assertEqual(first.json(), {**SESSION, "sessionNo": 30})
            self.assertEqual(int(first.headers["Content-Length"]), len(first.content))
            read.return_value = {**SESSION, "sessionNo": 31, "maps": [{"mapCode": "@654321"}]}
            second = await client.get("/session?categoryType=4", headers=AUTH)
            self.assertEqual(second.json(), read.return_value)
            read.return_value = None
            inactive = await client.get("/session/P4", headers=AUTH)
            self.assertEqual((inactive.status_code, inactive.json()),
                             (404, {"error": "no_active_session", "category": "P4"}))
            self.fakes["collect_session_maps"].assert_not_awaited()
        baseline = await self.bridge.get("/session/P4", headers=AUTH)
        self.assertEqual(baseline.json(), SESSION)

    async def test_auth_and_discussion_envelopes(self):
        headers = {"Authorization": "Bearer ignored"}
        await self.compare("GET", "/auth?token=fixture-user", 200, {
            "ok": True, "token": "fixture-user", "user": {"id": 7, "name": "Reviewer",
                "username": self.user_string, "avatar": None, "roles": [{"id": 17, "name": "MapCrew"}]},
            "record": {"created_at": "fixture-time", "guild_id": 11},
        }, headers=headers)
        await self.compare("GET", "/auth?token=invalid", 404, {"error": "invalid_token"})
        await self.compare("POST", "/discussion?token=invalid", 401, {"error": "invalid_token"})
        await self.compare("POST", "/discussion?token=fixture-user", 200, {
            "ok": True, "threadId": 31, "jumpUrl": JUMP, "mapCode": "@123456", "mapAuthor": "Mapper",
            "category": "P4", "discType": "PERM", "notify": True,
            "requestedBy": {"id": 7, "name": "Reviewer", "username": self.user_string},
        }, headers=headers, body=b'{"mapCode":"@123456","category":"4","discType":"PERM","notify":true}')

    async def test_review_aliases_and_body_contract(self):
        for path in ("/session/review?categoryType=4&autoNext=false", "/session/4/review?autoNext=false"):
            await self.compare("POST", path, 200, REVIEW, headers=AUTH,
                               body=b'{"schemaVersion":1,"items":[]}')
            await self.compare("POST", path, 400, {"error": "unsupported_schema", "schemaVersion": 2},
                               headers=AUTH, body=b'{"schemaVersion":2}')
        valid = b'{"schemaVersion":1,"items":[]}'
        await self.compare("POST", "/session/4/review?autoNext=false", 200, REVIEW,
                           headers=AUTH, body=valid.ljust(1024 ** 2))
        for body in (b"{", valid.ljust(1024 ** 2 + 1)):
            await self.compare("POST", "/session/4/review", 400, {"error": "invalid_json"},
                               headers=AUTH, body=body)

    async def test_votecrew_envelope(self):
        channel = Mock(spec=discord.TextChannel)
        channel.send = AsyncMock(return_value=SimpleNamespace(id=53, jump_url=JUMP))
        self.baseline.app["bot"].fetch_channel.return_value = channel
        with (patch.object(legacy, "CHANNELS", {"mc_votecrew_review": 44}),
              patch.object(legacy, "build_review_posts", return_value=[]),
              patch.object(legacy, "_resolve_votecrew_name", new=AsyncMock(return_value="Reviewer"))):
            await self.compare("POST", "/session/P4/review", 200, {
                "ok": True, "queued": True, "category": "P4", "threadId": 31,
                "sessionNo": 9, "messageId": 53, "jumpUrl": JUMP,
            }, headers=AUTH, body=b'{"schemaVersion":1,"votecrew":true,"items":[]}')

    async def test_map_modes_and_implicit_head(self):
        await self.compare("GET", "/map/123456", 200, {
            "status": "received", "content": {"map": "@123456", "author": "Mapper", "category": None,
                                               "xml": "<C/>"},
            "imageUrl": IMAGE, "categoryEmoji": None,
        })
        await self.compare("GET", "/map/123456/image", 200, b"fixture-image")
        await self.compare("GET", "/map/123456/image?format=url", 200, IMAGE.encode())
        await self.compare("HEAD", "/map/123456/image", 200, b"")
        await self.compare("GET", "/map/123456/image/", 404, b"404: Not Found")

    @unittest.skipIf(BASELINE_ONLY, "Requires the FastAPI bridge dependencies")
    async def test_reviewer_profile_preserves_status_and_normalizes_four_shapes(self):
        app = create_app(legacy, self.baseline.app["bot"], reviewer_compat=True)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://fixture") as client:
            discussion = await client.post("/discussion", headers={"Authorization": "Bearer fixture-user"},
                                           json={"mapCode": "@123456", "category": "P4", "discType": "PERM"})
            invalid = await client.get("/auth", params={"token": "invalid"})
            auth = await client.get("/auth", params={"token": "fixture-user"})
            map_result = await client.get("/map/@123456")
        self.assertEqual((discussion.status_code, discussion.json()["threadId"]), (200, "31"))
        self.fakes["create_discussion"].assert_awaited_once()
        self.assertEqual((invalid.status_code, invalid.json()),
                         (404, {"error": "invalid_token", "ok": False}))
        self.assertEqual((auth.status_code, auth.json()["user"]["avatar"]), (200, ""))
        self.assertEqual((map_result.status_code, map_result.json()["content"]["category"]), (200, ""))
        for response in (discussion, invalid, auth, map_result):
            self.assertEqual(int(response.headers["Content-Length"]), len(response.content))

    @unittest.skipIf(BASELINE_ONLY, "Requires the FastAPI bridge dependencies")
    async def test_review_http_retry_recovers_after_remote_close(self):
        with TemporaryDirectory() as tmp:
            journal = Path(tmp) / "journal.db"
            await self.verify_http_recovery(lambda _: SQLiteJournal(journal), "close")

    async def verify_http_recovery(self, journal_factory, interrupted, *, session_no=9, across_instances=False):
        remote = FakeDiscord(lost_reply=interrupted)

        def publish_to_journal(kwargs):
            journal = journal_factory(kwargs)
            key = getattr(journal, "key", f"fixture:{interrupted}:11:P4:{session_no}:direct")
            intent = {"auto_next": True, "threadId": kwargs["thread_id"], "parts": kwargs["parts"]}
            return Publication(journal, remote).run(key, intent)

        async def publish(**kwargs):
            receipts = await asyncio.to_thread(publish_to_journal, kwargs)
            return SimpleNamespace(jump_url=JUMP, receipts=receipts)

        async def finalize(**kwargs):
            self.assertEqual(len(remote.attempts), 3)
            return {"auto_next_ok": True, "auto_next_thread_id": 32, "auto_next_session_no": 10}

        with (patch.object(legacy, "post_review_results_and_close_thread", new=publish),
              patch.object(legacy, "_finalize_review_post", new=finalize),
              self.assertLogs(legacy.logger, level="ERROR")):
            body = {"schemaVersion": 1, "items": []}
            url = "/session/P4/review"
            failed = await self.bridge.post(url, headers=AUTH, json=body)
            if across_instances:
                app = create_app(legacy, self.baseline.app["bot"])
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://replica") as replica:
                    recovered = await replica.post("/session/review?categoryType=P4", headers=AUTH, json=body)
            else:
                recovered = await self.bridge.post(url, headers=AUTH, json=body)
            replayed = await self.bridge.post(url, headers=AUTH, json=body)
        self.assertEqual((failed.status_code, failed.json()), (500, {"error": "failed_to_post"}))
        expected = {**REVIEW, "sessionNo": session_no, "autoNext": {
            "ok": True, "threadId": 32, "sessionNo": 10,
        }}
        self.assertEqual((recovered.status_code, recovered.json()), (200, expected))
        self.assertEqual((replayed.status_code, replayed.json()), (200, expected))
        self.assertEqual(remote.attempts, ["publish", "close", "auto_next"])
