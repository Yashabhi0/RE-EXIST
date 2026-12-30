"""Regression tests for residual AFTERLIFE H1-H5 reliability defects."""

from __future__ import annotations

import asyncio
import copy
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from tests.integration.test_afterlife_high_severity import _fork, _response
from tests.integration.test_afterlife_high_severity import test_atomic_save as atomic_probe
from tests.integration.test_afterlife_pipeline import _make_gh_transport
from tests.integration.test_afterlife_reliability import _issues, _run
from tests.unit.test_repository_search import problem_result

from reexist.afterlife.archaeology import TechnicalArchaeologyService
from reexist.afterlife.demand import analyze_community_demand, deduplicate_demand_observations
from reexist.agent.cross_lifecycle_research import CrossLifecycleRepositoryResearch
from reexist.agent.orchestrator import AgentOrchestrator
from reexist.agent.repository_search import validated_problem
from reexist.dossiers import assemble_dossier, render_json, render_markdown
from reexist.dossiers.evidence import normalize_evidence
from reexist.dossiers.saved import load_dossier
from reexist.intelligence.github import GitHubClient, GitHubConfig, GitHubPullRequest
from reexist.intelligence.github.models import GitHubTreeEntry
from reexist.memory import InvestigationRepository, SQLiteDatabase
from reexist.models import (
    ConfidenceLevel,
    EvidenceRecord,
    FeasibilityStatus,
    InvestigationBudget,
    InvestigationMode,
    InvestigationRequest,
    InvestigationResult,
    InvestigationStatus,
    UnifiedVerdict,
)
from reexist.runtime import FoundationDetails, InvestigationRuntime
from reexist.scoring import OpportunityScorer


def _recent_iso(days_ago: int = 3) -> str:
    return (datetime.now(UTC) - timedelta(days=days_ago)).isoformat()


async def _run_with_overrides(
    *,
    issues_payload: list[dict[str, Any]] | None = None,
    pulls_payload: list[dict[str, Any]] | None = None,
    tree_payload: dict[str, Any] | None = None,
    preferences: dict[str, Any] | None = None,
):
    base = _make_gh_transport(issues_payload=issues_payload)

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if pulls_payload is not None and path.endswith("/pulls"):
            return httpx.Response(200, json=pulls_payload)
        if tree_payload is not None and "/git/trees/" in path:
            return httpx.Response(200, json=tree_payload)
        return base.handler(request)

    db = SQLiteDatabase(":memory:")
    db.initialize()
    try:
        req = InvestigationRequest(
            mode=InvestigationMode.AFTERLIFE,
            objective="Evaluate CLI recovery",
            target_repository="org/tool",
            preferences=preferences,
            budget=InvestigationBudget(max_requests=30, max_candidates=1),
        )
        runtime = InvestigationRuntime(
            database=db,
            transports=lambda _: httpx.MockTransport(handler),
            disabled_providers=frozenset({"osv", "pypi", "depsdev"}),
        )
        run = await runtime.investigate(req)
        _, result, raw = runtime.repository.get_saved(run.investigation_id)
        details = FoundationDetails.model_validate_json(raw).afterlife.candidate_reports[0]
        dossier = load_dossier(runtime.repository, run.investigation_id)
        assert type(dossier).model_validate_json(render_json(dossier)) == dossier
        return result, details, dossier
    finally:
        db.close()


# ---------------------------------------------------------------------------
# H1: Unknown authors, legacy bot eligibility, and independence unit
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_h1_authorless_issues_do_not_establish_demonstrated_demand() -> None:
    """Two issues without user fields must be preserved as observations but yield no demand."""
    rows = _issues(2)
    for row in rows:
        row.pop("user", None)

    result, report, dossier, _ = await _run(issues_payload=rows)
    assert len(report.demand.observations) == 2
    assert all(not obs.is_independent for obs in report.demand.observations)
    scored = OpportunityScorer().score_opportunity(result)
    assert scored.demand_evidence_score is None
    assert dossier.score_breakdown is not None


@pytest.mark.integration
async def test_h1_one_anonymous_plus_one_human_yields_single_signal() -> None:
    """One anonymous issue + one human issue yields 1 independent signal (60), not 2 (75)."""
    rows = _issues(2)
    rows[0].pop("user", None)

    result, report, _, _ = await _run(issues_payload=rows)
    assert [obs.is_independent for obs in report.demand.observations] == [False, True]
    scored = OpportunityScorer().score_opportunity(result)
    assert scored.demand_evidence_score == 60


@pytest.mark.integration
async def test_h1_legacy_bot_and_stripped_metadata_do_not_regain_demand_points() -> None:
    """Removing author_is_bot or all metadata from serialized GitHub records must not score."""
    rows = _issues(2)
    rows[0]["user"] = {"id": 10, "login": "dependabot[bot]", "type": "Bot"}
    rows[1]["user"] = {"id": 11, "login": "renovate[bot]", "type": "Bot"}

    result, _, _, _ = await _run(issues_payload=rows)
    payload = result.model_dump(mode="json")

    # Case A: legacy bot records with author_is_bot removed from metadata
    legacy_bot_payload = copy.deepcopy(payload)
    for rec in legacy_bot_payload["evidence"]:
        if isinstance(rec.get("metadata"), dict):
            rec["metadata"].pop("author_is_bot", None)
    reloaded_bot = InvestigationResult.model_validate(legacy_bot_payload)
    assert OpportunityScorer().score_opportunity(reloaded_bot).demand_evidence_score is None

    # Case B: legacy GitHub records with metadata removed entirely
    stripped_payload = copy.deepcopy(payload)
    for rec in stripped_payload["evidence"]:
        rec["metadata"] = None
    reloaded_stripped = InvestigationResult.model_validate(stripped_payload)
    assert OpportunityScorer().score_opportunity(reloaded_stripped).demand_evidence_score is None


@pytest.mark.integration
async def test_h1_same_author_across_issue_and_pr_counts_once() -> None:
    """An issue and a PR from the same human author on github.com count as 1 signal (60)."""
    issue_rows = _issues()[:1]
    pr_rows = [
        {
            "id": 9001,
            "number": 51,
            "title": "Still using this in production, fix Python 3.12",
            "body": "Still using this in production.",
            "state": "open",
            "html_url": "https://github.com/org/tool/pull/51",
            "user": issue_rows[0]["user"],
            "draft": False,
            "merged_at": None,
            "created_at": _recent_iso(10),
            "updated_at": _recent_iso(2),
            "closed_at": None,
        }
    ]
    result, details, _ = await _run_with_overrides(issues_payload=issue_rows, pulls_payload=pr_rows)
    assert details is not None and details.demand is not None
    independent_obs = [obs for obs in details.demand.observations if obs.is_independent]
    assert len(independent_obs) == 1
    assert OpportunityScorer().score_opportunity(result).demand_evidence_score == 60


# ---------------------------------------------------------------------------
# H2: Excluded repositories must not re-enter via linked research
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.parametrize(
    "route", ["search", "explicit", "missing", "null", "empty", "wrong", "identity", "renamed"]
)
async def test_h2_excluded_fork_cannot_reenter_through_linked_research(route) -> None:
    """A fork excluded in AFTERLIFE history must not re-enter via linked search."""
    calls = []
    base = _make_gh_transport(full_name="org/tool", pushed_days_ago=900)

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls.append(path)
        if path == "/repos/org/tool/forks":
            return httpx.Response(200, json=[_fork("next", ["gaming"])])
        if path == "/search/repositories":
            return httpx.Response(
                200,
                json={
                    "total_count": 1,
                    "incomplete_results": False,
                    "items": [
                        {
                            "id": 2,
                            "fork": True,
                            "name": "tool",
                            "full_name": "next/tool",
                            "owner": {"login": "next", "id": 2},
                            "html_url": "https://github.com/next/tool",
                            "description": "Detect lockfile drift",
                            "language": "Python",
                            "stargazers_count": 50,
                            "forks_count": 5,
                            "open_issues_count": 1,
                            "archived": False,
                            "pushed_at": _recent_iso(2),
                            "created_at": _recent_iso(400),
                            "updated_at": _recent_iso(2),
                            "default_branch": "main",
                            **(
                                {
                                    "full_name": "renamed/tool",
                                    "owner": {"login": "renamed"},
                                    "html_url": "https://github.com/renamed/tool",
                                    "topics": ["cli"],
                                }
                                if route == "renamed"
                                else {"topics": []}
                                if route == "empty"
                                else {}
                            ),
                        }
                    ],
                },
            )
        if path == "/repos/next/tool":
            return httpx.Response(
                200,
                json={
                    "id": 2,
                    "name": "tool",
                    "full_name": "next/tool",
                    "owner": {"login": "next", "id": 2},
                    "html_url": "https://github.com/next/tool",
                    "description": "Detect lockfile drift",
                    "language": "Python",
                    "stargazers_count": 50,
                    "forks_count": 5,
                    "open_issues_count": 1,
                    "archived": False,
                    "pushed_at": _recent_iso(2),
                    "created_at": _recent_iso(400),
                    "updated_at": _recent_iso(2),
                    "default_branch": "main",
                    **(
                        {"topics": None}
                        if route == "null"
                        else {"html_url": "https://github.com/other/tool", "topics": ["cli"]}
                        if route == "wrong"
                        else {"topics": ["cli"]}
                        if route == "identity"
                        else {}
                    ),
                },
            )
        if path == "/repos/next/tool/readme":
            import base64

            raw = "This tool can detect lockfile drift before CI builds."
            return httpx.Response(
                200,
                json={
                    "name": "README.md",
                    "path": "README.md",
                    "sha": "deadbeef1234",
                    "size": len(raw),
                    "encoding": "base64",
                    "content": base64.b64encode(raw.encode()).decode(),
                    "html_url": "https://github.com/next/tool/blob/main/README.md",
                },
            )
        if path == "/repos/next/tool/commits":
            return httpx.Response(
                200,
                json=[
                    {
                        "sha": "abc12345",
                        "commit": {
                            "message": "Recent commit",
                            "author": {"name": "dev", "date": _recent_iso(2)},
                            "committer": {"name": "dev", "date": _recent_iso(2)},
                        },
                        "html_url": "https://github.com/next/tool/commit/abc12345",
                    }
                ],
            )
        return base.handler(request)

    _, report, _, _ = await _run(
        issues_payload=_issues(2),
        preferences={"excluded_domains": ["gaming"]},
        forks_payload=[_fork("next", ["gaming"])],
    )
    assert "next/tool" in report.history.successors.excluded_repositories

    problem = validated_problem(problem_result())
    assert problem is not None

    async with GitHubClient(GitHubConfig(), http_transport=httpx.MockTransport(handler)) as gh:
        research = CrossLifecycleRepositoryResearch(
            gh,
        )
        req = InvestigationRequest(
            mode=InvestigationMode.EXPLORE,
            objective="Detect lockfile drift",
            preferences={
                "excluded_domains": ["gaming"],
                "excluded_opportunities": ["NEXT/tool"] if route == "identity" else [],
            },
            budget=InvestigationBudget(max_candidates=1, max_requests=8),
        )
        linked = await research.discover(
            req,
            problem,
            successors=() if route in {"search", "renamed", "empty"} else ("next/tool",),
            exclude="org/tool",
            excluded_repositories=report.history.successors.excluded_repositories
            if route in {"search", "explicit", "renamed"}
            else {},
        )

    if route in {"null", "identity", "missing", "wrong", "empty"}:
        assert "next/tool" in linked.discovery.excluded_repositories
    if route == "search":
        assert "/search/repositories" in calls
        saved = InvestigationResult(
            request_id=req.request_id,
            mode="explore",
            status="partial",
            summary="Linked research",
            cross_lifecycle=linked.discovery,
            partial_info={"is_partial": True, "reason": "Control"},
        )
        db = SQLiteDatabase(":memory:")
        db.initialize()
        repo = InvestigationRepository(db)
        repo.save_result(req, saved)
        restored = repo.get_result(saved.investigation_id)
        assert "gaming" in restored.cross_lifecycle.excluded_repositories["next/tool"]
        assert not restored.cross_lifecycle.maintained_alternatives
        db.close()
    assert not any(path.endswith(("/readme", "/commits")) for path in calls)
    assert not any(
        alt.name.casefold() == "next/tool" for alt in linked.discovery.maintained_alternatives
    )


@pytest.mark.integration
async def test_h2_fork_with_mismatched_excluded_url_is_rejected() -> None:
    """A fork claiming an excluded canonical html_url must not retain that excluded URL."""
    bad_fork = _fork("next", ["cli"])
    bad_fork["html_url"] = "https://github.com/blocked/tool"
    result, report, _, _ = await _run(
        issues_payload=_issues(2),
        preferences={"excluded_opportunities": ["blocked/tool"]},
        forks_payload=[bad_fork],
    )
    assert not any("blocked/tool" in str(alt.url or "").casefold() for alt in result.alternatives)
    assert not any(
        "blocked/tool" in str(c.html_url).casefold() for c in report.history.successors.candidates
    )


# ---------------------------------------------------------------------------
# H3: PR repository attribution validation
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.parametrize(
    "bad_urls",
    [
        ["https://github.com/other/repo/pull/1", "https://github.com/other/repo/pull/2"],
        ["https://example.org/pull/1", "https://example.org/pull/2"],
        ["https://github.com/pull/1", "https://github.com/pull/2"],
    ],
)
async def test_h3_mismatched_or_invalid_pr_urls_do_not_count_as_demand(
    bad_urls: list[str],
) -> None:
    """PRs with foreign-repo, non-GitHub, or malformed URLs must not score demand."""
    pr_rows = [
        {
            "id": 700 + i,
            "number": i,
            "title": "Python 3.12 compatibility support",
            "body": "Python 3.12 compatibility fix.",
            "state": "open",
            "html_url": url,
            "user": {"id": 50 + i, "login": f"pruser{i}", "type": "User"},
            "draft": False,
            "merged_at": None,
            "created_at": _recent_iso(10),
            "updated_at": _recent_iso(2),
            "closed_at": None,
        }
        for i, url in enumerate(bad_urls, start=1)
    ]
    result, details, dossier = await _run_with_overrides(issues_payload=[], pulls_payload=pr_rows)
    assert details is not None and details.demand is not None
    assert not any(obs.is_independent for obs in details.demand.observations)
    assert OpportunityScorer().score_opportunity(result).demand_evidence_score is None
    assert not any(ev.source_type.value == "github_pr" for ev in result.evidence)
    assert dossier.evidence_issues == []


@pytest.mark.unit
def test_h3_duplicate_pr_ids_with_conflicting_urls_quarantined() -> None:
    """Duplicate PR IDs with conflicting URLs must not count as two independent signals."""
    prs = [
        GitHubPullRequest.model_validate(
            {
                "id": 1,
                "number": 1,
                "title": "Python 3.12 compatibility",
                "body": "Python 3.12 compatibility",
                "state": "open",
                "html_url": "https://github.com/org/tool/pull/1",
                "user": {"id": 10, "login": "alice", "type": "User"},
                "created_at": _recent_iso(5),
                "updated_at": _recent_iso(2),
            }
        ),
        GitHubPullRequest.model_validate(
            {
                "id": 1,
                "number": 2,
                "title": "Still using in production",
                "body": "Still using in production",
                "state": "open",
                "html_url": "https://github.com/org/tool/pull/2",
                "user": {"id": 11, "login": "bob", "type": "User"},
                "created_at": _recent_iso(5),
                "updated_at": _recent_iso(2),
            }
        ),
    ]
    obs = analyze_community_demand(
        repository="org/tool", investigation_id="inv-dup", pull_requests=prs
    )
    deduped = deduplicate_demand_observations(obs)
    assert len([item for item in deduped if item.is_independent]) == 1


@pytest.mark.unit
def test_h3_dossier_flags_mismatched_pr_url_attribution() -> None:
    """Dossier generator must flag a PR EvidenceRecord whose URL belongs to another repo."""
    now = datetime.now(UTC)
    ev = EvidenceRecord(
        evidence_id="gh-pr-99",
        investigation_id="inv-dos",
        source_url="https://github.com/other/repo/pull/99",
        source_type="github_pr",
        claim="PR #99 (open): Python 3.12 compatibility",
        extract="Python 3.12 compatibility",
        notes="repository=org/tool; resource_id=#99",
        retrieved_at=now,
        published_at=now,
    )
    res = InvestigationResult(
        investigation_id="inv-dos",
        request_id="req-dos",
        mode=InvestigationMode.AFTERLIFE,
        status=InvestigationStatus.COMPLETED,
        summary="Test",
        verdict=UnifiedVerdict.INVESTIGATE,
        confidence=ConfidenceLevel.LOW,
        evidence=[ev],
        started_at=now,
        completed_at=now,
    )
    dossier = assemble_dossier(res)
    assert any(issue.reason == "source_mismatch" for issue in dossier.evidence_issues)


# ---------------------------------------------------------------------------
# H4: Unsupported Git tree entry types must not confirm source absence
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_h4_unsupported_tree_entry_type_is_partial_not_infeasible() -> None:
    """A tree entry with unsupported type='file' must yield incomplete/unknown, not PASS."""
    base = _make_gh_transport(full_name="org/tool", pushed_days_ago=400)

    def handler(request: httpx.Request) -> httpx.Response:
        if "/git/trees/" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "sha": "deadbeef",
                    "truncated": False,
                    "tree": [
                        {
                            "path": "x.py",
                            "mode": "100644",
                            "type": "file",
                            "sha": "abcdef1",
                        }
                    ],
                },
            )
        return base.handler(request)

    async with GitHubClient(GitHubConfig(), http_transport=httpx.MockTransport(handler)) as gh:
        arch = await TechnicalArchaeologyService(gh).inspect(
            "org/tool", investigation_id="inv-h4", ref="main"
        )
    assert arch.inspection_complete is False
    assert arch.partial_info.is_partial is True

    result, _, _ = await _run_with_overrides(
        issues_payload=_issues(2),
        tree_payload={
            "sha": "deadbeef",
            "truncated": False,
            "tree": [{"path": "x.py", "mode": "100644", "type": "file", "sha": "abcdef1"}],
        },
    )
    assert result.feasibility is not None
    assert result.feasibility.status == FeasibilityStatus.UNKNOWN
    assert result.verdict != UnifiedVerdict.PASS


# ---------------------------------------------------------------------------
# H5: Nested SQLite transaction integrity & close protection
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_h5_nested_save_result_rolls_back_with_outer_transaction(tmp_path: Path) -> None:
    """An inner save_result() inside an outer transaction must roll back on outer failure."""
    db = SQLiteDatabase(tmp_path / "nested.sqlite3")
    db.initialize()
    repo = InvestigationRepository(db)
    now = datetime.now(UTC)
    req = InvestigationRequest(
        request_id="req-h5-1",
        mode=InvestigationMode.AFTERLIFE,
        objective="Nested rollback",
        target_repository="org/tool",
    )
    res = InvestigationResult(
        investigation_id="inv-h5-1",
        request_id=req.request_id,
        mode=InvestigationMode.AFTERLIFE,
        status=InvestigationStatus.COMPLETED,
        summary="Nested test",
        verdict=UnifiedVerdict.INVESTIGATE,
        confidence=ConfidenceLevel.LOW,
        started_at=now,
        completed_at=now,
    )

    with pytest.raises(KeyboardInterrupt), db.transaction():
        repo.save_result(req, res)
        raise KeyboardInterrupt("outer abort")

    assert repo.get_result("inv-h5-1") is None
    assert db.connect().in_transaction is False
    db.close()


@pytest.mark.unit
def test_h5_inner_rollback_does_not_destroy_outer_writes(tmp_path: Path) -> None:
    """Caught cancellation inside a nested transaction must not undo outer writes."""
    db = SQLiteDatabase(tmp_path / "savepoint.sqlite3")
    db.initialize()
    repo = InvestigationRepository(db)
    req = InvestigationRequest(
        request_id="req-h5-2",
        mode=InvestigationMode.AFTERLIFE,
        objective="Outer survives inner cancel",
        target_repository="org/tool",
    )

    with db.transaction():
        inv_id = repo.create_pending(req, investigation_id="inv-h5-2")
        try:
            with db.transaction() as inner_conn:
                inner_conn.execute(
                    "INSERT INTO feedback (feedback_id, investigation_id, rating, comment, "
                    "created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    ("fb-1", inv_id, 5, "Inner write", datetime.now(UTC).isoformat()),
                )
                raise asyncio.CancelledError()
        except asyncio.CancelledError:
            pass

    assert repo.get_result(inv_id) is None  # pending record exists in investigations table
    rows = (
        db.connect()
        .execute(
            "SELECT investigation_id FROM investigations WHERE investigation_id = ?", (inv_id,)
        )
        .fetchall()
    )
    fb_rows = (
        db.connect()
        .execute("SELECT feedback_id FROM feedback WHERE feedback_id = 'fb-1'")
        .fetchall()
    )
    assert len(rows) == 1
    assert len(fb_rows) == 0
    db.close()


@pytest.mark.unit
def test_h5_close_during_active_transaction_and_cleanup_error_preserve_primary(
    tmp_path: Path,
) -> None:
    """Closing during an active transaction is blocked and never masks KeyboardInterrupt."""
    db = SQLiteDatabase(tmp_path / "close_guard.sqlite3")
    db.initialize()

    with pytest.raises(KeyboardInterrupt), db.transaction() as conn:
        with pytest.raises(RuntimeError, match="active transaction"):
            db.close()
        # Force-close raw connection to simulate external failure during rollback cleanup
        conn.close()
        raise KeyboardInterrupt("must not be masked")

    db.close()


def _rescore(result):
    restored = InvestigationResult.model_validate_json(result.model_dump_json())
    bl = InvestigationResult(
        request_id=result.request_id,
        mode="beforelife",
        status="partial",
        summary="Control",
        partial_info={"is_partial": True, "reason": "Control"},
    )
    merged = AgentOrchestrator()._merge_results(
        InvestigationRequest(mode="explore", objective="Review CLI"), bl, restored
    )
    return OpportunityScorer().score_opportunity(merged).demand_evidence_score


@pytest.mark.parametrize(
    "author,expected", [("missing", None), ("typed", None), ("human", 75), ("mixed", 60)]
)
async def test_h1_explore_legacy(author, expected):
    rows = _issues()
    for i, row in enumerate(rows):
        if author == "missing":
            row.pop("user")
        elif author == "typed" or (author == "mixed" and i):
            row["user"]["type"] = "Bot"
    result, _, _, _ = await _run(issues_payload=rows)
    data = result.model_dump(mode="json")
    if author == "typed":
        for record in data["evidence"]:
            if record.get("metadata"):
                record["metadata"].pop("author_is_bot", None)
    assert _rescore(InvestigationResult.model_validate(data)) == expected


def _pulls():
    rows = _issues()
    for row in rows:
        row["html_url"] = row["html_url"].replace("org/tool/issues", "Org/TOOL/pull")
    return rows


@pytest.mark.parametrize("suffix", ["pull/9", "pull//2", "issues/2", "pull/02", "pull/2/files"])
async def test_h3_mixed(suffix):
    rows = _pulls()
    rows[1]["html_url"] = "https://github.com/org/tool/" + suffix
    result, report, dossier = await _run_with_overrides(issues_payload=[], pulls_payload=rows)
    assert _rescore(result) == 60
    assert any("Rejected PR" in note for note in report.demand.unknowns)
    for text in (render_json(dossier), render_markdown(dossier)):
        assert "gh-pr-1" in text and "gh-pr-2" not in text


async def test_h3_saved_tampering():
    result, _, dossier = await _run_with_overrides(issues_payload=[], pulls_payload=_pulls())
    assert _rescore(result) == 75
    for collection in (result.evidence, dossier.evidence):
        for ev in collection:
            if ev.source_type == "github_pr":
                ev.source_url = ev.metadata.source_url = type(ev.source_url)(
                    "https://github.com/org/tool/pull/88"
                )
    normalize_evidence(dossier)
    assert not any(ev.source_type == "github_pr" for ev in dossier.evidence)
    assert _rescore(result) is None


@pytest.mark.parametrize("checkpoint,score", [("/license", 75), ("/git/trees/", None)])
async def test_h3_h4_cancel(monkeypatch, checkpoint, score):
    _response(monkeypatch, "/pulls", _pulls())
    r, _, _, _ = await _run(issues_payload=[], cancel_at=checkpoint)
    assert r.status == "cancelled"
    assert _rescore(r) == score


@pytest.mark.parametrize(
    "kind,mode,valid",
    [
        ("blob", "100644", True),
        ("tree", "040000", True),
        ("commit", "160000", True),
        ("", "100644", False),
        ("blob", "123456", False),
        ("commit", "100644", False),
        ("tree", "100644", False),
        ("file", "100644", False),
    ],
)
def test_h4_modes(kind, mode, valid):
    data = dict(path="x.py", type=kind, mode=mode, sha="abcdef1")
    if valid:
        GitHubTreeEntry(**data)
    else:
        with pytest.raises(ValueError):
            GitHubTreeEntry(**data)


@pytest.mark.parametrize("error", [KeyboardInterrupt, asyncio.CancelledError, OSError])
@pytest.mark.parametrize("written", [0, 1, 4])
@pytest.mark.parametrize("update", [False, True])
async def test_h5_standalone_and_nested(error, written, update, monkeypatch):
    await atomic_probe(error, update, written)
    result, _, _, _ = await _run(issues_payload=_issues())
    db = SQLiteDatabase(":memory:")
    db.initialize()
    repo = InvestigationRepository(db)
    req = InvestigationRequest(
        request_id=result.request_id, mode="afterlife", objective="Review CLI"
    )
    key = result.investigation_id
    old = result.model_copy(update={"summary": "original", "evidence": result.evidence[:1]})
    if update:
        repo.save_result(req, old)
    with pytest.raises(KeyboardInterrupt), db.transaction():
        repo.save_result(req, result)
        raise KeyboardInterrupt
    assert repo.get_result(key) == (old if update else None)
    primary = error()
    save = repo._evidence._upsert_in_conn

    def fail(conn, inv, records):
        save(conn, inv, records[:written])
        raise primary

    with db.transaction() as conn:
        conn.execute("INSERT INTO developer_profile VALUES(1,'before')")
        with monkeypatch.context() as m, pytest.raises(error) as caught:
            m.setattr(repo._evidence, "_upsert_in_conn", fail)
            repo.save_result(req, result)
        assert caught.value is primary
        assert conn.execute("UPDATE developer_profile SET profile_json='after'").rowcount == 1
    assert not conn.in_transaction
    assert repo.get_result(key) == (old if update else None)
    assert repo._evidence.list_by_investigation(key) == (old.evidence if update else [])
    repo.save_result(req, result)
    assert repo.get_result(key) == result
    db.close()


def test_h5_cleanup_failure():
    class Broken(sqlite3.Connection):
        def rollback(self):
            raise OSError("rollback failed")

    db = SQLiteDatabase(":memory:")
    db.initialize()
    db.close()
    db._conn = sqlite3.connect(":memory:", factory=Broken)
    error = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt) as caught, db.transaction():
        raise error
    assert caught.value is error
    assert not db.connect().in_transaction
    db.close()


@pytest.mark.parametrize("url", [None, "ftp://github.com/org/tool/pull/2", "bad url"])
async def test_h3_invalid_scheme_or_missing_url(url):
    rows = _pulls()
    rows[1]["html_url"] = url
    result, report, _ = await _run_with_overrides(issues_payload=[], pulls_payload=rows)
    assert report.demand.independent_signal_count == 1
    assert _rescore(result) == 60
    assert any("Rejected PR" in note for note in result.unknowns)


async def test_h3_false_provenance():
    result, _, dossier = await _run_with_overrides(issues_payload=[], pulls_payload=_pulls())
    for collection in (result.evidence, dossier.evidence):
        for ev in collection:
            if ev.source_type == "github_pr":
                ev.metadata.community_or_repo = "other/repo"
                ev.notes = ev.notes.replace("org/tool", "other/repo")
                ev.source_url = ev.metadata.source_url = type(ev.source_url)(
                    str(ev.source_url).replace("Org/TOOL", "other/repo")
                )
    normalize_evidence(dossier)
    assert any(issue.reason == "source_mismatch" for issue in dossier.evidence_issues)
    assert _rescore(result) is None
    assert any(
        issue.reason == "source_mismatch" for issue in assemble_dossier(result).evidence_issues
    )
    assert not any(e.source_type == "github_pr" for e in assemble_dossier(result).evidence)
