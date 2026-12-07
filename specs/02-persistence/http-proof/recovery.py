"""Persistent journal used only by the standalone recovery proof."""

from contextlib import closing
import hashlib
import json
import sqlite3


class UnresolvedPublication(RuntimeError):
    pass


class ConflictingIntent(ValueError):
    pass


STEPS = ("publish", "close", "auto_next")


def intent_digest(intent):
    encoded = json.dumps(intent, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


class SQLiteJournal:
    def __init__(self, path):
        self.path = path
        with closing(self.connect()) as database, database:
            database.executescript("""
                CREATE TABLE IF NOT EXISTS operation (
                    key TEXT PRIMARY KEY,
                    digest TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS step (
                    operation_key TEXT REFERENCES operation(key),
                    name TEXT NOT NULL,
                    receipt TEXT,
                    PRIMARY KEY (operation_key, name)
                );
            """)

    def connect(self):
        database = sqlite3.connect(self.path)
        database.execute("PRAGMA foreign_keys = ON")
        return database

    def register(self, key, digest):
        with closing(self.connect()) as database, database:
            database.execute("INSERT OR IGNORE INTO operation VALUES (?, ?)", (key, digest))
            stored = database.execute("SELECT digest FROM operation WHERE key = ?", (key,)).fetchone()
            return stored == (digest,)

    def claim(self, key, name):
        with closing(self.connect()) as database, database:
            claim = database.execute("INSERT OR IGNORE INTO step VALUES (?, ?, NULL)", (key, name))
            stored, = database.execute(
                "SELECT receipt FROM step WHERE operation_key = ? AND name = ?", (key, name)
            ).fetchone()
            return claim.rowcount == 1, stored

    def confirm(self, key, name, verified):
        with closing(self.connect()) as database, database:
            database.execute(
                "UPDATE step SET receipt = ? WHERE operation_key = ? AND name = ? AND receipt IS NULL",
                (verified, key, name),
            )
            receipt, = database.execute(
                "SELECT receipt FROM step WHERE operation_key = ? AND name = ?", (key, name)
            ).fetchone()
            return receipt


class Publication:
    def __init__(self, journal, discord):
        self.journal = journal
        self.discord = discord

    def run(self, key, intent):
        digest = intent_digest(intent)
        if not self.journal.register(key, digest):
            raise ConflictingIntent(key)
        return self.run_claimed(key, digest, auto_next=intent["auto_next"])

    def run_claimed(self, key, digest, *, auto_next):
        receipts = {}
        steps = STEPS if auto_next else STEPS[:-1]
        for name in steps:
            receipts[name] = self._step(key, digest, name, receipts)
        return receipts

    def _step(self, key, digest, name, previous):
        claimed, stored = self.journal.claim(key, name)
        if stored is not None:
            return json.loads(stored)
        marker = (key, digest, name)
        if claimed:
            self.discord.execute(marker, previous)
        matches = self.discord.lookup(marker)
        if len(matches) != 1:
            raise UnresolvedPublication(name)
        verified = json.dumps(matches[0], sort_keys=True)
        receipt = self.journal.confirm(key, name, verified)
        if receipt != verified:
            raise UnresolvedPublication(name)
        return json.loads(receipt)
