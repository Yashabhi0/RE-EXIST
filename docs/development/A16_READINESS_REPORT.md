# AFTERLIFE A16 standalone finalization readiness

Date: 2026-12-10 (UTC)
Branch: `feat/afterlife-finalization`
Integration baseline: `main` at `38daca0` (merge of
`feat/afterlife-github-client`). No `develop` branch exists locally or on the
remote, so no invented integration branch was used.

## Outcome

All A16 checkpoints are complete except live GitHub Discussions verification,
which is blocked by the absence of `GITHUB_TOKEN`. The branch is ready for the
merge gate and has not been pushed, merged, rebased or squashed.

## Checkpoint summary

| Checkpoint | Status | Evidence |
| --- | --- | --- |
| A16.01 | COMPLETE | [Verified baseline](A16_STANDALONE_BASELINE.md): 237 passed, 2 skipped, Ruff/mypy/build green; strict JSON parsed for discover and history commands. |
| A16.02 | COMPLETE | `DiscoveryIntent` (`revival`, `active`, `broad`, `explicit`) and dormancy-aware strategies for inactive, archived, mature low-activity, historically adopted and domain-relevant dormant repositories. |
| A16.03 | COMPLETE | Discovery-only priority scope with labelled relevance, language, metadata, modest adoption, bounded inactivity and archival signals. Popularity and inactivity are explicitly not opportunity proof. |
| A16.04 | COMPLETE | Up to four contiguous `pushed:` date partitions for queries above GitHub's 1,000-result cap, bounded by remaining budget, deduplicated, and reported in diagnostics. |
| A16.05 | COMPLETE | Expanded dormancy evaluation: discontinuation/activity contradiction, metadata-only churn, stable heuristic boundaries and active/dormant matrix. |
| A16.06 | COMPLETE | `EXTEND` requires active maintenance plus unmet-need demand evidence; otherwise active repositories are `PRESERVE` and low-activity repositories without demand evidence are `INVESTIGATE`. Recoveries are explicitly preliminary with rationale. |
| A16.07 | COMPLETE | 12 mocked provider/evidence tests and live assertions. Manual bounded live run: 32 evidence records, 0 duplicate IDs, 0 non-HTTPS URLs, 0 empty extracts, 0 wrong investigation IDs, no errors. |
| A16.08 | COMPLETE | Consolidated restart test plus existing cache revalidation, corruption, exhaustion, cancellation, provider opt-out and cleanup coverage. |
| A16.09 | BLOCKED (live only) | [Discussions status](A16_DISCUSSIONS_VERIFICATION.md). `GITHUB_TOKEN` is absent; tokenless calls are refused without network access. Mocked pagination, budget, denial and redirect-safety coverage remains. |
| A16.10 | COMPLETE | This report. |

## Discovery behavior changes

- Revival intent is the default. It adds a bounded inactivity cutoff and orders
  low-activity searches ascending by last update.
- Active intent preserves maintained references and never adds a dormancy
  cutoff. Broad intent combines active and dormant strategies without asserting
  abandonment.
- Explicit-target requests still skip free-text search unless a domain is
  supplied.
- Multi-word domains are OR-joined instead of exact-phrased. This fixed a live
  zero-recall defect (`"python cli devtools"` returned zero repositories) while
  keeping each query under GitHub's length limit.
- Aggregated partial-result warnings are truncated to the shared 500-character
  contract limit. This fixed a live `ValidationError` when several capped
  searches were partitioned.
- Priority ordering exposes `priority_scope="discovery"` and labelled reasons;
  it is not an opportunity score, confidence, or revival recommendation.

## Recovery semantics

- Active + unmet-need demand evidence → `EXTEND`.
- Active without demand evidence → `PRESERVE` (activity alone is not a reason to
  extend).
- Low activity + demand evidence → `MODERNIZE` when tasks exist, otherwise
  `EXTEND`.
- Low activity without demand evidence → `INVESTIGATE`.
- `RecoveryAssessment.is_preliminary=True` and `preliminary_rationale` are
  projected to the shared `verdict_rationale`. The shared scoring/confidence
  contracts were not changed.

## Live validation details

Bounded manual run against `pallets/click` with a 28-request budget:

- status `completed`;
- 32 evidence records (20 GitHub repository, 11 GitHub issue, 1 PyPI);
- maintenance `active`, demand `demonstrated`, feasibility
  `conditionally_feasible`;
- preliminary verdict `EXTEND`;
- no duplicate evidence IDs, no non-HTTPS URLs, no empty extracts and no
  investigation-ID mismatches;
- no provider errors.

Optional live suite with `REEXIST_RUN_LIVE_GITHUB_TESTS=1`:
5 passed. The 25-request evaluation stopped partially with
`GITHUB_BUDGET_EXHAUSTED` and `OSV_QUERY_ERROR`, while still producing 31
evidence records and passing the evidence-integrity assertions. The 6-request
discovery run returned 5 revival candidates with a search-cap warning and
secondary rate limiting; all discovery assertions passed.

These runs are recorded observations, not guarantees of future provider
availability. The mandatory suite remains network-free.

## Limitations and open items

1. Live Discussions verification remains blocked until a read-only
   `GITHUB_TOKEN` is available. No live discussion signal is claimed.
2. Anonymous GitHub core quota (60/hour) and search quota (10/minute) constrain
   live runs. The recorded runs were kept within those limits.
3. A partial 25-request live evaluation is expected for repositories with many
   evidence-producing endpoints; a 28-request bounded run completed. Larger
   budgets should be justified explicitly.
4. No shared contract, developer-B scoring/confidence/dossier logic, or
   BEFORELIFE code was modified.
5. Discovery is still a bounded provider search. It does not enumerate all
   GitHub repositories, and the 1,000-result cap is mitigated, not removed.

## Quality gates

Final phase-boundary results on 2026-12-10 (UTC):

| Check | Result |
| --- | --- |
| `uv sync --locked` | Resolved and checked 26 packages. PowerShell reports a non-zero wrapper exit only because uv writes progress to stderr. |
| `uv run ruff check .` | Passed with no issues. |
| `uv run ruff format --check .` | 203 files already formatted. |
| `uv run mypy src` | Passed for 95 source files under strict mode. |
| `uv run pytest` | 289 passed, 3 optional live skips, 0 warnings in 7.10s. |
| `uv build` | Built `reexist-0.1.0.tar.gz` and `reexist-0.1.0-py3-none-any.whl`. |

The branch keeps the mandatory suite network-free; live checks require
`REEXIST_RUN_LIVE_GITHUB_TESTS=1`.

## Merge gate

No push, merge, squash, rebase or force-push was performed. Stop here and wait
for explicit developer confirmation of the integration baseline before starting
A17 (Rich CLI).
