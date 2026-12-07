"""Run the one-message recovery check in an explicitly preselected Discord test thread."""

import argparse
import asyncio
import json
import os
from pathlib import Path

import discord

from discord_ingestion import DiscordIngestion, INGESTION_SCHEMA, ThreadBinding
from postgres_journal import PostgresJournal, SCHEMA
from recovery import intent_digest
from run_staging_ingestion import run, session_export
from session_snapshot import PostgresSnapshot, SNAPSHOT_SCHEMA
from staging_finalization import finalize_fixture
from staging_publication import (
    StagingPublicationError, publish_and_recover, require_publication_permissions, review_message,
)

from helpers import submission_facade


async def execute(query, args, token):
    binding = ThreadBinding(args.test_guild_id, args.channel_id, args.thread_id,
                            args.panel_id, args.bot_id, args.category)
    category = session_export.normalize_category_code(binding.category)
    async with discord.Client(intents=discord.Intents.none()) as client:
        await client.login(token)
        if client.user is None or client.user.id != binding.bot_user:
            raise StagingPublicationError("A credencial não pertence ao bot de teste selecionado.")
        guild = await client.fetch_guild(binding.guild)
        member = await guild.fetch_member(binding.bot_user)
        parent = await guild.fetch_channel(binding.channel)
        checks = require_publication_permissions(parent.permissions_for(member))
        print(json.dumps({"phase": "permissions", **checks}), flush=True)
        thread = await client.fetch_channel(binding.thread)
        if (not isinstance(thread, discord.Thread) or thread.type != discord.ChannelType.public_thread
                or thread.archived or thread.locked):
            raise StagingPublicationError("Use a thread pública, aberta e desbloqueada da homologação.")
        if (thread.guild.id, thread.parent_id, thread.id) != (binding.guild, binding.channel, binding.thread):
            raise StagingPublicationError("A thread não pertence ao servidor e canal de teste informados.")
        ingestor = DiscordIngestion(query, session_export, binding)
        snapshots = PostgresSnapshot(query, binding.guild)

        def journal():
            return PostgresJournal(query, guild_id=binding.guild, category=category, session_no=args.session_no,
                                   thread_id=binding.thread, stage="direct")

        if args.finalize_fixture:
            result = await finalize_fixture(
                thread, ingestor=ingestor, snapshots=snapshots, journal_factory=journal,
                formatter=submission_facade, collector=session_export, session_no=args.session_no,
                map_code=args.map_code, report=lambda event: print(json.dumps(event), flush=True),
            )
            print(json.dumps({"phase": "finalization", **result}), flush=True)
            return

        if await ingestor.ingest(thread) != "applied":
            raise StagingPublicationError("Não foi possível confirmar a sessão de teste.")
        current = await asyncio.to_thread(snapshots.read, category)
        if (current is None or current["sessionNo"] != args.session_no
                or not any(entry["mapCode"] == args.map_code and not entry["ignored"] for entry in current["maps"])):
            raise StagingPublicationError("A sessão selecionada ainda não contém o mapa sintético válido.")
        state = await session_export.get_session_marker_state(thread=thread, bot_user_id=binding.bot_user)
        if state["last_session_no"] != args.session_no or not state["is_active"]:
            raise StagingPublicationError("A sessão mudou. Confira os marcadores antes de tentar novamente.")

        digest = intent_digest({"kind": "staging-single-review-v1", "guild": binding.guild,
                                "thread": binding.thread, "category": category,
                                "session": args.session_no, "code": args.map_code})
        marker, content = review_message(submission_facade, category=category, session_no=args.session_no,
                                         map_code=args.map_code, digest=digest)

        result = await publish_and_recover(thread, journal, bot_id=binding.bot_user,
                                           start_id=state["last_start_message_id"], marker=marker,
                                           content=content, digest=digest, recover_only=args.recover_only)
        print(json.dumps({"phase": "publication-recovery", **result}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", required=True, type=Path)
    for name in ("test-guild-id", "channel-id", "thread-id", "panel-id", "bot-id", "session-no"):
        parser.add_argument("--" + name, required=True, type=int)
    parser.add_argument("--category", required=True)
    parser.add_argument("--map-code", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--publish-fixture", action="store_true",
                      help="Authorize one synthetic review message in the selected test thread")
    mode.add_argument("--recover-only", action="store_true",
                      help="Recover an existing synthetic review without sending a message")
    mode.add_argument("--finalize-fixture", action="store_true",
                      help="Authorize two synthetic review messages, a close marker and a next-session marker")
    args = parser.parse_args()
    token = os.environ.get("MAP_HUB_STAGING_DISCORD_TOKEN")
    if not token:
        parser.error("MAP_HUB_STAGING_DISCORD_TOKEN é obrigatório para o bot de teste.")

    def exercise(query):
        query(SNAPSHOT_SCHEMA)
        query(INGESTION_SCHEMA)
        query(SCHEMA)
        asyncio.run(execute(query, args, token))

    try:
        run(args.pg_bin.resolve(), exercise)
    except StagingPublicationError as error:
        parser.exit(1, f"{error}\n")
    except Exception as error:
        status = f" (HTTP {error.status})" if isinstance(error, discord.HTTPException) else ""
        parser.exit(1, f"Staging publication failed: {type(error).__name__}{status}\n")


if __name__ == "__main__":
    main()
