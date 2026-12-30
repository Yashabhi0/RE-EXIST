# Independent AFTERLIFE H1–H5 verification

**HOLD.** The original five reproductions now pass, but evidence eligibility and persistence are still inconsistent at the boundaries below. The most consequential paths are unattributed issues establishing demand, an excluded fork returning through linked search, and PRs from unrelated repositories being counted as local demand.

## Checkout and scope

Branch `feat/final-mvp-integration`, HEAD `d046b230cc02598193df6336b4722013ebb3aa88` (mvpi). No staged changes. At review start there were 17 modified tracked files (15 production and two test files, 136 insertions and 46 deletions), plus untracked AFTERLIFE_HIGH_SEVERITY_CORRECTIONS_REPORT.md and tests/integration/test_afterlife_high_severity.py. These match the corrections report. Its clean starting state describes the time before implementation. Ordinary git diff omits both untracked files. They must be considered separately. No unexpected tracked changes were found.

Read the corrections report and AFTERLIFE_EVIDENCE_LIFECYCLE_AUDIT.md in full, along with AFTERLIFE_VALIDATION_REPORT.md, AFTERLIFE_RELIABILITY_FIX_REPORT.md, AFTERLIFE_FINAL_RELIABILITY_REPORT.md, AFTERLIFE_FINAL_INDEPENDENT_REVIEW.md and AFTERLIFE_FINAL_RELIABILITY_CORRECTIONS_REPORT.md. None missing.

Inspected the working diff, all three changed or new test files, the earlier regression module and downstream consumers. Used existing tests plus temporary Python input, HTTPX MockTransport, fresh in-memory SQLite and saved result reload. No permanent probes, product edits, test changes or configuration changes. Only this report was created.

### Reproduction baseline

Use tests/integration/test_afterlife_pipeline.py::_make_gh_transport, test_afterlife_reliability.py::_issues and test_afterlife_high_severity.py::_fork. Run InvestigationRuntime with org/tool, “Evaluate CLI recovery”, 30 requests, one candidate, disabled PyPI, OSV and deps.dev. Change only the stated inputs. Read get_saved, parse FoundationDetails, load_dossier and render both formats. Demand scores below refer to OpportunityScorer.score_opportunity on the reloaded result unless identified as total suitability. EXPLORE strategy selection and explicit rescoring are distinct.

| Correction | Independent result | Decisive evidence |
|---|---|---|
| H1 | Partially verified | Newly attributed bots filtered, but two authorless issues demonstrated demand. Dropping the optional bot flag restored points. |
| H2 | Partially verified | Local exclusions worked. Linked search rediscovered an excluded repository and promoted it to active. |
| H3 | Partially verified | Normal PR citations survived. Incorrect repository URLs still supported demand and passed validation. |
| H4 | Partially verified | Missing tree and truncation checks worked. A malformed entry type still became confirmed absence. |
| H5 | Partially verified | All 18 standalone interruption probes passed. Nested commits escaped rollback and closing inside a transaction masked the interruption. |

## H1 · Author and bot eligibility

**Verified.** GitHubActor.is_bot combines login markers and provider type. issue_to_evidence adds SourceMetadata to timeline and demand records. The rubric removes flagged bots before keyword matching. independent_records checks author handle per hostname. The existing tests cover demand-entry and license cancellation, partial keyword-only scoring, serialization, profile changes and merge. Additional runtime controls gave the following results.

| Input | Community result | Shared demand |
|---|---|---:|
| Two distinct humans | Demonstrated, 2 | 75 |
| Same human, identical or different same-kind titles | Limited, 1 | 60 |
| Dependabot-only or nonstandard logins typed Bot | Unknown, 0 | Unknown |
| One bot and one human | Limited, 1 | 60 |
| Bot-only PRs including typed Bot | Unknown, 0 | Unknown |
| Bot-only truncated run or license interruption | No actionable verdict | Unknown |
| Same human, compatibility issue plus continued-usage PR | Demonstrated, 2 | 60 |
| Issue and PR with the same URL | Limited, 1 | 60 |
| Two issues without user fields | Demonstrated, 2 | 75 |

**High · Unknown authors count as independent.** Remove user from both recent issue rows. The result was MODERNIZE at 66 with moderate confidence. Community analysis accepts missing issue users while skipping missing PR users. The deduplicator only tracks a known login, and the shared scorer falls back to distinct URLs. Preserve the reports as observations and distinguish unknown authorship from established independent human demand.

**High · Legacy bot fallback.** Start with two fresh dependabot[bot] records scoring no demand. Remove only metadata.author_is_bot from the serialized records and reload. Explicit rescoring gave 60 because the common handle deduplicated but no longer excluded them. Removing metadata entirely gave 75. This is a compatibility gap in the new flag design. No current round-trip dropped the flag spontaneously. Use known bot login evidence when available and retain uncertainty for unclassified legacy authors.

**Medium · Different independence units.** In the mixed issue/PR case the community key is (kind, login), while shared scoring uses (host, login). Different kinds can count as two signals from one person. This is an existing policy difference, not proof of two users. Clarify the unit of independence in demand reporting. Equal numeric IDs in distinct issue and PR namespaces with different URLs were correctly kept separate.

## H2 · Fork and successor exclusions

**Verified locally.** With gaming excluded, direct topic matches and mixed cli/games were removed before alternatives. Name exclusions worked case-insensitively. Missing, null and empty fork topics under restrictions did not yield alternatives. A newer cli fork had unknown maintenance and did not set has_maintained_fork. Archived forks were not promoted. A blocked README overlap made no successor call. Explicit target override permitted org/tool while excluding next/tool. An explicit successor with mismatched owner, upstream ID, disabled or archived metadata stayed unknown without commit retrieval. A valid distinct identity with recent activity earned active status.

**High · Excluded repository re-enters through linked research.** Return next/tool with gaming from /forks and exclude gaming. Standalone AFTERLIFE removed it. Feed successor_targets from the resulting history (empty) into CrossLifecycleRepositoryResearch.discover using validated_problem(problem_result()) from tests/unit/test_repository_search.py, objective “Detect lockfile drift”, one candidate, eight requests and exclude=org/tool. Return the same ID 2 and slug from /search/repositories with fork=true, description “Detect lockfile drift” and omitted topics. Provide an attributed README at /next/tool/blob/main/README.md saying “This tool can detect lockfile drift before CI builds.” and a two-day-old commit. The linked service fetched README and commits and returned next/tool as an **active maintained alternative**. Supplying gaming directly on successor metadata blocked it.

The exclusion set is local to history/successors.py. Removed identities are absent from the handoff. Discovery and cross_lifecycle_research.py treat absent repository topics as an empty list. Preserve rejected identities within the investigation and require resolved domain eligibility on secondary paths. This reproduced the service handoff with a controlled validated problem. A changed end-to-end EXPLORE verdict was not established.

**Medium · Inconsistent empty topics and identity.** With a README pointing to next/tool, topics=[] on both fork and repository and gaming excluded, the explicit path fetched commits, set the maintained flag and returned ACTIVE. Missing repository topics stayed unknown. Explicit empty lists are allowed by an earlier successor test, whereas the fork-only path abstains. This proves inconsistent policy, not that the untagged fixture belongs to gaming. Separately supply an eligible next/tool fork with html_url pointing to github.com/blocked/tool and explicitly exclude blocked/tool. The retained alternative still linked to the excluded URL. Validate canonical identity before exposing a fork link and reconcile the two topic policies.

## H3 · PR traceability

**Verified for valid records.** Two independent open PRs yielded gh-pr-1 and gh-pr-2, demonstrated demand, 75 points and both URLs in Markdown and JSON. Reloaded candidate details, result and dossier agreed. One same-kind author or an exact duplicate yielded one independent signal and 60. Bots and missing users yielded none. Missing URL or update timestamp produced partial investigation without positive demand. Closed and merged pairs retained both IDs as historical and scored no current demand. Removing a catalog record was detected by the existing regression.

Cancellation at /license retained both PRs and their links, with INVESTIGATE and explicit demand 75. Cancellation at tree retrieval after /pulls but before demand conversion preserved no PR records and claimed no PR points. This is a checkpoint boundary. A mixed valid and missing-URL page lost the valid row too, consistent with the known page-validation limitation.

**High · Provider URL is accepted as repository attribution.** Return two distinct open PRs for org/tool but substitute https://github.com/other/repo/pull/1 and /2, https://example.org/pull/1 and /2, or GitHub paths /pull/1 and /pull/2 lacking an owner/repository. Each pair established demonstrated demand, 75 demand points and MODERNIZE at 66. Dossier validation reported zero issues. The wrong-repository links appeared in both exports. GitHubPullRequest accepts an HTTP URL and provenance assigns the requested repository independently. The validator checks consistency with that same record, not the provider identity or repository path. Validate host, owner, repository and PR number before counting. This is a newly exposed route through PR scoring.

**Medium · M2 also applies to PRs.** Give the second PR the first ID but retain two different URLs and authors. Community demand was demonstrated with two signals, aggregation retained one gh-pr-1, shared demand was 60 and the dossier flagged one mismatch. Exact duplicates are covered, conflicting attributions are not resolved before counting. Quarantine contradictions before assessment. The validator cannot recover omitted records or establish author independence.

## H4 · Tree coverage and scoring

The provider model now requires entries and preserves unknown truncation. Planning and structure propagate uncertainty, test/CI absence requires explicit coverage, and the recovery path distinguishes an inconclusive inspection from missing critical source.

| Mock tree with current demand | Outcome | Suitability |
|---|---|---:|
| Missing tree, null, object instead of list, empty invalid entry, string “false” truncation, or HTTP 503 | Partial, unknown feasibility, preliminary and final INVESTIGATE | 59 |
| Missing truncation with empty or nonempty entries | Partial, unknown, INVESTIGATE | 59 |
| Truncated empty or nonempty | Partial, unknown, INVESTIGATE | 59 |
| Complete with valid manifest | Completed, MODERNIZE | 66 |
| Explicit empty complete | Infeasible, critical source blocker, preliminary MODERNIZE, final PASS | 56 |
| Missing tree with missing license | License blocker retained, final PASS | 52 |
| Cancel at tree retrieval | Cancelled, INVESTIGATE, no completed candidate | 59 |

Confidence remained moderate in these controls. Markdown exposed incomplete coverage and unknown feasibility. Technical and effort dimensions were unknown when inspection was incomplete. Neutral imputation contributes 50 to each. Against the confirmed-empty control the arithmetic is 0.20 × (50 − 15) + 0.10 × (50 − 90) = +3. This is consistent with the rubric and does not authorize action. The headline total alone can mislead because less coverage scores higher than a known blocker. The complete-empty preliminary MODERNIZE and small effort estimate are pre-existing and contradicted by final PASS.

**High · Invalid entry kind still confirms missing source.** Use sha deadbeef, truncated=false and one tree entry with path x.py, mode 100644, sha abcdef1 and type “file” instead of Git tree “blob”. GitHubTreeEntry accepts any nonempty type. Structure counts blobs only. The assessment reported complete coverage, missing_critical_source, infeasible and PASS at 56. Invalid syntax such as an empty entry was correctly partial. Treat unsupported entry kinds as unresolved coverage before inferring absence. This is a residual input-validation gap under H4, not a demonstrated regression in the original truncation pair.

## H5 · SQLite transaction integrity

**Standalone correction verified.** Used an eight-record runtime result, fresh in-memory SQLite and both initial insert and update over a one-record snapshot. Wrapped EvidenceRepository._upsert_in_conn to perform zero, one or four real writes and then synchronously raise the same KeyboardInterrupt, asyncio.CancelledError or OSError instance. All 18 combinations preserved identity, left in_transaction false, survived a subsequent successful SELECT transaction, retained the exact prior snapshot, details and normalized records or no rows on insert, and permitted an eight-record retry with matching evidence by ID. Normal repeated close and reinitialization worked.

**High boundary limitation · Nested calls are not atomic.** Open db.transaction(), call repo.save_result inside it, then raise KeyboardInterrupt in the outer block. After rollback the investigation and all eight normalized rows still existed. Conversely, update details in an outer transaction and catch CancelledError from an inner db.transaction(). The outer details change disappeared. The reentrant lock permits nesting and each scope commits or rolls back the same connection. Inner commits predate the patch. The broader exception handler now also rolls back outer changes on caught cancellation. Reject nesting explicitly or use savepoints. No evidence showed that normal standalone save_result currently nests these contexts.

**Medium boundary limitation · Closed connection masks interruption.** Call db.close() inside db.transaction(), then raise a known KeyboardInterrupt instance. The rollback raised sqlite3.ProgrammingError instead. The original interruption remained only in __context__. The new BaseException handler reaches this path on interruptions. Protect the active connection lifecycle and preserve the primary error when cleanup fails. This was deliberate fault injection, not ordinary connection use.

## Previous guarantees and compatibility

All 49 prior reliability cases passed unchanged. Their scope is important.

1. Truncating the standard nonempty tree changed MODERNIZE to INVESTIGATE, never REVIVE.
2. Release evidence, tags, URLs and dates survived classification and both exports.
3. Explicit successor URL normalization, identity checks and activity controls passed.
4. Historical closed reports did not establish current demand.
5. Historical workaround records stayed excluded in current-format scoring.
6. Explicit successor topic blocks passed locally. The separate H2 linked-search bypass remains.
7. Historical exclusions survived the tested cancellation checkpoints.
8. Drafts and undated releases could not independently establish maturity.
9. EXPLORE merge, serialization and explicit rescoring retained historical exclusions. Additional partial runtime EXPLORE probes retained two open PR citations and 75 demand points on rescoring, two closed PR exclusions and no demand points, and no points for bot PRs.

No BEFORELIFE production edits, weight changes, confidence formula changes or profile-dependent evidence rules appeared in the diff. Existing BEFORELIFE and EXPLORE selections passed. The profile regression plus a Rust-language runtime control support stable evidence quality for the tested inputs. Shared author metadata can affect independence by design. These checks do not prove invariance for every provider.

## Coverage assessment and inspected files

The 50 new tests use the production runtime, saved details and dossier reload. They exercise real conversion and scoring under mock transport. The fork unit test now checks unknown maintenance while keeping classification checks. The evaluation preserves verified-successor PASS with actual mock activity and separately tests push-only INVESTIGATE. These are appropriate adjustments. Principal omissions are legacy flags, anonymous issues, cross-kind authors, linked rediscovery, PR source binding, syntactically valid unsupported tree kinds and nested/closed transaction behavior.

Inspected all modified production files below, relative to src/reexist.

- afterlife/archaeology/{planner,service,structure,testing_ci}.py
- afterlife/demand/community.py, afterlife/history/{service,successors}.py
- afterlife/investigation/{adapter,workflow}.py, afterlife/recovery/blockers.py
- intelligence/github/{models,provenance}.py, memory/database.py, models/evidence.py, scoring/rubric.py

Related contracts and consumers inspected include intelligence/github/client.py, afterlife/discovery/prioritizer.py, afterlife/history/timeline.py, afterlife/demand/{deduplicator,models,service}.py, afterlife/investigation/evidence.py, afterlife/recovery/{service,strategies}.py, discovery/preferences.py, scoring/{evidence,verdicts}.py, agent/{orchestrator,synthesis,maintained_alternatives,cross_lifecycle_research,repository_relationships,repository_search}.py, runtime.py, memory/repositories.py and dossiers/{saved,recovery,evidence}.py.

Tests inspected under tests include integration/{test_afterlife_high_severity,test_afterlife_reliability,test_afterlife_pipeline}.py, evaluation/test_afterlife_evaluation_dataset.py and unit/{test_afterlife_history_successors,test_cross_lifecycle_research,test_repository_search}.py.

## Independent command results

Used the existing environment with UV_OFFLINE=1, UV_NO_SYNC=1, temporary storage and pytest cache disabled. Selections overlap. All pytest runs emitted one optional urllib3 PySocks warning.

| Command | Result |
|---|---|
| uv run pytest -q --tb=line tests/integration/test_afterlife_high_severity.py | 50 passed in 11.91s |
| uv run pytest -q --tb=line tests/integration/test_afterlife_reliability.py | 49 passed in 13.11s |
| uv run pytest -q --tb=line tests/unit -k afterlife | 97 passed, 490 deselected in 7.10s |
| uv run pytest -q --tb=line tests/integration -k afterlife | 151 passed, 34 deselected in 18.04s |
| uv run pytest -q --tb=line -k explore | 25 passed, 772 deselected in 9.09s |
| uv run pytest -q --tb=line -k beforelife | 57 passed, 740 deselected in 10.95s |
| uv run pytest -q --tb=line | 794 passed, 3 skipped, 1 warning in 71.98s |
| uv run ruff check . | All checks passed |
| uv run ruff format --check . | 361 files already formatted, versus 360 reported previously |
| uv run mypy src | No issues in 167 source files |
| git diff --check and git diff --cached --check | Passed with line-ending notices on three tracked files |

The formatting count discrepancy did not correspond to an extra changed source path in Git. No live GitHub request was made. The three optional live tests were disabled. Malformed provider inputs establish software behavior, not their real-world frequency. Natural asynchronous cancellation inside synchronous SQLite, concurrent close, process termination, and complete live EXPLORE were not tested. The independent scripts were temporary and are outside the pytest counts.

## Decision

**HOLD.** H1–H4 have reproducible eligibility, attribution or coverage failures. H5 fixes the reported standalone interruption but cannot guarantee atomicity or original exception propagation across the tested lifecycle boundaries. No fixes were made. M1 malformed issue pages, M2 conflicting IDs, M3 future releases, M4 interrupted file export and M5 legacy historical rescoring remain open independently. Nothing staged, committed or pushed.
