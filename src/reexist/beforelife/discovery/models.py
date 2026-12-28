"""Internal typed BEFORELIFE models for problem discovery and observations."""

from __future__ import annotations

from enum import StrEnum
from uuid import uuid4

from pydantic import AnyHttpUrl, AwareDatetime, Field

from reexist.models import (
    EvidenceRecord,
    InvestigationError,
    PartialResultInfo,
    ProblemSeverity,
    ProblemStatement,
    ReexistBaseModel,
    SourceMetadata,
    SourceType,
    utc_now,
)


class DiscoveryStrategyKind(StrEnum):
    """Bounded discovery strategy that surfaced a candidate or observation."""

    GITHUB_ISSUE = "github_issue"
    GITHUB_DISCUSSION = "github_discussion"
    TECHNICAL_FORUM = "technical_forum"
    DOCUMENTATION_GAP = "documentation_gap"
    FEATURE_REQUEST = "feature_request"
    WORKFLOW_FRUSTRATION = "workflow_frustration"
    WEB_SEARCH = "web_search"


class DiscoveryCandidate(ReexistBaseModel):
    """Normalized raw candidate collected before structured problem extraction."""

    candidate_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128)
    strategy: DiscoveryStrategyKind
    title: str = Field(min_length=1, max_length=500)
    raw_text: str = Field(default="", max_length=10_000)
    source_url: AnyHttpUrl
    source_type: SourceType
    community_or_repo: str | None = Field(default=None, max_length=200)
    author_handle: str | None = Field(default=None, max_length=120)
    published_at: AwareDatetime | None = Field(default=None)
    retrieved_at: AwareDatetime = Field(default_factory=utc_now)
    engagement_score: int | None = Field(default=None, ge=0)
    comment_count: int | None = Field(default=None, ge=0)
    content_hash: str | None = Field(default=None, min_length=16, max_length=128)
    labels: list[str] = Field(default_factory=list)

    def to_source_metadata(self) -> SourceMetadata:
        """Convert candidate provenance into shared SourceMetadata."""
        return SourceMetadata(
            source_type=self.source_type,
            source_url=self.source_url,
            platform_item_id=self.candidate_id,
            community_or_repo=self.community_or_repo,
            author_handle=self.author_handle,
            published_at=self.published_at,
            retrieved_at=self.retrieved_at,
            engagement_score=self.engagement_score,
            comment_count=self.comment_count,
            content_hash=self.content_hash,
        )


class ProblemObservation(ReexistBaseModel):
    """Source-backed problem observation extracted from a DiscoveryCandidate."""

    observation_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128)
    strategy: DiscoveryStrategyKind
    title: str = Field(min_length=3, max_length=250)
    problem_description: str = Field(min_length=10, max_length=2500)
    affected_workflow: str | None = Field(default=None, max_length=500)
    relevant_users: str | None = Field(default=None, max_length=300)
    source_evidence: EvidenceRecord
    reported_consequences: list[str] = Field(default_factory=list)
    existing_workarounds: list[str] = Field(default_factory=list)
    severity: ProblemSeverity = ProblemSeverity.UNKNOWN
    published_at: AwareDatetime | None = Field(default=None)
    retrieved_at: AwareDatetime = Field(default_factory=utc_now)
    uncertainties: list[str] = Field(default_factory=list)
    is_model_interpretation: bool = Field(default=False)

    def to_problem_statement(self) -> ProblemStatement:
        """Adapt observation to the shared ProblemStatement contract."""
        return ProblemStatement(
            problem_id=self.observation_id,
            title=self.title,
            description=self.problem_description,
            affected_users=self.relevant_users,
            severity=self.severity,
            reported_workaround=(
                "; ".join(self.existing_workarounds) if self.existing_workarounds else None
            ),
            source_metadata=self.source_evidence.metadata,
            evidence_refs=[self.source_evidence.to_reference("Primary discovery observation")],
        )


class DiscoveryBatchResult(ReexistBaseModel):
    """Result of bounded multi-strategy problem discovery."""

    preference_reasons: dict[str, list[str]] = Field(default_factory=dict)
    candidates: list[DiscoveryCandidate] = Field(default_factory=list)
    observations: list[ProblemObservation] = Field(default_factory=list)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    errors: list[InvestigationError] = Field(default_factory=list)
    partial_info: PartialResultInfo = Field(default_factory=PartialResultInfo)
