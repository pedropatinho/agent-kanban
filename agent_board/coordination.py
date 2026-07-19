from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Iterator, Any
import json
import os
import sqlite3

from .errors import LockError

SCHEMA_VERSION = 1


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.isoformat().replace('+00:00', 'Z')


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


@dataclass(frozen=True)
class CoordinationStatus:
    path: Path
    exists: bool
    schema_version: int | None
    lock_count: int
    event_count: int
    stale_locks: list[dict[str, Any]]


class SQLiteCoordinator:
    """Small SQLite-backed coordination layer for local multi-agent boards.

    It is deliberately conservative: Markdown files remain the source of truth
    for task state, while SQLite provides stronger cross-process locks and a
    queryable copy of the event stream.
    """

    def __init__(self, path: Path):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=30.0, isolation_level=None)
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA busy_timeout=30000')
        conn.execute('PRAGMA foreign_keys=ON')
        return conn

    def init(self) -> None:
        with self.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            conn.execute(
                'CREATE TABLE IF NOT EXISTS metadata ('
                'key TEXT PRIMARY KEY, value TEXT NOT NULL)'
            )
            conn.execute(
                'CREATE TABLE IF NOT EXISTS locks ('
                'name TEXT PRIMARY KEY, owner TEXT NOT NULL, pid INTEGER NOT NULL, '
                'created_at TEXT NOT NULL, expires_at TEXT)'
            )
            conn.execute(
                'CREATE TABLE IF NOT EXISTS events ('
                'id INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT NOT NULL, task TEXT NOT NULL, '
                'actor TEXT, at TEXT NOT NULL, payload_json TEXT NOT NULL)'
            )
            conn.execute(
                'INSERT OR REPLACE INTO metadata(key, value) VALUES (?, ?)',
                ('schema_version', str(SCHEMA_VERSION)),
            )
            conn.execute('COMMIT')

    @contextmanager
    def lock(self, name: str, owner: str = 'boardctl', ttl_seconds: int | None = None) -> Iterator[None]:
        self.init()
        now = utcnow()
        expires_at = iso(now + timedelta(seconds=ttl_seconds)) if ttl_seconds else None
        with self.connect() as conn:
            try:
                conn.execute('BEGIN IMMEDIATE')
                self._delete_expired(conn, now)
                conn.execute(
                    'INSERT INTO locks(name, owner, pid, created_at, expires_at) VALUES (?, ?, ?, ?, ?)',
                    (name, owner, os.getpid(), iso(now), expires_at),
                )
                conn.execute('COMMIT')
            except sqlite3.IntegrityError as exc:
                conn.execute('ROLLBACK')
                row = conn.execute('SELECT owner, pid, created_at FROM locks WHERE name = ?', (name,)).fetchone()
                detail = f' held by {row[0]} pid={row[1]} since {row[2]}' if row else ''
                raise LockError(f'Coordination lock is already held: {name}{detail}') from exc
            except Exception:
                conn.execute('ROLLBACK')
                raise
        try:
            yield
        finally:
            with self.connect() as conn:
                conn.execute('BEGIN IMMEDIATE')
                conn.execute('DELETE FROM locks WHERE name = ? AND pid = ?', (name, os.getpid()))
                conn.execute('COMMIT')

    def append_event(self, event: str, task: str, actor: str | None, payload: dict[str, Any]) -> None:
        self.init()
        record_payload = dict(payload)
        with self.connect() as conn:
            conn.execute(
                'INSERT INTO events(event, task, actor, at, payload_json) VALUES (?, ?, ?, ?, ?)',
                (event, task, actor, iso(utcnow()), json.dumps(record_payload, ensure_ascii=False)),
            )

    def status(self, stale_lock_minutes: int = 60) -> CoordinationStatus:
        if not self.path.exists():
            return CoordinationStatus(self.path, False, None, 0, 0, [])
        self.init()
        cutoff = utcnow() - timedelta(minutes=stale_lock_minutes)
        stale: list[dict[str, Any]] = []
        with self.connect() as conn:
            schema_row = conn.execute("SELECT value FROM metadata WHERE key = 'schema_version'").fetchone()
            lock_count = int(conn.execute('SELECT COUNT(*) FROM locks').fetchone()[0])
            event_count = int(conn.execute('SELECT COUNT(*) FROM events').fetchone()[0])
            for name, owner, pid, created_at, expires_at in conn.execute(
                'SELECT name, owner, pid, created_at, expires_at FROM locks ORDER BY created_at'
            ):
                created = parse_time(created_at)
                expired = parse_time(expires_at) if expires_at else None
                if (created and created < cutoff) or (expired and expired < utcnow()):
                    stale.append({
                        'name': name,
                        'owner': owner,
                        'pid': pid,
                        'created_at': created_at,
                        'expires_at': expires_at,
                    })
            schema_version = int(schema_row[0]) if schema_row else None
        return CoordinationStatus(self.path, True, schema_version, lock_count, event_count, stale)

    def cleanup_stale_locks(self, stale_lock_minutes: int = 60) -> list[str]:
        self.init()
        cutoff = utcnow() - timedelta(minutes=stale_lock_minutes)
        removed: list[str] = []
        with self.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            rows = list(conn.execute('SELECT name, created_at, expires_at FROM locks'))
            for name, created_at, expires_at in rows:
                created = parse_time(created_at)
                expires = parse_time(expires_at) if expires_at else None
                if (created and created < cutoff) or (expires and expires < utcnow()):
                    conn.execute('DELETE FROM locks WHERE name = ?', (name,))
                    removed.append(name)
            conn.execute('COMMIT')
        return removed

    def _delete_expired(self, conn: sqlite3.Connection, now: datetime) -> None:
        conn.execute('DELETE FROM locks WHERE expires_at IS NOT NULL AND expires_at < ?', (iso(now),))
