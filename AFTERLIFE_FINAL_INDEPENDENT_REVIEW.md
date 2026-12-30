# AFTERLIFE final independent review

30 December 2026 · **HOLD** · Cancelled investigations still award current demand points to closed historical issues.

## Scope

Reviewed AFTERLIFE_VALIDATION_REPORT.md, AFTERLIFE_RELIABILITY_FIX_REPORT.md and AFTERLIFE_FINAL_RELIABILITY_REPORT.md. Compared the working tree on feat/final-mvp-integration against bfa5f8c and the earlier 8e17bd1 baseline. The first four corrections are already in bfa5f8c. The pending diff covers five AFTERLIFE production files and one integration test file. The final reliability report was untracked. No staged changes.

Traced history, dormancy, technical inspection, demand, successor verification, recovery, shared scoring, orchestration and dossier generation. Used in-memory HTTPX fixtures and SQLite with the existing reliability test harness. No source or test edits.

## Six previously reproduced defects

| # | Check | Independent assessment |
|---|---|---|
| 1 | Incomplete inspection raises suitability | **Pass for reported case.** Replayed complete MIT at 66 MODERNIZE and truncated at 59 INVESTIGATE. Both had moderate confidence. Incomplete scope leaves effort and feasibility unknown. Missing license still produces PASS. |
| 2 | Release history disappears | **Pass for continuity.** Zero, one, two and unavailable releases are distinguished. Saved classifications, URLs, IDs and tags survive Markdown and JSON checks. Missing publication dates remain null. Draft eligibility is a separate finding below. |
| 3 | Malformed or assumed active successor | **Pass for tested inputs.** Direct probes accepted dotted names with .git and punctuation, query strings and trailing slash, rejected a tree subpath and resolved separate upstream and successor commit references. Tests cover hostile hosts, self-links, archive, mismatched identity, unavailable metadata, stale or future activity and low budget. |
| 4 | Closed issues demonstrate demand | **Pass for completed assessments.** Closed and stale observations remain historical. Current unresolved requests and the inclusive 180-day boundary still count. Historical signals do not consume a current author's independent slot. |
| 5 | Keyword scoring bypasses history | **Partial, blocking.** Completed standalone assessments exclude timeline-only workaround records and preserve their text in both exports. Cancellation reproduces the original scores. EXPLORE merging also loses eligibility metadata. |
| 6 | Successor topic exclusions bypassed | **Pass.** Gaming and mixed cli/games stop before commits and produce no alternative or successor evidence. Score and verdict match identity blocking. Under exclusions an omitted topic field stays unknown. An explicit empty list or eligible topic permits activity verification. |

## New findings

### High · Historical demand leak at cancellation checkpoints

Replayed two distinct closed issues titled “Workaround for build 0” and “Workaround for build 1”. Raised asyncio.CancelledError from the mocked GitHub transport on either /pulls (after history) or /license (after demand). Inspected the runtime result before the normal test helper tried to index a completed candidate report.

| Last update | Completed demand score | Cancel at /pulls | Cancel at /license |
|---|---:|---:|---:|
| 5 days ago | unknown | 75 | 75 |
| 1,000 days ago | unknown | 60 | 60 |

All four cancelled results retained gh-issue-1 and gh-issue-2, had empty historical_demand_ids and returned INVESTIGATE. The incorrect demand dimension is confirmed. No unsupported REVIVE was observed.

In src/reexist/afterlife/investigation/workflow.py around lines 278–310 and 644–651, checkpoints include in-progress evidence but only completed candidate reports. The adapter at investigation/adapter.py lines 116–123 derives historical IDs exclusively from those reports. The shared rubric therefore accepts both records. Require cancellation regressions before and after demand collection. Preserve eligibility alongside checkpoint evidence, including when classification has yet to run.

### Medium · Unpublished drafts establish stable status

Compared no releases with two records marked draft=true, published_at=null and created five days ago on the same quiet repository. The release count rose from zero to two and potentially_dormant became stable_complete. The evidence said “Release v1 (created …)” and “Release v2 (created …)” without a draft qualifier. Verdict stayed INVESTIGATE without demand and MODERNIZE with the current demand pair.

afterlife/dormancy/analyzer.py lines 164–168 counts all records and classifier.py around line 292 uses that count for maturity. history/timeline.py labels creation versus publication but omits draft status. Retain draft provenance and test draft-only and mixed histories separately before treating drafts as released versions. Live visibility of drafts was not tested.

### Medium · EXPLORE merge loses historical IDs

Passed a completed AFTERLIFE result with two five-day-old closed workaround issues and an empty completed BEFORELIFE control through AgentOrchestrator._merge_results (src/reexist/agent/orchestrator.py lines 506–555). The two historical IDs became an empty list while issue evidence remained. Direct OpportunityScorer rescoring changed demand from unknown to 75.

The metadata loss and explicit rescoring result are reproduced. A changed standard EXPLORE verdict is **unproven**. Normal orchestration scores the foundations separately. Add a merge and serialization regression including reconciled evidence IDs before approving any shared orchestration change. No direct BEFORELIFE regression was observed. The shared rubric filter defaults to an empty exclusion list.

## Coverage and limitations

The 32 reliability cases cover all six original reproductions under normal completion. Saved dossier JSON round-trips, Markdown assertions and evidence-reference checks passed. REVIVE is covered by a no-work strategy control and scoring fixtures. A fully inspected real-world REVIVE remains unverified. The paired truncation control does not establish score monotonicity for every possible missing technical finding.

Older payloads default missing historical ID lists to empty and retain the observation-based fallback. Previously unclassified historical issues cannot be reconstructed from that fallback alone. No historical user database was replayed. No new database schema or dependency changes were found. Provider topic accuracy, real release visibility, live successor maintenance and functional equivalence remain unverified.

## Rerun results

| Check | Result |
|---|---|
| Reliability and scoring integration modules | 45 passed |
| Full offline pytest | 727 passed, 3 optional live GitHub checks skipped, 36.94 seconds |
| Ruff check and format check | Passed, 356 files formatted consistently |
| Mypy | Passed, 167 source files |
| Git diff and cached diff whitespace checks | Passed with Windows line-ending notices |

One existing urllib3 optional PySocks warning. No live GitHub requests. The additional probes were in memory and are not part of the passing test count.

## Commit recommendation

**HOLD.** Require the cancellation regression and correction before signing off on demand separation. Review draft eligibility and EXPLORE metadata retention separately for authorization. Only this review was created. No fixes, staging or commits.
