"""AFTERLIFE repository discovery contracts.

Defines discovery requests, repository filters, search strategies,
deduplicated candidates, provenance, diagnostics, and results.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import AnyHttpUrl, AwareDatetime, Field, field_validator, model_validator

from reexist.intelligence.github.models import GitHubRepository, parse_repo_slug
from reexist.models import (
    EvidenceRecord,
    InvestigationError,
    PartialResultInfo,
    ReexistBaseModel,
    utc_now,
)
from reexist.models.preferences import DiscoveryPreferences


class FilterOutcome(StrEnum):
    """Distinguishes passed, failed, and unknown metadata during filtering."""

    PASSED = "passed"
    FAILED = "failed"
    UNKNOWN = "unknown"


class DiscoveryIntent(StrEnum):
    """Explicit purpose of a repository discovery run.

    Dormancy-aware discovery is the default so AFTERLIFE does not present
    recently updated repositories as revival candidates merely because they
    matched a domain keyword.
    """

    REVIVAL = "revival"
    ACTIVE = "active"
    BROAD = "broad"
    EXPLICIT = "explicit"


class SearchStrategyKind(StrEnum):
    """Supported bounded repository discovery strategies."""

    EXPLICIT_REPOSITORY = "explicit_repository"
    DOMAIN_KEYWORDS = "domain_keywords"
    TOPIC_TAGGED = "topic_tagged"
    LOW_ACTIVITY_WINDOW = "low_activity_window"
    ARCHIVED_REPOSITORIES = "archived_repositories"
    MATURE_LOW_ACTIVITY = "mature_low_activity"
    HISTORICALLY_ADOPTED = "historically_adopted"
    DORMANT_DOMAIN = "dormant_domain"
    ACTIVE_REFERENCE = "active_reference"


class RepositoryFilter(ReexistBaseModel):
    """Deterministic filter criteria for repository candidate discovery."""

    languages: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)
    ecosystem: str | None = Field(default="python", max_length=64)
    min_stars: int | None = Field(default=None, ge=0)
    max_stars: int | None = Field(default=None, ge=0)
    min_forks: int | None = Field(default=None, ge=0)
    pushed_after: date | None = Field(default=None)
    pushed_before: date | None = Field(default=None)
    created_before: date | None = Field(default=None)
    license_spdx: list[str] = Field(default_factory=list)
    allow_archived: bool | None = Field(default=None)
    allow_forks: bool | None = Field(default=False)
    require_known_license: bool = Field(default=False)

    @model_validator(mode="after")
    def _validate_ranges(self) -> RepositoryFilter:
        if (
            self.min_stars is not None
            and self.max_stars is not None
            and self.min_stars > self.max_stars
        ):
            raise ValueError("min_stars cannot exceed max_stars.")
        if (
            self.pushed_after is not None
            and self.pushed_before is not None
            and self.pushed_after > self.pushed_before
        ):
            raise ValueError("pushed_after cannot be later than pushed_before.")
        return self


class SearchStrategy(ReexistBaseModel):
    """A single bounded GitHub repository search query."""

    name: str = Field(min_length=1, max_length=100)
    kind: SearchStrategyKind
    query: str = Field(min_length=1, max_length=500)
    sort: Literal["stars", "forks", "help-wanted-issues", "updated"] | None = Field(
        default="updated"
    )
    order: Literal["desc", "asc"] = Field(default="desc")
    max_pages: int = Field(default=2, ge=1, le=10)
    max_results: int = Field(default=30, ge=1, le=100)
    rationale: str = Field(min_length=1, max_length=500)


class DiscoveryRequest(ReexistBaseModel):
    """Input contract for AFTERLIFE repository discovery."""

    investigation_id: str = Field(min_length=1, max_length=128)
    objective: str = Field(min_length=1, max_length=2000)
    # Preserve the investigation narrative separately from outbound search terms.
    search_objective: str | None = Field(default=None, min_length=1, max_length=2000)
    target_repositories: list[str] = Field(default_factory=list)
    domain: str | None = Field(default=None, max_length=200)
    intent: DiscoveryIntent = Field(default=DiscoveryIntent.REVIVAL)
    preferences: DiscoveryPreferences | None = None
    filters: RepositoryFilter = Field(default_factory=RepositoryFilter)
    strategies: list[SearchStrategy] = Field(default_factory=list)
    max_candidates: int = Field(default=15, ge=1, le=100)
    request_budget: int = Field(default=25, ge=1, le=500)
    dormant_after_days: int = Field(default=365, ge=90, le=1825)
    reference_date: date | None = Field(default=None)

    @field_validator("target_repositories")
    @classmethod
    def _validate_target_repos(cls, targets: list[str]) -> list[str]:
        return [f"{owner}/{repo}" for owner, repo in (parse_repo_slug(t) for t in targets)]

    @model_validator(mode="after")
    def _validate_intent(self) -> DiscoveryRequest:
        if self.intent == DiscoveryIntent.EXPLICIT and not self.target_repositories:
            raise ValueError("Explicit discovery intent requires at least one target repository.")
        if self.intent == DiscoveryIntent.EXPLICIT and self.strategies:
            raise ValueError("Explicit discovery intent cannot combine free-text strategies.")
        return self


class CandidateProvenance(ReexistBaseModel):
    """Traceable origin for how a repository candidate was discovered."""

    source_url: AnyHttpUrl
    retrieved_at: AwareDatetime = Field(default_factory=utc_now)
    strategy_name: str = Field(min_length=1, max_length=100)
    query_used: str = Field(min_length=1, max_length=500)
    evidence_record: EvidenceRecord


class FilterEvaluation(ReexistBaseModel):
    """Outcome of applying one deterministic filter rule to a candidate."""

    filter_name: str = Field(min_length=1, max_length=64)
    outcome: FilterOutcome
    reason: str = Field(min_length=1, max_length=500)


class DiscoveryCandidate(ReexistBaseModel):
    """A deduplicated repository candidate with filter outcomes and provenance."""

    repository: GitHubRepository
    # Priority is a discovery ordering only. It is deliberately not an
    # opportunity-suitability score and must not be presented as one.
    priority_scope: Literal["discovery"] = Field(default="discovery")
    priority_score: float = Field(default=0.0, ge=0.0, le=100.0)
    priority_reasons: list[str] = Field(default_factory=list)
    filter_evaluations: list[FilterEvaluation] = Field(default_factory=list)
    has_unknown_metadata: bool = Field(default=False)
    provenance: list[CandidateProvenance] = Field(default_factory=list)


class DiscoveryDiagnostics(ReexistBaseModel):
    """Operational telemetry and completeness indicators for a discovery run."""

    strategies_executed: list[str] = Field(default_factory=list)
    total_raw_candidates: int = Field(default=0, ge=0)
    deduplicated_candidates: int = Field(default=0, ge=0)
    filtered_out_count: int = Field(default=0, ge=0)
    incomplete_searches: list[str] = Field(default_factory=list)
    search_cap_hit: bool = Field(default=False)
    partitioned_searches: list[str] = Field(default_factory=list)
    partitions_executed: int = Field(default=0, ge=0)
    requests_used: int = Field(default=0, ge=0)
    budget_exhausted: bool = Field(default=False)
    warnings: list[str] = Field(default_factory=list)


class DiscoveryResult(ReexistBaseModel):
    """Structured output of AFTERLIFE repository discovery."""

    investigation_id: str = Field(min_length=1, max_length=128)
    intent: DiscoveryIntent = Field(default=DiscoveryIntent.REVIVAL)
    candidates: list[DiscoveryCandidate] = Field(default_factory=list)
    preferences: DiscoveryPreferences | None = None
    rejected_candidates: list[DiscoveryCandidate] = Field(default_factory=list)
    diagnostics: DiscoveryDiagnostics = Field(default_factory=DiscoveryDiagnostics)
    errors: list[InvestigationError] = Field(default_factory=list)
    partial_info: PartialResultInfo = Field(default_factory=PartialResultInfo)
    unknowns: list[str] = Field(default_factory=list)
