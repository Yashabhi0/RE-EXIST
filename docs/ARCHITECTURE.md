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
   │      Optional B12 classification via AgentRuntime and SharedHttpTransport
   │      BeforelifePipeline.investigate(request) → InvestigationResult
   └──► AFTERLIFE (reexist.afterlife)   [A01–A16 — dormancy, archaeology, recovery, pipeline]
          AfterlifePipeline.investigate(request)  → InvestigationResult
   │
   ▼
Evidence merge + partial-result         [B11.04 — routing, B12 — COMPARE synthesis]
preservation on failure/cancellation
   │
   ▼
Scoring, Confidence & Unified Verdict   [B13 — deterministic assessment]
   │
   ▼
InvestigationResult ──► SQLite Memory (reexist.memory)
                  └───► B16 dossier assembly and Markdown / JSON exports
```

## Implemented vs. Planned Components

### Implemented

- `src/reexist/models/`: Provisional Pydantic v2 contracts (`InvestigationRequest`, `InvestigationBudget`, `EvidenceRecord`, `EvidenceReference`, `FeasibilityAssessment`, `AlternativeSolution`, `Risk`, `InvestigationError`, `PartialResultInfo`, `InvestigationResult`, and supporting enums).
- `src/reexist/intelligence/`: Read-only clients for GitHub REST, PyPI JSON, deps.dev v3, OSV v1, and optional GitHub.com GraphQL Discussions. [GitHub interfaces](GITHUB_INTELLIGENCE.md)
- `src/reexist/afterlife/`: Complete standalone AFTERLIFE investigation engine (`discovery`, `dormancy`, `history`, `demand`, `archaeology`, `dependencies`, `licensing`, `recovery`, `investigation` pipeline, and `AfterlifeToolset`).
- `src/reexist/memory/`: Versioned local SQLite persistence for investigations, evidence, provider cache, profiles and feedback.
- `src/reexist/agent/`: Shared agent foundation (B11.01–B11.05). Includes provider configuration and factory (`ModelProviderConfig`, `create_model_provider()`), agent runtime with budget enforcement and retry semantics (`AgentRuntime`, `MockModelExecutor`), deterministic-first reasoning abstractions (`ReasoningTask`, `ReasoningResult`, `EpistemicTag`, `UntrustedTextSanitizer`), and foundation orchestration (`AgentOrchestrator` routing `InvestigationMode` to BEFORELIFE/AFTERLIFE). See [agent handoff](agent/SHARED_AGENT_HANDOFF.md).
- `src/reexist/config/`: Environment settings (`ReexistSettings`) with paid-provider opt-in gating, budget defaults, storage paths, and credential-free redacted summaries (B11.05).
- `src/reexist/beforelife/`: Complete BEFORELIFE investigation engine (B01–B10): problem discovery, clustering, demand validation, alternatives analysis, feasibility, MVP planning, and `BeforelifePipeline.investigate()`.
- `src/reexist/cli/`: Unified Argparse and Rich CLI with two foundation workflows, linked research, dossiers, history, profiles, feedback and provider diagnostics.
- Tooling & CI: `pyproject.toml`, `uv.lock`, Ruff, strict mypy, pytest, and GitHub Actions.
- B12 adds live SDK binding over `SharedHttpTransport`, optional typed BEFORELIFE
  classification, and deterministic COMPARE synthesis. [B12 handoff](agent/B12_HANDOFF.md)
- B13 adds a deterministic suitability rubric, independent confidence and
  eligibility-aware verdicts to the orchestrator. [B13 handoff](agent/B13_HANDOFF.md)

### Planned (Not Yet Implemented)

- **Additional ecosystem coverage**: Non-Python manifest analysis.

## Standalone investigation lifecycle

The dossier package consumes results produced by the standalone pipelines,
the agent, or SQLite. Its typed opportunity dossier carries assessment
authority and source-linked evidence, with Markdown and JSON exports.
[Dossier integration handoff](integration/DOSSIER_HANDOFF.md)

The Argparse CLI uses Rich for investigation results, progress, provider
diagnostics and local history. The same CLI presents linked relationships
and applicability assessments, and regenerates dossiers from saved results.
[Product CLI](integration/PRODUCT_CLI.md)

`InvestigationRuntime` composes the two foundation factories, shared agent,
provider cache and persistence. It allocates a single request and response
budget across linked research. SQLite stores optional detailed snapshots in
the parent investigation row. [Runtime composition](integration/INVESTIGATION_RUNTIME.md)

The CLI and programmatic callers can use `open_investigation_pipeline()` to compose GitHub, PyPI, OSV and deps.dev for a single investigation. An asynchronous exit stack closes successfully opened clients after completion, failure or cancellation. The callers supplying existing clients directly own the lifecycle and accounting of those clients.

The composed runtime shares a request tracker, deadline and response transfer limit across the built-in providers. Provider-specific caps can further reduce the available attempts. Static inspection uses remaining file and byte allowances and pins tree and file reads to a known commit where available. Saved CLI runs cache validated public deps.dev graphs in SQLite and retain their original retrieval times. [Runtime composition and limits](integration/AFTERLIFE_A15_HANDOFF.md)

## Security Boundaries

- **Credential hygiene**: Secrets are loaded at runtime from environment variables or local `.env` (gitignored) and must be redacted from logs, errors, and exported dossiers.
- **No automatic external actions**: RE:EXIST never forks repositories, opens issues, submits PRs, or modifies external codebases.
- **Bounded execution**: The parent investigation shares request, deadline and response-byte bounds with child research. Static inspection enforces file limits. Model requests count against the same request budget and use the existing token accounting. The public web search adapter accounts opaque provider calls as invocations.


## Shared discovery preferences

The CLI resolves the SQLite developer profile once into a typed request snapshot.
The snapshot excludes time, team size and budget. EXPLORE forwards it through
the child investigations and validated problem repository search. BEFORELIFE
uses three existing GitHub issue searches for the objective and up to two
variants, with a Stack Exchange language hint. General forums stay broad.
AFTERLIFE adds at most one preferred keyword search when the budget allows
multiple calls. Existing intent qualifiers and broad searches still apply.
Each matching preference category adds four repository priority points up to
twelve, plus six for a language match, capped at 100 overall. Preference reasons
are discovery metadata. Demand, confidence and verdicts use the existing
evidence contracts.

BEFORELIFE ranks title matches first. A body alone qualifies when one
sentence covers all meaningful objective terms (at least two) with an
independent consequence or workaround cue. Source reliability precedes
profile order. This lexical test can miss synonyms.

### Investigation context

The saved request owns the original objective. EXPLORE retains it when
scoping a child to a repository. The primary cluster's summary quotes a
corroborating report sentence when available and records uncertainty
otherwise. Its canonical title remains the display headline.

Solution and adversarial searches and linked repository planning start with
the objective. The bounded query may include one tool name from the report.
Linked discovery carries the original in `search_objective` and the problem
narrative in `objective`. Its domain label does not drive outgoing queries.
Saved dossiers read the original request and cluster without a migration.
