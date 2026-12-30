"""Contracts for AFTERLIFE surviving demand intelligence."""

from __future__ import annotations

from enum import StrEnum

from pydantic import AnyUrl, AwareDatetime, Field

from reexist.models import (
    ClaimEpistemicStatus,
    ConfidenceLevel,
    EvidenceRecord,
    EvidenceReliability,
    InvestigationError,
    PartialResultInfo,
    ReexistBaseModel,
    utc_now,
)


class DemandSignalKind(StrEnum):
    """Categorized demand observations from community and package ecosystems."""

    COMPATIBILITY_REQUEST = "compatibility_request"
    FEATURE_REQUEST = "feature_request"
    CONTINUED_USAGE = "continued_usage"
    REPLACEMENT_REQUEST = "replacement_request"
    DECLINING_RELEVANCE = "declining_relevance"
    PACKAGE_PRESENCE = "package_presence"
    DOWNSTREAM_DEPENDENCY = "downstream_dependency"


class DemandStatus(StrEnum):
    """High-level assessment of whether the project's problem remains relevant."""

    DEMONSTRATED = "demonstrated"
    LIMITED_EVIDENCE = "limited_evidence"
    CONTRADICTORY = "contradictory"
    POTENTIALLY_OBSOLETE = "potentially_obsolete"
    UNKNOWN = "unknown"


class DemandObservation(ReexistBaseModel):
    """A single traceable demand observation with epistemic and independence metadata."""

    observation_id: str = Field(min_length=1, max_length=128)
    kind: DemandSignalKind
    summary: str = Field(min_length=1, max_length=1000)
    epistemic_status: ClaimEpistemicStatus = Field(
        default=ClaimEpistemicStatus.VERIFIED_OBSERVATION
    )
    reliability: EvidenceReliability = Field(default=EvidenceReliability.MODERATE)
    source_url: AnyUrl
    author_login: str | None = Field(default=None)
    observed_at: AwareDatetime = Field(default_factory=utc_now)
    is_independent: bool = Field(default=True)
    historical_only: bool = False
    evidence_record: EvidenceRecord | None = Field(default=None)


class DemandAssessment(ReexistBaseModel):
    """Structured surviving-demand assessment preserving unknowns and contradictions."""

    repository: str = Field(min_length=3)
    status: DemandStatus
    confidence: ConfidenceLevel
    observations: list[DemandObservation] = Field(default_factory=list)
    historical_issue_ids: list[str] = Field(default_factory=list)
    independent_signal_count: int = Field(default=0, ge=0)
    negative_signal_count: int = Field(default=0, ge=0)
    contradictions: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    errors: list[InvestigationError] = Field(default_factory=list)
    partial_info: PartialResultInfo = Field(default_factory=PartialResultInfo)

    @property
    def historical_evidence_ids(self) -> set[str]:
        # Older assessments only recorded eligibility on classified observations.
        return set(self.historical_issue_ids) | {
            obs.evidence_record.evidence_id
            for obs in self.observations
            if obs.historical_only and obs.evidence_record
        }
