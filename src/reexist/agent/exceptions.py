"""Structured exceptions for the shared agent model provider layer."""

from __future__ import annotations


class AgentProviderError(Exception):
    """Base exception for shared agent provider configuration failures."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "AGENT_PROVIDER_ERROR",
    ) -> None:
        super().__init__(message)
        self.code = code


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
