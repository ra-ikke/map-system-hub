"""One-message publication and lost-acknowledgement recovery in Discord staging."""

import asyncio
import json
import re

import discord

from recovery import intent_digest

class StagingPublicationError(ValueError):
    """A non-sensitive staging failure suitable for operator output."""


def require_publication_permissions(permissions):
    checks = {name: bool(getattr(permissions, name)) for name in
              ("view_channel", "read_message_history", "send_messages_in_threads")}
    denied = [name for name, enabled in checks.items() if not enabled]
    if denied:
        raise StagingPublicationError("Permissões do bot ausentes: " + ", ".join(denied))
    return checks


def review_message(formatter, *, category, session_no, map_code, digest):
    parts = formatter.build_review_parts_from_export_payload_v1(category_code=category, items=[{
        "mapcode": map_code,
        "author": "Staging fixture",
        "decision": "left_as_is",
        "review": "Synthetic review for acknowledgement recovery.",
    }])
    posts = formatter.build_review_posts(category_code=category, session_no=session_no,
                                         parts=parts, reviewer_name="Map System Hub staging")
    if len(posts) != 1 or posts[0].file_bytes:
        raise StagingPublicationError("O ensaio exige exatamente uma mensagem de texto.")
    marker = f"[map-hub staging replay {digest}]"
    content = f"{posts[0].content}\n\n{marker}"
    if len(content) > 2000:
        raise StagingPublicationError("A revisão sintética excede o tamanho de uma mensagem.")
    return marker, content


_SECTION_EMOJI = re.compile(
    r"^(### __)<a?:([A-Za-z0-9_]+):[0-9]+>( (?:Left as is|P1'ed|Will be discussed|Ignored)__)$"
)


def matches_review(expected, observed):
    expected_lines = expected.replace("\r\n", "\n").split("\n")
    observed_lines = observed.replace("\r\n", "\n").split("\n")
    if len(expected_lines) != len(observed_lines):
        return False
    # Discord may render an unavailable custom emoji as its plain shortcode.
    # Limit the fallback to the expected section prefix; the rest must still match.
    return all(
        actual == original or actual == _SECTION_EMOJI.sub(r"\1:\2:\3", original)
        for original, actual in zip(expected_lines, observed_lines)
    )


async def find_receipt(thread, *, bot_id, start_id, marker, content):
    matches = []
    count = 0
    async for message in thread.history(after=discord.Object(id=start_id), limit=5001, oldest_first=True):
        count += 1
        if count > 5000:
            raise StagingPublicationError("Histórico incompleto para verificar uma publicação única.")
        if message.author.id == bot_id and marker in message.content:
            if not matches_review(content, message.content):
                raise StagingPublicationError("O marcador já está vinculado a outro conteúdo.")
            matches.append(int(message.id))
    if len(matches) > 1:
        raise StagingPublicationError("Foram encontradas várias mensagens com o marcador de teste.")
    return matches[0] if matches else None


async def publish_and_recover(thread, journal_factory, *, bot_id, start_id, marker, content, digest,
                              recover_only=False, step="publish"):
    async def observe():
        return await find_receipt(thread, bot_id=bot_id, start_id=start_id, marker=marker, content=content)

    journal = await asyncio.to_thread(journal_factory)
    if not await asyncio.to_thread(journal.register, journal.key, digest):
        raise StagingPublicationError("A etapa já está vinculada a outra intenção.")
    existing = await observe()
    if recover_only and existing is None:
        raise StagingPublicationError("A publicação anterior não foi encontrada. Nenhuma mensagem foi enviada.")
    claimed, stored = await asyncio.to_thread(journal.claim, journal.key, step)
    sent = False
    if claimed and existing is None:
        # The server accepts the message. Deliberately discard the returned receipt.
        nonce = digest[:24] if step == "publish" else intent_digest({"digest": digest, "step": step})[:24]
        await thread.send(content, nonce=nonce, allowed_mentions=discord.AllowedMentions.none())
        sent = True

    worker = await asyncio.to_thread(journal_factory)
    if not await asyncio.to_thread(worker.register, worker.key, digest):
        raise StagingPublicationError("A recuperação encontrou outra intenção.")
    recovery_claim, previous = await asyncio.to_thread(worker.claim, worker.key, step)
    if recovery_claim or previous != stored:
        raise StagingPublicationError("Não foi possível recuperar a etapa original.")
    if sent and previous is not None:
        raise StagingPublicationError("O comprovante do envio já estava registrado.")
    found = await observe()
    if found is None:
        raise StagingPublicationError("Sem confirmação no histórico. O envio não será repetido.")
    receipt = json.dumps({"id": found})
    persisted = await asyncio.to_thread(worker.confirm, worker.key, step, receipt)
    if json.loads(persisted) != {"id": found}:
        raise StagingPublicationError("O comprovante gravado diverge da mensagem observada.")

    replay = await asyncio.to_thread(journal_factory)
    claimed_again, replayed = await asyncio.to_thread(replay.claim, replay.key, step)
    if claimed_again or json.loads(replayed) != {"id": found} or await observe() != found:
        raise StagingPublicationError("A conferência final não confirmou uma única publicação.")
    return {"sendAttempts": int(sent), "simulatedLostAck": sent, "matchingMessages": 1,
            "recovered": True, "receiptReplayed": True}
