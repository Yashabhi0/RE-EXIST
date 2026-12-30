# AFTERLIFE validation report

29 December 2026 · PRD §9 AL-01 through AL-09 and §17 dossier requirements

**Readiness verdict — suitable for supervised offline evaluation. Do not rely on an unattended revival decision yet.** The pipeline can produce an internally traceable recovery plan and enforce license blockers. It can also recommend REVIVE when less information is available, lose release history during classification, and count stale requests as demonstrated demand. Live GitHub coverage is unverified.

## 1. Environment and method

- Verified branch `feat/final-mvp-integration` at `8e17bd1f83e46d369db679f623947265be8a7d8d`, two commits ahead of its remote tracking branch. Initial working tree contained only untracked BEFORELIFE_VALIDATION_REPORT.md and DISCOVERY_DIAGNOSTIC_REPORT.md.
- Windows, Python 3.12.13, pytest 9.2.0. Ran `uv run pytest` offline with sync disabled, temporary database and pytest directories. **695 passed, 3 skipped**, 34.95 seconds. All skips were optional live GitHub tests. One urllib3 optional PySocks warning. Ruff and mypy were not rerun for this report-only task.
- Additional probes ran from temporary Python input using existing HTTPX mock transports. Discovery used RepositoryDiscoveryService in memory. Targeted investigations used InvestigationRuntime, one fresh temporary SQLite database per case, one explicit repository, 30 requests maximum, 30 seconds, web search off. Reloaded FoundationDetails and regenerated dossiers via load_dossier, render_markdown and render_json.
- Sources for reproducibility include `tests/integration/test_afterlife_discovery_service.py::_repo` and `tests/integration/test_afterlife_pipeline.py::_make_gh_transport`. The matrix varied controlled inputs relative to the UTC run date. All repository names, advisories and metrics below are **offline fixtures**. They establish software behavior only. No real repository evidence was collected. Search tests and explicit-target investigations were separate controls.
- Each standard target run used 14 mocked calls. Ten GitHub GETs covered metadata, commits, releases, issues, forks, README, pulls, tree, manifest and license. Two PyPI GETs, one deps.dev GET and one OSV advisory lookup POST completed the trace. No writes to providers, repository checkout, package installation, build or execution of fetched code.

## 2. Repository discovery · AL-01

Each response deliberately returned the same five IDs, even for mismatched query filters. This tests defensive filtering and deduplication independently of GitHub. Alpha and beta matched the objective, beta also mentioned the profile interest `localfirst`. Blocked matched the objective and carried the excluded topic gaming. Other was Go. Noise described ocean tide charts. All had otherwise comparable metadata, 25 stars, three forks, MIT and a June 2023 push. The objective was also the discovery domain. The first three runs supplied explicit language filters. The last two were language-neutral.

| Offline objective | Language | Calls / cap | Raw → unique | Duplicate rows | After language | After exclusion | Ranked → returned |
|---|---|---:|---:|---:|---:|---:|---:|
| Python developer CLI tools | Python | 6/8 | 30 → 5 | 25 | 4 | 3 | 3 → 3 |
| Rust developer productivity tools | Rust | 6/8 | 30 → 5 | 25 | 4 | 3 | 3 → 3 |
| Python dependency management | Python | 6/8 | 30 → 5 | 25 | 4 | 3 | 3 → 3 |
| Open-source documentation tooling | Any | 6/8 | 30 → 5 | 25 | 5 | 4 | 4 → 4 |
| Developer workflow automation | Any | 6/8 | 30 → 5 | 25 | 5 | 4 | 4 → 4 |

All 30 rows per objective were valid. Language and exclusion checks run together. The sequential counts above account for disjoint rejection reasons. No further domain rejections, no cap losses at eight candidates, no provider errors or partial results. Search quality on GitHub cannot be derived from these fixed responses.

- **Profile control.** Python CLI with exclusions retained but no interest used 5/8 calls, 25 raw → 5 unique → 3 accepted. Alpha and beta tied at 58, alpha first alphabetically. Adding the interest gave beta 62, alpha 58 and noise 33. The profile variant sent `Python developer CLI tools localfirst language:Python fork:false pushed:<2025-12-29`. Gaming was excluded in every broad search. This did not exercise the documented explicit-target override.
- **Budget control.** At 2/2 calls the same Python search produced 10 raw → 5 unique → 3 accepted. Both exhausted and partial were true. No extra call or provider error.
- **Domain and ecosystem.** Noise survived all five runs, last by priority. Adding explicit `filters.domains=["unrelated-domain"]` and `ecosystem="ruby"` left the Python results and scores unchanged. The request domain shapes queries and ordering. The separate filter fields have no enforced check in discovery. Repository size has no corresponding RepositoryFilter field. Star and fork counts are different measures.
- **Activity and license control.** Four rows comprised old MIT, missing license, GPL and recently pushed MIT. MIT plus a push cutoff of 2024-01-01 rejected GPL and the recent row. The old MIT and unknown-license rows remained. With only `require_known_license=True` all four survived, including the flagged unknown. See §11 for the distinction from final eligibility.

## 3. Dormancy classification · AL-02

| Controlled evidence | Classification | Classification confidence | Scope |
|---|---|---|---|
| Meaningful commit and push 5 days ago | active | moderate | Runtime |
| Commit 500 days ago plus four recent maintainer issue responses | low_activity | moderate | Classifier |
| Old code plus explicit feature-complete README | stable_complete | high | Runtime |
| Commit and push 500 days ago, no maintainer explanation | potentially_dormant | moderate | Runtime |
| README states project is no longer maintained | discontinued | high | Runtime |
| GitHub archived flag | archived | high | Runtime |
| Repository metadata and commits missing | unknown | insufficient | Classifier |

An additional age-only control at 800 days returned potentially_dormant, moderate. No age-only control asserted discontinuation or supplied a cause. The quiet runtime explicitly marked maintainer intent unconfirmed. Recent owner engagement changed the result despite old code. Existing dormancy evaluation also covers bot-only updates. The release-based stable heuristic failed in the composed workflow (§11 D2).

## 4. Historical investigation · AL-03

The history service requests up to 15 commits, 10 releases and 10 forks on one page each. The workflow supplies a 20-issue limit and fetches up to 15 pull requests. README, release and issue text supply lifecycle statements. A README discontinuation notice changed status. The quiet fixture retained the absence of a stated cause. No cause of inactivity was inferred from age, popularity or a fork.

The security case had five timeline events covering creation, a release, a commit and two issues. A separate two-release control retained both tags internally. The exported history omitted them. The existing history service integration test also preserved partial results on a fork endpoint 503. Neither normal nor mock-token-enabled traces requested GitHub Discussions. No separate announcements feed was observed. README notices are only partial coverage of announcements.

## 5. Surviving demand · AL-04

| Isolated input | Independent positive signals | Demand status | Shared verdict |
|---|---:|---|---|
| Two open issues from distinct users, created 20 days ago and updated 5 days ago, Python 3.12 compatibility and continued production usage | 2 | demonstrated | MODERNIZE |
| Recent open “Crash on launch” without a recognized demand cue | 0 | unknown | INVESTIGATE |
| Recent “Downstream package depends on this library” issue alone | 0 | unknown | INVESTIGATE |
| Fork pushed 2 days ago, no issue demand | 0 | unknown | INVESTIGATE |
| 50,000 stars and 1,000 historical forks, no recent demand signals | 0 | unknown | INVESTIGATE |
| Same two qualifying issues last updated 1,000 days ago, open | 2 | demonstrated | MODERNIZE |
| Same stale pair, closed | 2 | demonstrated | MODERNIZE |

Historical popularity alone passed the negative control. The generic issue remained in history. Such an issue alone does not establish current usage. Stale signals dropped to low reliability but still counted toward demonstrated demand. Closure alone does not prove resolution either.

The integrated deps.dev call inspected forward dependencies of requests. It did not enumerate downstream consumers of org/tool. The demand service accepts a downstream signal kind but no default reverse-dependency producer was found. A separate verified PyPI mapping integration test yielded two independent community signals and three records, with missing download counts disclosed. Package presence is insufficient to establish usage. The runtime probe's package mapping was unverified. No default Discussions demand collector was observed, including with a dummy credential confined to MockTransport.

## 6. Alternatives · AL-05

- A recently pushed fork surfaced as succ/fork with low_activity. Its timestamp alone supplied no capability verification. Without demand the preliminary strategy was PASS and the shared verdict INVESTIGATE. With recent demand they were PASS and PROTOTYPE. The latter is a shared-agent decision, not proof of an adequate replacement.
- The explicit README successor control produced a malformed identity and unsupported active label (§11 D3). No follow-up maintenance or capability request occurred in that standalone trace.
- Cross-lifecycle tests in `test_cross_lifecycle_research.py` and `test_maintained_alternatives.py` exercise documented capability and maintenance checks separately. The confirmed-successor test passed. Standalone investigation did not demonstrate broad direct replacement, indirect competitor or maintained-equivalent discovery. The security dossier marked competitive differentiation and unmet need unknown. No residual advantage was established.

## 7. Technical archaeology · AL-06

| Area | Verified coverage and boundary |
|---|---|
| Architecture and builds | Tree layout, manifests and selected source files. The runtime retrieved pyproject.toml pinned to commit 1234567abcdef, with Python >=3.9 and requests==2.31.0. Static structure does not prove runtime architecture or build success. |
| Dependencies | PyPI fixture reported 2.32.0 against the 2.31.0 pin. The dependency finding was outdated. Separate composed tests distinguish exact pins from ranges and verify deps.dev graph provenance. |
| Tests, CI and compatibility | The archaeology integration fixture inspected three files, one manifest and one Python file, detected obsolete constructs and read CI declarations for 3.11 and 3.12. Execution status remained unknown. No runtime compatibility was claimed from those declarations. |
| Deprecated APIs and documentation | Static Python AST checks include removed modules such as imp. README purpose, notices and documentation gaps are inspected. This is limited Python-oriented coverage. Rust discovery did not establish Rust technical analysis. |
| Vulnerabilities | Mock OSV advisory GHSA-fixture matched the pinned dependency and appeared with a source reference. Tests distinguish no known advisory, unavailable provider and partial failure. No real vulnerability claim follows. |
| Safety and limits | StaticInspectionBudget defaults to 25 files, 500,000 total bytes, 25 requests and 60 seconds, subject to investigation limits. The Python parser caps input at 250,000 bytes. AST parsing reads syntax. The inert-content integration test passed with a setup script containing a file-write sentinel, a traversal path and an external URL instruction. |

## 8. License eligibility · AL-07

These results describe application policy on synthetic identifiers, not legal determinations. Other inputs were held constant with two recent positive demand signals.

| Fixture | Assessor | Redistribution flag | Preliminary → shared verdict |
|---|---|---|---|
| MIT | permissive_compatible | true | MODERNIZE → MODERNIZE |
| GPL-3.0-only | copyleft_obligations | true, obligations identified | MODERNIZE → MODERNIZE |
| LicenseRef-Proprietary | custom_or_unrecognized | unknown | REIMAGINE → PASS |
| Missing metadata and license endpoint 404 | missing_license | false | REIMAGINE → PASS |
| NOASSERTION | custom_or_unrecognized | unknown | REIMAGINE → PASS |

The restrictive custom identifier was treated as unrecognized. No analysis of actual proprietary terms is implied. Missing, ambiguous and restrictive cases still produced PASS when tree truncation otherwise allowed REVIVE. The existing contradictory MIT/GPL source test also preserved two contradictory records and unknown permission.

## 9. Recovery planning and dossier quality · AL-08, AL-09 and §17

Inspected the persisted security case in both formats. JSON validated back to an equal OpportunityDossier. Markdown contained all 11 source URLs, E1–E11. The internal validator returned zero evidence issues. This checks consistency of present references, not completeness of source coverage.

| Requirement | Finding |
|---|---|
| Identity, mode, timestamps, executive summary | org/tool, AFTERLIFE, investigation identifiers and timing retained. The summary names maintenance, demand and conditional feasibility. |
| Dormancy and history | Potentially dormant. Four historical observations cite metadata, commit and two issues. Release missing despite the saved timeline. Maintainer cause unknown. |
| Problem, users and demand | Repository purpose and two issue excerpts support the workflow. No separate validated target-user analysis or substantive standalone problem statement was established. |
| Alternatives and gaps | Empty alternatives in the security case. Unknown differentiation disclosed. Separate fork and successor controls exposed limits on identity and verification. |
| Technical condition, security and license | One file and one manifest, outdated dependency, mock advisory and MIT attribution obligation. Test and CI absence was scoped to the observed tree. |
| Recovery plan and effort | Three ordered tasks with evidence and validation criteria. Remediate the advisory, establish tests, then add CI. Provisional 1–3 weeks, conditionally feasible. No migration was demonstrated by this fixture. Alternative strategy trade-offs were present. |
| Risks and assumptions | Two risks, zero explicit assumptions in JSON. Markdown included risks and unknowns. No assumptions were inferred to fill the gap. |
| Score, confidence and verdict | 65/100, moderate, MODERNIZE. Preliminary and shared recommendations agreed here. Other cases differed, so these stages must be read separately. |

**Verdict reachability was verified in the actual runtime with mocked providers.** Quiet MIT returned INVESTIGATE at 57, missing license with demand returned PASS at 56, and truncated-tree MIT with demand returned REVIVE at 71. All three had moderate shared confidence. The REVIVE case is a failing quality control, not a justified revival. The strategy selector separately returned REVIVE for dormant status, demonstrated demand and an empty roadmap. Existing scoring integration coverage confirmed the shared agent can publish REVIVE. A fully inspected, positive as-is revival case remains unverified.

## 10. Live provider status

`GitHubConfig.from_env().is_authenticated` returned False. No live request was made. Network availability, provider quotas, live recall and real-world classification accuracy remain unknown. A dummy token was used only against an in-memory transport to check Discussions routing. No unrestricted retry or approval bypass occurred.

## 11. Confirmed defects and PRD gaps

Paths below are relative to `src/reexist/`. No production fixes were applied.

1. **D1 — Incomplete inspection improves the recommendation.** Hold MIT, the same two current issues, dependency versions and tree entries fixed. With a complete tree, absent tests and CI generate two tasks and MODERNIZE at 66. Change only the GitHub tree's truncated flag. Test/CI presence becomes unknown, the roadmap shrinks to zero, and the runtime reports completed, non-partial, REVIVE at 71. Truncation is disclosed in unknowns. See `afterlife/archaeology/testing_ci.py`, `afterlife/recovery/roadmap.py` and `afterlife/recovery/strategies.py`. Unknown coverage is being treated like no necessary work.
2. **D2 — Release information drops between stages.** History retrieved v1.0 and v2.0, 511 and 512 days old. With a 500-day-old commit and zero open issues the pipeline supplied no release count and returned potentially_dormant. Replaying the classifier with the observed count and release age and clearing the missing-release flag produced stable_complete. `afterlife/investigation/workflow.py` passes commits and issues to extract_maintenance_signals but omits releases. `afterlife/history/timeline.py` stores release events without equivalent evidence records. `dossiers/recovery.py` renders history evidence, so tags disappeared from both exports.
3. **D3 — Successor text becomes an invalid repository identity.** README input “This project has moved to https://github.com/succ/fork.” produced the name “This project has moved to https://github.” and the URL `https://github.com/This%20project%20has%20moved%20to%20https://github.`. The adapter marked it active without a maintenance check. See `afterlife/history/lifecycle.py`, `history/service.py` and `history/successors.py` under afterlife, plus `afterlife/investigation/adapter.py`. A recent push alone also caused the fork control to trigger preliminary PASS.
4. **D4 — Historical requests count as current demand.** In `afterlife/demand/deduplicator.py` records older than 730 days lose reliability. In `afterlife/demand/service.py` they still count as independent positives. Two 1,000-day-old records alone produced demonstrated demand even when both were closed. The shared score decreased, but the demand conclusion remained.
5. **D5 — Discovery filter contract is incomplete.** `afterlife/discovery/models.py` exposes domains, ecosystem and require_known_license. The planner and prioritizer ignored the first two explicit constraints in the negative control and allowed unknown licensing through the third. This is separate from the effective recovery license blocker. Size filtering was absent.
6. **Coverage gaps, not failed provider calls.** Standalone Discussions, verified reverse consumers, actual package usage, independent competitor discovery and evidence-backed differentiation remain incomplete. A working connector elsewhere in the product does not demonstrate that AFTERLIFE uses it.

## 12. Recommended next implementation tasks

After approval, write failing regression tests before changing production behavior.

| Priority | Regression and proposed correction |
|---|---|
| 1 | Pair complete and truncated trees with identical contents. Require explicit follow-up on unknown technical coverage before an as-is revival. Add a fully inspected, justified positive REVIVE control. Keep license blockers intact. |
| 2 | Replay two releases through history, classification and both exports. Forward fetched release objects without extra calls and create traceable release references. |
| 3 | Exercise full URLs, slugs, punctuation, archived successors and newer but unverified forks. Parse a validated identity, verify capability and maintenance before claiming replacement, and retain uncertainty when the budget runs out. |
| 4 | Compare recent, stale, closed, reopened and contradictory signals. Separate historical evidence from demonstrated current demand and preserve the original dated records. |
| 5 | Define explicit domain, ecosystem, size and known-license semantics. Test unknown metadata separately from soft preferences and rerun the exclusion and budget controls. |
| 6 | Close AL-03 through AL-05 collection gaps with bounded read-only tests for Discussions, downstream consumers, package usage and direct/indirect alternatives. Establish live accuracy separately when authorized credentials and connectivity are available. |

## 13. Overall readiness

**Partial PRD conformance.** Deduplication, hard language filtering, topic exclusions, budget stopping, cautious age labels, static inspection, recovery licensing and serialization worked in the tested controls. Release loss, stale demand, successor identification and truncated inspection can alter the decision. Keep human review in place until these defects have regression coverage and separately approved fixes. Offline tests cannot certify live readiness.

Only this report was added. No production, test, dependency, schema or BEFORELIFE changes. No commit.
