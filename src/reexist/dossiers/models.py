"""Versioned dossier contracts built from the existing assessment models."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import AnyHttpUrl, AwareDatetime, Field, model_validator

from reexist.afterlife.demand import DemandStatus
from reexist.afterlife.recovery.models import ModernizationTask, RecoveryStrategyOption
from reexist.beforelife.mvp import CreationRoadmapItem
from reexist.dossiers.evidence import DossierEvidenceIssue, normalize_evidence
from reexist.models import (
    AlternativeSolution,
    CompetitorAssessment,
    ConfidenceAssessment,
    ConfidenceLevel,
    DemandAssessment,
    EvidenceRecord,
    EvidenceReference,
    FeasibilityAssessment,
    InvestigationMode,
    InvestigationStatus,
    MaintenanceStatus,
    MVPPlan,
    OpportunityVerdict,
    PartialResultInfo,
    ProblemCluster,
    ReexistBaseModel,
    Risk,
    ScoreBreakdown,
    UnifiedVerdict,
)
from reexist.models.cross_lifecycle import CrossLifecycleDiscovery
from reexist.models.investigation import ComparisonSynthesis, StrategyAssessment


class DossierFinding(ReexistBaseModel):
    """An observed or assessed detail with its available source references."""

    label: str = Field(min_length=1)
    detail: str = Field(min_length=1)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)


class DossierSection(ReexistBaseModel):
    """Related findings from one investigation area."""

    title: str = Field(min_length=1)
    findings: list[DossierFinding] = Field(min_length=1)


class DossierRecommendation(ReexistBaseModel):
    """The published strategy and the assessment stage that produced it."""

    strategy: UnifiedVerdict
    basis: Literal["preliminary", "shared_agent"]
    rationale: str | None = None
    assessment: OpportunityVerdict | None = None

    @model_validator(mode="after")
    def _validate_basis(self) -> Self:
        if self.basis == "shared_agent":
            if self.assessment is None or self.assessment.verdict != self.strategy:
                raise ValueError("A shared-agent strategy requires its matching assessment.")
        elif self.assessment is not None:
            raise ValueError("A preliminary proposal cannot carry a shared-agent assessment.")
        return self


class CreationDossierAssessment(ReexistBaseModel):
    """Available problem, demand, competition, and implementation findings."""

    problem: ProblemCluster | None = None
    related_problems: list[ProblemCluster] = Field(default_factory=list)
    observed_workflows: list[DossierFinding] = Field(default_factory=list)
    demand: DemandAssessment | None = None
    competitors: CompetitorAssessment | None = None
    adversarial_findings: list[DossierFinding] = Field(default_factory=list)
    feasibility: FeasibilityAssessment | None = None
    risks: list[Risk] = Field(default_factory=list)
    mvp: MVPPlan | None = None
    roadmap: list[CreationRoadmapItem] = Field(default_factory=list)


class RecoveryDossierAssessment(ReexistBaseModel):
    """Available recovery findings for a single repository."""

    repository: str = Field(min_length=1)
    source_url: AnyHttpUrl | None = None
    purpose: str | None = None
    maintenance: MaintenanceStatus | None = None
    surviving_demand: DemandStatus | None = None
    sections: list[DossierSection] = Field(default_factory=list)
    alternatives: list[AlternativeSolution] = Field(default_factory=list)
    feasibility: FeasibilityAssessment | None = None
    risks: list[Risk] = Field(default_factory=list)
    roadmap: list[ModernizationTask] = Field(default_factory=list)
    strategy_options: list[RecoveryStrategyOption] = Field(default_factory=list)
    preliminary_rationale: str | None = None
    unknowns: list[str] = Field(default_factory=list)


class DossierComparison(ReexistBaseModel):
    """Reported coverage and existing cross-foundation synthesis."""

    coverage: Literal["incomplete", "both_foundations_completed", "unreported"]
    synthesis: ComparisonSynthesis | None = None
    relationships: CrossLifecycleDiscovery | None = None
    strategies: list[StrategyAssessment] = Field(default_factory=list)


class DossierDiagnostic(ReexistBaseModel):
    """An exportable error identifier and retry state."""

    code: str = Field(min_length=1)
    component: str = Field(min_length=1)
    retryable: bool = False


class OpportunityDossier(ReexistBaseModel):
    """An evidence-backed report for any supported investigation mode."""

    schema_version: Literal[1] = 1
    investigation_id: str = Field(min_length=1)
    request_id: str = Field(min_length=1)
    opportunity_id: str | None = None
    mode: InvestigationMode
    status: InvestigationStatus
    objective: str | None = None
    target_repository: str | None = None
    pr_repositories: dict[str, str] = Field(default_factory=dict, exclude_if=lambda v: not v)
    executive_summary: str = Field(min_length=1)
    started_at: AwareDatetime
    completed_at: AwareDatetime | None = None
    partial_info: PartialResultInfo = Field(default_factory=PartialResultInfo)
    recommendation: DossierRecommendation | None = None
    confidence: ConfidenceLevel
    confidence_assessment: ConfidenceAssessment | None = None
    opportunity_score: float | None = Field(default=None, ge=0, le=100)
    score_breakdown: ScoreBreakdown | None = None
    feasibility: FeasibilityAssessment | None = None
    alternatives: list[AlternativeSolution] = Field(default_factory=list)
    risks: list[Risk] = Field(default_factory=list)
    assumptions: list[DossierFinding] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    next_actions: list[str] = Field(default_factory=list)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    evidence_issues: list[DossierEvidenceIssue] = Field(default_factory=list)
    diagnostics: list[DossierDiagnostic] = Field(default_factory=list)
    creation: CreationDossierAssessment | None = None
    recovery: list[RecoveryDossierAssessment] = Field(default_factory=list)
    comparison: DossierComparison | None = None

    @model_validator(mode="after")
    def _validate_report(self) -> Self:
        if self.completed_at is not None and self.completed_at < self.started_at:
            raise ValueError("Dossier completion cannot precede investigation start.")
        normalize_evidence(self)
        return self
