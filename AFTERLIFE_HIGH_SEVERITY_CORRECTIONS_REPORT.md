# AFTERLIFE high-severity corrections

**Final status — FIXED for H1–H5 in the offline reproductions.** The audit remains open for M1–M5. Live provider behavior is unverified.

## Starting point and method

30 December 2026. Branch `feat/final-mvp-integration` at `d046b230cc02598193df6336b4722013ebb3aa88`. Initial `git status -sb` showed only the tracking branch line. No staged, unstaged or untracked files. The audit and earlier reports were already present. They were left unchanged.

Read the audit, validation, reliability, independent review and corrections reports against the checkout. Used the existing Python environment with uv offline and sync disabled, isolated test storage, HTTPX mock transports and in-memory SQLite. No external repository execution. The runtime fixture uses org/tool, one candidate, up to 30 requests, and disables optional package providers. Saved foundation details and regenerated dossiers are part of the fixture. The new module is tests/integration/test_afterlife_high_severity.py.

## Red tests before production changes

The first run of `uv run pytest -q --tb=line tests/integration/test_afterlife_high_severity.py` produced **35 failed, 6 passed, 1 warning** in 9.74 seconds. A second run confirmed the individual assertions. All five groups failed before implementation.

| Group | Original failures / cases | Observations |
|---|---:|---|
| H1 | 15 / 15 | Bots scored 75 instead of unknown. One author or a mixed human/bot pair scored 75 instead of 60. The two-human controls had the right score but lacked author metadata. |
| H2 | 6 / 6 | Excluded forks reached alternatives. Mixed and unknown-topic cases set the maintained flag from a push. |
| H3 | 6 / 8 | Two independent reports produced zero demand records. Same-author, duplicate, closed and merged citations were missing. Anonymous PRs counted twice. Missing-time and bot controls passed. |
| H4 | 4 / 6 | Missing entries and omitted truncation were treated as complete. Null and malformed entries yielded PASS despite unknown feasibility. Explicit empty and truncated controls passed. |
| H5 | 4 / 6 | Both interruption types let the next transaction persist the interrupted insert or update. Ordinary OSError rolled back. |

Nine further cases cover partial personalized scoring, a matching excluded README target, a malformed multi-entry tree, and six interruptions before the first normalized row. The README and multi-entry cases failed on the initial correction and were resolved before final validation.

## Findings and corrections

### H1 · Author and bot eligibility

Use two recent open compatibility reports with distinct titles. Vary the users between two humans, the same user, dependabot[bot], a mixed pair and an account identified as Bot by GitHub. Run normally, interrupt demand entry, then separately interrupt /license. The timeline exposed issue text even when the community classifier skipped the author. The shared independent-record filter had no author handle to compare.

The provider actor now holds the existing login rules and recognizes the provider's Bot type. Provenance supplies author_handle and a backward-compatible author_is_bot flag on SourceMetadata. The flag defaults to false and is omitted when false. Community analysis and scoring use the same classification. The rubric rejects bot records before matching keywords. Existing source/author deduplication and historical IDs remain active.

All three paths return no demand score for bots, 60 for a single independent human and 75 for two independent humans. The bot-only final recommendation stays INVESTIGATE. Cancellation does not create an actionable verdict. Result JSON reload, EXPLORE merge and explicit rescoring retained eligibility. A truncated inspection with current workaround text, one bot and one human scored 60 with no profile, Python or Rust preferences. Confidence, feasibility, score and evidence reliability matched across those controls.

### H2 · Fork-list exclusions and maintenance

Inject next/tool created 700 days ago, updated four days ago and pushed three days ago. Exclude gaming, its games alias among mixed topics, or NEXT/tool by name. The fork model previously discarded topics, the classifier did not receive preferences and a newer push set has_maintained_fork. This affected recovery before an alternative was verified.

The history service now receives existing preferences. The classifier preserves topics, applies the shared exclusion matcher and prevents the same blocked identity from re-entering through an explicit reference. With domain restrictions, empty or omitted topics leave an unverified relationship outside actionable alternatives. Excluded candidates are absent. A qualifying cli fork remains discoverable with unknown maintenance. A push alone never sets the verified flag. Confirmed explicit successor activity still supports the maintained-successor PASS control. No extra production requests were introduced.

Excluded-only runs matched the no-fork control's verdict and score. Mixed lists retained the unrelated candidate. The README overlap test made zero requests to the excluded target.

### H3 · Pull-request citations

Return no issues and two open qualifying /pulls records with distinct IDs, users and /pull/1 and /pull/2 URLs. Previously observations counted without an evidence_record. The existing aggregation and dossier reference validator could only process supplied records.

The GitHub provenance converter accepts a typed PR and emits a separate gh-pr-ID namespace with repository, provider ID, author, source URL, state, creation and retrieval times, and last update in notes. Attributed non-bot PRs must construct their record before entering the observation list. Existing demand deduplication, historical classification, aggregation and dossier normalization now receive these records. Missing author is skipped. Missing required time yields partial coverage. No timestamp is invented.

Two independent PRs give two records and demand 75. One author gives two records but one independent same-kind signal and 60. An exact duplicate gives one record. Closed and merged reports retain historical citations without current points. Both exports contain IDs and URLs. Removing a counted record from the dossier catalog causes the existing validator to report a missing recovery reference. No synthetic references or dossier schema changes were needed.

### H4 · Tree coverage and the three-point difference

Return sha deadbeef with absent, null, invalid, or empty entries. Vary the truncation indicator separately. Entries used to default to an empty list and truncation to false. A separate failure turned an attempted but inconclusive inspection into a hard blocker. The model now requires entries, and only explicit false confirms non-truncation. Unknown coverage propagates through planning, structure, test/CI assessment and recovery. Visible files remain inspectable even if coverage is unknown. Invalid tree diagnostics are bounded locally so multiple validation errors cannot discard the investigation. An entirely absent assessment retains its existing blocker contract.

| Control with current demand | Complete | Feasibility | Technical / effort | Preliminary → final | Total / confidence |
|---|---|---|---|---|---|
| Empty, explicitly complete | Yes | Infeasible, critical source missing | 15 / 90 | MODERNIZE → PASS | 56 / moderate |
| Missing, malformed, omitted coverage or truncated empty | No | Unknown, no confirmed absence | unknown / unknown | INVESTIGATE → INVESTIGATE | 59 / moderate |

The confirmed-empty control's preliminary task-based MODERNIZE and provisional effort are pre-existing. The shared hard blocker correctly forces PASS. The rubric imputes 50 for each missing dimension. The change is 0.20 × (50 − 15) + 0.10 × (50 − 90) = +3. This is consistent with the existing neutral-imputation contract. The underlying dimensions remain unknown. The number cannot establish feasibility or justify revival. No score weights, confidence policy or verdict thresholds were changed. The earlier normal versus truncated nonempty control still prevents MODERNIZE from becoming REVIVE.

### H5 · Atomic persistence

Save an eight-record result in a fresh in-memory database. Inject KeyboardInterrupt, asyncio.CancelledError or OSError inside EvidenceRepository._upsert_in_conn, either immediately after the investigation write or after two normalized writes. Repeat over a prior one-record investigation. Check the original exception object, connection state, subsequent successful transaction, saved snapshot, details and normalized rows, then retry the save successfully.

The SQLite context manager caught Exception, which missed both interruption classes. It now rolls back on BaseException and re-raises. All 12 combinations passed. Inserts leave no record, updates preserve the original record, and successful retries persist all eight normalized records. Connection lifetime and nesting behavior are unchanged. The injection was synchronous. Natural async cancellation during a synchronous SQLite call was not reproduced.

## Compatibility and existing tests

The first full run after the initial patch exposed three failures (782 passed, 3 failed, 3 skipped). The final implementation preserves safe inert-file inspection when coverage metadata is missing and the hard blocker for an entirely absent assessment. Both original tests passed unchanged.

Two fork tests required the updated evidence contract. The unit test retains the explicit, unmodified and potentially maintained classifications and now checks unknown verification status instead of confirming maintenance from a push. The evaluation keeps its potentially dormant / PASS expectation with a published successor announcement, distinct metadata and recent commit evidence. It also checks the push-only path separately as INVESTIGATE. No tests were removed, skipped or marked expected failures.

The 49 earlier cases passed unchanged. They cover (1) inspection truncation, (2) release continuity, (3) normalized and verified successors, (4) historical closed issues, (5) historical keyword exclusions, (6) explicit successor topics, (7) cancellation eligibility, (8) draft/undated release exclusion and (9) EXPLORE serialization and rescoring. BEFORELIFE production code was untouched. The shared metadata flag is optional for old records. Stored JSON cannot retroactively supply authors that were never recorded.

## Final validation

All pytest rows use `uv run pytest -q --tb=line` followed by the selection shown. The first five are separate invocations on tests/integration/test_afterlife_high_severity.py. Selections overlap. Every pytest run reported one existing urllib3 optional PySocks warning.

| Selection or command | Actual result |
|---|---|
| -k 'author_eligibility or partial_keyword' | 16 passed, 34 deselected |
| -k fork | 7 passed, 43 deselected |
| -k pr_citations | 8 passed, 42 deselected |
| -k tree_coverage | 7 passed, 43 deselected |
| -k atomic_save | 12 passed, 38 deselected |
| tests/integration/test_afterlife_high_severity.py | 50 passed in 11.36s |
| tests/unit -k afterlife | 97 passed, 490 deselected |
| tests/integration -k afterlife | 151 passed, 34 deselected |
| tests/integration/test_afterlife_reliability.py | 49 passed |
| -k explore | 25 passed, 772 deselected |
| -k beforelife | 57 passed, 740 deselected |
| Full suite | 794 passed, 3 skipped, 1 warning in 82.26s |
| uv run ruff check . | All checks passed! |
| uv run ruff format --check . | 360 files already formatted |
| uv run mypy src | Success: no issues found in 167 source files |
| git diff --check and git diff --cached --check | Passed with LF/CRLF notices on three tracked files |

The three skips are disabled live GitHub tests. All reported provider behavior is offline. No new dependencies, schema changes, staging or commits.

## Files changed

Production paths relative to src/reexist.

| File | Reason |
|---|---|
| intelligence/github/models.py | Actor bot classification, optional fork topics and explicit tree coverage |
| intelligence/github/provenance.py | Attributed issue/PR records and unknown tree coverage disclosure |
| models/evidence.py | Optional bot indicator in existing source metadata |
| scoring/rubric.py | Filter identified bots before demand text matching |
| afterlife/demand/community.py | Shared author classification and mandatory record creation for PR observations |
| afterlife/history/service.py | Forward discovery preferences |
| afterlife/history/successors.py | Preserve fork topics, filter identities and separate push hints from verification |
| afterlife/investigation/workflow.py | Pass request preferences to history |
| afterlife/investigation/adapter.py | Use actual maintenance status for alternatives |
| afterlife/archaeology/planner.py | Carry unknown tree coverage in the plan |
| afterlife/archaeology/structure.py | Carry unknown tree coverage in structure |
| afterlife/archaeology/testing_ci.py | Avoid unsupported absence claims |
| afterlife/archaeology/service.py | Check explicit coverage and bound malformed-tree diagnostics |
| afterlife/recovery/blockers.py | Distinguish inconclusive inspection from a confirmed blocker |
| memory/database.py | Roll back interrupted transactions |

Tests and documentation relative to the repository root.

- tests/integration/test_afterlife_high_severity.py — 50 new offline regression cases.
- tests/unit/test_afterlife_history_successors.py — separate fork classification from verified maintenance.
- tests/evaluation/test_afterlife_evaluation_dataset.py — verified successor and push-only controls.
- AFTERLIFE_HIGH_SEVERITY_CORRECTIONS_REPORT.md — this report.

## Remaining scope and limits

All five medium audit findings remain open.

- **M1** A malformed issue can erase unrelated findings. Only the H4 tree response received local error bounding. The multi-entry tree regression covers this narrow overlap. Issue pagination and generic error handling were unchanged.
- **M2** Duplicate IDs with conflicting sources can count twice. Exact PR duplicates were tested. The general conflict policy was unchanged.
- **M3** Future release dates can drive successor research.
- **M4** Interrupted file export can truncate a prior file. SQLite rollback does not protect file output.
- **M5** Rescoring legacy results without classification metadata can restore historical demand.

Fork topics and actor identity remain provider-dependent. Verified activity alone cannot establish functional equivalence. No live repository, external code execution, crash-recovery or power-loss testing was performed.
