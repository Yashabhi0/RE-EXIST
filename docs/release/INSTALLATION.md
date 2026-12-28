# Installation and troubleshooting

For development, run `uv sync --locked` with CPython 3.12 or newer. Use the
release wheel from a distinct directory or environment for install testing.

```text
uv build
uv tool install ./dist/reexist-0.1.0-py3-none-any.whl
reexist --version
reexist --help
reexist config --json
```

Dependencies come from the configured package index or from the local
cache. Database writes default to the per-user database. Provide
`--db-path` before the subcommand to choose a different file. Preserve a
copy of important data before testing a new version. Startup migrates an
existing database through the versioned schema.

- **GitHub authentication** is optional for public repository data. Set
  `GITHUB_TOKEN` to enable authenticated access and optional Discussions.
  Rate limits and missing provider evidence can produce a partial result.
- **Model inference** is optional. Set `REEXIST_LLM_PROVIDER` and
  `REEXIST_LLM_MODEL`, then use `--inference` on a supported command.
  Credentialed Groq use also requires an authorized key and `--allow-paid`.
  For a local Ollama server, use an already installed model.
- **Development environment files** can be loaded explicitly with
  `uv run --env-file .env reexist config`. The CLI reads environment variables
  and does not read `.env` itself. Keep credentials outside tracked files.
- **Budget or deadline** limits retain available findings. Reduce the
  scope, change the budget, or review the saved dossier and recorded
  unknowns before retrying. Ctrl+C returns exit code 130.
- **JSON** output can be parsed independently of diagnostics on stderr.
  Use `NO_COLOR=1` for non-color terminal presentation.

Review the [command guide](../integration/PRODUCT_CLI.md), [architecture](../ARCHITECTURE.md)
and [contributor guidance](../../CONTRIBUTING.md). Release acceptance and known
limits are tracked in [MVP readiness](MVP_RELEASE_READINESS.md).
