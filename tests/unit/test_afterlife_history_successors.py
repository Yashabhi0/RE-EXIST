"""Unit tests for AFTERLIFE fork and successor classification."""

import pytest

from reexist.afterlife.history import ForkClassification, analyze_forks_and_successors
from reexist.intelligence.github import GitHubFork, GitHubRepository


@pytest.mark.unit
def test_analyze_forks_distinguishes_unmodified_maintained_and_explicit_successor() -> None:
    """A fork's existence alone does not imply a maintained successor."""
    repo = GitHubRepository.model_validate(
        {
            "id": 1,
            "name": "tool",
            "full_name": "org/tool",
            "owner": {"login": "org"},
            "html_url": "https://github.com/org/tool",
            "default_branch": "main",
            "created_at": "2020-01-01T00:00:00Z",
            "updated_at": "2023-01-01T00:00:00Z",
            "pushed_at": "2023-01-01T00:00:00Z",
        }
    )
    old_fork = GitHubFork.model_validate(
        {
            "id": 2,
            "full_name": "user1/tool",
            "owner": {"login": "user1"},
            "html_url": "https://github.com/user1/tool",
            "created_at": "2022-01-01T00:00:00Z",
            "updated_at": "2022-06-01T00:00:00Z",
            "pushed_at": "2022-06-01T00:00:00Z",
            "default_branch": "main",
        }
    )
    active_fork = GitHubFork.model_validate(
        {
            "id": 3,
            "full_name": "user2/tool",
            "owner": {"login": "user2"},
            "html_url": "https://github.com/user2/tool",
            "created_at": "2023-06-01T00:00:00Z",
            "updated_at": "2025-01-01T00:00:00Z",
            "pushed_at": "2025-01-01T00:00:00Z",
            "default_branch": "main",
        }
    )

    analysis = analyze_forks_and_successors(
        repo,
        repository_name="org/tool",
        forks=[old_fork, active_fork],
        explicit_successor="org/tool-next",
    )
    # The newer fork is a verification candidate, not confirmed maintenance.
    assert analysis.has_maintained_fork is False
    assert all(item.maintenance_status == "unknown" for item in analysis.candidates)
    by_name = {c.full_name: c.classification for c in analysis.candidates}
    assert by_name["org/tool-next"] == ForkClassification.EXPLICIT_SUCCESSOR
    assert by_name["user1/tool"] == ForkClassification.UNMODIFIED_FORK
    assert by_name["user2/tool"] == ForkClassification.POTENTIALLY_MAINTAINED_FORK
