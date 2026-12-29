from contextlib import asynccontextmanager

import pytest
from test_repository_search import problem_result

from reexist.agent.cross_lifecycle_research import LinkedDiscovery
from reexist.agent.orchestrator import AgentOrchestrator
from reexist.models import InvestigationRequest, InvestigationResult, UnifiedVerdict
from reexist.models.cross_lifecycle import CrossLifecycleDiscovery, OpportunityRelationship


@pytest.mark.asyncio
async def test_explore_follows_problem_into_recovery_and_preserves_comparison() -> None:
    request = InvestigationRequest(mode="explore", objective="Reproducible builds")
    events: list[tuple[str, str | None]] = []
    candidate_allocations: dict[str, int] = {}
    problem = problem_result()
    record = problem.evidence[0]

    class Beforelife:
        async def investigate(self, child) -> InvestigationResult:
            assert child.objective == request.objective
            events.append(("problem", child.target_repository))
            return problem

    class RepositoryResearch:
        async def discover(self, child, validated) -> LinkedDiscovery:
            assert child.objective == request.objective
            events.append(("search", validated.cluster.canonical_title))
            relationship = OpportunityRelationship.model_validate(
                {
                    "direction": "problem_to_repository",
                    "problem_description": validated.cluster.summary,
                    "implementation": {
                        "repository": "org/dormant",
                        "url": "https://github.com/org/dormant",
                        "maintenance": "archived",
                    },
                    "status": "confirmed",
                    "rationale": "Repository documentation identifies the workflow.",
                    "evidence_refs": [record.to_reference()],
                }
            )
            return LinkedDiscovery(CrossLifecycleDiscovery(relationships=[relationship]))

    class Afterlife:
        async def investigate(self, child, *, on_details) -> InvestigationResult:
            assert child.objective == request.objective
            events.append(("recovery", child.target_repository))
            return InvestigationResult.model_validate(
                {
                    "request_id": child.request_id,
                    "mode": "afterlife",
                    "status": "partial",
                    "summary": "Licensing could not be established.",
                    "partial_info": {"is_partial": True},
                }
            )

    @asynccontextmanager
    async def beforelife_factory(_request):
        candidate_allocations["problem"] = _request.budget.max_candidates
        yield Beforelife()

    @asynccontextmanager
    async def afterlife_factory(_request):
        candidate_allocations["recovery"] = _request.budget.max_candidates
        yield Afterlife()

    @asynccontextmanager
    async def linked_factory(_request):
        candidate_allocations["implementations"] = _request.budget.max_candidates
        yield RepositoryResearch()

    result = await AgentOrchestrator().investigate(
        request,
        beforelife_factory=beforelife_factory,
        afterlife_factory=afterlife_factory,
        linked_factory=linked_factory,
    )
    assert events == [
        ("problem", None),
        ("search", "Detect lockfile drift"),
        ("recovery", "org/dormant"),
    ]
    assert result.cross_lifecycle is not None
    assert candidate_allocations["problem"] + candidate_allocations["implementations"] == (
        request.budget.max_candidates
    )
    assert candidate_allocations["recovery"] == 1
    assert {item.strategy for item in result.strategy_assessments} == set(UnifiedVerdict)
    assert result.verdict is UnifiedVerdict.INVESTIGATE
