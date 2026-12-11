"""Unit tests for AFTERLIFE repository candidate collection."""

from datetime import date

import httpx
import pytest

from reexist.afterlife.discovery import (
    DiscoveryRequest,
    SearchStrategy,
    SearchStrategyKind,
    collect_candidates,
)
from reexist.intelligence.github import GitHubClient, GitHubConfig


def _repo(repo_id: int, full_name: str) -> dict[str, object]:
    owner, name = full_name.split("/")
    return {
        "id": repo_id,
        "name": name,
        "full_name": full_name,
        "owner": {"login": owner},
        "html_url": f"https://github.com/{full_name}",
        "language": "Python",
        "default_branch": "main",
        "created_at": "2020-01-01T00:00:00Z",
        "updated_at": "2024-01-01T00:00:00Z",
        "pushed_at": "2023-01-01T00:00:00Z",
    }


@pytest.mark.unit
async def test_collect_candidates_deduplicates_and_detects_incomplete_and_cap() -> None:
    """Collector deduplicates by repo ID, merges provenance, and records search limits.

    total_count=800 is below the 1,000-result API cap so no date partitioning
    is triggered. incomplete_results=True signals GitHub could not finish the
    query within its own constraints.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/org/alpha":
            return httpx.Response(200, json=_repo(1, "org/alpha"))
        if request.url.path == "/search/repositories":
            return httpx.Response(
                200,
                json={
                    "total_count": 800,
                    "incomplete_results": True,
                    "items": [_repo(1, "org/alpha"), _repo(2, "org/beta")],
                },
            )
        return httpx.Response(404)

    req = DiscoveryRequest(
        investigation_id="inv-col-01",
        objective="Discover Python tools",
        target_repositories=["org/alpha"],
    )
    strategies = [
        SearchStrategy(
            name="domain_keywords",
            kind=SearchStrategyKind.DOMAIN_KEYWORDS,
            query="python cli",
            rationale="Test search",
        )
    ]

    async with GitHubClient(http_transport=httpx.MockTransport(handler)) as client:
        candidates, diag, errors, _unknowns = await collect_candidates(client, req, strategies)

    assert errors == []
    assert diag.total_raw_candidates == 3
    assert diag.deduplicated_candidates == 2
    assert diag.search_cap_hit is False  # 800 < 1,000 cap
    assert diag.incomplete_searches == ["domain_keywords"]

    alpha = next(c for c in candidates if c.repository.id == 1)
    assert len(alpha.provenance) == 2
    assert {p.strategy_name for p in alpha.provenance} == {
        "explicit_repository",
        "domain_keywords",
    }


@pytest.mark.unit
async def test_collect_candidates_preserves_partial_results_on_failure() -> None:
    """Recoverable errors in one strategy preserve candidates from prior calls."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/org/alpha":
            return httpx.Response(200, json=_repo(1, "org/alpha"))
        return httpx.Response(503, json={"message": "down"})

    req = DiscoveryRequest(
        investigation_id="inv-col-02",
        objective="Discover Python tools",
        target_repositories=["org/alpha"],
    )
    strategies = [
        SearchStrategy(
            name="domain_keywords",
            kind=SearchStrategyKind.DOMAIN_KEYWORDS,
            query="python",
            rationale="Test failure",
        )
    ]

    async with GitHubClient(
        GitHubConfig(max_retries=0),
        http_transport=httpx.MockTransport(handler),
    ) as client:
        candidates, _diag, errors, unknowns = await collect_candidates(client, req, strategies)

    assert len(candidates) == 1
    assert len(errors) == 1
    assert unknowns


@pytest.mark.unit
async def test_collector_partitions_capped_search_across_date_windows() -> None:
    """A capped search is sampled through bounded date partitions, deduplicated by ID."""
    partition_queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/search/repositories":
            return httpx.Response(404)
        query = request.url.params.get("q", "")
        if "pushed:" not in query:
            return httpx.Response(
                200,
                json={
                    "total_count": 5000,
                    "incomplete_results": False,
                    "items": [_repo(1, "org/base")],
                },
            )
        partition_queries.append(query)
        return httpx.Response(
            200,
            json={
                "total_count": 1200,
                "incomplete_results": False,
                "items": [
                    _repo(2, "org/partition-one"),
                    _repo(3, "org/partition-two"),
                ],
            },
        )

    req = DiscoveryRequest(
        investigation_id="inv-col-cap",
        objective="Discover dormant Python tools",
        reference_date=date(2026, 12, 10),
        request_budget=20,
    )
    strategies = [
        SearchStrategy(
            name="domain_keywords",
            kind=SearchStrategyKind.DOMAIN_KEYWORDS,
            query="python tools",
            rationale="Test partitioning",
        )
    ]

    async with GitHubClient(http_transport=httpx.MockTransport(handler)) as client:
        candidates, diag, errors, _unknowns = await collect_candidates(client, req, strategies)

    assert errors == []
    assert diag.search_cap_hit is True
    assert diag.partitioned_searches == ["domain_keywords"]
    assert diag.partitions_executed == 4
    assert len(partition_queries) == 4
    assert all(query.count("pushed:") == 1 for query in partition_queries)
    assert diag.requests_used == 5
    assert {candidate.repository.full_name for candidate in candidates} == {
        "org/base",
        "org/partition-one",
        "org/partition-two",
    }


@pytest.mark.unit
async def test_collector_bounds_partitioning_by_remaining_request_budget() -> None:
    """Date partitioning reserves budget and never exceeds the configured request cap."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "total_count": 5000,
                "incomplete_results": False,
                "items": [_repo(1, "org/base")],
            },
        )

    req = DiscoveryRequest(
        investigation_id="inv-col-budget",
        objective="Discover dormant Python tools",
        reference_date=date(2026, 12, 10),
    )
    strategies = [
        SearchStrategy(
            name="domain_keywords",
            kind=SearchStrategyKind.DOMAIN_KEYWORDS,
            query="python tools",
            rationale="Test budget",
        )
    ]

    async with GitHubClient(
        GitHubConfig(request_budget=4),
        http_transport=httpx.MockTransport(handler),
    ) as client:
        _candidates, diag, errors, _unknowns = await collect_candidates(client, req, strategies)

    assert errors == []
    assert diag.partitions_executed == 2
    assert diag.requests_used == 3
    assert diag.requests_used <= 4


@pytest.mark.unit
async def test_collector_partition_failure_preserves_earlier_candidates() -> None:
    """A partition failure records an error but retains base and later partition data."""
    partition_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal partition_calls
        query = request.url.params.get("q", "")
        if "pushed:" not in query:
            return httpx.Response(
                200,
                json={
                    "total_count": 5000,
                    "incomplete_results": False,
                    "items": [_repo(1, "org/base")],
                },
            )
        partition_calls += 1
        if partition_calls == 1:
            return httpx.Response(502, json={"message": "bad gateway"})
        return httpx.Response(
            200,
            json={
                "total_count": 10,
                "incomplete_results": False,
                "items": [_repo(2, "org/later")],
            },
        )

    req = DiscoveryRequest(
        investigation_id="inv-col-partition-fail",
        objective="Discover dormant Python tools",
        reference_date=date(2026, 12, 10),
    )
    strategies = [
        SearchStrategy(
            name="domain_keywords",
            kind=SearchStrategyKind.DOMAIN_KEYWORDS,
            query="python tools",
            rationale="Test partition failure",
        )
    ]

    async with GitHubClient(
        GitHubConfig(max_retries=0),
        http_transport=httpx.MockTransport(handler),
    ) as client:
        candidates, diag, errors, _unknowns = await collect_candidates(client, req, strategies)

    assert len(errors) == 1
    assert diag.partitions_executed == 3
    assert {candidate.repository.full_name for candidate in candidates} == {
        "org/base",
        "org/later",
    }
    assert any("failed" in warning for warning in diag.warnings)
