"""Offline regressions for AFTERLIFE recommendation reliability."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from tests.integration.test_afterlife_pipeline import _make_gh_transport

from reexist.afterlife.recovery import compare_recovery_strategies
from reexist.dossiers import OpportunityDossier, render_json, render_markdown
from reexist.dossiers.saved import load_dossier
from reexist.memory import SQLiteDatabase
from reexist.models import InvestigationRequest
from reexist.runtime import FoundationDetails, InvestigationRuntime


def _date(days):
    return (datetime.now(UTC) - timedelta(days=days)).isoformat()


def _issues(days=5, state="open"):
    return [
        dict(
            id=i,
            number=i,
            title=title,
            state=state,
            html_url=f"https://github.com/org/tool/issues/{i}",
            user={"id": i, "login": f"user{i}"},
            created_at=_date(days + 1),
            updated_at=_date(days),
            closed_at=_date(days) if state == "closed" else None,
        )
        for i, title in enumerate(
            ["Python 3.12 compatibility needed", "Still using this in production"], 1
        )
    ]


async def _run(*, truncated=False, successor=None, missing_releases=False, budget=30, **kwargs):
    github = _make_gh_transport(**kwargs)
    calls = []

    def mock(request):
        path = request.url.path
        calls.append(path)
        if request.url.host != "api.github.com":
            raise AssertionError(request.url)
        assert request.method == "GET"
        if missing_releases and path.endswith("/releases"):
            return httpx.Response(403)
        if path.startswith("/repos/next/"):
            if successor is None:
                return httpx.Response(404)
            response = successor.handler(request)
            if path == "/repos/next/tool.v2":
                return httpx.Response(200, json=dict(response.json(), id=2))
            return response
        response = github.handler(request)
        if truncated and "/git/trees/" in path:
            return httpx.Response(200, json=dict(response.json(), truncated=True))
        return response

    db = SQLiteDatabase(":memory:")
    db.initialize()
    try:
        runtime = InvestigationRuntime(
            database=db,
            transports=lambda _: httpx.MockTransport(mock),
            disabled_providers=frozenset({"osv", "pypi", "depsdev"}),
        )
        result = await runtime.investigate(
            InvestigationRequest(
                mode="afterlife",
                objective="Evaluate CLI recovery",
                target_repository="org/tool",
                budget={"max_requests": budget, "max_candidates": 1},
            )
        )
        assert len(calls) <= budget
        saved = runtime.repository.get_saved(result.investigation_id)
        report = FoundationDetails.model_validate_json(saved[2]).afterlife.candidate_reports[0]
        dossier = load_dossier(runtime.repository, result.investigation_id)
        assert OpportunityDossier.model_validate_json(render_json(dossier)) == dossier
        return result, report, dossier, calls
    finally:
        db.close()


async def test_incomplete_inspection_cannot_improve_recovery():
    complete, full, _, _ = await _run(issues_payload=_issues())
    partial, report, dossier, _ = await _run(issues_payload=_issues(), truncated=True)
    assert complete.verdict == "modernize"
    assert partial.opportunity_score <= complete.opportunity_score
    assert partial.status == "partial"
    assert partial.verdict == "investigate"
    assert report.recovery.feasibility_status == "unknown"
    assert report.recovery.estimated_effort_range is None
    assert not report.recovery.modernization_tasks
    assert "truncated" in render_markdown(dossier)
    assert [o.strategy for o in report.recovery.strategy_options if o.recommended] == [
        "investigate"
    ]
    # A separate complete, no-work strategy remains possible.
    options = compare_recovery_strategies(dormancy=full.dormancy, demand=full.demand, roadmap=[])
    assert [o.strategy for o in options if o.recommended] == ["revive"]


@pytest.mark.parametrize("count", [0, 1, 2])
async def test_releases_survive_classification_and_exports(count):
    releases = [
        dict(
            id=i,
            tag_name=f"v{i}.0",
            created_at=_date(510 + i),
            published_at=_date(505) if i == 1 else None,
            html_url=f"https://github.com/org/tool/releases/tag/v{i}.0",
        )
        for i in range(1, count + 1)
    ]
    result, report, dossier, calls = await _run(releases_payload=releases)
    assert calls.count("/repos/org/tool/releases") == 1
    assert report.dormancy.signals.total_releases == count
    assert report.dormancy.status == ("stable_complete" if count == 2 else "potentially_dormant")
    assert report.dormancy.signals.days_since_last_release == (505 if count else None)
    assert not dossier.evidence_issues
    for rel in releases:
        (record,) = [e for e in result.evidence if str(e.source_url) == rel["html_url"]]
        assert record.published_at == (
            datetime.fromisoformat(rel["published_at"]) if rel["published_at"] else None
        )
        for output in (render_json(dossier), render_markdown(dossier)):
            assert rel["html_url"] in output
            assert record.evidence_id in output
            assert rel["tag_name"] in output


@pytest.mark.parametrize(
    ("reference", "age", "expected"),
    [
        ("https://github.com/next/tool.v2.", None, "unknown"),
        ("next/tool.v2", 500, "unknown"),
        ("https://github.com/next/tool.v2/?tab=readme#install", 5, "active"),
        ("next/tool.v2", -10, "unknown"),
        ("[new](https://github.com/next/tool.v2)", 5, "active"),
    ],
)
async def test_successor_requires_verified_activity(reference, age, expected):
    successor = _make_gh_transport(full_name="next/tool.v2", pushed_days_ago=age) if age else None
    result, report, dossier, calls = await _run(
        readme_text=f"Project moved to {reference}", successor=successor
    )
    (alt,) = result.alternatives
    assert alt.name == "next/tool.v2"
    assert str(alt.url) == "https://github.com/next/tool.v2"
    assert alt.maintenance_status == expected
    assert report.history.successors.has_maintained_fork == (expected == "active")
    assert not dossier.evidence_issues
    if expected == "active":
        assert "/repos/next/tool.v2/commits" in calls
        assert alt.evidence_refs


async def test_successor_verification_respects_remaining_budget():
    result, _, _, calls = await _run(readme_text="Project moved to next/tool.v2", budget=11)
    assert "/repos/next/tool.v2" not in calls
    assert result.alternatives[0].maintenance_status == "unknown"


@pytest.mark.parametrize(
    "reference",
    [
        "https://github.com.evil.example/org/tool",
        "https://github.com/org/tool/issues/1",
        "org/tool",
    ],
)
async def test_invalid_or_self_successor_is_not_a_repository(reference):
    result, _, _, calls = await _run(readme_text=f"Project moved to {reference}")
    assert not result.alternatives
    assert calls.count("/repos/org/tool") == 1


@pytest.mark.parametrize(
    ("days", "state", "expected"),
    [(1000, "closed", 0), (1000, "open", 0), (5, "closed", 0), (5, "open", 2)],
)
async def test_only_current_unresolved_demand_counts(days, state, expected):
    result, report, dossier, _ = await _run(issues_payload=_issues(days, state))
    assert report.demand.independent_signal_count == expected
    assert report.demand.status == ("demonstrated" if expected else "unknown")
    assert len(report.demand.evidence) == 2
    assert "compatibility needed" in render_markdown(dossier)
    if not expected:
        assert result.verdict not in {"revive", "modernize"}
        assert result.score_breakdown.demand_evidence_score is None
        assert "Historical interest" in render_markdown(dossier)


async def test_unavailable_release_history_is_not_empty():
    result, report, dossier, _ = await _run(missing_releases=True)
    assert result.status == "partial"
    assert report.dormancy.signals.total_releases is None
    assert "releases" in report.dormancy.signals.missing_signals
    assert not any("gh-release-" in e.evidence_id for e in dossier.evidence)


@pytest.mark.parametrize(("slug", "archived"), [("next/impostor", False), ("next/tool.v2", True)])
async def test_unverified_successor_cannot_use_recent_activity(slug, archived):
    successor = _make_gh_transport(full_name="next/tool.v2", pushed_days_ago=2, archived=archived)

    def metadata(request):
        return httpx.Response(200, json=dict(successor.handler(request).json(), full_name=slug))

    result, report, _, calls = await _run(
        readme_text="Project moved to next/tool.v2", successor=httpx.MockTransport(metadata)
    )
    assert "/repos/next/tool.v2/commits" not in calls
    assert result.alternatives[0].maintenance_status == "unknown"
    assert not report.history.successors.has_maintained_fork


async def test_recent_issue_survives_historical_report_by_same_author(monkeypatch):
    from reexist.models.evidence import CURRENT_DEMAND_WINDOW

    now = datetime.now(UTC)
    monkeypatch.setattr("reexist.afterlife.demand.community.utc_now", lambda: now)
    rows = _issues(181)
    rows[1].update(
        title=rows[0]["title"],
        user=rows[0]["user"],
        updated_at=(now - CURRENT_DEMAND_WINDOW).isoformat(),
    )
    _, report, _, _ = await _run(issues_payload=rows)
    assert report.demand.status == "limited_evidence"
    assert report.demand.independent_signal_count == 1
    assert report.demand.historical_evidence_ids == {"gh-issue-1"}


async def test_missing_license_still_blocks_revival():
    result, _, _, _ = await _run(license_spdx=None, issues_payload=_issues(), truncated=True)
    assert result.verdict == "pass"
