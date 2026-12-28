import pytest

from reexist.afterlife.discovery.models import DiscoveryIntent, DiscoveryRequest, DiscoveryResult
from reexist.agent.repository_search import ProblemRepositorySearch, validated_problem
from reexist.models import EvidenceRecord, InvestigationRequest, InvestigationResult
from reexist.models.beforelife import OpportunityAssessment


def problem_result() -> InvestigationResult:
    evidence = EvidenceRecord(
        evidence_id="problem",
        investigation_id="run",
        source_url="https://github.com/example/project/issues/1",
        source_type="github_issue",
        claim="Lockfile drift interrupts reproducible builds.",
        extract="We cannot reproduce the CI build when lockfiles diverge.",
    )
    assessment = OpportunityAssessment.model_validate(
        {
            "primary_cluster": {
                "cluster_id": "lockfiles",
                "canonical_title": "Detect lockfile drift",
                "summary": "Identify inconsistent lockfiles before running a build.",
                "member_problem_ids": ["drift"],
                "independent_source_count": 1,
            },
            "demand": {
                "cluster_id": "lockfiles",
                "independent_reports": 1,
                "evidence_diversity_count": 1,
                "recency_summary": "Current issue",
                "is_unresolved": True,
                "demand_signal_strength": "low",
                "demand_rationale": "Reports an unresolved workflow failure.",
                "supporting_evidence_refs": [evidence.to_reference()],
            },
            "competitors": {"market_saturation_summary": "Alternatives require review."},
        }
    )
    return InvestigationResult(
        request_id="run",
        mode="beforelife",
        status="partial",
        summary="Primary problem identified.",
        partial_info={"is_partial": True},
        beforelife_assessment=assessment,
        evidence=[evidence],
    )


@pytest.mark.asyncio
async def test_repository_search_uses_validated_problem_and_allocation() -> None:
    request = InvestigationRequest(
        mode="explore",
        objective="Developer tooling",
        languages=["Rust"],
        budget={"max_requests": 5, "max_candidates": 2},
    )
    problem = validated_problem(problem_result())
    assert problem is not None

    async def discover(query: DiscoveryRequest) -> DiscoveryResult:
        assert query.objective == problem.cluster.summary
        assert query.domain == "Detect lockfile drift"
        assert query.filters.languages == ["Rust"]
        assert query.filters.ecosystem is None
        assert query.intent is DiscoveryIntent.BROAD
        assert query.request_budget == 5
        assert query.max_candidates == 2
        return DiscoveryResult(investigation_id=query.investigation_id, unknowns=["No results"])

    assert (await ProblemRepositorySearch(discover).search(request, problem)).unknowns == [
        "No results"
    ]


def test_missing_demand_sources_do_not_trigger_repository_search() -> None:
    assert validated_problem(problem_result().model_copy(update={"evidence": []})) is None


def test_repository_relevance_requires_documented_capability() -> None:
    from reexist.afterlife.discovery.models import DiscoveryCandidate
    from reexist.agent.repository_relationships import assess_repository_relationship
    from reexist.intelligence.github.models import GitHubFileContent
    from reexist.models.cross_lifecycle import RelationshipStatus

    problem = validated_problem(problem_result())
    assert problem is not None
    candidate = DiscoveryCandidate.model_validate(
        {
            "repository": {
                "id": 1,
                "owner": "org",
                "name": "detect-lockfile-drift",
                "full_name": "org/detect-lockfile-drift",
                "html_url": "https://github.com/org/detect-lockfile-drift",
                "default_branch": "main",
                "created_at": "2020-01-01T00:00:00Z",
                "updated_at": "2021-01-01T00:00:00Z",
            }
        }
    )
    relationship, _ = assess_repository_relationship(problem, candidate, investigation_id="run")
    assert relationship.status is RelationshipStatus.PLAUSIBLE

    readme = GitHubFileContent.model_validate(
        {
            "name": "README.md",
            "path": "README.md",
            "sha": "abcdef0",
            "size": 80,
            "type": "file",
            "html_url": "https://github.com/org/detect-lockfile-drift/blob/main/README.md",
            "decoded_text": "This tool can detect lockfile drift before deployment.",
        }
    )
    relationship, records = assess_repository_relationship(
        problem, candidate, investigation_id="run", readme=readme
    )
    assert relationship.status is RelationshipStatus.CONFIRMED
    assert relationship.evidence_refs == [records[0].to_reference()]

    for text in (
        "This tool can store lockfiles. It cannot detect lockfile drift.",
        "This tool can detect lockfile drift only in a future release.",
    ):
        unsupported, _ = assess_repository_relationship(
            problem,
            candidate,
            investigation_id="run",
            readme=readme.model_copy(update={"decoded_text": text}),
        )
        assert unsupported.status is RelationshipStatus.PLAUSIBLE


@pytest.mark.asyncio
async def test_explore_shares_soft_preferences():
    request = InvestigationRequest(
        mode="explore",
        objective="Developer tooling",
        preferences={"languages": ["Rust"], "domains": ["CI"]},
    )

    async def discover(query):
        assert query.preferences == request.preferences
        assert query.filters.languages == []
        return DiscoveryResult(investigation_id=query.investigation_id)

    await ProblemRepositorySearch(discover).search(request, validated_problem(problem_result()))
