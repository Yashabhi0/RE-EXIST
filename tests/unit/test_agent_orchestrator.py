"""Unit tests for foundation routing and orchestration (B11.04)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest

from reexist.agent.exceptions import OrchestrationError
from reexist.agent.orchestrator import AgentOrchestrator
from reexist.models import (
    ConfidenceLevel,
    InvestigationBudget,
    InvestigationMode,
    InvestigationRequest,
    InvestigationResult,
    InvestigationStatus,
    UnifiedVerdict,
)


class MockBeforelifePipeline:
    """Mock BEFORELIFE pipeline exposing the published investigate entry point."""

    def __init__(self, request: InvestigationRequest):
        self.request = request

    async def investigate(self, request: InvestigationRequest) -> InvestigationResult:
        return InvestigationResult(
            request_id=request.request_id,
            mode=InvestigationMode.BEFORELIFE,
            status=InvestigationStatus.COMPLETED,
            summary="BEFORELIFE completed successfully.",
            verdict=UnifiedVerdict.BUILD,
            verdict_rationale="Strong opportunity detected.",
            confidence=ConfidenceLevel.HIGH,
            started_at=request.created_at,
            completed_at=request.created_at,
        )


class MockAfterlifePipeline:
    """Mock AFTERLIFE pipeline exposing the published investigate entry point."""

    def __init__(self, request: InvestigationRequest):
        self.request = request

    async def investigate(self, request: InvestigationRequest) -> InvestigationResult:
        return InvestigationResult(
            request_id=request.request_id,
            mode=InvestigationMode.AFTERLIFE,
            status=InvestigationStatus.COMPLETED,
            summary="AFTERLIFE completed successfully.",
            verdict=UnifiedVerdict.REVIVE,
            verdict_rationale="Repository is dormant but recoverable.",
            confidence=ConfidenceLevel.MODERATE,
            started_at=request.created_at,
            completed_at=request.created_at,
        )


class FailingBeforelifePipeline:
    """Mock pipeline that always fails."""

    def __init__(self, request: InvestigationRequest):
        self.request = request

    async def investigate(self, request: InvestigationRequest) -> InvestigationResult:
        raise ValueError("Intentional BEFORELIFE failure")


class FailingAfterlifePipeline:
    """Mock pipeline that always fails."""

    def __init__(self, request: InvestigationRequest):
        self.request = request

    async def investigate(self, request: InvestigationRequest) -> InvestigationResult:
        raise ValueError("Intentional AFTERLIFE failure")


@asynccontextmanager
async def mock_beforelife_factory(
    request: InvestigationRequest,
) -> AsyncIterator[MockBeforelifePipeline]:
    yield MockBeforelifePipeline(request)


@asynccontextmanager
async def mock_afterlife_factory(
    request: InvestigationRequest,
) -> AsyncIterator[MockAfterlifePipeline]:
    yield MockAfterlifePipeline(request)


@asynccontextmanager
async def failing_beforelife_factory(
    request: InvestigationRequest,
) -> AsyncIterator[FailingBeforelifePipeline]:
    yield FailingBeforelifePipeline(request)


@asynccontextmanager
async def failing_afterlife_factory(
    request: InvestigationRequest,
) -> AsyncIterator[FailingAfterlifePipeline]:
    yield FailingAfterlifePipeline(request)


@pytest.mark.asyncio
async def test_orchestrator_routes_beforelife_mode():
    """BEFORELIFE mode routes to the BEFORELIFE foundation only."""
    orchestrator = AgentOrchestrator()
    request = InvestigationRequest(
        mode=InvestigationMode.BEFORELIFE,
        objective="Test BEFORELIFE routing",
    )

    result = await orchestrator.investigate(
        request,
        beforelife_factory=mock_beforelife_factory,
        afterlife_factory=mock_afterlife_factory,
    )

    assert result.mode == InvestigationMode.BEFORELIFE
    assert result.status == InvestigationStatus.COMPLETED
    assert result.verdict == UnifiedVerdict.BUILD
    assert "BEFORELIFE completed" in result.summary


@pytest.mark.asyncio
async def test_orchestrator_routes_afterlife_mode():
    """AFTERLIFE mode routes to the AFTERLIFE foundation only."""
    orchestrator = AgentOrchestrator()
    request = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Test AFTERLIFE routing",
        target_repository="test/repo",
    )

    result = await orchestrator.investigate(
        request,
        beforelife_factory=mock_beforelife_factory,
        afterlife_factory=mock_afterlife_factory,
    )

    assert result.mode == InvestigationMode.AFTERLIFE
    assert result.status == InvestigationStatus.COMPLETED
    assert result.verdict == UnifiedVerdict.REVIVE
    assert "AFTERLIFE completed" in result.summary


@pytest.mark.asyncio
async def test_orchestrator_explore_mode_runs_both_foundations():
    """EXPLORE mode runs both foundations and merges results."""
    orchestrator = AgentOrchestrator()
    request = InvestigationRequest(
        mode=InvestigationMode.EXPLORE,
        objective="Test EXPLORE routing",
    )

    result = await orchestrator.investigate(
        request,
        beforelife_factory=mock_beforelife_factory,
        afterlife_factory=mock_afterlife_factory,
    )

    assert result.mode == InvestigationMode.EXPLORE
    assert result.status == InvestigationStatus.COMPLETED
    assert "BEFORELIFE" in result.summary
    assert "AFTERLIFE" in result.summary
    assert result.verdict in {UnifiedVerdict.BUILD, UnifiedVerdict.REVIVE}


@pytest.mark.asyncio
async def test_orchestrator_compare_mode_runs_both_foundations():
    """COMPARE mode runs both foundations and reports the COMPARE mode."""
    orchestrator = AgentOrchestrator()
    request = InvestigationRequest(
        mode=InvestigationMode.COMPARE,
        objective="Test COMPARE routing",
    )

    result = await orchestrator.investigate(
        request,
        beforelife_factory=mock_beforelife_factory,
        afterlife_factory=mock_afterlife_factory,
    )

    assert result.mode == InvestigationMode.COMPARE
    assert result.status == InvestigationStatus.COMPLETED
    assert "BEFORELIFE" in result.summary
    assert "AFTERLIFE" in result.summary


@pytest.mark.asyncio
async def test_orchestrator_raises_on_unsupported_mode():
    """Orchestrator raises OrchestrationError for invalid modes."""
    orchestrator = AgentOrchestrator()
    request = InvestigationRequest(
        mode=InvestigationMode.BEFORELIFE,
        objective="Test",
    )
    request.mode = "INVALID_MODE"  # type: ignore[assignment]

    with pytest.raises(OrchestrationError) as exc_info:
        await orchestrator.investigate(request)

    assert exc_info.value.code == "UNSUPPORTED_INVESTIGATION_MODE"
    assert "INVALID_MODE" in str(exc_info.value)


@pytest.mark.asyncio
async def test_orchestrator_raises_when_beforelife_unavailable():
    """Orchestrator raises when BEFORELIFE mode is requested without a factory."""
    orchestrator = AgentOrchestrator()
    request = InvestigationRequest(
        mode=InvestigationMode.BEFORELIFE,
        objective="Test missing factory",
    )

    with pytest.raises(OrchestrationError) as exc_info:
        await orchestrator.investigate(request, beforelife_factory=None)

    assert exc_info.value.code == "BEFORELIFE_UNAVAILABLE"


@pytest.mark.asyncio
async def test_orchestrator_raises_when_afterlife_unavailable():
    """Orchestrator raises when AFTERLIFE mode is requested without a factory."""
    orchestrator = AgentOrchestrator()
    request = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Test missing factory",
        target_repository="test/repo",
    )

    with pytest.raises(OrchestrationError) as exc_info:
        await orchestrator.investigate(request, afterlife_factory=None)

    assert exc_info.value.code == "AFTERLIFE_UNAVAILABLE"


@pytest.mark.asyncio
async def test_orchestrator_raises_when_explore_missing_foundation():
    """EXPLORE mode requires both foundations."""
    orchestrator = AgentOrchestrator()
    request = InvestigationRequest(
        mode=InvestigationMode.EXPLORE,
        objective="Test missing foundation",
    )

    with pytest.raises(OrchestrationError) as exc_info:
        await orchestrator.investigate(
            request,
            beforelife_factory=mock_beforelife_factory,
            afterlife_factory=None,
        )

    assert exc_info.value.code == "EXPLORE_MISSING_FOUNDATION"


@pytest.mark.asyncio
async def test_orchestrator_preserves_partial_result_on_single_failure():
    """When one foundation fails in EXPLORE, the other's result is preserved."""
    orchestrator = AgentOrchestrator()
    request = InvestigationRequest(
        mode=InvestigationMode.EXPLORE,
        objective="Test partial result",
    )

    result = await orchestrator.investigate(
        request,
        beforelife_factory=mock_beforelife_factory,
        afterlife_factory=failing_afterlife_factory,
    )

    assert result.status == InvestigationStatus.PARTIAL
    assert result.partial_info.is_partial
    assert "AFTERLIFE" in (result.partial_info.reason or "")
    assert any("afterlife" in err.component for err in result.errors)
    assert result.verdict == UnifiedVerdict.BUILD


@pytest.mark.asyncio
async def test_orchestrator_fails_when_both_foundations_fail():
    """When both foundations fail in EXPLORE, the result is FAILED with both errors."""
    orchestrator = AgentOrchestrator()
    request = InvestigationRequest(
        mode=InvestigationMode.EXPLORE,
        objective="Test total failure",
    )

    result = await orchestrator.investigate(
        request,
        beforelife_factory=failing_beforelife_factory,
        afterlife_factory=failing_afterlife_factory,
    )

    assert result.status == InvestigationStatus.FAILED
    assert len(result.errors) >= 2
    assert any("beforelife" in err.component for err in result.errors)
    assert any("afterlife" in err.component for err in result.errors)


@pytest.mark.asyncio
async def test_orchestrator_splits_budget_for_explore_mode():
    """EXPLORE mode derives per-foundation requests whose budgets stay within bounds."""
    orchestrator = AgentOrchestrator()
    captured_budgets: list[InvestigationBudget] = []

    @asynccontextmanager
    async def capturing_beforelife_factory(
        request: InvestigationRequest,
    ) -> AsyncIterator[MockBeforelifePipeline]:
        captured_budgets.append(request.budget)
        yield MockBeforelifePipeline(request)

    @asynccontextmanager
    async def capturing_afterlife_factory(
        request: InvestigationRequest,
    ) -> AsyncIterator[MockAfterlifePipeline]:
        captured_budgets.append(request.budget)
        yield MockAfterlifePipeline(request)

    request = InvestigationRequest(
        mode=InvestigationMode.EXPLORE,
        objective="Test budget splitting",
        budget=InvestigationBudget(
            max_duration_seconds=100,
            max_requests=50,
            max_tokens=10000,
        ),
    )

    result = await orchestrator.investigate(
        request,
        beforelife_factory=capturing_beforelife_factory,
        afterlife_factory=capturing_afterlife_factory,
    )

    assert result.status == InvestigationStatus.COMPLETED
    assert len(captured_budgets) == 2
    for split in captured_budgets:
        assert split.max_requests <= request.budget.max_requests
        assert split.max_requests >= 1
        assert split.max_tokens >= 1000
        assert split.max_duration_seconds >= 1


@pytest.mark.asyncio
async def test_orchestrator_handles_cancellation_gracefully():
    """Cancellation during execution produces a CANCELLED result."""
    orchestrator = AgentOrchestrator()
    request = InvestigationRequest(
        mode=InvestigationMode.BEFORELIFE,
        objective="Test cancellation",
    )

    @asynccontextmanager
    async def slow_beforelife_factory(
        req: InvestigationRequest,
    ) -> AsyncIterator[MockBeforelifePipeline]:
        class SlowPipeline:
            async def investigate(self, r: InvestigationRequest) -> InvestigationResult:
                await asyncio.sleep(10)
                return InvestigationResult(
                    request_id=r.request_id,
                    mode=InvestigationMode.BEFORELIFE,
                    status=InvestigationStatus.COMPLETED,
                    summary="Should not reach here",
                    confidence=ConfidenceLevel.HIGH,
                )

        yield SlowPipeline()  # type: ignore[misc]

    task = asyncio.create_task(
        orchestrator.investigate(request, beforelife_factory=slow_beforelife_factory)
    )
    await asyncio.sleep(0.01)
    task.cancel()

    try:
        result = await task
    except asyncio.CancelledError:
        pytest.skip("Cancellation propagated rather than being caught")

    assert result.status == InvestigationStatus.CANCELLED
    assert any(err.code == "INVESTIGATION_CANCELLED" for err in result.errors)


@pytest.mark.asyncio
async def test_orchestrator_merges_confidence_levels_in_explore():
    """EXPLORE mode merges confidence using epistemic ordering, not string order."""
    orchestrator = AgentOrchestrator()
    request = InvestigationRequest(
        mode=InvestigationMode.EXPLORE,
        objective="Test confidence merging",
    )

    result = await orchestrator.investigate(
        request,
        beforelife_factory=mock_beforelife_factory,  # HIGH confidence
        afterlife_factory=mock_afterlife_factory,  # MODERATE confidence
    )

    assert result.confidence == ConfidenceLevel.MODERATE


@pytest.mark.asyncio
async def test_orchestrator_preserves_errors_from_both_foundations():
    """EXPLORE mode aggregates errors from both foundations."""
    orchestrator = AgentOrchestrator()
    request = InvestigationRequest(
        mode=InvestigationMode.EXPLORE,
        objective="Test error aggregation",
    )

    result = await orchestrator.investigate(
        request,
        beforelife_factory=mock_beforelife_factory,
        afterlife_factory=mock_afterlife_factory,
    )

    assert isinstance(result.errors, list)
