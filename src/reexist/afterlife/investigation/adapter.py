"""Adapter mapping AFTERLIFE outputs into the shared InvestigationResult contract."""

from __future__ import annotations

from reexist.afterlife.history import ForkClassification
from reexist.afterlife.investigation.evidence import aggregate_evidence
from reexist.afterlife.investigation.models import AfterlifeInvestigationOutput
from reexist.models import (
    AlternativeSolution,
    ConfidenceLevel,
    InvestigationRequest,
    InvestigationResult,
    InvestigationStatus,
    PartialResultInfo,
    UnifiedVerdict,
    utc_now,
)


def to_shared_investigation_result(
    request: InvestigationRequest,
    output: AfterlifeInvestigationOutput,
) -> InvestigationResult:
    """Adapt AfterlifeInvestigationOutput into shared InvestigationResult without fake scores."""
    primary = output.candidate_reports[0] if output.candidate_reports else None

    feasibility = primary.recovery.to_shared_feasibility() if primary and primary.recovery else None
    risks = primary.recovery.to_shared_risks() if primary and primary.recovery else []

    alternatives: list[AlternativeSolution] = []
    if primary and primary.history:
        for fork in primary.history.successors.candidates:
            if fork.classification in {
                ForkClassification.EXPLICIT_SUCCESSOR,
                ForkClassification.POTENTIALLY_MAINTAINED_FORK,
            }:
                alternatives.append(
                    AlternativeSolution(
                        name=fork.full_name,
                        url=fork.html_url,
                        maintenance_status=fork.maintenance_status,
                        summary=fork.rationale,
                        evidence_refs=fork.evidence_refs,
                    )
                )

    evidence, _ = aggregate_evidence(
        output.evidence,
        *(rep.evidence for rep in output.candidate_reports),
    )

    verdict: UnifiedVerdict | None = None
    verdict_rationale: str | None = None
    status = output.status
    partial_info = output.partial_info
    if status == InvestigationStatus.COMPLETED:
        if primary and primary.recovery:
            rec_opt = next(
                (opt for opt in primary.recovery.strategy_options if opt.recommended),
                None,
            )
            verdict = rec_opt.strategy if rec_opt else None
        if verdict is None:
            status = InvestigationStatus.PARTIAL
            partial_info = PartialResultInfo(
                is_partial=True,
                completed_stages=partial_info.completed_stages,
                incomplete_stages=[*partial_info.incomplete_stages, "recommendation"],
                reason="The available investigation findings did not produce a recommendation.",
                budget_exhausted=partial_info.budget_exhausted,
            )
        else:
            recovery = primary.recovery if primary is not None else None
            if recovery is not None and recovery.is_preliminary:
                verdict_rationale = recovery.preliminary_rationale or (
                    "Preliminary AFTERLIFE recommendation pending shared scoring and agent review."
                )
            else:
                verdict_rationale = (
                    recovery.preliminary_rationale
                    if recovery is not None and recovery.preliminary_rationale
                    else "AFTERLIFE recommendation pending shared scoring and agent review."
                )

    summary_parts = [f"AFTERLIFE investigation ({status.value})"]
    if primary is not None:
        summary_parts.append(f"primary={primary.repository}")
        if primary.dormancy is not None:
            summary_parts.append(f"maintenance={primary.dormancy.status.value}")
        if primary.demand is not None:
            summary_parts.append(f"demand={primary.demand.status.value}")
        if primary.recovery is not None:
            summary_parts.append(f"feasibility={primary.recovery.feasibility_status.value}")

    completed_at = output.completed_at
    if status == InvestigationStatus.COMPLETED and completed_at is None:
        completed_at = utc_now()

    return InvestigationResult(
        investigation_id=output.investigation_id,
        request_id=request.request_id,
        mode=request.mode,
        status=status,
        summary="; ".join(summary_parts) + ".",
        verdict=verdict,
        verdict_rationale=verdict_rationale,
        confidence=ConfidenceLevel.INSUFFICIENT,
        opportunity_score=None,
        feasibility=feasibility,
        alternatives=alternatives,
        risks=risks,
        evidence=evidence,
        pr_repositories={
            item.evidence_id: item.metadata.community_or_repo
            for item in evidence
            if item.source_type == "github_pr" and item.metadata and item.metadata.community_or_repo
        },
        historical_demand_ids=sorted(
            set(output.checkpoint_historical_ids)
            | {
                evidence_id
                for report in output.candidate_reports
                if report.demand
                for evidence_id in report.demand.historical_evidence_ids
            }
        ),
        unknowns=list(output.unknowns),
        errors=list(output.errors),
        partial_info=partial_info,
        started_at=output.started_at,
        completed_at=completed_at,
    )
