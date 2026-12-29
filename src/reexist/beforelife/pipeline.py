"""End-to-end BEFORELIFE creation intelligence workflow and runtime composition."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from uuid import uuid4

import httpx
from pydantic import AwareDatetime, Field

from reexist.afterlife.investigation.budget import ResponseByteBudget
from reexist.afterlife.investigation.runtime import InvestigationTransport
from reexist.agent.config import ModelProviderConfig, ModelProviderKind
from reexist.agent.extraction import (
    TextCategory,
    TextClassificationInput,
    TextClassificationOutput,
    TextClassificationStage,
)
from reexist.agent.providers import create_model_provider
from reexist.agent.reasoning import EpistemicTag, ReasoningResult, ReasoningTask
from reexist.agent.runtime import AgentRuntime
from reexist.beforelife.adversarial import AdversarialValidationResult, AdversarialValidator
from reexist.beforelife.clustering import ClusteredProblemGroup, ProblemClusterer
from reexist.beforelife.clustering.clusterer import query_alignment
from reexist.beforelife.demand import DemandValidator
from reexist.beforelife.discovery import (
    BeforelifeDiscoveryService,
    HackerNewsForumAdapter,
    ObservationExtractor,
    ProblemObservation,
    StackExchangeForumAdapter,
)
from reexist.beforelife.discovery.extractor import assess_reliability
from reexist.beforelife.feasibility import CreationFeasibilityAnalyzer, CreationFeasibilityResult
from reexist.beforelife.gaps import CompetitiveGapAnalyzer
from reexist.beforelife.intelligence import BeforelifeIntelligenceGateway
from reexist.beforelife.mvp import MVPPlanner, MVPPlanningOutput
from reexist.beforelife.solutions import SolutionDiscoveryService
from reexist.discovery.context import research_query
from reexist.intelligence.github import GitHubClient, GitHubConfig, GitHubDiscussionsClient
from reexist.intelligence.pypi import PyPIClient, PyPIConfig
from reexist.memory import InvestigationRepository
from reexist.models import (
    AlternativeSolution,
    CompetitorAssessment,
    ConfidenceLevel,
    DemandAssessment,
    ErrorSeverity,
    EvidenceRecord,
    EvidenceReliability,
    FeasibilityStatus,
    InvestigationError,
    InvestigationMode,
    InvestigationRequest,
    InvestigationResult,
    InvestigationStatus,
    OpportunityAssessment,
    PartialResultInfo,
    ReexistBaseModel,
    Risk,
    UnifiedVerdict,
    utc_now,
)
from reexist.tools.budget import RequestBudgetExhaustedError, RequestBudgetTracker
from reexist.tools.http import HttpTransportConfig, SharedHttpTransport
from reexist.tools.research import DDGSWebSearchProvider, WebSearchProvider


class BeforelifeInvestigationCancelled(asyncio.CancelledError):
    """Cancellation error carrying partial BEFORELIFE investigation findings."""

    def __init__(
        self, result: InvestigationResult, details: BeforelifeInvestigationOutput | None = None
    ) -> None:
        super().__init__("BEFORELIFE investigation cancelled.")
        self.result = result
        self.details = details


class BeforelifeInvestigationOutput(ReexistBaseModel):
    """Detailed BEFORELIFE output across all BL-01 through BL-08 stages."""

    investigation_id: str = Field(default_factory=lambda: str(uuid4()))
    request_id: str
    observations: list[ProblemObservation] = Field(default_factory=list)
    clusters: list[ClusteredProblemGroup] = Field(default_factory=list)
    demand: DemandAssessment | None = Field(default=None)
    solutions: list[AlternativeSolution] = Field(default_factory=list)
    competitors: CompetitorAssessment | None = Field(default=None)
    adversarial: AdversarialValidationResult | None = Field(default=None)
    feasibility: CreationFeasibilityResult | None = Field(default=None)
    mvp_output: MVPPlanningOutput | None = Field(default=None)
    assessment: OpportunityAssessment | None = Field(default=None)
    primary_classification: ReasoningResult[TextClassificationOutput] | None = Field(default=None)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    preference_reasons: dict[str, list[str]] = Field(default_factory=dict)
    unknowns: list[str] = Field(default_factory=list)
    errors: list[InvestigationError] = Field(default_factory=list)
    partial_info: PartialResultInfo = Field(default_factory=PartialResultInfo)
    started_at: AwareDatetime = Field(default_factory=utc_now)
    completed_at: AwareDatetime | None = Field(default=None)


def _aggregate_evidence(*batches: list[EvidenceRecord]) -> list[EvidenceRecord]:
    by_id: dict[str, EvidenceRecord] = {}
    for batch in batches:
        for rec in batch:
            by_id.setdefault(rec.evidence_id, rec)
    return list(by_id.values())


def _resolve_provisional_verdict(
    *,
    demand: DemandAssessment | None,
    competitors: CompetitorAssessment | None,
    adversarial: AdversarialValidationResult | None,
    feasibility: CreationFeasibilityResult | None,
    is_partial: bool,
) -> tuple[UnifiedVerdict, ConfidenceLevel, str]:
    if demand is None or competitors is None:
        return (
            UnifiedVerdict.INVESTIGATE,
            ConfidenceLevel.INSUFFICIENT,
            "Insufficient evidence collected to complete BEFORELIFE assessment.",
        )

    if adversarial is not None and adversarial.should_reject:
        return (
            UnifiedVerdict.PASS,
            ConfidenceLevel.MODERATE
            if demand.demand_signal_strength != ConfidenceLevel.INSUFFICIENT
            else ConfidenceLevel.LOW,
            "; ".join(adversarial.rejection_reasons)[:2000],
        )

    if feasibility is not None and feasibility.assessment.status == FeasibilityStatus.INFEASIBLE:
        return (
            UnifiedVerdict.PASS,
            ConfidenceLevel.MODERATE,
            "; ".join(feasibility.assessment.blockers)[:2000]
            or "Technical or legal feasibility is infeasible.",
        )

    if demand.demand_signal_strength in {ConfidenceLevel.LOW, ConfidenceLevel.INSUFFICIENT}:
        return (
            UnifiedVerdict.INVESTIGATE,
            ConfidenceLevel.LOW
            if demand.demand_signal_strength == ConfidenceLevel.LOW
            else ConfidenceLevel.INSUFFICIENT,
            "Demand evidence is currently weak or single-source; gather independent corroboration.",
        )

    if is_partial:
        return (
            UnifiedVerdict.PROTOTYPE,
            ConfidenceLevel.LOW,
            (
                "Partial investigation shows promising demand; run a bounded prototype "
                "after verifying missing stages."
            ),
        )

    if (
        demand.demand_signal_strength == ConfidenceLevel.HIGH
        and not demand.contradictory_evidence_refs
    ):
        return (
            UnifiedVerdict.BUILD,
            ConfidenceLevel.HIGH,
            "Strong multi-source demand, defensible competitive gaps, and feasible zero-cost MVP.",
        )

    return (
        UnifiedVerdict.PROTOTYPE,
        ConfidenceLevel.MODERATE,
        "Moderate demand with defensible gaps; validate with a bounded prototype.",
    )


class BeforelifePipeline:
    """Coordinates BL-01..BL-08 and adapts results to shared InvestigationResult."""

    def __init__(
        self,
        *,
        discovery: BeforelifeDiscoveryService,
        solution_discovery: SolutionDiscoveryService,
        adversarial_validator: AdversarialValidator | None = None,
        extractor: ObservationExtractor | None = None,
        clusterer: ProblemClusterer | None = None,
        demand_validator: DemandValidator | None = None,
        gap_analyzer: CompetitiveGapAnalyzer | None = None,
        feasibility_analyzer: CreationFeasibilityAnalyzer | None = None,
        mvp_planner: MVPPlanner | None = None,
        classifier: TextClassificationStage | None = None,
    ) -> None:
        self._discovery = discovery
        self._solution_discovery = solution_discovery
        self._adversarial = adversarial_validator or AdversarialValidator()
        self._extractor = extractor or ObservationExtractor()
        self._clusterer = clusterer or ProblemClusterer()
        self._demand = demand_validator or DemandValidator()
        self._gaps = gap_analyzer or CompetitiveGapAnalyzer()
        self._feasibility = feasibility_analyzer or CreationFeasibilityAnalyzer()
        self._mvp = mvp_planner or MVPPlanner()
        self._classifier = classifier

    async def run_detailed(self, request: InvestigationRequest) -> BeforelifeInvestigationOutput:
        """Execute BL-01..BL-08 within request deadline, preserving partial findings."""
        inv_id = str(uuid4())
        started_at = utc_now()
        observations: list[ProblemObservation] = []
        clusters: list[ClusteredProblemGroup] = []
        demand: DemandAssessment | None = None
        solutions: list[AlternativeSolution] = []
        sol_evidence: list[EvidenceRecord] = []
        competitors: CompetitorAssessment | None = None
        adversarial: AdversarialValidationResult | None = None
        feasibility: CreationFeasibilityResult | None = None
        mvp_output: MVPPlanningOutput | None = None
        assessment: OpportunityAssessment | None = None
        primary_classification: ReasoningResult[TextClassificationOutput] | None = None

        errors: list[InvestigationError] = []
        preference_reasons: dict[str, list[str]] = {}
        unknowns: list[str] = []
        completed_stages: list[str] = []
        incomplete_stages: list[str] = []
        budget_exhausted = False

        def _build_output(
            is_partial: bool, reason: str | None = None
        ) -> BeforelifeInvestigationOutput:
            all_evidence = _aggregate_evidence(
                [obs.source_evidence for obs in observations],
                sol_evidence,
                adversarial.contradictory_evidence if adversarial else [],
            )
            return BeforelifeInvestigationOutput(
                investigation_id=inv_id,
                request_id=request.request_id,
                observations=observations,
                clusters=clusters,
                demand=demand,
                solutions=solutions,
                competitors=competitors,
                adversarial=adversarial,
                feasibility=feasibility,
                mvp_output=mvp_output,
                assessment=assessment,
                primary_classification=primary_classification,
                evidence=all_evidence,
                preference_reasons=preference_reasons,
                unknowns=list(dict.fromkeys(unknowns)),
                errors=errors,
                partial_info=PartialResultInfo(
                    is_partial=is_partial,
                    completed_stages=completed_stages,
                    incomplete_stages=incomplete_stages,
                    reason=reason,
                    budget_exhausted=budget_exhausted,
                ),
                started_at=started_at,
                completed_at=utc_now(),
            )

        try:
            async with asyncio.timeout(request.budget.max_duration_seconds):
                # BL-01: Discovery & Observation Extraction
                batch = await self._discovery.discover(request)
                preference_reasons.update(batch.preference_reasons)
                errors.extend(batch.errors)
                if batch.partial_info.budget_exhausted:
                    budget_exhausted = True
                if batch.partial_info.is_partial:
                    incomplete_stages.extend(batch.partial_info.incomplete_stages)
                # Stable ties retain discovery preference order.
                quality = {
                    EvidenceReliability.HIGH: 3,
                    EvidenceReliability.MODERATE: 2,
                    EvidenceReliability.LOW: 1,
                }
                ranked = []
                seen = set()
                for item in batch.candidates:
                    alignment = query_alignment(request.objective, item.title, item.raw_text)
                    if not any(alignment) or item.candidate_id in seen:
                        continue
                    seen.add(item.candidate_id)
                    ranked.append((alignment, quality.get(assess_reliability(item), 0), item))
                ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
                observations = self._extractor.extract_many(
                    [row[2] for row in ranked[: request.budget.max_candidates]],
                    investigation_id=inv_id,
                )
                for obs in observations:
                    unknowns.extend(obs.uncertainties)
                completed_stages.append("problem_discovery")

                if not observations:
                    unknowns.append(
                        "No sufficiently relevant candidate was found for the given objective."
                    )
                    return _build_output(
                        is_partial=bool(errors or incomplete_stages),
                        reason="No problem observations discovered."
                        if not errors
                        else "Discovery yielded no observations due to errors/budget.",
                    )

                # BL-02: Clustering & Deduplication
                clusters = self._clusterer.cluster(observations, objective=request.objective)
                completed_stages.append("problem_clustering")
                primary = clusters[0]
                topic = research_query(request.objective, primary.cluster.summary)
                unknowns.extend(primary.uncertainties)

                # BL-03: Demand Validation
                demand = self._demand.assess(primary)
                completed_stages.append("demand_validation")

                # BL-04: Existing Solution Discovery
                if not budget_exhausted:
                    lang = request.languages[0] if request.languages else None
                    sol_res = await self._solution_discovery.discover(
                        topic,
                        investigation_id=inv_id,
                        preferences=request.preferences,
                        language=lang,
                    )
                    unknowns.extend(sol_res.uncertainties)
                    solutions = sol_res.solutions
                    sol_evidence = sol_res.evidence
                    errors.extend(sol_res.errors)
                    if sol_res.partial_info.budget_exhausted:
                        budget_exhausted = True
                    if sol_res.partial_info.is_partial:
                        incomplete_stages.extend(sol_res.partial_info.incomplete_stages)
                    completed_stages.append("solution_discovery")
                else:
                    incomplete_stages.append("solution_discovery")

                # BL-05: Competitive Gap Analysis
                competitors = self._gaps.analyze(primary.cluster, demand, solutions)
                completed_stages.append("gap_analysis")

                # BL-07 (Feasibility before adversarial check so cost/license informs BL-06)
                feasibility = self._feasibility.assess(
                    request, primary.cluster, demand, competitors
                )
                unknowns.extend(feasibility.assessment.unknown_factors)
                completed_stages.append("technical_feasibility")

                # BL-06: Adversarial Validation
                if not budget_exhausted:
                    adversarial = await self._adversarial.validate(
                        topic,
                        investigation_id=inv_id,
                        demand=demand,
                        competitors=competitors,
                        feasibility=feasibility.assessment,
                        zero_cost_required=not request.budget.allow_paid_providers,
                    )
                    errors.extend(adversarial.errors)
                    competitors = competitors.model_copy(
                        update={"adversarial_counter_arguments": adversarial.counter_arguments}
                    )
                    completed_stages.append("adversarial_validation")
                else:
                    incomplete_stages.append("adversarial_validation")

                # BL-08: MVP Planning (omitted if rejected by adversarial/feasibility)
                should_skip_mvp = (adversarial is not None and adversarial.should_reject) or (
                    feasibility.assessment.status == FeasibilityStatus.INFEASIBLE
                )
                if not should_skip_mvp:
                    mvp_output = self._mvp.build_plan(
                        request,
                        primary.cluster,
                        demand,
                        competitors,
                        feasibility.assessment,
                        feasibility.risks,
                    )
                    completed_stages.append("mvp_planning")

                assessment = OpportunityAssessment(
                    primary_cluster=primary.cluster,
                    secondary_clusters=[c.cluster for c in clusters[1:4]],
                    demand=demand,
                    competitors=competitors,
                    feasibility=feasibility.assessment,
                    mvp_plan=mvp_output.plan if mvp_output else None,
                    key_assumptions=mvp_output.plan.assumptions if mvp_output else [],
                )
                if self._classifier is not None:
                    lead = next(
                        obs
                        for obs in observations
                        if obs.observation_id in primary.cluster.member_problem_ids
                    )
                    primary_classification = await self._classifier.execute_model_assisted(
                        ReasoningTask[TextClassificationInput, TextClassificationOutput](
                            task_id="beforelife.classify_primary",
                            description="Classify the lead observation as an advisory signal.",
                            input_data=TextClassificationInput(text=lead.source_evidence.extract),
                        )
                    )
                    category = primary_classification.output_data.category
                    if (
                        primary_classification.epistemic_tag is EpistemicTag.MODEL_ASSISTED
                        and category is not TextCategory.UNKNOWN
                    ):
                        assessment.key_assumptions.append(
                            f"Model-assisted interpretation of {lead.source_evidence.evidence_id}: "
                            f"{category.value}. Requires verification."
                        )
                    code = primary_classification.fallback_error_code
                    if code is not None:
                        errors.append(
                            InvestigationError(
                                code=code,
                                message="Model classification used the deterministic fallback.",
                                component="beforelife.classification",
                            )
                        )
                        budget_exhausted |= code == "MODEL_BUDGET_EXHAUSTED"
                    completed_stages.append("text_classification")
                is_partial = bool(errors or incomplete_stages or budget_exhausted)
                return _build_output(
                    is_partial=is_partial,
                    reason="One or more stages were incomplete or budget-bounded."
                    if is_partial
                    else None,
                )
        except TimeoutError:
            errors.append(
                InvestigationError(
                    code="INVESTIGATION_DEADLINE_EXCEEDED",
                    message=(
                        "BEFORELIFE investigation exceeded max_duration_seconds="
                        f"{request.budget.max_duration_seconds}."
                    ),
                    component="beforelife.pipeline",
                    severity=ErrorSeverity.RECOVERABLE,
                    retryable=False,
                )
            )
            incomplete_stages.append("deadline_reached")
            return _build_output(is_partial=True, reason="Investigation deadline exceeded.")
        except RequestBudgetExhaustedError as exc:
            budget_exhausted = True
            errors.append(
                InvestigationError(
                    code=exc.code,
                    message=str(exc),
                    component="beforelife.pipeline",
                    severity=ErrorSeverity.RECOVERABLE,
                    retryable=False,
                )
            )
            incomplete_stages.append("budget_exhausted")
            return _build_output(is_partial=True, reason=str(exc))
        except asyncio.CancelledError as exc:
            output = _build_output(is_partial=True, reason="Investigation cancelled.")
            partial_res = self.to_investigation_result(request, output, cancelled=True)
            raise BeforelifeInvestigationCancelled(partial_res, output) from exc

    def to_investigation_result(
        self,
        request: InvestigationRequest,
        output: BeforelifeInvestigationOutput,
        *,
        cancelled: bool = False,
    ) -> InvestigationResult:
        """Adapt BeforelifeInvestigationOutput to the shared InvestigationResult contract."""
        is_partial = output.partial_info.is_partial
        verdict, confidence, rationale = _resolve_provisional_verdict(
            demand=output.demand,
            competitors=output.competitors,
            adversarial=output.adversarial,
            feasibility=output.feasibility,
            is_partial=is_partial,
        )

        if cancelled:
            status = InvestigationStatus.CANCELLED
        elif is_partial:
            status = InvestigationStatus.PARTIAL
        else:
            status = InvestigationStatus.COMPLETED

        if output.clusters:
            summary = (
                f"Investigated '{output.clusters[0].cluster.canonical_title}' "
                f"across {len(output.observations)} observation(s); "
                f"provisional recommendation: {verdict.value.upper()}."
            )
        else:
            summary = f"BEFORELIFE investigation for '{request.objective}' found no observations."

        risks: list[Risk] = list(output.feasibility.risks) if output.feasibility else []

        return InvestigationResult(
            investigation_id=output.investigation_id,
            request_id=request.request_id,
            mode=InvestigationMode.BEFORELIFE,
            status=status,
            summary=summary[:4000],
            verdict=verdict,
            verdict_rationale=rationale[:2000],
            confidence=confidence,
            opportunity_score=None,
            feasibility=output.feasibility.assessment if output.feasibility else None,
            alternatives=output.solutions,
            risks=risks,
            evidence=output.evidence,
            preference_reasons=output.preference_reasons,
            unknowns=output.unknowns,
            errors=output.errors,
            partial_info=output.partial_info,
            beforelife_assessment=output.assessment,
            started_at=output.started_at,
            completed_at=output.completed_at or utc_now(),
        )

    async def investigate(
        self,
        request: InvestigationRequest,
        *,
        repository: InvestigationRepository | None = None,
        on_details: Callable[[BeforelifeInvestigationOutput], None] | None = None,
    ) -> InvestigationResult:
        """Run BL-01..BL-08, return InvestigationResult, and optionally persist via SQLite."""
        try:
            output = await self.run_detailed(request)
        except BeforelifeInvestigationCancelled as exc:
            if on_details is not None and exc.details is not None:
                on_details(exc.details)
            raise
        if on_details is not None:
            on_details(output)
        result = self.to_investigation_result(request, output)
        if repository is not None:
            repository.save_result(request, result)
        return result


@asynccontextmanager
async def open_beforelife_pipeline(
    request: InvestigationRequest,
    *,
    github_config: GitHubConfig | None = None,
    pypi_config: PyPIConfig | None = None,
    enable_web_search: bool = True,
    http_transport: httpx.AsyncBaseTransport | None = None,
    model_provider: ModelProviderConfig | None = None,
    request_tracker: RequestBudgetTracker | None = None,
    response_budget: ResponseByteBudget | None = None,
    investigation_deadline: float | None = None,
) -> AsyncIterator[BeforelifePipeline]:
    """Compose a budget-bounded BEFORELIFE pipeline sharing one RequestBudgetTracker."""
    if (
        model_provider
        and model_provider.requires_api_key
        and not request.budget.allow_paid_providers
    ):
        raise ValueError("Credentialed model providers require investigation budget opt-in.")
    tracker = request_tracker or RequestBudgetTracker.from_investigation_budget(request.budget)
    pypi_cfg = pypi_config or PyPIConfig()
    local_deadline = asyncio.get_running_loop().time() + request.budget.max_duration_seconds
    deadline = min(local_deadline, investigation_deadline or local_deadline)

    def transport(provider: str, limit: int) -> httpx.AsyncBaseTransport | None:
        if request_tracker is None:
            return http_transport
        return InvestigationTransport(
            http_transport or httpx.AsyncHTTPTransport(),
            tracker,
            provider,
            deadline,
            max_response_bytes=limit,
            response_budget=response_budget,
        )

    async with AsyncExitStack() as stack:
        gh_cfg = github_config or GitHubConfig.from_env()
        gh_client = await stack.enter_async_context(
            GitHubClient(gh_cfg, http_transport=transport("github", gh_cfg.max_response_bytes))
        )
        disc_client: GitHubDiscussionsClient | None = None
        if gh_cfg.is_authenticated:
            disc_client = await stack.enter_async_context(
                GitHubDiscussionsClient(
                    gh_cfg,
                    budget_tracker=tracker,
                    http_transport=http_transport,
                    accept_response_bytes=response_budget.accept if response_budget else None,
                )
            )
        pypi_client = await stack.enter_async_context(
            PyPIClient(pypi_cfg, http_transport=transport("pypi", pypi_cfg.max_response_bytes))
        )
        shared_http = await stack.enter_async_context(
            SharedHttpTransport(
                HttpTransportConfig(
                    timeout_seconds=min(20.0, float(request.budget.max_duration_seconds))
                ),
                http_transport=http_transport,
                budget_tracker=tracker,
                accept_response_bytes=response_budget.accept if response_budget else None,
            )
        )
        web_search: WebSearchProvider | None = (
            DDGSWebSearchProvider(budget_tracker=tracker) if enable_web_search else None
        )
        gateway = BeforelifeIntelligenceGateway(
            github_client=gh_client,
            discussions_client=disc_client,
            pypi_client=pypi_client,
        )
        pipeline = BeforelifePipeline(
            discovery=BeforelifeDiscoveryService(
                intelligence=gateway,
                hackernews=HackerNewsForumAdapter(shared_http),
                stackexchange=StackExchangeForumAdapter(shared_http),
                web_search=web_search,
            ),
            solution_discovery=SolutionDiscoveryService(
                intelligence=gateway,
                web_search=web_search,
            ),
            adversarial_validator=AdversarialValidator(web_search=web_search),
            classifier=(
                TextClassificationStage(
                    AgentRuntime(
                        create_model_provider(model_provider),
                        http_transport=shared_http,
                        max_tokens=request.budget.max_tokens,
                    )
                )
                if model_provider is not None
                and model_provider.provider is not ModelProviderKind.TEST
                else None
            ),
        )
        yield pipeline
