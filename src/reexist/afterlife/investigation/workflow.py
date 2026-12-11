"""Deterministic end-to-end AFTERLIFE investigation pipeline."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from uuid import uuid4

from pydantic import ValidationError

from reexist.afterlife.archaeology import (
    StaticInspectionBudget,
    TechnicalArchaeologyAssessment,
    TechnicalArchaeologyService,
)
from reexist.afterlife.demand import SurvivingDemandService, WebResearchDemandProvider
from reexist.afterlife.dependencies import (
    DependencyHealthAssessment,
    VulnerabilityAssessment,
    assess_dependency_health,
    assess_dependency_vulnerabilities,
    build_dependency_inventory,
)
from reexist.afterlife.discovery import (
    DiscoveryIntent,
    DiscoveryRequest,
    RepositoryDiscoveryService,
    RepositoryFilter,
)
from reexist.afterlife.dormancy import classify_dormancy, extract_maintenance_signals
from reexist.afterlife.history import HistoricalArchaeologyService
from reexist.afterlife.investigation.adapter import to_shared_investigation_result
from reexist.afterlife.investigation.budget import ExecutionBudgetCoordinator, ResponseByteBudget
from reexist.afterlife.investigation.evidence import aggregate_evidence
from reexist.afterlife.investigation.models import (
    AfterlifeCandidateReport,
    AfterlifeInvestigationCancelled,
    AfterlifeInvestigationOutput,
    AfterlifeProgressEvent,
    AfterlifeProviderStatus,
    ProgressCallback,
)
from reexist.afterlife.licensing import assess_repository_license
from reexist.afterlife.recovery import assess_recovery
from reexist.intelligence.depsdev import DepsDevClient
from reexist.intelligence.github import (
    GitHubClient,
    GitHubClientError,
    GitHubLicenseInfo,
    GitHubNotFoundError,
    to_investigation_error,
)
from reexist.intelligence.osv import OSVClient
from reexist.intelligence.pypi import PyPIClient
from reexist.models import (
    ErrorSeverity,
    EvidenceRecord,
    InvestigationError,
    InvestigationRequest,
    InvestigationResult,
    InvestigationStatus,
    PartialResultInfo,
    SourceType,
    utc_now,
)
from reexist.tools.budget import RequestBudgetTracker


def _provider_status(
    *, enabled: bool, applicable: bool, has_findings: bool, failed: bool
) -> AfterlifeProviderStatus:
    if not enabled:
        return AfterlifeProviderStatus.DISABLED
    if failed:
        return AfterlifeProviderStatus.QUERY_FAILED
    if has_findings:
        return AfterlifeProviderStatus.QUERIED
    if applicable:
        return AfterlifeProviderStatus.NO_RELEVANT_FINDINGS
    return AfterlifeProviderStatus.NOT_APPLICABLE


class AfterlifePipeline:
    """Deterministic, LLM-free AFTERLIFE investigation workflow."""

    def __init__(
        self,
        github_client: GitHubClient,
        *,
        pypi_client: PyPIClient | None = None,
        osv_client: OSVClient | None = None,
        depsdev_client: DepsDevClient | None = None,
        web_provider: WebResearchDemandProvider | None = None,
        request_tracker: RequestBudgetTracker | None = None,
        response_budget: ResponseByteBudget | None = None,
    ) -> None:
        self._github = github_client
        self._pypi = pypi_client
        self._osv = osv_client
        self._depsdev = depsdev_client
        self._request_tracker = request_tracker
        self._response_budget = response_budget
        self._discovery = RepositoryDiscoveryService(github_client)
        self._history = HistoricalArchaeologyService(github_client)
        self._demand = SurvivingDemandService(
            github_client,
            pypi_client=pypi_client,
            web_provider=web_provider,
        )
        self._archaeology = TechnicalArchaeologyService(github_client)

    def _emit(
        self,
        callback: ProgressCallback | None,
        investigation_id: str,
        stage: str,
        message: str,
        repository: str | None = None,
    ) -> None:
        if callback is not None:
            callback(
                AfterlifeProgressEvent(
                    investigation_id=investigation_id,
                    stage=stage,
                    repository=repository,
                    message=message,
                )
            )

    async def run_detailed(
        self,
        request: InvestigationRequest,
        *,
        discovery_filter: RepositoryFilter | None = None,
        on_progress: ProgressCallback | None = None,
        _on_checkpoint: Callable[[AfterlifeInvestigationOutput], None] | None = None,
    ) -> AfterlifeInvestigationOutput:
        """Execute all AFTERLIFE stages deterministically and return detailed output."""
        investigation_id = str(uuid4())
        started_at = utc_now()
        coordinator = ExecutionBudgetCoordinator(
            request.budget,
            request_tracker=self._request_tracker,
            response_budget=self._response_budget,
        )
        all_errors: list[InvestigationError] = []
        all_unknowns: list[str] = []
        completed_stages: list[str] = []
        incomplete_stages: list[str] = []

        self._emit(on_progress, investigation_id, "discovery", "Discovering repository candidates")
        targets = [request.target_repository] if request.target_repository else []
        flt = discovery_filter or RepositoryFilter(languages=request.languages)
        discovery_req = DiscoveryRequest(
            investigation_id=investigation_id,
            objective=request.objective,
            target_repositories=targets,
            domain=request.domain,
            intent=DiscoveryIntent.REVIVAL,
            filters=flt,
            max_candidates=request.budget.max_candidates,
            request_budget=request.budget.max_requests,
        )
        discovery_res = await self._discovery.discover(discovery_req)
        if self._request_tracker is None:
            await coordinator.record_requests(discovery_res.diagnostics.requests_used)
        completed_stages.append("discovery")
        all_errors.extend(discovery_res.errors)
        all_unknowns.extend(discovery_res.unknowns)
        discovery_evidence = [
            provenance.evidence_record
            for candidate in discovery_res.candidates
            for provenance in candidate.provenance
        ]

        if not discovery_res.candidates and all_errors:
            budget_state = coordinator.snapshot()
            unavailable = any(
                error.code in {"GITHUB_AUTH_ERROR", "GITHUB_PERMISSION_DENIED", "GITHUB_NOT_FOUND"}
                for error in all_errors
            )
            github_status = (
                AfterlifeProviderStatus.UNAVAILABLE
                if unavailable
                else AfterlifeProviderStatus.QUERY_FAILED
            )
            self._emit(
                on_progress,
                investigation_id,
                "providers",
                f"github={github_status.value}",
            )
            return AfterlifeInvestigationOutput(
                investigation_id=investigation_id,
                request_id=request.request_id,
                status=InvestigationStatus.FAILED,
                discovery=discovery_res,
                errors=all_errors,
                unknowns=all_unknowns,
                partial_info=PartialResultInfo(
                    is_partial=True,
                    completed_stages=completed_stages,
                    incomplete_stages=["candidate_investigation"],
                    reason=budget_state.exhaustion_reason
                    or "No candidates retrieved due to provider errors.",
                    budget_exhausted=budget_state.exhausted
                    or discovery_res.diagnostics.budget_exhausted,
                ),
                started_at=started_at,
                completed_at=utc_now(),
            )

        reports: list[AfterlifeCandidateReport] = []

        def checkpoint(
            *, evidence_so_far: list[EvidenceRecord] | None = None, stage: str | None = None
        ) -> None:
            if _on_checkpoint is None:
                return
            evidence, _ = aggregate_evidence(
                discovery_evidence,
                *(report.evidence for report in reports),
                evidence_so_far or [],
            )
            _on_checkpoint(
                AfterlifeInvestigationOutput(
                    investigation_id=investigation_id,
                    request_id=request.request_id,
                    status=InvestigationStatus.CANCELLED,
                    discovery=discovery_res,
                    candidate_reports=reports,
                    evidence=evidence,
                    errors=all_errors,
                    unknowns=all_unknowns,
                    partial_info=PartialResultInfo(
                        is_partial=True,
                        completed_stages=[*completed_stages, stage] if stage else completed_stages,
                        incomplete_stages=["candidate_investigation"],
                        reason="Investigation cancelled before the remaining stages completed.",
                    ),
                    started_at=started_at,
                )
            )

        checkpoint()
        for candidate in discovery_res.candidates:
            if not await coordinator.try_reserve_candidate():
                incomplete_stages.append("remaining_candidates")
                break

            repo = candidate.repository
            full_name = repo.full_name
            cand_errors: list[InvestigationError] = []
            cand_unknowns: list[str] = []

            self._emit(
                on_progress,
                investigation_id,
                "history_and_dormancy",
                f"Investigating history and maintenance signals for {full_name}",
                repository=full_name,
            )
            history = await self._history.assess(
                full_name,
                investigation_id=investigation_id,
                repo=repo,
                issue_limit=20,
            )
            cand_errors.extend(history.errors)
            checkpoint(evidence_so_far=history.evidence, stage="historical_archaeology")
            commits = history.source_commits
            issues = history.source_issues

            try:
                prs = await self._github.list_pull_requests(full_name, max_pages=1, max_items=15)
            except asyncio.CancelledError:
                raise
            except (GitHubClientError, ValidationError, ValueError) as exc:
                prs = None
                cand_errors.append(to_investigation_error(exc, component="afterlife.pipeline.prs"))

            signals = extract_maintenance_signals(
                repo,
                repository_name=full_name,
                commits=commits,
                issues=issues,
                pull_requests=prs,
                readme_text=history.source_readme.decoded_text if history.source_readme else None,
            )
            dormancy = classify_dormancy(signals, evidence_records=history.evidence)

            self._emit(
                on_progress,
                investigation_id,
                "archaeology",
                f"Running static technical archaeology on {full_name}",
                repository=full_name,
            )
            remaining = min(coordinator.remaining_requests, self._github.remaining_budget)
            if (
                remaining <= 1
                or not coordinator.remaining_files
                or coordinator.remaining_bytes < 1024
            ):
                incomplete_stages.append("static_inspection")
                archaeology = TechnicalArchaeologyAssessment(
                    repository=full_name,
                    unknowns=["Insufficient remaining budget for static inspection."],
                    partial_info=PartialResultInfo(
                        is_partial=True, budget_exhausted=True, reason="Static inspection budget."
                    ),
                )
            else:
                archaeology = await self._archaeology.inspect(
                    full_name,
                    investigation_id=investigation_id,
                    ref=repo.default_branch,
                    commit_sha=commits[0].sha if commits else None,
                    budget=StaticInspectionBudget(
                        max_files=min(15, coordinator.remaining_files),
                        max_requests=min(15, remaining - 1),
                        max_total_bytes=min(500_000, coordinator.remaining_bytes),
                    ),
                )
            await coordinator.record_inspection(
                files=archaeology.inspected_files_count,
                total_bytes=archaeology.inspected_bytes_count,
            )
            cand_errors.extend(archaeology.errors)
            stage_evidence = [*history.evidence, *archaeology.evidence]
            checkpoint(evidence_so_far=stage_evidence, stage="technical_archaeology")

            pypi_pkg_name: str | None = None
            for manifest in archaeology.manifests:
                if manifest.package_name:
                    pypi_pkg_name = manifest.package_name
                    break

            self._emit(
                on_progress,
                investigation_id,
                "demand",
                f"Evaluating surviving demand for {full_name}",
                repository=full_name,
            )
            demand = await self._demand.assess(
                full_name,
                investigation_id=investigation_id,
                pypi_package=pypi_pkg_name,
                issues=issues or [],
                pull_requests=prs or [],
            )
            cand_errors.extend(demand.errors)
            stage_evidence.extend(demand.evidence)
            checkpoint(evidence_so_far=stage_evidence, stage="surviving_demand")

            self._emit(
                on_progress,
                investigation_id,
                "dependencies_and_security",
                f"Assessing dependencies, vulnerabilities, and license for {full_name}",
                repository=full_name,
            )
            inventory = build_dependency_inventory(archaeology.manifests)
            dep_health: DependencyHealthAssessment = await assess_dependency_health(
                inventory,
                pypi_client=self._pypi,
                depsdev_client=self._depsdev,
                investigation_id=investigation_id,
            )
            cand_errors.extend(dep_health.errors)
            stage_evidence.extend(dep_health.evidence)
            checkpoint(evidence_so_far=stage_evidence, stage="dependency_health")

            vuln_assessment: VulnerabilityAssessment = await assess_dependency_vulnerabilities(
                inventory,
                osv_client=self._osv,
                investigation_id=investigation_id,
            )
            cand_errors.extend(vuln_assessment.errors)
            stage_evidence.extend(vuln_assessment.evidence)
            checkpoint(evidence_so_far=stage_evidence, stage="vulnerability_assessment")

            lic_info: GitHubLicenseInfo | None = None
            license_lookup_failed = False
            try:
                lic_info = await self._github.get_license(full_name)
            except asyncio.CancelledError:
                raise
            except GitHubNotFoundError:
                lic_info = None
                cand_unknowns.append("No LICENSE file detected via GitHub license endpoint.")
            except (GitHubClientError, ValidationError, ValueError) as exc:
                license_lookup_failed = True
                cand_errors.append(
                    to_investigation_error(exc, component="afterlife.pipeline.license")
                )

            lic_assessment = assess_repository_license(
                repo,
                repository_name=full_name,
                license_info=lic_info,
                investigation_id=investigation_id,
                license_lookup_failed=license_lookup_failed,
            )

            recovery = assess_recovery(
                full_name,
                dormancy=dormancy,
                history=history,
                demand=demand,
                archaeology=archaeology,
                dependency_health=dep_health,
                vulnerabilities=vuln_assessment,
                license_assessment=lic_assessment,
            )

            cand_evidence, _ = aggregate_evidence(
                [p.evidence_record for p in candidate.provenance],
                history.evidence,
                demand.evidence,
                archaeology.evidence,
                dep_health.evidence,
                vuln_assessment.evidence,
                lic_assessment.evidence,
            )
            provider_status = {
                "github": AfterlifeProviderStatus.QUERIED,
                "pypi": _provider_status(
                    enabled=self._pypi is not None,
                    applicable=bool(pypi_pkg_name or inventory.entries),
                    has_findings=any(
                        ev.source_type == SourceType.PYPI_PACKAGE for ev in cand_evidence
                    ),
                    failed=any(error.code.startswith("PYPI") for error in cand_errors),
                ),
                "osv": _provider_status(
                    enabled=self._osv is not None,
                    applicable=bool(inventory.entries),
                    has_findings=any(item.advisories for item in vuln_assessment.items),
                    failed=bool(vuln_assessment.errors),
                ),
                "depsdev": _provider_status(
                    enabled=self._depsdev is not None,
                    applicable=any(
                        entry.resolved_version and not entry.is_dynamic_unresolved
                        for entry in inventory.entries
                    ),
                    has_findings=any(item.observed_dependency_nodes for item in dep_health.items),
                    failed=any(error.code.startswith("DEPS_DEV") for error in dep_health.errors),
                ),
            }
            self._emit(
                on_progress,
                investigation_id,
                "providers",
                ", ".join(
                    f"{provider}={status.value}" for provider, status in provider_status.items()
                ),
                repository=full_name,
            )
            cand_unknowns.extend(dep_health.unknowns)
            cand_unknowns.extend(recovery.unknowns)
            all_errors.extend(cand_errors)
            all_unknowns.extend(cand_unknowns)

            reports.append(
                AfterlifeCandidateReport(
                    repository=full_name,
                    dormancy=dormancy,
                    history=history,
                    demand=demand,
                    archaeology=archaeology,
                    dependency_health=dep_health,
                    vulnerabilities=vuln_assessment,
                    license_assessment=lic_assessment,
                    recovery=recovery,
                    evidence=cand_evidence,
                    unknowns=cand_unknowns,
                    errors=cand_errors,
                    provider_status=provider_status,
                )
            )
            checkpoint()

        if reports:
            completed_stages.append("candidate_investigation")

        aggregated_evidence, _ = aggregate_evidence(
            discovery_evidence, *(rep.evidence for rep in reports)
        )
        budget_snap = coordinator.snapshot()
        is_partial = bool(
            all_errors
            or incomplete_stages
            or discovery_res.partial_info.is_partial
            or budget_snap.exhausted
        )

        if not reports and all_errors:
            status = InvestigationStatus.FAILED
        elif is_partial:
            status = InvestigationStatus.PARTIAL
        else:
            status = InvestigationStatus.COMPLETED

        if not reports and not all_errors:
            all_unknowns.append("No matching repository candidates were found.")

        return AfterlifeInvestigationOutput(
            investigation_id=investigation_id,
            request_id=request.request_id,
            status=status,
            discovery=discovery_res,
            candidate_reports=reports,
            evidence=aggregated_evidence,
            unknowns=list(dict.fromkeys(all_unknowns)),
            errors=all_errors,
            partial_info=PartialResultInfo(
                is_partial=is_partial,
                completed_stages=completed_stages,
                incomplete_stages=incomplete_stages,
                reason=budget_snap.exhaustion_reason
                or ("Partial provider errors encountered." if all_errors else None),
                budget_exhausted=budget_snap.exhausted
                or any(e.code == "GITHUB_BUDGET_EXHAUSTED" for e in all_errors),
            ),
            started_at=started_at,
            completed_at=utc_now(),
        )

    async def investigate(
        self,
        request: InvestigationRequest,
        *,
        on_progress: ProgressCallback | None = None,
    ) -> InvestigationResult:
        """Execute a bounded AFTERLIFE investigation and return a shared InvestigationResult."""
        latest: AfterlifeInvestigationOutput | None = None

        def record_checkpoint(output: AfterlifeInvestigationOutput) -> None:
            nonlocal latest
            latest = output

        try:
            output = await self.run_detailed(
                request, on_progress=on_progress, _on_checkpoint=record_checkpoint
            )
        except asyncio.CancelledError as exc:
            if latest is not None and latest.evidence:
                raise AfterlifeInvestigationCancelled(
                    to_shared_investigation_result(
                        request, latest.model_copy(update={"completed_at": utc_now()})
                    )
                ) from exc
            raise
        except Exception as exc:
            err = InvestigationError(
                code="AFTERLIFE_PIPELINE_ERROR",
                message=f"Pipeline failed unexpectedly: {type(exc).__name__}",
                component="afterlife.pipeline",
                severity=ErrorSeverity.FATAL,
            )
            return InvestigationResult(
                request_id=request.request_id,
                mode=request.mode,
                status=InvestigationStatus.FAILED,
                summary="AFTERLIFE investigation failed unexpectedly.",
                errors=[err],
                completed_at=utc_now(),
            )
        return to_shared_investigation_result(request, output)
