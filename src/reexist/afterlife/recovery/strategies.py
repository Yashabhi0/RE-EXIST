"""Recovery strategy tradeoff comparison for AFTERLIFE."""

from __future__ import annotations

from reexist.afterlife.demand import DemandAssessment, DemandStatus
from reexist.afterlife.dormancy import DormancyAssessment
from reexist.afterlife.recovery.models import (
    BlockerCategory,
    ModernizationTask,
    RecoveryBlocker,
    RecoveryStrategyOption,
)
from reexist.models import MaintenanceStatus, UnifiedVerdict


def compare_recovery_strategies(
    *,
    dormancy: DormancyAssessment | None = None,
    demand: DemandAssessment | None = None,
    blockers: list[RecoveryBlocker] | None = None,
    roadmap: list[ModernizationTask] | None = None,
    has_maintained_successor: bool = False,
    inspection_complete: bool = True,
) -> list[RecoveryStrategyOption]:
    """Compare recovery strategy tradeoffs for consumption by the shared reasoning agent."""
    blocker_list = list(blockers or [])
    task_list = list(roadmap or [])
    hard_blockers = [b for b in blocker_list if b.is_hard_blocker]
    has_license_blocker = any(
        b.category
        in {BlockerCategory.MISSING_REDISTRIBUTION_RIGHTS, BlockerCategory.LICENSE_CONFLICT}
        for b in hard_blockers
    )

    m_status = dormancy.status if dormancy is not None else MaintenanceStatus.UNKNOWN
    d_status = demand.status if demand is not None else DemandStatus.UNKNOWN

    recommended: UnifiedVerdict
    if m_status == MaintenanceStatus.UNKNOWN or any(
        b.category == BlockerCategory.INSUFFICIENT_EVIDENCE for b in hard_blockers
    ):
        recommended = UnifiedVerdict.INVESTIGATE
    elif has_license_blocker:
        recommended = (
            UnifiedVerdict.REIMAGINE
            if d_status == DemandStatus.DEMONSTRATED
            else UnifiedVerdict.PASS
        )
    elif not inspection_complete:
        recommended = UnifiedVerdict.INVESTIGATE
    elif m_status == MaintenanceStatus.STABLE_COMPLETE and not task_list:
        recommended = UnifiedVerdict.PRESERVE
    elif m_status == MaintenanceStatus.ACTIVE:
        # Activity alone is not a reason to extend an upstream. EXTEND is only
        # recommended when independent demand evidence shows an unmet need that
        # contribution would address.
        if d_status in {DemandStatus.DEMONSTRATED, DemandStatus.LIMITED_EVIDENCE}:
            recommended = UnifiedVerdict.EXTEND
        else:
            recommended = UnifiedVerdict.PRESERVE
    elif m_status == MaintenanceStatus.LOW_ACTIVITY:
        if d_status in {DemandStatus.DEMONSTRATED, DemandStatus.LIMITED_EVIDENCE}:
            recommended = UnifiedVerdict.MODERNIZE if task_list else UnifiedVerdict.EXTEND
        else:
            recommended = UnifiedVerdict.INVESTIGATE
    elif d_status == DemandStatus.POTENTIALLY_OBSOLETE or has_maintained_successor:
        recommended = UnifiedVerdict.PASS
    elif d_status in {DemandStatus.DEMONSTRATED, DemandStatus.LIMITED_EVIDENCE}:
        recommended = UnifiedVerdict.MODERNIZE if task_list else UnifiedVerdict.REVIVE
    else:
        recommended = UnifiedVerdict.INVESTIGATE

    options = [
        RecoveryStrategyOption(
            strategy=UnifiedVerdict.REVIVE,
            suitability_summary="Recover the existing codebase as-is with minimal changes.",
            pros=["Preserves existing design and community familiarity."],
            cons=(
                ["Blocked by license/redistribution constraints."]
                if has_license_blocker
                else (
                    [f"{len(task_list)} modernization task(s) remain."]
                    if task_list
                    else ["Requires ongoing maintainer commitment."]
                )
            ),
            recommended=(recommended == UnifiedVerdict.REVIVE),
        ),
        RecoveryStrategyOption(
            strategy=UnifiedVerdict.MODERNIZE,
            suitability_summary="Update dependencies, runtime, packaging, and CI of the codebase.",
            pros=[f"Addresses {len(task_list)} identified technical debt item(s)."],
            cons=(
                ["Blocked by license/redistribution constraints."]
                if has_license_blocker
                else ["Higher upfront engineering effort than as-is revival."]
            ),
            recommended=(recommended == UnifiedVerdict.MODERNIZE),
        ),
        RecoveryStrategyOption(
            strategy=UnifiedVerdict.REIMAGINE,
            suitability_summary="Retain the validated problem concept but redesign cleanly.",
            pros=["Avoids legacy technical debt and licensing blockers."],
            cons=["Requires full re-implementation effort."],
            recommended=(recommended == UnifiedVerdict.REIMAGINE),
        ),
        RecoveryStrategyOption(
            strategy=UnifiedVerdict.EXTEND,
            suitability_summary="Contribute improvements to an active/low-activity upstream.",
            pros=["Avoids unnecessary fork fragmentation."],
            cons=["Depends on upstream maintainer review responsiveness."],
            recommended=(recommended == UnifiedVerdict.EXTEND),
        ),
        RecoveryStrategyOption(
            strategy=UnifiedVerdict.PROTOTYPE,
            suitability_summary="Run a small, time-boxed compatibility experiment first.",
            pros=["Validates runtime feasibility before full commitment."],
            cons=["Delays full recovery decision."],
            recommended=(recommended == UnifiedVerdict.PROTOTYPE),
        ),
        RecoveryStrategyOption(
            strategy=UnifiedVerdict.INVESTIGATE,
            suitability_summary="Gather missing evidence before committing engineering effort.",
            pros=["Prevents premature investment under high uncertainty."],
            cons=["Requires additional research budget."],
            recommended=(recommended == UnifiedVerdict.INVESTIGATE),
        ),
        RecoveryStrategyOption(
            strategy=UnifiedVerdict.PRESERVE,
            suitability_summary="Retain stable software without unnecessary churn.",
            pros=["Zero unnecessary engineering effort."],
            cons=["May still need periodic security monitoring."],
            recommended=(recommended == UnifiedVerdict.PRESERVE),
        ),
        RecoveryStrategyOption(
            strategy=UnifiedVerdict.PASS,
            suitability_summary="Do not pursue recovery under current conditions.",
            pros=["Saves engineering effort when blockers or obsolescence dominate."],
            cons=["Leaves any residual niche need unaddressed."],
            recommended=(recommended == UnifiedVerdict.PASS),
        ),
    ]
    return options
