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
Single Reasoning Agent (reexist.agent)  [Planned: P04]
   ├──► BEFORELIFE (reexist.beforelife) [Planned: P03-A]
   │      Problem discovery, clustering, demand validation, alternatives, MVP
   └──► AFTERLIFE (reexist.afterlife)   [Standalone workflow available]
          Repo discovery, dormancy classification, archaeology, license, recovery
   │
   ▼
Evidence & Cross-Lifecycle Comparison   [Shared integration pending]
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
- `src/reexist/agent/`: Shared agent provider configuration and factory (B11.01). `ModelProviderConfig` and `create_model_provider()` describe Ollama, Groq, OpenAI-compatible, and offline test providers as inert descriptors with credential-safe redaction. See [agent provider configuration](agent/PROVIDER_CONFIGURATION.md).
- `src/reexist/cli/`: `reexist` CLI (`afterlife inspect`, `afterlife investigate`, `afterlife discover`, `history list/show/evidence/export/delete`).
- Tooling & CI: `pyproject.toml`, `uv.lock`, Ruff, strict mypy, pytest, and GitHub Actions.

### Planned (Not Yet Implemented)

Proposed runtime dependencies (documented in `pyproject.toml`, not yet installed):

- **Agent orchestration**: `pydantic-ai-slim` with only the extras required by the configured provider kinds (recommended for the B11.02 agent runtime; the full `pydantic-ai` meta-package and vendor SDKs remain excluded). The offline test provider must stay runnable without any provider dependency.
- **Web extraction**: `trafilatura`.
- **Additional ecosystem coverage**: Non-Python manifest analysis.
- **Rendering**: Dossier generation and a shared terminal renderer.

## Standalone investigation lifecycle

The CLI and programmatic callers can use `open_investigation_pipeline()` to compose GitHub, PyPI, OSV and deps.dev for a single investigation. An asynchronous exit stack closes successfully opened clients after completion, failure or cancellation. The callers supplying existing clients directly own the lifecycle and accounting of those clients.

The composed runtime shares a request tracker, deadline and response transfer limit across the built-in providers. Provider-specific caps can further reduce the available attempts. Static inspection uses remaining file and byte allowances and pins tree and file reads to a known commit where available. Saved CLI runs cache validated public deps.dev graphs in SQLite and retain their original retrieval times. [Runtime composition and limits](integration/AFTERLIFE_A15_HANDOFF.md)

## Security Boundaries

- **Credential hygiene**: Secrets are loaded at runtime from environment variables or local `.env` (gitignored) and must be redacted from logs, errors, and exported dossiers.
- **No automatic external actions**: RE:EXIST never forks repositories, opens issues, submits PRs, or modifies external codebases.
- **Bounded execution**: The composed AFTERLIFE path enforces the configured request, duration and candidate limits. It also bounds provider response bytes and static inspection. Agent-side token accounting remains part of shared orchestration.

