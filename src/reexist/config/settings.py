"""Environment-driven application settings for RE:EXIST.

Loads provider selection, budget defaults, and storage paths from environment
input without network access or paid credentials. Secrets are kept as
``SecretStr`` and never appear in redacted summaries.

Ownership note: GitHub credential handling stays inside
``reexist.intelligence.github.GitHubConfig``; this module only reads the shared
agent provider configuration and storage/budget defaults so no foundation
internal is imported here.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import Field

from reexist.agent.config import ModelProviderConfig, ModelProviderKind
from reexist.agent.exceptions import AgentError
from reexist.models import InvestigationBudget, ReexistBaseModel

_TRUTHY = {"1", "true", "yes", "on"}

_DEFAULT_DB_FILENAME = "reexist.sqlite3"


def resolve_db_path(explicit: Path | None = None, env: Mapping[str, str] | None = None) -> Path:
    """Resolve a database path without opening storage or reading a dotenv file."""
    source = os.environ if env is None else env
    if explicit is not None:
        return explicit
    if raw := source.get("REEXIST_DB_PATH", "").strip():
        return Path(raw)
    if env is not None and (storage := source.get("REEXIST_STORAGE_DIR", "").strip()):
        return Path(storage) / _DEFAULT_DB_FILENAME
    if env is not None and not any(
        source.get(k) for k in ("HOME", "USERPROFILE", "LOCALAPPDATA", "XDG_DATA_HOME")
    ):
        # Preserve the standalone settings API for a caller-supplied isolated environment.
        return Path("data") / _DEFAULT_DB_FILENAME
    if sys.platform == "win32":
        base = Path(source.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(source.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
        if not base.is_absolute():
            base = Path.home() / ".local" / "share"
    return base / "reexist" / _DEFAULT_DB_FILENAME


class ConfigurationError(AgentError):
    """Raised when settings are missing or contradict policy constraints."""

    def __init__(self, message: str, *, code: str = "CONFIGURATION_ERROR") -> None:
        super().__init__(message, code=code)


class ReexistSettings(ReexistBaseModel):
    """Typed application settings resolved from environment input."""

    provider: ModelProviderConfig
    budget: InvestigationBudget
    storage_dir: Path
    db_path: Path
    paid_providers_allowed: bool = Field(default=False)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> ReexistSettings:
        """Resolve settings from environment input, offline and credential-free by default.

        Raises:
            ConfigurationError: A paid provider is selected without explicit
                opt-in, or a credential-requiring provider is missing its key.
                Messages name the environment variables required to fix it.
        """
        source = os.environ if env is None else env

        paid_allowed = cls._parse_bool(source.get("REEXIST_ALLOW_PAID_PROVIDERS", ""))
        provider = ModelProviderConfig.from_env(source)

        if cls._is_paid_provider(provider) and not paid_allowed:
            raise ConfigurationError(
                f"Model provider '{provider.provider.value}' may incur paid usage; "
                "set REEXIST_ALLOW_PAID_PROVIDERS=1 to opt in, or keep the offline "
                "default by leaving REEXIST_LLM_PROVIDER unset.",
                code="PAID_PROVIDER_NOT_OPTED_IN",
            )

        if provider.requires_api_key and provider.api_key is None:
            credential_var = (
                "GROQ_API_KEY or REEXIST_LLM_API_KEY"
                if provider.provider is ModelProviderKind.GROQ
                else "REEXIST_LLM_API_KEY"
            )
            raise ConfigurationError(
                f"Model provider '{provider.provider.value}' requires an API key; "
                f"configure {credential_var} or switch to the local "
                "'ollama' provider.",
                code="MISSING_PROVIDER_CREDENTIAL",
            )

        db_path = resolve_db_path(env=env)
        storage_dir = Path(source.get("REEXIST_STORAGE_DIR", "").strip() or db_path.parent)
        budget = cls._resolve_budget(source, paid_allowed)

        return cls(
            provider=provider,
            budget=budget,
            storage_dir=storage_dir,
            db_path=db_path,
            paid_providers_allowed=paid_allowed,
        )

    @staticmethod
    def _is_paid_provider(provider: ModelProviderConfig) -> bool:
        """Treat credential-requiring cloud providers as paid; local/test are free."""
        return provider.requires_api_key

    @staticmethod
    def _parse_bool(raw: str) -> bool:
        return raw.strip().lower() in _TRUTHY

    @staticmethod
    def _resolve_budget(source: Mapping[str, str], paid_allowed: bool) -> InvestigationBudget:
        """Build budget defaults from REEXIST_MAX_* overrides with actionable errors."""
        data: dict[str, Any] = {
            "allow_paid_providers": paid_allowed,
        }
        duration = source.get("REEXIST_MAX_DURATION_SECONDS", "").strip()
        requests = source.get("REEXIST_MAX_REQUESTS", "").strip()
        tokens = source.get("REEXIST_MAX_TOKENS", "").strip()
        candidates = source.get("REEXIST_MAX_CANDIDATES", "").strip()

        if duration:
            data["max_duration_seconds"] = _parse_int(duration, "REEXIST_MAX_DURATION_SECONDS")
        if requests:
            data["max_requests"] = _parse_int(requests, "REEXIST_MAX_REQUESTS")
        if tokens:
            data["max_tokens"] = _parse_int(tokens, "REEXIST_MAX_TOKENS")
        if candidates:
            data["max_candidates"] = _parse_int(candidates, "REEXIST_MAX_CANDIDATES")

        try:
            return InvestigationBudget(**data)
        except ValueError as exc:
            raise ConfigurationError(
                f"Invalid budget override(s): {exc}. Bounds: "
                "duration 1..3600 seconds, requests 1..1000, tokens 1000..2000000 "
                "(REEXIST_MAX_TOKENS), candidates 1..100.",
                code="INVALID_BUDGET_OVERRIDE",
            ) from exc

    def redacted_summary(self) -> dict[str, object]:
        """Return a credential-free summary safe for logs and diagnostics."""
        provider_summary = self.provider.redacted_summary()
        return {
            "provider_kind": provider_summary.get("provider"),
            "model": provider_summary.get("model"),
            "has_api_key": bool(provider_summary.get("has_api_key")),
            "is_local_only": bool(provider_summary.get("is_local_only")),
            "paid_providers_allowed": self.paid_providers_allowed,
            "storage_dir": str(self.storage_dir),
            "db_path": str(self.db_path),
            "budget": {
                "max_duration_seconds": self.budget.max_duration_seconds,
                "max_requests": self.budget.max_requests,
                "max_tokens": self.budget.max_tokens,
                "max_candidates": self.budget.max_candidates,
                "allow_paid_providers": self.budget.allow_paid_providers,
            },
        }


def _parse_int(raw: str, variable: str) -> int:
    """Parse a required integer override with an actionable error message."""
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigurationError(
            f"{variable} must be an integer; got {raw!r}.",
            code="INVALID_BUDGET_OVERRIDE",
        ) from exc


__all__ = ["ConfigurationError", "ReexistSettings"]
