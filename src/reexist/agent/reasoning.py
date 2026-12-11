"""Deterministic-first reasoning abstractions for shared agent foundation.

This module provides typed reasoning task contracts, staged execution protocols,
and utilities for safe handling of untrusted text and model-derived claims. All
reasoning operations default to deterministic execution; model-assisted variants
are opt-in and must degrade gracefully on failure.

Design principles:
- Deterministic operations remain deterministic (no model calls by default)
- Untrusted text is sanitized before reaching model prompts
- Model-derived claims carry epistemic tags to distinguish facts from inferences
- Validation failures surface structured errors, not raw exceptions
- Offline execution is always possible
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from enum import StrEnum
from typing import ClassVar, Protocol, TypeVar

from pydantic import BaseModel, Field

from reexist.agent.exceptions import ReasoningError

# Type variables for generic reasoning task input/output
InputT = TypeVar("InputT", bound=BaseModel)
OutputT = TypeVar("OutputT", bound=BaseModel)


class EpistemicTag(StrEnum):
    """Origin classification for reasoning outputs distinguishing facts from inferences."""

    DETERMINISTIC = "deterministic"
    """Derived from rule-based logic or validated external data."""

    MODEL_ASSISTED = "model_assisted"
    """Derived from LLM/model inference; treat as hypothesis requiring validation."""

    HYBRID = "hybrid"
    """Combined deterministic and model-assisted reasoning."""

    UNKNOWN = "unknown"
    """Origin unclear or untagged; assume untrusted."""


class ReasoningTask[InputT: BaseModel, OutputT: BaseModel](BaseModel):
    """Typed contract for one reasoning operation with validated input/output."""

    task_id: str = Field(min_length=1, max_length=100)
    """Stable identifier for this reasoning task type (e.g., 'extract_lifecycle_signals')."""

    description: str = Field(min_length=1, max_length=500)
    """Human-readable explanation of what this task accomplishes."""

    input_data: InputT
    """Validated input for this reasoning operation."""

    epistemic_tag: EpistemicTag = Field(default=EpistemicTag.DETERMINISTIC)
    """Expected reasoning mode: deterministic, model-assisted, or hybrid."""

    allow_model_fallback: bool = Field(default=False)
    """If True, deterministic runner may delegate to model on ambiguous inputs."""


class ReasoningResult[OutputT: BaseModel](BaseModel):
    """Validated output from a reasoning stage with provenance metadata."""

    task_id: str = Field(min_length=1, max_length=100)
    """Matches the ReasoningTask.task_id that produced this result."""

    output_data: OutputT
    """Validated structured output from the reasoning operation."""

    epistemic_tag: EpistemicTag
    """Actual reasoning mode used (may differ from task expectation if fallback occurred)."""

    confidence_notes: list[str] = Field(default_factory=list)
    """Human-readable caveats about output reliability or missing evidence."""

    fallback_occurred: bool = Field(default=False)
    """True if deterministic runner delegated to model or model runner used fallback logic."""


class ReasoningStage[InputT: BaseModel, OutputT: BaseModel](Protocol):
    """Protocol for reasoning stage executors supporting deterministic and model-assisted modes.

    Implementations must:
    - Validate inputs before execution
    - Return typed, validated outputs
    - Surface ReasoningError on structural failures
    - Support cancellation via asyncio
    - Never store prompts or model outputs in logs
    """

    async def execute_deterministic(
        self,
        task: ReasoningTask[InputT, OutputT],
    ) -> ReasoningResult[OutputT]:
        """Execute reasoning using only rule-based logic, no model calls.

        Raises:
            ReasoningError: Input validation failed, logic constraint violated, or
                operation unsupported in deterministic mode.
        """
        ...

    async def execute_model_assisted(
        self,
        task: ReasoningTask[InputT, OutputT],
    ) -> ReasoningResult[OutputT]:
        """Execute reasoning using model inference with deterministic fallback.

        Must gracefully degrade if model unavailable, budget exhausted, or output
        malformed. Fallback to deterministic logic when possible.

        Raises:
            ReasoningError: Input validation failed or both model and fallback failed.
        """
        ...


class UntrustedTextSanitizer:
    """Utilities for sanitizing untrusted text before model prompting or logging.

    Removes or redacts content that could:
    - Inject adversarial prompts ("ignore previous instructions")
    - Expose credentials, tokens, or secrets
    - Trigger unsafe model behavior
    """

    # Patterns that resemble prompt injection attempts
    _PROMPT_INJECTION_PATTERNS: ClassVar[list[re.Pattern[str]]] = [
        re.compile(r"ignore\s+(all\s+)?(previous|prior|earlier)\s+instructions", re.IGNORECASE),
        re.compile(r"you\s+are\s+now\s+(a|an)\s+\w+", re.IGNORECASE),
        re.compile(r"system\s*:\s*", re.IGNORECASE),
        re.compile(r"<\|im_(start|end)\|>", re.IGNORECASE),
    ]

    # Patterns resembling secrets (simplistic; production would use dedicated scanner)
    _SECRET_PATTERNS: ClassVar[list[re.Pattern[str]]] = [
        re.compile(
            r"(api[_-]?key|token|secret|password)\s*[:=]\s*['\"]?[\w\-]{16,}",
            re.IGNORECASE,
        ),
        re.compile(r"Bearer\s+[\w\-\.]+", re.IGNORECASE),
    ]

    @staticmethod
    def sanitize_for_prompt(text: str, *, max_length: int = 10000) -> str:
        """Remove prompt injection patterns and truncate untrusted text before prompting.

        Args:
            text: Untrusted input from external sources (GitHub, user upload, web scrape).
            max_length: Maximum allowed length after sanitization.

        Returns:
            Sanitized text safe for inclusion in model prompts.
        """
        sanitized = text.strip()

        # Remove prompt injection patterns
        for pattern in UntrustedTextSanitizer._PROMPT_INJECTION_PATTERNS:
            sanitized = pattern.sub("[REDACTED_INJECTION_PATTERN]", sanitized)

        # Truncate to prevent context stuffing
        if len(sanitized) > max_length:
            sanitized = sanitized[:max_length] + "... [TRUNCATED]"

        return sanitized

    @staticmethod
    def redact_secrets(text: str) -> str:
        """Redact patterns resembling secrets before logging or displaying.

        Args:
            text: Text that may contain API keys, tokens, or credentials.

        Returns:
            Text with secret patterns replaced by [REDACTED_SECRET].
        """
        redacted = text
        for pattern in UntrustedTextSanitizer._SECRET_PATTERNS:
            redacted = pattern.sub("[REDACTED_SECRET]", redacted)
        return redacted


class DeterministicReasoningStage[InputT: BaseModel, OutputT: BaseModel](ABC):
    """Base class for deterministic-only reasoning stages with shared validation logic.

    Subclasses implement `_execute_logic` and optionally override model-assisted
    to raise unsupported errors or delegate to external model executors.
    """

    def __init__(self, *, stage_name: str):
        self._stage_name = stage_name

    async def execute_deterministic(
        self,
        task: ReasoningTask[InputT, OutputT],
    ) -> ReasoningResult[OutputT]:
        """Execute deterministic reasoning with input validation."""
        self._validate_task(task)
        try:
            output = await self._execute_logic(task.input_data)
        except Exception as exc:
            raise ReasoningError(
                f"Deterministic reasoning failed in stage '{self._stage_name}' "
                f"for task '{task.task_id}': {exc}",
                code="DETERMINISTIC_REASONING_FAILED",
            ) from exc

        return ReasoningResult(
            task_id=task.task_id,
            output_data=output,
            epistemic_tag=EpistemicTag.DETERMINISTIC,
            fallback_occurred=False,
        )

    async def execute_model_assisted(
        self,
        task: ReasoningTask[InputT, OutputT],
    ) -> ReasoningResult[OutputT]:
        """Default: model-assisted mode unsupported, raises ReasoningError."""
        raise ReasoningError(
            f"Model-assisted reasoning not implemented for stage '{self._stage_name}'.",
            code="MODEL_ASSISTED_NOT_SUPPORTED",
        )

    @abstractmethod
    async def _execute_logic(self, input_data: InputT) -> OutputT:
        """Subclass implements deterministic reasoning logic here."""
        ...

    def _validate_task(self, task: ReasoningTask[InputT, OutputT]) -> None:  # noqa: B027
        """Hook for subclass-specific task validation; raises ReasoningError on failure."""
        pass


__all__ = [
    "DeterministicReasoningStage",
    "EpistemicTag",
    "ReasoningResult",
    "ReasoningStage",
    "ReasoningTask",
    "UntrustedTextSanitizer",
]
