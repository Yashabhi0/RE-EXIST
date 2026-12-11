# B11 — Shared Agent Foundation: Audit and Implementation Plan (B11.00)

**Branch:** `feat/shared-agent`
**Baseline:** B10 merge `89a72de` plus AFTERLIFE finalization merge `c049de0` (PR #6).
**Status source:** This document consolidates the B11.00 integration audit and
checkpoint plan, reconciled against the repository state after B11.01 and the
A16 AFTERLIFE finalization merge. It supersedes earlier session-only planning
artifacts for B11 and records where those artifacts were revised.

## 1. Audit findings (B11.00)

### 1.1 Verified state at planning time

- Shared Pydantic v2 contracts (`reexist.models`) implement the full request,
  budget, evidence, assessment, and result surfaces both foundations emit,
  including BEFORELIFE aggregate models and scoring-oriented assessment models.
  No contract change is required for B11.
- Shared HTTP infrastructure (`reexist.tools.http.SharedHttpTransport`,
  `RequestBudgetTracker`, retry policy, URL/security validation) is complete and
  owned shared; it must not be duplicated.
- BEFORELIFE exposes `open_beforelife_pipeline()` and `BeforelifePipeline`
  (`run_detailed`, `investigate`, `to_investigation_result`), composing its own
  tracker, transport, GitHub/PyPI clients, and research providers.
- AFTERLIFE exposes `open_investigation_pipeline()` and `AfterlifePipeline`
  with provider configuration injection, its own tracker, deadline, transfer
  limits, and partial-result preservation.
- `reexist.agent`, `reexist.scoring`, and `reexist.dossiers` were stubs at
  planning time; `reexist.agent` gained provider configuration and factory in
  B11.01.
- AFTERLIFE's agent handoff requires: shared agent orchestration connecting
  `AfterlifeToolset`/pipeline entry points, scores left `None` for
  `reexist.scoring`, and joint decisions on contract locking, dormancy
  thresholds, and EXPLORE/COMPARE wiring.
- BEFORELIFE's handoff requires: LLM-assisted extraction/synthesis plugged in
  via `reexist.agent` (B11–B12), scoring authority in `reexist.scoring` (B13),
  and dossier generation later (B16).

### 1.2 Budget accounting boundary (authoritative for B11)

Each foundation's published entry point constructs its own
`RequestBudgetTracker` from `request.budget`. Consequently:

- Cross-foundation orchestration must split the request budget per foundation
  (`max_requests`, `max_duration_seconds`) rather than share one tracker.
- Splitting avoids double counting while keeping each foundation's internal
  accounting semantics intact.
- Unifying both pipelines under one externally supplied tracker requires
  coordinated changes inside both foundations' composition code and is deferred
  to a joint integration decision (recorded as an open question).
- Model API request accounting (when real model executors exist) is a runtime
  concern: the runtime consumes tracker units under an `llm.<provider>`
  component when it owns the HTTP path; SDK-internal HTTP is never claimed as
  transport-governed until an adapter enforces it.

### 1.3 Dependency decision

B11 introduces **no** new runtime dependency. Provider configuration and the
runtime/reasoning layers are implemented against provider-agnostic protocols
with a deterministic mock executor, keeping CI offline and dependency-free.
The previously proposed `pydantic-ai` introduction is deferred: real model
execution belongs to the LLM-assisted extraction stage (B12), where the
narrower `pydantic-ai-slim` distribution with provider-limited extras will be
re-evaluated against the then-current documentation, Pydantic version
(`2.14.4` at audit time), and Python 3.12 constraints. This reverses the
earlier planning artifact's proposal to add `pydantic-ai>=0.0.14` during B11,
for the reasons recorded in
[provider configuration](PROVIDER_CONFIGURATION.md).

## 2. Checkpoint plan and acceptance criteria

### B11.01 — Provider configuration and factory (completed)

Scope: typed `ModelProviderConfig` (`ollama`, `groq`, `openai_compatible`,
`test`), `ModelProvider` protocol, inert provider descriptors,
`create_model_provider()` factory, structured exceptions, environment loading,
secret redaction, offline guarantees, documentation.

Acceptance: typed/stable abstraction; deterministic factory; reliable
validation; safe secrets; offline mock provider; no network activity during
construction; existing suites unaffected; documentation accurate.

### B11.02 — Shared agent runtime

Scope: `AgentRuntime` executing typed model tasks through an injectable
`ModelExecutor` protocol; token/duration/request budget enforcement; bounded
retries for retryable executor failures only; cancellation and timeout
preserving partial state; structured execution results and error records;
deterministic `MockModelExecutor`.

Acceptance: one shared runtime; typed contracts; cancellation, timeout, budget
exhaustion, retryable/non-retryable failures, and cleanup are all tested;
mock execution is deterministic; no duplicate transport or budget tracker
exists; existing tests remain green.

### B11.03 — Deterministic-first reasoning

Scope: `ReasoningTask` typed input/output contracts with structured output
validation; `ReasoningStage` protocol with deterministic and model-assisted
runners; untrusted-text sanitization before prompting; epistemic tagging of
model-derived claims; normalized reasoning errors; deterministic fallback on
model failure.

Acceptance: provider-independent tasks; validated typed outputs; deterministic
operations remain deterministic; offline mock execution; malformed-output and
provider-failure tests; no mandatory live API calls; existing domain behavior
preserved.

### B11.04 — Foundation routing and orchestration

Scope: `AgentOrchestrator` routing `InvestigationMode` to the published
foundation entry points; per-foundation budget splitting; evidence merging and
error aggregation for `EXPLORE`/`COMPARE` with partial-result preservation;
execution metadata; no cross-foundation internal imports.

Acceptance: both foundations invocable through one interface; explicit,
tested mode routing; contracts respected; import-boundary test enforces no
foundation-to-foundation internals; failure and cancellation propagate;
standalone functionality unchanged.

### B11.05 — Configuration and secrets

Scope: implement `reexist.config` settings over environment input: provider
selection honoring `allow_paid_providers` (cloud providers require explicit
opt-in), budget defaults, storage paths, redacted summaries, actionable
missing-configuration errors.

Acceptance: consistent configuration across foundations; safe secret
handling; local offline execution without paid credentials; placeholder-only
examples; validation and redaction tests.

### B11.06 — Documentation and handoff

Scope: shared-agent handoff document (architecture, runtime lifecycle,
reasoning, routing, budget behavior, failure/cancellation semantics,
integration instructions for both foundations, limitations, deferred work),
plus architecture/roadmap/progress-ledger updates.

Acceptance: documentation matches implementation; limitations and deferred
work stated; all B11 checkpoints committed separately; full gates pass.

## 3. Risks and unresolved questions

1. Cloud provider free-tier limits (Groq TPM) require runtime prompt chunking
   policy; deferred to the LLM-assisted extraction stage.
2. Single shared tracker across both foundations requires coordinated changes
   in both composition layers; deferred to a joint decision.
3. Standalone `GitHubClient` keeps a local request counter; unification is an
   AFTERLIFE-owned coordination item.
4. Provisional `reexist.models` contract locking (P01) remains a joint
   decision; B11 adds no contract changes.
5. `EXPLORE`/`COMPARE` aggregation in B11 is intentionally minimal
   (sequential execution, evidence merge, partial preservation); full
   cross-lifecycle intelligence remains a later stage.

## 4. Stage gates beyond B11

- B12 (LLM-assisted extraction/synthesis) has **no authoritative plan,
  architecture reference, or acceptance criteria in this repository or its
  Git history**; only handoff pointers exist. Implementation must not start
  until those documents are provided.
- B13 (`reexist.scoring`) is identified as the scoring authority by the
  BEFORELIFE handoff and PRD sections 14–16, with deterministic rubric
  contracts already present in `reexist.models.assessments`; however, no
  B13-specific plan or acceptance-criteria document exists in the repository.
  Because stage order requires B12 first and B12 is blocked on missing
  authoritative material, B13 implementation is likewise blocked pending its
  authoritative plan.
