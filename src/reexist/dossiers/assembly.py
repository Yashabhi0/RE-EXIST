"""Deterministic projection from investigation products to a dossier."""

from __future__ import annotations

from typing import Literal

from reexist.afterlife.investigation.models import AfterlifeInvestigationOutput
from reexist.beforelife.pipeline import BeforelifeInvestigationOutput
from reexist.dossiers.creation import assemble_creation
from reexist.dossiers.models import (
    DossierComparison,
    DossierDiagnostic,
    DossierFinding,
    DossierRecommendation,
    OpportunityDossier,
)
from reexist.dossiers.recovery import assemble_recovery
from reexist.models import ClaimEpistemicStatus, InvestigationMode, InvestigationResult
from reexist.models.enums import InvestigationStatus

_COMBINED_MODES = {InvestigationMode.EXPLORE, InvestigationMode.COMPARE}


def _comparison(result: InvestigationResult) -> DossierComparison | None:
    if result.mode not in _COMBINED_MODES:
        return None
    coverage: Literal["incomplete", "both_foundations_completed", "unreported"]
    if result.status is not InvestigationStatus.COMPLETED or result.partial_info.is_partial:
        coverage = "incomplete"
    elif {"BEFORELIFE", "AFTERLIFE"} <= set(result.partial_info.completed_stages):
        coverage = "both_foundations_completed"
    else:
        coverage = "unreported"
    return DossierComparison(
        coverage=coverage,
        synthesis=result.comparison_synthesis,
        relationships=result.cross_lifecycle,
        strategies=result.strategy_assessments,
    )


def _recommendation(result: InvestigationResult) -> DossierRecommendation | None:
    if result.opportunity_verdict is not None:
        assessment = result.opportunity_verdict
        return DossierRecommendation(
            strategy=assessment.verdict,
            basis="shared_agent",
            rationale=assessment.rationale,
            assessment=assessment,
        )
    if result.verdict is None:
        return None
    return DossierRecommendation(
        strategy=result.verdict,
        basis="preliminary",
        rationale=result.verdict_rationale,
    )


def _next_actions(result: InvestigationResult, unknowns: list[str]) -> list[str]:
    actions: list[str] = []
    if result.status is not InvestigationStatus.COMPLETED or result.partial_info.is_partial:
        actions.append(
            "Review the incomplete investigation stages before committing to a strategy."
        )
    if result.feasibility is not None:
        actions.extend(f"Resolve blocker: {blocker}" for blocker in result.feasibility.blockers)
    actions.extend(
        risk.mitigation for risk in result.risks if risk.is_blocker and risk.mitigation is not None
    )
    actions.extend(f"Verify: {issue}" for issue in unknowns[:3])
    return list(dict.fromkeys(actions))


def _validate_details(
    result: InvestigationResult,
    mode: InvestigationMode,
    request_id: str,
    investigation_id: str,
) -> None:
    if result.mode is not mode and result.mode not in _COMBINED_MODES:
        raise ValueError("Foundation details do not apply to this investigation mode.")
    if request_id != result.request_id or (
        result.mode is mode and investigation_id != result.investigation_id
    ):
        raise ValueError("Foundation details must belong to this investigation.")


def assemble_dossier(
    result: InvestigationResult,
    *,
    objective: str | None = None,
    target_repository: str | None = None,
    beforelife_details: BeforelifeInvestigationOutput | None = None,
    afterlife_details: AfterlifeInvestigationOutput | None = None,
) -> OpportunityDossier:
    """Assemble a report from published findings without running research or scoring."""
    feasibility = result.feasibility
    assessment = result.beforelife_assessment
    if beforelife_details is not None:
        _validate_details(
            result,
            InvestigationMode.BEFORELIFE,
            beforelife_details.request_id,
            beforelife_details.investigation_id,
        )
        if assessment is None:
            assessment = beforelife_details.assessment
    creation = assemble_creation(result, beforelife_details)
    if afterlife_details is not None:
        _validate_details(
            result,
            InvestigationMode.AFTERLIFE,
            afterlife_details.request_id,
            afterlife_details.investigation_id,
        )
    assumptions = list(assessment.key_assumptions) if assessment else []
    if creation and creation.mvp:
        assumptions.extend(creation.mvp.assumptions)
    reported_assumptions = [
        DossierFinding(label="Reported assumption", detail=item)
        for item in dict.fromkeys(assumptions)
    ]
    opportunity_id = (
        assessment.opportunity_id
        if result.mode is InvestigationMode.BEFORELIFE and assessment is not None
        else result.investigation_id
    )
    unknowns = list(
        dict.fromkeys(
            [
                *result.unknowns,
                *(feasibility.unknown_factors if feasibility else ()),
            ]
        )
    )
    return OpportunityDossier(
        investigation_id=result.investigation_id,
        request_id=result.request_id,
        opportunity_id=opportunity_id,
        mode=result.mode,
        status=result.status,
        objective=objective,
        target_repository=target_repository,
        pr_repositories=result.pr_repositories,
        executive_summary=result.summary,
        started_at=result.started_at,
        completed_at=result.completed_at,
        partial_info=result.partial_info,
        recommendation=_recommendation(result),
        confidence=result.confidence,
        confidence_assessment=result.confidence_assessment,
        opportunity_score=result.opportunity_score,
        score_breakdown=result.score_breakdown,
        feasibility=feasibility,
        alternatives=result.alternatives,
        risks=result.risks,
        assumptions=reported_assumptions
        + [
            DossierFinding(
                label="Unverified assumption",
                detail=record.claim,
                evidence_refs=[record.to_reference()],
            )
            for record in result.evidence
            if record.epistemic_status is ClaimEpistemicStatus.UNVERIFIED_ASSUMPTION
        ],
        unknowns=unknowns,
        next_actions=_next_actions(result, unknowns),
        evidence=result.evidence,
        diagnostics=[
            DossierDiagnostic(code=error.code, component=error.component, retryable=error.retryable)
            for error in result.errors
        ],
        creation=creation,
        recovery=assemble_recovery(result, afterlife_details, target_repository),
        comparison=_comparison(result),
    ).model_copy(deep=True)
