# AFTERLIFE evidence lifecycle audit

30 December 2026 · **HOLD** · feat/final-mvp-integration at bfa5f8c plus the existing working changes

## Scope and method

All five reports were present and reviewed. None was missing.

- AFTERLIFE_VALIDATION_REPORT.md
- AFTERLIFE_RELIABILITY_FIX_REPORT.md
- AFTERLIFE_FINAL_RELIABILITY_REPORT.md
- AFTERLIFE_FINAL_INDEPENDENT_REVIEW.md
- AFTERLIFE_FINAL_RELIABILITY_CORRECTIONS_REPORT.md

Reviewed the actual checkout including 14 modified tracked files and three existing untracked reports. No staged changes. Used the existing offline environment, isolated SQLite databases, HTTPX mock transports and temporary Python input. No product, test, dependency or schema edits. Only this report was added.

For reproduction, use tests/integration/test_afterlife_reliability.py helpers _run, _issues, _workarounds and _date with the transport from test_afterlife_pipeline.py. Default target org/tool, MIT, 500-day inactivity, one candidate, 30 requests, optional package providers disabled. Unless specified, use _issues() for two distinct open reports updated five days ago. Override the named endpoint in memory. For failures inspect InvestigationRuntime.investigate and get_saved directly because a failed run may have no candidate report. Scores below are fixture outputs. Malformed provider cases are controlled fault injections.

## Lifecycle and contracts

Paths in this report are relative to src/reexist unless stated otherwise. The numeric labels follow the requested audit checklist. Successor verification runs before final scoring.

```text
1 discovery -> 2 bounded GitHub retrieval -> 3 typed history and timeline
  -> 4 current/historical eligibility -> 6 dormancy -> 5 technical inspection
  -> 7 demand -> dependencies, security, licensing -> 9 successor verification
  -> recovery and adapter -> 8 shared assessment
       ^                         |
10 checkpoint / partial failure  +-> 13 EXPLORE merge -> 14 optional rescoring
                                 |
                       11 SQLite save <-> 12 model reload
                                 |
                       dossier assembly and reference validation
                            /                      \
                    15 Markdown                 16 JSON
```

- **Discovery and retrieval.** afterlife/discovery/collector.py collects provenance by repository ID. prioritizer.py enforces hard filters and ranks accepted candidates. Explicit target selection can override an exclusion with a warning. That exception does not authorize unrelated forks. intelligence/github/client.py validates bounded responses. afterlife/history/service.py passes source objects to classifiers and timeline.py creates dated records. Issue publication is creation time, whereas demand recency uses last update.
- **Classification and inspection.** afterlife/dormancy/analyzer.py and classifier.py distinguish missing history, activity, explicit statements and maturity. archaeology/service.py measures static coverage. recovery/blockers.py, service.py and strategies.py map evidence to constraints, effort and preliminary strategy. Unknown execution remains distinct from a successful build.
- **Eligibility and assessment.** afterlife/demand/community.py checks closure and the inclusive 180-day window before keyword matching. deduplicator.py checks URL, content and author. service.py separates positive, negative and historical observations. history/successors.py verifies explicit successors. investigation/workflow.py aggregates completed and in-flight evidence. adapter.py projects alternatives and historical_demand_ids. scoring/rubric.py independently evaluates eligible text. scoring/confidence.py evaluates confidence separately.
- **Handoffs.** investigation/evidence.py keeps the first record per ID. agent/synthesis.py instead quarantines conflicting attributions. agent/orchestrator.py retains exclusions belonging to source records surviving reconciliation. Normal strategy selection scores foundations separately. Explicit rescoring of the merged model is a separate check.
- **Persistence and output.** runtime.py captures FoundationDetails. memory/repositories.py stores request, result, details and normalized evidence in one transaction. dossiers/saved.py rebuilds from the saved snapshot. assembly.py, recovery.py and evidence.py project and check references. Markdown and JSON are presentations. The dossier does not carry the full InvestigationResult exclusion list. A successful dossier validation cannot detect a source never supplied to it.

## Nine prior defects

All nine original regressions passed in their tested scope. The separate findings below limit wider guarantees.

| # | Previously reproduced defect | Independent check |
|---|---|---|
| 1 | Truncation improved MODERNIZE to REVIVE | Normal 66 MODERNIZE, truncated 59 INVESTIGATE, both moderate confidence. Empty-tree boundary below. |
| 2 | Release history dropped | Published zero, one and two controls, failed retrieval, tags, dates, URLs and both exports passed. |
| 3 | Successor URL and assumed activity | Dotted links, slugs, Markdown, query/fragment, lookalike hosts, invalid subpaths, archive, identity mismatch, future commits and budget controls passed. Null topics under exclusions stayed unknown. |
| 4 | Old closed issues demonstrated demand | Closed and stale reports retained but excluded. Fresh open reports demonstrated demand. Same-author 180-day boundary passed. |
| 5 | Historical workaround text scored | Closed 5-day and 1,000-day pairs had no demand score. A mixed pair retained 60. Closed decline text did not create a negative score. |
| 6 | Explicit successor topic bypass | Gaming and mixed cli/games blocked before commits. Empty supplied topics and eligible topics allowed verification. Omitted topics remained unknown with exclusions. Fork-list path differs. |
| 7 | Cancellation lost exclusions | All nine controls at pulls, tree and license matched completion. Independently reloaded cancelled stale issues with both IDs and no current demand. |
| 8 | Drafts established completion | Draft-only and undated records added zero confirmed publications. Mixed pages counted dated non-drafts. Independent README stability remained possible. |
| 9 | EXPLORE dropped exclusions | Merge, JSON round-trip and explicit rescoring passed. Additional partial runtime probes below. |

## Additional reproducible findings

No critical finding was established. High findings affect recommendations or durable evidence integrity. Medium findings affect partial recovery, trust or export accuracy. Recommendations are proposals only.

### High · H1 · Bot and author filters disappear in shared scoring

Set both issue logins to dependabot[bot]. Community demand was unknown with zero independent positives. Shared demand scored 75 and changed the preliminary INVESTIGATE to PROTOTYPE at 66. Cancel at /license and demand still scores 75, although the verdict stays INVESTIGATE. With one human author and distinct same-kind titles “Python 3.12 compatibility needed” and “Compatibility on windows”, one independent signal scored as two at 75.

Community filtering does not govern timeline records. intelligence/github/provenance.py issue_to_evidence omits author metadata used by scoring/evidence.py. scoring/rubric.py checks historical IDs but independently rematches text. Carry bot eligibility and author identity into both checkpoint and completed scoring. Retest distinct humans, same-author and bot-only reports without changing legitimate current keyword scoring.

### High · H2 · Fork-list alternatives bypass exclusions

Return one unarchived next/tool from /forks, created 700 days ago, updated four days ago, pushed three days ago, with topic gaming. Exclude gaming, then separately exclude next/tool by name. Both runs retained a low_activity alternative, preliminary PASS and final PROTOTYPE. Without the fork, the same demand fixture returned MODERNIZE.

GitHubFork in intelligence/github/models.py drops topics. afterlife/history/successors.py treats a later push as a potentially maintained fork and sets has_maintained_fork. The explicit successor gate in investigation/workflow.py never checks this path. Apply name and topic checks before any fork affects recovery or alternatives. Keep unavailable eligibility unverified. Require maintenance evidence before treating a newer push as an adequate successor.

### High · H3 · Pull requests establish demand without dossier sources

Return no issues and two open /pulls with the _issues() titles, users and dates and URLs ending /pull/1 and /pull/2. Demand was demonstrated with zero demand evidence records. The shared demand dimension was unknown, yet the result was MODERNIZE at 57. Neither export included the pull URLs. The dossier validator reported zero issues.

afterlife/demand/community.py creates PR observations without evidence_record. service.py counts them but only collects attached records. dossiers/recovery.py therefore has no citations. Create stable, attributed PR records and require traceable support for counted signals. Verify deduplication, merged/closed exclusions and both exports.

### High · H4 · Missing tree payload becomes negative evidence

Return only {"sha":"deadbeef"} for the tree. The runtime reported complete inspection, missing critical source, infeasible and PASS at 56. An explicitly empty complete tree behaved identically. An empty truncated tree produced unknown feasibility and INVESTIGATE at 59.

GitHubTree defaults absent entries to [] and truncation to false. archaeology/service.py and recovery/blockers.py then infer confirmed absence. Require actual tree coverage before asserting missing source. Treat malformed payloads as partial. The truncated empty control also shows a three-point rise when a known blocker becomes unknown. This did not produce REVIVE. Keep the distinction between abstention and positive suitability visible.

### High · H5 · Interrupt can leave a partially saved transaction

In fresh in-memory SQLite, call InvestigationRepository.save_result with an eight-record result. Inject KeyboardInterrupt or asyncio.CancelledError at EvidenceRepository._upsert_in_conn after the investigation insert. The connection remained in_transaction. Enter a second successful db.transaction() on that connection and execute SELECT 1. The saved result now exists with zero normalized evidence rows. OSError rolled back properly.

memory/database.py catches Exception, which misses both interruptions. memory/repositories.py relies on that transaction. A reused connection can commit mismatched snapshots. Roll back on every exceptional exit, re-raise, and test interrupted insert and update. This probe injected an interruption synchronously. It does not establish normal async cancellation during a synchronous write.

### Medium · M1 · One malformed issue can erase unrelated findings

Remove updated_at from the second issue. The page lost the valid first issue too, returning partial, six records, unknown demand and GITHUB_INVALID_QUERY. Replace the second item with {"broken":true} and the entire result fails with AFTERLIFE_PIPELINE_ERROR and zero evidence. The validation message measured 1,278 characters.

intelligence/github/client.py validates the whole page in one collection. provenance.py routes validation through ValueError into a query error. models/investigation.py limits messages to 1,000 characters, causing a second exception. investigation/workflow.py falls back to a failed result. Bound and sanitize provider diagnostics, distinguish response errors, preserve validated rows and mark coverage partial.

### Medium · M2 · Duplicate ID with conflicting sources counts twice

Give issue 2 issue 1's ID while retaining distinct numbers, URLs and users. Demand reported two independent signals and demonstrated status, but only gh-issue-1 survived aggregation. The shared demand score was 60. Both history and demand references raised source_mismatch in the dossier.

afterlife/demand/deduplicator.py does not reconcile source IDs. investigation/evidence.py silently keeps the first. Quarantine conflicting IDs before counting, surface uncertainty and use one attribution policy through export. An exact duplicate control counted once.

### Medium · M3 · Future publication can drive successor research

Give v1 a creation date five days ago, publication 60 days in the future and body “Project moved to next/tool.v2”. Provide matching successor metadata and a three-day-old commit. Dormancy counted zero releases, yet the timeline called v1 published and the successor became active. Preliminary PASS and shared PROTOTYPE replaced the no-release MODERNIZE control.

afterlife/dormancy/analyzer.py checks the observation time. GitHubRelease.confirmed_publication, history/timeline.py and history/lifecycle.py do not enforce that bound consistently. Use one observation time across the three consumers. Preserve anomalous dates as unverified and exclude their announcements from action.

### Medium · M4 · Interrupted export truncates an existing file

Export a valid saved result to a temporary file with cli/dossier_commands.py. Interrupt render_json or render_markdown before writing and the old file survives. Instead wrap the destination's write to accept 16 characters then raise OSError. Existing JSON shrank from 19,582 to 17 bytes and Markdown from 10,572 to 16 bytes. The database remained readable.

run_dossier writes directly to the destination. Write a sibling temporary file and replace the destination only after successful close. Test both formats and cleanup on failure.

### Medium · M5 · Legacy result rescoring can restore historical demand

Save two recent closed workaround reports. Drop historical_demand_ids from the InvestigationResult payload to simulate a legacy record, reload and explicitly rescore. Unknown demand became 75. Current unmodified saved records retained both IDs and stayed unknown.

models/investigation.py defaults the absent list to empty and scoring/rubric.py cannot distinguish unavailable classification from eligibility. This is a legacy limitation, not a new EXPLORE merge regression. Recover exclusions from trustworthy saved details where possible. When unavailable, flag incomplete eligibility before retrospective scoring. Do not infer activity from issue creation time alone.

## Failure handling and compatibility

- Empty issues gave completed INVESTIGATE at 57 with unknown demand. A failing issue endpoint gave partial INVESTIGATE at 57 with an error. Missing release retrieval stayed unknown. A contradictory current pair produced contradictory demand and 55. Unknown repository history and explicit stability are covered by the classifier tests. An archived upstream remained classified archived. Archival alone did not block a proposed modernization.
- Repeated the same explicit target with no profile, Python and Rust language preferences. Evidence IDs, moderate issue reliability, demand 75, suitability 66 and moderate confidence were unchanged. Explicitly selecting an excluded target followed the documented override. No direct BEFORELIFE scoring regression was observed.
- Reopened a temporary SQLite file. All eight normalized records were present. Both historical IDs survived and explicit rescoring remained unknown. In separate mocked EXPLORE runtime runs with target org/tool, the linked investigation was partial. Reloaded closed-only and mixed controls retained two and one exclusions respectively. Explicit scores were unknown and 60. Neither dossier reported broken references. This checks a partial linked run, not complete live discovery.
- **Unverified risk, static scope.** Replacing pyproject.toml with malformed TOML set is_dynamic_incomplete but still yielded completed MODERNIZE at 66, equal to the valid control. archaeology/service.py records a risk separately from file coverage. No score increase or unsupported REVIVE was reproduced. Test a case where unresolved dependency extraction materially affects feasibility before changing that policy.
- **Unverified risk, presentation.** A cancelled dossier retained stale open issue claims without the internal historical ID list. The saved result retained the exclusions. No incorrect score arose from dossier rendering. If standalone exports must communicate per-item eligibility, add explicit presentation labels and a consumer test. Avoid treating a presentation document as a rescorable result.

## Independent validation

| Check | Result |
|---|---|
| Full offline pytest | 744 passed, 3 skipped in 37.65 seconds |
| Reliability integration module | 49 passed |
| Last correction selection | 17 passed, 32 deselected |
| Ruff check and format check | Passed, 358 files already formatted |
| Mypy | Passed, 167 source files |
| Git diff and cached diff whitespace checks | Passed with Windows line-ending notices |

The selected cases overlap the full suite. One existing optional urllib3 PySocks warning remained. Ad hoc fault injections ran outside the test suite and are not included in these counts. No live requests were made. Three optional GitHub tests were disabled. Live authentication, quotas, real-world frequency of malformed metadata, provider visibility and production recall remain unverified.

## Recommendation

**HOLD.** The reported baseline is reproducible. The strongest blockers are unqualified demand, excluded fork influence, uncited PR demand, missing tree data treated as proof and interrupted transaction integrity. Add red regression cases for those paths before separate implementation approval. No changes were staged or committed.
