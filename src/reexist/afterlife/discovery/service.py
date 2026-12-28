"""Reusable AFTERLIFE repository discovery service."""

from __future__ import annotations

from reexist.afterlife.discovery.collector import collect_candidates
from reexist.afterlife.discovery.models import DiscoveryRequest, DiscoveryResult
from reexist.afterlife.discovery.prioritizer import filter_and_prioritize_candidates
from reexist.afterlife.discovery.strategies import build_search_strategies
from reexist.intelligence.github import GitHubClient
from reexist.models import PartialResultInfo


class RepositoryDiscoveryService:
    """Orchestrates bounded repository candidate discovery, filtering, and prioritization."""

    def __init__(self, client: GitHubClient) -> None:
        self._client = client

    async def discover(self, request: DiscoveryRequest) -> DiscoveryResult:
        """Discover, deduplicate, filter, and prioritize repository candidates."""
        strategies = build_search_strategies(request)
        raw_candidates, diagnostics, errors, unknowns = await collect_candidates(
            self._client,
            request,
            strategies,
        )
        accepted, rejected = filter_and_prioritize_candidates(raw_candidates, request)

        unknowns.extend(
            reason
            for candidate in accepted
            for reason in candidate.priority_reasons
            if reason.startswith("Warning: explicitly selected")
        )
        updated_diag = diagnostics.model_copy(update={"filtered_out_count": len(rejected)})

        is_partial = bool(
            errors
            or updated_diag.budget_exhausted
            or updated_diag.incomplete_searches
            or updated_diag.search_cap_hit
        )
        completed_stages = ["strategy_planning", "candidate_collection", "filtering_prioritization"]
        incomplete_stages = (
            ["complete_search_coverage"]
            if (errors or updated_diag.budget_exhausted or updated_diag.incomplete_searches)
            else []
        )

        warnings_summary = "; ".join(updated_diag.warnings)
        if len(warnings_summary) > 500:
            warnings_summary = f"{warnings_summary[:497]}..."

        return DiscoveryResult(
            investigation_id=request.investigation_id,
            intent=request.intent,
            preferences=request.preferences,
            candidates=accepted,
            rejected_candidates=rejected,
            diagnostics=updated_diag,
            errors=errors,
            partial_info=PartialResultInfo(
                is_partial=is_partial,
                completed_stages=completed_stages,
                incomplete_stages=incomplete_stages,
                reason=warnings_summary or None,
                budget_exhausted=updated_diag.budget_exhausted,
            ),
            unknowns=unknowns,
        )
