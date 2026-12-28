# Terminal presentation

RE:EXIST uses Argparse for command parsing and Rich for terminal output. The
`reexist` command exposes standalone AFTERLIFE discovery and inspection plus
local investigation history.

## Commands

```console
uv run reexist --help
uv run reexist afterlife discover "python cli" --language Python --limit 5 --max-requests 8
uv run reexist afterlife inspect pallets/click --max-requests 25 --max-duration 60
uv run reexist history list
uv run reexist history show INVESTIGATION_ID
uv run reexist history evidence INVESTIGATION_ID
uv run reexist history export INVESTIGATION_ID -o investigation.json
uv run reexist history delete INVESTIGATION_ID --yes
```

`afterlife investigate` is an alias for `afterlife inspect`. Supply a positional
topic to discovery. Discovery uses GitHub search metadata and includes the last push
date where GitHub supplied one. Inspect to classify maintenance and see the
preliminary recovery strategy and rationale where evidence supports it.

History uses `REEXIST_DB_PATH` or the per-user database by default. Pass
`--db-path` before the command to use another database. Interactive deletion
asks on stderr and defaults to keeping the record. Use `--yes` in interactive
automation. A non-interactive invocation retains immediate deletion.

## Streams and terminal support

- Human results use stdout. Stage transitions, prompts, and command errors use
  stderr. The live stage view runs on interactive color terminals. Redirected
  stderr and `NO_COLOR` use plain stage lines.
- The theme uses muted violet for RE:EXIST, amber for AFTERLIFE, cyan for
  BEFORELIFE, green for success, yellow for partial and cancelled states, red
  for errors, and grey for secondary information. Status labels convey the
  same information in plain text.
- Tables wrap or use a stacked layout on narrow terminals. Redirected and
  legacy encodings use ASCII borders. The text boundary renders markup
  literally and escapes terminal controls and formatting characters.
- With `--json`, results and receipts are single JSON documents on stdout.
  Progress is suppressed. Command errors and prompts go to stderr. Export
  without `-o` always writes JSON. With `-o`, the file contains UTF-8 JSON and
  `--json` requests a receipt on stdout. Cancellation exits with code 130.
  A human inspection displays preserved evidence on cancellation when
  available. Saved runs retain it in history.

## Extension points

- `reexist.cli.app` owns Argparse, dispatch and top-level exit handling.
  `reexist.cli.commands` owns invocation, SQLite and machine output.
  Console configuration and shared components live in
  `reexist.cli.presentation`. Use `make_console`, `text`, `status_text`,
  `panel`, `table`, and `fields` to render typed data. Build multiline
  displays by composing separately sanitized text values.
- `InvestigationProgress` consumes standalone `AfterlifeProgressEvent` updates.
  Each event carries a stage and state, plus a budget snapshot when the
  composed transport supplies one. Requests reflect outbound attempts.
  The deps.dev graph observations supply cache freshness.
- `render_investigation` consumes a shared `InvestigationResult` and optional
  standalone `AfterlifeInvestigationOutput` details. The standalone pipeline's
  `on_details` observer supplies those details beside the shared result. Saved
  investigations use the shared result and evidence already in SQLite.
  Detailed stage reports and measured provider usage are available during inspection.
- BEFORELIFE and dossier views can reuse the theme, text boundary, panels, and
  tables with their approved typed results. Use the shared dossier service and
  preserve evidence identifiers, source URLs, and retrieval times.

## Recorded terminal example

This PowerShell run used a synthetic investigation in a local SQLite database.
The evidence view printed the claim, source URL, and retrieval time together.

```console
> uv run reexist --db-path .pytest_cache/a17-manual/history.sqlite3 history evidence inv-001
+- Evidence record -------------------------------------------------------+
| Evidence ID       ev-001                                                |
| Claim             Users repeatedly request Python 3.12 compatibility.   |
| Source            https://github.com/example-org/dormant-tool/issues/42 |
| Type              github_issue                                          |
| Retrieved         2026-12-09T10:00:00+00:00                             |
| Epistemic status  verified_observation                                  |
| Reliability       high                                                  |
+-------------------------------------------------------------------------+
```

PowerShell's `ConvertFrom-Json` also parsed the matching
`--json history show inv-001` result and recovered `inv-001` from stdout.

A separate Windows pseudo-terminal run used a mocked GitHub transport with a
three-request limit. Rich detected truecolor and rendered pending, running and
completed stages before presenting the partial result. The final diagnostics reported GitHub
as budget limited at `3 / 3` attempts and showed the opt-outs for PyPI, OSV,
and deps.dev.
