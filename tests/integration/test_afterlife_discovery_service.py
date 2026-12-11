"""End-to-end mocked integration tests for RepositoryDiscoveryService."""

import httpx
import pytest

from reexist.afterlife.discovery import (
    DiscoveryRequest,
    RepositoryDiscoveryService,
    RepositoryFilter,
)
from reexist.intelligence.github import GitHubClient, GitHubConfig


def _repo(
    repo_id: int,
    full_name: str,
    *,
    language: str | None = "Python",
    archived: bool = False,
) -> dict[str, object]:
    owner, name = full_name.split("/")
    return {
        "id": repo_id,
        "name": name,
        "full_name": full_name,
        "owner": {"login": owner},
        "description": "Python CLI devtools utility",
        "html_url": f"https://github.com/{full_name}",
        "language": language,
        "topics": ["cli", "devtools"],
        "default_branch": "main",
        "created_at": "2020-01-01T00:00:00Z",
        "updated_at": "2024-01-01T00:00:00Z",
        "pushed_at": "2023-06-01T00:00:00Z",
        "stargazers_count": 25,
        "forks_count": 3,
        "open_issues_count": 2,
        "archived": archived,
        "license": {"key": "mit", "name": "MIT License", "spdx_id": "MIT"},
    }


@pytest.mark.integration
async def test_discovery_service_end_to_end_domain_and_explicit() -> None:
    """DiscoveryService combines explicit targets and domain search with deduplication."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/org/explicit-cli":
            return httpx.Response(200, json=_repo(1, "org/explicit-cli"))
        if request.url.path == "/search/repositories":
            q = request.url.params.get("q", "")
            if "topic:" in q:
                return httpx.Response(
                    200,
                    json={
                        "total_count": 1,
                        "incomplete_results": False,
                        "items": [_repo(2, "org/topic-cli")],
                    },
                )
            return httpx.Response(
                200,
                json={
                    "total_count": 3,
                    "incomplete_results": False,
                    "items": [
                        _repo(1, "org/explicit-cli"),
                        _repo(3, "org/go-tool", language="Go"),
                    ],
                },
            )
        return httpx.Response(404)

    request = DiscoveryRequest(
        investigation_id="inv-svc-01",
        objective="Discover Python CLI devtools",
        target_repositories=["org/explicit-cli"],
        domain="cli devtools",
        filters=RepositoryFilter(languages=["Python"]),
        max_candidates=10,
    )

    async with GitHubClient(http_transport=httpx.MockTransport(handler)) as client:
        service = RepositoryDiscoveryService(client)
        result = await service.discover(request)

    assert result.partial_info.is_partial is False
    assert [c.repository.full_name for c in result.candidates] == [
        "org/explicit-cli",
        "org/topic-cli",
    ]
    assert [c.repository.full_name for c in result.rejected_candidates] == ["org/go-tool"]
    assert result.diagnostics.filtered_out_count == 1
    assert result.diagnostics.deduplicated_candidates == 3
    assert result.candidates[0].provenance[0].evidence_record.source_url is not None


@pytest.mark.integration
async def test_discovery_service_marks_partial_on_provider_error() -> None:
    """Partial results and errors are surfaced when one search strategy fails."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/org/explicit-cli":
            return httpx.Response(200, json=_repo(1, "org/explicit-cli"))
        return httpx.Response(502, json={"message": "bad gateway"})

    request = DiscoveryRequest(
        investigation_id="inv-svc-02",
        objective="Discover Python CLI devtools",
        target_repositories=["org/explicit-cli"],
        domain="cli",
    )

    async with GitHubClient(
        GitHubConfig(max_retries=0),
        http_transport=httpx.MockTransport(handler),
    ) as client:
        service = RepositoryDiscoveryService(client)
        result = await service.discover(request)

    assert result.partial_info.is_partial is True
    assert len(result.candidates) == 1
    assert len(result.errors) >= 1
    assert result.unknowns


@pytest.mark.integration
async def test_discovery_service_truncates_long_partial_reason() -> None:
    """Aggregated warnings cannot exceed the shared partial-info contract limit."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/search/repositories":
            return httpx.Response(404)
        return httpx.Response(
            200,
            json={
                "total_count": 987654,
                "incomplete_results": True,
                "items": [_repo(7, "org/capped")],
            },
        )

    request = DiscoveryRequest(
        investigation_id="inv-svc-long-reason",
        objective="Discover dormant Python CLI devtools",
        domain="python cli devtools",
        max_candidates=5,
        request_budget=20,
    )

    async with GitHubClient(
        GitHubConfig(request_budget=20, max_retries=0),
        http_transport=httpx.MockTransport(handler),
    ) as client:
        result = await RepositoryDiscoveryService(client).discover(request)

    assert result.partial_info.reason is not None
    assert len(result.partial_info.reason) <= 500
    assert result.partial_info.reason.endswith("...")
