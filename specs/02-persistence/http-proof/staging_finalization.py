"""Four verified Discord writes for the full, synthetic staging review."""

import asyncio

from discord_ingestion import CapturedThread
from recovery import intent_digest
from staging_publication import StagingPublicationError, publish_and_recover


def materialize_steps(formatter, *, category, session_no, map_code, digest):
    parts = formatter.build_review_parts_from_export_payload_v1(category_code=category, items=[{
        "mapcode": map_code,
        "author": "Staging fixture",
        "decision": "left_as_is",
        "review": "Synthetic review for multipart recovery.",
    }])
    posts = formatter.build_review_posts(category_code=category, session_no=session_no,
                                         parts=parts, reviewer_name="Map System Hub staging", max_chars=300)
    if len(posts) != 2 or any(post.file_bytes for post in posts):
        raise StagingPublicationError("O ensaio exige duas mensagens de revisão de texto.")
    payloads = {
        "publish": posts[0].content,
        "publish_2": posts[1].content,
        "close": f"Session #{session_no} finished",
        "auto_next": f"Session #{session_no + 1} started",
    }
    steps = {}
    for step, payload in payloads.items():
        marker = f"[map-hub staging finalize {digest} {step}]"
        steps[step] = (marker, f"{payload}\n\n{marker}")
    return steps


async def finalize_fixture(thread, *, ingestor, snapshots, journal_factory, formatter, collector,
                           session_no, map_code, report):
    binding = ingestor.binding
    category = collector.normalize_category_code(binding.category)
    digest = intent_digest({"kind": "staging-multipart-review-v1", "guild": binding.guild,
                            "thread": binding.thread, "category": category,
                            "session": session_no, "code": map_code})
    steps = materialize_steps(formatter, category=category, session_no=session_no, map_code=map_code,
                              digest=digest)
    messages = [entry async for entry in thread.history(limit=5001, oldest_first=False)]
    if len(messages) > 5000:
        raise StagingPublicationError("A thread de teste excedeu a janela de histórico.")

    def trusted(entry):
        return entry.author.id == binding.bot_user

    ordered = sorted(messages, key=lambda entry: entry.id)
    starts = [entry.id for entry in ordered if trusted(entry)
              and entry.content.splitlines()[:1] == [f"Session #{session_no} started"]]
    if len(starts) != 1:
        raise StagingPublicationError("Não há um único marcador de início para a sessão de revisão.")
    start_id = starts[0]
    past_start = [entry for entry in ordered if entry.id >= start_id]
    following = [entry for entry in past_start[1:] if trusted(entry) and collector.is_start_marker(entry.content)]
    if following and (len(following) != 1 or following[0].content != steps["auto_next"][1]):
        raise StagingPublicationError("Outra sessão já está ativa na thread de teste.")
    ends = [entry for entry in past_start if trusted(entry) and collector.is_end_marker(entry.content)]
    if ends and (len(ends) != 1 or ends[0].content != steps["close"][1]):
        raise StagingPublicationError("A sessão foi encerrada fora deste ensaio.")
    if following and (not ends or ends[0].id >= following[0].id):
        raise StagingPublicationError("Os marcadores não confirmam a ordem da finalização.")

    old_messages = [entry for entry in past_start if not following or entry.id < following[0].id]
    old_view = CapturedThread(thread, old_messages)
    export = await collector.collect_session_maps(thread=old_view, category_code=category,
                                                  bot_user_id=binding.bot_user)
    if not any(entry["mapCode"] == map_code and not entry["ignored"] for entry in export["maps"]):
        raise StagingPublicationError("O mapa sintético não está na sessão selecionada.")
    # Seed the older managed identity on a fresh disposable database, even on a retry.
    await ingestor.ingest(old_view)
    journal = await asyncio.to_thread(journal_factory)
    saved = await asyncio.to_thread(journal.lookup_http, digest)
    if saved == "conflict":
        raise StagingPublicationError("A sessão já tem outra intenção de publicação.")
    if isinstance(saved, dict):
        return {**saved, "sendAttempts": 0, "aggregateReplayed": True}

    send_attempts = 0
    for step, (marker, content) in steps.items():
        recovered = await publish_and_recover(
            thread, journal_factory, bot_id=binding.bot_user, start_id=start_id,
            marker=marker, content=content, digest=digest, step=step,
            recover_only=(bool(ends) if step in {"publish", "publish_2", "close"} else bool(following)),
        )
        send_attempts += recovered["sendAttempts"]
        report({"phase": step, **recovered})
        if step == "close" and not following:
            await ingestor.ingest(thread)
            if await asyncio.to_thread(snapshots.read, category) is not None:
                raise StagingPublicationError("A ingestão não confirmou o encerramento.")
    await ingestor.ingest(thread)
    current = await asyncio.to_thread(snapshots.read, category)
    if (current is None or current["sessionNo"] != session_no + 1
            or current["threadId"] != binding.thread or (not following and current["maps"])):
        raise StagingPublicationError("A próxima sessão não foi confirmada na mesma thread.")
    result = {"sessionNo": session_no, "nextSessionNo": current["sessionNo"],
              "reviewParts": 2, "verifiedSteps": 4}
    persisted = await asyncio.to_thread(journal.finish_http, digest, result, auto_next=True, multipart=True)
    if persisted != result:
        raise StagingPublicationError("A finalização não tem todos os comprovantes.")
    return {**persisted, "sendAttempts": send_attempts, "aggregateReplayed": False,
            "nextMapCount": len(current["maps"])}
