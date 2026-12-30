"""Deterministic evaluation suite for AFTERLIFE dormancy classification scenarios."""

from datetime import UTC, datetime, timedelta

import pytest

from reexist.afterlife.dormancy import (
    DormancyThresholds,
    MaintenanceSignals,
    classify_dormancy,
    extract_maintenance_signals,
)
from reexist.intelligence.github import GitHubCommit, GitHubIssue, GitHubRelease, GitHubRepository
from reexist.models import ConfidenceLevel, MaintenanceStatus


def _base_repo(
    full_name: str,
    *,
    archived: bool = False,
    pushed_days_ago: int = 10,
    updated_days_ago: int = 10,
    open_issues_count: int = 2,
    description: str | None = None,
    now: datetime,
) -> GitHubRepository:
    owner, name = full_name.split("/")
    return GitHubRepository.model_validate(
        {
            "id": 1,
            "name": name,
            "full_name": full_name,
            "owner": {"login": owner},
            "description": description,
            "html_url": f"https://github.com/{full_name}",
            "default_branch": "main",
            "created_at": (now - timedelta(days=1500)).isoformat(),
            "updated_at": (now - timedelta(days=updated_days_ago)).isoformat(),
            "pushed_at": (now - timedelta(days=pushed_days_ago)).isoformat(),
            "open_issues_count": open_issues_count,
            "archived": archived,
        }
    )


@pytest.mark.evaluation
def test_false_abandonment_prevented_when_maintainer_answers_issues() -> None:
    """Old commit history with active maintainer issue support is LOW_ACTIVITY, not dormant."""
    now = datetime(2026, 12, 10, tzinfo=UTC)
    repo = _base_repo("org/stable-supported", pushed_days_ago=600, now=now)
    old_commit = GitHubCommit(
        sha="1111111",
        message="release 1.0",
        author_login="org",
        authored_at=now - timedelta(days=600),
    )
    maintainer_issue = GitHubIssue(
        id=1,
        number=5,
        title="Release notes",
        state="open",
        html_url="https://github.com/org/stable-supported/issues/5",
        user={"id": 1, "login": "org"},
        created_at=now - timedelta(days=20),
        updated_at=now - timedelta(days=10),
    )
    signals = extract_maintenance_signals(
        repo,
        repository_name="org/stable-supported",
        commits=[old_commit],
        releases=[],
        issues=[maintainer_issue],
        pull_requests=[],
        readme_text="Utility library.",
        observed_at=now,
    )
    assessment = classify_dormancy(signals)
    assert assessment.status == MaintenanceStatus.LOW_ACTIVITY
    assert assessment.contradictions


@pytest.mark.evaluation
def test_false_activity_detected_on_bot_only_commits_and_metadata_updates() -> None:
    """Recent updated_at and bot commits do not make an unmaintained repo ACTIVE."""
    now = datetime(2026, 12, 10, tzinfo=UTC)
    repo = _base_repo(
        "org/bot-active",
        pushed_days_ago=5,
        updated_days_ago=1,
        open_issues_count=20,
        now=now,
    )
    bot_commit = GitHubCommit(
        sha="2222222",
        message="chore(deps): bump foo",
        author_login="dependabot[bot]",
        authored_at=now - timedelta(days=5),
    )
    signals = extract_maintenance_signals(
        repo,
        repository_name="org/bot-active",
        commits=[bot_commit],
        releases=[],
        issues=[],
        pull_requests=[],
        readme_text="CLI tool.",
        observed_at=now,
    )
    assessment = classify_dormancy(signals)
    assert assessment.status != MaintenanceStatus.ACTIVE
    assert any("automated/bot-authored" in c for c in assessment.contradictions)


@pytest.mark.evaluation
def test_stable_complete_project_not_misclassified_as_dormant() -> None:
    """Mature multi-release library with low issue pressure is STABLE_COMPLETE."""
    now = datetime(2026, 12, 10, tzinfo=UTC)
    repo = _base_repo("org/mature-lib", pushed_days_ago=700, open_issues_count=1, now=now)
    releases = [
        GitHubRelease(
            id=i,
            tag_name=f"v1.{i}.0",
            created_at=now - timedelta(days=800 - i * 50),
            html_url=f"https://github.com/org/mature-lib/releases/tag/v1.{i}.0",
        )
        for i in range(1, 4)
    ]
    signals = extract_maintenance_signals(
        repo,
        repository_name="org/mature-lib",
        commits=[],
        releases=releases,
        issues=[],
        pull_requests=[],
        readme_text="Feature-complete parser.",
        observed_at=now,
    )
    assessment = classify_dormancy(signals)
    assert assessment.status == MaintenanceStatus.STABLE_COMPLETE


@pytest.mark.evaluation
def test_archived_with_successor_and_missing_evidence_and_boundaries() -> None:
    """Validates archived+successor, missing evidence -> UNKNOWN, and exact day boundaries."""
    now = datetime(2026, 12, 10, tzinfo=UTC)
    archived_repo = _base_repo("org/archived-lib", archived=True, pushed_days_ago=400, now=now)
    arch_signals = extract_maintenance_signals(
        archived_repo,
        repository_name="org/archived-lib",
        readme_text="Archived. Moved to https://github.com/org/new-lib.",
        observed_at=now,
    )
    arch_assessment = classify_dormancy(arch_signals)
    assert arch_assessment.status == MaintenanceStatus.ARCHIVED
    assert arch_assessment.signals.successor_reference == "https://github.com/org/new-lib"

    missing_signals = extract_maintenance_signals(
        None,
        repository_name="org/inaccessible",
        observed_at=now,
    )
    missing_assessment = classify_dormancy(missing_signals)
    assert missing_assessment.status == MaintenanceStatus.UNKNOWN
    assert missing_assessment.confidence == ConfidenceLevel.INSUFFICIENT

    thresholds = DormancyThresholds(active_commit_days=90, low_activity_commit_days=365)
    boundary_active = classify_dormancy(
        MaintenanceSignals(
            repository="org/boundary",
            days_since_last_commit=90,
            meaningful_commits_365d=1,
        ),
        thresholds=thresholds,
    )
    assert boundary_active.status == MaintenanceStatus.ACTIVE

    boundary_low = classify_dormancy(
        MaintenanceSignals(
            repository="org/boundary",
            days_since_last_commit=91,
            meaningful_commits_365d=1,
        ),
        thresholds=thresholds,
    )
    assert boundary_low.status == MaintenanceStatus.LOW_ACTIVITY


@pytest.mark.evaluation
def test_explicit_discontinuation_outweighs_activity_and_records_contradiction() -> None:
    """A discontinuation notice wins, but recent pushes remain an explicit contradiction."""
    now = datetime(2026, 12, 10, tzinfo=UTC)
    repo = _base_repo("org/discontinued", pushed_days_ago=5, now=now)
    recent_commit = GitHubCommit(
        sha="3333333",
        message="fix: final patch",
        author_login="org",
        authored_at=now - timedelta(days=5),
    )
    signals = extract_maintenance_signals(
        repo,
        repository_name="org/discontinued",
        commits=[recent_commit],
        readme_text="# Old\n\nThis project is no longer maintained. Use other-lib instead.\n",
        observed_at=now,
    )
    assessment = classify_dormancy(signals)

    assert signals.explicit_signal.value == "explicitly_discontinued"
    assert signals.explicit_evidence_quotes
    assert assessment.status == MaintenanceStatus.DISCONTINUED
    assert assessment.confidence == ConfidenceLevel.HIGH
    assert any("Explicit discontinuation notice conflicts" in c for c in assessment.contradictions)


@pytest.mark.evaluation
def test_metadata_only_updates_do_not_make_an_inactive_project_active() -> None:
    """updated_at churn on a project with an old last push remains potentially dormant."""
    now = datetime(2026, 12, 10, tzinfo=UTC)
    repo = _base_repo(
        "org/metadata-only",
        pushed_days_ago=900,
        updated_days_ago=1,
        open_issues_count=15,
        now=now,
    )
    signals = extract_maintenance_signals(
        repo,
        repository_name="org/metadata-only",
        commits=[],
        releases=[],
        issues=[],
        pull_requests=[],
        readme_text="# Tool\n\nA command line utility.\n",
        observed_at=now,
    )
    assessment = classify_dormancy(signals)

    assert assessment.status == MaintenanceStatus.POTENTIALLY_DORMANT
    assert all(
        "abandoned" not in factor.explanation.lower() for factor in assessment.reasoning_factors
    )
    assert any("Maintainer intent is unconfirmed" in unknown for unknown in assessment.unknowns)


@pytest.mark.evaluation
def test_stable_heuristic_needs_mature_releases_and_low_issue_pressure() -> None:
    """The same old commits with high issue pressure are not labelled stable/complete."""
    now = datetime(2026, 12, 10, tzinfo=UTC)
    releases = [
        GitHubRelease(
            id=i,
            tag_name=f"v1.{i}.0",
            created_at=now - timedelta(days=900 - i * 40),
            published_at=now - timedelta(days=899 - i * 40),
            html_url=f"https://github.com/org/heuristic/releases/tag/v1.{i}.0",
        )
        for i in range(1, 4)
    ]

    low_pressure = extract_maintenance_signals(
        _base_repo("org/heuristic", pushed_days_ago=800, open_issues_count=2, now=now),
        repository_name="org/heuristic",
        commits=[],
        releases=releases,
        issues=[],
        pull_requests=[],
        readme_text="# Library\n",
        observed_at=now,
    )
    high_pressure = extract_maintenance_signals(
        _base_repo("org/heuristic", pushed_days_ago=800, open_issues_count=40, now=now),
        repository_name="org/heuristic",
        commits=[],
        releases=releases,
        issues=[],
        pull_requests=[],
        readme_text="# Library\n",
        observed_at=now,
    )

    stable = classify_dormancy(low_pressure)
    assert stable.status == MaintenanceStatus.STABLE_COMPLETE
    assert stable.confidence == ConfidenceLevel.LOW
    assert any("No explicit maintainer statement" in unknown for unknown in stable.unknowns)
    assert classify_dormancy(high_pressure).status == MaintenanceStatus.POTENTIALLY_DORMANT


@pytest.mark.evaluation
def test_active_and_dormant_matrix_distinguishes_meaningful_activity() -> None:
    """Recent meaningful commits classify ACTIVE; long silence classifies POTENTIALLY_DORMANT."""
    now = datetime(2026, 12, 10, tzinfo=UTC)
    recent_repo = _base_repo("org/recent", pushed_days_ago=10, now=now)
    recent_commit = GitHubCommit(
        sha="4444444",
        message="feat: add capability",
        author_login="org",
        authored_at=now - timedelta(days=10),
    )
    active_signals = extract_maintenance_signals(
        recent_repo,
        repository_name="org/recent",
        commits=[recent_commit],
        releases=[],
        issues=[],
        pull_requests=[],
        readme_text="# Active\n",
        observed_at=now,
    )
    assert classify_dormancy(active_signals).status == MaintenanceStatus.ACTIVE

    dormant_repo = _base_repo("org/silent", pushed_days_ago=1200, now=now)
    old_commit = GitHubCommit(
        sha="5555555",
        message="chore: release",
        author_login="org",
        authored_at=now - timedelta(days=1200),
    )
    dormant_signals = extract_maintenance_signals(
        dormant_repo,
        repository_name="org/silent",
        commits=[old_commit],
        releases=[],
        issues=[],
        pull_requests=[],
        readme_text="# Silent\n",
        observed_at=now,
    )
    dormant = classify_dormancy(dormant_signals)
    assert dormant.status == MaintenanceStatus.POTENTIALLY_DORMANT
    assert dormant.confidence == ConfidenceLevel.MODERATE
