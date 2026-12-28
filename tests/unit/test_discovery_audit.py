from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from test_repository_search import problem_result

from reexist.agent.cross_lifecycle_research import CrossLifecycleRepositoryResearch
from reexist.agent.repository_search import validated_problem
from reexist.beforelife.discovery import BeforelifeDiscoveryService
from reexist.beforelife.solutions import SolutionDiscoveryService
from reexist.intelligence.github import GitHubRepository
from reexist.models import InvestigationRequest
from reexist.models.preferences import DiscoveryPreferences
from reexist.runtime import InvestigationRuntime

PREFS = DiscoveryPreferences(excluded_domains=["gaming"])
DATE = "2026-12-01T00:00:00Z"


def repo(name="blocked"):
    return dict(
        id=1 if name == "blocked" else 2,
        name=name,
        full_name="org/" + name,
        owner={"login": "org"},
        html_url="https://github.com/org/" + name,
        default_branch="main",
        created_at=DATE,
        updated_at=DATE,
        topics=["gaming"] if name == "blocked" else [],
        description="CLI for gaming and testing",
    )


def provider(request):
    path = request.url.path
    if path.startswith("/repos/") and path.count("/") == 3:
        return httpx.Response(200, json=repo(path.split("/")[-1]))
    if path == "/search/issues":
        items = [
            dict(
                id=i,
                number=i,
                title="Lockfile drift breaks Python builds",
                body="Python lockfile drift fails in CI. Need a workaround.",
                state="open",
                created_at=DATE,
                updated_at=DATE,
                repository_url="https://api.github.com/repos/org/" + name,
                html_url=f"https://github.com/org/{name}/issues/{i}",
            )
            for i, name in enumerate(["blocked", "allowed"], 1)
        ]
        return httpx.Response(200, json=dict(total_count=2, incomplete_results=False, items=items))
    if path == "/search/repositories":
        return httpx.Response(
            200, json=dict(total_count=1, incomplete_results=False, items=[repo()])
        )
    if path.startswith("/repos/"):
        return httpx.Response(404, json={"message": "Not Found"})
    return httpx.Response(200, json={"hits": [], "items": []})


async def investigate(mode, **kwargs):
    runtime = InvestigationRuntime(
        web_search=False, transports=lambda _: httpx.MockTransport(provider)
    )
    return await runtime.investigate(
        InvestigationRequest(
            mode=mode, objective="python lockfile drift", preferences=PREFS, **kwargs
        ),
        persist=False,
    )


@pytest.mark.asyncio
async def test_excluded_repo_absent_from_beforelife_output():
    result = await investigate("beforelife")
    assert "org/blocked" not in result.model_dump_json()
    assert "org/allowed" in result.model_dump_json()


@pytest.mark.asyncio
async def test_excluded_repo_absent_from_explore_output():
    result = await investigate("explore")
    assert "org/blocked" not in result.model_dump_json()
    assert "org/allowed" in result.model_dump_json()


@pytest.mark.asyncio
async def test_excluded_successor_not_inspected():
    calls = []

    def capture(request):
        calls.append(request.url.path)
        return provider(request)

    from reexist.intelligence.github import GitHubClient, GitHubConfig

    async with GitHubClient(GitHubConfig(), http_transport=httpx.MockTransport(capture)) as github:
        result = await CrossLifecycleRepositoryResearch(github).discover(
            InvestigationRequest(mode="explore", objective="Build tooling", preferences=PREFS),
            validated_problem(problem_result()),
            successors=("org/blocked",),
        )
    assert "/repos/org/blocked/readme" not in calls
    assert not result.evidence


@pytest.mark.asyncio
async def test_solution_limit_and_uncertainty():
    items = [GitHubRepository.model_validate(repo(n)) for n in ("blocked", "allowed")]
    gateway = SimpleNamespace(
        github=True,
        pypi=None,
        search_repositories=AsyncMock(return_value=(SimpleNamespace(items=items), [])),
    )
    result = await SolutionDiscoveryService(intelligence=gateway).discover(
        "tools", investigation_id="run", preferences=PREFS, max_results=1
    )
    assert [v.name for v in result.solutions] == ["org/allowed"]
    assert "Uncertain" in result.model_dump_json()
    assert "blocked" not in result.model_dump_json()


@pytest.mark.asyncio
@pytest.mark.parametrize("remaining", [0, 4])
async def test_issue_topic_budget_and_cache(remaining):
    github = SimpleNamespace(
        remaining_budget=remaining,
        get_repository=AsyncMock(return_value=GitHubRepository.model_validate(repo())),
    )
    hits = [
        SimpleNamespace(
            id=i,
            title="Lockfile drift",
            body="broken",
            repository="org/blocked",
            html_url=f"https://github.com/org/blocked/issues/{i}",
            labels=[],
            retrieved_at=DATE,
            created_at=None,
            comments=0,
        )
        for i in (1, 2)
    ]
    gateway = SimpleNamespace(
        github=github, search_issues=AsyncMock(return_value=SimpleNamespace(items=hits, errors=[]))
    )
    result = await BeforelifeDiscoveryService(intelligence=gateway).discover(
        InvestigationRequest(mode="beforelife", objective="Lockfile drift", preferences=PREFS)
    )
    assert github.get_repository.await_count == int(bool(remaining))
    if remaining:
        assert not result.candidates
    else:
        assert result.candidates
        assert "unknown" in result.model_dump_json().lower()


@pytest.mark.asyncio
async def test_explicit_repository_warns():
    result = await investigate("explore", target_repository="org/blocked")
    assert any(
        "warning" in s.lower() and "org/blocked" in s and "gaming" in s for s in result.unknowns
    )
