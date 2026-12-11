"""Unit tests for bounded GitHub search coverage planning."""

import itertools
from datetime import date

import pytest

from reexist.afterlife.discovery import (
    SearchStrategyKind,
    is_partitionable,
    partition_query,
    plan_date_windows,
    strip_pushed_qualifier,
)
from reexist.afterlife.discovery.coverage import DateWindow


@pytest.mark.unit
def test_plan_date_windows_is_contiguous_and_bounded() -> None:
    """Date partitions cover the full range without overlap beyond the limit."""
    windows = plan_date_windows(start=date(2018, 1, 1), end=date(2026, 1, 1), max_windows=4)
    assert len(windows) == 4
    assert windows[0].start == date(2018, 1, 1)
    assert windows[-1].end == date(2026, 1, 1)
    for previous, current in itertools.pairwise(windows):
        assert (current.start - previous.end).days == 1


@pytest.mark.unit
def test_plan_date_windows_handles_empty_and_tiny_ranges() -> None:
    """An inverted range yields no windows and a one-day range yields one window."""
    assert plan_date_windows(start=date(2026, 1, 2), end=date(2026, 1, 1)) == []
    assert plan_date_windows(start=date(2026, 1, 1), end=date(2026, 1, 1)) == [
        DateWindow(start=date(2026, 1, 1), end=date(2026, 1, 1))
    ]


@pytest.mark.unit
def test_partition_query_replaces_existing_pushed_qualifier() -> None:
    """Partitioning removes any prior pushed qualifier before adding the window."""
    query = "cli devtools language:Python pushed:<2025-01-01 fork:false"
    stripped = strip_pushed_qualifier(query)
    assert "pushed:" not in stripped
    partitioned = partition_query(query, DateWindow(date(2018, 1, 1), date(2020, 12, 31)))
    assert "pushed:2018-01-01..2020-12-31" in partitioned
    assert partitioned.count("pushed:") == 1
    assert "language:Python" in partitioned


@pytest.mark.unit
def test_partitionable_strategy_kinds_only() -> None:
    """Only bounded search strategies are eligible for date partitioning."""
    assert is_partitionable(SearchStrategyKind.DOMAIN_KEYWORDS)
    assert is_partitionable(SearchStrategyKind.ARCHIVED_REPOSITORIES)
    assert not is_partitionable(SearchStrategyKind.EXPLICIT_REPOSITORY)
