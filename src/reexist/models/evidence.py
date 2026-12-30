"""Evidence contracts ensuring source traceability and epistemic clarity.

Status: Provisional foundation contracts (Phase 00).
"""

from datetime import UTC, datetime, timedelta

from pydantic import AnyUrl, AwareDatetime, BaseModel, ConfigDict, Field

from reexist.models.enums import ClaimEpistemicStatus, EvidenceReliability, SourceType

CURRENT_DEMAND_WINDOW = timedelta(days=180)


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class ReexistBaseModel(BaseModel):
    """Base model enforcing strict field validation across shared contracts."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )


class SourceMetadata(ReexistBaseModel):
    """Structured provenance metadata for a fetched public source item."""

    source_type: SourceType
    source_url: AnyUrl
    canonical_url: AnyUrl | None = Field(default=None)
    platform_item_id: str | None = Field(default=None, max_length=200)
    community_or_repo: str | None = Field(default=None, max_length=200)
    author_handle: str | None = Field(default=None, max_length=120)
    author_is_bot: bool = Field(default=False, exclude_if=lambda value: not value)
    published_at: AwareDatetime | None = Field(default=None)
    retrieved_at: AwareDatetime = Field(default_factory=utc_now)
    engagement_score: int | None = Field(default=None, ge=0)
    comment_count: int | None = Field(default=None, ge=0)
    content_hash: str | None = Field(default=None, min_length=16, max_length=128)


class EvidenceReference(ReexistBaseModel):
    """Lightweight, traceable pointer to an EvidenceRecord."""

    evidence_id: str = Field(min_length=1, max_length=128)
    source_url: AnyUrl
    source_type: SourceType
    relevance_note: str | None = Field(default=None, max_length=500)


class EvidenceRecord(ReexistBaseModel):
    """Full evidence record linking a claim to its original source and extract."""

    evidence_id: str = Field(min_length=1, max_length=128)
    investigation_id: str = Field(min_length=1, max_length=128)
    source_url: AnyUrl
    source_type: SourceType
    retrieved_at: AwareDatetime = Field(default_factory=utc_now)
    published_at: AwareDatetime | None = Field(default=None)
    claim: str = Field(min_length=1, max_length=2000)
    extract: str = Field(min_length=1, max_length=5000)
    epistemic_status: ClaimEpistemicStatus = ClaimEpistemicStatus.VERIFIED_OBSERVATION
    reliability: EvidenceReliability = EvidenceReliability.UNKNOWN
    notes: str | None = Field(default=None, max_length=1000)
    metadata: SourceMetadata | None = Field(default=None)
    is_contradictory: bool = Field(default=False)

    def to_reference(self, relevance_note: str | None = None) -> EvidenceReference:
        """Create an EvidenceReference pointing to this record."""
        return EvidenceReference(
            evidence_id=self.evidence_id,
            source_url=self.source_url,
            source_type=self.source_type,
            relevance_note=relevance_note,
        )
