"""Bounded GitHub search coverage planning for AFTERLIFE discovery.

GitHub's repository search API exposes at most 1,000 results for a single query.
When a broad query exceeds that cap, dividing the requested activity window into
a small number of justified date partitions can improve candidate coverage
without attempting to bypass the provider restriction.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, timedelta

from reexist.afterlife.discovery.models import SearchStrategyKind

_PUSHED_QUALIFIER_RE = re.compile(r"\s*\bpushed:\S+", re.IGNORECASE)

# Strategies whose results benefit from activity-date partitioning when the
# provider reports more than its 1,000-result search cap.
_PARTITIONABLE_KINDS = frozenset(
    {
        SearchStrategyKind.DOMAIN_KEYWORDS,
        SearchStrategyKind.TOPIC_TAGGED,
        SearchStrategyKind.ARCHIVED_REPOSITORIES,
        SearchStrategyKind.MATURE_LOW_ACTIVITY,
        SearchStrategyKind.HISTORICALLY_ADOPTED,
        SearchStrategyKind.DORMANT_DOMAIN,
        SearchStrategyKind.ACTIVE_REFERENCE,
    }
)

MAX_DATE_PARTITIONS = 4
MAX_COVERAGE_YEARS = 8


@dataclass(frozen=True)
class DateWindow:
    """Inclusive activity-date window used as a search partition."""

    start: date
    end: date

    def query_suffix(self) -> str:
        """Return the GitHub search qualifier for this window."""
        return f"pushed:{self.start.isoformat()}..{self.end.isoformat()}"


def is_partitionable(kind: SearchStrategyKind) -> bool:
    """Return whether a strategy kind supports bounded date partitioning."""
    return kind in _PARTITIONABLE_KINDS


def strip_pushed_qualifier(query: str) -> str:
    """Remove an existing pushed-date qualifier from a search query."""
    return _PUSHED_QUALIFIER_RE.sub("", query).strip()


def partition_query(query: str, window: DateWindow) -> str:
    """Replace any pushed-date qualifier with the supplied bounded window."""
    base = strip_pushed_qualifier(query)
    return f"{base} {window.query_suffix()}".strip()


def plan_date_windows(
    *,
    start: date,
    end: date,
    max_windows: int = MAX_DATE_PARTITIONS,
) -> list[DateWindow]:
    """Split an inclusive date range into at most ``max_windows`` windows.

    The windows are contiguous, non-overlapping and cover the full range. A
    range shorter than the requested number of days produces one window.
    """
    if start > end or max_windows < 1:
        return []
    total_days = (end - start).days + 1
    window_count = min(max_windows, total_days)
    chunk_days = math.ceil(total_days / window_count)
    windows: list[DateWindow] = []
    cursor = start
    while cursor <= end:
        window_end = min(end, cursor + timedelta(days=chunk_days - 1))
        windows.append(DateWindow(start=cursor, end=window_end))
        cursor = window_end + timedelta(days=1)
    return windows


def default_coverage_window(*, reference_date: date) -> DateWindow:
    """Return the conservative default activity window for coverage checks."""
    start = date(max(2008, reference_date.year - MAX_COVERAGE_YEARS), 1, 1)
    return DateWindow(start=start, end=reference_date)
