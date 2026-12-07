"""Opt-in Discord marker writes for the explicitly selected staging fixture."""

import json

import discord

from postgres_journal import literal


def phase(query, guild_id, category):
    raw = query(f"""
        SELECT json_build_object('sessionNo', active.session_no, 'isOpen', active.is_open,
                                 'mapCount', jsonb_array_length(projection.maps))
        FROM http_active_session active
        JOIN http_session_projection projection USING (guild_id, category, session_no)
        WHERE active.guild_id = {guild_id} AND active.category = {literal(category)};
    """)
    return json.loads(raw) if raw else None


async def advance_fixture(thread, refresh, report):
    current = await refresh()
    if current is None or current["sessionNo"] not in (1, 2):
        raise ValueError("Fixture must have a trusted session 1 or 2 marker")
    if current["sessionNo"] == 2:
        if not current["isOpen"]:
            raise ValueError("Fixture session 2 is already closed")
        report({"phase": "already-rolled-over", **current})
        return
    if current["mapCount"] < 1:
        raise ValueError("Add a human test map to session 1 before rolling over")
    report({"phase": "before-rollover", **current})
    if current["isOpen"]:
        await thread.send("Session #1 finished", allowed_mentions=discord.AllowedMentions.none())
        current = await refresh()
    if current is None or current["sessionNo"] != 1 or current["isOpen"]:
        raise RuntimeError("Session 1 closure was not observed")
    report({"phase": "closed", **current})
    await thread.send("Session #2 started", allowed_mentions=discord.AllowedMentions.none())
    current = await refresh()
    if current is None or current["sessionNo"] != 2 or not current["isOpen"] or current["mapCount"] != 0:
        raise RuntimeError("Session 2 did not open with an empty map list")
    report({"phase": "new-session", **current})
