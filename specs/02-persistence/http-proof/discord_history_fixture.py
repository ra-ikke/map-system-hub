"""Synthetic Discord thread history shared by local ingestion checks."""

from types import SimpleNamespace


def user(user_id, display_name, *, bot=False):
    return SimpleNamespace(id=user_id, display_name=display_name, bot=bot)


def message(message_id, author, content):
    return SimpleNamespace(id=message_id, author=author, content=content)


class FakeDiscordThread:
    def __init__(self, *, guild, channel, thread, messages):
        self.guild = SimpleNamespace(id=guild)
        self.parent_id = channel
        self.id = thread
        self.messages = list(messages)
        self.locked = False
        self.archived = False
        self.history_calls = 0
        self.failure = None
        self.captured = None
        self.release = None

    async def history(self, *, limit, oldest_first):
        self.history_calls += 1
        if self.failure:
            raise self.failure
        page = sorted(self.messages, key=lambda entry: entry.id, reverse=not oldest_first)[:limit]
        if self.captured is not None:
            self.captured.set()
            await self.release.wait()
        for entry in page:
            yield entry
