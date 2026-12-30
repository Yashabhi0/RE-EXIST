"""Foundation routing and orchestration for RE:EXIST shared agent.

Routes investigation requests to BEFORELIFE and/or AFTERLIFE foundations based
on investigation mode, enforces per-foundation budget splitting, merges evidence
and errors, and preserves partial results on failure or cancellation.

Design principles:
- Mode routing is explicit and exhaustive (no default fallthrough)
- Each foundation receives its own budget tracker (no double-counting)
- EXPLORE runs both foundations; COMPARE runs both + cross-links evidence
- Failures in one foundation do not block the other in multi-foundation modes
- Cancellation propagates but preserves partial results collected so far
- No cross-foundation internal imports (only published entry points)
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import TYPE_CHECKING

from reexist.agent.exceptions import OrchestrationError
from reexist.agent.synthesis import CrossEvidenceSynthesizer, reconcile_evidence
from reexist.models import (
    ConfidenceAssessment,
    ConfidenceLevel,
    ErrorSeverity,
    InvestigationError,
    InvestigationMode,
    InvestigationRequest,
    InvestigationResult,
    InvestigationStatus,
    OpportunityVerdict,
    PartialResultInfo,
    ScoreBreakdown,
    UnifiedVerdict,
    utc_now,
)
from reexist.models.cross_lifecycle import CrossLifecycleDiscovery
from reexist.scoring import ConfidenceEvaluator, OpportunityScorer, VerdictResolver

if TYPE_CHECKING:
    from reexist.afterlife import AfterlifePipeline
    from reexist.afterlife.investigation.models import AfterlifeInvestigationOutput
    from reexist.agent.cross_lifecycle_research import CrossLifecycleRepositoryResearch
    from reexist.beforelife import BeforelifeInvestigationOutput, BeforelifePipeline

# Type aliases for pipeline factory functions (async context managers)
BeforelifeFactory = Callable[
    [InvestigationRequest], AbstractAsyncContextManager["BeforelifePipeline"]
]
AfterlifeFactory = Callable[
    [InvestigationRequest], AbstractAsyncContextManager["AfterlifePipeline"]
]
LinkedResearchFactory = Callable[
    [InvestigationRequest], AbstractAsyncContextManager["CrossLifecycleRepositoryResearch"]
]
_CONFIDENCE_ORDER = {
    ConfidenceLevel.INSUFFICIENT: 0,
    ConfidenceLevel.LOW: 1,
    ConfidenceLevel.MODERATE: 2,
    ConfidenceLevel.HIGH: 3,
}


def _attach_assessment(
    result: InvestigationResult,
    score: ScoreBreakdown,
    confidence: ConfidenceAssessment,
    verdict: OpportunityVerdict,
) -> InvestigationResult:
    return InvestigationResult.model_validate(
        {
            **dict(result),
            "score_breakdown": score,
            "opportunity_score": score.weighted_total,
            "confidence_assessment": confidence,
            "confidence": confidence.level,
            "opportunity_verdict": verdict,
            "verdict": verdict.verdict,
            "verdict_rationale": verdict.rationale,
        }
    )


class AgentOrchestrator:
    """Routes investigation requests to published foundation entry points.

    Responsibilities:
    - Mode-based routing to BEFORELIFE, AFTERLIFE, or both
    - Per-foundation budget enforcement (each foundation gets own tracker)
    - Evidence and error aggregation for EXPLORE/COMPARE modes
    - Partial result preservation on failure or cancellation
    - Deterministic shared scoring, confidence and verdict selection

    Not responsible for:
    - Creating pipeline instances (caller provides factory functions)
    - Reasoning stage execution (delegated to foundations)
    - LLM provider selection (configured by the caller)
    - Cross-foundation internal access (enforced by import boundaries)
    """

    async def investigate(
        self,
        request: InvestigationRequest,
        *,
        beforelife_factory: BeforelifeFactory | None = None,
        afterlife_factory: AfterlifeFactory | None = None,
        linked_factory: LinkedResearchFactory | None = None,
        on_afterlife_details: Callable[[AfterlifeInvestigationOutput], None] | None = None,
        on_beforelife_details: Callable[[BeforelifeInvestigationOutput], None] | None = None,
    ) -> InvestigationResult:
        """Execute investigation by routing to foundation(s) based on mode.

        Args:
            request: Validated investigation request with mode, objective, and budget.
            beforelife_factory: Async context manager factory for BEFORELIFE pipeline.
            afterlife_factory: Async context manager factory for AFTERLIFE pipeline.

        Returns:
            Unified investigation result with mode-specific foundation outputs.

        Raises:
            OrchestrationError: Mode is unsupported, required foundation unavailable,
                or routing logic failed.
        """
        mode = request.mode

        if mode == InvestigationMode.BEFORELIFE:
            return self._assess(
                await self._route_beforelife(
                    request, beforelife_factory, on_details=on_beforelife_details
                )
            )
        if mode == InvestigationMode.AFTERLIFE:
            return self._assess(
                await self._route_afterlife(
                    request, afterlife_factory, on_details=on_afterlife_details
                )
            )
        if (
            mode in {InvestigationMode.EXPLORE, InvestigationMode.COMPARE}
            and linked_factory is not None
            and beforelife_factory is not None
            and afterlife_factory is not None
        ):
            return await self._run_linked_foundations(
                request,
                beforelife_factory,
                afterlife_factory,
                linked_factory,
                on_afterlife_details,
                on_beforelife_details,
            )
        if mode == InvestigationMode.EXPLORE:
            return await self._route_explore(request, beforelife_factory, afterlife_factory)
        if mode == InvestigationMode.COMPARE:
            return await self._route_compare(request, beforelife_factory, afterlife_factory)

        raise OrchestrationError(
            f"Unsupported investigation mode: {mode!r}. "
            "Supported modes: BEFORELIFE, AFTERLIFE, EXPLORE, COMPARE.",
            code="UNSUPPORTED_INVESTIGATION_MODE",
        )

    async def _route_beforelife(
        self,
        request: InvestigationRequest,
        factory: BeforelifeFactory | None,
        *,
        on_details: Callable[[BeforelifeInvestigationOutput], None] | None = None,
    ) -> InvestigationResult:
        """Route single-foundation BEFORELIFE investigation."""
        if factory is None:
            raise OrchestrationError(
                "BEFORELIFE foundation not available.",
                code="BEFORELIFE_UNAVAILABLE",
            )

        try:
            async with factory(request) as pipeline:
                if on_details is None:
                    return await pipeline.investigate(request)
                return await pipeline.investigate(request, on_details=on_details)
        except asyncio.CancelledError as exc:
            if isinstance(partial := getattr(exc, "result", None), InvestigationResult):
                return partial
            return self._partial_result_from_cancellation(request, foundation="BEFORELIFE")
        except Exception as exc:
            return self._failed_result_from_exception(request, exc, foundation="BEFORELIFE")

    async def _route_afterlife(
        self,
        request: InvestigationRequest,
        factory: AfterlifeFactory | None,
        *,
        on_details: Callable[[AfterlifeInvestigationOutput], None] | None = None,
    ) -> InvestigationResult:
        """Route single-foundation AFTERLIFE investigation."""
        if factory is None:
            raise OrchestrationError(
                "AFTERLIFE foundation not available.",
                code="AFTERLIFE_UNAVAILABLE",
            )

        try:
            async with factory(request) as pipeline:
                if on_details is None:
                    return await pipeline.investigate(request)
                return await pipeline.investigate(request, on_details=on_details)
        except asyncio.CancelledError as exc:
            if isinstance(partial := getattr(exc, "result", None), InvestigationResult):
                return partial
            return self._partial_result_from_cancellation(request, foundation="AFTERLIFE")
        except Exception as exc:
            return self._failed_result_from_exception(request, exc, foundation="AFTERLIFE")

    async def _route_explore(
        self,
        request: InvestigationRequest,
        beforelife_factory: BeforelifeFactory | None,
        afterlife_factory: AfterlifeFactory | None,
    ) -> InvestigationResult:
        """Run both foundations in parallel, merge results, preserve partial on failure."""
        if beforelife_factory is None or afterlife_factory is None:
            raise OrchestrationError(
                "EXPLORE mode requires both BEFORELIFE and AFTERLIFE foundations.",
                code="EXPLORE_MISSING_FOUNDATION",
            )

        return await self._run_foundations(request, beforelife_factory, afterlife_factory)

    async def _route_compare(
        self,
        request: InvestigationRequest,
        beforelife_factory: BeforelifeFactory | None,
        afterlife_factory: AfterlifeFactory | None,
    ) -> InvestigationResult:
        """Run both foundations, merge evidence with cross-links, and synthesize verdict."""
        if beforelife_factory is None or afterlife_factory is None:
            raise OrchestrationError(
                "COMPARE mode requires both BEFORELIFE and AFTERLIFE foundations.",
                code="COMPARE_MISSING_FOUNDATION",
            )

        return await self._run_foundations(request, beforelife_factory, afterlife_factory)

    async def _run_foundations(
        self,
        request: InvestigationRequest,
        beforelife_factory: BeforelifeFactory,
        afterlife_factory: AfterlifeFactory,
    ) -> InvestigationResult:
        """Run independently managed foundation contexts, preserving either result."""
        if request.budget.max_requests < 2 or request.budget.max_tokens < 2000:
            # The shared budget contract requires at least one request and 1000
            # tokens per runnable foundation.
            beforelife = await self._route_beforelife(
                request.model_copy(update={"mode": InvestigationMode.BEFORELIFE}),
                beforelife_factory,
            )
            afterlife = InvestigationResult(
                request_id=request.request_id,
                mode=InvestigationMode.AFTERLIFE,
                status=InvestigationStatus.PARTIAL,
                summary="AFTERLIFE did not start because the budget could not be split.",
                partial_info=PartialResultInfo(
                    is_partial=True, budget_exhausted=True, incomplete_stages=["afterlife"]
                ),
            )
            return self._assess_combined(
                self._merge_results(request, beforelife, afterlife), beforelife, afterlife
            )

        bl_task = asyncio.create_task(
            self._route_beforelife(
                self._split_budget(request, InvestigationMode.BEFORELIFE), beforelife_factory
            )
        )
        al_task = asyncio.create_task(
            self._route_afterlife(
                self._split_budget(request, InvestigationMode.AFTERLIFE), afterlife_factory
            )
        )
        cancelled = False
        try:
            beforelife, afterlife = await asyncio.gather(bl_task, al_task)
        except asyncio.CancelledError:
            cancelled = True
            beforelife = (
                bl_task.result()
                if bl_task.done() and not bl_task.cancelled()
                else self._partial_result_from_cancellation(request, "BEFORELIFE")
            )
            afterlife = (
                al_task.result()
                if al_task.done() and not al_task.cancelled()
                else self._partial_result_from_cancellation(request, "AFTERLIFE")
            )
        merged = self._merge_results(request, beforelife, afterlife, cancelled=cancelled)
        return self._assess_combined(merged, beforelife, afterlife)

    async def _run_linked_foundations(
        self,
        request: InvestigationRequest,
        beforelife_factory: BeforelifeFactory,
        afterlife_factory: AfterlifeFactory,
        linked_factory: LinkedResearchFactory,
        on_afterlife_details: Callable[[AfterlifeInvestigationOutput], None] | None,
        on_beforelife_details: Callable[[BeforelifeInvestigationOutput], None] | None,
    ) -> InvestigationResult:
        """Follow one seed across foundations using explicit non-overlapping allocations."""
        from reexist.agent.cross_lifecycle_research import LinkedDiscovery, LinkedResearchCancelled
        from reexist.agent.recovery_candidates import investigate_recovery_candidate
        from reexist.agent.repository_search import validated_problem
        from reexist.agent.strategy_assessments import evaluate_strategies

        limits = request.budget
        limited = limits.max_requests < 3 or limits.max_tokens < 2000 or limits.max_candidates < 2
        discovery_requests = max(1, limits.max_requests // 5)
        research_budget = limits.max_requests - discovery_requests
        problem_slots = max(1, limits.max_candidates // 2)
        seeded_repository = int(bool(request.target_repository))
        repository_slots = limits.max_candidates - problem_slots - seeded_repository
        beforelife_budget = limits.model_copy(
            update={
                "max_requests": max(1, research_budget // 2),
                "max_tokens": max(1000, limits.max_tokens // 2),
                "max_candidates": problem_slots,
            }
        )
        afterlife_budget = limits.model_copy(
            update={
                "max_requests": max(1, research_budget - beforelife_budget.max_requests),
                "max_tokens": max(1000, limits.max_tokens - beforelife_budget.max_tokens),
                "max_candidates": 1,
            }
        )
        repository_request = request.model_copy(
            update={
                "budget": limits.model_copy(
                    update={
                        "max_requests": discovery_requests,
                        "max_candidates": max(1, repository_slots),
                    }
                )
            }
        )
        problem_request = request.model_copy(
            update={"mode": InvestigationMode.BEFORELIFE, "budget": beforelife_budget}
        )
        recovery_request = request.model_copy(
            update={"mode": InvestigationMode.AFTERLIFE, "budget": afterlife_budget}
        )

        def skipped(mode: InvestigationMode) -> InvestigationResult:
            return InvestigationResult(
                request_id=request.request_id,
                mode=mode,
                status=InvestigationStatus.PARTIAL,
                summary=f"{mode.value.upper()}: no validated cross-lifecycle target was available.",
                partial_info=PartialResultInfo(is_partial=True, incomplete_stages=[mode.value]),
            )

        beforelife = skipped(InvestigationMode.BEFORELIFE)
        afterlife = skipped(InvestigationMode.AFTERLIFE)
        links = LinkedDiscovery(CrossLifecycleDiscovery())
        details: AfterlifeInvestigationOutput | None = None

        def collect(output: AfterlifeInvestigationOutput) -> None:
            nonlocal details
            details = output
            if on_afterlife_details:
                on_afterlife_details(output)

        async def research_problem(child: InvestigationRequest) -> InvestigationResult:
            return await self._route_beforelife(
                child, beforelife_factory, on_details=on_beforelife_details
            )

        async def research_repository(child: InvestigationRequest) -> InvestigationResult:
            return await self._route_afterlife(child, afterlife_factory, on_details=collect)

        cancelled = False
        try:
            async with asyncio.timeout(limits.max_duration_seconds):
                if limited:
                    links.budget_exhausted = links.incomplete = True
                    links.discovery.uncertainties.append(
                        "The investigation allocation supports only the seed foundation."
                    )
                    if request.target_repository:
                        afterlife = await research_repository(
                            request.model_copy(update={"mode": InvestigationMode.AFTERLIFE})
                        )
                    else:
                        beforelife = await research_problem(
                            request.model_copy(update={"mode": InvestigationMode.BEFORELIFE})
                        )
                elif request.target_repository:
                    afterlife = await research_repository(recovery_request)
                    report = (
                        details.candidate_reports[0]
                        if details and details.candidate_reports
                        else None
                    )
                    if report and afterlife.status is not InvestigationStatus.CANCELLED:
                        async with linked_factory(repository_request) as service:
                            links, related_problem = await service.research_repository_problem(
                                repository_request,
                                problem_request,
                                report,
                                research_problem,
                                search_alternatives=repository_slots > 0,
                            )
                        if related_problem is not None:
                            beforelife = related_problem
                else:
                    beforelife = await research_problem(problem_request)
                    problem = validated_problem(beforelife)
                    if problem and beforelife.status is not InvestigationStatus.CANCELLED:
                        async with linked_factory(repository_request) as service:
                            links = await service.discover(repository_request, problem)
                        result = await investigate_recovery_candidate(
                            recovery_request, links.discovery.relationships, research_repository
                        )
                        if result is not None:
                            afterlife = result
                        elif not links.incomplete:
                            afterlife = InvestigationResult(
                                request_id=request.request_id,
                                mode=InvestigationMode.AFTERLIFE,
                                status=InvestigationStatus.COMPLETED,
                                summary="No dormant recovery target was verified.",
                                verdict=UnifiedVerdict.PASS,
                                started_at=afterlife.started_at,
                                completed_at=utc_now(),
                            )
        except LinkedResearchCancelled as exc:
            cancelled = True
            links = exc.findings
            beforelife = exc.beforelife or beforelife
        except asyncio.CancelledError:
            cancelled = True
        except TimeoutError as exc:
            if isinstance(exc.__cause__, LinkedResearchCancelled):
                links = exc.__cause__.findings
                beforelife = exc.__cause__.beforelife or beforelife
            links.incomplete = links.budget_exhausted = True
            links.discovery.uncertainties.append(
                "The investigation deadline ended cross-lifecycle research."
            )
        except Exception as exc:
            links.incomplete = True
            links.errors.append(self._exception_to_error(exc, "cross_lifecycle"))

        cancelled |= any(
            source.status is InvestigationStatus.CANCELLED for source in (beforelife, afterlife)
        )
        merged = self._merge_results(request, beforelife, afterlife, cancelled=cancelled)
        merged.cross_lifecycle = links.discovery
        merged.evidence, evidence_unknowns = reconcile_evidence([merged.evidence, links.evidence])
        merged.errors.extend(links.errors)
        merged.unknowns.extend([*links.discovery.uncertainties, *evidence_unknowns])
        if links.incomplete:
            if merged.status is InvestigationStatus.COMPLETED:
                merged.status = InvestigationStatus.PARTIAL
            merged.partial_info.is_partial = True
            merged.partial_info.incomplete_stages.append("cross_lifecycle")
        merged.partial_info.budget_exhausted |= links.budget_exhausted
        local_beforelife = self._assess(beforelife)
        local_afterlife = self._assess(afterlife)
        merged.comparison_synthesis = CrossEvidenceSynthesizer().synthesize(
            local_beforelife, local_afterlife
        )
        merged.strategy_assessments = evaluate_strategies(
            merged,
            local_beforelife,
            local_afterlife,
            recovery_report=details.candidate_reports[0]
            if details and details.candidate_reports
            else None,
        )
        confidence = ConfidenceEvaluator().evaluate_confidence(merged)
        verdict = VerdictResolver().resolve_comparison(merged, confidence)
        selected = next(
            item for item in merged.strategy_assessments if item.strategy is verdict.verdict
        )
        score = selected.score or ScoreBreakdown()
        merged.feasibility = selected.feasibility
        return _attach_assessment(merged, score, confidence, verdict)

    def _split_budget(
        self,
        request: InvestigationRequest,
        mode: InvestigationMode,
    ) -> InvestigationRequest:
        """Derive the request and budget for one foundation."""
        scaled_budget = request.budget.model_copy(deep=True)
        scaled_budget.max_duration_seconds = max(1, scaled_budget.max_duration_seconds // 2)
        scaled_budget.max_requests //= 2
        scaled_budget.max_tokens //= 2
        return request.model_copy(update={"budget": scaled_budget, "mode": mode})

    def _merge_results(
        self,
        request: InvestigationRequest,
        bl_result: InvestigationResult,
        al_result: InvestigationResult,
        *,
        cancelled: bool = False,
    ) -> InvestigationResult:
        """Aggregate source evidence and retain explicit incomplete foundations."""
        results = {"BEFORELIFE": bl_result, "AFTERLIFE": al_result}
        completed = [
            name for name, r in results.items() if r.status is InvestigationStatus.COMPLETED
        ]
        incomplete = [name for name in results if name not in completed]
        errors = [error for result in results.values() for error in result.errors]
        if cancelled and not any(error.code == "INVESTIGATION_CANCELLED" for error in errors):
            errors.extend(self._partial_result_from_cancellation(request, "orchestrator").errors)
        if cancelled or all(r.status is InvestigationStatus.CANCELLED for r in results.values()):
            status = InvestigationStatus.CANCELLED
        elif len(completed) == 2:
            status = InvestigationStatus.COMPLETED
        elif all(r.status is InvestigationStatus.FAILED for r in results.values()):
            status = InvestigationStatus.FAILED
        else:
            status = InvestigationStatus.PARTIAL

        merged_started_at = min(bl_result.started_at, al_result.started_at)
        evidence, evidence_unknowns = reconcile_evidence(r.evidence for r in results.values())
        historical_ids: set[str] = set()
        for source in results.values():
            historical_ids.update(
                set(source.historical_demand_ids).intersection(
                    e.evidence_id for e in source.evidence
                )
            )
        verdict = bl_result.verdict or al_result.verdict
        if verdict is None and status is InvestigationStatus.COMPLETED:
            verdict = UnifiedVerdict.INVESTIGATE

        return InvestigationResult(
            request_id=request.request_id,
            mode=request.mode,
            status=status,
            summary=(
                f"BEFORELIFE: {bl_result.summary[:1900]}\n\nAFTERLIFE: {al_result.summary[:1900]}"
            ),
            verdict=verdict,
            verdict_rationale=(
                f"BEFORELIFE: {(bl_result.verdict_rationale or 'N/A')[:950]}\n"
                f"AFTERLIFE: {(al_result.verdict_rationale or 'N/A')[:950]}"
            ),
            confidence=min(
                bl_result.confidence, al_result.confidence, key=_CONFIDENCE_ORDER.__getitem__
            ),
            evidence=evidence,
            pr_repositories=al_result.pr_repositories,
            historical_demand_ids=sorted(
                item.evidence_id for item in evidence if item.evidence_id in historical_ids
            ),
            errors=errors,
            unknowns=[*bl_result.unknowns, *al_result.unknowns, *evidence_unknowns],
            risks=[*bl_result.risks, *al_result.risks],
            alternatives=[*bl_result.alternatives, *al_result.alternatives],
            preference_reasons=bl_result.preference_reasons,
            beforelife_assessment=bl_result.beforelife_assessment,
            partial_info=PartialResultInfo(
                is_partial=bool(incomplete) or cancelled,
                completed_stages=[
                    *completed,
                    *(
                        f"{name}.{stage}"
                        for name, r in results.items()
                        for stage in r.partial_info.completed_stages
                    ),
                ],
                incomplete_stages=[
                    *incomplete,
                    *(
                        f"{name}.{stage}"
                        for name, r in results.items()
                        for stage in r.partial_info.incomplete_stages
                    ),
                ],
                reason=f"Incomplete foundations: {', '.join(incomplete)}" if incomplete else None,
                budget_exhausted=any(r.partial_info.budget_exhausted for r in results.values()),
            ),
            started_at=merged_started_at,
            completed_at=max(utc_now(), merged_started_at),
        )

    @staticmethod
    def _assess(result: InvestigationResult) -> InvestigationResult:
        """Attach a consistent set of structured and top-level assessments."""
        score = OpportunityScorer().score_opportunity(result)
        confidence = ConfidenceEvaluator().evaluate_confidence(result)
        verdict = VerdictResolver().resolve_verdict(result, score, confidence)
        return _attach_assessment(result, score, confidence, verdict)

    def _assess_combined(
        self,
        merged: InvestigationResult,
        beforelife: InvestigationResult,
        afterlife: InvestigationResult,
    ) -> InvestigationResult:
        """Compare separately scored strategies using aggregate evidence as a confidence cap."""
        evaluator = ConfidenceEvaluator()
        inputs = (beforelife, afterlife)
        local_confidences = tuple(evaluator.evaluate_confidence(source) for source in inputs)
        if merged.mode is InvestigationMode.COMPARE:
            bl_view, al_view = (
                source.model_copy(update={"confidence": local.level})
                for source, local in zip(inputs, local_confidences, strict=True)
            )
            merged.comparison_synthesis = CrossEvidenceSynthesizer().synthesize(bl_view, al_view)
        aggregate = evaluator.evaluate_confidence(merged)
        candidates = []
        scorer, resolver = OpportunityScorer(), VerdictResolver()
        for source, local in zip(inputs, local_confidences, strict=True):
            score = scorer.score_opportunity(source)
            level = min(local.level, aggregate.level, key=_CONFIDENCE_ORDER.__getitem__)
            confidence = aggregate.model_copy(
                update={
                    "level": level,
                    "rationale": (
                        f"Selected {source.mode.value.upper()} evidence: {local.rationale} "
                        f"Combined evidence: {aggregate.rationale}"
                    ),
                    "missing_information": list(
                        dict.fromkeys([*aggregate.missing_information, *local.missing_information])
                    ),
                }
            )
            context = source.model_copy(
                update={
                    "status": merged.status
                    if merged.status is InvestigationStatus.CANCELLED
                    else source.status,
                    "mode": merged.mode
                    if source.verdict is UnifiedVerdict.REIMAGINE
                    else source.mode,
                }
            )
            verdict = resolver.resolve_verdict(context, score, confidence)
            preference = (
                verdict.verdict not in {UnifiedVerdict.PASS, UnifiedVerdict.INVESTIGATE},
                source.status in {InvestigationStatus.COMPLETED, InvestigationStatus.PARTIAL},
                local.independent_evidence_count > 0,
                verdict.verdict is not UnifiedVerdict.PASS,
                score.weighted_total if score.weighted_total is not None else -1,
            )
            candidates.append((preference, score, confidence, verdict))

        index = max(range(len(candidates)), key=lambda i: candidates[i][0])
        _, score, confidence, verdict = candidates[index]
        selected = inputs[index]
        verdict.rationale = f"{selected.mode.value.upper()} assessment: {verdict.rationale}"
        merged.feasibility = selected.feasibility or (
            selected.beforelife_assessment.feasibility if selected.beforelife_assessment else None
        )
        return _attach_assessment(merged, score, confidence, verdict)

    def _partial_result_from_cancellation(
        self,
        request: InvestigationRequest,
        foundation: str,
    ) -> InvestigationResult:
        """Create partial result from cancellation."""
        return InvestigationResult(
            request_id=request.request_id,
            mode=request.mode,
            status=InvestigationStatus.CANCELLED,
            summary=f"{foundation} investigation was cancelled before completion.",
            confidence=ConfidenceLevel.INSUFFICIENT,
            partial_info=PartialResultInfo(
                is_partial=True,
                reason=f"Cancelled during {foundation} execution.",
            ),
            errors=[
                InvestigationError(
                    code="INVESTIGATION_CANCELLED",
                    message=f"{foundation} investigation cancelled.",
                    component=foundation.lower(),
                    severity=ErrorSeverity.FATAL,
                )
            ],
        )

    def _failed_result_from_exception(
        self,
        request: InvestigationRequest,
        exc: Exception,
        foundation: str,
    ) -> InvestigationResult:
        """Create failed result from unhandled exception."""
        return InvestigationResult(
            request_id=request.request_id,
            mode=request.mode,
            status=InvestigationStatus.FAILED,
            summary=f"{foundation} investigation failed.",
            confidence=ConfidenceLevel.INSUFFICIENT,
            errors=[self._exception_to_error(exc, foundation)],
        )

    def _exception_to_error(
        self,
        exc: BaseException,
        component: str,
    ) -> InvestigationError:
        """Convert exception to structured InvestigationError."""
        return InvestigationError(
            code=exc.__class__.__name__.upper(),
            message=f"{component} failed with {type(exc).__name__}.",
            component=component.lower(),
            severity=(
                ErrorSeverity.FATAL
                if isinstance(exc, asyncio.CancelledError)
                else ErrorSeverity.RECOVERABLE
            ),
        )


__all__ = ["AgentOrchestrator"]
