"""Create or resume a synthetic staging thread in a Discord text channel or forum."""

import argparse
import asyncio
from types import SimpleNamespace
import os
from pathlib import Path

import discord

from run_staging_ingestion import INGESTION_SCHEMA, SNAPSHOT_SCHEMA, run, sample, session_export


class SetupError(ValueError):
    """A staging setup error whose message is safe to display."""


async def prepare(client, args):
    channel = await client.fetch_channel(args.channel_id)
    if not isinstance(channel, (discord.TextChannel, discord.ForumChannel)):
        raise SetupError("O ID do canal pai precisa apontar para um canal de texto ou fórum.")
    if channel.guild.id != args.test_guild_id:
        raise SetupError("O canal pai pertence a outro servidor. Confira o ID do servidor de teste.")
    category = session_export.normalize_category_code(args.category)
    if not category:
        raise SetupError("Informe uma categoria, por exemplo P4.")
    title = f"Map System Hub staging fixture [{category}]"
    marker = "Session #1 started"
    bot_id = client.user.id
    panel = None
    thread_id = getattr(args, "thread_id", None)
    seed_existing = getattr(args, "seed_existing_thread", False)
    if seed_existing and thread_id is None:
        raise SetupError("--seed-existing-thread precisa ser usado com --thread-id.")
    if thread_id is not None:
        thread = await client.fetch_channel(thread_id)
    elif isinstance(channel, discord.ForumChannel):
        created = await channel.create_thread(name=f"Hub staging {category}", content=marker,
                                              allowed_mentions=discord.AllowedMentions.none())
        thread, panel = created.thread, created.message
    else:
        # A text thread shares the ID of its parent starter message.
        async for entry in channel.history(limit=50):
            if entry.author.id == bot_id and entry.content == title:
                panel = entry
                break
        if panel is None:
            panel = await channel.send(title, allowed_mentions=discord.AllowedMentions.none())
        try:
            thread = await client.fetch_channel(panel.id)
        except discord.NotFound:
            thread = await panel.create_thread(name=f"Hub staging {category}")
    if not isinstance(thread, discord.Thread) or thread.parent_id != channel.id:
        raise SetupError("A thread informada não pertence ao canal pai selecionado.")
    history_limit = 5000 if seed_existing else 50
    messages = [entry async for entry in thread.history(limit=history_limit, oldest_first=not seed_existing)]
    starter = next((entry for entry in messages
                    if entry.id == thread.id and entry.author.id == bot_id and entry.content == title), None)
    if seed_existing:
        latest = next((entry for entry in messages if entry.author.id == bot_id
                       and (session_export.is_start_marker(entry.content)
                            or session_export.is_end_marker(entry.content))), None)
        if latest is not None and latest.content != marker:
            raise SetupError("O bot já iniciou outra sessão ou encerrou esta. Use outra thread de teste.")
        if latest is None and len(messages) == history_limit:
            raise SetupError("Não foi possível verificar o histórico completo. Use outra thread de teste.")
        start = latest
    else:
        start = next((entry for entry in messages if entry.author.id == bot_id and entry.content == marker), None)
    if start is None and panel is not None and panel.content == marker:
        start = panel
    if start is None:
        if not seed_existing and any(entry is not starter for entry in messages):
            raise SetupError("A thread já tem mensagens. Use uma thread vazia ou autorize --seed-existing-thread.")
        start = await thread.send(marker, allowed_mentions=discord.AllowedMentions.none())
    panel = panel or starter or start
    return SimpleNamespace(test_guild_id=channel.guild.id, channel_id=channel.id, thread_id=thread.id,
                           panel_id=panel.id, bot_id=bot_id, category=category,
                           samples=args.samples, interval=args.interval)


async def open_fixture(args, token):
    async with discord.Client(intents=discord.Intents.none()) as client:
        await client.login(token)
        return await prepare(client, args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-guild-id", required=True, type=int)
    parser.add_argument("--channel-id", required=True, type=int)
    parser.add_argument("--thread-id", type=int, help="Resume a known staging thread in the selected parent")
    parser.add_argument("--seed-existing-thread", action="store_true",
                        help="Explicitly append the test start marker to an existing nonempty thread")
    parser.add_argument("--category", default="P4")
    parser.add_argument("--create-fixture", action="store_true",
                        help="Authorize the two synthetic bot messages and creation of the test thread")
    parser.add_argument("--pg-bin", type=Path)
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--interval", type=int, default=30)
    args = parser.parse_args()
    if not args.create_fixture:
        parser.error("Pass --create-fixture to create or reuse the staging thread")
    if args.samples <= 0 or args.interval < 0:
        parser.error("Specify a positive sample count and a nonnegative interval")
    token = os.environ.get("MAP_HUB_STAGING_DISCORD_TOKEN")
    if not token:
        parser.error("MAP_HUB_STAGING_DISCORD_TOKEN is required for the test bot")
    try:
        binding = asyncio.run(open_fixture(args, token))
        print(f"Thread de teste: https://discord.com/channels/{binding.test_guild_id}/{binding.thread_id}",
              flush=True)
        print(f"IDs: bot={binding.bot_id}, painel={binding.panel_id}, canal={binding.channel_id}", flush=True)
        if args.pg_bin:
            print("Envie @123456 como usuário na thread após a primeira amostra.", flush=True)

            def exercise(query):
                query(SNAPSHOT_SCHEMA)
                query(INGESTION_SCHEMA)
                asyncio.run(sample(query, binding, token))

            run(args.pg_bin.resolve(), exercise)
    except SetupError as error:
        parser.exit(1, f"{error}\n")
    except Exception as error:
        status = f" (HTTP {error.status})" if isinstance(error, discord.HTTPException) else ""
        parser.exit(1, f"Staging setup failed: {type(error).__name__}{status}\n")


if __name__ == "__main__":
    main()
