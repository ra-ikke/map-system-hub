"""Exercise fixture creation without Discord credentials or networking."""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock

import discord

from bootstrap_staging_thread import prepare


async def history(items):
    for item in items:
        yield item


class StagingBootstrapTests(IsolatedAsyncioTestCase):
    async def test_creates_once_and_reuses_bot_marker(self):
        bot = SimpleNamespace(id=9)
        messages = []
        thread = Mock(spec=discord.Thread, id=41, parent_id=21)
        thread.history = lambda **_: history(messages)

        async def write_marker(content, **_):
            entry = SimpleNamespace(id=42, author=bot, content=content)
            messages.append(entry)
            return entry
        thread.send = AsyncMock(side_effect=write_marker)
        panel = SimpleNamespace(id=41, author=bot, content="Map System Hub staging fixture [P4]",
                                create_thread=AsyncMock(return_value=thread))
        panels = []
        channel = Mock(spec=discord.TextChannel, id=21, guild=SimpleNamespace(id=11))
        channel.history = lambda **_: history(panels)

        async def write_panel(*_, **__):
            panels.append(panel)
            messages.append(panel)
            return panel
        channel.send = AsyncMock(side_effect=write_panel)

        async def fetch(number):
            if number == channel.id:
                return channel
            if not panel.create_thread.await_count:
                raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "fixture")
            return thread
        client = SimpleNamespace(user=bot, fetch_channel=AsyncMock(side_effect=fetch))
        args = SimpleNamespace(test_guild_id=11, channel_id=21, category="4", samples=3, interval=30)

        with self.assertRaisesRegex(ValueError, "outro servidor"):
            await prepare(client, SimpleNamespace(**{**vars(args), "test_guild_id": 99}))
        channel.send.assert_not_awaited()
        first = await prepare(client, args)
        second = await prepare(client, args)
        third = await prepare(client, SimpleNamespace(**vars(args), thread_id=41))
        self.assertEqual(vars(first), vars(second))
        self.assertEqual(vars(first), vars(third))
        self.assertEqual((first.test_guild_id, first.thread_id, first.bot_id), (11, 41, 9))
        channel.send.assert_awaited_once()
        panel.create_thread.assert_awaited_once()
        thread.send.assert_awaited_once()
        self.assertEqual(messages[1].content, "Session #1 started")

    async def test_creates_forum_fixture_and_resumes_existing_post(self):
        bot = SimpleNamespace(id=9)
        marker = SimpleNamespace(id=44, author=bot, content="Session #1 started")
        thread = Mock(spec=discord.Thread, id=44, parent_id=22)
        thread.history = lambda **_: history([marker])
        thread.send = AsyncMock()
        forum = Mock(spec=discord.ForumChannel, id=22, guild=SimpleNamespace(id=11))
        forum.create_thread = AsyncMock(return_value=SimpleNamespace(thread=thread, message=marker))
        client = SimpleNamespace(user=bot, fetch_channel=AsyncMock(side_effect=[forum, forum, thread]))
        args = SimpleNamespace(test_guild_id=11, channel_id=22, category="P4", samples=3, interval=30)
        created = await prepare(client, args)
        resumed = await prepare(client, SimpleNamespace(**vars(args), thread_id=44))
        self.assertEqual(vars(created), vars(resumed))
        self.assertEqual((created.channel_id, created.thread_id, created.panel_id), (22, 44, 44))
        forum.create_thread.assert_awaited_once()
        thread.send.assert_not_awaited()

    async def test_explicit_seed_appends_once_and_respects_a_closed_session(self):
        bot = SimpleNamespace(id=9)
        player = SimpleNamespace(id=10)
        original = SimpleNamespace(id=44, author=player, content="Earlier fixture notes")
        messages = [original]
        thread = Mock(spec=discord.Thread, id=44, parent_id=22)
        thread.history = lambda *, limit, oldest_first: history(
            (messages if oldest_first else list(reversed(messages)))[:limit])

        async def append_marker(content, **_):
            entry = SimpleNamespace(id=45, author=bot, content=content)
            messages.append(entry)
            return entry

        thread.send = AsyncMock(side_effect=append_marker)
        forum = Mock(spec=discord.ForumChannel, id=22, guild=SimpleNamespace(id=11))
        client = SimpleNamespace(user=bot, fetch_channel=AsyncMock(side_effect=lambda number: forum if number == 22 else thread))
        args = SimpleNamespace(test_guild_id=11, channel_id=22, thread_id=44, category="P4", samples=3, interval=30)

        with self.assertRaisesRegex(ValueError, "já tem mensagens"):
            await prepare(client, args)
        thread.send.assert_not_awaited()
        args.seed_existing_thread = True
        first = await prepare(client, args)
        resumed = await prepare(client, args)
        self.assertIs(messages[0], original)
        self.assertEqual((first.panel_id, resumed.panel_id), (45, 45))
        thread.send.assert_awaited_once()
        messages.append(SimpleNamespace(id=46, author=bot, content="Session #1 finished"))
        with self.assertRaisesRegex(ValueError, "encerrou"):
            await prepare(client, args)
        thread.send.assert_awaited_once()
