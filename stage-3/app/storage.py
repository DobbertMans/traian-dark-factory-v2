"""Durable storage: every piece of state is one JSON record in SQLite.

A commit is one transaction with a synced write-ahead log, so once ``commit`` returns the
records survive the process being killed at any point.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NamedTuple

# Kinds in the order they must be loaded: records only refer to records of earlier kinds.
KINDS = (
    "clock", "team", "token", "deployment", "change", "freeze", "release", "advisory", "scan", "exposure",
    "plan", "response",
)


class Record(NamedTuple):
    """One stored value; ``doc`` None deletes it."""

    kind: str
    id: str
    doc: dict[str, Any] | None


class StoredRow(NamedTuple):
    """A record as stored, with its document still encoded."""

    kind: str
    id: str
    text: str


def encode_json(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"))


def decode_rows(rows: Iterable[StoredRow]) -> Iterator[Record]:
    for kind, record_id, text in rows:
        yield Record(kind, record_id, json.loads(text))


class Store:
    """One SQLite database. Callers serialise writes; reads use their own connection."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        self._writer = self._connect()
        self._writer.execute("PRAGMA journal_mode=WAL")
        self._writer.execute("PRAGMA synchronous=FULL")
        self._writer.execute(
            "CREATE TABLE IF NOT EXISTS records ("
            "kind INTEGER NOT NULL, id TEXT NOT NULL, doc TEXT NOT NULL, PRIMARY KEY (kind, id))"
        )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, isolation_level=None, check_same_thread=False)

    def close(self) -> None:
        self._writer.close()

    def commit(self, records: Iterable[Record]) -> None:
        """Apply all records in one durable transaction."""
        with self._transaction() as connection:
            self._write(connection, records)

    def replace_all(self, records: Iterable[Record]) -> None:
        """Replace everything stored in one durable transaction."""
        with self._transaction() as connection:
            connection.execute("DELETE FROM records")
            self._write(connection, records)

    def rows(self) -> list[StoredRow]:
        """Everything committed, in loading order, from one consistent snapshot."""
        connection = self._connect()
        try:
            cursor = connection.execute("SELECT kind, id, doc FROM records ORDER BY kind, id")
            return [StoredRow(KINDS[kind], record_id, doc) for kind, record_id, doc in cursor]
        finally:
            connection.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        self._writer.execute("BEGIN IMMEDIATE")
        try:
            yield self._writer
            self._writer.execute("COMMIT")
        except BaseException:
            if self._writer.in_transaction:
                self._writer.execute("ROLLBACK")
            raise

    @staticmethod
    def _write(connection: sqlite3.Connection, records: Iterable[Record]) -> None:
        for kind, record_id, doc in records:
            if doc is None:
                connection.execute(
                    "DELETE FROM records WHERE kind = ? AND id = ?", (KINDS.index(kind), record_id)
                )
            else:
                connection.execute(
                    "INSERT OR REPLACE INTO records VALUES (?, ?, ?)",
                    (KINDS.index(kind), record_id, encode_json(doc)),
                )
