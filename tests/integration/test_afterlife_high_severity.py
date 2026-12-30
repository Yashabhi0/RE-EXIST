"""Offline regression probes for evidence eligibility, coverage and atomic saves."""

import asyncio
from datetime import datetime
from unittest.mock import patch

import httpx
import pytest
from tests.integration import test_afterlife_reliability as fixture

from reexist.afterlife.demand.service import SurvivingDemandService
from reexist.agent.orchestrator import AgentOrchestrator
from reexist.dossiers import render_json, render_markdown
from reexist.dossiers.evidence import normalize_evidence
from reexist.memory import InvestigationRepository, SQLiteDatabase
from reexist.models import InvestigationRequest, InvestigationResult
from reexist.scoring.rubric import OpportunityScorer

_date, _issues, _run = fixture._date, fixture._issues, fixture._run


def _response(monkeypatch, endpoint, payload):
    original = fixture._make_gh_transport

    def factory(**kwargs):
        transport = original(**kwargs)

        def mock(request):
            if endpoint in request.url.path:
                return httpx.Response(200, json=payload)
            return transport.handler(request)

        return httpx.MockTransport(mock)

    monkeypatch.setattr(fixture, "_make_gh_transport", factory)


@pytest.mark.parametrize("stage", [None, "demand", "/license"])
@pytest.mark.parametrize(
    ("case", "count", "score"),
    [("bots", 0, None), ("same", 1, 60), ("mixed", 1, 60), ("humans", 2, 75), ("typed_bot", 1, 60)],
)
async def test_author_eligibility(monkeypatch, stage, case, count, score):
    rows = _issues()
    rows[1]["title"] = "Compatibility on Windows"
    if case in {"mixed", "bots"}:
        rows[0]["user"]["login"] = "dependabot[bot]"
    if case == "typed_bot":
        rows[0]["user"]["type"] = "Bot"
    if case in {"bots", "same"}:
        rows[1]["user"] = rows[0]["user"]
    if stage == "demand":

        async def interrupt(*args, **kwargs):
            raise asyncio.CancelledError

        monkeypatch.setattr(SurvivingDemandService, "assess", interrupt)
    result, report, dossier, _ = await _run(issues_payload=rows, cancel_at=stage)
    assert result.score_breakdown.demand_evidence_score == score
    if stage:
        assert result.status == "cancelled"
        assert result.verdict == "investigate"
    else:
        assert report.demand.independent_signal_count == count
        if not count:
            assert result.verdict == "investigate"
    restored = InvestigationResult.model_validate_json(result.model_dump_json())
    assert OpportunityScorer().score_opportunity(restored).demand_evidence_score == score
    for row in rows:
        record = next(e for e in dossier.evidence if str(e.source_url) == row["html_url"])
        assert record.metadata.author_handle == row["user"]["login"]
    if not stage:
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
        assert OpportunityScorer().score_opportunity(merged).demand_evidence_score == score


async def test_partial_keyword_demand_is_independent_of_profile():
    rows = fixture._workarounds(5, False)
    for row in rows:
        row.update(state="open", closed_at=None)
    rows[0]["user"]["login"] = "dependabot[bot]"
    controls = []
    for preferences in (None, {"languages": ["Python"]}, {"languages": ["Rust"]}):
        result, report, _, _ = await _run(
            issues_payload=rows, truncated=True, preferences=preferences
        )
        assert result.status == "partial"
        assert report.demand.status == "unknown"
        assert result.score_breakdown.demand_evidence_score == 60
        controls.append(
            (
                result.confidence,
                result.opportunity_score,
                result.feasibility.status,
                [(e.evidence_id, e.reliability) for e in result.evidence],
            )
        )
    assert controls[0] == controls[1] == controls[2]


def _fork(name, topics=None):
    slug = f"{name}/tool"
    data = dict(
        id=2 if name == "next" else 3,
        full_name=slug,
        owner={"login": name},
        html_url=f"https://github.com/{slug}",
        created_at=_date(700),
        updated_at=_date(4),
        pushed_at=_date(3),
        default_branch="main",
    )
    if topics is not None:
        data["topics"] = topics
    return data


@pytest.mark.parametrize(
    ("topics", "by_name"), [(["gaming"], False), (["cli", "games"], False), (["cli"], True)]
)
async def test_fork_excluded_before_recovery(topics, by_name):
    preferences = (
        {"excluded_opportunities": ["NEXT/tool"]} if by_name else {"excluded_domains": ["gaming"]}
    )
    control, _, _, _ = await _run(issues_payload=_issues(), preferences=preferences)
    result, report, dossier, _ = await _run(
        issues_payload=_issues(), preferences=preferences, forks_payload=[_fork("next", topics)]
    )
    assert not result.alternatives
    assert not report.history.successors.candidates
    assert not report.history.successors.has_maintained_fork
    assert (result.verdict, result.opportunity_score) == (
        control.verdict,
        control.opportunity_score,
    )
    assert "next/tool" not in render_markdown(dossier)


async def test_excluded_fork_cannot_reenter_as_readme_successor():
    result, report, _, calls = await _run(
        readme_text="Project moved to next/tool",
        forks_payload=[_fork("next", ["gaming"])],
        preferences={"excluded_domains": ["gaming"]},
    )
    assert "/repos/next/tool" not in calls
    assert not report.history.successors.candidates
    assert not result.alternatives


@pytest.mark.parametrize("topics", [None, [], ["cli"]])
async def test_fork_push_is_not_verified_maintenance(topics):
    r, a, _, _ = await _run(
        issues_payload=_issues(),
        preferences={"excluded_domains": ["gaming"]},
        forks_payload=[_fork("next", topics), _fork("other", ["gaming"])],
    )
    assert not a.history.successors.has_maintained_fork
    (candidate,) = a.history.successors.candidates
    assert candidate.full_name == "next/tool"
    assert candidate.maintenance_status == "unknown"
    assert r.verdict == "modernize"
    if topics:
        assert candidate.topics == topics
        assert [(alt.name, alt.maintenance_status) for alt in r.alternatives] == [
            ("next/tool", "unknown")
        ]
    else:
        assert candidate.classification == "unverified_relationship"
        assert not r.alternatives


@pytest.mark.parametrize(
    ("case", "count", "records"),
    [
        ("independent", 2, 2),
        ("same", 1, 2),
        ("duplicate", 1, 1),
        ("closed", 0, 2),
        ("merged", 0, 2),
        ("anonymous", 0, 0),
        ("undated", 0, 0),
        ("bot", 0, 0),
    ],
)
async def test_pr_citations(monkeypatch, case, count, records):
    rows = _issues()
    rows[1]["title"] = "Compatibility on Windows"
    for row in rows:
        row["html_url"] = row["html_url"].replace("/issues/", "/pull/")
        if case == "closed":
            row.update(state="closed", closed_at=_date(4))
        if case == "merged":
            row.update(merged_at=_date(4))
        if case == "anonymous":
            row.pop("user")
        if case == "undated":
            row.pop("updated_at")
        if case == "bot":
            row["user"]["login"] = "dependabot[bot]"
    if case == "same":
        rows[1]["user"] = rows[0]["user"]
    if case == "duplicate":
        rows[1] = rows[0]
    _response(monkeypatch, "/pulls", rows)
    result, report, dossier, _ = await _run(issues_payload=[])
    assert report.demand.independent_signal_count == count
    assert len(report.demand.evidence) == records
    assert result.score_breakdown.demand_evidence_score == {0: None, 1: 60, 2: 75}[count]
    assert not dossier.evidence_issues
    if case == "undated":
        assert result.status == "partial"
    for record in report.demand.evidence:
        row = next(row for row in rows if row["html_url"] == str(record.source_url))
        assert record.metadata.author_handle == row["user"]["login"]
        assert record.published_at == datetime.fromisoformat(row["created_at"])
        assert record.source_type == "github_pr"
        assert record in result.evidence
        for text in (render_markdown(dossier), render_json(dossier)):
            assert row["html_url"] in text and record.evidence_id in text
        if not count:
            assert record.evidence_id in result.historical_demand_ids
    if count == 2:
        assert report.demand.status == "demonstrated"
        key = report.demand.evidence[0].evidence_id
        dossier.evidence = [e for e in dossier.evidence if e.evidence_id != key]
        normalize_evidence(dossier)
        assert any(
            i.evidence_id == key and i.reason == "missing" and "recovery" in i.location
            for i in dossier.evidence_issues
        )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"tree": None},
        {"tree": "bad"},
        {"tree": [{}, {}, {}], "truncated": False},
        {"tree": []},
        {"tree": [], "truncated": False},
        {"tree": [], "truncated": True},
    ],
)
async def test_tree_coverage(monkeypatch, payload):
    _response(monkeypatch, "/git/trees/", dict(payload, sha="deadbeef"))
    r, a, _, _ = await _run(issues_payload=_issues())
    complete = payload == {"tree": [], "truncated": False}
    assert a.archaeology.inspection_complete == complete
    assert any(b.category == "missing_critical_source" for b in a.recovery.blockers) == complete
    assert a.recovery.feasibility_status == ("infeasible" if complete else "unknown")
    assert r.status == ("completed" if complete else "partial")
    assert r.verdict == ("pass" if complete else "investigate")
    assert r.score_breakdown.technical_feasibility_score == (15 if complete else None)
    assert r.confidence == "moderate"
    assert r.opportunity_score == (56 if complete else 59)
    if not complete:
        assert r.score_breakdown.effort_feasibility_score is None
        assert [o.strategy for o in a.recovery.strategy_options if o.recommended] == ["investigate"]
        assert not any(b.is_hard_blocker for b in a.recovery.blockers)


@pytest.mark.parametrize("interrupt", [KeyboardInterrupt, asyncio.CancelledError, OSError])
@pytest.mark.parametrize("update", [False, True])
@pytest.mark.parametrize("written", [0, 2])
async def test_atomic_save(interrupt, update, written):
    result, _, _, _ = await _run(issues_payload=_issues())
    assert len(result.evidence) == 8
    request = InvestigationRequest(
        request_id=result.request_id, mode="afterlife", objective="Review CLI"
    )
    db = SQLiteDatabase(":memory:")
    db.initialize()
    repo = InvestigationRepository(db)
    key = result.investigation_id
    original = result.model_copy(update={"summary": "Original", "evidence": result.evidence[:1]})
    try:
        if update:
            repo.save_result(request, original, details_json="{}")
        error = interrupt()
        save = repo._evidence._upsert_in_conn

        def fail(conn, inv, records):
            save(conn, inv, records[:written])
            raise error

        with (
            patch.object(repo._evidence, "_upsert_in_conn", fail),
            pytest.raises(interrupt) as caught,
        ):
            repo.save_result(request, result, details_json='{"attempt":true}')
        assert caught.value is error
        was_open = db.connect().in_transaction
        with db.transaction() as conn:
            conn.execute("SELECT 1")
        assert repo.get_result(key) == (original if update else None)
        assert repo._evidence.list_by_investigation(key) == (original.evidence if update else [])
        assert repo.get_details_json(key) == ("{}" if update else None)
        assert not was_open
        repo.save_result(request, result)
        assert repo.get_result(key) == result
        assert {e.evidence_id: e for e in repo._evidence.list_by_investigation(key)} == {
            e.evidence_id: e for e in result.evidence
        }
    finally:
        db.close()
