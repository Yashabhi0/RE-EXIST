"""Provisional deterministic suitability rubric from PRD section 14."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

from reexist.evidence.references import EvidenceIndex
from reexist.models import (
    DEFAULT_SCORE_WEIGHTS,
    ConfidenceLevel,
    EvidenceRecord,
    EvidenceReference,
    FeasibilityStatus,
    InvestigationResult,
    ScoreBreakdown,
    ScoreDimension,
    SourceType,
)
from reexist.models.evidence import is_bot_login, valid_pr_evidence
from reexist.scoring.evidence import independent_records

_DEMAND_SOURCES = {
    SourceType.GITHUB_ISSUE,
    SourceType.GITHUB_PR,
    SourceType.GITHUB_DISCUSSION,
    SourceType.FORUM,
}
_DEMAND = re.compile(
    r"\b(still using|using in production|need this|feature request|please add|"
    r"compatibility|broken on|fails on|support for|workaround)\b",
    re.IGNORECASE,
)
_DECLINE = re.compile(r"\b(obsolete|no longer needed|superseded|declining demand)\b", re.IGNORECASE)
_MAINTENANCE_RISK = re.compile(
    r"\b(maintenance burden|deprecated runtime|abandoned dependency|ecosystem decline)\b",
    re.IGNORECASE,
)
_FEASIBILITY_SCORES = {
    FeasibilityStatus.FEASIBLE: 90,
    FeasibilityStatus.CONDITIONALLY_FEASIBLE: 65,
    FeasibilityStatus.INFEASIBLE: 15,
}


@dataclass(frozen=True)
class _Dimension:
    value: int | None
    rationale: str
    references: tuple[EvidenceReference, ...] = ()


def _linked(references: Iterable[EvidenceReference], result: InvestigationResult) -> str:
    index = EvidenceIndex(result.evidence)
    ids = list(dict.fromkeys(ref.evidence_id for ref in references if index.resolve(ref)))
    return f" Evidence: {', '.join(ids[:8])}." if ids else ""


def _is_eligible_demand_record(item: EvidenceRecord, result: InvestigationResult) -> bool:
    if item.source_type not in _DEMAND_SOURCES:
        return False
    metadata = item.metadata
    if item.source_type is SourceType.GITHUB_PR:
        target = result.pr_repositories.get(item.evidence_id)
        if not target or not valid_pr_evidence(item, target):
            return False
    if metadata and (metadata.author_is_bot or is_bot_login(metadata.author_handle)):
        return False
    if item.source_type in {SourceType.GITHUB_ISSUE, SourceType.GITHUB_PR} and (
        item.evidence_id.startswith(("gh-issue-", "gh-pr-"))
        or urlsplit(str(item.source_url)).hostname == "github.com"
    ):
        return bool(metadata and metadata.author_handle and metadata.author_is_bot is False)
    return True


def _demand_records(
    result: InvestigationResult,
) -> tuple[list[EvidenceRecord], list[EvidenceRecord]]:
    relevant = [
        item
        for item in result.evidence
        if _is_eligible_demand_record(item, result)
        and item.evidence_id not in result.historical_demand_ids
        and (_DEMAND.search(f"{item.claim} {item.extract}") or _DECLINE.search(item.claim))
    ]
    return (
        independent_records(
            item
            for item in relevant
            if not item.is_contradictory and not _DECLINE.search(f"{item.claim} {item.extract}")
        ),
        independent_records(
            item
            for item in relevant
            if item.is_contradictory or _DECLINE.search(f"{item.claim} {item.extract}")
        ),
    )


def _demand(result: InvestigationResult) -> _Dimension:
    assessment = result.beforelife_assessment
    if assessment is not None:
        demand = assessment.demand
        refs = tuple([*demand.supporting_evidence_refs, *demand.contradictory_evidence_refs])
        strength = {
            ConfidenceLevel.HIGH: 90,
            ConfidenceLevel.MODERATE: 75,
            ConfidenceLevel.LOW: 55,
        }.get(demand.demand_signal_strength)
        if strength is not None and demand.supporting_evidence_refs:
            if demand.contradictory_evidence_refs:
                return _Dimension(
                    min(strength, 60), "Demand evidence includes counter-reports.", refs
                )
            latest = demand.latest_evidence_at
            if latest is not None and (result.started_at - latest).days > 730:
                strength = max(50, strength - 10)
            return _Dimension(strength, "Foundation demand assessment and recency band.", refs)
    positive, negative = _demand_records(result)
    refs = tuple(item.to_reference() for item in [*positive, *negative])
    recent = [
        item
        for item in positive
        if item.published_at is not None
        and 0 <= (result.started_at - item.published_at).days <= 730
    ]
    if positive and negative:
        return _Dimension(55, "Surviving usage signals coexist with demand counterevidence.", refs)
    if negative:
        return _Dimension(25, "Direct demand counterevidence was observed.", refs)
    if positive:
        value = 85 if len(recent) >= 3 else 75 if len(recent) >= 2 else 60
        return _Dimension(value, "Independent community demand signals and known recency.", refs)
    return _Dimension(None, "No attributable demand signal was available.")


def _competition(result: InvestigationResult) -> tuple[_Dimension, _Dimension]:
    assessment = result.beforelife_assessment
    competitors = assessment.competitors if assessment else None
    alternatives = result.alternatives
    gap_refs = tuple(ref for item in alternatives if item.gaps for ref in item.evidence_refs)
    if competitors:
        if competitors.existing_solutions_sufficient is True:
            return (
                _Dimension(
                    20,
                    "The foundation verified adequate alternatives.",
                    tuple(competitors.evidence_refs),
                ),
                _Dimension(
                    25,
                    "Adequate alternatives limit differentiation.",
                    tuple(competitors.evidence_refs),
                ),
            )
        if competitors.defensible_gaps:
            refs = tuple(competitors.evidence_refs) or gap_refs
            return (
                _Dimension(85, "The foundation documented unmet needs and competitive gaps.", refs),
                _Dimension(85, "The foundation identified defensible differentiation.", refs),
            )
    if any(item.gaps for item in alternatives):
        return (
            _Dimension(75, "Evaluated alternatives have documented gaps.", gap_refs),
            _Dimension(70, "Documented gaps suggest room for differentiation.", gap_refs),
        )
    if assessment and assessment.demand.is_unresolved is True:
        return (
            _Dimension(
                70,
                "The demand assessment identifies an unresolved problem.",
                tuple(assessment.demand.supporting_evidence_refs),
            ),
            _Dimension(None, "Competitive differentiation was not established."),
        )
    return (
        _Dimension(None, "The available alternatives do not establish an unmet need."),
        _Dimension(None, "Competitive differentiation was not established."),
    )


def _feasibility(result: InvestigationResult) -> tuple[_Dimension, _Dimension]:
    assessment = result.beforelife_assessment
    technical = result.feasibility or (assessment.feasibility if assessment else None)
    if technical is None:
        technical_dimension = _Dimension(None, "Technical feasibility is unassessed.")
    else:
        technical_dimension = _Dimension(
            _FEASIBILITY_SCORES.get(technical.status),
            f"Foundation technical assessment: {technical.status.value.replace('_', ' ')}.",
            tuple(technical.evidence_refs),
        )
    estimate = technical.estimated_effort if technical else None
    if estimate is None and assessment and assessment.mvp_plan:
        estimate = assessment.mvp_plan.estimated_complexity
    match = re.search(
        r"(\d+)(?:\s*[-\u2013]\s*(\d+))?\s*(\+)?\s*(days?|weeks?|months?)\b",
        estimate or "",
        flags=re.IGNORECASE,
    )
    if match is None:
        return technical_dimension, _Dimension(None, "No comparable engineering effort estimate.")
    unit = match[4].lower().rstrip("s")
    days = int(match[2] or match[1]) * {"day": 1, "week": 7, "month": 30}[unit]
    value = 90 if days <= 7 else 80 if days <= 21 else 65 if days <= 42 else 40
    if match[3]:
        value = min(45, value)
    return technical_dimension, _Dimension(
        value,
        f"The supplied effort estimate falls in the {value}/100 feasibility band.",
        tuple(technical.evidence_refs) if technical else (),
    )


def _usefulness(result: InvestigationResult, demand: _Dimension) -> _Dimension:
    burdens = [risk for risk in result.risks if _MAINTENANCE_RISK.search(risk.title)]
    if burdens:
        return _Dimension(
            35,
            "Documented maintenance or ecosystem risks limit usefulness.",
            tuple(ref for risk in burdens for ref in risk.evidence_refs),
        )
    if demand.value is not None and demand.value >= 75:
        return _Dimension(80, "Repeated demand supports continued usefulness.", demand.references)
    return _Dimension(None, "Long-term usefulness lacks comparable evidence.")


class OpportunityScorer:
    """Apply the shared weights with neutral imputation for unknown dimensions."""

    def score_opportunity(self, result: InvestigationResult) -> ScoreBreakdown:
        demand = _demand(result)
        unmet, differentiation = _competition(result)
        technical, effort = _feasibility(result)
        dimensions = {
            ScoreDimension.DEMAND_EVIDENCE: demand,
            ScoreDimension.UNMET_NEED: unmet,
            ScoreDimension.TECHNICAL_FEASIBILITY: technical,
            ScoreDimension.COMPETITIVE_DIFFERENTIATION: differentiation,
            ScoreDimension.EFFORT_FEASIBILITY: effort,
            ScoreDimension.LONG_TERM_USEFULNESS: _usefulness(result, demand),
        }
        missing = [dimension for dimension, value in dimensions.items() if value.value is None]
        total = sum(
            DEFAULT_SCORE_WEIGHTS[dimension] * (50 if signal.value is None else signal.value)
            for dimension, signal in dimensions.items()
        )
        return ScoreBreakdown(
            demand_evidence_score=demand.value,
            unmet_need_score=unmet.value,
            technical_feasibility_score=technical.value,
            competitive_differentiation_score=differentiation.value,
            effort_feasibility_score=effort.value,
            long_term_usefulness_score=dimensions[ScoreDimension.LONG_TERM_USEFULNESS].value,
            weighted_total=round(total) if len(missing) < len(dimensions) else None,
            missing_dimensions=missing,
            dimension_rationales={
                dimension: signal.rationale + _linked(signal.references, result)
                for dimension, signal in dimensions.items()
            },
        )
