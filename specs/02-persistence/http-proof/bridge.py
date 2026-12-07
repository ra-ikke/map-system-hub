"""Isolated FastAPI transport bridge for the legacy aiohttp handlers."""

import json
from typing import Any

from fastapi import FastAPI, Request, Response
from starlette.exceptions import HTTPException
from starlette.responses import PlainTextResponse


BODY_LIMIT = 1024 ** 2
ROUTES = (
    ("GET", "/session", "_handle_get_session"),
    ("GET", "/session/{category}", "_handle_get_session"),
    ("GET", "/auth", "_handle_get_auth"),
    ("GET", "/map/{mapcode}", "_handle_get_map"),
    ("GET", "/map/{mapcode}/image", "_handle_get_map_image"),
    ("POST", "/session/review", "_handle_post_review"),
    ("POST", "/session/{category}/review", "_handle_post_review"),
    ("POST", "/discussion", "_handle_post_discussion"),
)


class LegacyRequest:
    def __init__(self, request: Request, bot: Any):
        self.request = request
        self.app = {"bot": bot}
        self.match_info = request.path_params
        # aiohttp's multidict get() returns the first value for repeated keys.
        self.query = {}
        for key, value in request.query_params.multi_items():
            self.query.setdefault(key, value)
        self.headers = request.headers
        self.path_qs = request.url.path
        if request.url.query:
            self.path_qs += "?" + request.url.query

    async def json(self):
        if hasattr(self, "_parsed_json"):
            return self._parsed_json
        body = bytearray()
        async for chunk in self.request.stream():
            if len(body) + len(chunk) > BODY_LIMIT:
                raise ValueError("Legacy request body limit reached")
            body.extend(chunk)
        charset = "utf-8"
        for parameter in self.headers.get("Content-Type", "").split(";")[1:]:
            key, _, value = parameter.strip().partition("=")
            if key.lower() == "charset":
                charset = value.strip('"')
        self._parsed_json = json.loads(body.decode(charset))
        return self._parsed_json


def reviewer_body(route, status, body):
    if route not in {"/auth", "/discussion", "/map/{mapcode}"}:
        return body
    payload = json.loads(body)
    if not isinstance(payload, dict):
        return body
    if route == "/auth":
        if status >= 400 and "ok" not in payload and isinstance(payload.get("error"), str):
            payload["ok"] = False
        elif status == 200 and payload.get("ok") is True and isinstance(payload.get("user"), dict):
            user = payload["user"]
            if user.get("avatar", "") is not None:
                return body
            user["avatar"] = ""
        else:
            return body
    elif route == "/discussion":
        if status != 200 or payload.get("ok") is not True or type(payload.get("threadId")) is not int:
            return body
        payload["threadId"] = str(payload["threadId"])
    else:
        content = payload.get("content")
        if status != 200 or not isinstance(content, dict) or content.get("category", "") is not None:
            return body
        content["category"] = ""
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def create_app(handlers, bot, *, reviewer_compat=False, review_replay=None, session_snapshot=None):
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)

    @app.exception_handler(HTTPException)
    async def router_error(_request, error):
        return PlainTextResponse(f"{error.status_code}: {error.detail}",
                                 status_code=error.status_code, headers=error.headers)

    def endpoint(handler, route):
        async def dispatch(request: Request):
            legacy = LegacyRequest(request, bot)
            if session_snapshot is not None and route in {"/session", "/session/{category}"}:
                result = await session_snapshot(legacy)
            elif review_replay is not None and route in {"/session/review", "/session/{category}/review"}:
                result = await review_replay(legacy, handler)
            else:
                result = await handler(legacy)
            body = result.body or b""
            headers = dict(result.headers)
            if reviewer_compat and result.content_type == "application/json":
                normalized = reviewer_body(route, result.status, body)
                if normalized != body:
                    body = normalized
                    headers["Content-Length"] = str(len(body))
            if request.method == "HEAD":
                headers["Content-Length"] = str(len(body))
                body = b""
            return Response(body, status_code=result.status, headers=headers)
        return dispatch

    for method, path, handler_name in ROUTES:
        methods = ["GET", "HEAD"] if method == "GET" else ["POST"]
        app.add_api_route(path, endpoint(getattr(handlers, handler_name), path), methods=methods)
    return app
