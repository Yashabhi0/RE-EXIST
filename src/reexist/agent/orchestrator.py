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
from contextlib import AbstractAsyncContextManager, AsyncExitStack
from typing import TYPE_CHECKING

from reexist.agent.exceptions import OrchestrationError
from reexist.models import (
    ConfidenceLevel,
    ErrorSeverity,
    InvestigationError,
    InvestigationMode,
    InvestigationRequest,
    InvestigationResult,
    InvestigationStatus,
    PartialResultInfo,
    utc_now,
)

if TYPE_CHECKING:
    from reexist.afterlife import AfterlifePipeline
    from reexist.beforelife import BeforelifePipeline

# Type aliases for pipeline factory functions (async context managers)
BeforelifeFactory = Callable[
    [InvestigationRequest], AbstractAsyncContextManager["BeforelifePipeline"]
]
AfterlifeFactory = Callable[
    [InvestigationRequest], AbstractAsyncContextManager["AfterlifePipeline"]
]


class AgentOrchestrator:
    """Routes investigation requests to published foundation entry points.

    Responsibilities:
    - Mode-based routing to BEFORELIFE, AFTERLIFE, or both
    - Per-foundation budget enforcement (each foundation gets own tracker)
    - Evidence and error aggregation for EXPLORE/COMPARE modes
    - Partial result preservation on failure or cancellation
    - Execution metadata collection

    Not responsible for:
    - Creating pipeline instances (caller provides factory functions)
    - Reasoning stage execution (delegated to foundations)
    - LLM provider selection (delegated to foundations)
    - Cross-foundation internal access (enforced by import boundaries)
    """

    async def investigate(
        self,
        request: InvestigationRequest,
        *,
        beforelife_factory: BeforelifeFactory | None = None,
        afterlife_factory: AfterlifeFactory | None = None,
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
            return await self._route_beforelife(request, beforelife_factory)
        if mode == InvestigationMode.AFTERLIFE:
            return await self._route_afterlife(request, afterlife_factory)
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
    ) -> InvestigationResult:
        """Route single-foundation BEFORELIFE investigation."""
        if factory is None:
            raise OrchestrationError(
                "BEFORELIFE foundation not available.",
                code="BEFORELIFE_UNAVAILABLE",
            )

        try:
            async with factory(request) as pipeline:
                return await pipeline.investigate(request)
        except asyncio.CancelledError:
            return self._partial_result_from_cancellation(request, foundation="BEFORELIFE")
        except Exception as exc:
            return self._failed_result_from_exception(request, exc, foundation="BEFORELIFE")

    async def _route_afterlife(
        self,
        request: InvestigationRequest,
        factory: AfterlifeFactory | None,
    ) -> InvestigationResult:
        """Route single-foundation AFTERLIFE investigation."""
        if factory is None:
            raise OrchestrationError(
                "AFTERLIFE foundation not available.",
                code="AFTERLIFE_UNAVAILABLE",
            )

        try:
            async with factory(request) as pipeline:
                return await pipeline.investigate(request)
        except asyncio.CancelledError:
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

        # Split budget evenly across foundations
        bl_request = self._split_budget(request, foundation="BEFORELIFE")
        al_request = self._split_budget(request, foundation="AFTERLIFE")

        async with AsyncExitStack() as stack:
            bl_pipeline = await stack.enter_async_context(beforelife_factory(bl_request))
            al_pipeline = await stack.enter_async_context(afterlife_factory(al_request))

            try:
                bl_result, al_result = await asyncio.gather(
                    bl_pipeline.investigate(bl_request),
                    al_pipeline.investigate(al_request),
                    return_exceptions=True,
                )
            except asyncio.CancelledError:
                return self._partial_result_from_cancellation(request, foundation="EXPLORE")

        # Merge results or surface errors
        return self._merge_explore_results(request, bl_result, al_result)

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

        # Split budget with extra allocation for comparison synthesis
        bl_request = self._split_budget(request, foundation="BEFORELIFE", ratio=0.45)
        al_request = self._split_budget(request, foundation="AFTERLIFE", ratio=0.45)

        async with AsyncExitStack() as stack:
            bl_pipeline = await stack.enter_async_context(beforelife_factory(bl_request))
            al_pipeline = await stack.enter_async_context(afterlife_factory(al_request))

            try:
                bl_result, al_result = await asyncio.gather(
                    bl_pipeline.investigate(bl_request),
                    al_pipeline.investigate(al_request),
                    return_exceptions=True,
                )
            except asyncio.CancelledError:
                return self._partial_result_from_cancellation(request, foundation="COMPARE")

        # Merge with cross-evidence linking
        return self._merge_compare_results(request, bl_result, al_result)

    def _split_budget(
        self,
        request: InvestigationRequest,
        foundation: str,
        ratio: float = 0.5,
    ) -> InvestigationRequest:
        """Create a copy of request with budget scaled by ratio for one foundation."""
        scaled_budget = request.budget.model_copy(deep=True)
        scaled_budget.max_duration_seconds = max(1, int(scaled_budget.max_duration_seconds * ratio))
        scaled_budget.max_requests = max(1, int(scaled_budget.max_requests * ratio))
        scaled_budget.max_tokens = max(1000, int(scaled_budget.max_tokens * ratio))

        return request.model_copy(update={"budget": scaled_budget})

    def _merge_explore_results(
        self,
        request: InvestigationRequest,
        bl_result: InvestigationResult | BaseException,
        al_result: InvestigationResult | BaseException,
    ) -> InvestigationResult:
        """Merge BEFORELIFE and AFTERLIFE results for EXPLORE mode."""
        bl_ok = isinstance(bl_result, InvestigationResult)
        al_ok = isinstance(al_result, InvestigationResult)

        if not bl_ok and not al_ok:
            # Both failed
            errors = []
            if isinstance(bl_result, Exception):
                errors.append(self._exception_to_error(bl_result, "BEFORELIFE"))
            if isinstance(al_result, Exception):
                errors.append(self._exception_to_error(al_result, "AFTERLIFE"))
            return self._create_failed_result(request, errors)

        if bl_ok and not al_ok:
            # Only BEFORELIFE succeeded
            assert isinstance(bl_result, InvestigationResult)
            assert isinstance(al_result, BaseException)
            return self._create_partial_result(
                request, bl_result, failed_foundation="AFTERLIFE", exception=al_result
            )

        if al_ok and not bl_ok:
            # Only AFTERLIFE succeeded
            assert isinstance(al_result, InvestigationResult)
            assert isinstance(bl_result, BaseException)
            return self._create_partial_result(
                request, al_result, failed_foundation="BEFORELIFE", exception=bl_result
            )

        # Both succeeded: merge evidence and pick primary verdict
        assert isinstance(bl_result, InvestigationResult)
        assert isinstance(al_result, InvestigationResult)

        # Merge confidence using proper epistemic ordering (HIGH > MODERATE > LOW > INSUFFICIENT)
        confidence_order = {
            ConfidenceLevel.HIGH: 3,
            ConfidenceLevel.MODERATE: 2,
            ConfidenceLevel.LOW: 1,
            ConfidenceLevel.INSUFFICIENT: 0,
        }
        merged_confidence = (
            bl_result.confidence
            if confidence_order[bl_result.confidence] < confidence_order[al_result.confidence]
            else al_result.confidence
        )

        # The merged investigation started when the earliest foundation started.
        # Capture completed_at before constructing the result so it is guaranteed
        # to be >= merged_started_at regardless of clock resolution.
        merged_started_at = min(bl_result.started_at, al_result.started_at)
        completed_at = utc_now()
        if completed_at < merged_started_at:
            # Clock moved backward or resolution is coarser than the interval;
            # clamp to the start time rather than produce an invalid result.
            completed_at = merged_started_at

        return InvestigationResult(
            request_id=request.request_id,
            mode=InvestigationMode.EXPLORE,
            status=InvestigationStatus.COMPLETED,
            summary=f"BEFORELIFE: {bl_result.summary}\n\nAFTERLIFE: {al_result.summary}",
            verdict=bl_result.verdict or al_result.verdict,
            verdict_rationale=(
                f"BEFORELIFE: {bl_result.verdict_rationale or 'N/A'}\n"
                f"AFTERLIFE: {al_result.verdict_rationale or 'N/A'}"
            ),
            confidence=merged_confidence,
            evidence=[*bl_result.evidence, *al_result.evidence],
            errors=[*bl_result.errors, *al_result.errors],
            unknowns=[*bl_result.unknowns, *al_result.unknowns],
            risks=[*bl_result.risks, *al_result.risks],
            started_at=merged_started_at,
            completed_at=completed_at,
        )

    def _merge_compare_results(
        self,
        request: InvestigationRequest,
        bl_result: InvestigationResult | BaseException,
        al_result: InvestigationResult | BaseException,
    ) -> InvestigationResult:
        """Merge BEFORELIFE and AFTERLIFE results for COMPARE mode with cross-links."""
        # For now, COMPARE behaves identically to EXPLORE; cross-evidence synthesis
        # will be implemented in later stages when reasoning agents are integrated.
        result = self._merge_explore_results(request, bl_result, al_result)
        # Override mode to COMPARE
        result.mode = InvestigationMode.COMPARE
        return result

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
            summary=f"{foundation} investigation failed with error: {exc}",
            confidence=ConfidenceLevel.INSUFFICIENT,
            errors=[self._exception_to_error(exc, foundation)],
        )

    def _create_partial_result(
        self,
        request: InvestigationRequest,
        successful_result: InvestigationResult,
        failed_foundation: str,
        exception: BaseException,
    ) -> InvestigationResult:
        """Create partial result when one foundation succeeded and one failed."""
        result_copy = successful_result.model_copy(deep=True)
        result_copy.status = InvestigationStatus.PARTIAL
        result_copy.partial_info = PartialResultInfo(
            is_partial=True,
            reason=f"{failed_foundation} failed: {exception}",
            completed_stages=[successful_result.mode.value],
            incomplete_stages=[failed_foundation],
        )
        result_copy.errors.append(self._exception_to_error(exception, failed_foundation))
        return result_copy

    def _create_failed_result(
        self,
        request: InvestigationRequest,
        errors: list[InvestigationError],
    ) -> InvestigationResult:
        """Create failed result when all foundations failed."""
        return InvestigationResult(
            request_id=request.request_id,
            mode=request.mode,
            status=InvestigationStatus.FAILED,
            summary="All foundations failed during execution.",
            confidence=ConfidenceLevel.INSUFFICIENT,
            errors=errors,
        )

    def _exception_to_error(
        self,
        exc: BaseException,
        component: str,
    ) -> InvestigationError:
        """Convert exception to structured InvestigationError."""
        return InvestigationError(
            code=exc.__class__.__name__.upper(),
            message=str(exc),
            component=component.lower(),
            severity=(
                ErrorSeverity.FATAL
                if isinstance(exc, asyncio.CancelledError)
                else ErrorSeverity.RECOVERABLE
            ),
        )


__all__ = ["AgentOrchestrator"]
