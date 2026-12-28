"""Search for implementations from an evidence-backed BEFORELIFE problem."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from reexist.afterlife.discovery.models import (
    DiscoveryIntent,
    DiscoveryRequest,
    DiscoveryResult,
    RepositoryFilter,
)
from reexist.evidence.references import EvidenceIndex
from reexist.models import ConfidenceLevel, InvestigationRequest, InvestigationResult
from reexist.models.cross_lifecycle import ValidatedProblem


def validated_problem(result: InvestigationResult) -> ValidatedProblem | None:
    """Select the primary unresolved problem when current findings support it."""
    assessment = result.beforelife_assessment
    if assessment is None:
        return None
    demand = assessment.demand
    if (
        demand.is_unresolved is not True
        or demand.demand_signal_strength is ConfidenceLevel.INSUFFICIENT
        or demand.cluster_id != assessment.primary_cluster.cluster_id
    ):
        return None
    index = EvidenceIndex(result.evidence)
    if not any(index.resolve(ref) for ref in demand.supporting_evidence_refs):
        return None
    return ValidatedProblem(cluster=assessment.primary_cluster, demand=demand)


class ProblemRepositorySearch:
    """Use the repository discovery service without establishing relevance from its ranking."""

    def __init__(self, discover: Callable[[DiscoveryRequest], Awaitable[DiscoveryResult]]) -> None:
        self._discover = discover

    async def search(
        self,
        request: InvestigationRequest,
        problem: ValidatedProblem,
        *,
        intent: DiscoveryIntent = DiscoveryIntent.BROAD,
    ) -> DiscoveryResult:
        return await self._discover(
            DiscoveryRequest(
                investigation_id=request.request_id,
                objective=problem.cluster.summary[:2000],
                search_objective=request.objective[:2000],
                domain=problem.cluster.canonical_title[:200],
                intent=intent,
                preferences=request.preferences,
                filters=RepositoryFilter(
                    languages=request.languages,
                    ecosystem=None,
                    allow_forks=None,
                ),
                max_candidates=request.budget.max_candidates,
                request_budget=min(request.budget.max_requests, 500),
                reference_date=request.created_at.date(),
            )
        )
