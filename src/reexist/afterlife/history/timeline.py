"""Repository historical timeline construction for AFTERLIFE."""

from __future__ import annotations

from enum import StrEnum

from pydantic import AnyHttpUrl, AwareDatetime, Field

from reexist.intelligence.github import (
    GitHubCommit,
    GitHubIssue,
    GitHubPullRequest,
    GitHubRelease,
    GitHubRepository,
    commit_to_evidence,
    issue_to_evidence,
    repository_to_evidence,
)
from reexist.models import EvidenceRecord, EvidenceReliability, ReexistBaseModel, SourceType
from reexist.models.evidence import matches_github_pr


class TimelineEventKind(StrEnum):
    """Categories of bounded historical events in a repository's lifecycle."""

    CREATED = "created"
    COMMIT = "commit"
    RELEASE = "release"
    ISSUE_OPENED = "issue_opened"
    ISSUE_CLOSED = "issue_closed"
    PR_MERGED = "pr_merged"


class TimelineEvent(ReexistBaseModel):
    """A single timestamped, source-traceable historical event."""

    timestamp: AwareDatetime
    kind: TimelineEventKind
    title: str = Field(min_length=1, max_length=300)
    resource_id: str = Field(min_length=1, max_length=128)
    source_url: AnyHttpUrl
    actor: str | None = Field(default=None)


class RepositoryTimeline(ReexistBaseModel):
    """Chronologically ordered, bounded timeline of a repository's history."""

    repository: str = Field(min_length=3)
    events: list[TimelineEvent] = Field(default_factory=list)
    earliest_event_at: AwareDatetime | None = Field(default=None)
    latest_event_at: AwareDatetime | None = Field(default=None)
    evidence_records: list[EvidenceRecord] = Field(default_factory=list)


def build_repository_timeline(
    repo: GitHubRepository | None,
    *,
    repository_name: str,
    investigation_id: str,
    commits: list[GitHubCommit] | None = None,
    releases: list[GitHubRelease] | None = None,
    issues: list[GitHubIssue] | None = None,
    pull_requests: list[GitHubPullRequest] | None = None,
    max_events: int = 50,
) -> RepositoryTimeline:
    """Construct a bounded, chronological timeline preserving timestamps and source URLs."""
    events: list[TimelineEvent] = []
    evidence: list[EvidenceRecord] = []
    target_name = repo.full_name if repo is not None else repository_name

    if repo is not None:
        events.append(
            TimelineEvent(
                timestamp=repo.created_at,
                kind=TimelineEventKind.CREATED,
                title=f"Repository {repo.full_name} created",
                resource_id=str(repo.id),
                source_url=repo.html_url,
                actor=repo.owner,
            )
        )
        evidence.append(repository_to_evidence(repo, investigation_id=investigation_id))

    for commit in (commits or [])[:15]:
        ts = commit.authored_at or commit.committed_at
        if ts is None:
            continue
        first_line = (commit.message.splitlines()[0] if commit.message else "Commit")[:200]
        url = commit.html_url or AnyHttpUrl(f"https://github.com/{target_name}/commit/{commit.sha}")
        events.append(
            TimelineEvent(
                timestamp=ts,
                kind=TimelineEventKind.COMMIT,
                title=first_line,
                resource_id=commit.sha,
                source_url=url,
                actor=commit.author_login or commit.author_name,
            )
        )
        evidence.append(
            commit_to_evidence(
                commit,
                repository=target_name,
                ref=repo.default_branch if repo else None,
                investigation_id=investigation_id,
            )
        )

    for rel in (releases or [])[:10]:
        published = rel.confirmed_publication
        ts = published or rel.created_at
        label = "Release" if published else "Draft" if rel.draft else "Publication unverified"
        title = f"{label} {rel.tag_name}" + (f": {rel.name}" if rel.name else "")
        date_kind = "published" if published else "created"
        evidence.append(
            EvidenceRecord(
                evidence_id=f"gh-release-{rel.id}",
                investigation_id=investigation_id,
                source_type=SourceType.GITHUB_REPO,
                source_url=rel.html_url,
                published_at=published,
                claim=f"{title[:300]} ({date_kind} {ts.date().isoformat()})",
                extract=f"{title[:300]} | {date_kind}={ts.isoformat()}",
                reliability=EvidenceReliability.HIGH,
            )
        )
        events.append(
            TimelineEvent(
                timestamp=ts,
                kind=TimelineEventKind.RELEASE,
                title=title[:300],
                resource_id=rel.tag_name[:128],
                source_url=rel.html_url,
                actor=rel.author.login if rel.author else None,
            )
        )

    for issue in (issues or [])[:10]:
        events.append(
            TimelineEvent(
                timestamp=issue.created_at,
                kind=TimelineEventKind.ISSUE_OPENED,
                title=f"Issue #{issue.number}: {issue.title[:200]}",
                resource_id=f"#{issue.number}",
                source_url=issue.html_url,
                actor=issue.user.login if issue.user else None,
            )
        )
        if issue.closed_at is not None:
            events.append(
                TimelineEvent(
                    timestamp=issue.closed_at,
                    kind=TimelineEventKind.ISSUE_CLOSED,
                    title=f"Issue #{issue.number} closed",
                    resource_id=f"#{issue.number}",
                    source_url=issue.html_url,
                    actor=None,
                )
            )
        evidence.append(
            issue_to_evidence(
                issue,
                repository=target_name,
                investigation_id=investigation_id,
            )
        )

    for pr in (pull_requests or [])[:10]:
        if (
            pr.merged_at is not None
            and pr.html_url
            and matches_github_pr(pr.html_url, target_name, pr.number)
        ):
            events.append(
                TimelineEvent(
                    timestamp=pr.merged_at,
                    kind=TimelineEventKind.PR_MERGED,
                    title=f"PR #{pr.number} merged: {pr.title[:200]}",
                    resource_id=f"PR#{pr.number}",
                    source_url=pr.html_url,
                    actor=pr.user.login if pr.user else None,
                )
            )

    events.sort(key=lambda ev: ev.timestamp)
    bounded = events[:max_events]
    return RepositoryTimeline(
        repository=target_name,
        events=bounded,
        earliest_event_at=bounded[0].timestamp if bounded else None,
        latest_event_at=bounded[-1].timestamp if bounded else None,
        evidence_records=evidence,
    )
