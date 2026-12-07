"""Sample a selected Discord test guild, with optional fixture rollover."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import sys

import discord

from discord_ingestion import DiscordIngestion, INGESTION_SCHEMA, ThreadBinding
from session_snapshot import PostgresSnapshot, SNAPSHOT_SCHEMA
from staging_rollover import advance_fixture, phase

HERE = Path(__file__).resolve().parent
sys.path.extend((str(HERE.parent), str(HERE.parents[3] / "map-system-legacy" / "xero-3")))
sys.dont_write_bytecode = True

from helpers import session_export
from run_proof import run


async def sample(query, args, token):
    binding = ThreadBinding(args.test_guild_id, args.channel_id, args.thread_id,
                            args.panel_id, args.bot_id, args.category)
    reader = PostgresSnapshot(query, binding.guild)
    ingestor = DiscordIngestion(query, session_export, binding)
    category = session_export.normalize_category_code(binding.category)
    previous = None

    def report(data):
        print(json.dumps(data), flush=True)

    async with discord.Client(intents=discord.Intents.none()) as client:
        await client.login(token)
        if client.user is None or client.user.id != binding.bot_user:
            raise ValueError("The staging credential does not identify the selected test bot")
        if getattr(args, "rollover_fixture", False):
            thread = await client.fetch_channel(binding.thread)
            if not isinstance(thread, discord.Thread):
                raise TypeError("Selected staging channel is not a thread")

            async def refresh():
                if await ingestor.ingest(thread) == "no_trusted_start":
                    raise ValueError("Selected thread has no trusted fixture marker")
                return await asyncio.to_thread(phase, query, binding.guild, category)

            await advance_fixture(thread, refresh, report)
        for index in range(args.samples):
            thread = await client.fetch_channel(binding.thread)
            if not isinstance(thread, discord.Thread):
                raise TypeError("Selected staging channel is not a thread")
            visibility = {}
            outcome = await ingestor.ingest(thread, observe=visibility.update)
            current = await asyncio.to_thread(reader.read, category)
            maps = current["maps"] if current else None
            report({"sample": index + 1, "outcome": outcome,
                    "sessionNo": current["sessionNo"] if current else None,
                    "mapCount": len(maps) if maps is not None else 0,
                    "mapListChanged": maps != previous, **visibility})
            previous = maps
            if index + 1 < args.samples:
                await asyncio.sleep(args.interval)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", required=True, type=Path)
    for name in ("test-guild-id", "channel-id", "thread-id", "panel-id", "bot-id"):
        parser.add_argument("--" + name, required=True, type=int)
    parser.add_argument("--category", required=True)
    parser.add_argument("--samples", default=2, type=int)
    parser.add_argument("--interval", default=30, type=int)
    parser.add_argument("--rollover-fixture", action="store_true",
                        help="Explicitly authorize the bot to finish test session 1 and start test session 2")
    args = parser.parse_args()
    if args.samples <= 0 or args.interval < 0:
        parser.error("Specify a positive sample count and a nonnegative interval")
    token = os.environ.get("MAP_HUB_STAGING_DISCORD_TOKEN")
    if not token:
        parser.error("MAP_HUB_STAGING_DISCORD_TOKEN is required for the test bot")

    def exercise(query):
        query(SNAPSHOT_SCHEMA)
        query(INGESTION_SCHEMA)
        asyncio.run(sample(query, args, token))

    try:
        run(args.pg_bin.resolve(), exercise)
    except Exception as error:
        # Do not expose a token, raw Discord payload or database row in staging logs.
        status = f" (HTTP {error.status})" if isinstance(error, discord.HTTPException) else ""
        parser.exit(1, f"Staging ingestion failed: {type(error).__name__}{status}\n")


if __name__ == "__main__":
    main()
