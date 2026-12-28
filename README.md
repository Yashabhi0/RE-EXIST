<p align="center">
  <img src="assets/logo.svg" alt="RE:EXIST logo" width="280">
</p>

<h1 align="center">RE:EXIST</h1>

<p align="center">
  <strong>Before the first commit. Beyond the last.</strong><br>
  Discover what deserves to exist — and what deserves to exist again.
</p>

<p align="center">
  <a href="https://github.com/Yashabhi0/RE-EXIST/actions/workflows/ci.yml">
    <img src="https://github.com/Yashabhi0/RE-EXIST/actions/workflows/ci.yml/badge.svg" alt="CI">
  </a>
  <img src="https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/architecture-local--first%20%7C%20%E2%82%B90%20mandatory-1f2937" alt="Local-First">
</p>

RE:EXIST is an evidence-driven, local-first software opportunity intelligence system built around a single reasoning agent and two complementary investigation foundations.

---

## What Is RE:EXIST?

Developers frequently invest weeks into projects based on gut feel, surface-level trends, or incomplete research — overlooking existing tools, misjudging demand, or reinventing software that already exists in a recoverable state.

RE:EXIST addresses this by investigating two complementary engineering questions using verifiable, source-traceable evidence:

- **What unresolved problems genuinely deserve new software?**
- **Which abandoned or neglected open-source projects deserve another life?**

Instead of acting as a generic idea generator, RE:EXIST is designed to separate validated demand from noise, surface contradictory evidence, evaluate technical feasibility, and recommend whether to build, revive, modernize, extend, or pass.

---

## Two Investigation Foundations

RE:EXIST is **one product, one repository, and one reasoning agent** composed of two independent investigation modules:

| Foundation | Mission | Core Scope | Status |
|---|---|---|---|
| **BEFORELIFE** | Discover what deserves to exist | Problem discovery from public communities, cross-source clustering and deduplication, demand validation, alternative/gap analysis, adversarial validation, technical feasibility, and MVP scoping. | Standalone pipeline with opt-in model classification |
| **AFTERLIFE** | Recover what deserves to return | Dormant repository discovery, dormancy classification, historical & surviving-demand analysis, read-only technical archaeology, license eligibility, and recovery roadmaps. | Standalone pipeline and CLI |

A shared cross-lifecycle intelligence layer compares creation, revival, modernization, and extension strategies using verifiable, source-traceable evidence.

## Current Status

| Area | Status | Notes |
|---|---|---|
| Package layout (`src/reexist/`) | **Implemented** | 12 module boundaries established under `src` layout |
| Shared data contracts (`reexist.models`) | **Implemented (Provisional)** | Pydantic v2 models and enums; pending joint approval |
| Engineering tooling & CI | **Implemented** | `uv`, Hatchling, Ruff, mypy (`strict`), pytest, GitHub Actions |
| CLI entrypoint (`reexist`) | **Implemented** | Both foundations, linked research, local history and dossier exports |
| Shared investigation API | **Implemented** | Four orchestrator modes, optional model execution, COMPARE synthesis and deterministic assessment. [Architecture](docs/ARCHITECTURE.md) |
| Local SQLite memory | **Implemented** | Persists investigation results and evidence |
| Opportunity dossier API | **Implemented** | Evidence-backed Markdown and JSON exports across four investigation modes. [Dossier handoff](docs/integration/DOSSIER_HANDOFF.md) |
| Preferences and feedback | **Implemented** | Stored locally in the investigation database |

## Local Development Setup

### Prerequisites

- **Python 3.12+**
- **[uv](https://docs.astral.sh/uv/)**

No API keys or paid services are required to install the package or run the offline test suite.
See [installation and troubleshooting](docs/release/INSTALLATION.md) for wheel installation,
provider configuration, database locations and common failures.

### Installation & Local Setup

```bash
# Clone the repository
git clone https://github.com/Yashabhi0/RE-EXIST.git
cd RE-EXIST

# Install locked dependencies (including dev tooling)
uv sync --locked

# Optional: copy local environment template (never commit .env)
cp .env.example .env

# Browse the RE:EXIST CLI
uv run reexist --help
```

On the first interactive discovery, answer six skippable questions. RE:EXIST
saves one local profile for both foundations and continues the command.
Review or change it at any time. Repeated language, domain and interest options replace the
corresponding field for that run. Saved languages guide ranking. An explicit
AFTERLIFE language filters repositories.

```sh
uv run reexist beforelife discover "Python developer tooling"
uv run reexist profile show
uv run reexist profile setup
uv run reexist profile set --language Python --domain devtools --interest "CLI tools"
uv run reexist explore "Developer productivity" --interest testing --exclude-domain gaming
```

JSON and piped input skip setup. See [profile editing and exclusions](docs/integration/PRODUCT_CLI.md#guided-discovery).

Run a bounded discovery or inspect a specific repository.

```console
uv run reexist afterlife discover "python cli" --language Python --limit 5 --max-requests 8
uv run reexist afterlife inspect pallets/click --max-requests 25
uv run reexist beforelife inspect "Python lockfile drift" --max-requests 20
uv run reexist explore "Reproducible Python builds" --max-requests 40
uv run reexist config --json
uv run reexist history list --json
```

Use `--json` for machine output and `NO_COLOR` for plain terminal output.
See the [CLI guide](docs/integration/PRODUCT_CLI.md) for all commands and
the [terminal guide](docs/integration/TERMINAL_PRESENTATION.md) for terminal behavior.

---

## Testing & Quality

All mandatory tests run offline using deterministic fixtures and `httpx.MockTransport` (optional live GitHub smoke tests are skipped unless `REEXIST_RUN_LIVE_GITHUB_TESTS=1` is set).

```bash
# Run the test suite
uv run pytest

# Run Ruff linter and format verification
uv run ruff check .
uv run ruff format --check .

# Run strict static type checking
uv run mypy src

# Build distribution artifacts
uv build
```

Export optional overrides from `.env.example` in your shell. Never commit `.env` or credentials.

## Architecture & Module Ownership

RE:EXIST uses one repository, one product, and one reasoning agent. `BEFORELIFE` and `AFTERLIFE` are investigation modules, not separate autonomous agents.

| Module | Ownership | Responsibility | Status |
|---|---|---|---|
| `reexist.afterlife` | Abhi | Repository discovery, dormancy classification, recovery planning | Stub |
| `reexist.beforelife` | Developer B | Problem discovery, clustering, demand validation, MVP definition | Stub |
| `reexist.intelligence` | Abhi | Read-only GitHub, PyPI, deps.dev, OSV, and static analysis adapters | Stub |
| `reexist.memory` | Abhi | Local SQLite persistence for investigations, evidence, and feedback | Stub |
| `reexist.cli` | Abhi | `reexist` CLI commands and progress reporting | Minimal entrypoint |
| `reexist.agent` | Shared (Dev B lead) | Single-agent orchestration and budget enforcement | Stub |
| `reexist.scoring` | Shared (Dev B lead) | Rubric scoring, eligibility gates, and confidence evaluation | Stub |
| `reexist.dossiers` | Shared (Dev B lead) | Terminal, Markdown, and sanitized JSON dossier generation | Stub |
| `reexist.models` | Shared | Provider-independent Pydantic v2 contracts | Implemented (Provisional) |
| `reexist.tools` | Shared | Deterministic, read-only tool interfaces | Stub |
| `reexist.evidence` | Shared | Evidence normalization, verification, and traceability | Stub |
| `reexist.config` | Shared | Local configuration and developer profile | Stub |

## Security Boundaries

- **Never execute untrusted external repository code.** All technical archaeology is strictly read-only.
- **Treat external web/repository content as untrusted data.** Prevent prompt injection from overriding tool permissions.
- **No secrets in version control.** `.env`, credentials, local SQLite databases, and generated dossiers are excluded via `.gitignore`.
- **No mandatory paid infrastructure.** Default budgets set `allow_paid_providers=False`.

## Documentation

- [Architecture Overview](docs/ARCHITECTURE.md)
- [Shared Data Contracts](docs/CONTRACTS.md)
- [Development Roadmap](docs/ROADMAP.md)
- [Contributing Guide](CONTRIBUTING.md)
- [Product Requirements Document](PRD.md)

## License

No open-source license has been selected yet (`LICENSE` is not present in the repository). Licensing will be finalized by the maintainers prior to initial public release.

## Local profile and history

The CLI uses `--db-path` before the command, then `REEXIST_DB_PATH`, then
the per-user SQLite database. Set environment variables in the shell.
RE:EXIST does not automatically load `.env`.

- Windows uses `%LOCALAPPDATA%/reexist/reexist.sqlite3`.
- macOS uses `~/Library/Application Support/reexist/reexist.sqlite3`.
- Linux uses `$XDG_DATA_HOME/reexist/reexist.sqlite3`, defaulting to
  `~/.local/share/reexist/reexist.sqlite3`.

To import the legacy database, launch from its project directory before
creating a new default. If the default is absent, RE:EXIST copies
`./data/reexist.sqlite3` with SQLite backup and reports the migration on
stderr. The original survives. An existing destination always wins. Open
another legacy copy explicitly with `reexist --db-path ./data/reexist.sqlite3 profile show`.

## One-run exclusions

Repeated `--exclude-domain` values merge with saved exclusions. Use
`reexist explore "CI tools" --no-saved-exclusions --exclude-domain gaming`
to ignore saved domains and excluded opportunities for one run while
applying the supplied exclusion. Your profile stays intact. The gaming
exclusion also covers repository topics `game`, `games` and `video-games`.
Free text retains the usual uncertainty rules.
