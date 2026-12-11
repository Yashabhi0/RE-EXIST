# AFTERLIFE A16.09 GitHub Discussions verification status

Verified on 2026-12-10 (UTC).

## Result

Live GitHub Discussions verification is **BLOCKED** in this environment.

- `GITHUB_TOKEN` is not set and no `.env` credential file is present.
- Discussions use the GitHub GraphQL API, which requires authentication. The
  client deliberately refuses to issue a request when the token is absent, the
  configured API origin is not `https://api.github.com/`, or the capability is
  disabled.
- Anonymous REST credentials cannot be substituted for GraphQL Discussions
  access. No token was invented, read from an untrusted location, or written to
  the repository.

The client returns `availability="unavailable"` and
`GRAPHQL_CREDENTIALS_OR_ORIGIN` without making a network call in this state.

## Retained deterministic coverage

`tests/unit/test_github_discussions.py` exercises the full mocked wire contract:

- fixed read-only GraphQL documents (no mutations);
- pagination and bounded cursors, including rejecting an injected cursor as a
  query fragment;
- repository and discussion-comment queries;
- shared request-budget consumption and exhaustion;
- refusal when the token is absent, the capability is disabled, or the origin is
  not the public GitHub API;
- 401/403/429 responses and redirect rejection without credential leakage;
- rate-limit parsing and incomplete-node reporting.

Evidence-field assertions for GitHub records are covered by the mocked provider
and evidence-integrity suites. No live claim is made.

## Re-run procedure

With a read-only fine-grained token that has repository contents/discussions
read access:

```powershell
$env:GITHUB_TOKEN = "<read-only-token>"
$env:REEXIST_RUN_LIVE_GITHUB_TESTS = "1"
uv run pytest tests/unit/test_github_discussions.py -q
uv run pytest tests/integration/test_github_client_integration.py -q
```

A live run should confirm discussion titles, URLs, comments and rate-limit
metadata for a repository with Discussions enabled. Until then, the AFTERLIFE
demand pipeline must be treated as having no live discussion signal.
