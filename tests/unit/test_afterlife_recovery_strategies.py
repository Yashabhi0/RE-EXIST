"""Unit tests for AFTERLIFE recovery strategy tradeoff comparison."""

import pytest

from reexist.afterlife.demand import DemandAssessment, DemandStatus
from reexist.afterlife.dormancy import DormancyAssessment, MaintenanceSignals
from reexist.afterlife.recovery import (
    BlockerCategory,
    ModernizationCategory,
    ModernizationTask,
    RecoveryBlocker,
    compare_recovery_strategies,
)
from reexist.models import ConfidenceLevel, MaintenanceStatus, UnifiedVerdict


@pytest.mark.unit
def test_compare_recovery_strategies_respects_license_blockers_and_dormancy() -> None:
    """License blockers block REVIVE/MODERNIZE; permissive dormant+demand recommends MODERNIZE."""
    dormancy = DormancyAssessment(
        repository="org/tool",
        status=MaintenanceStatus.POTENTIALLY_DORMANT,
        confidence=ConfidenceLevel.MODERATE,
        signals=MaintenanceSignals(repository="org/tool"),
    )
    demand = DemandAssessment(
        repository="org/tool",
        status=DemandStatus.DEMONSTRATED,
        confidence=ConfidenceLevel.MODERATE,
    )
    tasks = [
        ModernizationTask(
            task_id="mod-01",
            category=ModernizationCategory.RUNTIME_MODERNIZATION,
            priority=1,
            title="Update Python",
            supporting_finding="Legacy syntax",
            expected_outcome="Python 3.12 support",
            validation_criteria="Tests pass",
        )
    ]

    clean_options = compare_recovery_strategies(dormancy=dormancy, demand=demand, roadmap=tasks)
    recommended_clean = [o.strategy for o in clean_options if o.recommended]
    assert recommended_clean == [UnifiedVerdict.MODERNIZE]

    blocked_options = compare_recovery_strategies(
        dormancy=dormancy,
        demand=demand,
        blockers=[
            RecoveryBlocker(
                category=BlockerCategory.MISSING_REDISTRIBUTION_RIGHTS,
                title="No license",
                description="Missing license",
                is_hard_blocker=True,
            )
        ],
        roadmap=tasks,
    )
    recommended_blocked = [o.strategy for o in blocked_options if o.recommended]
    assert recommended_blocked == [UnifiedVerdict.REIMAGINE]


def _dormancy(status: MaintenanceStatus) -> DormancyAssessment:
    return DormancyAssessment(
        repository="org/tool",
        status=status,
        confidence=ConfidenceLevel.MODERATE,
        signals=MaintenanceSignals(repository="org/tool"),
    )


def _demand(status: DemandStatus) -> DemandAssessment:
    return DemandAssessment(
        repository="org/tool",
        status=status,
        confidence=ConfidenceLevel.MODERATE,
    )


@pytest.mark.unit
def test_active_project_without_unmet_need_is_preserved_not_extended() -> None:
    """Activity alone must not produce an EXTEND recommendation."""
    options = compare_recovery_strategies(
        dormancy=_dormancy(MaintenanceStatus.ACTIVE),
        demand=_demand(DemandStatus.UNKNOWN),
    )
    assert [o.strategy for o in options if o.recommended] == [UnifiedVerdict.PRESERVE]


@pytest.mark.unit
def test_active_project_with_demand_evidence_extends_upstream() -> None:
    """Unmet-need demand evidence is the precondition for EXTEND."""
    options = compare_recovery_strategies(
        dormancy=_dormancy(MaintenanceStatus.ACTIVE),
        demand=_demand(DemandStatus.LIMITED_EVIDENCE),
    )
    assert [o.strategy for o in options if o.recommended] == [UnifiedVerdict.EXTEND]


@pytest.mark.unit
def test_low_activity_without_demand_evidence_stays_investigative() -> None:
    """Reduced activity without demand evidence requires investigation, not EXTEND."""
    options = compare_recovery_strategies(
        dormancy=_dormancy(MaintenanceStatus.LOW_ACTIVITY),
        demand=_demand(DemandStatus.UNKNOWN),
    )
    assert [o.strategy for o in options if o.recommended] == [UnifiedVerdict.INVESTIGATE]


@pytest.mark.unit
def test_low_activity_with_demand_and_tasks_modernizes() -> None:
    """Low-activity projects with demand evidence and known debt recommend MODERNIZE."""
    task = ModernizationTask(
        task_id="mod-01",
        category=ModernizationCategory.RUNTIME_MODERNIZATION,
        priority=1,
        title="Update Python",
        supporting_finding="Legacy syntax",
        expected_outcome="Python 3.12 support",
        validation_criteria="Tests pass",
    )
    options = compare_recovery_strategies(
        dormancy=_dormancy(MaintenanceStatus.LOW_ACTIVITY),
        demand=_demand(DemandStatus.DEMONSTRATED),
        roadmap=[task],
    )
    assert [o.strategy for o in options if o.recommended] == [UnifiedVerdict.MODERNIZE]
