"""Unit tests for AFTERLIFE historical timeline construction."""

from datetime import UTC, datetime

import pytest

from reexist.afterlife.history import TimelineEventKind, build_repository_timeline
from reexist.intelligence.github import GitHubCommit, GitHubRelease, GitHubRepository


@pytest.mark.unit
def test_build_repository_timeline_orders_events_and_preserves_provenance() -> None:
    """Timeline sorts events chronologically and preserves source URLs and resource IDs."""
    repo = GitHubRepository.model_validate(
        {
            "id": 1,
            "name": "tool",
            "full_name": "org/tool",
            "owner": {"login": "org"},
            "html_url": "https://github.com/org/tool",
            "default_branch": "main",
            "created_at": "2020-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:00:00Z",
        }
    )
    release = GitHubRelease.model_validate(
        {
            "id": 10,
            "tag_name": "v1.0.0",
            "name": "First Release",
            "created_at": "2021-06-01T00:00:00Z",
            "published_at": "2021-06-02T00:00:00Z",
            "html_url": "https://github.com/org/tool/releases/tag/v1.0.0",
        }
    )
    commit = GitHubCommit(
        sha="abcdef1234567",
        message="feat: core parser",
        authored_at=datetime(2020, 3, 1, tzinfo=UTC),
    )

    timeline = build_repository_timeline(
        repo,
        repository_name="org/tool",
        investigation_id="inv-hist-01",
        commits=[commit],
        releases=[release],
    )

    assert [ev.kind for ev in timeline.events] == [
        TimelineEventKind.CREATED,
        TimelineEventKind.COMMIT,
        TimelineEventKind.RELEASE,
    ]
    assert timeline.earliest_event_at == repo.created_at
    assert timeline.latest_event_at == release.published_at
    assert len(timeline.evidence_records) == 3
    assert timeline.evidence_records[-1].source_url == release.html_url
    assert timeline.evidence_records[-1].published_at == release.published_at
