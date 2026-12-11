# Shared Agent Model Provider Configuration (B11.01)

**Module:** `reexist.agent` (`config.py`, `providers.py`, `exceptions.py`)
**Branch:** `feat/shared-agent`
**Status:** Implemented and unit-tested. Agent runtime, reasoning stages, and
foundation routing are **not** part of this checkpoint (scheduled for B11.02+).

## 1. Purpose

B11.01 establishes the provider configuration and factory seam for the single
shared reasoning agent. Both investigation foundations (BEFORELIFE, AFTERLIFE)
will ultimately receive model access through this seam; neither foundation
configures providers directly.

Everything in this module is inert by design:

- Parsing configuration performs **no network requests**.
- Constructing a provider performs **no network requests** and instantiates no
  HTTP clients (enforced by a unit test that monkeypatches `httpx.Client` and
  `httpx.AsyncClient` to raise).
- Providers are descriptor objects carrying validated configuration, not
  executable clients. Binding them to a runnable model is B11.02 scope.

## 2. Provider configuration structure

`reexist.agent.ModelProviderConfig` (Pydantic v2, `ReexistBaseModel` semantics:
`extra="forbid"`, whitespace-stripped strings):

| Field | Type | Default | Notes |
|---|---|---|---|
| `provider` | `ModelProviderKind` | `test` | Category driving factory selection. |
| `model` | `str \| None` | `None` | Required for every provider except `test`. |
| `base_url` | `AnyHttpUrl \| None` | `None` | Endpoint override; defaults resolved per provider. HTTPS required for non-local hosts; plain HTTP allowed only for localhost endpoints (mirrors `GitHubConfig` policy). |
| `api_key` | `SecretStr \| None` | `None` | Blank strings normalize to `None`; control characters rejected. Required at factory time for `groq` and `openai_compatible`. |
| `timeout_seconds` | `float` | `30.0` | Bounded `(0, 300]`; consumed by the agent runtime, never by parsing. |
| `max_retries` | `int` | `2` | Bounded `[0, 10]`; reserved for the agent runtime. |

Derived helpers: `requires_api_key`, `is_local_only`,
`resolved_base_url()`, `resolved_model_name()`, `redacted_summary()`.

Cross-field validation (model validator):

- `test` provider rejects any `api_key` or `base_url` — the offline provider can
  never be steered toward a network endpoint by configuration accident.
- Non-`test` providers require an explicit `model` identifier.
- `openai_compatible` requires an explicit `base_url` because there is no
  universal default endpoint for OpenAI-compatible servers.

Credential presence for `groq`/`openai_compatible` is enforced at factory
construction (not at parse time) so configuration can be parsed in offline
contexts and validated with a clear error when a provider is actually selected.

### Environment loading

`ModelProviderConfig.from_env(env=None)` reads (blank values are ignored):

| Variable | Applies to | Precedence |
|---|---|---|
| `REEXIST_LLM_PROVIDER` | provider selection | Overrides everything; unknown values fail validation. |
| `REEXIST_LLM_MODEL` | all providers | Overrides `OLLAMA_MODEL` / `GROQ_MODEL`. |
| `REEXIST_LLM_BASE_URL` | all providers | Overrides `OLLAMA_BASE_URL`. |
| `REEXIST_LLM_API_KEY` | credential providers | Overrides `GROQ_API_KEY`. |
| `REEXIST_LLM_TIMEOUT_SECONDS`, `REEXIST_LLM_MAX_RETRIES` | runtime bounds | Numeric parse errors surface as validation errors. |
| `OLLAMA_MODEL`, `OLLAMA_BASE_URL` | `provider=ollama` fallbacks | Used only when the generic variable is unset. |
| `GROQ_MODEL`, `GROQ_API_KEY` | `provider=groq` fallbacks | Used only when the generic variable is unset. |

With no variables set, the configuration resolves to the offline `test`
provider: a fresh clone requires no credentials and performs no inference.

## 3. Supported provider categories

| Kind (`ModelProviderKind`) | Class | Endpoint default | Credential | Notes |
|---|---|---|---|---|
| `ollama` | `OllamaModelProvider` | `http://localhost:11434` | Not required | Local-first inference; any configurable local base URL is honored. No fixed single endpoint is assumed. |
| `groq` | `GroqModelProvider` | `https://api.groq.com/openai/v1` | Required (`GROQ_API_KEY`) | Cloud free tier; credential is stored as `SecretStr` and never rendered. |
| `openai_compatible` | `OpenAICompatibleModelProvider` | None — explicit `base_url` mandatory | Required (`REEXIST_LLM_API_KEY`) | Covers self-hosted OpenAI-protocol servers and other compatible endpoints; capabilities are not assumed identical across endpoints. |
| `test` | `MockModelProvider` | None (`endpoint_url is None`) | Forbidden | Fully offline deterministic provider for unit/integration tests. |

## 4. Provider abstraction and factory

`ModelProvider` is a runtime-checkable `Protocol` exposing `kind`,
`model_name`, `endpoint_url`, `requires_api_key`, `timeout_seconds`,
`max_retries`, and `redacted_summary()`. A shared `BaseModelProvider` base
implements the contract; concrete providers override only construction checks.
The agent runtime (B11.02) will depend on this protocol, never on concrete
provider classes.

`create_model_provider(config) -> ModelProvider` is the single factory entry
point:

- Selects the constructor registered for `config.provider`.
- Raises `UnsupportedModelProviderError` for identifiers without a registered
  constructor (defensive branch; typed configs normally reject these earlier).
- Raises `MissingProviderCredentialError` with an actionable variable name when
  a credential-requiring provider is selected without a key.
- Never falls back to a different provider and never substitutes a model.
- Is deterministic across repeated calls for the same configuration.

## 5. Adding a future provider

1. Add a `ModelProviderKind` member with a stable lowercase value.
2. Extend the credential-provider set in `config.py` if the provider requires a
   key, and add any cross-field validation rules (endpoint requirements,
   forbidden combinations).
3. Optionally add environment fallback variables following the existing
   precedence pattern (generic `REEXIST_LLM_*` first).
4. Subclass `BaseModelProvider` in `providers.py`, adding construction-time
   checks (for example credential presence).
5. Register the class in `_PROVIDER_CONSTRUCTORS`.
6. Extend `tests/unit/test_agent_provider_config.py` and
   `tests/unit/test_agent_provider_factory.py` with validation and construction
   cases, including the offline no-HTTP-client guarantee.

## 6. Credential handling and redaction

- Credentials are typed `SecretStr`; Pydantic masks them in `repr`, `str`, and
  `model_dump_json()` (`**********`).
- `redacted_summary()` on both configuration and provider descriptors exposes
  `has_api_key` / `requires_api_key` booleans, never key material.
- Error messages name environment variables, not values.
- Tests use placeholder strings only; no real keys exist in the repository.
- URL validation reuses the project's HTTPS-for-non-local-host policy; no SSRF
  protections in `reexist.tools.http.security` were weakened or duplicated.

## 7. Dependency decision

**No new runtime dependencies were added in B11.01.**

Rationale:

- This checkpoint constructs configuration and inert provider descriptors. It
  exercises no LLM execution path where `pydantic-ai` would provide value
  (structured-output runs, tool calling, `TestModel`).
- Installing `pydantic-ai` now would add an unexercised dependency tree, enlarge
  `uv.lock`, and risk pinning a version before its `TestModel` and HTTP-client
  injection behavior is validated against our budget semantics.
- The earlier B11 planning document proposed adding `pydantic-ai>=0.0.14,<1.0`
  during the configuration checkpoint; that recommendation is superseded by
  this deferred introduction, per the dependency-assessment requirement.

**Recommendation for B11.02** (to be re-verified against the official
PydanticAI documentation at that time): prefer the narrower
`pydantic-ai-slim` distribution with only the extras actually used by our
provider kinds (OpenAI-compatible client for `ollama` `/v1`, `groq`, and
`openai_compatible`; `TestModel` for the offline provider), pinned to a current
stable release compatible with Python 3.12 and `pydantic>=2.10,<3.0`. Avoid the
full `pydantic-ai` meta-package, which drags provider SDKs we do not need, and
avoid installing any vendor SDK directly.

## 8. Relationship to shared HTTP transport and request budgets

Existing shared infrastructure was reused, not duplicated:

- `reexist.tools.http.SharedHttpTransport` remains the only general-purpose
  HTTP transport.
- `reexist.tools.budget.RequestBudgetTracker` remains the only request-budget
  implementation. A unit test asserts `reexist.agent` does not re-export or
  reimplement either.
- URL and credential hygiene follow the same conventions as
  `reexist.intelligence.github.GitHubConfig` (HTTPS enforcement, `SecretStr`,
  redacted summaries).

**Documented limitation:** provider descriptors hold endpoint metadata but do
not yet route model API traffic through `SharedHttpTransport`, and model
requests are not yet counted against `RequestBudgetTracker`. B11.02 must
implement this integration and owns the following contract:

1. The provider factory (or a runtime constructor it delegates to) must accept
   an injectable async HTTP client or transport factory so model API calls ride
   the shared transport's timeout, retry, and accounting semantics.
2. Model API requests must be budget-accounted under a distinct component name
   (for example `llm.<provider>`) inside the shared `RequestBudgetTracker`, so
   request usage remains attributable per component without double counting.
3. The offline `test` provider must remain constructible and runnable without any
   HTTP client, preserving deterministic offline CI.
4. Unification of the standalone `GitHubClient` local request counter remains an
   AFTERLIFE-owned coordination item and is out of scope here.

## 9. Known limitations

- Providers are descriptors only; no inference, structured outputs, retries, or
  cancellation exist yet (B11.02 runtime, B11.03 reasoning stages).
- Groq free-tier token-per-minute ceilings are a runtime concern; prompt
  chunking policy is deferred to the reasoning-stage checkpoint, consistent with
  `docs/beforelife/LLM_PROVIDER_EVALUATION.md`.
- `openai_compatible` makes no capability assumptions; capability negotiation
  belongs to the runtime.
- Shared contracts in `reexist.models` were not modified; `ModelProviderKind`
  intentionally lives in `reexist.agent` because provider selection is an agent
  concern, not a shared investigation contract.

## 10. Next checkpoint (B11.02)

1. Introduce the chosen `pydantic-ai-slim` distribution and construct executable
   models from `ModelProviderConfig` (OpenAI-compatible client for
   ollama/groq/openai_compatible endpoints; `TestModel` for the offline kind).
2. Implement `AgentRuntime` with token/duration/request budget enforcement,
   timeout and cancellation handling, and partial-result preservation.
3. Route model API traffic through the shared HTTP transport boundary and add
   `llm.<provider>` request accounting as specified in section 8.
4. Add typed request/response contracts and structured-output validation.
