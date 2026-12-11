# AFTERLIFE A16.01 verified standalone baseline

Verified on 2026-12-10 (UTC) from `main` at `38daca0` (merge of
`feat/afterlife-github-client`). The working tree was clean. No `develop` branch
existed locally or on the remote, so `main` is the integration baseline for this
phase.

## Quality and packaging baseline

| Check | Result |
| --- | --- |
| `uv sync --locked` | Resolved and installed 26 packages plus the editable project. The PowerShell wrapper reported a non-zero exit only because uv writes progress to stderr. |
| `uv run ruff check .` | Passed. |
| `uv run ruff format --check .` | 196 files already formatted. |
| `uv run mypy src` | Passed for 94 source files under strict mode. |
| `uv run pytest` | 237 passed, 2 optional live skips, 0 warnings in 5.78s. |
| `uv build` | Built `reexist-0.1.0.tar.gz` and `reexist-0.1.0-py3-none-any.whl`. |

The two skips are the opt-in live GitHub integration smoke test and the opt-in
live AFTERLIFE evaluation test. Both require
`REEXIST_RUN_LIVE_GITHUB_TESTS=1`.

## Reproduced machine-readable behavior

A verification script exercised the public `run_cli` entry point, captured
stdout, and parsed it with Python's `json` module:

- `afterlife discover --json` returned a valid JSON object and no ANSI
  sequences.
- `history list --json`, `history show --json`, `history evidence --json` and
  `history export` each returned valid JSON.
- Persisted investigation data survived closing and reopening the isolated SQLite
  database used by the script.

This confirms the historical claim that strict JSON output is usable by an
external parser. Human-readable output writes progress and diagnostics to stderr
and escapes terminal control characters.

## Reproduced CLI and test observations

- The test suite confirms the composed CLI pipeline queries GitHub, PyPI, OSV
  and deps.dev by default, persists results, and reuses the deps.dev cache.
- The historical manual observations (active classification for
  `pydantic/pydantic`; a completed `encode/httpx` investigation with 76 evidence
  records) describe the A15 behavior. They are not re-measured in this
  checkpoint because the anonymous GitHub core rate limit was exhausted at
  verification time (0/60 remaining, reset at 08:19 UTC).
- The GitHub search quota was available (10/10). Live provider validation is
  scheduled for A16.07 with bounded budgets.

## Unresolved defects and limitations carried into A16

| ID | Observation | Planned checkpoint |
| --- | --- | --- |
| A16-DISCOVERY-RECENCY | Default discovery sorts by most recently updated repositories and has no explicit dormancy intent. Manual discovery therefore surfaced recently created or updated projects. | A16.02 |
| A16-PRIORITY | Priority scoring rewards objective overlap and metadata but does not express maintenance recency, archival state, maturity or historical adoption. Popularity handling is implicit. | A16.03 |
| A16-SEARCH-CAP | GitHub search result caps are detected (`search_cap_hit`) but never mitigated with justified bounded partitions. | A16.04 |
| A16-DORMANCY-EVIDENCE | Maintenance classification tests cover several cases but not a complete dated matrix including explicitly discontinued and insufficient-evidence repositories. | A16.05 |
| A16-EXTEND-SEMANTICS | Active repositories receive `EXTEND` without evidence of an unmet need. Standalone recommendations are provisional but not consistently labelled as such. | A16.06 |
| A16-LIVE-EVIDENCE | Full live provider coverage, package identity mapping and evidence integrity are not verified in this baseline. | A16.07 |
| A16-LIFECYCLE | Persistence, cache, exhaustion, cancellation, provider opt-out and resource cleanup have separate coverage but no consolidated lifecycle verification. | A16.08 |
| A16-DISCUSSIONS-LIVE | `GITHUB_TOKEN` is absent in the current environment, so live GitHub Discussions verification is blocked. Mocked coverage remains. | A16.09 |

## Verification scope note

No live network dependency is introduced into the mandatory suite. The historical
237-test result, the JSON parser check and the quality gates above are the actual
A16 starting evidence.
