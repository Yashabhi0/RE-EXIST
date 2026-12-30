"""Service interface contracts for the AFTERLIFE investigation pipeline."""

from __future__ import annotations

import asyncio
from enum import StrEnum
from typing import Protocol

from pydantic import AwareDatetime, Field

from reexist.afterlife.archaeology import TechnicalArchaeologyAssessment
from reexist.afterlife.demand import DemandAssessment
from reexist.afterlife.dependencies import DependencyHealthAssessment, VulnerabilityAssessment
from reexist.afterlife.discovery import DiscoveryResult
from reexist.afterlife.dormancy import DormancyAssessment
from reexist.afterlife.history import HistoricalAssessment
from reexist.afterlife.investigation.budget import BudgetSnapshot
from reexist.afterlife.licensing import LicenseAssessment
from reexist.afterlife.recovery import RecoveryAssessment
from reexist.models import (
    EvidenceRecord,
    InvestigationError,
    InvestigationRequest,
    InvestigationResult,
    InvestigationStatus,
    PartialResultInfo,
    ReexistBaseModel,
    utc_now,
)


class AfterlifeStageState(StrEnum):
    """Observed execution state of an AFTERLIFE stage."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    SKIPPED = "skipped"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AfterlifeProgressEvent(ReexistBaseModel):
    """Structured progress update emitted during an AFTERLIFE investigation."""

    investigation_id: str = Field(min_length=1)
    stage: str = Field(min_length=1)
    repository: str | None = Field(default=None)
    message: str = Field(min_length=1)
    timestamp: AwareDatetime = Field(default_factory=utc_now)
    state: AfterlifeStageState = AfterlifeStageState.RUNNING
    budget: BudgetSnapshot | None = None


class AfterlifeProviderStatus(StrEnum):
    """Observed provider outcome for an investigated candidate."""

    QUERIED = "queried"
    DISABLED = "disabled"
    UNAVAILABLE = "unavailable"
    QUERY_FAILED = "query_failed"
    BUDGET_LIMITED = "budget_limited"
    NOT_APPLICABLE = "not_applicable"
    NO_RELEVANT_FINDINGS = "no_relevant_findings"


class ProgressCallback(Protocol):
    """Optional callback invoked as pipeline stages start or complete."""

    def __call__(self, event: AfterlifeProgressEvent) -> None:
        """Handle a structured progress event."""
        ...


class AfterlifeCandidateReport(ReexistBaseModel):
    """Complete AFTERLIFE findings for one investigated repository."""

    repository: str = Field(min_length=3)
    dormancy: DormancyAssessment | None = Field(default=None)
    history: HistoricalAssessment | None = Field(default=None)
    demand: DemandAssessment | None = Field(default=None)
    archaeology: TechnicalArchaeologyAssessment | None = Field(default=None)
    dependency_health: DependencyHealthAssessment | None = Field(default=None)
    vulnerabilities: VulnerabilityAssessment | None = Field(default=None)
    license_assessment: LicenseAssessment | None = Field(default=None)
    recovery: RecoveryAssessment | None = Field(default=None)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    errors: list[InvestigationError] = Field(default_factory=list)
    provider_status: dict[str, AfterlifeProviderStatus] = Field(default_factory=dict)


class AfterlifeRunDiagnostics(ReexistBaseModel):
    """Standalone runtime measurements, where the transport exposes them."""

    budget: BudgetSnapshot | None = None
    requests_by_provider: dict[str, int] | None = None
    request_limits: dict[str, int] = Field(default_factory=dict)
    response_byte_limit: int | None = None


class AfterlifeInvestigationOutput(ReexistBaseModel):
    """Complete deterministic output of an AFTERLIFE investigation run."""

    investigation_id: str = Field(min_length=1)
    request_id: str = Field(min_length=1)
    status: InvestigationStatus
    discovery: DiscoveryResult | None = Field(default=None)
    candidate_reports: list[AfterlifeCandidateReport] = Field(default_factory=list)
    # In-progress evidence can precede its candidate report during cancellation.
    checkpoint_historical_ids: list[str] = Field(
        default_factory=list, exclude_if=lambda ids: not ids
    )
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    errors: list[InvestigationError] = Field(default_factory=list)
    partial_info: PartialResultInfo = Field(default_factory=PartialResultInfo)
    diagnostics: AfterlifeRunDiagnostics | None = None
    discovery_provider_status: AfterlifeProviderStatus | None = None
    started_at: AwareDatetime = Field(default_factory=utc_now)
    completed_at: AwareDatetime | None = Field(default=None)


class AfterlifeInvestigationService(Protocol):
    """Public AFTERLIFE service interface consumed by the shared reasoning agent and CLI."""

    async def investigate(
        self,
        request: InvestigationRequest,
        *,
        on_progress: ProgressCallback | None = None,
    ) -> InvestigationResult:
        """Execute a bounded AFTERLIFE investigation and return a shared InvestigationResult."""
        ...


class AfterlifeInvestigationCancelled(asyncio.CancelledError):
    """Cancellation carrying the findings obtained before it was delivered."""

    def __init__(self, result: InvestigationResult) -> None:
        super().__init__("AFTERLIFE investigation cancelled.")
        self.result = result
