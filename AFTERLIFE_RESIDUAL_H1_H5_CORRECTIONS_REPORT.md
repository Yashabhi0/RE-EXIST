# AFTERLIFE residual H1–H5 corrections

30 December 2026 · Offline verification · Independent verification pending

## Starting point

Branch `feat/final-mvp-integration` at `7cdf30fe35a3e827f2446feabd4a5e7ad636ee88`. The independent review describes an earlier commit, `d046b23`. The incoming checkout already had 12 modified production files, an untracked 15-case residual test module and no staged changes. I read the complete independent review and previous high-severity corrections report. I preserved the existing edits and reports. The review observations below are distinguished from locally reproduced failures.

## H1 · Authorship

The review found two anonymous issues produced demonstrated demand and 75 points. Removing the bot flag restored 60 for a shared bot handle and stripping metadata restored 75. One author across two kinds counted twice in community analysis but once in scoring.

URL fallback could substitute for a known person. The old omitted false flag could not distinguish unknown classification from a human. Incoming edits already stopped anonymous issues and known bot handles. Ordinary logins typed Bot still regained 75 after flag removal.

Community observations retain anonymous evidence without independent demand credit. Current authors are counted by case-insensitive host and login across kinds. Historical reports do not consume current author slots. Shared scoring checks GitHub login markers and requires a handle and explicit non-bot classification on provider issue and PR evidence. The provider Bot type feeds this classification. Missing classification stays unknown. Anonymous and bot pairs score unknown, a single human scores 60 and distinct humans score 75. Optional evidence no longer causes a deduplicator crash.

## H2 · Secondary discovery

The review excluded gaming on the fork list, then rediscovered ID 2, next/tool, through search with omitted topics. A matching lockfile-drift README and two-day-old commit produced an active maintained alternative. A conflicting fork URL could also point at blocked/tool.

The original rejection set was local to successor analysis. Incoming slug filtering already stopped the exact linked-search reproduction. Missing topics on explicit linked targets, contradictory canonical identity and a renamed repository sharing a rejected ID still reached inspection.

Discovery exclusions feed history. Fork and successor checks retain case-folded slugs, GitHub ID keys and reasons. Linked research checks the registry, requested slug, GitHub URL, owner, repository name and preferences before README or commit inspection. A selected primary target cannot waive exclusions on other repositories. Rejections survive saved history and cross-lifecycle serialization. Search-only rejected hits retain their ID and reason in output and their slug in the internal filter, preserving the existing EXPLORE output exclusion.

Under domain restrictions, null and omitted topics are unresolved. Empty fork and search summaries are insufficient. An explicitly empty list on full repository metadata is accepted as a verified empty list, as required by the existing successor control. It cannot override prior rejection.

The exact fixture performs linked search but no README or commit request for the excluded repository. It reloads AFTERLIFE details, hands off exclusions and saves and reloads linked EXPLORE findings. This verifies a controlled service handoff. No change in an end-to-end EXPLORE verdict is claimed.

## H3 · PR attribution

In the review, other/repo links, example.org links and GitHub paths without owner/repository each earned 75 for a pair and passed validation. Conflicting duplicate IDs could count twice before aggregation.

Provenance assigned the requested repository without verifying the supplied link. Incoming checks still accepted doubled separators and padded numbers. Collection, timeline links and evidence conversion now validate the HTTP(S) GitHub authority, canonical repository path and positive PR number. Invalid links are quarantined individually, preserving valid neighbors. Reasons and incomplete coverage are recorded. The first valid attribution for a PR ID is retained and a later conflicting number is rejected. The general duplicate-ID policy is unchanged.

A repository binding per PR survives saved results, cancellation checkpoints, EXPLORE merge and dossier assembly. Rescoring checks the binding, URL, metadata, claim and provenance number. Dossier normalization uses the request target or saved binding and withholds mismatched catalog records. Two valid local PRs earn 75, a mixed page earns 60 and foreign pairs earn no points. Valid Markdown and JSON citations remain traceable.

## H4 · Tree coverage

The review's x.py entry with mode 100644 and type file was ignored as a non-blob while coverage remained complete. That produced a confirmed missing-source blocker, infeasible and PASS at 56. Incoming type checks already rejected file but accepted blob mode 123456.

Provider validation accepts blob modes 100644, 100755 and 120000, tree mode 040000 and commit mode 160000. The incoming structure and service safeguards remain. Invalid entries follow incomplete inspection handling. Malformed, missing, null, truncated and unspecified-coverage trees cannot confirm absence. Explicit complete empty trees retain final PASS. Cancellation remains INVESTIGATE. Scores and confidence formulas were unchanged.

## H5 · SQLite lifecycle

The review's nested save escaped an outer rollback, inner cancellation undid unrelated writes and a closed connection masked KeyboardInterrupt with ProgrammingError. Incoming savepoints handled ordinary nesting but unconditional BEGIN conflicted with existing BEGIN IMMEDIATE callers. A rollback raising OSError also replaced the original interruption.

Outer scopes preserve normal SQLite write start and explicit BEGIN IMMEDIATE callers. Nested scopes establish an enclosing transaction if necessary before creating a savepoint. Success releases it. Failure rolls back to and releases only that savepoint. The lock and depth guard reject managed close during active scopes. Unconfirmed rollback invalidates the connection and cleanup cannot replace the primary exception. No migration, schema or repository API change was needed.

Insert and update probes interrupt after zero, one and four normalized writes using KeyboardInterrupt, asyncio.CancelledError and OSError. All 18 standalone combinations run alongside nested variants. Assertions cover exception identity, prior snapshots, normalized rows, outer continuation, transaction state and retries.

## Regression history

The incoming residual module initially had six passing cases, six incompatible constructor failures and three temporary-directory permission errors. I corrected the runtime, research and saved-details fixtures, sliced the intended single-issue input and used isolated temporary storage with pytest caching disabled. The pre-edit suite excluding this module had 781 passes, 13 failures and three skips. One failure involved optional evidence and 12 involved SQLite profile and CLI storage.

Before production edits the expanded residual run had **10 failures and 51 passes**. H1 failed stripped typed-bot classification. H2 failed four linked inspections including two variants initially both omitting topics. The empty variant subsequently used an explicit empty search list. H3 failed two malformed paths and saved-number tampering. H4 failed invalid blob mode. H5 failed rollback error preservation.

Four further red PR probes covered null, invalid and FTP URLs alongside a valid row and self-consistent foreign provenance. Two stronger H2 assertions exposed missing rejection reasons for null topics and identity filtering. The EXPLORE regression caught a rejected search slug in serialized output. These failures were corrected without changing existing suites.

The final residual module has 65 cases grouped by test name, including 8 H1, 9 H2, 17 H3, 9 H4 and 22 H5. Two H3 cancellation cases also cover tree retrieval.

## Final validation

Used the existing Python 3.12 environment with `python -m pytest -p no:cacheprovider -q --tb=line`, isolated temporary storage, HTTPX mock transports and SQLite. Selections overlap.

| Selection or check | Result |
| --- | --- |
| tests/integration/test_afterlife_residual_h1_h5.py | 65 passed |
| tests/integration/test_afterlife_reliability.py | 49 passed |
| tests/unit -k afterlife | 97 passed |
| tests/integration -k afterlife | 216 passed, including the prior 50 high-severity cases |
| -k explore | 29 passed |
| -k beforelife | 57 passed |
| Full suite | **859 passed, 3 skipped, 1 warning** |
| ruff check . | Passed |
| ruff format --check . | 364 files formatted |
| mypy src | 167 source files clean |
| git diff --check and git diff --cached --check | Both exited 0 |

The skips were two optional live evaluations and a live GitHub smoke test. The warning concerned optional PySocks support in urllib3. After the full suite, Ruff reformatted one return expression in models/evidence.py. Its parsed Python AST was identical before and after. EXPLORE, BEFORELIFE and static checks were repeated. I inspected the tracked diff and separately reviewed the untracked test module.

## Cross-lifecycle checks and limits

The unchanged earlier suites cover historical closed issues and workarounds, historical exclusions across partial checkpoints and EXPLORE rescoring, verified successors, release continuity, incomplete trees and earlier insert/update rollback. Current-format historical records remain traceable in dossiers. The new probes exercise author uncertainty, PR attribution, linked exclusions and nested interruptions across the relevant save and reload paths. No BEFORELIFE production files changed.

Older records without explicit non-bot classification or a PR repository binding can lose positive credit on explicit rescoring. No backfill or automatic rescoring was performed. The checks validate consistency with available target and provenance fields. They cannot authenticate deliberate rewriting of every saved field. Malformed PR timestamps may still invalidate a page.

Only offline providers and synchronous fault injection were exercised. Natural asynchronous interruption inside SQLite, power loss, concurrent close from another thread, database corruption and live end-to-end EXPLORE were not tested. Closing the managed database during a transaction raises RuntimeError. Forcing the raw connection closed bypasses the guard. Discarding an unusable connection cannot preserve a connection-local in-memory database.

## Working-tree inventory

Production paths relative to `src/reexist/`. The two archaeology files contain incoming changes only. Other paths include edits in this pass, some building on incoming work.

- `afterlife/archaeology/service.py`
- `afterlife/archaeology/structure.py`
- `afterlife/demand/community.py`
- `afterlife/demand/deduplicator.py`
- `afterlife/demand/service.py`
- `afterlife/history/service.py`
- `afterlife/history/successors.py`
- `afterlife/history/timeline.py`
- `afterlife/investigation/adapter.py`
- `afterlife/investigation/workflow.py`
- `agent/cross_lifecycle_research.py`
- `agent/orchestrator.py`
- `dossiers/assembly.py`
- `dossiers/evidence.py`
- `dossiers/models.py`
- `intelligence/github/models.py`
- `intelligence/github/provenance.py`
- `memory/database.py`
- `models/cross_lifecycle.py`
- `models/evidence.py`
- `models/investigation.py`
- `scoring/rubric.py`

The only test file changed was `tests/integration/test_afterlife_residual_h1_h5.py`, already untracked at entry. The new report is `AFTERLIFE_RESIDUAL_H1_H5_CORRECTIONS_REPORT.md`.

M1–M5 were not addressed. The PR-only conflicting URL guard implements the requested H3 boundary. No dependencies, schema changes or migrations were added. Existing diagnostic reports remain untouched. No files were staged, committed, pushed, reset or discarded. Independent verification remains pending.
