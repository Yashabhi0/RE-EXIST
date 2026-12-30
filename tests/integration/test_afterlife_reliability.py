"""Offline regressions for AFTERLIFE recommendation reliability."""

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from tests.integration.test_afterlife_pipeline import _make_gh_transport

from reexist.afterlife.recovery import compare_recovery_strategies
from reexist.agent.orchestrator import AgentOrchestrator
from reexist.dossiers import OpportunityDossier, render_json, render_markdown
from reexist.dossiers.saved import load_dossier
from reexist.memory import SQLiteDatabase
from reexist.models import InvestigationRequest, InvestigationResult
from reexist.runtime import FoundationDetails, InvestigationRuntime
from reexist.scoring.rubric import OpportunityScorer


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


async def _run(
    *,
    truncated=False,
    successor=None,
    preferences=None,
    missing_releases=False,
    cancel_at=None,
    budget=30,
    **kwargs,
):
    github = _make_gh_transport(**kwargs)
    calls = []

    def mock(request):
        path = request.url.path
        calls.append(path)
        if request.url.host != "api.github.com":
            raise AssertionError(request.url)
        assert request.method == "GET"
        if cancel_at and cancel_at in path:
            raise asyncio.CancelledError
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
                preferences=preferences,
                objective="Evaluate CLI recovery",
                target_repository="org/tool",
                budget={"max_requests": budget, "max_candidates": 1},
            )
        )
        assert len(calls) <= budget
        saved = runtime.repository.get_saved(result.investigation_id)
        reports = FoundationDetails.model_validate_json(saved[2]).afterlife.candidate_reports
        report = reports[0] if reports or not cancel_at else None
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
            published_at=_date(504 + i),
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


@pytest.mark.parametrize(
    ("days", "state", "title", "score"),
    [
        (5, "closed", "Workaround", None),
        (1000, "closed", "Workaround", None),
        (181, "open", "Build notes", None),
        (5, "open", "Workaround", 75),
    ],
)
async def test_timeline_issue_eligibility_precedes_keywords(days, state, title, score):
    rows = _issues(days, state)
    for row in rows:
        row["title"] = f"{title} for build {row['id']}"
    result, report, dossier, _ = await _run(issues_payload=rows)
    assert report.demand.status == "unknown"
    for output in (render_markdown(dossier), render_json(dossier)):
        assert all(row["title"] in output for row in rows)
    assert result.score_breakdown.demand_evidence_score == score
    expected = {"gh-issue-1", "gh-issue-2"} if score is None else set()
    assert report.demand.historical_evidence_ids == set(result.historical_demand_ids) == expected


async def test_closed_workaround_does_not_amplify_current_demand():
    rows = _issues()
    rows[0].update(title="Workaround for build", state="closed", closed_at=_date(5))
    rows[1].update(title="Workaround for installation")
    current, _, _, _ = await _run(issues_payload=rows[1:])
    mixed, _, _, _ = await _run(issues_payload=rows)
    assert (
        mixed.score_breakdown.demand_evidence_score
        == (current.score_breakdown.demand_evidence_score)
        == 60
    )


@pytest.mark.parametrize(
    ("topics", "expected"),
    [
        (["gaming"], "excluded"),
        (["cli"], "active"),
        (None, "unknown"),
        (["cli", "games"], "excluded"),
        ([], "active"),
    ],
)
async def test_successor_topics_checked_before_activity(topics, expected):
    transport = _make_gh_transport(full_name="next/tool.v2", pushed_days_ago=3)

    def metadata(request):
        response = transport.handler(request)
        if request.url.path.endswith("/tool.v2") and topics is not None:
            return httpx.Response(200, json=dict(response.json(), topics=topics))
        return response

    result, report, _, calls = await _run(
        readme_text="Project moved to https://github.com/next/tool.v2/?tab=readme#install",
        successor=httpx.MockTransport(metadata),
        preferences={"excluded_domains": ["gaming"]},
    )
    assert calls.count("/repos/next/tool.v2") == 1
    assert ("/repos/next/tool.v2/commits" in calls) == (expected == "active")
    assert report.history.successors.has_maintained_fork == (expected == "active")
    if expected == "excluded":
        assert not result.alternatives
        assert not report.history.successors.candidates
        assert not any("next/tool.v2" in str(e.source_url) for e in result.evidence)
        blocked, _, _, blocked_calls = await _run(
            readme_text="Project moved to https://github.com/next/tool.v2/?tab=readme#install",
            preferences={"excluded_opportunities": ["next/tool.v2"]},
        )
        assert "/repos/next/tool.v2" not in blocked_calls
        assert not blocked.alternatives
        assert result.verdict == blocked.verdict
        assert result.opportunity_score == blocked.opportunity_score
    else:
        assert result.alternatives[0].maintenance_status == expected


def _workarounds(days, mixed):
    rows = _issues(days, "closed")
    if mixed:
        rows[1] = _issues()[1]
    for row in rows:
        row["title"] = f"Workaround for build {row['id']}"
    return rows


@pytest.mark.parametrize("stage", ["/pulls", "/git/trees/", "/license"])
@pytest.mark.parametrize(("days", "mixed"), [(5, False), (1000, False), (5, True)])
async def test_checkpoint_demand_matches_completion(stage, days, mixed):
    rows = _workarounds(days, mixed)
    complete, _, _, _ = await _run(issues_payload=rows)
    result, _, dossier, _ = await _run(issues_payload=rows, cancel_at=stage)
    assert result.status == "cancelled"
    assert complete.score_breakdown.demand_evidence_score == (60 if mixed else None)
    assert (
        result.score_breakdown.demand_evidence_score
        == complete.score_breakdown.demand_evidence_score
    )
    assert result.historical_demand_ids == complete.historical_demand_ids
    for text in (render_markdown(dossier), render_json(dossier)):
        assert all(row["title"] in text for row in rows)


@pytest.mark.parametrize(
    ("published", "draft", "expected"),
    [
        (0, True, "potentially_dormant"),
        (0, False, "potentially_dormant"),
        (1, True, "potentially_dormant"),
        (2, True, "stable_complete"),
    ],
)
async def test_release_publication_required_for_maturity(published, draft, expected):
    releases = [
        dict(
            id=i,
            tag_name=f"v{i}",
            created_at=_date(600 if i <= published else 5),
            draft=i > published and draft,
            html_url=f"https://github.com/org/tool/releases/tag/v{i}",
        )
        for i in range(1, published + 3)
    ]
    for rel in releases[:published]:
        rel["published_at"] = _date(500)
    for rel in releases[published:]:
        rel["body"] = "Project moved to next/tool.v2"
    _, report, dossier, calls = await _run(releases_payload=releases)
    assert report.dormancy.status == expected
    assert report.dormancy.signals.total_releases == published
    assert report.dormancy.signals.days_since_last_release == (500 if published else None)
    for rel in releases[published:]:
        record = next(e for e in dossier.evidence if str(e.source_url) == rel["html_url"])
        assert record.published_at is None
    assert "/repos/next/tool.v2" not in calls
    for text in (render_markdown(dossier), render_json(dossier)):
        assert all(rel["html_url"] in text for rel in releases)
        assert ("Draft" if draft else "Publication unverified") in text


async def test_release_drafts_do_not_override_explicit_stability():
    drafts = [
        dict(
            id=i,
            tag_name=f"v{i}",
            created_at=_date(5),
            draft=True,
            published_at=None,
            html_url=f"https://github.com/org/tool/releases/tag/v{i}",
        )
        for i in (1, 2)
    ]
    _, report, _, _ = await _run(releases_payload=drafts, readme_text="Feature-complete library.")
    assert report.dormancy.status == "stable_complete"
    assert report.dormancy.signals.total_releases == 0


@pytest.mark.parametrize("mixed", [False, True])
async def test_explore_historical_exclusions_survive_rescoring(mixed):
    al, _, _, _ = await _run(issues_payload=_workarounds(5, mixed))
    bl = InvestigationResult(
        request_id=al.request_id,
        mode="beforelife",
        status="completed",
        summary="Control",
        verdict="investigate",
        started_at=al.started_at,
        completed_at=al.completed_at,
    )
    request = InvestigationRequest(mode="explore", objective="Review CLI project")
    merged = AgentOrchestrator()._merge_results(request, bl, al)
    saved = InvestigationResult.model_validate_json(merged.model_dump_json())
    assert saved.historical_demand_ids == al.historical_demand_ids
    assert OpportunityScorer().score_opportunity(saved).demand_evidence_score == (
        60 if mixed else None
    )


async def test_explore_missing_and_unmatched_eligibility_metadata():
    al, _, _, _ = await _run(issues_payload=_issues())
    legacy = InvestigationResult.model_validate(al.model_dump(exclude={"historical_demand_ids"}))
    assert legacy.historical_demand_ids == []
    bl = InvestigationResult(
        request_id=al.request_id,
        mode="beforelife",
        status="completed",
        summary="Control",
        verdict="investigate",
        started_at=al.started_at,
        completed_at=al.completed_at,
        # A dangling ID must not suppress a current record belonging to the other source.
        historical_demand_ids=["missing-id", "gh-issue-1"],
    )
    merged = AgentOrchestrator()._merge_results(
        InvestigationRequest(mode="explore", objective="Review CLI project"), bl, legacy
    )
    assert not merged.historical_demand_ids
    assert (
        OpportunityScorer().score_opportunity(merged).demand_evidence_score
        == al.score_breakdown.demand_evidence_score
    )
