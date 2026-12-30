# BEFORELIFE discovery diagnostic

**Objective** `python lockfile drift` · 29 December 2026

**The original live cause remains undetermined.** Neither the workspace database nor the default local CLI database contained an investigation with “lockfile” in its objective. The reported zero evidence and missing headline alone cannot distinguish failed providers, successful empty searches, or a batch with no qualifying titles. Historical input counts, rejection counts, errors and request consumption are unknown throughout. No successful live provider response was available here.

## Where evidence disappears

In the offline run with a matching body, the first loss of the sole distinct issue was **title qualification in BL-01**. The title “Broken CI” scored (0, 0) even though the body was the exact objective. “python” is a stopword here. A normalized title token must match “lockfile” or “drift”. Body matches only break ties after title overlap. Changing only the title to “Lockfile parity fails in Windows CI” scored (1, 1) and yielded one evidence record and that headline in every profile.

With empty or failed searches the first shortfall was retrieval. No candidate reached the title check. None of these reproductions exhausted the budget or lost a qualifying issue to clustering, profile exclusions or an evidence write failure.

## Method and query construction

Used the CLI parser, research_request, saved profile resolution and InvestigationRuntime with a separate initialized temporary SQLite database for each case and profile. No explicit language, repository or inference. Defaults were 50 requests, 180 seconds, five candidates per source and five final candidates. Offline runs used HTTPX MockTransport and disabled optional web search. Each row below starts from one objective and creates three issue requests plus two forum requests at zero construction cost.

Let Q mean the exact objective. GitHub uses Q followed by `is:issue` first. The next two requests append `is:issue label:"enhancement"` and `is:issue label:"documentation"` to the respective text below.

| Saved profile | Enhancement text | Documentation text | Stack Overflow tag |
|---|---|---|---|
| None | Q | Q | absent |
| Python, packaging domain, pip interest | Q packaging | Q pip | Python |
| Swift, ios domain, swiftui interest | Q ios | Q swiftui | Swift |

Both saved profiles excluded gambling. The general query remains unchanged. Up to three variants rotate across the labels, using the first domain and up to two interests, skipping terms already present, colon-bearing terms and overlong variants. Saved language alone does not set the GitHub language qualifier. Hacker News uses Q with story tags. Stack Exchange uses Q. With web enabled the additional query would be Q followed by “workaround problem”. Discussions require a target repository.

## Measured offline trace

Twelve runs across three profiles. **E** returned successful empty lists. **F** returned GitHub 401 on each issue request with empty forums. **B** and **T** returned issue 501 from the integration fixture once per strategy, with the exact objective as body and the respective failing and passing titles above. Responses were fixed across queries to isolate downstream behavior. They cannot measure live search recall. N means no profile and P means either saved profile. Counts are incoming → outgoing. Request costs are incremental per run. Zero downstream input after early return means the stage was skipped.

| Stage | E / F | B | T | Rejections, errors and requests |
|---|---|---|---|---|
| GitHub issue fetch | 3 queries → 0 hits | 3 → 3 hits | 3 → 3 hits | 3 requests. E three empty pages, F three GITHUB_AUTH_ERROR errors, B/T one hit each |
| Parse, normalize, deduplicate within each search | 0 → 0 | 3 → 3 | 3 → 3 | 0 rejected, 0 requests. No PRs, invalid rows or within-page duplicates |
| Discussions | 0 → 0 | 0 → 0 | 0 → 0 | 0 requests, no target |
| Hacker News search and normalization | 1 query → 0 | 1 → 0 | 1 → 0 | 1 request, empty hits, 0 rejected |
| Stack Exchange search and normalization | 1 query → 0 | 1 → 0 | 1 → 0 | 1 request, empty items, 0 rejected |
| Web | 0 → 0 | 0 → 0 | 0 → 0 | Disabled, 0 requests |
| Profile ID deduplication | 0 → 0 | N 3 → 3, P 3 → 1 | N 3 → 3, P 3 → 1 | P skips two repeated IDs, 0 requests |
| Topic enrichment | 0 → 0 | N 3 → 3, P 1 → 1 | N 3 → 3, P 1 → 1 | P one GET /repos/org/cli in B/T, simulated 404 recorded as unknown topics. N bypasses. Zero rejected |
| Exclusions and preference ordering | 0 → 0 | N 3 → 3, P 1 → 1 | N 3 → 3, P 1 → 1 | 0 blocked, 0 requests. No matching explicit exclusion |
| Title gate and remaining ID deduplication | 0 → 0 | N 3 → 0, P 1 → 0 | N 3 → 1, P 1 → 1 | B fails title before ID insertion. T drops two duplicate IDs only for N. 0 requests |
| Alignment/reliability ordering and cap | 0 → 0 | 0 → 0 | 1 → 1 | 0 truncated, 0 requests |
| Observation and source EvidenceRecord creation | 0 → 0 | 0 → 0 | 1 → 1 | 0 rejected, 0 requests |
| Clustering and demand | 0 → 0 | 0 → 0 | 1 observation → 1 primary cluster → 1 demand assessment | 0 lost, 0 requests |
| Solution repository search | 0 → 0 | 0 → 0 | 1 query → 0 solutions | T one empty GitHub repository search, no solution evidence. Others 0 requests |
| Gap analysis, feasibility, adversarial review and MVP planning | 0 → 0 | 0 → 0 | 1 primary case retained through assessment | No additional requests or candidate losses. MVP is conditional, plan count was not logged |
| Evidence aggregation → final records | 0 → 0 | 0 → 0 | 1 → 1 | 0 duplicates removed, 0 requests |
| Result and headline | 0 assessments → 0 titles | 0 → 0 | 1 → 1 | One verdict per run, 0 requests |

| Case | N requests | Python requests | Swift requests | Final status, verdict and confidence |
|---|---:|---:|---:|---|
| E | 5 | 5 | 5 | completed, INVESTIGATE, insufficient |
| F | 5 | 5 | 5 | partial, INVESTIGATE, insufficient |
| B | 5 | 6 | 6 | completed, INVESTIGATE, insufficient |
| T | 6 | 7 | 7 | completed, PROTOTYPE, low |

Counts sum the provider attempts, without double counting parent and child trackers. T's pipeline summary still says provisional INVESTIGATE. The shared agent returns PROTOTYPE. That distinction does not cause the missing headline.

## Live access limitation

The isolated sandbox probe was unauthenticated. GitHub connection attempts failed before any HTTP response. The no-profile and Swift traces showed four attempts per issue strategy, 12/50 charged and zero normalized hits. A further Hacker News budget unit was reserved. A temporary diagnostic wrapper failed to accept the keyword request argument at that point. Confirmed the wrapper TypeError offline and discarded probe verdicts and downstream counts. The Python probe also showed connection failures. Automatic approval review rejected the unrestricted provider retry under the offline testing instruction. No inference about the original provider health, live result volume or remaining providers follows from this probe.

## Code path

Paths relative to src/reexist.

1. cli/app.py, cli/profile_commands.py, memory/profile.py, discovery/preferences.py and cli/product.py resolve saved preferences and form the BEFORELIFE request. runtime.py supplies shared request and byte budgets, provider configuration and result persistence. agent/orchestrator.py routes the investigation.
2. beforelife/pipeline.py opens the clients. beforelife/discovery/strategies.py builds and executes searches through beforelife/intelligence.py, intelligence/github/issue_search.py and intelligence/github/transport.py. Issue search validates the repository slug and issue model, skips PRs and malformed entries, and keys by ID within a search. Strategies convert hits directly into candidates using body or title fallback. Forum adapters use tools/http/transport.py. tools/budget.py accounts for requests.
3. The same strategies module handles profile deduplication, bounded per-repository topic lookup, exclusions and preference sorting via discovery/preferences.py. Unknown topics are annotated. Explicit exclusions still apply.
4. beforelife/pipeline.py run_detailed calls beforelife/clustering/clusterer.py query_alignment before extraction. beforelife/discovery/extractor.py builds observations with evidence. An empty list returns immediately with the insufficient-relevance unknown, even for empty retrieval. No cluster, assessment or canonical title exists.
5. For survivors, beforelife/clustering/clusterer.py and clustering/deduplicator.py under beforelife group observations. beforelife/demand.py, solutions.py, gaps.py, feasibility.py and adversarial.py under beforelife assess the primary cluster. The pipeline conditionally plans an MVP and optionally classifies the lead. Repository search here cannot seed an empty BL-01.
6. beforelife/pipeline.py aggregates evidence and resolves the provisional verdict. agent/orchestrator.py applies shared assessment logic. runtime.py saves the result and details. cli/product.py show_result prints the primary canonical title only when beforelife_assessment exists.

## Recommendations before any change

- **Confirmed diagnostic ambiguity**. Preserve the title rule and exclusions. Distinguish zero retrieved, failed retrieval, all excluded and zero aligned in the empty-result explanation. Retain per-source raw, normalized, duplicate, blocked and aligned counts with budget usage and error codes. Existing status and errors already distinguish F from E, while E and B share the same summary.
- **Confirmed probe connectivity failure**. Verify provider reachability from the original environment before considering application changes. Authentication failure was simulated only. No evidence warrants changing retries, budgets, scoring, labels or clustering.
- **Regression coverage**. Keep tests/unit/test_discovery_audit.py query-first and cluster ordering cases. Add offline assertions for the four cases across all three profiles, exact query strings and tags, Python-only title versus lockfile/drift title, duplicate handling before the cap, topic lookup success/404 and positive exclusion, malformed rows and PRs, and exhausted budget versus empty HTTP 200. Assert counts, error attribution, persisted evidence, shared verdict and rendered headline separately.
- **Further live evidence needed**. Recover the original investigation JSON, flags, profile and provider errors if available. Otherwise repeat with authorized live access and fresh databases, recording per-query status, pagination and incomplete flags, retries, sanitized titles and alignment, exclusions, web results and remaining budget. Compare the first nonempty source with the first zero-output stage before proposing a retrieval change.

Six targeted offline tests passed, 19 deselected. The reported 676 passing and 3 skipped baseline was not rerun. No production changes, dependency additions, schema changes or fixes were made.
