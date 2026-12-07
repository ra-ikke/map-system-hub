"""In-process characterization of the read-only legacy API using real aiohttp."""
import asyncio
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from aiohttp import __version__ as aiohttp_version
from aiohttp.test_utils import make_mocked_request
import discord

legacy = Path(__file__).resolve().parents[3] / "map-system-legacy" / "xero-3"
sys.dont_write_bytecode = True
sys.path.append(str(legacy))
# Disable dotenv and give config only synthetic settings before importing legacy code.
os.environ.update(PYTHON_DOTENV_DISABLED="1", DISCORD_TOKEN="fixture-only",
                  PRIVATE_SERVER_IDS="123")
from app import session_api as api
from helpers import session_export as sessions


class Contracts(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        env = patch.dict(os.environ, {"SESSION_API_ENABLED": "1",
                                      "SESSION_API_TOKEN": "fixture-service-token"})
        env.start()
        self.addCleanup(env.stop)
        self.bot = SimpleNamespace(user=SimpleNamespace(id=11))
        with patch.object(api.web, "TCPSite") as site:
            site.return_value.start = AsyncMock()
            runner = await api.start_session_api(self.bot)
        self.addAsyncCleanup(runner.cleanup)
        self.app = runner.app

    async def call(self, method, path, *, headers=None, payload=None):
        request = make_mocked_request(method, path, headers=headers, app=self.app)
        match = await self.app.router.resolve(request)
        match.add_app(self.app)
        request._match_info = match
        with patch.object(type(request), "json", new=AsyncMock(return_value=payload)):
            return await match.handler(request)

    async def test_all_routes(self):
        actual = {(route.method, route.resource.canonical)
                  for route in self.app.router.routes() if route.method != "HEAD"}
        self.assertEqual(actual, {
            ("GET", "/session"), ("GET", "/session/{category}"), ("GET", "/auth"),
            ("GET", "/map/{mapcode}"), ("GET", "/map/{mapcode}/image"),
            ("POST", "/session/review"), ("POST", "/session/{category}/review"),
            ("POST", "/discussion"),
        })

    async def test_session_auth_and_category_alias_precedence(self):
        auth = {"Authorization": "Bearer fixture-service-token"}
        with patch.object(api, "_find_current_thread_id", new_callable=AsyncMock) as find:
            find.return_value = None
            denied = await self.call("GET", "/session/4")
            self.assertEqual((denied.status, json.loads(denied.body)), (401, {"error": "unauthorized"}))
            find.assert_not_called()
            for path in ("/session/4?categoryType=5", "/session?categoryType=4&category=5"):
                result = await self.call("GET", path, headers=auth)
                self.assertEqual((result.status, json.loads(result.body)),
                                 (404, {"error": "no_active_session", "category": "P4"}))
                find.assert_awaited_with(self.bot, category_code="P4")

    async def test_review_aliases_reject_unsupported_schema(self):
        for path in ("/session/review", "/session/P4/review"):
            result = await self.call("POST", path, headers={"Authorization": "Bearer fixture-service-token"},
                                     payload={"schemaVersion": 2})
            self.assertEqual((result.status, json.loads(result.body)),
                             (400, {"error": "unsupported_schema", "schemaVersion": 2}))

    async def test_user_token_precedence_and_distinct_errors(self):
        with patch.object(api, "_resolve_user_from_token", new_callable=AsyncMock) as resolve:
            resolve.return_value = (None, None, "invalid_token")
            for method, path, status in (("GET", "/auth", 404), ("POST", "/discussion", 401)):
                result = await self.call(method, path + "?token=fixture-query",
                                         headers={"Authorization": "Bearer fixture-header"})
                resolve.assert_awaited_with(self.bot, "fixture-query")
                self.assertEqual((result.status, json.loads(result.body)),
                                 (status, {"error": "invalid_token"}))

    async def test_map_metadata_and_both_image_formats(self):
        map_data = SimpleNamespace(xml="<C/>", map_type="", maker="Fixture")
        url = "https://example.invalid/fixture.png"
        with (patch.object(api, "fetch_map", new=AsyncMock(return_value=map_data)),
              patch.object(api, "draw_map_url", new=AsyncMock(return_value=url)),
              patch.object(api, "draw_map_png", new=AsyncMock(return_value=b"fixture-png"))):
            metadata = await self.call("GET", "/map/123456")
            png = await self.call("GET", "/map/123456/image")
            plain = await self.call("GET", "/map/123456/image?format=url")
        self.assertEqual(metadata.status, 200)
        self.assertEqual(json.loads(metadata.body)["content"],
                         {"map": "@123456", "author": "Fixture", "category": None, "xml": "<C/>"})
        self.assertEqual((png.status, png.content_type, png.body), (200, "image/png", b"fixture-png"))
        self.assertEqual((plain.status, plain.content_type, plain.text), (200, "text/plain", url))

    async def test_session_recovery_and_duplicate_attribution(self):
        bot = SimpleNamespace(id=11, bot=True)
        first = SimpleNamespace(id=21, bot=False, display_name="First")
        second = SimpleNamespace(id=22, bot=False, display_name="Second")
        data = [(first, "session #8 finished"), (bot, "session #9 started"),
                (first, "@123456"), (first, "@123456"), (second, "@123456")]

        class Thread:
            id = 51

            async def history(self, **kwargs):
                for index, (author, content) in enumerate(data, 1):
                    yield SimpleNamespace(id=index, author=author, content=content)

        thread = Thread()
        state = await sessions.get_session_marker_state(thread=thread, bot_user_id=bot.id)
        self.assertTrue(state["is_active"])
        self.assertEqual(state["last_session_no"], 9)
        exports = await asyncio.gather(*(sessions.collect_session_maps(
            thread=thread, category_code="P4", bot_user_id=bot.id) for _ in range(2)))
        self.assertEqual(exports[0]["maps"], exports[1]["maps"])
        self.assertEqual(exports[0]["maps"], [
            {"submitter": "First", "mapCode": "@123456", "ignored": False, "reason": None},
            {"submitter": "Second", "mapCode": "@123456", "ignored": True, "reason": "Duplicate submission"},
        ])

    async def test_concurrent_review_requests_reach_publication_twice(self):
        # Characterize the handler boundary, without creating Discord messages.
        thread = unittest.mock.Mock(spec=discord.Thread, id=51)
        both_entered = asyncio.Event()
        attempts = []

        async def publish(**kwargs):
            attempts.append(kwargs["session_no"])
            if len(attempts) == 2:
                both_entered.set()
            await asyncio.wait_for(both_entered.wait(), timeout=2)
            return SimpleNamespace(jump_url="https://example.invalid/result")

        with (patch.object(api, "_find_panel_message_and_meta",
                           new=AsyncMock(return_value=(None, {"current_no": 9}))),
              patch.object(api, "get_category_thread", new=AsyncMock(return_value=thread)),
              patch.object(api, "get_session_marker_state", new=AsyncMock(return_value={"is_active": True})),
              patch.object(api, "post_review_results_and_close_thread", new=publish),
              patch.object(api, "_finalize_review_post", new=AsyncMock(return_value={}))):
            requests = (self.call("POST", "/session/P4/review?autoNext=false",
                                  headers={"Authorization": "Bearer fixture-service-token"},
                                  payload={"schemaVersion": 1, "items": []}) for _ in range(2))
            responses = await asyncio.gather(*requests)
        self.assertEqual(attempts, [9, 9])
        self.assertEqual([response.status for response in responses], [200, 200])


if __name__ == "__main__":
    print(f"discord.py {discord.__version__}, aiohttp {aiohttp_version}", flush=True)
    unittest.main(verbosity=2)
