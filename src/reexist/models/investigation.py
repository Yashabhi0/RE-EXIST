"""Core investigation request, assessment, error, and result contracts.

Status: Provisional foundation contracts (Phase 00).
"""

from enum import StrEnum
from typing import Literal, Self
from uuid import uuid4

from pydantic import AwareDatetime, Field, field_validator, model_validator

from reexist.models.assessments import (
    AlternativeSolution,
    ConfidenceAssessment,
    FeasibilityAssessment,
    OpportunityVerdict,
    ScoreBreakdown,
)
from reexist.models.beforelife import DemandAssessment, OpportunityAssessment
from reexist.models.cross_lifecycle import CrossLifecycleDiscovery
from reexist.models.enums import (
    ConfidenceLevel,
    ErrorSeverity,
    InvestigationMode,
    InvestigationStatus,
    RiskSeverity,
    UnifiedVerdict,
)
from reexist.models.evidence import EvidenceRecord, EvidenceReference, ReexistBaseModel, utc_now
from reexist.models.preferences import DiscoveryPreferences


class InvestigationBudget(ReexistBaseModel):
    """Resource bounds enforced on a single investigation run."""

    max_duration_seconds: int = Field(default=300, ge=1, le=3600)
    max_requests: int = Field(default=50, ge=1, le=1000)
    max_tokens: int = Field(default=100_000, ge=1000, le=2_000_000)
    max_candidates: int = Field(default=10, ge=1, le=100)
    allow_paid_providers: bool = Field(default=False)


class InvestigationRequest(ReexistBaseModel):
    """Input contract accepted by BEFORELIFE, AFTERLIFE, EXPLORE, and COMPARE."""

    request_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128)
    mode: InvestigationMode
    objective: str = Field(min_length=3, max_length=2000)
    target_repository: str | None = Field(default=None, max_length=300)
    domain: str | None = Field(default=None, max_length=120)
    preferences: DiscoveryPreferences | None = None
    languages: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    budget: InvestigationBudget = Field(default_factory=InvestigationBudget)
    created_at: AwareDatetime = Field(default_factory=utc_now)

    @field_validator("languages", "constraints")
    @classmethod
    def _reject_blank_items(cls, items: list[str]) -> list[str]:
        cleaned = [item.strip() for item in items if item.strip()]
        if len(cleaned) != len(items):
            raise ValueError("List items must not be empty or whitespace-only.")
        return cleaned


class Risk(ReexistBaseModel):
    """Identified technical, adoption, legal, or operational risk."""

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=1500)
    severity: RiskSeverity = RiskSeverity.UNKNOWN
    mitigation: str | None = Field(default=None, max_length=1000)
    is_blocker: bool = Field(default=False)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)


class InvestigationError(ReexistBaseModel):
    """Structured error captured without discarding valid partial findings."""

    code: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=1000)
    component: str = Field(min_length=1, max_length=100)
    severity: ErrorSeverity = ErrorSeverity.RECOVERABLE
    occurred_at: AwareDatetime = Field(default_factory=utc_now)
    retryable: bool = Field(default=False)
    details: dict[str, str] = Field(default_factory=dict)


class PartialResultInfo(ReexistBaseModel):
    """Metadata describing an incomplete or budget-bounded investigation."""

    is_partial: bool = Field(default=False)
    completed_stages: list[str] = Field(default_factory=list)
    incomplete_stages: list[str] = Field(default_factory=list)
    reason: str | None = Field(default=None, max_length=500)
    budget_exhausted: bool = Field(default=False)


class ComparisonSynthesis(ReexistBaseModel):
    """Provisional strategy comparison with traceable unresolved claims."""

    rationale: str = Field(min_length=1, max_length=2000)
    beforelife_verdict: UnifiedVerdict | None = None
    afterlife_verdict: UnifiedVerdict | None = None
    contradictory_evidence: list[EvidenceReference] = Field(default_factory=list)
    shared_evidence: list[EvidenceReference] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)


class StrategyApplicability(StrEnum):
    ELIGIBLE = "eligible"
    BLOCKED = "blocked"
    INSUFFICIENT = "insufficient"
    NOT_APPLICABLE = "not_applicable"


class StrategyAssessment(ReexistBaseModel):
    """A strategy's own findings and eligibility within a comparison."""

    strategy: UnifiedVerdict
    foundation: Literal[InvestigationMode.BEFORELIFE, InvestigationMode.AFTERLIFE] | None = None
    repository: str | None = None
    applicability: StrategyApplicability
    rationale: str = Field(min_length=1)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    counterevidence_refs: list[EvidenceReference] = Field(default_factory=list)
    feasibility: FeasibilityAssessment | None = None
    demand: DemandAssessment | None = None
    differentiation: list[str] = Field(default_factory=list)
    alternatives: list[AlternativeSolution] = Field(default_factory=list)
    risks: list[Risk] = Field(default_factory=list)
    estimated_effort: str | None = None
    tradeoffs: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    confidence: ConfidenceAssessment | None = None
    score: ScoreBreakdown | None = None
    unknowns: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_assessment(self) -> Self:
        if self.applicability is StrategyApplicability.NOT_APPLICABLE and self.score is not None:
            raise ValueError("A non-applicable strategy cannot have an opportunity score.")
        if self.applicability is StrategyApplicability.ELIGIBLE and self.blockers:
            raise ValueError("An eligible strategy cannot have hard blockers.")
        return self


class InvestigationResult(ReexistBaseModel):
    """Unified output contract produced by BEFORELIFE and AFTERLIFE workflows."""

    investigation_id: str = Field(
        default_factory=lambda: str(uuid4()),
        min_length=1,
        max_length=128,
    )
    preference_reasons: dict[str, list[str]] = Field(default_factory=dict)
    request_id: str = Field(min_length=1, max_length=128)
    mode: InvestigationMode
    status: InvestigationStatus
    summary: str = Field(min_length=1, max_length=4000)
    verdict: UnifiedVerdict | None = Field(default=None)
    verdict_rationale: str | None = Field(default=None, max_length=2000)
    confidence: ConfidenceLevel = ConfidenceLevel.INSUFFICIENT
    opportunity_score: float | None = Field(default=None, ge=0.0, le=100.0)
    feasibility: FeasibilityAssessment | None = Field(default=None)
    alternatives: list[AlternativeSolution] = Field(default_factory=list)
    risks: list[Risk] = Field(default_factory=list)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    errors: list[InvestigationError] = Field(default_factory=list)
    partial_info: PartialResultInfo = Field(default_factory=PartialResultInfo)
    beforelife_assessment: OpportunityAssessment | None = Field(default=None)
    # Bind PR evidence to the repository checked at collection, including partial runs.
    pr_repositories: dict[str, str] = Field(default_factory=dict, exclude_if=lambda v: not v)
    # Keep historical reports traceable without re-counting them as current demand.
    historical_demand_ids: list[str] = Field(default_factory=list, exclude_if=lambda ids: not ids)
    score_breakdown: ScoreBreakdown | None = Field(default=None)
    confidence_assessment: ConfidenceAssessment | None = Field(default=None)
    opportunity_verdict: OpportunityVerdict | None = Field(default=None)
    comparison_synthesis: ComparisonSynthesis | None = Field(default=None)
    cross_lifecycle: CrossLifecycleDiscovery | None = None
    strategy_assessments: list[StrategyAssessment] = Field(default_factory=list)
    started_at: AwareDatetime = Field(default_factory=utc_now)
    completed_at: AwareDatetime | None = Field(default=None)

    @model_validator(mode="after")
    def _validate_state_consistency(self) -> "InvestigationResult":
        if self.completed_at is not None and self.completed_at < self.started_at:
            raise ValueError("completed_at cannot be earlier than started_at.")
        if self.status == InvestigationStatus.COMPLETED:
            if self.verdict is None:
                raise ValueError("Completed investigations must include a verdict.")
            if self.completed_at is None:
                raise ValueError("Completed investigations must include completed_at.")
        if self.status == InvestigationStatus.PARTIAL and not self.partial_info.is_partial:
            raise ValueError("Partial investigations must set partial_info.is_partial=True.")
        if self.status == InvestigationStatus.FAILED and not self.errors:
            raise ValueError("Failed investigations must record at least one InvestigationError.")
        if (
            self.opportunity_verdict is not None
            and self.verdict is not None
            and self.opportunity_verdict.verdict != self.verdict
        ):
            raise ValueError("opportunity_verdict.verdict must match top-level verdict.")
        if (
            self.confidence_assessment is not None
            and self.confidence_assessment.level != self.confidence
        ):
            raise ValueError("confidence_assessment.level must match top-level confidence.")
        return self
