"""Expose the existing synthetic FastAPI fixture on a local port for native smoke tests."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

from aiohttp import ClientSession, web
from httpx import ASGITransport, AsyncClient
from unittest.mock import patch

from bridge import create_app
from identity_fixture import configure_identity
from test_http import HttpTests, legacy


class TauriFixture(HttpTests):
    async def serve_fixture(self):
        member = self.baseline.app["bot"].get_guild.return_value.get_member.return_value
        member.display_avatar = SimpleNamespace(url=f"http://127.0.0.1:{self.port}/asset.png")
        self.fakes["draw_map_url"].return_value = f"http://127.0.0.1:{self.port}/asset.png"
        report = asyncio.get_running_loop().create_future()
        original_resolver = self.fakes["_resolve_user_from_token"]

        async def resolve(bot, token):
            if token == "fixture-no-avatar":
                user, record, error = await original_resolver(bot, "fixture-user")
                return user, {**record, "guild_id": None}, error
            return await original_resolver(bot, token)

        self.enterContext(patch.object(legacy, "_resolve_user_from_token", new=resolve))
        identity = replay = verify_identity = None
        if self.query is not None:
            identity, replay, verify_identity = await configure_identity(self, self.query)
        bridge = AsyncClient(
            transport=ASGITransport(app=create_app(legacy, self.baseline.app["bot"],
                                                    reviewer_compat=self.reviewer_compat,
                                                    session_snapshot=identity, review_replay=replay)),
            base_url="http://fixture",
        )
        self.addAsyncCleanup(bridge.aclose)

        async def forward(request):
            if request.path == "/updates/latest.json":
                return web.Response(status=204)
            if request.path == "/mapInfo/":
                return web.json_response({"error": False, "data": []})
            if request.path == "/asset.png":
                return web.Response(status=204)
            # Only legacy paths are served; none of the requests is proxied outside this process.
            headers = {name: value for name, value in request.headers.items()
                       if name.lower() in {"authorization", "content-type"}}
            response = await bridge.request(request.method, request.rel_url.raw_path_qs,
                                            headers=headers, content=await request.read())
            return web.Response(status=response.status_code, body=response.content,
                                headers={"Content-Type": response.headers.get("content-type", "text/plain")})

        def smoke_headers(request):
            origin = request.headers.get("Origin")
            if origin not in {"http://tauri.localhost", "https://tauri.localhost", "tauri://localhost"}:
                raise web.HTTPForbidden()
            return {"Access-Control-Allow-Origin": origin}

        async def smoke_result(request):
            headers = smoke_headers(request)
            if not report.done():
                report.set_result(json.loads(await request.text()))
            return web.Response(status=204, headers=headers)

        async def smoke_mode(request):
            return web.json_response({"reviewerCompat": self.reviewer_compat, "sessionIdentity": identity is not None},
                                     headers=smoke_headers(request))

        app = web.Application(client_max_size=2 * 1024 ** 2)
        app.router.add_get("/smoke-mode", smoke_mode)
        app.router.add_post("/smoke-result", smoke_result)
        app.router.add_route("*", "/{path:.*}", forward)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        await web.TCPSite(runner, "127.0.0.1", self.port).start()
        if self.verify_only:
            base = f"http://127.0.0.1:{self.port}"
            async with ClientSession(trust_env=False) as client:
                async with client.get(base + "/auth?token=fixture-user") as auth:
                    self.assertEqual(auth.status, 200)
                    self.assertIsInstance((await auth.json())["user"]["avatar"], str)
                async with client.get(base + "/session/P4",
                                      headers={"Authorization": "Bearer fixture-service"}) as session:
                    self.assertEqual(session.status, 200)
                    self.assertEqual((await session.json())["category"], "P4")
                async with client.get(base + "/mapInfo/") as maps:
                    self.assertEqual(await maps.json(), {"error": False, "data": []})
                async with client.get(base + "/updates/latest.json") as updates:
                    self.assertEqual(updates.status, 204)
            return
        if self.exe:
            binary = self.exe.resolve(strict=True)
            staged = next((parent for parent in binary.parents
                           if parent.name.startswith("tauri-proof-") and parent.parent.name == ".phase01-runtime"), None)
            if staged is None:
                raise ValueError("Smoke binary must be in a staged Reviewer directory")
            env = {name: value for name, value in os.environ.items()
                   if not name.startswith("SESSION_API_") and name not in {"DISCORD_TOKEN", "RUST_LOG"}}
            env.update(SESSION_API_BASE_URL=f"http://127.0.0.1:{self.port}",
                       SESSION_API_TOKEN="fixture-service",
                       WEBVIEW2_USER_DATA_FOLDER=str(staged / "webview-fixture"))
            process = await asyncio.create_subprocess_exec(str(binary), cwd=staged, env=env)
            try:
                result = await asyncio.wait_for(report, timeout=45)
                expected = {key: True for key in ("frontendMounted", "auth", "invalidToken",
                                                  "missingAvatar", "session", "discussion",
                                                  "uncategorizedMap", "mapImage")}
                if verify_identity is not None:
                    expected.update(exportedSessionIdentity=True, legacyExportOmitsIdentity=True,
                                    reviewReplay=True, sessionAdvancedOnSameThread=True,
                                    mapsMatchSessionSnapshots=True)
                self.assertEqual(result, {**expected, "reviewerCompat": self.reviewer_compat})
                self.fakes["create_discussion"].assert_awaited_once()
                if verify_identity is not None:
                    await asyncio.to_thread(verify_identity)
                print("PASS native Tauri webview smoke: " + ", ".join(result), flush=True)
            finally:
                if process.returncode is None:
                    process.terminate()
                    await process.wait()
            return
        print(json.dumps({"fixture": f"http://127.0.0.1:{self.port}"}), flush=True)
        await asyncio.Event().wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18765)
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--reviewer-compat", action="store_true")
    parser.add_argument("--pg-bin", type=Path, help="Run the session identity proof against disposable PostgreSQL")
    args = parser.parse_args()

    def exercise(query=None):
        fixture = TauriFixture("serve_fixture")
        fixture.port, fixture.verify_only = args.port, args.verify_only
        fixture.exe = args.exe
        fixture.reviewer_compat = args.reviewer_compat
        fixture.query = query
        if not unittest.TextTestRunner().run(unittest.TestSuite([fixture])).wasSuccessful():
            raise SystemExit(1)

    if args.pg_bin:
        if not args.exe:
            parser.error("--pg-bin requires the staged session-identity executable")
        sys.path.append(str(Path(__file__).resolve().parents[1]))
        from run_proof import run
        run(args.pg_bin.resolve(), exercise)
    else:
        exercise()
