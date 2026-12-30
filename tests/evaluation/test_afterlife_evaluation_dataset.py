"""Curated evaluation dataset and quality metrics for AFTERLIFE (A12.01-A12.02)."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from tests.integration.test_afterlife_pipeline import _make_gh_transport

from reexist.afterlife.investigation import open_investigation_pipeline
from reexist.models import (
    FeasibilityStatus,
    InvestigationMode,
    InvestigationRequest,
    InvestigationStatus,
    MaintenanceStatus,
    UnifiedVerdict,
)


@pytest.mark.evaluation
async def test_curated_afterlife_evaluation_dataset() -> None:
    """Evaluates maintenance classification, blockers, successors, and unknowns across 9 cases."""
    now = datetime.now(UTC)
    stable_releases = [
        {
            "id": i,
            "tag_name": f"v1.{i}.0",
            "created_at": (now - timedelta(days=800 - i * 30)).isoformat(),
            "html_url": f"https://github.com/org/case/releases/tag/v1.{i}.0",
        }
        for i in range(1, 4)
    ]
    demand_issues = [
        {
            "id": i,
            "number": i,
            "title": "Python 3.12 compatibility needed",
            "state": "open",
            "html_url": f"https://github.com/org/dormant-demand/issues/{i}",
            "user": {"id": 10 + i, "login": f"user{i}"},
            "created_at": (now - timedelta(days=20)).isoformat(),
            "updated_at": (now - timedelta(days=5)).isoformat(),
        }
        for i in range(1, 3)
    ]
    active_forks = [
        {
            "id": 99,
            "full_name": "succ/fork",
            "owner": {"login": "succ"},
            "html_url": "https://github.com/succ/fork",
            "created_at": (now - timedelta(days=100)).isoformat(),
            "updated_at": (now - timedelta(days=2)).isoformat(),
            "pushed_at": (now - timedelta(days=2)).isoformat(),
            "default_branch": "main",
        }
    ]

    upstream = _make_gh_transport(
        full_name="org/has-successor",
        pushed_days_ago=500,
        forks_payload=active_forks,
        releases_payload=[
            {
                "id": 1,
                "tag_name": "v1",
                "body": "Project moved to succ/fork",
                "created_at": (now - timedelta(days=500)).isoformat(),
                "published_at": (now - timedelta(days=500)).isoformat(),
                "html_url": "https://github.com/org/has-successor/releases/tag/v1",
            }
        ],
    )
    successor = _make_gh_transport(full_name="succ/fork", pushed_days_ago=2)

    def verified_successor(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/succ/fork":
            return httpx.Response(200, json=dict(successor.handler(request).json(), id=99))
        if request.url.path == "/repos/succ/fork/commits":
            return successor.handler(request)
        return upstream.handler(request)

    cases = [
        # 1. Active repository without unmet-need demand evidence: preserve.
        (
            "org/active",
            _make_gh_transport(full_name="org/active", pushed_days_ago=5),
            MaintenanceStatus.ACTIVE,
            UnifiedVerdict.PRESERVE,
        ),
        # 2. Active repository with unmet-need demand evidence: extend upstream.
        (
            "org/active-demand",
            _make_gh_transport(
                full_name="org/active-demand",
                pushed_days_ago=5,
                issues_payload=demand_issues,
            ),
            MaintenanceStatus.ACTIVE,
            UnifiedVerdict.EXTEND,
        ),
        # 3. Stable mature library
        (
            "org/stable",
            _make_gh_transport(
                full_name="org/stable",
                pushed_days_ago=600,
                releases_payload=stable_releases,
                readme_text="# Stable\n\nFeature-complete library.\n",
            ),
            MaintenanceStatus.STABLE_COMPLETE,
            UnifiedVerdict.INVESTIGATE,
        ),
        # 4. Explicitly discontinued
        (
            "org/discontinued",
            _make_gh_transport(
                full_name="org/discontinued",
                pushed_days_ago=500,
                readme_text="# Old\n\nThis project is no longer maintained.\n",
            ),
            MaintenanceStatus.DISCONTINUED,
            UnifiedVerdict.INVESTIGATE,
        ),
        # 5. Dormant with surviving demand
        (
            "org/dormant-demand",
            _make_gh_transport(
                full_name="org/dormant-demand",
                pushed_days_ago=500,
                issues_payload=demand_issues,
            ),
            MaintenanceStatus.POTENTIALLY_DORMANT,
            UnifiedVerdict.MODERNIZE,
        ),
        # 6. Maintained successor
        (
            "org/has-successor",
            httpx.MockTransport(verified_successor),
            MaintenanceStatus.POTENTIALLY_DORMANT,
            UnifiedVerdict.PASS,
        ),
        (
            "org/fork-only",
            _make_gh_transport(full_name="org/fork-only", forks_payload=active_forks),
            MaintenanceStatus.POTENTIALLY_DORMANT,
            UnifiedVerdict.INVESTIGATE,
        ),
        (
            "org/archived",
            _make_gh_transport(full_name="org/archived", archived=True, pushed_days_ago=300),
            MaintenanceStatus.ARCHIVED,
            UnifiedVerdict.INVESTIGATE,
        ),
        # 7. Missing license blocker
        (
            "org/no-license",
            _make_gh_transport(
                full_name="org/no-license",
                pushed_days_ago=500,
                license_spdx=None,
            ),
            MaintenanceStatus.POTENTIALLY_DORMANT,
            UnifiedVerdict.PASS,
        ),
    ]

    for slug, transport, expected_maint, expected_verdict in cases:
        req = InvestigationRequest(
            mode=InvestigationMode.AFTERLIFE,
            objective=f"Evaluate {slug}",
            target_repository=slug,
        )
        async with open_investigation_pipeline(
            req, transport_factory=lambda _provider, mock=transport: mock
        ) as pipeline:
            out = await pipeline.run_detailed(req)
        rep = out.candidate_reports[0]
        assert rep.dormancy is not None
        assert rep.dormancy.status == expected_maint, f"{slug}: got {rep.dormancy.status}"
        assert rep.recovery is not None
        rec = next(o.strategy for o in rep.recovery.strategy_options if o.recommended)
        assert rec == expected_verdict, f"{slug}: expected {expected_verdict}, got {rec}"
        assert rep.recovery.is_preliminary is True
        if slug == "org/has-successor":
            assert rep.history.successors.has_maintained_fork
            assert rep.history.successors.candidates[0].evidence_refs
        assert rep.recovery.preliminary_rationale
        if slug == "org/active":
            assert "no independent unmet-need demand evidence" in (
                rep.recovery.preliminary_rationale or ""
            )
        if slug == "org/active-demand":
            assert "unmet-need demand evidence" in (rep.recovery.preliminary_rationale or "")
        if slug == "org/no-license":
            assert rep.recovery.feasibility_status == FeasibilityStatus.INFEASIBLE


@pytest.mark.evaluation
async def test_unavailable_repository_produces_no_unsupported_verdict() -> None:
    request = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Evaluate an unobservable repository",
        target_repository="org/unobservable",
    )
    async with open_investigation_pipeline(
        request,
        transport_factory=lambda provider: httpx.MockTransport(
            lambda http_request: httpx.Response(404)
        ),
    ) as pipeline:
        result = await pipeline.investigate(request)

    assert result.status == InvestigationStatus.FAILED
    assert result.partial_info.is_partial
    assert result.verdict is None
    assert result.evidence == []
    assert any(error.code == "GITHUB_NOT_FOUND" for error in result.errors)
