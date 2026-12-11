# RE:EXIST Architecture

## Core Architectural Principles

1. **One Repository, One Product, One Reasoning Agent**: `BEFORELIFE` and `AFTERLIFE` are specialized investigation modules invoked by a single reasoning agent, not separate autonomous agents.
2. **Local-First & Zero Mandatory Cost**: Configuration, research caches, investigation memory, and dossiers live locally. Supported workflows must operate without mandatory paid services (`allow_paid_providers=False` by default).
3. **Provider Independence**: Shared contracts (`reexist.models`) do not depend on any LLM vendor, agent framework, or HTTP client.
4. **Read-Only Research & Untrusted Content Isolation**: External repositories and web pages are treated as untrusted data. External code is never executed.
5. **Preservation of Partial Findings**: Budget exhaustion or external tool failures must record structured `InvestigationError` entries and preserve valid partial evidence rather than discarding work.

## High-Level Flow

```text
Developer Objective (InvestigationRequest)
   │
   ▼
ReexistSettings.from_env()              [B11.05 — env config, paid-provider gating]
   │
   ▼
AgentOrchestrator.investigate()         [B11.04 — mode routing, budget splitting]
   ├──► BEFORELIFE (reexist.beforelife) [B01–B10 — discovery, clustering, MVP, pipeline]
   │      BeforelifePipeline.investigate(request) → InvestigationResult
   └──► AFTERLIFE (reexist.afterlife)   [A01–A16 — dormancy, archaeology, recovery, pipeline]
          AfterlifePipeline.investigate(request)  → InvestigationResult
   │
   ▼
Evidence merge + partial-result         [B11.04 — EXPLORE/COMPARE merge logic]
preservation on failure/cancellation
   │
   ▼
(LLM-assisted reasoning)                [B12 — model-assisted extraction, deferred]
AgentRuntime.run_task()                 [B11.02 — budget, retry, timeout, cancel]
DeterministicReasoningStage             [B11.03 — typed tasks, epistemic tagging]
   │
   ▼
Scoring, Confidence & Unified Verdict   [Planned: P06]
   │
   ▼
InvestigationResult ──► Dossiers (reexist.dossiers) & SQLite Memory (reexist.memory)
```

## Implemented vs. Planned Components

### Implemented

- `src/reexist/models/`: Provisional Pydantic v2 contracts (`InvestigationRequest`, `InvestigationBudget`, `EvidenceRecord`, `EvidenceReference`, `FeasibilityAssessment`, `AlternativeSolution`, `Risk`, `InvestigationError`, `PartialResultInfo`, `InvestigationResult`, and supporting enums).
- `src/reexist/intelligence/`: Read-only clients for GitHub REST, PyPI JSON, deps.dev v3, OSV v1, and optional GitHub.com GraphQL Discussions. [GitHub interfaces](GITHUB_INTELLIGENCE.md)
- `src/reexist/afterlife/`: Complete standalone AFTERLIFE investigation engine (`discovery`, `dormancy`, `history`, `demand`, `archaeology`, `dependencies`, `licensing`, `recovery`, `investigation` pipeline, and `AfterlifeToolset`).
- `src/reexist/memory/`: Versioned local SQLite persistence (`investigations`, `evidence_records`, `provider_cache`, `feedback`).
- `src/reexist/agent/`: Shared agent foundation (B11.01–B11.05). Includes provider configuration and factory (`ModelProviderConfig`, `create_model_provider()`), agent runtime with budget enforcement and retry semantics (`AgentRuntime`, `MockModelExecutor`), deterministic-first reasoning abstractions (`ReasoningTask`, `ReasoningResult`, `EpistemicTag`, `UntrustedTextSanitizer`), and foundation orchestration (`AgentOrchestrator` routing `InvestigationMode` to BEFORELIFE/AFTERLIFE). See [agent handoff](agent/SHARED_AGENT_HANDOFF.md).
- `src/reexist/config/`: Environment settings (`ReexistSettings`) with paid-provider opt-in gating, budget defaults, storage paths, and credential-free redacted summaries (B11.05).
- `src/reexist/beforelife/`: Complete BEFORELIFE investigation engine (B01–B10): problem discovery, clustering, demand validation, alternatives analysis, feasibility, MVP planning, and `BeforelifePipeline.investigate()`.
- `src/reexist/cli/`: `reexist` CLI (`afterlife inspect`, `afterlife investigate`, `afterlife discover`, `history list/show/evidence/export/delete`).
- Tooling & CI: `pyproject.toml`, `uv.lock`, Ruff, strict mypy, pytest, and GitHub Actions.

### Planned (Not Yet Implemented)

- **LLM model binding**: `pydantic-ai-slim` with only the extras required by the configured provider kinds. The offline `MockModelExecutor` works without any provider SDK. Planned for B12 (LLM-assisted extraction).
- **Model-assisted reasoning stages**: `execute_model_assisted` on `DeterministicReasoningStage` subclasses. Default raises `MODEL_ASSISTED_NOT_SUPPORTED`; B12 will override for extraction tasks.
- **COMPARE cross-evidence synthesis**: orchestrator currently delegates to the EXPLORE merge path. Cross-evidence synthesis deferred to B12.
- **Model API traffic through `SharedHttpTransport`**: the runtime's `MockModelExecutor` uses no HTTP; routing real executors through the shared transport is a B12 integration item.
- **Web extraction**: `trafilatura`.
- **Additional ecosystem coverage**: Non-Python manifest analysis.
- **Rendering**: Dossier generation and a shared terminal renderer.

## Standalone investigation lifecycle

The CLI and programmatic callers can use `open_investigation_pipeline()` to compose GitHub, PyPI, OSV and deps.dev for a single investigation. An asynchronous exit stack closes successfully opened clients after completion, failure or cancellation. The callers supplying existing clients directly own the lifecycle and accounting of those clients.

The composed runtime shares a request tracker, deadline and response transfer limit across the built-in providers. Provider-specific caps can further reduce the available attempts. Static inspection uses remaining file and byte allowances and pins tree and file reads to a known commit where available. Saved CLI runs cache validated public deps.dev graphs in SQLite and retain their original retrieval times. [Runtime composition and limits](integration/AFTERLIFE_A15_HANDOFF.md)

## Security Boundaries

- **Credential hygiene**: Secrets are loaded at runtime from environment variables or local `.env` (gitignored) and must be redacted from logs, errors, and exported dossiers.
- **No automatic external actions**: RE:EXIST never forks repositories, opens issues, submits PRs, or modifies external codebases.
- **Bounded execution**: The composed AFTERLIFE path enforces the configured request, duration and candidate limits. It also bounds provider response bytes and static inspection. The shared agent runtime (`AgentRuntime`) enforces token budgets and accounts model requests under component `llm.<provider>` within the shared `RequestBudgetTracker`; per-foundation budget splitting is handled by `AgentOrchestrator`.

