from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from recovery import ConflictingIntent, Publication, SQLiteJournal, STEPS, UnresolvedPublication


class FakeDiscord:
    def __init__(self, lost_reply=None, fail_before_write=False):
        self.lost_reply = lost_reply
        self.fail_before_write = fail_before_write
        self.effects = {}
        self.attempts = []
        self.prerequisites = []

    def execute(self, marker, previous):
        name = marker[-1]
        self.attempts.append(name)
        self.prerequisites.append(tuple(previous))
        if not (name == self.lost_reply and self.fail_before_write):
            self.effects.setdefault(marker, []).append({"id": 100 + STEPS.index(name)})
        if name == self.lost_reply:
            raise TimeoutError("Synthetic missing acknowledgement")

    def lookup(self, marker):
        return self.effects.get(marker, ())


class RecoveryTests(unittest.TestCase):
    def test_restart_after_every_remote_effect(self):
        for interrupted in STEPS:
            with self.subTest(interrupted=interrupted), TemporaryDirectory() as tmp:
                path = Path(tmp) / "journal.db"
                discord = FakeDiscord(interrupted)
                intent = {"auto_next": True, "items": ["@123456"]}
                with self.assertRaises(TimeoutError):
                    Publication(SQLiteJournal(path), discord).run("P4:9:direct", intent)
                recovered = Publication(SQLiteJournal(path), discord).run("P4:9:direct", intent)
                self.assertEqual(recovered, {name: {"id": 100 + i} for i, name in enumerate(STEPS)})
                self.assertEqual(Publication(SQLiteJournal(path), discord).run("P4:9:direct", intent), recovered)
                self.assertEqual(discord.attempts, list(STEPS))
                self.assertEqual(discord.prerequisites, [(), ("publish",), ("publish", "close")])

    def test_missing_or_conflicting_evidence_never_retries_send(self):
        for failure_before in (True, False):
            with self.subTest(failure_before=failure_before), TemporaryDirectory() as tmp:
                path = Path(tmp) / "journal.db"
                discord = FakeDiscord("close", failure_before)
                intent = {"auto_next": True}
                with self.assertRaises(TimeoutError):
                    Publication(SQLiteJournal(path), discord).run("P4:9:direct", intent)
                if not failure_before:
                    marker = next(key for key in discord.effects if key[-1] == "close")
                    discord.effects[marker].append({"id": 999})
                with self.assertRaises(UnresolvedPublication):
                    Publication(SQLiteJournal(path), discord).run("P4:9:direct", intent)
                self.assertEqual(discord.attempts, ["publish", "close"])

    def test_replay_skips_auto_next_and_conflicting_intent_is_rejected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "journal.db"
            discord = FakeDiscord()
            first = Publication(SQLiteJournal(path), discord).run("P4:9:direct", {"auto_next": False})
            self.assertEqual(tuple(first), ("publish", "close"))
            with self.assertRaises(ConflictingIntent):
                Publication(SQLiteJournal(path), discord).run("P4:9:direct", {"auto_next": True})
            self.assertEqual(discord.attempts, ["publish", "close"])
