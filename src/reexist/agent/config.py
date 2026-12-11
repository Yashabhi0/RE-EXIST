"""Typed configuration for shared agent LLM model providers.

Configuration parsing and provider construction are fully offline: this module
performs no network requests and never logs or serializes credential material.
Provider execution (model API calls) is deferred to the agent runtime phase.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from enum import StrEnum
from typing import Self

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator

from reexist.models import ReexistBaseModel

DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_TEST_MODEL_NAME = "reexist-test-model"

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_CREDENTIAL_PROVIDERS = frozenset({"groq", "openai_compatible"})


class ModelProviderKind(StrEnum):
    """Supported model provider categories for the shared agent."""

    OLLAMA = "ollama"
    GROQ = "groq"
    OPENAI_COMPATIBLE = "openai_compatible"
    TEST = "test"


class ModelProviderConfig(ReexistBaseModel):
    """Validated configuration describing one constructible model provider.

    Field semantics:
    - ``provider``: provider category driving factory selection.
    - ``model``: provider-specific model identifier (required except for ``test``).
    - ``base_url``: endpoint override; defaults are resolved per provider.
    - ``api_key``: credential for providers that require one (``SecretStr``).
    - ``timeout_seconds`` / ``max_retries``: bounded execution defaults for the
      agent runtime; they do not trigger requests by themselves.
    """

    provider: ModelProviderKind = Field(default=ModelProviderKind.TEST)
    model: str | None = Field(default=None, min_length=1, max_length=200)
    base_url: AnyHttpUrl | None = Field(default=None)
    api_key: SecretStr | None = Field(default=None)
    timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    max_retries: int = Field(default=2, ge=0, le=10)

    @field_validator("model")
    @classmethod
    def _reject_control_chars_in_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if "\r" in value or "\n" in value or "\x00" in value:
            raise ValueError("model identifier must not contain control or newline characters.")
        return value

    @field_validator("api_key", mode="before")
    @classmethod
    def _normalize_api_key(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return None
            if "\r" in stripped or "\n" in stripped or "\x00" in stripped:
                raise ValueError("api_key must not contain control or newline characters.")
            return stripped
        return value

    @field_validator("base_url")
    @classmethod
    def _require_https_for_non_local(cls, value: AnyHttpUrl | None) -> AnyHttpUrl | None:
        if value is None:
            return None
        host = (value.host or "").lower()
        is_local = host in _LOCAL_HOSTS
        if value.scheme != "https" and not is_local:
            raise ValueError("base_url must use HTTPS for non-local hosts.")
        return value

    @model_validator(mode="after")
    def _validate_provider_combination(self) -> Self:
        if self.provider is ModelProviderKind.TEST:
            if self.api_key is not None:
                raise ValueError("The test provider must not configure an api_key.")
            if self.base_url is not None:
                raise ValueError("The test provider must not configure a base_url.")
            return self
        if self.model is None:
            raise ValueError(
                f"model is required for provider '{self.provider.value}'. "
                "Set REEXIST_LLM_MODEL or the provider-specific model variable."
            )
        if self.provider is ModelProviderKind.OPENAI_COMPATIBLE and self.base_url is None:
            raise ValueError(
                "base_url is required for the openai_compatible provider because "
                "there is no universal default endpoint."
            )
        return self

    @property
    def requires_api_key(self) -> bool:
        """Return True when the provider category requires a credential."""
        return self.provider.value in _CREDENTIAL_PROVIDERS

    @property
    def is_local_only(self) -> bool:
        """Return True when resolution stays fully local (no cloud endpoint)."""
        if self.provider is ModelProviderKind.TEST:
            return True
        if self.provider is ModelProviderKind.OLLAMA and self.base_url is None:
            return True
        if self.base_url is None:
            return False
        return (self.base_url.host or "").lower() in _LOCAL_HOSTS

    def resolved_base_url(self) -> str | None:
        """Return the effective endpoint URL for the provider, with safe defaults."""
        if self.provider is ModelProviderKind.TEST:
            return None
        if self.base_url is not None:
            return str(self.base_url).rstrip("/")
        if self.provider is ModelProviderKind.OLLAMA:
            return DEFAULT_OLLAMA_BASE_URL
        if self.provider is ModelProviderKind.GROQ:
            return DEFAULT_GROQ_BASE_URL
        return None

    def resolved_model_name(self) -> str:
        """Return the effective model identifier, defaulting only for the test provider."""
        if self.model is not None:
            return self.model
        return DEFAULT_TEST_MODEL_NAME

    def redacted_summary(self) -> dict[str, object]:
        """Return a credential-free configuration summary for diagnostics."""
        return {
            "provider": self.provider.value,
            "model": self.resolved_model_name(),
            "base_url": self.resolved_base_url(),
            "requires_api_key": self.requires_api_key,
            "is_local_only": self.is_local_only,
            "has_api_key": self.api_key is not None,
            "timeout_seconds": self.timeout_seconds,
            "max_retries": self.max_retries,
        }

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Self:
        """Load provider configuration from environment variables without network access.

        Precedence: generic ``REEXIST_LLM_*`` variables override provider-specific
        fallbacks (``OLLAMA_*``, ``GROQ_*``). Unset variables fall back to the
        offline ``test`` provider so a fresh clone never requires credentials.
        """
        source = os.environ if env is None else env
        data: dict[str, object] = {}

        provider_raw = source.get("REEXIST_LLM_PROVIDER", "").strip()
        try:
            provider = ModelProviderKind(provider_raw) if provider_raw else ModelProviderKind.TEST
        except ValueError:
            # Surface unknown provider identifiers as field-level ValidationError.
            data["provider"] = provider_raw
            return cls.model_validate(data)
        data["provider"] = provider

        if model := source.get("REEXIST_LLM_MODEL", "").strip():
            data["model"] = model
        elif provider is ModelProviderKind.OLLAMA and (
            ollama_model := source.get("OLLAMA_MODEL", "").strip()
        ):
            data["model"] = ollama_model
        elif provider is ModelProviderKind.GROQ and (
            groq_model := source.get("GROQ_MODEL", "").strip()
        ):
            data["model"] = groq_model

        if base_url := source.get("REEXIST_LLM_BASE_URL", "").strip():
            data["base_url"] = base_url
        elif provider is ModelProviderKind.OLLAMA and (
            ollama_url := source.get("OLLAMA_BASE_URL", "").strip()
        ):
            data["base_url"] = ollama_url

        if api_key := source.get("REEXIST_LLM_API_KEY", "").strip():
            data["api_key"] = api_key
        elif provider is ModelProviderKind.GROQ and (
            groq_key := source.get("GROQ_API_KEY", "").strip()
        ):
            data["api_key"] = groq_key

        if timeout := source.get("REEXIST_LLM_TIMEOUT_SECONDS", "").strip():
            data["timeout_seconds"] = float(timeout)
        if retries := source.get("REEXIST_LLM_MAX_RETRIES", "").strip():
            data["max_retries"] = int(retries)

        return cls.model_validate(data)
