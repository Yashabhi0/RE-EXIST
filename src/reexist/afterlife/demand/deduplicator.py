"""Deterministic deduplication and quality normalization for demand observations."""

from __future__ import annotations

import re
from datetime import datetime

from reexist.afterlife.demand.models import DemandObservation, DemandSignalKind
from reexist.models import EvidenceReliability, utc_now

_WS_RE = re.compile(r"\s+")


def _normalize_summary(summary: str) -> str:
    return _WS_RE.sub(" ", summary.strip().lower())


def deduplicate_demand_observations(
    observations: list[DemandObservation],
    *,
    reference_time: datetime | None = None,
    stale_days: int = 730,
) -> list[DemandObservation]:
    """Deduplicate observations by URL/content and track author independence and age."""
    now = reference_time or utc_now()
    seen_urls: set[str] = set()
    seen_content: set[tuple[DemandSignalKind, str]] = set()
    seen_authors_by_kind: set[tuple[DemandSignalKind, str]] = set()
    deduped: list[DemandObservation] = []

    for obs in observations:
        url_key = str(obs.source_url).rstrip("/").lower()
        content_key = (obs.kind, _normalize_summary(obs.summary))
        if url_key in seen_urls or content_key in seen_content:
            continue

        seen_urls.add(url_key)
        seen_content.add(content_key)

        is_independent = obs.is_independent
        # Historical reports must not consume a current author's independent slot.
        if obs.author_login and not obs.historical_only:
            author_key = (obs.kind, obs.author_login.strip().lower())
            if author_key in seen_authors_by_kind:
                is_independent = False
            else:
                seen_authors_by_kind.add(author_key)

        reliability = obs.reliability
        age_days = max(0, (now - obs.observed_at).days)
        if age_days > stale_days and reliability in {
            EvidenceReliability.HIGH,
            EvidenceReliability.MODERATE,
        }:
            reliability = EvidenceReliability.LOW

        deduped.append(
            obs.model_copy(
                update={
                    "is_independent": is_independent,
                    "reliability": reliability,
                }
            )
        )

    return deduped
