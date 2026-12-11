"""Unit tests for the shared agent runtime."""

import asyncio

import pytest

from reexist.agent import (
    AgentRuntime,
    AgentRuntimeError,
    MockModelExecutor,
    MockModelProvider,
    ModelBudgetExhaustedError,
    ModelExecutionOutcome,
    ModelProviderConfig,
    ModelProviderKind,
    create_model_provider,
)
from reexist.models import InvestigationBudget
from reexist.tools.budget import RequestBudgetTracker


def _runtime(
    executor: MockModelExecutor,
    *,
    tracker: RequestBudgetTracker | None = None,
    max_tokens: int | None = None,
    timeout_seconds: float | None = None,
    max_retries: int | None = None,
    sleep=None,
) -> AgentRuntime:
    provider = create_model_provider(ModelProviderConfig())
    assert isinstance(provider, MockModelProvider)
    return AgentRuntime(
        provider,
        executor,
        request_tracker=tracker,
        max_tokens=max_tokens,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        sleep=sleep,
    )


class _NoSleep:
    """Records retry delays without waiting, keeping tests deterministic."""

    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


@pytest.mark.unit
async def test_successful_task_returns_typed_result_and_accounts_budget() -> None:
    """A successful task reports typed output and consumes one request unit."""
    executor = MockModelExecutor(
        response_text="model-response",
        tokens_in=120,
        tokens_out=45,
    )
    tracker = RequestBudgetTracker(max_requests=5)
    runtime = _runtime(executor, tracker=tracker)

    result = await runtime.run_task("extraction", "sanitized prompt")

    assert result.outcome is ModelExecutionOutcome.SUCCEEDED
    assert result.text == "model-response"
    assert result.attempts == 1
    assert result.tokens_in == 120
    assert result.tokens_out == 45
    assert runtime.tokens_used == 165
    assert tracker.requests_used == 1
    assert tracker.usage_by_component == {"llm.test": 1}
    assert len(runtime.execution_log) == 1
    assert runtime.execution_log[0].outcome is ModelExecutionOutcome.SUCCEEDED


@pytest.mark.unit
async def test_execution_records_never_store_prompts() -> None:
    """Prompt content must not persist in execution records or summaries."""
    executor = MockModelExecutor()
    runtime = _runtime(executor)

    await runtime.run_task("extraction", "SENSITIVE-PROMPT-MARKER")

    assert "SENSITIVE-PROMPT-MARKER" not in runtime.execution_log[0].model_dump_json()
    assert "SENSITIVE-PROMPT-MARKER" not in str(runtime.redacted_summary())


@pytest.mark.unit
async def test_retryable_failure_recovers_with_bounded_backoff() -> None:
    """One transient failure retries once, accounting both attempts."""
    executor = MockModelExecutor(retryable_failures=1)
    tracker = RequestBudgetTracker(max_requests=5)
    sleep = _NoSleep()
    runtime = _runtime(executor, tracker=tracker, max_retries=2, sleep=sleep)

    result = await runtime.run_task("synthesis", "prompt")

    assert result.outcome is ModelExecutionOutcome.SUCCEEDED
    assert result.attempts == 2
    assert executor.calls == 2
    assert tracker.requests_used == 2
    assert sleep.delays == [0.5]


@pytest.mark.unit
async def test_permanent_executor_failure_fails_without_retry() -> None:
    """Non-retryable executor errors surface as normalized runtime errors."""
    executor = MockModelExecutor(permanent_failure=True)
    tracker = RequestBudgetTracker(max_requests=5)
    sleep = _NoSleep()
    runtime = _runtime(executor, tracker=tracker, max_retries=3, sleep=sleep)

    with pytest.raises(AgentRuntimeError) as error:
        await runtime.run_task("synthesis", "prompt")

    assert error.value.code == "MOCK_PERMANENT_FAILURE"
    assert error.value.retryable is False
    assert executor.calls == 1
    assert tracker.requests_used == 1
    assert sleep.delays == []
    assert runtime.execution_log[0].outcome is ModelExecutionOutcome.FAILED


@pytest.mark.unit
async def test_retry_exhaustion_fails_with_normalized_code() -> None:
    """Persistent transient failures stop after the bounded retry allowance."""
    executor = MockModelExecutor(retryable_failures=10)
    sleep = _NoSleep()
    runtime = _runtime(executor, max_retries=1, sleep=sleep)

    with pytest.raises(AgentRuntimeError):
        await runtime.run_task("synthesis", "prompt")

    assert executor.calls == 2
    assert sleep.delays == [0.5]
    assert runtime.execution_log[0].attempts == 2


@pytest.mark.unit
async def test_timeout_retries_then_fails_with_timeout_code() -> None:
    """Task timeouts retry within bounds and surface MODEL_TIMEOUT."""
    executor = MockModelExecutor(timeout_delay=0.05)
    sleep = _NoSleep()
    runtime = _runtime(executor, timeout_seconds=0.001, max_retries=1, sleep=sleep)

    with pytest.raises(AgentRuntimeError) as error:
        await runtime.run_task("synthesis", "prompt")

    assert error.value.code == "MODEL_TIMEOUT"
    assert error.value.retryable is True
    assert executor.calls == 2
    assert runtime.execution_log[0].outcome is ModelExecutionOutcome.TIMEOUT


@pytest.mark.unit
async def test_cancellation_propagates_and_is_recorded() -> None:
    """Cooperative cancellation is never swallowed or converted to retries."""
    executor = MockModelExecutor(raise_cancelled=True)
    tracker = RequestBudgetTracker(max_requests=5)
    sleep = _NoSleep()
    runtime = _runtime(executor, tracker=tracker, max_retries=3, sleep=sleep)

    with pytest.raises(asyncio.CancelledError):
        await runtime.run_task("synthesis", "prompt")

    assert executor.calls == 1
    assert sleep.delays == []
    assert runtime.execution_log[0].outcome is ModelExecutionOutcome.CANCELLED


@pytest.mark.unit
async def test_request_budget_exhaustion_blocks_execution() -> None:
    """Exhausted request budgets fail before the executor is invoked."""
    executor = MockModelExecutor()
    tracker = RequestBudgetTracker(max_requests=1)
    runtime = _runtime(executor, tracker=tracker)

    await runtime.run_task("first", "prompt")

    with pytest.raises(ModelBudgetExhaustedError):
        await runtime.run_task("second", "prompt")

    assert executor.calls == 1
    assert runtime.execution_log[-1].outcome is ModelExecutionOutcome.BUDGET_EXHAUSTED


@pytest.mark.unit
async def test_request_budget_exhaustion_during_retries_is_normalized() -> None:
    """Retry attempts that exceed the shared tracker are normalized, not looped."""
    executor = MockModelExecutor(retryable_failures=5)
    tracker = RequestBudgetTracker(max_requests=2)
    sleep = _NoSleep()
    runtime = _runtime(executor, tracker=tracker, max_retries=5, sleep=sleep)

    with pytest.raises(ModelBudgetExhaustedError) as error:
        await runtime.run_task("synthesis", "prompt")

    assert error.value.code == "MODEL_BUDGET_EXHAUSTED"
    assert executor.calls == 2
    assert runtime.execution_log[0].outcome is ModelExecutionOutcome.BUDGET_EXHAUSTED


@pytest.mark.unit
async def test_token_budget_blocks_subsequent_tasks() -> None:
    """Token budgets gate follow-up tasks but never corrupt the first result."""
    executor = MockModelExecutor(tokens_in=600, tokens_out=400)
    runtime = _runtime(executor, max_tokens=1000)

    first = await runtime.run_task("first", "prompt")
    assert first.tokens_in + first.tokens_out == 1000

    with pytest.raises(ModelBudgetExhaustedError):
        await runtime.run_task("second", "prompt")

    assert executor.calls == 1


@pytest.mark.unit
async def test_token_budget_disabled_when_unbounded() -> None:
    """Unset token budgets allow repeated offline tasks."""
    executor = MockModelExecutor(tokens_in=10_000, tokens_out=10_000)
    runtime = _runtime(executor)

    await runtime.run_task("first", "prompt")
    await runtime.run_task("second", "prompt")

    assert runtime.tokens_used == 40_000


@pytest.mark.unit
async def test_runtime_defaults_derive_from_provider_configuration() -> None:
    """Timeout and retry defaults come from provider config when not overridden."""
    provider_config = ModelProviderConfig(
        provider=ModelProviderKind.OLLAMA,
        model="llama3.2",
        timeout_seconds=12.5,
        max_retries=4,
    )
    provider = create_model_provider(provider_config)
    runtime = AgentRuntime(provider, MockModelExecutor())

    summary = runtime.redacted_summary()

    assert summary["timeout_seconds"] == 12.5
    assert summary["max_retries"] == 4
    assert provider.model_name in str(summary)
    assert provider.endpoint_url == "http://localhost:11434"


@pytest.mark.unit
async def test_runtime_construction_from_investigation_budget() -> None:
    """A helper binding runtime bounds to the shared investigation budget."""
    budget = InvestigationBudget(max_requests=9, max_tokens=1000)
    executor = MockModelExecutor(tokens_in=600, tokens_out=400)
    tracker = RequestBudgetTracker.from_investigation_budget(budget)
    provider = create_model_provider(ModelProviderConfig())
    runtime = AgentRuntime(
        provider,
        executor,
        request_tracker=tracker,
        max_tokens=budget.max_tokens,
    )

    await runtime.run_task("first", "prompt")

    with pytest.raises(ModelBudgetExhaustedError):
        await runtime.run_task("second", "prompt")

    assert tracker.requests_used == 1
    assert budget.allow_paid_providers is False
