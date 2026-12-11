"""Optional real-world live AFTERLIFE evaluation (disabled by default in CI)."""

import os
from collections import Counter
from time import perf_counter

import httpx
import pytest

from reexist.afterlife.discovery import DiscoveryRequest, RepositoryDiscoveryService
from reexist.afterlife.investigation import open_investigation_pipeline
from reexist.intelligence.depsdev import DepsDevConfig
from reexist.intelligence.github import GitHubClient, GitHubConfig
from reexist.intelligence.osv import OSVConfig
from reexist.intelligence.pypi import PyPIConfig
from reexist.models import InvestigationBudget, InvestigationMode, InvestigationRequest


@pytest.mark.evaluation
@pytest.mark.skipif(
    os.getenv("REEXIST_RUN_LIVE_GITHUB_TESTS") != "1",
    reason="Optional live evaluation disabled (set REEXIST_RUN_LIVE_GITHUB_TESTS=1).",
)
async def test_optional_live_afterlife_pipeline_evaluation() -> None:
    """Runs a bounded live AFTERLIFE investigation against a public repository."""
    repository = os.getenv("REEXIST_A15_LIVE_REPOSITORY", "octocat/Hello-World")
    request = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective=f"Live smoke evaluation of {repository}",
        target_repository=repository,
        budget=InvestigationBudget(max_requests=25, max_duration_seconds=120, max_candidates=1),
    )
    counted: Counter[str] = Counter()

    class CountTransport(httpx.AsyncHTTPTransport):
        def __init__(self, provider: str) -> None:
            super().__init__()
            self.provider = provider

        async def handle_async_request(self, req: httpx.Request) -> httpx.Response:
            counted[self.provider] += 1
            return await super().handle_async_request(req)

    started = perf_counter()
    async with open_investigation_pipeline(
        request,
        github=GitHubConfig.from_env().model_copy(update={"max_retries": 0}),
        pypi=PyPIConfig(),
        osv=OSVConfig(),
        depsdev=DepsDevConfig(),
        transport_factory=CountTransport,
    ) as pipeline:
        result = await pipeline.run_detailed(request)
    report = result.candidate_reports[0] if result.candidate_reports else None
    metrics = {
        "repository": repository,
        "status": result.status.value,
        "requests": dict(counted),
        "seconds": round(perf_counter() - started, 3),
        "evidence_count": len(result.evidence),
        "maintenance": report.dormancy.status.value if report and report.dormancy else None,
        "commit": report.archaeology.commit_sha if report and report.archaeology else None,
        "errors": [error.code for error in result.errors],
    }
    print(metrics)
    assert sum(counted.values()) <= request.budget.max_requests
    assert result.evidence, metrics

    evidence_ids = [record.evidence_id for record in result.evidence]
    assert len(evidence_ids) == len(set(evidence_ids)), metrics
    assert all(str(record.source_url).startswith("https://") for record in result.evidence)
    assert all(record.claim.strip() and record.extract.strip() for record in result.evidence)
    assert all(record.investigation_id == result.investigation_id for record in result.evidence), (
        metrics
    )
    assert any(str(record.source_type).startswith("github") for record in result.evidence), metrics


@pytest.mark.evaluation
@pytest.mark.skipif(
    os.getenv("REEXIST_RUN_LIVE_GITHUB_TESTS") != "1",
    reason="Optional live evaluation disabled (set REEXIST_RUN_LIVE_GITHUB_TESTS=1).",
)
async def test_optional_live_afterlife_discovery_evaluation() -> None:
    """Runs a bounded live discovery with the default dormancy-aware revival intent."""
    request = DiscoveryRequest(
        investigation_id="live-discovery-eval",
        objective="Discover dormant Python command line developer tools",
        domain="python cli devtools",
        max_candidates=5,
        request_budget=6,
    )
    async with GitHubClient(
        GitHubConfig.from_env().model_copy(
            update={"request_budget": request.request_budget, "max_retries": 0}
        )
    ) as client:
        result = await RepositoryDiscoveryService(client).discover(request)

    metrics = {
        "intent": result.intent.value,
        "candidates": [candidate.repository.full_name for candidate in result.candidates],
        "strategies": result.diagnostics.strategies_executed,
        "requests": result.diagnostics.requests_used,
        "search_cap_hit": result.diagnostics.search_cap_hit,
        "errors": [error.code for error in result.errors],
    }
    print(metrics)

    assert result.intent.value == "revival"
    assert result.diagnostics.requests_used <= request.request_budget
    assert result.candidates, metrics
    assert all(candidate.priority_scope == "discovery" for candidate in result.candidates), metrics
    assert all(
        candidate.provenance and candidate.provenance[0].source_url
        for candidate in result.candidates
    ), metrics
