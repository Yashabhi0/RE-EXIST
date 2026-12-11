"""Unit tests for shared agent model provider configuration."""

import pytest
from pydantic import SecretStr, ValidationError

from reexist.agent import (
    DEFAULT_GROQ_BASE_URL,
    DEFAULT_OLLAMA_BASE_URL,
    DEFAULT_TEST_MODEL_NAME,
    ModelProviderConfig,
    ModelProviderKind,
)


@pytest.mark.unit
def test_default_config_is_offline_test_provider() -> None:
    """A fresh configuration with no inputs resolves to the offline test provider."""
    config = ModelProviderConfig()

    assert config.provider is ModelProviderKind.TEST
    assert config.model is None
    assert config.base_url is None
    assert config.api_key is None
    assert config.requires_api_key is False
    assert config.is_local_only is True
    assert config.resolved_base_url() is None
    assert config.resolved_model_name() == DEFAULT_TEST_MODEL_NAME
    assert config.timeout_seconds == 30.0
    assert config.max_retries == 2


@pytest.mark.unit
def test_valid_ollama_config_accepts_local_http_endpoint() -> None:
    """Ollama configuration supports configurable local base URLs."""
    config = ModelProviderConfig(
        provider=ModelProviderKind.OLLAMA,
        model="llama3.2",
        base_url="http://localhost:11434",
    )

    assert config.provider is ModelProviderKind.OLLAMA
    assert config.requires_api_key is False
    assert config.resolved_base_url() == "http://localhost:11434"
    assert config.is_local_only is True


@pytest.mark.unit
def test_ollama_config_resolves_default_endpoint_when_base_url_missing() -> None:
    """Omitting base_url falls back to the documented local Ollama default."""
    config = ModelProviderConfig(provider=ModelProviderKind.OLLAMA, model="qwen2.5:7b")

    assert config.resolved_base_url() == DEFAULT_OLLAMA_BASE_URL


@pytest.mark.unit
def test_valid_groq_config_tracks_credential_requirement() -> None:
    """Groq configuration marks the credential requirement without leaking the key."""
    config = ModelProviderConfig(
        provider=ModelProviderKind.GROQ,
        model="llama-3.3-70b-versatile",
        api_key="gsk_not_a_real_key",
    )

    assert config.requires_api_key is True
    assert config.api_key is not None
    assert isinstance(config.api_key, SecretStr)
    assert config.resolved_base_url() == DEFAULT_GROQ_BASE_URL


@pytest.mark.unit
def test_valid_openai_compatible_config_requires_explicit_endpoint() -> None:
    """OpenAI-compatible configuration demands an explicit base_url and credential."""
    config = ModelProviderConfig(
        provider=ModelProviderKind.OPENAI_COMPATIBLE,
        model="local-serving-model",
        base_url="https://inference.example.internal/v1",
        api_key="sk_placeholder_key",
    )

    assert config.resolved_base_url() == "https://inference.example.internal/v1"
    assert config.requires_api_key is True


@pytest.mark.unit
@pytest.mark.parametrize(
    "invalid_kwargs",
    [
        {"provider": "ollama"},
        {"provider": "groq"},
        {"provider": "openai_compatible", "base_url": "https://inference.example.internal/v1"},
        {"provider": "openai_compatible", "model": "m", "base_url": None},
        {"provider": "test", "api_key": "sk_placeholder_key"},
        {"provider": "test", "base_url": "https://example.internal/v1"},
        {"provider": "ollama", "model": "m", "base_url": "http://remote.example.internal"},
        {"provider": "ollama", "model": "bad\nmodel"},
        {"provider": "groq", "model": "m", "api_key": "bad\nkey"},
        {"provider": "groq", "model": "m", "timeout_seconds": 0},
        {"provider": "groq", "model": "m", "timeout_seconds": 301.0},
        {"provider": "groq", "model": "m", "max_retries": -1},
        {"provider": "groq", "model": "m", "max_retries": 11},
        {"provider": "bogus", "model": "m"},
    ],
)
def test_invalid_provider_configurations_are_rejected(invalid_kwargs: dict[str, object]) -> None:
    """Missing required fields, invalid URLs, and unknown providers are rejected."""
    with pytest.raises(ValidationError):
        ModelProviderConfig.model_validate(invalid_kwargs)


@pytest.mark.unit
def test_blank_api_key_is_normalized_to_none() -> None:
    """Blank credential strings parse to None so offline flows stay valid."""
    config = ModelProviderConfig(
        provider=ModelProviderKind.GROQ,
        model="llama-3.3-70b-versatile",
        api_key="   ",
    )

    assert config.api_key is None


@pytest.mark.unit
def test_secrets_are_redacted_from_all_diagnostics() -> None:
    """Credential material must never leak through repr, JSON, or summaries."""
    secret = "gsk_super_secret_value_98765"
    config = ModelProviderConfig(
        provider=ModelProviderKind.GROQ,
        model="llama-3.3-70b-versatile",
        api_key=secret,
    )

    assert secret not in repr(config)
    assert secret not in str(config)
    assert secret not in config.model_dump_json()
    assert secret not in str(config.redacted_summary())
    assert config.redacted_summary()["has_api_key"] is True


@pytest.mark.unit
def test_from_env_defaults_to_offline_test_provider() -> None:
    """An empty environment yields the offline test provider without credentials."""
    config = ModelProviderConfig.from_env({})

    assert config.provider is ModelProviderKind.TEST
    assert config.api_key is None


@pytest.mark.unit
def test_from_env_applies_generic_overrides() -> None:
    """Generic REEXIST_LLM_* variables populate every typed field."""
    config = ModelProviderConfig.from_env(
        {
            "REEXIST_LLM_PROVIDER": "groq",
            "REEXIST_LLM_MODEL": "llama-3.3-70b-versatile",
            "REEXIST_LLM_TIMEOUT_SECONDS": "45.5",
            "REEXIST_LLM_MAX_RETRIES": "4",
        }
    )

    assert config.provider is ModelProviderKind.GROQ
    assert config.model == "llama-3.3-70b-versatile"
    assert config.timeout_seconds == 45.5
    assert config.max_retries == 4


@pytest.mark.unit
def test_from_env_applies_provider_specific_fallbacks() -> None:
    """Ollama/Groq variables are honored when generic ones are absent."""
    ollama = ModelProviderConfig.from_env(
        {
            "REEXIST_LLM_PROVIDER": "ollama",
            "OLLAMA_MODEL": "llama3.2",
            "OLLAMA_BASE_URL": "http://localhost:11500",
        }
    )
    groq = ModelProviderConfig.from_env(
        {
            "REEXIST_LLM_PROVIDER": "groq",
            "GROQ_MODEL": "llama-3.1-8b-instant",
            "GROQ_API_KEY": "gsk_placeholder",
        }
    )

    assert ollama.provider is ModelProviderKind.OLLAMA
    assert ollama.model == "llama3.2"
    assert ollama.resolved_base_url() == "http://localhost:11500"
    assert groq.provider is ModelProviderKind.GROQ
    assert groq.model == "llama-3.1-8b-instant"
    assert groq.api_key is not None


@pytest.mark.unit
def test_from_env_generic_values_take_precedence_over_provider_specifics() -> None:
    """Generic overrides must win over provider-specific fallback variables."""
    config = ModelProviderConfig.from_env(
        {
            "REEXIST_LLM_PROVIDER": "groq",
            "REEXIST_LLM_MODEL": "generic-model",
            "REEXIST_LLM_API_KEY": "generic-key",
            "GROQ_MODEL": "groq-model",
            "GROQ_API_KEY": "groq-key",
        }
    )

    assert config.model == "generic-model"
    assert config.api_key is not None
    assert config.api_key.get_secret_value() == "generic-key"


@pytest.mark.unit
def test_from_env_ignores_blank_values_and_rejects_unknown_providers() -> None:
    """Blank variables fall through; unknown provider identifiers fail validation."""
    blank = ModelProviderConfig.from_env(
        {
            "REEXIST_LLM_PROVIDER": "ollama",
            "OLLAMA_MODEL": "llama3.2",
            "GROQ_API_KEY": "   ",
            "REEXIST_LLM_TIMEOUT_SECONDS": "  ",
        }
    )
    assert blank.api_key is None
    assert blank.timeout_seconds == 30.0

    with pytest.raises(ValidationError):
        ModelProviderConfig.from_env({"REEXIST_LLM_PROVIDER": "nonexistent"})
