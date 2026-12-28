# RE:EXIST CLI

Use `uv run reexist --help` in a checkout. A wheel installation exposes the
same `reexist` entry point. Optional provider configuration and the local
database are shown by `reexist config --json`. Configuration reports
credential presence and enabled defaults without a live provider probe.

```text
reexist beforelife discover "Python developer tools" --max-requests 15
reexist beforelife inspect "Dependency drift in lockfiles" --max-requests 25
reexist afterlife discover "Python developer tools" --language Python
reexist afterlife inspect owner/project --max-requests 30
reexist afterlife inspect owner/project --agent
reexist explore "Build reproducibility in CI" --max-requests 40
reexist explore "Maintained alternatives" --repository owner/project
reexist compare INVESTIGATION_ID --max-requests 60
reexist history list --json
reexist history show INVESTIGATION_ID
reexist history evidence INVESTIGATION_ID
reexist dossier show INVESTIGATION_ID
reexist dossier export INVESTIGATION_ID --format markdown -o dossier.md
reexist dossier export INVESTIGATION_ID --format json
reexist profile set --language Python --interest "Developer tools" --hours-per-week 4
reexist profile show --json
reexist feedback INVESTIGATION_ID --comment "Validate CI workflows first" --rating 4
reexist feedback INVESTIGATION_ID --list
```

AFTERLIFE inspect defaults to the deterministic foundation report.
`--agent` adds shared scoring and verdict assessment. BEFORELIFE, EXPLORE,
and COMPARE use the shared agent with deterministic defaults. COMPARE uses
the original objective and repository seed from a saved investigation and
runs fresh research. Dossier commands regenerate local findings without
network calls. `--no-save` leaves research results out of history. When
comparing an existing record, use `--no-cache` as well to avoid cache writes.

For inference in supported research commands, configure `REEXIST_LLM_PROVIDER`
and `REEXIST_LLM_MODEL` and pass `--inference`. Ollama can use its local
default endpoint or `OLLAMA_BASE_URL`. Groq also requires `GROQ_API_KEY`
and the `--allow-paid` opt-in. Source extraction and factual assessments use
provider records and deterministic rules. See [provider configuration](../agent/PROVIDER_CONFIGURATION.md).

Use `--json` for a single machine-readable document. Progress and diagnostics
are kept on stderr. Set `NO_COLOR=1` to disable color. Partial investigations
identify incomplete evidence and retain available findings. Investigations
interrupted by Ctrl+C use exit code 130. The parent database path is set with
`--db-path` before the command or `REEXIST_DB_PATH`. Profiles and feedback
are local records and leave factual findings and historical evidence intact.

Review command dispatch in `cli/app.py`, investigation rendering in
`cli/product.py`, provider composition in `runtime.py` and dossier
regeneration in `dossiers/saved.py`. Run `uv run pytest tests/unit/test_cli.py
tests/unit/test_product_cli.py` to exercise public argument parsing,
JSON output and local state. The fixture suite uses offline inputs.

## Guided discovery

The first interactive `beforelife discover`, `afterlife discover` or `explore`
asks about domains, languages, interests, excluded domains, licenses and experience.
Separate choices with commas. Enter keeps a field. Ctrl+C cancels before saving
or starting discovery. Even an all-skipped setup counts as complete. Existing
manual profiles skip the wizard. Run `reexist profile setup` to revisit it.
Setup writes to the selected local database even with investigation `--no-save`.
Piped input and `--json` skip prompts. Use `profile set` for automation.

```sh
reexist profile show --json
reexist profile set --domain devtools --language Python --interest "CLI tools"
reexist afterlife discover "build tools" --language Rust --domain CI --domain testing
reexist beforelife discover "build tools" --interest packaging --exclude-domain gaming
reexist explore "Developer productivity" --no-save
reexist profile set --clear domains --clear interests --clear excluded_domains
```

Repeat `--domain`, `--interest` and `--language` to replace
each supplied field for a run. Omitted fields use the shared profile. Reset
fields with repeated `--clear` names from `profile set --help`. Clearing fields
keeps completed setup status. COMPARE reuses saved preferences and accepts a
language override. Explicit languages retain provider filters including
AFTERLIFE's hard repository filter. Saved languages, licenses, interests,
learning goals, complexity and experience are preferences. Exact topic or
issue tag matches to excluded domains and exact excluded repository slugs or
problem titles remove candidates. Text mentions alone get an uncertainty note.
Selected search terms and language tags are sent to the relevant search providers.

Explicit `explore --repository owner/name` takes precedence over a profile
exclusion and reports a warning. Ordinary GitHub issue discovery checks
repository topics after source searches. It caches each owner/repository
lookup for the batch, up to the per-source limit (at most 15 repositories)
and the remaining GitHub budget. Missing metadata leaves the candidate
visible with an unknown exclusion status. Issue labels cannot establish
repository membership in an excluded domain.

## One-run exclusions

Repeated `--exclude-domain` values merge with saved exclusions. Use
`reexist explore "CI tools" --no-saved-exclusions --exclude-domain gaming`
to ignore saved domains and excluded opportunities for one run while
applying the supplied exclusion. Your profile stays intact. The gaming
exclusion also covers repository topics `game`, `games` and `video-games`.
Free text retains the usual uncertainty rules.
