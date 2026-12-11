"""Shared model provider abstraction and offline factory.

Providers constructed here are inert descriptors: they hold validated
configuration and expose credential-free diagnostics, but never open sockets,
spawn HTTP clients, or invoke models. Binding providers to an executable agent
runtime (including pydantic-ai models and request-budget accounting) is the
scope of the next agent checkpoint.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from reexist.agent.config import (
    ModelProviderConfig,
    ModelProviderKind,
)
from reexist.agent.exceptions import MissingProviderCredentialError, UnsupportedModelProviderError


@runtime_checkable
class ModelProvider(Protocol):
    """Contract the shared agent runtime uses to reference a configured model."""

    @property
    def kind(self) -> ModelProviderKind:
        """Provider category identifier."""

    @property
    def model_name(self) -> str:
        """Effective model identifier."""

    @property
    def endpoint_url(self) -> str | None:
        """Resolved endpoint URL, or None for offline providers."""

    @property
    def requires_api_key(self) -> bool:
        """Whether the provider needs a credential before execution."""

    @property
    def timeout_seconds(self) -> float:
        """Bounded per-request timeout reserved for the agent runtime."""

    @property
    def max_retries(self) -> int:
        """Bounded retry allowance reserved for the agent runtime."""

    def redacted_summary(self) -> dict[str, object]:
        """Credential-free diagnostic summary."""


class BaseModelProvider:
    """Shared inert base implementing the ModelProvider contract."""

    def __init__(self, config: ModelProviderConfig) -> None:
        self._config = config

    @property
    def kind(self) -> ModelProviderKind:
        """Provider category identifier."""
        return self._config.provider

    @property
    def model_name(self) -> str:
        """Effective model identifier."""
        return self._config.resolved_model_name()

    @property
    def endpoint_url(self) -> str | None:
        """Resolved endpoint URL, or None for offline providers."""
        return self._config.resolved_base_url()

    @property
    def requires_api_key(self) -> bool:
        """Whether the provider needs a credential before execution."""
        return self._config.requires_api_key

    @property
    def timeout_seconds(self) -> float:
        """Bounded per-request timeout reserved for the agent runtime."""
        return self._config.timeout_seconds

    @property
    def max_retries(self) -> int:
        """Bounded retry allowance reserved for the agent runtime."""
        return self._config.max_retries

    @property
    def config(self) -> ModelProviderConfig:
        """The validated configuration backing this provider descriptor."""
        return self._config

    def redacted_summary(self) -> dict[str, object]:
        """Credential-free diagnostic summary."""
        return {
            "kind": self.kind.value,
            "model_name": self.model_name,
            "endpoint_url": self.endpoint_url,
            "requires_api_key": self.requires_api_key,
            "timeout_seconds": self.timeout_seconds,
            "max_retries": self.max_retries,
        }


class OllamaModelProvider(BaseModelProvider):
    """Local-first Ollama provider descriptor (no credential, local endpoint)."""


class GroqModelProvider(BaseModelProvider):
    """Groq cloud provider descriptor requiring an API key at construction."""

    def __init__(self, config: ModelProviderConfig) -> None:
        super().__init__(config)
        if config.api_key is None:
            raise MissingProviderCredentialError(
                "groq",
                credential_hint="GROQ_API_KEY (or REEXIST_LLM_API_KEY)",
            )


class OpenAICompatibleModelProvider(BaseModelProvider):
    """OpenAI-compatible endpoint provider descriptor requiring an API key."""

    def __init__(self, config: ModelProviderConfig) -> None:
        super().__init__(config)
        if config.api_key is None:
            raise MissingProviderCredentialError(
                "openai_compatible",
                credential_hint="REEXIST_LLM_API_KEY",
            )


class MockModelProvider(BaseModelProvider):
    """Fully offline deterministic provider used by unit and integration tests."""


_PROVIDER_CONSTRUCTORS: dict[ModelProviderKind, type[BaseModelProvider]] = {
    ModelProviderKind.OLLAMA: OllamaModelProvider,
    ModelProviderKind.GROQ: GroqModelProvider,
    ModelProviderKind.OPENAI_COMPATIBLE: OpenAICompatibleModelProvider,
    ModelProviderKind.TEST: MockModelProvider,
}


def create_model_provider(config: ModelProviderConfig) -> ModelProvider:
    """Construct the provider descriptor matching the validated configuration.

    Construction is offline and deterministic: no network calls, no implicit
    fallback to another provider, and no model substitution occur here.
    """
    constructor = _PROVIDER_CONSTRUCTORS.get(config.provider)
    if constructor is None:
        raise UnsupportedModelProviderError(str(config.provider))
    return constructor(config)
