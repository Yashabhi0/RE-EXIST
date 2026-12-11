"""Unit tests for environment-driven application settings (B11.05)."""

from __future__ import annotations

from pathlib import Path

import pytest

from reexist.agent.config import ModelProviderKind
from reexist.config import ConfigurationError, ReexistSettings


def test_defaults_resolve_offline_without_credentials():
    """A fresh environment yields offline defaults with no secrets required."""
    settings = ReexistSettings.from_env({})

    assert settings.provider.provider is ModelProviderKind.TEST
    assert settings.provider.api_key is None
    assert settings.paid_providers_allowed is False
    assert settings.budget.allow_paid_providers is False
    assert settings.budget.max_requests >= 1
    assert settings.budget.max_tokens >= 1000
    assert settings.storage_dir == Path("./data")
    assert settings.db_path == Path("./data/reexist.sqlite3")


def test_paid_provider_requires_explicit_opt_in():
    """Selecting a credential-backed provider without opt-in fails actionably."""
    env = {
        "REEXIST_LLM_PROVIDER": "groq",
        "REEXIST_LLM_MODEL": "test-model",
        "REEXIST_LLM_API_KEY": "groq-test-key-000000",
    }

    with pytest.raises(ConfigurationError) as exc_info:
        ReexistSettings.from_env(env)

    assert exc_info.value.code == "PAID_PROVIDER_NOT_OPTED_IN"
    assert "REEXIST_ALLOW_PAID_PROVIDERS" in str(exc_info.value)


def test_paid_provider_allowed_with_opt_in():
    """Opt-in plus credentials resolves a paid provider configuration."""
    env = {
        "REEXIST_LLM_PROVIDER": "groq",
        "REEXIST_LLM_MODEL": "test-model",
        "REEXIST_LLM_API_KEY": "groq-test-key-000000",
        "REEXIST_ALLOW_PAID_PROVIDERS": "1",
    }

    settings = ReexistSettings.from_env(env)

    assert settings.provider.provider is ModelProviderKind.GROQ
    assert settings.paid_providers_allowed is True
    assert settings.budget.allow_paid_providers is True


def test_paid_provider_without_credential_names_missing_variable():
    """Opt-in without a key surfaces the credential variable to configure."""
    env = {
        "REEXIST_LLM_PROVIDER": "groq",
        "REEXIST_LLM_MODEL": "test-model",
        "REEXIST_ALLOW_PAID_PROVIDERS": "true",
    }

    with pytest.raises(ConfigurationError) as exc_info:
        ReexistSettings.from_env(env)

    assert exc_info.value.code == "MISSING_PROVIDER_CREDENTIAL"
    assert "GROQ_API_KEY" in str(exc_info.value)


def test_local_ollama_provider_needs_no_opt_in():
    """Local providers run without paid opt-in or credentials."""
    env = {
        "REEXIST_LLM_PROVIDER": "ollama",
        "REEXIST_LLM_MODEL": "llama3",
    }

    settings = ReexistSettings.from_env(env)

    assert settings.provider.provider is ModelProviderKind.OLLAMA
    assert settings.provider.api_key is None
    assert settings.paid_providers_allowed is False


def test_storage_paths_honor_env_overrides():
    """Storage directory and database path resolve from environment input."""
    env = {
        "REEXIST_STORAGE_DIR": "./scratch",
    }

    settings = ReexistSettings.from_env(env)

    assert settings.storage_dir == Path("./scratch")
    assert settings.db_path == Path("./scratch/reexist.sqlite3")

    explicit = ReexistSettings.from_env(
        {
            "REEXIST_STORAGE_DIR": "./scratch",
            "REEXIST_DB_PATH": "./alt/store.db",
        }
    )
    assert explicit.db_path == Path("./alt/store.db")


def test_budget_defaults_parse_from_env():
    """REEXIST_MAX_* overrides populate budget defaults within model bounds."""
    env = {
        "REEXIST_MAX_DURATION_SECONDS": "120",
        "REEXIST_MAX_REQUESTS": "25",
        "REEXIST_MAX_TOKENS": "5000",
        "REEXIST_MAX_CANDIDATES": "3",
    }

    settings = ReexistSettings.from_env(env)

    assert settings.budget.max_duration_seconds == 120
    assert settings.budget.max_requests == 25
    assert settings.budget.max_tokens == 5000
    assert settings.budget.max_candidates == 3


def test_invalid_budget_override_reports_actionable_bounds():
    """Out-of-bounds or non-integer overrides raise ConfigurationError with bounds."""
    with pytest.raises(ConfigurationError) as exc_info:
        ReexistSettings.from_env({"REEXIST_MAX_TOKENS": "50"})
    assert exc_info.value.code == "INVALID_BUDGET_OVERRIDE"

    with pytest.raises(ConfigurationError) as exc_info:
        ReexistSettings.from_env({"REEXIST_MAX_REQUESTS": "abc"})
    assert exc_info.value.code == "INVALID_BUDGET_OVERRIDE"
    assert "REEXIST_MAX_REQUESTS" in str(exc_info.value)


def test_redacted_summary_never_exposes_credentials():
    """Redacted summary reports booleans and paths only, never raw secrets."""
    env = {
        "REEXIST_LLM_PROVIDER": "groq",
        "REEXIST_LLM_MODEL": "test-model",
        "REEXIST_LLM_API_KEY": "groq-super-secret-key-value",
        "REEXIST_ALLOW_PAID_PROVIDERS": "1",
    }

    summary = ReexistSettings.from_env(env).redacted_summary()

    assert "groq-super-secret-key-value" not in str(summary)
    assert summary["has_api_key"] is True
    assert summary["paid_providers_allowed"] is True
    assert summary["budget"]["max_tokens"] >= 1000
    assert summary["db_path"].endswith("reexist.sqlite3")


def test_truthy_values_accept_various_forms():
    """Opt-in parsing accepts common truthy spellings and rejects others."""
    base = {
        "REEXIST_LLM_PROVIDER": "groq",
        "REEXIST_LLM_MODEL": "m",
        "REEXIST_LLM_API_KEY": "k-000000",
    }

    for truthy in ("1", "true", "YES", "On"):
        settings = ReexistSettings.from_env(
            {**base, "REEXIST_ALLOW_PAID_PROVIDERS": truthy}
        )
        assert settings.paid_providers_allowed is True

    with pytest.raises(ConfigurationError):
        ReexistSettings.from_env({**base, "REEXIST_ALLOW_PAID_PROVIDERS": "no"})
