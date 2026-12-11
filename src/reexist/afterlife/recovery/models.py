"""Contracts for AFTERLIFE recovery feasibility and modernization planning."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from reexist.models import (
    EvidenceRecord,
    EvidenceReference,
    FeasibilityAssessment,
    FeasibilityStatus,
    ReexistBaseModel,
    Risk,
    RiskSeverity,
    UnifiedVerdict,
)


class BlockerCategory(StrEnum):
    """Categories of hard blockers and major recovery constraints."""

    MISSING_REDISTRIBUTION_RIGHTS = "missing_redistribution_rights"
    LICENSE_CONFLICT = "license_conflict"
    UNSUPPORTED_DEPENDENCIES = "unsupported_dependencies"
    MISSING_CRITICAL_SOURCE = "missing_critical_source"
    SECURITY_EXPOSURE = "security_exposure"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class RecoveryBlocker(ReexistBaseModel):
    """A concrete blocker or severe constraint affecting project recovery."""

    category: BlockerCategory
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=1000)
    is_hard_blocker: bool = Field(default=True)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)


class ModernizationCategory(StrEnum):
    """Task categories for a structured recovery/modernization roadmap."""

    DEPENDENCY_REPLACEMENT = "dependency_replacement"
    RUNTIME_MODERNIZATION = "runtime_modernization"
    PACKAGING_MODERNIZATION = "packaging_modernization"
    TEST_RESTORATION = "test_restoration"
    CI_RESTORATION = "ci_restoration"
    SECURITY_REMEDIATION = "security_remediation"
    DOCUMENTATION_RECOVERY = "documentation_recovery"
    COMPATIBILITY_INVESTIGATION = "compatibility_investigation"


class ModernizationTask(ReexistBaseModel):
    """A single actionable, evidence-backed recovery task."""

    task_id: str = Field(min_length=1, max_length=64)
    category: ModernizationCategory
    priority: int = Field(ge=1, le=5)
    title: str = Field(min_length=1, max_length=200)
    supporting_finding: str = Field(min_length=1, max_length=500)
    dependencies: list[str] = Field(default_factory=list)
    expected_outcome: str = Field(min_length=1, max_length=500)
    validation_criteria: str = Field(min_length=1, max_length=500)
    effort_uncertainty: str = Field(default="moderate")
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)


class RecoveryStrategyOption(ReexistBaseModel):
    """Tradeoff summary for one candidate recovery strategy."""

    strategy: UnifiedVerdict
    suitability_summary: str = Field(min_length=1, max_length=500)
    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)
    recommended: bool = Field(default=False)


class RecoveryAssessment(ReexistBaseModel):
    """Comprehensive AFTERLIFE recovery feasibility and modernization plan."""

    repository: str = Field(min_length=3)
    feasibility_status: FeasibilityStatus = FeasibilityStatus.UNKNOWN
    technical_summary: str = Field(min_length=1, max_length=2000)
    is_license_compatible: bool | None = Field(default=None)
    license_name: str | None = Field(default=None)
    blockers: list[RecoveryBlocker] = Field(default_factory=list)
    risks: list[Risk] = Field(default_factory=list)
    modernization_tasks: list[ModernizationTask] = Field(default_factory=list)
    strategy_options: list[RecoveryStrategyOption] = Field(default_factory=list)
    required_skills: list[str] = Field(default_factory=list)
    estimated_effort_range: str | None = Field(default=None)
    # Standalone AFTERLIFE recommendations are preliminary: they do not carry
    # the shared opportunity score or agent review that the full RE:EXIST
    # pipeline applies. Keeping this explicit prevents a discovery or dormancy
    # signal from being read as a final revival decision.
    is_preliminary: bool = Field(default=True)
    preliminary_rationale: str | None = Field(default=None, max_length=1000)
    unknowns: list[str] = Field(default_factory=list)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)

    def to_shared_feasibility(self) -> FeasibilityAssessment:
        """Adapt AFTERLIFE recovery findings into the shared FeasibilityAssessment contract."""
        return FeasibilityAssessment(
            status=self.feasibility_status,
            technical_summary=self.technical_summary,
            is_license_compatible=self.is_license_compatible,
            license_name=self.license_name,
            blockers=[b.title for b in self.blockers if b.is_hard_blocker],
            unknown_factors=list(self.unknowns),
            estimated_effort=self.estimated_effort_range,
            evidence_refs=list(self.evidence_refs),
        )

    def to_shared_risks(self) -> list[Risk]:
        """Return combined blocker-derived and technical risks for shared contracts."""
        combined = list(self.risks)
        for blocker in self.blockers:
            combined.append(
                Risk(
                    title=blocker.title,
                    description=blocker.description,
                    severity=RiskSeverity.CRITICAL
                    if blocker.is_hard_blocker
                    else RiskSeverity.HIGH,
                    is_blocker=blocker.is_hard_blocker,
                    evidence_refs=blocker.evidence_refs,
                )
            )
        return combined
