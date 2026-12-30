# BEFORELIFE validation report

29 December 2026 · f0c355b · Windows, Python 3.12.13

**Readiness verdict — the offline qualification and persistence checks passed. Live discovery quality remains unverified.** A confirmed downstream defect can strip the objective from solution searches following body-only qualification. Review that defect before relying on the competitive analysis for generic titles.

## Environment and controls

All runs were offline. A temporary in-memory Python harness used the CLI parser, saved profile resolution, research_request, InvestigationRuntime, HTTPX MockTransport and a fresh initialized SQLite database per investigation. It read back FoundationDetails from saved results. It observed provider calls, parsed issue counts, the discovery batch and the ranked list before extraction. No model, web search, target repository, explicit language flag or external requests. Limits were 12 requests, 30 seconds and five candidates. All runs completed without provider errors or budget exhaustion.

The tables cover 13 distinct configurations. Two were repeated to check the dossier and outgoing query, for 15 runs total. This was a controlled validation, not a rerun of the full pytest suite. The 686 passed and 3 skipped baseline is from the prior change.

The fixed corpus uses issue title/body pairs from tests/unit/test_discovery_audit.py and the issue schema and archived repository fixture from tests/integration/test_beforelife_pipeline.py. Each issue had a distinct test ID and repository. These are offline test inputs. No fixture URL, score or report represents verified real-world demand.

| ID | Title | Body |
|---|---|---|
| 1 | Broken CI | Workaround for LOCKFILE-drift requires Rust. |
| 2 | Broken CI | Python lockfile drift fails in CI. |
| 3 | Rust theme | Rust palette fails to load. |
| 4 | Broken CI | Python lockfile drift |
| 5 | Lockfile error | Lockfile drift fails in CI. |

The first GitHub issue search returned the corpus. Enhancement, documentation, Hacker News and Stack Exchange searches returned successful empty lists. The first five requests therefore cover all discovery sources enabled here. Search hits are raw issue rows. Fetch counts are parsed issue objects returned inline, with no additional per-issue GET. Normalized counts precede exclusions. Qualification precedes observation extraction. No duplicates or cap losses occurred. Each nonempty run made one solution search. Lockfile runs returned one archived repository, all other solution searches returned zero. Evidence counts include solution records.

## Five objectives, fixed corpus, no profile

| Objective | Search hits | Fetched | Normalized | Excluded | Qualified | Observations | Clusters | Evidence | Alternatives | Requests | Final output |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| python lockfile drift | 5 | 5 | 5 | 0 | 3 | 3 | 1 | 4 | 1 | 6 | Lockfile error, BUILD, 82, moderate |
| Python dependency resolution failures | 5 | 5 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 5 | No headline, INVESTIGATE, unscored, insufficient |
| Docker build cache invalidation | 5 | 5 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 5 | No headline, INVESTIGATE, unscored, insufficient |
| API rate limit handling | 5 | 5 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 5 | No headline, INVESTIGATE, unscored, insufficient |
| developer documentation workflow problems | 5 | 5 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 5 | No headline, INVESTIGATE, unscored, insufficient |

The first reduction was relevance qualification. For lockfile drift, ID 3 was unrelated and ID 4 was a bare mention without independent corroboration. All three qualifying reports survived into one cluster. For the remaining four objectives, the fixed corpus supplied no relevant issue in the first place. Rejecting all five was expected. This control measures false positives on a narrow corpus and says nothing about provider recall.

## Objective-specific controls, no profile

To separate corpus coverage from qualification, each additional offline probe supplied two test rows. One had title “Broken CI” and body equal to the exact objective followed by “ fails in CI.” The other was “Theme” with “Palette fails to load.” The final control changed only the first title to “Documentation fails”. These synthetic boundary checks establish how the rule behaves on exact tokens. They are not discoveries or evidence about the five markets.

| Objective | Search hits | Fetched | Normalized | Excluded | Qualified | Observations | Clusters | Evidence | Alternatives | Requests | Final output |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Python dependency resolution failures | 2 | 2 | 2 | 0 | 1 | 1 | 1 | 1 | 0 | 6 | Broken CI, PROTOTYPE, 61, low |
| Docker build cache invalidation | 2 | 2 | 2 | 0 | 1 | 1 | 1 | 1 | 0 | 6 | Broken CI, PROTOTYPE, 61, low |
| API rate limit handling | 2 | 2 | 2 | 0 | 1 | 1 | 1 | 1 | 0 | 6 | Broken CI, PROTOTYPE, 61, low |
| developer documentation workflow problems | 2 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 5 | No headline, INVESTIGATE, unscored, insufficient |
| Same documentation objective, title control | 2 | 2 | 2 | 0 | 1 | 1 | 1 | 1 | 0 | 6 | Documentation fails, PROTOTYPE, 61, low |

The unrelated row always dropped at qualification. The first three body matches scored (0,3), (0,4) and (0,4). The useful body text survived extraction, but the generic cluster title lost the objective in the headline. The Docker query loss was also observed on the wire of the mock transport.

For documentation the first useful row was rejected at qualification. In src/reexist/beforelife/clustering/clusterer.py, developer, workflow and problems are stopwords. Only documentation remains, below the two-distinct-term body minimum. The title control scored (1,0). This is a known recall limitation of the approved rule. No threshold change is justified by this probe alone.

## Profile comparison for python lockfile drift

All used the fixed five hits, five parsed issues and five normalized candidates. Both language and interest were set to the named value. The last row adds a saved gaming exclusion, with only repository r2 tagged gaming.

| Profile | Excluded | Qualified IDs in order | Observations | Clusters | Evidence | Alternatives | Requests | Final output |
|---|---:|---|---:|---:|---:|---:|---:|---|
| None | 0 | 5, 1, 2 | 3 | 1 | 4 | 1 | 6 | Lockfile error, BUILD, 82, moderate |
| Python | 0 | 5, 2, 1 | 3 | 1 | 4 | 1 | 6 | Lockfile error, BUILD, 82, moderate |
| Rust | 0 | 5, 1, 2 | 3 | 1 | 4 | 1 | 6 | Lockfile error, BUILD, 82, moderate |
| Python plus gaming exclusion | 1 | 5, 1 | 2 | 1 | 3 | 1 | 11 | Lockfile error, BUILD, 82, moderate |

The same three IDs qualified without exclusions. Title match 5 stayed ahead of body ties 1 and 2. Python moved 2 ahead of 1. Rust favored 1, already first among the tied rows. Matching preferences failed to rescue ID 4 for Python or ID 3 for Rust. Five repository metadata GETs in the exclusion control produced an explicit domain exclusion for ID 2 despite its Python match. The evidence total fell by one. This verifies ranking with fixed inputs and one confirmed topic exclusion. Live profiles may also alter search queries and returned candidates.

## Dossier inspection

Reloaded the completed no-profile lockfile run through dossiers/saved.py, rendered Markdown and JSON, and validated the JSON back into an equal OpportunityDossier. The rendered Markdown contained all four source URLs. The dossier reported zero evidence issues. Temporary fixture dossiers were discarded with their databases.

| Area | Markdown and JSON findings |
|---|---|
| Problem | Creation problem and MVP statement summarize “Lockfile error” across three origins. The statement is generic and omits the specific drift mechanism. |
| Demand | Moderate, three independent issue reports from one source type, one workaround. E1–E3 support demand. |
| Solutions and gaps | One archived org/old-parity alternative, E4. No maintained equivalent observed in the fixture. This cannot establish a real market gap. |
| Feasibility | Feasible, estimated 1–3 weeks for a bounded Python CLI, with technical and security considerations. |
| MVP | Target users, core scope, exclusions, acceptance criteria and roadmap present. The suggested differentiator repeats the competitor's archived status without specifying a product feature. |
| Risks and assumptions | One adoption/switching risk with mitigation and two assumptions about local Python and free services. |
| Score and confidence | 82/100, moderate, with breakdown and rationale. The four source records include a solution. Only three are problem reports. |
| Verdict | Executive summary retains provisional PROTOTYPE. The shared-agent recommendation and JSON recommendation.strategy give final BUILD. The two stages are labeled but easy to confuse. |
| Traceability | Markdown E1–E4 and JSON evidence entries cover three issues and one repository. Internal references resolved. External URLs were not verified. |

## Live provider status

GitHubConfig.from_env().is_authenticated returned False. The credential prerequisite was absent, so no live request was sent. No HTTP status, connection error or rate-limit response was observed in this sprint. Network reachability and the original live incident remain unresolved. No unrestricted retry or approval bypass was attempted.

## Confirmed defect requiring separate approval

**Generic titles discard the objective during solution search.** The Docker control accepted a body with all four meaningful terms. The stored headline was “Broken CI” and the observed GitHub repository search parameter q was exactly “Broken CI”. None of the objective terms reached solution discovery. In src/reexist/beforelife/pipeline.py lines 326–327 the pipeline passes primary.cluster.canonical_title to solution discovery. Line 358 also passes the title to adversarial validation, whose live search was disabled. The empty repository fixture was predetermined, so lost live results cannot be attributed to this defect.

### Recommended next steps

1. Add a transport-level regression for the Docker case. With approval, retain the original objective for solution searches when the lead qualifies only through its body. Preserve the source title and verify the existing title-qualified path. Check adversarial query construction separately.
2. Evaluate single-meaningful-term objectives against labeled real examples before considering any rule change. Keep the existing exclusion and qualification safeguards.
3. Make the final recommendation prominent in the executive summary and label the provisional assessment separately. Evaluate whether MVP differentiation describes an actionable capability.
4. When credentials and network access are available, repeat a bounded live run with isolated storage and capture actual issue counts, query text, response status and stage losses. Stop on first access failure.

No production files, tests, dependencies or schemas changed. No fix or commit was made.
