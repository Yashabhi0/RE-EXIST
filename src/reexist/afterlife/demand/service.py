"""Surviving demand assessment service combining GitHub, PyPI, and optional web providers."""

from __future__ import annotations

import asyncio
from typing import Protocol

from pydantic import AnyUrl, ValidationError

from reexist.afterlife.demand.community import analyze_community_demand
from reexist.afterlife.demand.deduplicator import deduplicate_demand_observations
from reexist.afterlife.demand.models import (
    DemandAssessment,
    DemandObservation,
    DemandSignalKind,
    DemandStatus,
)
from reexist.intelligence.github import (
    GitHubClient,
    GitHubClientError,
    GitHubIssue,
    GitHubPullRequest,
    to_investigation_error,
)
from reexist.intelligence.pypi import (
    PyPIBudgetExhaustedError,
    PyPIClient,
    PyPIClientError,
    PyPINotFoundError,
)
from reexist.models import (
    ClaimEpistemicStatus,
    ConfidenceLevel,
    ErrorSeverity,
    EvidenceRecord,
    EvidenceReliability,
    InvestigationError,
    PartialResultInfo,
    SourceType,
)


class WebResearchDemandProvider(Protocol):
    """Approved external web research interface (implemented by BEFORELIFE/shared)."""

    async def find_demand_signals(
        self,
        repository: str,
        *,
        investigation_id: str,
    ) -> list[DemandObservation]:
        """Return web-sourced demand observations for a repository."""
        ...


class SurvivingDemandService:
    """Evaluates whether a dormant project's problem remains relevant."""

    def __init__(
        self,
        github_client: GitHubClient,
        *,
        pypi_client: PyPIClient | None = None,
        web_provider: WebResearchDemandProvider | None = None,
    ) -> None:
        self._github = github_client
        self._pypi = pypi_client
        self._web = web_provider

    async def assess(
        self,
        full_name: str,
        *,
        investigation_id: str,
        pypi_package: str | None = None,
        issues: list[GitHubIssue] | None = None,
        pull_requests: list[GitHubPullRequest] | None = None,
    ) -> DemandAssessment:
        """Assess surviving demand from community signals, verified PyPI mapping, and web."""
        completed_stages: list[str] = []
        incomplete_stages: list[str] = []
        errors: list[InvestigationError] = []
        unknowns: list[str] = []
        observations: list[DemandObservation] = []

        if issues is None:
            try:
                issues = await self._github.list_issues(full_name, max_pages=1, max_items=30)
                completed_stages.append("github_issues")
            except asyncio.CancelledError:
                raise
            except (GitHubClientError, ValidationError, ValueError) as exc:
                incomplete_stages.append("github_issues")
                errors.append(to_investigation_error(exc, component="afterlife.demand.issues"))

        if pull_requests is None:
            try:
                pull_requests = await self._github.list_pull_requests(
                    full_name, max_pages=1, max_items=20
                )
                completed_stages.append("github_pull_requests")
            except asyncio.CancelledError:
                raise
            except (GitHubClientError, ValidationError, ValueError) as exc:
                incomplete_stages.append("github_pull_requests")
                errors.append(to_investigation_error(exc, component="afterlife.demand.prs"))

        historical_issue_ids: set[str] = set()
        observations.extend(
            analyze_community_demand(
                historical_issue_ids=historical_issue_ids,
                repository=full_name,
                investigation_id=investigation_id,
                issues=issues,
                pull_requests=pull_requests,
                quarantined_notes=unknowns,
            )
        )

        if any(note.startswith("Rejected PR") for note in unknowns):
            incomplete_stages.append("github_pull_request_attribution")

        if self._pypi is not None and pypi_package:
            try:
                pkg = await self._pypi.get_package(pypi_package)
                completed_stages.append("pypi_metadata")
                if pkg.matches_github_repository(full_name):
                    pkg_url = AnyUrl(
                        str(pkg.package_url or f"https://pypi.org/project/{pkg.name}/")
                    )
                    summary = (
                        f"Verified PyPI package '{pkg.name}' (v{pkg.version}, "
                        f"{len(pkg.releases)} releases)."
                    )
                    if pkg.recent_downloads is not None:
                        summary += f" Recent downloads: {pkg.recent_downloads}."
                    else:
                        unknowns.append("Verified PyPI download counts are unavailable.")
                    observations.append(
                        DemandObservation(
                            observation_id=f"pypi-{pkg.name}",
                            kind=DemandSignalKind.PACKAGE_PRESENCE,
                            summary=summary,
                            epistemic_status=ClaimEpistemicStatus.VERIFIED_OBSERVATION,
                            reliability=EvidenceReliability.HIGH,
                            source_url=pkg_url,
                            evidence_record=EvidenceRecord(
                                evidence_id=f"ev-pypi-{pkg.name}",
                                investigation_id=investigation_id,
                                source_url=pkg_url,
                                source_type=SourceType.PYPI_PACKAGE,
                                claim=summary,
                                extract=f"name={pkg.name}, version={pkg.version}",
                                epistemic_status=ClaimEpistemicStatus.VERIFIED_OBSERVATION,
                                reliability=EvidenceReliability.HIGH,
                            ),
                        )
                    )
                else:
                    unknowns.append(
                        f"PyPI package '{pkg.name}' does not link back to {full_name}; "
                        "mapping unverified."
                    )
            except asyncio.CancelledError:
                raise
            except PyPINotFoundError as exc:
                unknowns.append(str(exc))
                completed_stages.append("pypi_metadata")
            except (PyPIClientError, ValidationError, ValueError) as exc:
                incomplete_stages.append("pypi_metadata")
                errors.append(
                    InvestigationError(
                        code="PYPI_ERROR",
                        details={"budget_limited": "true"}
                        if isinstance(exc, PyPIBudgetExhaustedError)
                        else {},
                        message=str(exc),
                        component="afterlife.demand.pypi",
                        severity=ErrorSeverity.RECOVERABLE,
                    )
                )
        else:
            unknowns.append("No verified PyPI package mapping provided.")

        if self._web is not None:
            try:
                web_obs = await self._web.find_demand_signals(
                    full_name,
                    investigation_id=investigation_id,
                )
                observations.extend(web_obs)
                completed_stages.append("web_research")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                incomplete_stages.append("web_research")
                errors.append(
                    InvestigationError(
                        code="WEB_RESEARCH_ERROR",
                        message=f"Web demand lookup failed: {type(exc).__name__}",
                        component="afterlife.demand.web",
                        severity=ErrorSeverity.RECOVERABLE,
                    )
                )
        else:
            unknowns.append("External web demand research not configured.")

        deduped = deduplicate_demand_observations(observations)
        positive_kinds = {
            DemandSignalKind.COMPATIBILITY_REQUEST,
            DemandSignalKind.FEATURE_REQUEST,
            DemandSignalKind.CONTINUED_USAGE,
            DemandSignalKind.REPLACEMENT_REQUEST,
            DemandSignalKind.DOWNSTREAM_DEPENDENCY,
        }
        current = [obs for obs in deduped if not obs.historical_only]
        if len(current) < len(deduped):
            unknowns.append("Closed or out-of-window reports do not establish current demand.")
        independent_pos = sum(
            1 for obs in current if obs.is_independent and obs.kind in positive_kinds
        )
        negative_count = sum(
            1
            for obs in current
            if obs.is_independent and obs.kind == DemandSignalKind.DECLINING_RELEVANCE
        )

        contradictions: list[str] = []
        if independent_pos > 0 and negative_count > 0:
            contradictions.append(
                f"Observed {independent_pos} positive demand signal(s) alongside "
                f"{negative_count} declining-relevance signal(s)."
            )
            status = DemandStatus.CONTRADICTORY
            confidence = ConfidenceLevel.LOW
        elif negative_count > 0 and independent_pos == 0:
            status = DemandStatus.POTENTIALLY_OBSOLETE
            confidence = ConfidenceLevel.MODERATE if negative_count >= 2 else ConfidenceLevel.LOW
        elif independent_pos >= 2:
            status = DemandStatus.DEMONSTRATED
            confidence = ConfidenceLevel.MODERATE
        elif independent_pos == 1 or any(
            obs.kind == DemandSignalKind.PACKAGE_PRESENCE for obs in deduped
        ):
            status = DemandStatus.LIMITED_EVIDENCE
            confidence = ConfidenceLevel.LOW
        else:
            status = DemandStatus.UNKNOWN
            confidence = ConfidenceLevel.INSUFFICIENT

        evidence = [obs.evidence_record for obs in deduped if obs.evidence_record is not None]
        is_partial = bool(incomplete_stages)

        return DemandAssessment(
            repository=full_name,
            status=status,
            confidence=confidence,
            observations=deduped,
            historical_issue_ids=sorted(historical_issue_ids),
            independent_signal_count=independent_pos,
            negative_signal_count=negative_count,
            contradictions=contradictions,
            unknowns=unknowns,
            evidence=evidence,
            errors=errors,
            partial_info=PartialResultInfo(
                is_partial=is_partial,
                completed_stages=completed_stages,
                incomplete_stages=incomplete_stages,
                reason="One or more demand data sources failed." if is_partial else None,
                budget_exhausted=any(e.code == "GITHUB_BUDGET_EXHAUSTED" for e in errors),
            ),
        )
