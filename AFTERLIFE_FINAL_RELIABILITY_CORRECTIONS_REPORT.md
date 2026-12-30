# AFTERLIFE final reliability corrections

30 December 2026 · feat/final-mvp-integration · HEAD bfa5f8c

**All three findings were reproduced and corrected offline.** The starting tree included the prior two unstaged reliability corrections and both untracked final reports. All four requested reports were available, including AFTERLIFE_FINAL_INDEPENDENT_REVIEW.md. This review baseline includes those pending changes.

## Reproduction and results

Use tests/integration/test_afterlife_reliability.py with the existing HTTPX mock, in-memory SQLite, explicit org/tool target, 30-request limit and disabled package providers. The helper reloads saved details and the dossier, then round-trips JSON. Run the following selection against the starting implementation with the new tests applied, then against the corrected implementation.

    uv run pytest -q tests/integration/test_afterlife_reliability.py -k "checkpoint_demand or release_publication or release_drafts or explore_"

Before production edits, **16 failed and 1 passed**. All nine cancellation, five release and two EXPLORE exclusion cases failed. The legacy control passed. After corrections, **17 passed**. An additional assertion in the legacy case caught a dangling ID during implementation and passed after source validation.

### 1. Cancellation

Create two issues titled “Workaround for build 1” and “Workaround for build 2”. Compare completion with mock cancellation on /pulls after history, /git/trees/ during inspection and /license after demand. All three interruptions gave the same results at each age.

| Issue pair | Before cancellation fix | After fix and completed control |
|---|---:|---:|
| Closed 5 days ago | 75 | Unknown |
| Closed 1,000 days ago | 60 | Unknown |
| One closed and one open, both recent | 75 | 60 |

The checkpoint retained timeline evidence before a completed candidate report existed. The adapter only read exclusions from those completed reports. It now combines completed reports with checkpoint_historical_ids on AfterlifeInvestigationOutput. The workflow uses the same state and inclusive 180-day update policy before keyword classification, then takes the demand assessment's IDs once available. Each snapshot retains only matching pending evidence IDs. Completed candidates supply their own exclusions.

Cancelled results remain cancelled. An absent demand score remains unknown. Both titles survive Markdown and JSON export, and historical IDs match the completed control. No invented observations, confidence adjustments or negative demand points.

### 2. Release drafts and missing dates

On a quiet repository, supply two draft records created five days ago, then repeat with two non-drafts lacking publication dates. Mix each draft pair with one or two releases published 500 days ago. Include a successor announcement in the unpublished bodies. Separately combine two null-publication drafts with a feature-complete README.

The analyzer counted all records and substituted creation for publication. Two drafts or two undated records therefore established stable_complete. GitHubRelease now exposes a derived confirmed_publication value. Dormancy counts only non-draft publication dates at or before observation. Unavailable retrieval stays unknown. A successful page containing only drafts or undated entries has zero confirmed publications and unknown release age.

| Fixture | Confirmed releases | Classification |
|---|---:|---|
| Two drafts or two undated records | 0 | potentially_dormant |
| One published plus drafts | 1 | potentially_dormant |
| Two published plus drafts | 2 | stable_complete |
| Drafts plus explicit feature-complete README | 0 | stable_complete from README |

Timeline evidence keeps source URLs, labels drafts and unverified publication, and identifies creation dates without populating published_at. Both exports retain the records. Unpublished bodies cannot initiate successor verification. Existing positive maturity fixtures now supply explicit publication dates. Separate missing-date tests retain null publication and traceability assertions.

### 3. EXPLORE handoff

Merge the completed recent closed pair or mixed pair with an empty BEFORELIFE control using AgentOrchestrator._merge_results in EXPLORE mode. Serialize and reload InvestigationResult, then explicitly call OpportunityScorer.score_opportunity. Previously the merge dropped both historical IDs or the single mixed-case ID. Rescoring now returns unknown for the closed pair and 60 for the mixed pair.

The merge validates each foundation's exclusions against its own source records and retains IDs surviving evidence reconciliation. A legacy payload missing historical_demand_ids still loads. A dangling ID from another foundation cannot suppress a current record. The original review demonstrated explicit rescoring leakage. No change to a standard EXPLORE verdict was established.

## Contracts and regression validation

Shared EvidenceRecord, InvestigationResult, score weights, confidence and verdict rules are unchanged. AFTERLIFE checkpoints add an optional default-empty list omitted when empty. The workflow writes it, the adapter projects it into the existing result field, and saved foundation details can reload it. The shared EXPLORE/COMPARE merge preserves that field. The rubric already filters it. The GitHub release property is derived and adds no serialized provider field. No BEFORELIFE code, database schema or dependencies changed.

| Check | Result |
|---|---|
| Reliability integration module | 49 passed, including 32 prior controls |
| AFTERLIFE, demand, cancellation, release, dormancy, EXPLORE, BEFORELIFE, scoring and dossier selection | 363 passed, 2 optional skips, 382 deselected |
| Full uv run pytest | 744 passed, 3 optional skips in 37.22 seconds |
| Ruff check and format check | Passed, 357 files formatted consistently |
| Mypy | Passed, 167 source files |
| Git diff and cached diff whitespace checks | Passed with Windows line-ending notices |

Prior controls reconfirmed incomplete inspection does not improve the paired suitability score, published releases survive classification and export, successor identity and maintenance require verification, closed issues cannot establish current demand, timeline keywords cannot restore historical points, and excluded topics stop successor activity checks. Existing REVIVE, INVESTIGATE and PASS tests passed. One existing urllib3 optional PySocks warning remained.

## Files edited for these three corrections

- src/reexist/afterlife/demand/community.py
- src/reexist/afterlife/investigation/models.py
- src/reexist/afterlife/investigation/workflow.py
- src/reexist/afterlife/investigation/adapter.py
- src/reexist/agent/orchestrator.py
- src/reexist/intelligence/github/models.py
- src/reexist/afterlife/dormancy/analyzer.py
- src/reexist/afterlife/history/lifecycle.py
- src/reexist/afterlife/history/timeline.py
- tests/evaluation/test_dormancy_evaluation.py
- tests/integration/test_afterlife_reliability.py
- AFTERLIFE_FINAL_RELIABILITY_CORRECTIONS_REPORT.md

## Limits

Offline only. Three live GitHub checks were disabled. No live provider behavior was verified. Counts describe the bounded release page. Historical eligibility uses issue updates and existing state metadata. Legacy results missing classification data cannot be backfilled reliably from text alone. Cancellation tests exercise three provider boundaries and preserve findings through the latest checkpoint. No staging or commits.
