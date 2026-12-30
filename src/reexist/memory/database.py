"""Versioned SQLite database initialization and schema migrations."""

from __future__ import annotations

import sqlite3
import tempfile
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from reexist.models import utc_now

MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS investigations (
            investigation_id TEXT PRIMARY KEY,
            request_id TEXT NOT NULL,
            mode TEXT NOT NULL,
            status TEXT NOT NULL,
            target_repository TEXT,
            objective TEXT NOT NULL,
            request_json TEXT NOT NULL,
            result_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_investigations_mode_status
            ON investigations (mode, status, updated_at DESC);

        CREATE TABLE IF NOT EXISTS evidence_records (
            evidence_id TEXT NOT NULL,
            investigation_id TEXT NOT NULL,
            source_url TEXT NOT NULL,
            source_type TEXT NOT NULL,
            retrieved_at TEXT NOT NULL,
            published_at TEXT,
            claim TEXT NOT NULL,
            extract TEXT NOT NULL,
            epistemic_status TEXT NOT NULL,
            reliability TEXT NOT NULL,
            notes TEXT,
            PRIMARY KEY (investigation_id, evidence_id),
            FOREIGN KEY (investigation_id)
                REFERENCES investigations(investigation_id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS candidates (
            candidate_id TEXT PRIMARY KEY,
            investigation_id TEXT NOT NULL,
            repository_full_name TEXT NOT NULL,
            priority_score REAL NOT NULL,
            metadata_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (investigation_id)
                REFERENCES investigations(investigation_id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS provider_cache (
            cache_key TEXT PRIMARY KEY,
            provider TEXT NOT NULL,
            resource_key TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            etag TEXT,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_provider_cache_expires
            ON provider_cache (expires_at);

        CREATE TABLE IF NOT EXISTS feedback (
            feedback_id TEXT PRIMARY KEY,
            investigation_id TEXT NOT NULL,
            rating INTEGER,
            comment TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (investigation_id)
                REFERENCES investigations(investigation_id)
                ON DELETE CASCADE
        );
        """,
    ),
    (
        2,
        """
        ALTER TABLE evidence_records ADD COLUMN metadata_json TEXT;
        ALTER TABLE evidence_records ADD COLUMN is_contradictory INTEGER NOT NULL DEFAULT 0;
        """,
    ),
    (
        3,
        """
        ALTER TABLE investigations ADD COLUMN details_json TEXT;
        """,
    ),
    (
        4,
        """
        CREATE TABLE developer_profile (
            profile_id INTEGER PRIMARY KEY CHECK (profile_id = 1),
            profile_json TEXT NOT NULL
        );
        """,
    ),
]


def migrate_legacy_database(destination: Path) -> bool:
    """Publish a complete SQLite snapshot only if no other process got there first."""
    legacy = Path("data") / destination.name
    if destination.exists() or not legacy.is_file():
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        snapshot = Path(staging) / destination.name
        with (
            closing(sqlite3.connect(legacy.resolve().as_uri() + "?mode=ro", uri=True)) as source,
            closing(sqlite3.connect(snapshot)) as target,
        ):
            source.backup(target)
        try:
            destination.hardlink_to(snapshot)
        except FileExistsError:
            return False
    return True


class SQLiteDatabase:
    """Manages local SQLite connection lifecycle, pragmas, and schema migrations."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self._conn: sqlite3.Connection | None = None
        self._lock = threading.RLock()

    def connect(self) -> sqlite3.Connection:
        """Open (or return existing) SQLite connection with foreign keys enabled."""
        if self._conn is None:
            if str(self.db_path) != ":memory:":
                self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(
                str(self.db_path),
                timeout=10.0,
                check_same_thread=False,
            )
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON;")
            if str(self.db_path) != ":memory:":
                self._conn.execute("PRAGMA journal_mode = WAL;")
        return self._conn

    def initialize(self) -> int:
        """Apply pending schema migrations and return the current schema version."""
        with self.transaction() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL
                );
                """
            )
            rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
            applied = {int(row["version"]) for row in rows}
            for version, sql in MIGRATIONS:
                if version not in applied:
                    # Execute static migration statements in the caller's transaction.
                    for statement in sql.split(";"):
                        if statement.strip():
                            conn.execute(statement)
                    conn.execute(
                        "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                        (version, utc_now().isoformat()),
                    )
            current = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations"
            ).fetchone()
            return int(current["v"]) if current else 0

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection wrapped in an atomic, thread-safe transaction."""
        with self._lock:
            conn = self.connect()
            try:
                yield conn
                conn.commit()
            except BaseException:
                # Interruptions must not leak uncommitted writes into the next transaction.
                conn.rollback()
                raise

    def close(self) -> None:
        """Close the SQLite connection if open."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None
