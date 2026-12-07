"""Unchanged Reviewer frontend calls over a synthetic native IPC boundary."""

import asyncio
from pathlib import Path
import shutil
from types import SimpleNamespace
import unittest

from aiohttp import web
from aiohttp.test_utils import TestServer

from test_http import AUTH, BASELINE_ONLY, HttpTests as _HttpTests


@unittest.skipIf(BASELINE_ONLY or not shutil.which("node"), "Requires Node.js and the FastAPI bridge")
class DesktopProbe(unittest.IsolatedAsyncioTestCase):
    # Reuse the differential suite's fixture setup without collecting its test methods.
    asyncSetUp = _HttpTests.asyncSetUp

    async def test_unchanged_typescript_uses_fixture_api(self):
        from httpx import AsyncClient

        source = Path(__file__).resolve().parents[4] / "map-system-legacy/map-reviewer/src/app/tauri.ts"
        map_data = SimpleNamespace(xml="<C/>", map_type="P4", maker="Mapper")
        unknown_category = SimpleNamespace(xml="<C/>", map_type="", maker="Mapper")
        self.fakes["fetch_map"].side_effect = lambda code: (
            map_data if code == "@123456" else unknown_category)
        self.fakes["collect_session_maps"].return_value = {
            "category": "P4", "threadId": 9007199254740993, "collectedAt": "fixture",
            "limitPerUser": 3, "maps": [{"submitter": "Mapper", "mapCode": "@123456",
                                        "ignored": False, "reason": None}],
        }
        bot = self.baseline.app["bot"]
        member = bot.get_guild.return_value.get_member.return_value

        async def invoke(request):
            invocation = await request.json()
            name, args = invocation["command"], invocation["args"]
            api = backends[request.match_info["backend"]]
            if name == "fetch_session_api":
                response = await api.get("/session", params={"categoryType": args["categoryType"]}, headers=AUTH)
                data = response.json()
                data["threadId"] = str(data["threadId"])
                return web.json_response({"value": {"ok": response.is_success,
                                                    "status": response.status_code, "data": data}})
            if name == "validate_auth_token":
                token = args["token"]
                if token == "fixture-no-avatar":
                    member.display_avatar = None
                    token = "fixture-user"
                response = await api.get("/auth", params={"token": token})
                data = response.json()
                value = {"ok": False, "status": response.status_code, "error": "invalid_response"}
                if data.get("ok") is True and isinstance(data["user"]["avatar"], str):
                    user = data["user"]
                    user["id"] = str(user["id"])
                    for role in user["roles"]:
                        role["id"] = str(role["id"])
                    record = data["record"]
                    data["record"] = {"guildId": str(record["guild_id"]), "createdAt": record["created_at"]}
                    value = {"ok": True, "status": response.status_code, "data": data}
                return web.json_response({"value": value})
            if name == "submit_session_review_api":
                self.assertEqual((args["votecrew"], args["postAsPrivate"]), (False, True))
                payload = {**args["payload"], "userToken": args["token"], "postAsPrivate": True}
                response = await api.post(f"/session/{args['categoryType']}/review", headers=AUTH, json=payload)
                self.fakes["post_review_results_and_close_thread"].assert_awaited()
                self.assertEqual(self.fakes["post_review_results_and_close_thread"].await_args.kwargs[
                    "reviewer_name"], "Private Member")
                return web.json_response({"value": {"ok": response.is_success,
                                                    "status": response.status_code, "body": response.text}})
            if name == "create_discussion_api":
                response = await api.post("/discussion",
                    headers={"Authorization": f"Bearer {args['token']}"},
                    json={"mapCode": args["mapCode"], "category": args["categoryType"],
                          "discType": args["discType"], "notify": args["notify"]})
                # Rust's Option<String> on thread_id does not use the numeric-ID deserializer.
                data = response.json()
                self.assertTrue(data["ok"])
                self.assertIsInstance(data["threadId"], int)
                return web.json_response({"value": {"ok": False, "status": response.status_code,
                                                    "error": "invalid_response"}})
            code = args["mapCode"].lstrip("@")
            if name == "fetch_live_map_image_url":
                response = await api.get(f"/map/{code}/image", params={"format": "url"})
                return web.json_response({"value": response.text.strip()})
            self.assertEqual(name, "fetch_live_map_info")
            response = await api.get(f"/map/@{code}")
            data = response.json()
            if not isinstance(data["content"]["category"], str):
                return web.json_response({"rejection": "invalid live map JSON"})
            return web.json_response({"value": data})

        app = web.Application()
        baseline_http = AsyncClient(base_url=str(self.baseline.make_url("/")), trust_env=False)
        self.addAsyncCleanup(baseline_http.aclose)
        backends = {"legacy": baseline_http, "bridge": self.bridge}
        app.router.add_post("/{backend}/invoke", invoke)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        for backend in backends:
            with self.subTest(backend=backend):
                member.display_avatar = SimpleNamespace(url="https://example.invalid/avatar.png")
                process = await asyncio.create_subprocess_exec(
                    "node", str(Path(__file__).with_name("desktop_probe.mjs")), str(source),
                    str(server.make_url(f"/{backend}/invoke")),
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                )
                try:
                    out, error = await asyncio.wait_for(process.communicate(), timeout=20)
                finally:
                    if process.returncode is None:
                        process.kill()
                        await process.wait()
                self.assertEqual(process.returncode, 0, error.decode(errors="replace"))
                self.assertIn(b"PASS unchanged TypeScript wrapper", out)


# unittest's module discovery collects imported TestCase classes as well.
del _HttpTests
