"""Evaluate a relevant dormant implementation through AFTERLIFE."""

from collections.abc import Awaitable, Callable, Iterable

from reexist.models import InvestigationMode, InvestigationRequest, InvestigationResult
from reexist.models.cross_lifecycle import OpportunityRelationship, RelationshipStatus
from reexist.models.enums import MaintenanceStatus

_RECOVERY_STATES = {
    MaintenanceStatus.ARCHIVED,
    MaintenanceStatus.POTENTIALLY_DORMANT,
    MaintenanceStatus.DISCONTINUED,
}


async def investigate_recovery_candidate(
    request: InvestigationRequest,
    relationships: Iterable[OpportunityRelationship],
    investigate: Callable[[InvestigationRequest], Awaitable[InvestigationResult]],
) -> InvestigationResult | None:
    """Use the caller's allocation to inspect one relevant dormant candidate."""
    relationship = next(
        (
            item
            for item in relationships
            if item.status is RelationshipStatus.CONFIRMED
            and item.implementation.maintenance in _RECOVERY_STATES
        ),
        None,
    )
    if relationship is None:
        return None
    child = request.model_copy(
        update={
            "mode": InvestigationMode.AFTERLIFE,
            "target_repository": relationship.implementation.repository,
            "budget": request.budget.model_copy(update={"max_candidates": 1}),
        }
    )
    return await investigate(child)
