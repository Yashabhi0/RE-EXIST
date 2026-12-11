"""Local configuration and developer profile management.

Loads environment settings, API credentials (when configured), and
optional developer constraints without requiring paid services.

Owner: Shared.
Status: Environment settings implemented (B11.05): provider selection
with paid-provider opt-in gating, budget defaults, storage paths, and
credential-free redacted summaries.
"""

from reexist.config.settings import ConfigurationError, ReexistSettings

__all__ = ["ConfigurationError", "ReexistSettings"]
