# Local Persistence & Research Caching (`reexist.memory`)

RE:EXIST stores investigation history, evidence records, user feedback, and bounded provider cache entries locally in SQLite in the per-user data directory.

## Privacy & Security Guarantees

- **Local-first**: No data is sent to cloud databases.
- **No cached credentials**: `ProviderCache` rejects payloads containing authentication or token markers (`authorization`, `bearer `, `ghp_`, `github_pat_`).
- **Staleness transparency**: Expired cache entries are never returned by default and are explicitly flagged `is_stale=True` when `allow_stale=True` is requested.
- **User control**: Users can inspect, export (JSON), and delete (`delete_investigation`, which cascades to evidence and feedback) any stored investigation.
- **Schema migrations**: `SQLiteDatabase.initialize()` applies versioned migrations tracked in `schema_migrations` rather than overwriting existing databases.

Schema version 2 adds evidence source metadata and contradiction markers. Investigation results and the evidence listing round-trip these fields. Saved CLI runs optionally cache validated public deps.dev dependency graphs. The default freshness period is one hour. The runtime accepts an alternate TTL, and conditional revalidation preserves the original retrieval timestamp. The cache retains expired entries briefly for revalidation and bounds the total entry count.

The research cache stores no authenticated GitHub responses. `--no-cache` bypasses research caching while retaining investigation storage. `--no-save` avoids opening SQLite during the investigation.


## Local profile and history

The CLI uses `--db-path` before the command, then `REEXIST_DB_PATH`, then
the per-user SQLite database. Set environment variables in the shell.
RE:EXIST does not automatically load `.env`.

- Windows uses `%LOCALAPPDATA%/reexist/reexist.sqlite3`.
- macOS uses `~/Library/Application Support/reexist/reexist.sqlite3`.
- Linux uses `$XDG_DATA_HOME/reexist/reexist.sqlite3`, defaulting to
  `~/.local/share/reexist/reexist.sqlite3`.

To import the legacy database, launch from its project directory before
creating a new default. If the default is absent, RE:EXIST copies
`./data/reexist.sqlite3` with SQLite backup and reports the migration on
stderr. The original survives. An existing destination always wins. Open
another legacy copy explicitly with `reexist --db-path ./data/reexist.sqlite3 profile show`.
