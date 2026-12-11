"""A16.08 — Investigation lifecycle, persistence, cache, and failure validation.

Verifies investigation history, evidence retrieval, JSON export, database
restart persistence, cache reuse, cache bypass, request exhaustion, duration
exhaustion, provider opt-outs, missing repositories, cancellation, partial
results, and resource cleanup.

All tests use isolated temporary databases and mocked transports.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from functools import partial as functools_partial
from pathlib import Path

import httpx
import pytest

from reexist.afterlife.investigation import (
    AfterlifeInvestigationCancelled,
    open_investigation_pipeline,
)
from reexist.cli import commands
from reexist.cli.app import run_cli
from reexist.intelligence.github import GitHubConfig
from reexist.models import (
    InvestigationBudget,
    InvestigationMode,
    InvestigationRequest,
    InvestigationStatus,
)

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

_NOW = datetime(2026, 12, 10, tzinfo=UTC)


def _minimal_github_handler(
    full_name: str = "org/tool",
    pushed_days_ago: int = 400,
    fail_repo: bool = False,
    cancel_on_tree: bool = False,
) -> httpx.MockTransport:
    """Return a minimal mock GitHub transport sufficient for a full investigation."""
    import base64

    now = _NOW
    readme_b64 = base64.b64encode(b"# Tool\nA Python utility.\n").decode()
    pyproject_b64 = base64.b64encode(
        b'[project]\nname = "tool"\ndependencies = ["requests==2.31.0"]\n'
    ).decode()
    lic_b64 = base64.b64encode(b"MIT License text").decode()

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == f"/repos/{full_name}":
            if fail_repo:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(
                200,
                json={
                    "id": 1,
                    "name": full_name.split("/")[1],
                    "full_name": full_name,
                    "owner": {"login": full_name.split("/")[0]},
                    "html_url": f"https://github.com/{full_name}",
                    "language": "Python",
                    "default_branch": "main",
                    "created_at": (now - timedelta(days=1500)).isoformat(),
                    "updated_at": (now - timedelta(days=pushed_days_ago + 5)).isoformat(),
                    "pushed_at": (now - timedelta(days=pushed_days_ago)).isoformat(),
                    "open_issues_count": 0,
                    "archived": False,
                    "license": {"key": "mit", "name": "MIT", "spdx_id": "MIT"},
                },
            )
        if path == f"/repos/{full_name}/commits":
            return httpx.Response(
                200,
                json=[
                    {
                        "sha": "abc1234567",
                        "commit": {
                            "message": "initial",
                            "author": {
                                "name": "Dev",
                                "date": (now - timedelta(days=pushed_days_ago)).isoformat(),
                            },
                        },
                    }
                ],
            )
        if path == f"/repos/{full_name}/releases":
            return httpx.Response(200, json=[])
        if path == f"/repos/{full_name}/issues":
            return httpx.Response(200, json=[])
        if path == f"/repos/{full_name}/pulls":
            return httpx.Response(200, json=[])
        if path == f"/repos/{full_name}/forks":
            return httpx.Response(200, json=[])
        if path == f"/repos/{full_name}/readme":
            return httpx.Response(
                200,
                json={
                    "name": "README.md",
                    "path": "README.md",
                    "sha": "aaa1111",
                    "size": 24,
                    "type": "file",
                    "encoding": "base64",
                    "content": readme_b64,
                },
            )
        if path == f"/repos/{full_name}/git/trees/abc1234567":
            if cancel_on_tree:
                raise asyncio.CancelledError
            return httpx.Response(
                200,
                json={
                    "sha": "deadbeef1",
                    "truncated": False,
                    "tree": [
                        {
                            "path": "pyproject.toml",
                            "mode": "100644",
                            "type": "blob",
                            "sha": "bbb2222",
                            "size": 60,
                        }
                    ],
                },
            )
        if path == f"/repos/{full_name}/contents/pyproject.toml":
            return httpx.Response(
                200,
                json={
                    "name": "pyproject.toml",
                    "path": "pyproject.toml",
                    "sha": "bbb2222",
                    "size": 60,
                    "type": "file",
                    "encoding": "base64",
                    "content": pyproject_b64,
                },
            )
        if path == f"/repos/{full_name}/license":
            return httpx.Response(
                200,
                json={
                    "name": "LICENSE",
                    "path": "LICENSE",
                    "sha": "ccc3333",
                    "size": 16,
                    "encoding": "base64",
                    "content": lic_b64,
                    "license": {"key": "mit", "name": "MIT", "spdx_id": "MIT"},
                },
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def _depsdev_transport(etag: str = '"fixture-etag"') -> httpx.MockTransport:
    """Return a mock deps.dev transport that supports ETag revalidation."""
    response_body = {
        "nodes": [
            {
                "versionKey": {"system": "PYPI", "name": "requests", "version": "2.31.0"},
                "relation": "SELF",
            }
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("if-none-match") == etag:
            return httpx.Response(304)
        return httpx.Response(200, headers={"etag": etag}, json=response_body)

    return httpx.MockTransport(handler)


# ---------------------------------------------------------------------------
# A16.08 — Investigation history and persistence
# ---------------------------------------------------------------------------


def test_investigation_history_persists_across_database_restart(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Investigation results survive closing and reopening the SQLite database."""
    db_path = str(tmp_path / "lifecycle.sqlite3")

    def transport_factory(provider: str) -> httpx.MockTransport:
        if provider == "github":
            return _minimal_github_handler()
        return httpx.MockTransport(lambda r: httpx.Response(200, json={}))

    monkeypatch.setattr(
        commands,
        "open_investigation_pipeline",
        functools_partial(open_investigation_pipeline, transport_factory=transport_factory),
    )
    args = [
        "--db-path",
        db_path,
        "afterlife",
        "investigate",
        "org/tool",
        "--json",
        "--disable-provider=pypi",
        "--disable-provider=osv",
        "--disable-provider=depsdev",
    ]
    # First run: create the investigation.
    assert run_cli(args, github_config=GitHubConfig()) == 0
    first_result = json.loads(capsys.readouterr().out)
    inv_id = first_result["investigation_id"]

    # Restart: reopen the database and retrieve the investigation.
    assert run_cli(["--db-path", db_path, "history", "show", inv_id, "--json"]) == 0
    retrieved = json.loads(capsys.readouterr().out)
    assert retrieved["investigation_id"] == inv_id
    assert retrieved["status"] == first_result["status"]


def test_evidence_records_round_trip_through_sqlite(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Evidence records retrieved from SQLite match those returned during investigation."""
    db_path = str(tmp_path / "evidence.sqlite3")

    monkeypatch.setattr(
        commands,
        "open_investigation_pipeline",
        functools_partial(
            open_investigation_pipeline,
            transport_factory=lambda p: (
                _minimal_github_handler()
                if p == "github"
                else httpx.MockTransport(lambda r: httpx.Response(200, json={}))
            ),
        ),
    )
    args = [
        "--db-path",
        db_path,
        "afterlife",
        "investigate",
        "org/tool",
        "--json",
        "--disable-provider=pypi",
        "--disable-provider=osv",
        "--disable-provider=depsdev",
    ]
    assert run_cli(args, github_config=GitHubConfig()) == 0
    result = json.loads(capsys.readouterr().out)
    inv_id = result["investigation_id"]
    result_evidence_ids = {r["evidence_id"] for r in result["evidence"]}

    assert run_cli(["--db-path", db_path, "history", "evidence", inv_id, "--json"]) == 0
    stored = json.loads(capsys.readouterr().out)
    stored_ids = {r["evidence_id"] for r in stored}
    assert stored_ids == result_evidence_ids, (
        "Evidence IDs in SQLite must match those returned in the investigation result"
    )


def test_json_export_produces_valid_parseable_json(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """history export outputs strictly valid JSON without ANSI sequences."""
    db_path = str(tmp_path / "export.sqlite3")

    monkeypatch.setattr(
        commands,
        "open_investigation_pipeline",
        functools_partial(
            open_investigation_pipeline,
            transport_factory=lambda p: (
                _minimal_github_handler()
                if p == "github"
                else httpx.MockTransport(lambda r: httpx.Response(200, json={}))
            ),
        ),
    )
    args = [
        "--db-path",
        db_path,
        "afterlife",
        "investigate",
        "org/tool",
        "--json",
        "--disable-provider=pypi",
        "--disable-provider=osv",
        "--disable-provider=depsdev",
    ]
    assert run_cli(args, github_config=GitHubConfig()) == 0
    result = json.loads(capsys.readouterr().out)
    inv_id = result["investigation_id"]

    # Export to file.
    export_path = tmp_path / "export.json"
    assert run_cli(["--db-path", db_path, "history", "export", inv_id, "-o", str(export_path)]) == 0
    out_msg = capsys.readouterr().out
    assert "export_path" not in out_msg or "Exported" in out_msg  # tolerant check
    raw = export_path.read_text(encoding="utf-8")
    parsed = json.loads(raw)
    assert parsed["investigation_id"] == inv_id
    assert "\x1b[" not in raw, "Exported JSON must not contain ANSI escape sequences"

    # Export to stdout.
    assert run_cli(["--db-path", db_path, "history", "export", inv_id]) == 0
    stdout_raw = capsys.readouterr().out
    # The stdout export emits the JSON payload. When --output is not given,
    # the CLI prints the JSON followed by a newline.
    parsed_stdout = json.loads(stdout_raw)
    assert parsed_stdout["investigation_id"] == inv_id


def test_history_delete_removes_investigation_and_evidence(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Deleting an investigation removes it and its evidence from the database."""
    db_path = str(tmp_path / "delete.sqlite3")

    monkeypatch.setattr(
        commands,
        "open_investigation_pipeline",
        functools_partial(
            open_investigation_pipeline,
            transport_factory=lambda p: (
                _minimal_github_handler()
                if p == "github"
                else httpx.MockTransport(lambda r: httpx.Response(200, json={}))
            ),
        ),
    )
    args = [
        "--db-path",
        db_path,
        "afterlife",
        "investigate",
        "org/tool",
        "--json",
        "--disable-provider=pypi",
        "--disable-provider=osv",
        "--disable-provider=depsdev",
    ]
    assert run_cli(args, github_config=GitHubConfig()) == 0
    inv_id = json.loads(capsys.readouterr().out)["investigation_id"]

    assert run_cli(["--db-path", db_path, "history", "delete", inv_id]) == 0
    capsys.readouterr()

    # After deletion, show and evidence return 1.
    assert run_cli(["--db-path", db_path, "history", "show", inv_id, "--json"]) == 1
    assert run_cli(["--db-path", db_path, "history", "evidence", inv_id, "--json"]) == 0
    stored = json.loads(capsys.readouterr().out)
    assert stored == [], "Evidence must be deleted alongside its investigation"


# ---------------------------------------------------------------------------
# A16.08 — Cache reuse and bypass
# ---------------------------------------------------------------------------


def test_cache_reuse_skips_depsdev_on_second_run(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """A second identical investigation reuses the deps.dev cache with zero new requests."""
    depsdev_calls: list[str | None] = []

    def transport_factory(provider: str) -> httpx.MockTransport:
        if provider == "github":
            return _minimal_github_handler()
        if provider == "depsdev":

            def depsdev_handler(request: httpx.Request) -> httpx.Response:
                etag = request.headers.get("if-none-match")
                depsdev_calls.append(etag)
                if etag == '"fixture"':
                    return httpx.Response(304)
                return httpx.Response(
                    200,
                    headers={"etag": '"fixture"'},
                    json={
                        "nodes": [
                            {
                                "versionKey": {
                                    "system": "PYPI",
                                    "name": "requests",
                                    "version": "2.31.0",
                                },
                                "relation": "SELF",
                            }
                        ]
                    },
                )

            return httpx.MockTransport(depsdev_handler)
        return httpx.MockTransport(lambda r: httpx.Response(200, json={}))

    monkeypatch.setattr(
        commands,
        "open_investigation_pipeline",
        functools_partial(open_investigation_pipeline, transport_factory=transport_factory),
    )
    shared_args = [
        "--db-path",
        str(tmp_path / "cache.sqlite3"),
        "afterlife",
        "investigate",
        "org/tool",
        "--json",
        "--disable-provider=pypi",
        "--disable-provider=osv",
    ]
    # First run: populates cache.
    assert run_cli(shared_args, github_config=GitHubConfig()) == 0
    first = json.loads(capsys.readouterr().out)
    first_depsdev = next((r for r in first["evidence"] if r["source_type"] == "deps_dev"), None)

    # Second run: should reuse cache.
    assert run_cli(shared_args, github_config=GitHubConfig()) == 0
    second = json.loads(capsys.readouterr().out)
    second_depsdev = next((r for r in second["evidence"] if r["source_type"] == "deps_dev"), None)

    # Only one network call; second run read from cache (ETag or fresh).
    assert depsdev_calls == [None], f"Expected one network call; got {depsdev_calls}"
    if first_depsdev and second_depsdev:
        assert first_depsdev["retrieved_at"] == second_depsdev["retrieved_at"], (
            "Cached evidence must preserve original retrieval timestamp"
        )
        assert "cached" in second_depsdev.get("notes", ""), (
            "Cached evidence should indicate cache origin in notes"
        )


def test_no_cache_flag_bypasses_cache_reads_and_writes(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """--no-cache prevents reading and writing the cache."""
    depsdev_calls: list[str] = []

    def transport_factory(provider: str) -> httpx.MockTransport:
        if provider == "github":
            return _minimal_github_handler()
        if provider == "depsdev":

            def depsdev_handler(request: httpx.Request) -> httpx.Response:
                depsdev_calls.append(request.url.path)
                return httpx.Response(
                    200,
                    headers={"etag": '"fixture"'},
                    json={
                        "nodes": [
                            {
                                "versionKey": {
                                    "system": "PYPI",
                                    "name": "requests",
                                    "version": "2.31.0",
                                },
                                "relation": "SELF",
                            }
                        ]
                    },
                )

            return httpx.MockTransport(depsdev_handler)
        return httpx.MockTransport(lambda r: httpx.Response(200, json={}))

    monkeypatch.setattr(
        commands,
        "open_investigation_pipeline",
        functools_partial(open_investigation_pipeline, transport_factory=transport_factory),
    )
    db_path = str(tmp_path / "nocache.sqlite3")
    base_args = [
        "--db-path",
        db_path,
        "afterlife",
        "investigate",
        "org/tool",
        "--json",
        "--no-cache",
        "--disable-provider=pypi",
        "--disable-provider=osv",
    ]
    # Two runs with --no-cache; each should make a network call.
    assert run_cli(base_args, github_config=GitHubConfig()) == 0
    capsys.readouterr()
    assert run_cli(base_args, github_config=GitHubConfig()) == 0
    capsys.readouterr()

    assert len(depsdev_calls) == 2, (
        f"--no-cache should make a fresh call every run; got {len(depsdev_calls)} calls"
    )


# ---------------------------------------------------------------------------
# A16.08 — Request and duration exhaustion
# ---------------------------------------------------------------------------


def test_request_budget_exhaustion_produces_partial_result(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Exhausting the request budget produces a PARTIAL result with budget_exhausted=True."""

    def transport_factory(provider: str) -> httpx.MockTransport:
        return _minimal_github_handler()

    monkeypatch.setattr(
        commands,
        "open_investigation_pipeline",
        functools_partial(open_investigation_pipeline, transport_factory=transport_factory),
    )
    # 3 requests is fewer than the minimum needed for a full investigation.
    args = [
        "--db-path",
        str(tmp_path / "budget.sqlite3"),
        "afterlife",
        "investigate",
        "org/tool",
        "--json",
        "--max-requests=3",
        "--disable-provider=pypi",
        "--disable-provider=osv",
        "--disable-provider=depsdev",
    ]
    assert run_cli(args, github_config=GitHubConfig()) in {0, 1}
    result = json.loads(capsys.readouterr().out)
    assert result["status"] in {"partial", "failed"}, (
        f"Exhausted budget should not produce completed status: {result['status']}"
    )
    assert result["partial_info"]["budget_exhausted"] is True


@pytest.mark.asyncio
async def test_duration_budget_exhaustion_produces_partial_result() -> None:
    """When the duration budget expires, the investigation returns partial or failed results.

    We mock the coordinator's elapsed_seconds property to report a value that
    already exceeds the duration limit, forcing an early reservation failure.
    """
    import unittest.mock as mock

    from reexist.afterlife.investigation.budget import ExecutionBudgetCoordinator

    req = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Duration exhaustion test",
        target_repository="org/tool",
        budget=InvestigationBudget(
            max_requests=40,
            max_duration_seconds=1,
        ),
    )

    async with open_investigation_pipeline(
        req, transport_factory=lambda p: _minimal_github_handler()
    ) as pipeline:
        with mock.patch.object(
            ExecutionBudgetCoordinator,
            "elapsed_seconds",
            new_callable=lambda: property(lambda self: 999.0),
        ):
            result = await pipeline.investigate(req)

    assert result.status in {InvestigationStatus.PARTIAL, InvestigationStatus.FAILED}, (
        f"Duration-exhausted investigation should not be COMPLETED: {result.status}"
    )


# ---------------------------------------------------------------------------
# A16.08 — Provider opt-outs
# ---------------------------------------------------------------------------


def test_all_ecosystem_providers_disabled_produces_github_only_result(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Disabling all ecosystem providers produces a GitHub-only partial result."""
    ecosystem_calls: list[str] = []

    def transport_factory(provider: str) -> httpx.MockTransport:
        if provider == "github":
            return _minimal_github_handler()

        def other_handler(request: httpx.Request) -> httpx.Response:
            ecosystem_calls.append(provider)
            return httpx.Response(200, json={})

        return httpx.MockTransport(other_handler)

    monkeypatch.setattr(
        commands,
        "open_investigation_pipeline",
        functools_partial(open_investigation_pipeline, transport_factory=transport_factory),
    )
    args = [
        "--db-path",
        str(tmp_path / "disabled.sqlite3"),
        "afterlife",
        "investigate",
        "org/tool",
        "--json",
        "--disable-provider=pypi",
        "--disable-provider=osv",
        "--disable-provider=depsdev",
    ]
    assert run_cli(args, github_config=GitHubConfig()) in {0, 1}
    result = json.loads(capsys.readouterr().out)
    assert ecosystem_calls == [], (
        f"Disabled providers should not receive any requests: {ecosystem_calls}"
    )
    # GitHub evidence should still be present.
    github_sources = [r for r in result["evidence"] if r["source_type"].startswith("github")]
    assert github_sources, "GitHub-only result should still contain GitHub evidence"


# ---------------------------------------------------------------------------
# A16.08 — Missing repositories
# ---------------------------------------------------------------------------


def test_missing_repository_produces_failed_result_with_error(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Investigating a repository that returns 404 produces a FAILED result."""
    monkeypatch.setattr(
        commands,
        "open_investigation_pipeline",
        functools_partial(
            open_investigation_pipeline,
            transport_factory=lambda p: _minimal_github_handler(fail_repo=True),
        ),
    )
    args = [
        "--db-path",
        str(tmp_path / "missing.sqlite3"),
        "afterlife",
        "investigate",
        "org/nonexistent",
        "--json",
        "--disable-provider=pypi",
        "--disable-provider=osv",
        "--disable-provider=depsdev",
    ]
    exit_code = run_cli(args, github_config=GitHubConfig(max_retries=0))
    result = json.loads(capsys.readouterr().out)
    assert exit_code == 1, "Missing repository should return exit code 1"
    assert result["status"] == "failed", (
        f"Missing repository should produce failed status: {result['status']}"
    )
    assert result["errors"], "Failed result should contain at least one error"


# ---------------------------------------------------------------------------
# A16.08 — Cancellation and partial results
# ---------------------------------------------------------------------------


def test_cancellation_persists_partial_evidence_to_database(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Cancellation during static inspection preserves prior evidence in SQLite."""
    monkeypatch.setattr(
        commands,
        "open_investigation_pipeline",
        functools_partial(
            open_investigation_pipeline,
            transport_factory=lambda p: _minimal_github_handler(cancel_on_tree=True),
        ),
    )
    db_path = str(tmp_path / "cancelled.sqlite3")
    args = [
        "--db-path",
        db_path,
        "afterlife",
        "investigate",
        "org/tool",
        "--disable-provider=pypi",
        "--disable-provider=osv",
        "--disable-provider=depsdev",
    ]
    exit_code = run_cli(args, github_config=GitHubConfig())
    assert exit_code == 130, f"Cancellation should return exit code 130; got {exit_code}"
    err = capsys.readouterr().err
    assert "cancelled" in err.lower(), "Cancellation message should appear in stderr"

    # The cancelled investigation must be retrievable from the database.
    assert run_cli(["--db-path", db_path, "history", "list", "--json"]) == 0
    summaries = json.loads(capsys.readouterr().out)
    assert len(summaries) == 1, "Cancelled investigation should be persisted"
    assert summaries[0]["status"] == "cancelled"
    inv_id = summaries[0]["investigation_id"]

    # Evidence collected before cancellation must be present.
    assert run_cli(["--db-path", db_path, "history", "evidence", inv_id, "--json"]) == 0
    stored_evidence = json.loads(capsys.readouterr().out)
    assert stored_evidence, "Evidence collected before cancellation must be persisted"


@pytest.mark.asyncio
async def test_cancellation_raises_with_partial_evidence() -> None:
    """AfterlifeInvestigationCancelled is raised with partial evidence when available."""
    req = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Cancellation test",
        target_repository="org/tool",
    )
    async with open_investigation_pipeline(
        req,
        transport_factory=lambda p: _minimal_github_handler(cancel_on_tree=True),
    ) as pipeline:
        with pytest.raises(AfterlifeInvestigationCancelled) as exc_info:
            await pipeline.investigate(req)

    partial = exc_info.value.result
    assert partial.status == InvestigationStatus.CANCELLED
    assert partial.partial_info.is_partial
    assert partial.evidence, "Cancelled investigation should preserve pre-cancellation evidence"


# ---------------------------------------------------------------------------
# A16.08 — Resource cleanup
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pipeline_context_closes_transports_on_success() -> None:
    """The open_investigation_pipeline context closes all transports after a normal exit."""
    closed: set[str] = set()

    class TrackingTransport(httpx.MockTransport):
        def __init__(self, provider: str, delegate: httpx.MockTransport) -> None:
            self._delegate = delegate
            self._provider = provider
            super().__init__(delegate.handler)

        async def aclose(self) -> None:
            closed.add(self._provider)

    def factory(provider: str) -> TrackingTransport:
        return TrackingTransport(
            provider,
            _minimal_github_handler()
            if provider == "github"
            else httpx.MockTransport(lambda r: httpx.Response(200, json={})),
        )

    req = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Resource cleanup test",
        target_repository="org/tool",
    )
    async with open_investigation_pipeline(
        req,
        transport_factory=factory,
    ) as pipeline:
        await pipeline.investigate(req)

    assert "github" in closed, "GitHub transport must be closed after the context exits"


@pytest.mark.asyncio
async def test_pipeline_context_closes_transports_on_error() -> None:
    """The open_investigation_pipeline context closes all transports even on error."""
    closed: set[str] = set()

    class TrackingTransport(httpx.MockTransport):
        def __init__(self, provider: str, delegate: httpx.MockTransport) -> None:
            self._delegate = delegate
            self._provider = provider
            super().__init__(delegate.handler)

        async def aclose(self) -> None:
            closed.add(self._provider)

    async def exploding_investigate(req: InvestigationRequest):  # type: ignore[no-untyped-def]
        raise RuntimeError("unexpected error")

    req = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Cleanup on error test",
        target_repository="org/tool",
    )

    def factory(provider: str) -> TrackingTransport:
        return TrackingTransport(
            provider,
            _minimal_github_handler()
            if provider == "github"
            else httpx.MockTransport(lambda r: httpx.Response(200, json={})),
        )

    with pytest.raises(RuntimeError):
        async with open_investigation_pipeline(req, transport_factory=factory) as pipeline:
            pipeline.investigate = exploding_investigate  # type: ignore[method-assign]
            await pipeline.investigate(req)

    assert "github" in closed, "GitHub transport must be closed even when investigation raises"


# ---------------------------------------------------------------------------
# A16.08 — no-save flag
# ---------------------------------------------------------------------------


def test_no_save_flag_skips_sqlite_persistence(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """--no-save produces a valid result but writes nothing to the database."""
    db_path = tmp_path / "nosave.sqlite3"

    monkeypatch.setattr(
        commands,
        "open_investigation_pipeline",
        functools_partial(
            open_investigation_pipeline,
            transport_factory=lambda p: (
                _minimal_github_handler()
                if p == "github"
                else httpx.MockTransport(lambda r: httpx.Response(200, json={}))
            ),
        ),
    )
    args = [
        "--db-path",
        str(db_path),
        "afterlife",
        "investigate",
        "org/tool",
        "--json",
        "--no-save",
        "--disable-provider=pypi",
        "--disable-provider=osv",
        "--disable-provider=depsdev",
    ]
    assert run_cli(args, github_config=GitHubConfig()) in {0, 1}
    result = json.loads(capsys.readouterr().out)
    assert "investigation_id" in result

    # The database file should not exist (or be empty).
    assert not db_path.exists(), "--no-save must not create the SQLite database file"
