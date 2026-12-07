"""Offline Pycord API proof. No gateway connection or HTTP transport."""
import asyncio
import inspect
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

import discord


class SessionView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Respond", custom_id="map_submissions:P4:review_here")
    async def respond(self, button, interaction):
        await interaction.response.send_modal(ReasonModal())


class ReasonModal(discord.ui.Modal):
    def __init__(self):
        super().__init__(title="Reason", custom_id="fixture:reason")
        self.add_item(discord.ui.InputText(label="Reason", required=True))

    async def callback(self, interaction):
        await interaction.response.send_message("Recorded", ephemeral=True)


class PycordProof(unittest.IsolatedAsyncioTestCase):
    async def test_persistent_view_restored_by_stable_component_id(self):
        previous = SessionView()
        restored = SessionView()
        bot = discord.Bot()
        bot.add_view(restored, message_id=101)
        self.assertTrue(previous.is_persistent())
        self.assertIn(restored, bot.persistent_views)
        self.assertEqual(restored.children[0].custom_id, previous.children[0].custom_id)
        delivered = asyncio.Event()

        async def send_modal(modal):
            delivered.set()

        interaction = SimpleNamespace(message=SimpleNamespace(id=101),
                                      response=SimpleNamespace(send_modal=AsyncMock(side_effect=send_modal)))
        bot._connection._view_store.dispatch(2, previous.children[0].custom_id, interaction)
        await asyncio.wait_for(delivered.wait(), timeout=2)
        self.assertIs(interaction.view, restored)
        modal = interaction.response.send_modal.await_args.args[0]
        self.assertIsInstance(modal, ReasonModal)
        self.assertEqual(modal.custom_id, "fixture:reason")
        self.assertTrue(modal.children[0].required)
        reply = SimpleNamespace(response=SimpleNamespace(send_message=AsyncMock()))
        await modal.callback(reply)
        reply.response.send_message.assert_awaited_once_with("Recorded", ephemeral=True)
        restored.stop()
        previous.stop()

    async def test_application_command_and_extension_surface(self):
        bot = discord.Bot()

        @bot.slash_command(name="setup_submissions", guild_ids=[101])
        async def command(ctx):
            await ctx.respond("fixture")

        self.assertEqual(command.name, "setup_submissions")
        self.assertEqual(command.guild_ids, [101])
        self.assertFalse(inspect.iscoroutinefunction(bot.load_extension))
        self.assertFalse(inspect.iscoroutinefunction(bot.add_cog))
        self.assertFalse(hasattr(bot, "tree"))
        ctx = SimpleNamespace(respond=AsyncMock())
        await command.callback(ctx)
        ctx.respond.assert_awaited_once_with("fixture")

    async def test_forum_thread_and_permission_error_surface(self):
        self.assertTrue(inspect.iscoroutinefunction(discord.ForumChannel.create_thread))
        self.assertTrue(inspect.iscoroutinefunction(discord.Thread.edit))
        thread_args = inspect.signature(discord.Thread.edit).parameters
        self.assertTrue({"archived", "locked"} <= thread_args.keys())
        forum_args = inspect.signature(discord.ForumChannel.create_thread).parameters
        self.assertTrue({"name", "content", "applied_tags"} <= forum_args.keys())
        self.assertTrue(issubclass(discord.Forbidden, discord.HTTPException))


if __name__ == "__main__":
    print(f"Pycord {discord.__version__}", flush=True)
    unittest.main(verbosity=2)
