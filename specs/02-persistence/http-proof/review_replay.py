"""Opt-in HTTP response replay for explicitly identified direct review proofs."""

import asyncio
import hmac

from aiohttp import web

from recovery import intent_digest
from review_access import ReviewAccessDenied, positive_id


def replay_response(saved):
    return web.Response(status=saved["status"], body=bytes.fromhex(saved["body"]),
                        headers={"Content-Type": saved["content_type"]})


class ReviewReplay:
    def __init__(self, *, service_token, normalize_category, bind, is_active, invoke, auto_next=True,
                 reviewer_authorizer=None):
        if not service_token:
            raise ValueError("Replay proof requires a service token")
        self.authorization = f"Bearer {service_token}".encode()
        self.normalize_category = normalize_category
        self.bind = bind
        self.is_active = is_active
        self.invoke = invoke
        self.auto_next = auto_next
        self.reviewer_authorizer = reviewer_authorizer

    async def __call__(self, request, handler):
        supplied = (request.headers.get("Authorization") or "").strip().encode()
        if not hmac.compare_digest(supplied, self.authorization):
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            payload = await request.json()
        except (ValueError, LookupError):
            return web.json_response({"error": "invalid_json"}, status=400)
        if not isinstance(payload, dict):
            return web.json_response({"error": "invalid_payload"}, status=400)
        if payload.get("schemaVersion") != 1:
            return web.json_response({"error": "unsupported_schema",
                                      "schemaVersion": payload.get("schemaVersion")}, status=400)
        if payload.get("votecrew"):
            return web.json_response({"error": "unsupported_replay_stage"}, status=400)
        if not isinstance(payload.get("items"), list):
            return web.json_response({"error": "missing_items"}, status=400)

        session = payload.get("session") if isinstance(payload.get("session"), dict) else {}
        session_no = positive_id(session.get("sessionNo"), 2**31 - 1)
        thread_id = positive_id(session.get("threadId"), 2**63 - 1)
        if not session_no or not thread_id:
            return web.json_response({"error": "missing_stable_session_identity"}, status=400)
        raw = (request.match_info.get("category") or session.get("category") or payload.get("category")
               or payload.get("categoryType") or request.query.get("categoryType") or "")
        category = self.normalize_category(str(raw))
        if not category:
            return web.json_response({"error": "missing_category"}, status=400)
        if self.reviewer_authorizer is not None:
            try:
                actor = await self.reviewer_authorizer.authorize(payload.get("userToken"),
                                                                 session.get("reviewerUserId"))
            except ReviewAccessDenied as error:
                return web.json_response({"error": error.code}, status=error.status)
            session["reviewerUserId"] = str(actor)
            for field in ("userToken", "reviewer", "reviewerName"):
                payload.pop(field, None)
        auto_next = self.auto_next and str(request.query.get("autoNext") or "").strip().lower() not in {
            "0", "false", "no", "n", "off",
        }
        normalized = {**payload, "session": {**session, "category": category,
                                              "sessionNo": session_no, "threadId": thread_id}}
        for alias in ("category", "categoryType"):
            normalized.pop(alias, None)
        digest = intent_digest({"payload": normalized, "auto_next": auto_next})
        try:
            journal = await asyncio.to_thread(self.bind, category=category, session_no=session_no,
                                              thread_id=thread_id)
        except LookupError:
            return web.json_response({"error": "no_matching_session"}, status=409)
        existing = await asyncio.to_thread(journal.lookup_http, digest)
        if existing == "conflict":
            return web.json_response({"error": "publication_conflict"}, status=409)
        if isinstance(existing, dict):
            return replay_response(existing)
        if not await self.is_active(category, session_no, thread_id):
            return web.json_response({"error": "session_is_not_active"}, status=409)
        outcome = await asyncio.to_thread(journal.begin_http, digest)
        if outcome == "conflict":
            return web.json_response({"error": "publication_conflict"}, status=409)
        if outcome == "replay":
            return replay_response(await asyncio.to_thread(journal.lookup_http, digest))

        response = await self.invoke(handler, request, journal, digest, auto_next)
        if response.status != 200:
            return response
        saved = {"status": response.status, "body": response.body.hex(),
                 "content_type": response.headers["Content-Type"]}
        committed = await asyncio.to_thread(journal.finish_http, digest, saved, auto_next=auto_next)
        if not isinstance(committed, dict):
            return web.json_response({"error": "publication_response_unconfirmed"}, status=503)
        return replay_response(committed)
