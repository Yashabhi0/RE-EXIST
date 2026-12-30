"""Evidence provenance and partial-result integration for GitHub intelligence.

Maps GitHub API responses and transport errors onto the shared provisional
`reexist.models` contracts without modifying those contracts.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from hashlib import sha256
from typing import TYPE_CHECKING

from pydantic import AnyUrl, AwareDatetime, Field, ValidationError

from reexist.intelligence.github.errors import (
    GitHubAuthenticationError,
    GitHubBudgetExhaustedError,
    GitHubClientError,
    GitHubNetworkError,
    GitHubNotFoundError,
    GitHubPermissionError,
    GitHubQueryError,
    GitHubRateLimitError,
    GitHubRedirectError,
    GitHubResponseError,
    GitHubTimeoutError,
)
from reexist.intelligence.github.models import (
    GitHubCommit,
    GitHubFileContent,
    GitHubIssue,
    GitHubLicenseInfo,
    GitHubPullRequest,
    GitHubRelease,
    GitHubRepository,
    GitHubTree,
)
from reexist.models import (
    ClaimEpistemicStatus,
    ErrorSeverity,
    EvidenceRecord,
    EvidenceReliability,
    InvestigationError,
    PartialResultInfo,
    ReexistBaseModel,
    SourceMetadata,
    SourceType,
    utc_now,
)
from reexist.models.evidence import matches_github_pr

if TYPE_CHECKING:
    from reexist.intelligence.github.client import GitHubClient


class GitHubProvenanceMetadata(ReexistBaseModel):
    """Source provenance metadata attached to a GitHub intelligence snapshot."""

    repository: str = Field(min_length=3)
    ref: str | None = Field(default=None)
    retrieved_at: AwareDatetime = Field(default_factory=utc_now)
    is_complete: bool = Field(default=True)
    provider_limitations: list[str] = Field(default_factory=list)


class GitHubRepositorySnapshot(ReexistBaseModel):
    """Bounded, provenance-aware collection of GitHub repository data."""

    provenance: GitHubProvenanceMetadata
    repository: GitHubRepository | None = Field(default=None)
    commits: list[GitHubCommit] = Field(default_factory=list)
    releases: list[GitHubRelease] = Field(default_factory=list)
    issues: list[GitHubIssue] = Field(default_factory=list)
    tree: GitHubTree | None = Field(default=None)
    readme: GitHubFileContent | None = Field(default=None)
    license_info: GitHubLicenseInfo | None = Field(default=None)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    errors: list[InvestigationError] = Field(default_factory=list)
    partial_info: PartialResultInfo = Field(default_factory=PartialResultInfo)


def to_investigation_error(exc: Exception, *, component: str) -> InvestigationError:
    """Map a GitHub client or validation exception to a shared InvestigationError."""
    if isinstance(exc, GitHubAuthenticationError):
        return InvestigationError(
            code=exc.code,
            message="GitHub authentication failed.",
            component=component,
            severity=ErrorSeverity.FATAL,
            retryable=False,
        )
    if isinstance(exc, GitHubPermissionError):
        return InvestigationError(
            code=exc.code,
            message="GitHub permission denied for requested resource.",
            component=component,
            severity=ErrorSeverity.RECOVERABLE,
            retryable=False,
        )
    if isinstance(exc, GitHubNotFoundError):
        return InvestigationError(
            code=exc.code,
            message="GitHub resource not found or inaccessible.",
            component=component,
            severity=ErrorSeverity.RECOVERABLE,
            retryable=False,
        )
    if isinstance(exc, GitHubRateLimitError):
        details: dict[str, str] = {"secondary": str(exc.is_secondary).lower()}
        if exc.retry_after_seconds is not None:
            details["retry_after_seconds"] = str(exc.retry_after_seconds)
        return InvestigationError(
            code=exc.code,
            message="GitHub rate limit exhausted.",
            component=component,
            severity=ErrorSeverity.RECOVERABLE,
            retryable=True,
            details=details,
        )
    if isinstance(exc, GitHubBudgetExhaustedError):
        return InvestigationError(
            code=exc.code,
            message=str(exc),
            component=component,
            severity=ErrorSeverity.RECOVERABLE,
            retryable=False,
            details={"budget": str(exc.budget)},
        )
    if isinstance(exc, (GitHubQueryError, ValueError)):
        return InvestigationError(
            code="GITHUB_INVALID_QUERY",
            message=str(exc),
            component=component,
            severity=ErrorSeverity.RECOVERABLE,
            retryable=False,
        )
    if isinstance(exc, GitHubTimeoutError):
        return InvestigationError(
            code=exc.code,
            message="GitHub request timed out.",
            component=component,
            severity=ErrorSeverity.RECOVERABLE,
            retryable=True,
        )
    if isinstance(exc, GitHubNetworkError):
        return InvestigationError(
            code=exc.code,
            message=str(exc),
            component=component,
            severity=ErrorSeverity.RECOVERABLE,
            retryable=True,
        )
    if isinstance(exc, (GitHubResponseError, GitHubRedirectError, ValidationError)):
        return InvestigationError(
            code="GITHUB_INVALID_RESPONSE",
            message=str(exc),
            component=component,
            severity=(getattr(exc, "retryable", False) and ErrorSeverity.RECOVERABLE)
            or ErrorSeverity.RECOVERABLE,
            retryable=bool(getattr(exc, "retryable", False)),
        )
    if isinstance(exc, NotImplementedError):
        return InvestigationError(
            code="GITHUB_UNSUPPORTED_OPERATION",
            message=str(exc) or "Unsupported GitHub operation.",
            component=component,
            severity=ErrorSeverity.RECOVERABLE,
            retryable=False,
        )
    return InvestigationError(
        code="GITHUB_UNKNOWN_ERROR",
        message=f"Unexpected error: {type(exc).__name__}",
        component=component,
        severity=ErrorSeverity.RECOVERABLE,
        retryable=False,
    )


def repository_to_evidence(
    repo: GitHubRepository,
    *,
    investigation_id: str,
    retrieved_at: datetime | None = None,
) -> EvidenceRecord:
    """Create a traceable EvidenceRecord from GitHubRepository metadata."""
    ts = retrieved_at or utc_now()
    pushed = repo.pushed_at.isoformat() if repo.pushed_at else "unknown"
    lic = repo.license.spdx_id if repo.license and repo.license.spdx_id else "unknown"
    return EvidenceRecord(
        evidence_id=f"gh-repo-{repo.id}",
        investigation_id=investigation_id,
        source_url=AnyUrl(str(repo.html_url)),
        source_type=SourceType.GITHUB_REPO,
        retrieved_at=ts,
        published_at=repo.created_at,
        claim=f"Repository {repo.full_name} metadata retrieved (archived={repo.archived}).",
        extract=(
            f"default_branch={repo.default_branch}, language={repo.language}, "
            f"stars={repo.stargazers_count}, forks={repo.forks_count}, "
            f"pushed_at={pushed}, license={lic}"
        ),
        epistemic_status=ClaimEpistemicStatus.VERIFIED_OBSERVATION,
        reliability=EvidenceReliability.HIGH,
        notes=f"repository={repo.full_name}; resource_id={repo.id}; ref={repo.default_branch}",
    )


def issue_to_evidence(
    issue: GitHubIssue | GitHubPullRequest,
    *,
    repository: str,
    investigation_id: str,
    retrieved_at: datetime | None = None,
) -> EvidenceRecord:
    """Create a traceable EvidenceRecord from a GitHub issue or pull request."""
    ts = retrieved_at or utc_now()
    if isinstance(issue, GitHubPullRequest):
        if not issue.html_url or not matches_github_pr(issue.html_url, repository, issue.number):
            raise ValueError("Unverified GitHub pull request attribution.")
        source_type = SourceType.GITHUB_PR
        evidence_id = f"gh-pr-{issue.id}"
        label = "PR"
        state = "merged" if issue.merged_at else issue.state
    else:
        source_type = SourceType.GITHUB_PR if issue.is_pull_request else SourceType.GITHUB_ISSUE
        evidence_id = f"gh-issue-{issue.id}"
        label = "Issue"
        state = issue.state
    url = AnyUrl(str(issue.html_url))
    return EvidenceRecord(
        evidence_id=evidence_id,
        investigation_id=investigation_id,
        source_url=url,
        source_type=source_type,
        metadata=SourceMetadata(
            source_type=source_type,
            source_url=url,
            platform_item_id=str(issue.id),
            community_or_repo=repository,
            author_handle=issue.user.login if issue.user else None,
            author_is_bot=issue.user.is_bot if issue.user else False,
            published_at=issue.created_at,
            retrieved_at=ts,
        ),
        retrieved_at=ts,
        published_at=issue.created_at,
        claim=f"{label} #{issue.number} ({state}): {issue.title}",
        extract=(issue.body or issue.title)[:500],
        epistemic_status=ClaimEpistemicStatus.VERIFIED_OBSERVATION,
        reliability=EvidenceReliability.MODERATE,
        notes=(
            f"repository={repository}; resource_id=#{issue.number}; "
            f"updated_at={issue.updated_at.isoformat()}"
        ),
    )


def commit_to_evidence(
    commit: GitHubCommit,
    *,
    repository: str,
    ref: str | None,
    investigation_id: str,
    retrieved_at: datetime | None = None,
) -> EvidenceRecord:
    """Create a traceable EvidenceRecord from a GitHub commit."""
    ts = retrieved_at or utc_now()
    url = (
        str(commit.html_url)
        if commit.html_url
        else f"https://github.com/{repository}/commit/{commit.sha}"
    )
    first_line = commit.message.splitlines()[0] if commit.message else "(no commit message)"
    return EvidenceRecord(
        evidence_id=f"gh-commit-{sha256(f'{repository}:{commit.sha}:{ref}'.encode()).hexdigest()}",
        investigation_id=investigation_id,
        source_url=AnyUrl(url),
        source_type=SourceType.GITHUB_REPO,
        retrieved_at=ts,
        published_at=commit.authored_at,
        claim=f"Commit {commit.sha[:7]}: {first_line}",
        extract=commit.message[:500] if commit.message else first_line,
        epistemic_status=ClaimEpistemicStatus.VERIFIED_OBSERVATION,
        reliability=EvidenceReliability.HIGH,
        notes=f"repository={repository}; resource_id={commit.sha}; ref={ref or 'default'}",
    )


async def collect_repository_snapshot(
    client: GitHubClient,
    full_name: str,
    *,
    investigation_id: str,
    ref: str | None = None,
    commit_limit: int = 10,
    issue_limit: int = 10,
    release_limit: int = 5,
) -> GitHubRepositorySnapshot:
    """Collect a bounded repository snapshot while preserving partial results on errors."""
    retrieved_at = utc_now()
    completed_stages: list[str] = []
    incomplete_stages: list[str] = []
    errors: list[InvestigationError] = []
    unknowns: list[str] = []
    limitations: list[str] = []
    evidence: list[EvidenceRecord] = []

    repo: GitHubRepository | None = None
    commits: list[GitHubCommit] = []
    releases: list[GitHubRelease] = []
    issues: list[GitHubIssue] = []
    tree: GitHubTree | None = None
    readme: GitHubFileContent | None = None
    license_info: GitHubLicenseInfo | None = None

    try:
        repo = await client.get_repository(full_name)
        completed_stages.append("repository_metadata")
        evidence.append(
            repository_to_evidence(
                repo, investigation_id=investigation_id, retrieved_at=retrieved_at
            )
        )
    except asyncio.CancelledError:
        raise
    except (GitHubClientError, ValidationError, ValueError) as exc:
        incomplete_stages.append("repository_metadata")
        errors.append(to_investigation_error(exc, component="intelligence.github.repository"))
        unknowns.append(f"Repository metadata for {full_name} could not be retrieved.")

    effective_ref = ref or (repo.default_branch if repo is not None else "HEAD")

    try:
        commits = await client.list_commits(
            full_name,
            sha=effective_ref if ref or repo is not None else None,
            max_pages=1,
            max_items=commit_limit,
        )
        completed_stages.append("commit_history")
        for commit in commits[:3]:
            evidence.append(
                commit_to_evidence(
                    commit,
                    repository=full_name,
                    ref=effective_ref,
                    investigation_id=investigation_id,
                    retrieved_at=retrieved_at,
                )
            )
    except asyncio.CancelledError:
        raise
    except (GitHubClientError, ValidationError, ValueError) as exc:
        incomplete_stages.append("commit_history")
        errors.append(to_investigation_error(exc, component="intelligence.github.commits"))
        unknowns.append("Recent commit history could not be retrieved.")

    try:
        releases = await client.list_releases(full_name, max_pages=1, max_items=release_limit)
        completed_stages.append("releases")
    except asyncio.CancelledError:
        raise
    except (GitHubClientError, ValidationError, ValueError) as exc:
        incomplete_stages.append("releases")
        errors.append(to_investigation_error(exc, component="intelligence.github.releases"))
        unknowns.append("Release history could not be retrieved.")

    try:
        issues = await client.list_issues(full_name, max_pages=1, max_items=issue_limit)
        completed_stages.append("issues")
        for issue in issues[:3]:
            evidence.append(
                issue_to_evidence(
                    issue,
                    repository=full_name,
                    investigation_id=investigation_id,
                    retrieved_at=retrieved_at,
                )
            )
    except asyncio.CancelledError:
        raise
    except (GitHubClientError, ValidationError, ValueError) as exc:
        incomplete_stages.append("issues")
        errors.append(to_investigation_error(exc, component="intelligence.github.issues"))
        unknowns.append("Repository issues could not be retrieved.")

    try:
        tree = await client.get_repository_tree(full_name, ref=effective_ref)
        completed_stages.append("repository_tree")
        if tree.truncated:
            limitations.append("GitHub git tree response was truncated.")
        elif tree.truncated is None:
            limitations.append("GitHub git tree completeness was not reported.")
    except asyncio.CancelledError:
        raise
    except (GitHubClientError, ValidationError, ValueError) as exc:
        incomplete_stages.append("repository_tree")
        errors.append(to_investigation_error(exc, component="intelligence.github.tree"))
        unknowns.append("Repository file tree could not be retrieved.")

    try:
        readme = await client.get_readme(full_name, ref=effective_ref if repo else None)
        completed_stages.append("readme")
    except asyncio.CancelledError:
        raise
    except (GitHubClientError, ValidationError, ValueError) as exc:
        incomplete_stages.append("readme")
        errors.append(to_investigation_error(exc, component="intelligence.github.readme"))
        unknowns.append("README could not be retrieved.")

    try:
        license_info = await client.get_license(full_name)
        completed_stages.append("license")
    except asyncio.CancelledError:
        raise
    except (GitHubClientError, ValidationError, ValueError) as exc:
        incomplete_stages.append("license")
        errors.append(to_investigation_error(exc, component="intelligence.github.license"))
        unknowns.append("License status could not be verified.")

    is_partial = bool(incomplete_stages)
    budget_exhausted = any(err.code == "GITHUB_BUDGET_EXHAUSTED" for err in errors)
    return GitHubRepositorySnapshot(
        provenance=GitHubProvenanceMetadata(
            repository=full_name,
            ref=effective_ref,
            retrieved_at=retrieved_at,
            is_complete=not is_partial,
            provider_limitations=limitations,
        ),
        repository=repo,
        commits=commits,
        releases=releases,
        issues=issues,
        tree=tree,
        readme=readme,
        license_info=license_info,
        evidence=evidence,
        unknowns=unknowns,
        errors=errors,
        partial_info=PartialResultInfo(
            is_partial=is_partial,
            completed_stages=completed_stages,
            incomplete_stages=incomplete_stages,
            reason="One or more GitHub intelligence stages failed or were bounded."
            if is_partial
            else None,
            budget_exhausted=budget_exhausted,
        ),
    )
