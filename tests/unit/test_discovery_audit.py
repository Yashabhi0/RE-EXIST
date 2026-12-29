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


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["afterlife", "beforelife"])
async def test_outgoing_search_terms(mode, monkeypatch, tmp_path):
    from reexist.afterlife.discovery import RepositoryDiscoveryService
    from reexist.agent.repository_search import ProblemRepositorySearch
    from reexist.cli.app import build_parser
    from reexist.cli.commands import run_discover_command
    from reexist.intelligence.github import GitHubClient, GitHubConfig

    queries = []

    def handler(request):
        queries.append(request.url.params["q"])
        return httpx.Response(
            200, json={"total_count": 0, "incomplete_results": False, "items": []}
        )

    transport = httpx.MockTransport(handler)
    config = GitHubConfig()
    if mode == "afterlife":
        monkeypatch.setattr(
            "reexist.intelligence.github.GitHubClient",
            lambda cfg: GitHubClient(cfg, http_transport=transport),
        )
        args = build_parser().parse_args(["afterlife", "discover", "python cli", "--json"])
        await run_discover_command(args, config=config)
    else:
        problem = validated_problem(problem_result())
        problem.cluster.summary = (
            "Lockfile drift. Synthesized from 3 unique report(s) across GitHub."
        )
        async with GitHubClient(config, http_transport=transport) as github:
            await ProblemRepositorySearch(RepositoryDiscoveryService(github).discover).search(
                InvestigationRequest(mode="explore", objective="Python builds"), problem
            )
    assert queries
    for query in queries:
        assert not any(
            word in query.lower() for word in ("discover", "matching", "synthesized", "report(s)")
        ), query


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("titles", "expected"),
    [
        (
            ["Rewrite engine in Rust", "Python lockfile drift breaks installs"],
            "Python lockfile drift breaks installs",
        ),
        (["Rust rewrite", "Lockfile drift in CI"], "Lockfile drift in CI"),
        (["Rust rewrite"], None),
        (["Lockfile drift on Linux", "Rust lockfile drift"], "Rust lockfile drift"),
        (["Rust lockfile tooling", "Lockfile drift in CI"], "Lockfile drift in CI"),
    ],
)
async def test_query_first_headline(titles, expected):
    def fixture(request):
        if request.url.path == "/search/issues":
            base = provider(request).json()["items"][0]
            items = [
                dict(
                    base,
                    id=i,
                    title=title,
                    body=(
                        "Rust " * 200 + "Python lockfile drift in passing"
                        if "rewrite" in title.lower()
                        else "Build fails in CI with version problems"
                    ),
                )
                for i, title in enumerate(titles, 1)
            ]
            return httpx.Response(
                200, json=dict(total_count=len(items), items=items, incomplete_results=False)
            )
        return httpx.Response(
            200, json={"hits": [], "items": [], "total_count": 0, "incomplete_results": False}
        )

    result = await InvestigationRuntime(
        web_search=False, transports=lambda _: httpx.MockTransport(fixture)
    ).investigate(
        InvestigationRequest(
            mode="beforelife",
            objective="python lockfile drift",
            preferences={"interests": ["Rust"]},
            budget={"max_candidates": 1},
        ),
        persist=False,
    )
    if expected:
        assert result.beforelife_assessment.primary_cluster.canonical_title == expected
    else:
        assert not result.beforelife_assessment
        assert result.verdict not in ("build", "prototype")
        assert "sufficiently relevant" in result.model_dump_json()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("issues", "interest", "expected"),
    [
        ([("Lockfile error", "Lockfile drift fails in CI.")], None, "Lockfile error"),
        ([("Broken CI", "Python lockfile drift fails in CI.")], None, "Broken CI"),
        ([("Broken CI", "Workaround for LOCKFILE-drift requires Rust.")], "Rust", "Broken CI"),
        ([("Theme", "Palette fails to load. See lockfile notes.")], None, None),
        ([("Theme", "Palette fails to load.")], None, None),
        ([("Rust theme", "Rust palette fails to load.")], "Rust", None),
        ([("Broken CI", "Python lockfile drift")], None, None),
        ([("Broken CI", "Lockfile fails to load. Clock drift detected.")], None, None),
        (
            [("CI", "Lockfile drift fails in Rust."), ("Lockfile sync", "Details pending.")],
            "Rust",
            "Lockfile sync",
        ),
        (
            [
                ("First build", "Lockfile drift fails."),
                ("Other build", "Lockfile drift fails in Rust."),
            ],
            "Rust",
            "Other build",
        ),
    ],
)
async def test_objective_qualification(issues, interest, expected):
    def fixture(request):
        if request.url.path != "/search/issues":
            return httpx.Response(200, json={"hits": [], "items": [], "total_count": 0})
        rows = provider(request).json()["items"]
        items = [
            dict(row, title=title, body=body)
            for row, (title, body) in zip(rows, issues, strict=False)
        ]
        return httpx.Response(
            200, json=dict(total_count=len(items), items=items, incomplete_results=False)
        )

    result = await InvestigationRuntime(
        web_search=False, transports=lambda _: httpx.MockTransport(fixture)
    ).investigate(
        InvestigationRequest(
            mode="beforelife",
            objective="python lockfile drift",
            preferences=DiscoveryPreferences(interests=[interest]) if interest else None,
            budget={"max_candidates": 1},
        ),
        persist=False,
    )
    if expected:
        assert result.beforelife_assessment.primary_cluster.canonical_title == expected
        assert len(result.evidence) == 1
    else:
        assert result.beforelife_assessment is None
        assert not result.evidence
        assert result.confidence == "insufficient"


def test_cluster_alignment_before_volume():
    from reexist.beforelife.clustering.clusterer import ProblemClusterer
    from reexist.beforelife.discovery.models import ProblemObservation

    record = problem_result().evidence[0]
    rows = [
        ProblemObservation(
            title=title,
            strategy="github_issue",
            problem_description=title + " causes errors",
            source_evidence=record.model_copy(
                update={"evidence_id": str(i), "source_url": f"https://example.org/{i}"}
            ),
        )
        for i, title in enumerate(
            ["Lockfile parser truncation", "Lockfile parser corruption", "Lockfile drift"]
        )
    ]
    groups = ProblemClusterer().cluster(rows, objective="python lockfile drift")
    assert groups[0].cluster.canonical_title == "Lockfile drift"


@pytest.mark.parametrize("topic", ["game", "games", "video-games", "Video_Games"])
def test_repository_topic_aliases(topic):
    from reexist.discovery.preferences import exclusion

    assert exclusion(PREFS, "org/tool", "", [topic])[0]
    assert not exclusion(PREFS, "org/tool", topic, ["game-theory"])[0]
    assert exclusion(PREFS, "org/tool", "gaming", [])[1].startswith("Uncertain")


@pytest.mark.parametrize("ignore", [False, True])
def test_cli_exclusion_merge(tmp_path, monkeypatch, ignore):
    from reexist.cli.app import run_cli
    from reexist.memory import SQLiteDatabase
    from reexist.memory.profile import get_profile

    path = tmp_path / "local.db"
    base = ["--db-path", str(path), "--json"]
    assert (
        run_cli(
            [
                *base,
                "profile",
                "set",
                "--exclude-domain",
                "Gaming",
                "--exclude-domain",
                "video-games",
                "--exclude-opportunity",
                "org/tool",
                "--language",
                "Python",
            ]
        )
        == 0
    )
    calls = []

    def capture(args, *, github, request):
        calls.append(request.preferences)
        return 0

    monkeypatch.setattr("reexist.cli.app._handle_research", capture)
    flags = ["--no-saved-exclusions"] if ignore else []
    assert (
        run_cli(
            [
                *base,
                "explore",
                "CI tools",
                "--exclude-domain",
                "video games",
                "--exclude-domain",
                "CI",
                "--exclude-domain",
                "ci",
                "--language",
                "Rust",
                *flags,
            ]
        )
        == 0
    )
    prefs = calls[0]
    assert prefs.excluded_domains == (
        ["video games", "CI"] if ignore else ["Gaming", "video-games", "CI"]
    )
    assert prefs.excluded_opportunities == ([] if ignore else ["org/tool"])
    assert prefs.languages == ["Rust"]
    db = SQLiteDatabase(path)
    try:
        saved = get_profile(db)
        assert saved.excluded_domains == ["Gaming", "video-games"]
        assert saved.excluded_opportunities == ["org/tool"]
        assert saved.languages == ["Python"]
    finally:
        db.close()


def test_summary_paragraphs_escape_controls(capsys):
    from reexist.cli.product import show_result

    result = problem_result()
    result.summary = "First paragraph\n\nSecond paragraph\nEscape\x1b[2J\r\u202e"
    show_result(result, json_output=False)
    output = capsys.readouterr().out
    assert "First paragraph\n\nSecond paragraph\n" in output
    assert r"Escape\u001b[2J\u000d\u202e" in output
    assert r"\u000a" not in output


@pytest.mark.parametrize(
    ("complete", "supported", "state"),
    [(False, True, "insufficient"), (True, True, "eligible"), (True, False, "insufficient")],
)
def test_strategy_rationale_matches_state(complete, supported, state):
    from reexist.agent.strategy_assessments import evaluate_strategies
    from reexist.models import InvestigationStatus, OpportunityVerdict

    source = problem_result()
    positive = "Demand supports a new implementation."
    before = source.model_copy(
        update={
            "status": InvestigationStatus.COMPLETED if complete else InvestigationStatus.PARTIAL,
            "opportunity_verdict": OpportunityVerdict(
                verdict="build",
                rationale=positive,
                confidence="moderate",
                key_evidence_refs=[source.evidence[0].to_reference()] if supported else [],
            ),
        }
    )
    build = next(a for a in evaluate_strategies(source, before, source) if a.strategy == "build")
    assert build.applicability == state
    assert (positive in build.rationale) == (state == "eligible")
    if not complete:
        assert "partial" in build.rationale.lower()
    if not supported:
        assert "evidence" in build.rationale.lower()
