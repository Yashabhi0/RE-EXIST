"""Structured exceptions for the shared agent model provider layer."""

from __future__ import annotations


class AgentError(Exception):
    """Base exception for shared agent infrastructure failures."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "AGENT_ERROR",
    ) -> None:
        super().__init__(message)
        self.code = code


class AgentProviderError(AgentError):
    """Base exception for shared agent provider configuration failures."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "AGENT_PROVIDER_ERROR",
    ) -> None:
        super().__init__(message, code=code)


class UnsupportedModelProviderError(AgentProviderError):
    """Raised when a provider identifier has no registered factory constructor."""

    def __init__(self, provider: str) -> None:
        super().__init__(
            f"Unsupported model provider identifier: '{provider}'. "
            "Supported providers: ollama, groq, openai_compatible, test.",
            code="UNSUPPORTED_MODEL_PROVIDER",
        )
        self.provider = provider


class MissingProviderCredentialError(AgentProviderError):
    """Raised when a provider requiring credentials is constructed without them."""

    def __init__(self, provider: str, credential_hint: str) -> None:
        super().__init__(
            f"The '{provider}' model provider requires an API key. "
            f"Configure it via {credential_hint}.",
            code="MISSING_PROVIDER_CREDENTIAL",
        )
        self.provider = provider
        self.credential_hint = credential_hint


class ModelExecutionError(AgentError):
    """Raised by model executors when a model invocation fails."""

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        code: str = "MODEL_EXECUTION_FAILED",
    ) -> None:
        super().__init__(message, code=code)
        self.retryable = retryable


class AgentRuntimeError(AgentError):
    """Raised when a model task cannot complete after bounded retries."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "AGENT_RUNTIME_ERROR",
        retryable: bool = False,
    ) -> None:
        super().__init__(message, code=code)
        self.retryable = retryable


class ModelBudgetExhaustedError(AgentRuntimeError):
    """Raised when request or token budget forbids another model task."""

    def __init__(self, message: str, *, code: str = "MODEL_BUDGET_EXHAUSTED") -> None:
        super().__init__(message, code=code, retryable=False)


class ReasoningError(AgentError):
    """Raised when a reasoning task cannot be executed or validated."""

    def __init__(self, message: str, *, code: str = "REASONING_ERROR") -> None:
        super().__init__(message, code=code)


class OrchestrationError(AgentError):
    """Raised when an investigation request cannot be routed to a foundation."""

    def __init__(self, message: str, *, code: str = "ORCHESTRATION_ERROR") -> None:
        super().__init__(message, code=code)
