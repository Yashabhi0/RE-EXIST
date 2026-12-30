# AFTERLIFE recommendation reliability fixes

30 December 2026 · Local review against `8e17bd1f83e46d369db679f623947265be8a7d8d` on `feat/final-mvp-integration`

**All four reported failures were reproduced and corrected in controlled offline tests.** No commit was created. Live GitHub behavior remains unverified.

## Scope and method

Reviewed the entire AFTERLIFE validation report against the implementation. Initial Git status showed only the three existing untracked validation and diagnostic reports. Windows, Python 3.12.13, pytest 9.2.0. Tests used the existing environment with uv offline and sync disabled, temporary storage, HTTPX mock transports and no external repository execution. No dependency or database schema changes. No changes to BEFORELIFE or EXPLORE code.

The new integration tests use the production InvestigationRuntime, GitHub fixture responses, in-memory SQLite, saved foundation details and regenerated Markdown and JSON dossiers. The base fixture allows 30 requests and one repository, with package providers disabled. A separate replay used the original mock GitHub, PyPI, deps.dev and OSV controls. No real repository, license or vulnerability claim follows from these fixtures.

## Regression evidence before implementation

The first run of `tests/integration/test_afterlife_reliability.py` on the unchanged checkout produced **13 failures and one pass**. The fresh open-issue control passed.

| Defect | Failing controls | Observed failure |
|---|---:|---|
| D1 | 1 | Truncating the same tree raised suitability from 66 to 71. |
| D2 | 3 | Successful responses containing zero, one or two releases all yielded a missing release count. |
| D3 | 6 | Three successor cases failed canonical identity or verification checks. A lookalike host, repository subpath and self-reference also failed rejection checks. |
| D4 | 3 | Two 1,000-day-old closed reports, two equally old open reports or two recent closed reports each counted toward current demand. |

Eight more cases covered unavailable release history, mismatched and archived successors, a same-author boundary at exactly 180 days, a missing license under truncation, repository URL query/fragment handling, future-dated commits and insufficient verification budget. During follow-up testing the query/fragment link was missed and a future commit was counted as activity. Both were fixed before final validation.

## Findings and changes

### D1 — Incomplete technical inspection

**Cause.** Static inspection reported truncation locally. Unknown test and CI coverage produced no tasks. Recovery interpreted an empty roadmap as feasible with minimal effort and the parent could still report completion.

**Correction.** TechnicalArchaeologyAssessment now exposes inspection_complete from structure, tree coverage, partial status, errors and unsupported files. The workflow propagates incomplete inspection. An incomplete empty tree does not establish missing source. Without an independently established hard constraint, incomplete inspection leaves feasibility and effort unknown and directs recovery to INVESTIGATE. No artificial modernization task, score penalty or confidence override was added. The existing rubric handles the unknown dimensions.

| Matched MIT fixtures with current demand | Status | Roadmap | Technical / effort scores | Suitability | Shared confidence | Verdict |
|---|---|---:|---|---:|---|---|
| Complete tree | completed | 2 | 65 / 90 | 66 | moderate | MODERNIZE |
| Truncated tree after fix | partial | 0 | unknown / unknown | 59 | moderate | INVESTIGATE |

Each replay used 14 mocked requests. The incomplete dossier still identifies truncation. Missing licensing continued to produce PASS under truncation. A clean no-task strategy control still selected REVIVE, and existing shared scoring integration tests passed. A fully inspected real-world revival was not tested.

### D2 — Release continuity

**Cause.** The history service used releases to construct timeline events but dropped the provider objects before maintenance analysis. Dossier history is built from evidence records and those events had none.

**Correction.** The existing response is handed to maintenance analysis through a transient source_releases field. Successful empty lists retain zero releases. Failed retrieval retains an unknown count. Bounded timeline processing now creates a stable record keyed by GitHub release ID with the actual tag, source URL and reported date. When publication is absent the timeline uses the supplied creation time, the claim labels it as creation, and published_at remains null.

**Result.** With old code, low issue pressure and two releases the classifier returned stable_complete. Zero and one release retained potentially_dormant. A 403 remained partial with no fabricated evidence. The tests count one release request and check IDs, URLs and tags in both exports. The previous timeline test now expects three records for repository, commit and release and checks the release URL and publication time.

### D3 — Successor identity and maintenance

**Cause.** The lifecycle extractor split at the first dot in a URL. The history layer then handled the surrounding sentence as a slug. The adapter treated an explicit reference as active without checking maintenance.

**Correction.** Parse GitHub repository links, Markdown links and slugs separately from prose. Reject invalid hosts, non-repository paths and self-references. An explicit reference begins unknown and does not establish a maintained fork. When at least two requests remain, the workflow can check the repository and one page of up to ten commits. It verifies distinct identity, owner/name, canonical GitHub location, archive and disabled status. Existing maintenance classification evaluates dated commits excluding future timestamps. An active label carries repository and commit evidence references.

**Result.** The original sentence pointing to succ/fork produced `https://github.com/succ/fork` with unknown maintenance when metadata was unavailable. That replay used 15 requests. A matching repository with recent meaningful activity earned active status. Old activity, future-only activity, mismatched identity, archive, unavailable lookup and insufficient budget did not. The low-budget control skipped the optional lookup.

### D4 — Historical interest versus current demand

**Cause.** Reliability downgrades did not prevent old observations from being counted as independent positives. Issue resolution state was ignored. Shared scoring could also re-read a historical record as demand based on its text.

**Correction.** Use the existing CURRENT_DEMAND_WINDOW of 180 days, inclusive, against the last update. Closed, merged and out-of-window GitHub observations are historical. They retain their source evidence and do not consume the current author's independence slot. The adapter supplies historical evidence IDs to the shared rubric so keyword matching cannot promote those records again. This list defaults to empty for existing results. Dossiers distinguish historical interest from current evidence. The existing 730-day reliability downgrade remains separate.

**Result.** The stale open and closed controls each retained both records but yielded zero current positives, unknown demand, no demand score and INVESTIGATE at 57. Two recent open requests still demonstrated demand. A recent closed pair did not. A current report at the 180-day boundary following the same author's older report counted once. The existing positive PyPI integration fixture now uses recent update times instead of fixed early-2025 updates. Its two-signal and provenance assertions were retained.

## Dossiers and outcomes

Saved JSON round-tripped through OpportunityDossier. Markdown and JSON contained the release references and preserved the distinction between creation and publication in the underlying evidence. The replay found zero unresolved dossier evidence issues. The stale-report Markdown retained the original issue text under historical interest. The quiet fixture produced INVESTIGATE at 57. Missing and ambiguous licenses produced PASS at 56. Scores are fixture-specific. A score is not a confidence level.

## Validation

| Check | Final result |
|---|---|
| New integration regressions | 22 passed |
| AFTERLIFE, dormancy, scoring and dossier selection | 268 passed, 2 skipped, 450 deselected |
| uv run pytest | 717 passed, 3 skipped in 36.63 seconds |
| uv run ruff check . | Passed |
| uv run ruff format --check . | 354 files already formatted |
| uv run mypy src | Passed, 167 source files |
| Git diff and cached diff whitespace checks | Passed, with Windows line-ending notices |

The three skips were optional live GitHub checks. The existing urllib3 optional PySocks warning remained. No live provider request was made.

## Remaining limitations

- Static completeness covers the bounded inspection plan. It cannot establish that a build or test suite passes. Unknowns still use the existing neutral scoring policy.
- Release history is limited to the existing bounded provider page. Previously saved dossiers do not acquire missing evidence retroactively.
- Verification handles an explicit GitHub successor using the existing request budget. Maintenance does not establish functional equivalence. Unlinked fork heuristics and broad competitor discovery remain unchanged.
- Recency uses the issue or pull request update timestamp. A metadata-only update can refresh an open report. No comment-level activity analysis was added.
- Discovery filter gaps and other findings outside D1–D4 remain out of scope.

## Files changed

- `src/reexist/afterlife/archaeology/service.py`
- `src/reexist/afterlife/demand/community.py`
- `src/reexist/afterlife/demand/deduplicator.py`
- `src/reexist/afterlife/demand/models.py`
- `src/reexist/afterlife/demand/service.py`
- `src/reexist/afterlife/history/lifecycle.py`
- `src/reexist/afterlife/history/service.py`
- `src/reexist/afterlife/history/successors.py`
- `src/reexist/afterlife/history/timeline.py`
- `src/reexist/afterlife/investigation/adapter.py`
- `src/reexist/afterlife/investigation/workflow.py`
- `src/reexist/afterlife/recovery/blockers.py`
- `src/reexist/afterlife/recovery/service.py`
- `src/reexist/afterlife/recovery/strategies.py`
- `src/reexist/dossiers/recovery.py`
- `src/reexist/models/investigation.py`
- `src/reexist/scoring/rubric.py`
- `tests/integration/test_afterlife_demand_service.py`
- `tests/integration/test_afterlife_reliability.py`
- `tests/unit/test_afterlife_history_timeline.py`
- `AFTERLIFE_RELIABILITY_FIX_REPORT.md` (this report)

All changes remain uncommitted for review. The three pre-existing reports were left untouched.
