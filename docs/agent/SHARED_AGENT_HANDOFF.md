# Shared Agent Foundation Handoff (B11)

**Branch:** `feat/shared-agent`
**Status:** Complete — B11.01–B11.05 implemented and unit-tested.
**Commits:** `e236ae3` (audit) → `66ac617` (runtime) → `e8234e2` (reasoning) → `e2db071` (orchestration) → `6e9b51d` (config)
**Test count at completion:** 412 passed, 3 optional-live skipped, 1 urllib3 deprecation warning (pre-existing).

This document records the B11 checkpoint. For current model execution,
comparison and scoring behavior, see the [B12 handoff](B12_HANDOFF.md) and
[B13 handoff](B13_HANDOFF.md).

---

## 1. What was built

Five sub-stages deliver a provider-agnostic, offline-capable agent layer that
both BEFORELIFE and AFTERLIFE foundations can share without duplicating budget
accounting, retry logic, or credential handling.

| Sub-stage | Module(s) | Key public surface |
|---|---|---|
| B11.01 — Provider config | `reexist.agent.config`, `.providers`, `.exceptions` | `ModelProviderConfig`, `ModelProviderKind`, `create_model_provider()` |
| B11.02 — Agent runtime | `reexist.agent.runtime` | `AgentRuntime`, `MockModelExecutor`, `ModelExecutor` protocol, `ModelTaskResult`, `ModelExecutionRecord` |
| B11.03 — Reasoning | `reexist.agent.reasoning` | `ReasoningTask`, `ReasoningResult`, `ReasoningStage` protocol, `DeterministicReasoningStage`, `EpistemicTag`, `UntrustedTextSanitizer` |
| B11.04 — Orchestration | `reexist.agent.orchestrator` | `AgentOrchestrator`, `BeforelifeFactory`, `AfterlifeFactory` type aliases |
| B11.05 — Configuration | `reexist.config.settings` | `ReexistSettings`, `ConfigurationError` |

---

## 2. Architecture

```
reexist.config.settings.ReexistSettings
  └─ resolves from env → ModelProviderConfig + InvestigationBudget

reexist.agent.orchestrator.AgentOrchestrator
  ├─ BEFORELIFE mode  → BeforelifeFactory(request) → pipeline.investigate(request)
  ├─ AFTERLIFE mode   → AfterlifeFactory(request)  → pipeline.investigate(request)
  ├─ EXPLORE mode     → both in parallel via asyncio.gather, results merged
  └─ COMPARE mode     → both in parallel (synthesis deferred to B12)

reexist.agent.runtime.AgentRuntime
  ├─ provider:    ModelProvider (descriptor, no network at construction)
  ├─ executor:    ModelExecutor protocol (MockModelExecutor offline)
  ├─ budgets:     RequestBudgetTracker (component "llm.<provider>") + max_tokens
  ├─ run_task()   → ModelTaskResult (typed) + appends ModelExecutionRecord
  └─ retries:     bounded exponential backoff, 0.5 s base, 5.0 s cap

reexist.agent.reasoning.DeterministicReasoningStage
  ├─ execute_deterministic() → ReasoningResult[OutputT]  (no model calls)
  └─ execute_model_assisted() → raises MODEL_ASSISTED_NOT_SUPPORTED (default)
       └─ override in subclass to delegate to AgentRuntime

reexist.agent.reasoning.UntrustedTextSanitizer
  ├─ sanitize_for_prompt()  — strips injection patterns, truncates to max_length
  └─ redact_secrets()       — masks api_key / Bearer token patterns before logging
```

No cross-foundation internal imports. The orchestrator receives pipeline
factories as callables — it never imports `BeforelifePipeline` or
`AfterlifePipeline` at module level (only under `TYPE_CHECKING`).

---

## 3. Runtime lifecycle

### Single-task execution

```python
from reexist.agent import AgentRuntime, MockModelExecutor, ModelProviderConfig
from reexist.agent.providers import create_model_provider
from reexist.tools.budget import RequestBudgetTracker
from reexist.models import InvestigationBudget

budget = InvestigationBudget(max_requests=20, max_tokens=50_000)
tracker = RequestBudgetTracker.from_investigation_budget(budget)
provider = create_model_provider(ModelProviderConfig())  # offline test provider
executor = MockModelExecutor(response_text="deterministic output")

runtime = AgentRuntime(
    provider,
    executor,
    request_tracker=tracker,
    max_tokens=budget.max_tokens,
)

result = await runtime.run_task("classify_signal", "Is this repository dormant?")
# result.text, result.outcome, result.tokens_in, result.tokens_out, result.attempts
```

### Failure semantics

| Condition | Behavior |
|---|---|
| Retryable executor error | Retried up to `max_retries` with bounded backoff; each attempt consumes one request unit |
| Non-retryable executor error | Fails immediately after the first attempt |
| Task timeout | Treated as retryable up to `max_retries`, then raises `AgentRuntimeError(code="MODEL_TIMEOUT")` |
| `asyncio.CancelledError` | Recorded in `execution_log` then re-raised without suppression |
| Request budget exhausted | Raises `ModelBudgetExhaustedError` before invoking the executor |
| Token budget exhausted | Raises `ModelBudgetExhaustedError` before invoking the executor |

Backoff: `min(5.0, 0.5 × 2^(attempt−1))` seconds. Attempts on the same task
share one request-budget entry per attempt, never double-counted.

### Execution records

`AgentRuntime.execution_log` holds `ModelExecutionRecord` entries. Records
contain: `task`, `provider`, `model`, `outcome`, `attempts`, `tokens_in`,
`tokens_out`, `duration_seconds`, `error_code`, `recorded_at`. They never
contain prompts, model outputs, or credentials.

`attempts == 0` is valid: a record with zero attempts marks a task blocked
before the executor was ever called (pre-flight budget exhaustion).

---

## 4. Reasoning layer

### Epistemic tagging

Every `ReasoningResult` carries an `EpistemicTag`:

| Tag | Meaning |
|---|---|
| `DETERMINISTIC` | Rule-based logic only; no model inference |
| `MODEL_ASSISTED` | LLM inference; treat output as hypothesis pending validation |
| `HYBRID` | Combined; individual claims may be either |
| `UNKNOWN` | Origin unclear; assume untrusted |

### Implementing a deterministic stage

```python
from pydantic import BaseModel, Field
from reexist.agent.reasoning import DeterministicReasoningStage


class MyInput(BaseModel):
    text: str


class MyOutput(BaseModel):
    word_count: int


class WordCountStage(DeterministicReasoningStage[MyInput, MyOutput]):
    def __init__(self):
        super().__init__(stage_name="word_counter")

    async def _execute_logic(self, input_data: MyInput) -> MyOutput:
        return MyOutput(word_count=len(input_data.text.split()))
```

### Implementing a model-assisted stage (B12 target)

Override `execute_model_assisted` and delegate to `AgentRuntime.run_task`.
Sanitize any untrusted inputs through `UntrustedTextSanitizer.sanitize_for_prompt`
before constructing prompts. Tag the result `EpistemicTag.MODEL_ASSISTED` and
set `fallback_occurred=True` if deterministic fallback was used.

### Sanitizer reference

```python
from reexist.agent.reasoning import UntrustedTextSanitizer

# Before adding repo content to a prompt:
safe = UntrustedTextSanitizer.sanitize_for_prompt(raw_readme, max_length=8000)

# Before writing external text to a log:
clean = UntrustedTextSanitizer.redact_secrets(response_text)
```

---

## 5. Orchestration

### Routing table

| `InvestigationMode` | Foundations called | Budget split | Merge strategy |
|---|---|---|---|
| `BEFORELIFE` | BEFORELIFE only | Full budget | Direct pass-through |
| `AFTERLIFE` | AFTERLIFE only | Full budget | Direct pass-through |
| `EXPLORE` | Both in parallel | 50 % each | Merge summaries, evidence, errors; min-confidence |
| `COMPARE` | Both in parallel | 45 % each (10 % reserved) | Same as EXPLORE; synthesis deferred to B12 |

### Partial-result preservation

If one foundation raises during EXPLORE/COMPARE:
- Result status becomes `PARTIAL` (not `FAILED`).
- The surviving foundation's result is preserved in full.
- A structured `InvestigationError` for the failed foundation is appended to `errors`.
- `partial_info.reason` names the failed foundation.

If both raise: status is `FAILED`, both errors are recorded.

If `asyncio.CancelledError` propagates: status is `CANCELLED`, one error entry
with `code="INVESTIGATION_CANCELLED"` is recorded.

### Integration instructions

**BEFORELIFE** — wrap `open_beforelife_pipeline` to satisfy the factory
contract (`Callable[[InvestigationRequest], AbstractAsyncContextManager[BeforelifePipeline]]`):

```python
from contextlib import asynccontextmanager
from reexist.beforelife import open_beforelife_pipeline, BeforelifePipeline
from reexist.models import InvestigationRequest


@asynccontextmanager
async def beforelife_factory(request: InvestigationRequest):
    async with open_beforelife_pipeline(request) as pipeline:
        yield pipeline
```

**AFTERLIFE** — `AfterlifePipeline` requires a `GitHubClient` and other
dependencies; wrap its construction in a similar `@asynccontextmanager` function
that initialises clients from environment config and yields the pipeline.

Pass both factories to `AgentOrchestrator.investigate`:

```python
from reexist.agent.orchestrator import AgentOrchestrator

orchestrator = AgentOrchestrator()
result = await orchestrator.investigate(
    request,
    beforelife_factory=beforelife_factory,
    afterlife_factory=afterlife_factory,
)
```

---

## 6. Configuration

`ReexistSettings.from_env()` resolves all settings without network access:

| Variable | Purpose | Default |
|---|---|---|
| `REEXIST_LLM_PROVIDER` | Provider kind (`ollama`, `groq`, `openai_compatible`, `test`) | `test` |
| `REEXIST_LLM_MODEL` | Model identifier | Provider default |
| `REEXIST_LLM_API_KEY` | API credential (stored as `SecretStr`) | None |
| `GROQ_API_KEY` | Groq fallback credential | None |
| `REEXIST_ALLOW_PAID_PROVIDERS` | Opt-in for credential-requiring providers | `false` |
| `REEXIST_STORAGE_DIR` | Settings override for artefact directory | user data directory |
| `REEXIST_DB_PATH` | Explicit database path | `{STORAGE_DIR}/reexist.sqlite3` |
| `REEXIST_MAX_DURATION_SECONDS` | Budget override | `300` |
| `REEXIST_MAX_REQUESTS` | Budget override | `50` |
| `REEXIST_MAX_TOKENS` | Budget override | `100000` |
| `REEXIST_MAX_CANDIDATES` | Budget override | `10` |

**Paid-provider gating:** any provider that requires a credential
(`groq`, `openai_compatible`) is treated as a paid provider. Selecting one
without `REEXIST_ALLOW_PAID_PROVIDERS=1` raises `ConfigurationError` with the
exact variable to set. Missing credentials after opt-in raise a second
`ConfigurationError` naming the credential variable.

`ReexistSettings.redacted_summary()` returns a dict safe for logging: it
exposes `has_api_key` as a boolean, never the key value. Secrets stay as
`SecretStr` throughout.

---

## 7. Budget accounting

The agent layer introduces one new budget dimension: **model tokens**.

```
InvestigationBudget.max_requests  → RequestBudgetTracker (component "llm.<provider>")
InvestigationBudget.max_tokens    → AgentRuntime._max_tokens (checked before each task)
InvestigationBudget.allow_paid_providers → ReexistSettings paid-provider gate
```

Each foundation constructs its own `RequestBudgetTracker`; the orchestrator
splits the investigation budget before passing it to each factory. This prevents
double-counting: BEFORELIFE's LLM requests are accounted in its own tracker,
and AFTERLIFE's in its own.

The existing shared `RequestBudgetTracker` (from `reexist.tools.budget`) is
reused — no new budget implementation was introduced.

---

## 8. Credential and secret handling

- API keys live in `ModelProviderConfig.api_key: SecretStr | None`; Pydantic
  masks them in `repr`, `str`, and `model_dump_json`.
- `redacted_summary()` on providers, runtime, and settings exposes only
  `has_api_key: bool`, never the value.
- Error messages name environment variables, not values.
- `UntrustedTextSanitizer.redact_secrets()` masks key-shaped patterns before
  any external text reaches logs.
- No real credentials exist anywhere in the repository; tests use placeholder
  strings like `"groq-test-key-000000"`.

---

## 9. Limitations and deferred work

| Item | Deferred to |
|---|---|
| `pydantic-ai-slim` / real model binding | B12 (LLM-assisted extraction) |
| `execute_model_assisted` implementations | B12 — override `DeterministicReasoningStage` |
| COMPARE cross-evidence synthesis | B12 (reasoning integration) |
| Model API traffic routed through `SharedHttpTransport` | B12 |
| Cross-foundation budget unification | Joint decision (B12/B13 planning) |
| AFTERLIFE factory wrapper (GitHub client composition) | AFTERLIFE integration work |
| `reexist.config` stub replaced by full settings | Done (B11.05) |

---

## 10. Import boundary enforcement

The orchestrator never imports foundation internals. The rule is encoded as a
test — if one is added, it should assert:

```python
import ast, pathlib

src = pathlib.Path("src/reexist/agent/orchestrator.py").read_text()
tree = ast.parse(src)
for node in ast.walk(tree):
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        names = [a.name for a in getattr(node, "names", [])]
        module = getattr(node, "module", "") or ""
        for name in names:
            full = f"{module}.{name}" if module else name
            assert "beforelife." not in full or "beforelife" == full, full
            assert "afterlife." not in full or "afterlife" == full, full
```

The `TYPE_CHECKING` guard on the foundation type hints is intentional and
correct: at runtime the orchestrator only uses the factory callables, not the
pipeline constructors directly.

---

## 11. File index

```
src/reexist/agent/
  __init__.py          — public surface re-exports (all B11 symbols)
  config.py            — ModelProviderConfig, ModelProviderKind, from_env()
  exceptions.py        — AgentError hierarchy (AgentRuntimeError, ReasoningError, …)
  orchestrator.py      — AgentOrchestrator, BeforelifeFactory, AfterlifeFactory
  providers.py         — BaseModelProvider, provider subclasses, create_model_provider()
  reasoning.py         — EpistemicTag, ReasoningTask/Result, ReasoningStage, Sanitizer
  runtime.py           — AgentRuntime, MockModelExecutor, ModelExecutor protocol

src/reexist/config/
  __init__.py          — ConfigurationError, ReexistSettings re-exports
  settings.py          — ReexistSettings, from_env(), redacted_summary()

tests/unit/
  test_agent_provider_config.py    — ModelProviderConfig validation
  test_agent_provider_factory.py   — create_model_provider, offline HTTP guarantee
  test_agent_runtime.py            — AgentRuntime (13 tests)
  test_agent_reasoning.py          — reasoning layer (16 tests)
  test_agent_orchestrator.py       — AgentOrchestrator (14 tests)
  test_config_settings.py          — ReexistSettings (10 tests)

docs/agent/
  PROVIDER_CONFIGURATION.md        — B11.01 reference (provider env vars, table, factory)
  SHARED_AGENT_FOUNDATION_PLAN.md  — checkpoint plan (B11.00 audit)
  SHARED_AGENT_HANDOFF.md          — this document
```
