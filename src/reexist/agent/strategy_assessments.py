"""Individual strategy assessments over the evidence gathered by both foundations."""

from collections.abc import Iterable

from reexist.afterlife.investigation.models import AfterlifeCandidateReport
from reexist.evidence.references import EvidenceIndex
from reexist.models import (
    EvidenceReference,
    FeasibilityStatus,
    InvestigationMode,
    InvestigationResult,
    InvestigationStatus,
    MaintenanceStatus,
    UnifiedVerdict,
)
from reexist.models.cross_lifecycle import CrossLifecycleDiscovery, RelationshipStatus
from reexist.models.investigation import StrategyApplicability, StrategyAssessment

_CREATION = frozenset({UnifiedVerdict.BUILD, UnifiedVerdict.REIMAGINE, UnifiedVerdict.PROTOTYPE})
_RECOVERY = frozenset({UnifiedVerdict.REVIVE, UnifiedVerdict.MODERNIZE, UnifiedVerdict.PRESERVE})
_REQUIRES_PERMISSION = frozenset(
    {UnifiedVerdict.REVIVE, UnifiedVerdict.MODERNIZE, UnifiedVerdict.EXTEND}
)


def _resolved(
    index: EvidenceIndex, references: Iterable[EvidenceReference]
) -> list[EvidenceReference]:
    resolved = {
        record.evidence_id: record.to_reference()
        for ref in references
        if (record := index.resolve(ref)) is not None
    }
    return list(resolved.values())


def evaluate_strategies(
    result: InvestigationResult,
    beforelife: InvestigationResult,
    afterlife: InvestigationResult,
    *,
    recovery_report: AfterlifeCandidateReport | None = None,
) -> list[StrategyAssessment]:
    """Describe which strategies are supported, inapplicable or still unproven."""
    discovery = result.cross_lifecycle or CrossLifecycleDiscovery()
    index = EvidenceIndex(result.evidence)
    return [
        _assess_strategy(strategy, beforelife, afterlife, discovery, index, recovery_report)
        for strategy in UnifiedVerdict
    ]


def _assess_strategy(
    strategy: UnifiedVerdict,
    beforelife: InvestigationResult,
    afterlife: InvestigationResult,
    discovery: CrossLifecycleDiscovery,
    index: EvidenceIndex,
    recovery_report: AfterlifeCandidateReport | None,
) -> StrategyAssessment:
    source = beforelife if strategy in _CREATION or strategy is UnifiedVerdict.EXTEND else afterlife
    recovery = recovery_report.recovery if recovery_report and source is afterlife else None
    option = (
        next(
            (option for option in recovery.strategy_options if option.strategy is strategy),
            None,
        )
        if recovery
        else None
    )
    creation = beforelife.beforelife_assessment
    competitors = creation.competitors if creation else None
    demand = creation.demand if creation else None
    context_verdict = source.opportunity_verdict
    feasibility = source.feasibility or (
        creation.feasibility if creation and source is beforelife else None
    )
    refs = _resolved(
        index,
        [
            *(context_verdict.key_evidence_refs if context_verdict else []),
            *(feasibility.evidence_refs if feasibility else []),
            *(
                (ref for task in recovery.modernization_tasks for ref in task.evidence_refs)
                if recovery and strategy is UnifiedVerdict.MODERNIZE
                else ()
            ),
        ],
    )
    counterevidence = _resolved(
        index,
        [
            *(demand.contradictory_evidence_refs if demand else []),
            *(record.to_reference() for record in source.evidence if record.is_contradictory),
        ],
    )
    relationship = next(
        (link for link in discovery.relationships if link.status is RelationshipStatus.CONFIRMED),
        None,
    )
    sufficient = bool(competitors and competitors.existing_solutions_sufficient is True)
    applicable = not (
        (strategy in _CREATION and creation is None)
        or (strategy in _RECOVERY and not afterlife.evidence)
        or (strategy is UnifiedVerdict.EXTEND and not discovery.maintained_alternatives)
    )
    supports = bool(context_verdict and context_verdict.verdict is strategy and refs)
    complete = source.status is InvestigationStatus.COMPLETED
    rationale = (
        context_verdict.rationale
        if supports and context_verdict
        else option.suitability_summary
        if option
        else "Evidence does not currently justify this strategy."
    )
    if strategy is UnifiedVerdict.INVESTIGATE:
        applicable = supports = complete = True
        rationale = (
            "Validate unresolved demand, capability, permission and effort before proceeding."
        )
    elif strategy is UnifiedVerdict.PASS:
        applicable = True
        refs = _resolved(index, competitors.evidence_refs) if competitors else []
        supports = sufficient and bool(refs)
        complete = beforelife.status is InvestigationStatus.COMPLETED
        if supports:
            rationale = "Evaluated alternatives already meet the identified need."
    elif strategy is UnifiedVerdict.REIMAGINE:
        supports = (
            creation is not None
            and relationship is not None
            and afterlife.verdict is UnifiedVerdict.REIMAGINE
            and beforelife.verdict is UnifiedVerdict.BUILD
            and bool(refs)
        )
        if supports:
            rationale = "Validated demand supports a new design for the existing workflow."
    if recovery_report and recovery_report.dormancy and strategy is UnifiedVerdict.PRESERVE:
        supported_states = {MaintenanceStatus.ARCHIVED, MaintenanceStatus.STABLE_COMPLETE}
        supports = recovery_report.dormancy.status in supported_states and bool(
            _resolved(index, recovery_report.dormancy.evidence_refs)
        )
        if supports:
            refs = _resolved(index, recovery_report.dormancy.evidence_refs)
            rationale = (
                "Maintenance evidence supports retaining the existing repository as an archive."
            )
    blockers: list[str] = []
    unknowns = list(dict.fromkeys(source.unknowns)) if applicable else []
    coupled = strategy in _CREATION or strategy in _RECOVERY or strategy is UnifiedVerdict.EXTEND
    if coupled and applicable and strategy is not UnifiedVerdict.PRESERVE and feasibility:
        blockers.extend(feasibility.blockers)
        if feasibility.status is FeasibilityStatus.INFEASIBLE:
            blockers.append("Technical feasibility assessment is infeasible.")
        if feasibility.is_license_compatible is False:
            blockers.append("The proposed reuse or implementation has a licensing restriction.")
    if coupled and applicable and strategy is not UnifiedVerdict.PRESERVE:
        blockers.extend(risk.title for risk in source.risks if risk.is_blocker)
    if (
        applicable
        and strategy in _REQUIRES_PERMISSION
        and (feasibility is None or feasibility.is_license_compatible is not True)
    ):
        supports = False
        unknowns.append("Permission to make and distribute the proposed changes is unverified.")
    if applicable and strategy is UnifiedVerdict.EXTEND:
        active_names = {item.repository.casefold() for item in discovery.maintained_alternatives}
        supports &= any(
            (
                alt.name.casefold() in active_names
                or (
                    alt.url is not None
                    and alt.url.host == "github.com"
                    and (alt.url.path or "").strip("/").casefold() in active_names
                )
            )
            and bool(alt.gaps)
            and bool(_resolved(index, alt.evidence_refs))
            for alt in beforelife.alternatives
        )
    if applicable and sufficient and coupled and strategy is not UnifiedVerdict.PRESERVE:
        supports = False
        unknowns.append("Existing solutions already cover the evaluated workflow.")
    applicability = (
        StrategyApplicability.BLOCKED
        if blockers
        else StrategyApplicability.ELIGIBLE
        if applicable and supports and complete
        else StrategyApplicability.INSUFFICIENT
        if applicable
        else StrategyApplicability.NOT_APPLICABLE
    )
    if applicability is StrategyApplicability.INSUFFICIENT:
        status = beforelife.status if strategy is UnifiedVerdict.PASS else source.status
        if not complete:
            rationale = (
                f"The investigation was {status.value}. "
                "There is not enough evidence to establish suitability for this strategy."
            )
        elif sufficient and coupled:
            rationale = "Existing solutions already cover the evaluated workflow."
        elif strategy in _REQUIRES_PERMISSION and (
            feasibility is None or feasibility.is_license_compatible is not True
        ):
            rationale = "Permission to make and distribute the proposed changes is unverified."
        else:
            rationale = "Available evidence does not establish suitability for this strategy."
    if not applicable:
        rationale = "No relevant foundation finding makes this strategy applicable."
    if blockers:
        rationale = "A documented blocker prevents this strategy from proceeding."
    return StrategyAssessment(
        strategy=strategy,
        foundation=(
            InvestigationMode.BEFORELIFE if source is beforelife else InvestigationMode.AFTERLIFE
        )
        if coupled
        else None,
        repository=(
            recovery_report.repository
            if recovery_report and strategy in _RECOVERY
            else relationship.implementation.repository
            if relationship and strategy in _RECOVERY
            else None
        ),
        applicability=applicability,
        rationale=rationale,
        evidence_refs=refs if applicable else [],
        counterevidence_refs=counterevidence if applicable else [],
        feasibility=feasibility if coupled and applicable else None,
        demand=demand if applicable else None,
        differentiation=competitors.defensible_gaps if competitors and applicable else [],
        alternatives=source.alternatives if applicable else [],
        risks=source.risks if coupled and applicable else [],
        blockers=list(dict.fromkeys(blockers)),
        tradeoffs=[*option.pros, *option.cons] if option else [],
        estimated_effort=feasibility.estimated_effort
        if feasibility and coupled and applicable
        else None,
        confidence=source.confidence_assessment if applicable else None,
        score=source.score_breakdown if supports and coupled and applicable else None,
        unknowns=unknowns,
    )
