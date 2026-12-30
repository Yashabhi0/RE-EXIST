"""Historical archaeology assessment service combining timeline, lifecycle, and forks."""

from __future__ import annotations

import asyncio

from pydantic import Field, ValidationError

from reexist.afterlife.history.lifecycle import (
    LifecycleStatementKind,
    ProjectLifecycleSummary,
    extract_project_lifecycle,
)
from reexist.afterlife.history.successors import SuccessorAnalysis, analyze_forks_and_successors
from reexist.afterlife.history.timeline import RepositoryTimeline, build_repository_timeline
from reexist.discovery.preferences import DiscoveryPreferences
from reexist.intelligence.github import (
    GitHubClient,
    GitHubClientError,
    GitHubCommit,
    GitHubFileContent,
    GitHubFork,
    GitHubIssue,
    GitHubRelease,
    GitHubRepository,
    to_investigation_error,
)
from reexist.models import (
    EvidenceRecord,
    InvestigationError,
    PartialResultInfo,
    ReexistBaseModel,
)


class HistoricalAssessment(ReexistBaseModel):
    """Structured historical archaeology assessment preserving uncertainty and partial data."""

    repository: str = Field(min_length=3)
    timeline: RepositoryTimeline
    lifecycle: ProjectLifecycleSummary
    successors: SuccessorAnalysis
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    errors: list[InvestigationError] = Field(default_factory=list)
    partial_info: PartialResultInfo = Field(default_factory=PartialResultInfo)
    source_commits: list[GitHubCommit] | None = Field(default=None, exclude=True)
    source_releases: list[GitHubRelease] | None = Field(default=None, exclude=True)
    source_issues: list[GitHubIssue] | None = Field(default=None, exclude=True)
    source_readme: GitHubFileContent | None = Field(default=None, exclude=True)


class HistoricalArchaeologyService:
    """Collects and synthesizes bounded historical archaeology via GitHubClient."""

    def __init__(self, client: GitHubClient) -> None:
        self._client = client

    async def assess(
        self,
        full_name: str,
        *,
        investigation_id: str,
        repo: GitHubRepository | None = None,
        commits: list[GitHubCommit] | None = None,
        releases: list[GitHubRelease] | None = None,
        issues: list[GitHubIssue] | None = None,
        forks: list[GitHubFork] | None = None,
        readme: GitHubFileContent | None = None,
        issue_limit: int = 10,
        preferences: DiscoveryPreferences | None = None,
        rejected: dict[str, str] | None = None,
    ) -> HistoricalAssessment:
        """Build a HistoricalAssessment, fetching missing inputs safely within budget."""
        completed_stages: list[str] = []
        incomplete_stages: list[str] = []
        errors: list[InvestigationError] = []
        unknowns: list[str] = []

        if repo is None:
            try:
                repo = await self._client.get_repository(full_name)
                completed_stages.append("repository_metadata")
            except asyncio.CancelledError:
                raise
            except (GitHubClientError, ValidationError, ValueError) as exc:
                incomplete_stages.append("repository_metadata")
                errors.append(to_investigation_error(exc, component="afterlife.history.repo"))

        if commits is None:
            try:
                commits = await self._client.list_commits(full_name, max_pages=1, max_items=15)
                completed_stages.append("commits")
            except asyncio.CancelledError:
                raise
            except (GitHubClientError, ValidationError, ValueError) as exc:
                incomplete_stages.append("commits")
                errors.append(to_investigation_error(exc, component="afterlife.history.commits"))

        if releases is None:
            try:
                releases = await self._client.list_releases(full_name, max_pages=1, max_items=10)
                completed_stages.append("releases")
            except asyncio.CancelledError:
                raise
            except (GitHubClientError, ValidationError, ValueError) as exc:
                incomplete_stages.append("releases")
                errors.append(to_investigation_error(exc, component="afterlife.history.releases"))

        historical_issues = issues
        if issues is None:
            try:
                issues = await self._client.list_issues(
                    full_name, max_pages=1, max_items=issue_limit
                )
                historical_issues = issues[:10]
                completed_stages.append("issues")
            except asyncio.CancelledError:
                raise
            except (GitHubClientError, ValidationError, ValueError) as exc:
                incomplete_stages.append("issues")
                errors.append(to_investigation_error(exc, component="afterlife.history.issues"))

        if forks is None:
            try:
                forks = await self._client.list_forks(
                    full_name, sort="stargazers", max_pages=1, max_items=10
                )
                completed_stages.append("forks")
            except asyncio.CancelledError:
                raise
            except (GitHubClientError, ValidationError, ValueError) as exc:
                incomplete_stages.append("forks")
                errors.append(to_investigation_error(exc, component="afterlife.history.forks"))

        if readme is None:
            try:
                readme = await self._client.get_readme(full_name)
                completed_stages.append("readme")
            except asyncio.CancelledError:
                raise
            except (GitHubClientError, ValidationError, ValueError) as exc:
                incomplete_stages.append("readme")
                errors.append(to_investigation_error(exc, component="afterlife.history.readme"))

        timeline = build_repository_timeline(
            repo,
            repository_name=full_name,
            investigation_id=investigation_id,
            commits=commits,
            releases=releases,
            issues=historical_issues,
        )
        lifecycle = extract_project_lifecycle(
            repo,
            repository_name=full_name,
            readme=readme,
            releases=releases,
            issues=historical_issues,
        )

        explicit_successor: str | None = None
        for ext in lifecycle.lifecycle_extracts:
            if ext.kind == LifecycleStatementKind.SUCCESSOR:
                explicit_successor = ext.extract
                break

        successors = analyze_forks_and_successors(
            repo,
            repository_name=full_name,
            forks=forks,
            explicit_successor=explicit_successor,
            preferences=preferences,
            rejected=rejected,
        )

        unknowns.extend(lifecycle.unknowns)
        unknowns.extend(successors.unknowns)

        is_partial = bool(incomplete_stages)
        return HistoricalAssessment(
            repository=repo.full_name if repo is not None else full_name,
            timeline=timeline,
            lifecycle=lifecycle,
            successors=successors,
            evidence=timeline.evidence_records,
            unknowns=unknowns,
            errors=errors,
            source_commits=commits,
            source_releases=releases,
            source_issues=issues,
            source_readme=readme,
            partial_info=PartialResultInfo(
                is_partial=is_partial,
                completed_stages=completed_stages,
                incomplete_stages=incomplete_stages,
                reason="One or more historical archaeology fetches failed." if is_partial else None,
                budget_exhausted=any(e.code == "GITHUB_BUDGET_EXHAUSTED" for e in errors),
            ),
        )
