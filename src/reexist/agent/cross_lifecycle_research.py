"""Bounded repository research for a validated cross-lifecycle problem."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field

from pydantic import ValidationError

from reexist.afterlife.discovery.models import DiscoveryCandidate
from reexist.afterlife.discovery.service import RepositoryDiscoveryService
from reexist.afterlife.dormancy import classify_dormancy, extract_maintenance_signals
from reexist.afterlife.history.successors import canonical_repository
from reexist.afterlife.investigation.models import AfterlifeCandidateReport
from reexist.agent.maintained_alternatives import maintained_alternatives, successor_targets
from reexist.agent.problem_hypothesis import repository_problem_hypothesis
from reexist.agent.repository_relationships import assess_repository_relationship
from reexist.agent.repository_search import ProblemRepositorySearch, validated_problem
from reexist.beforelife.surviving_problem import assess_surviving_demand, surviving_demand_request
from reexist.discovery.preferences import exclusion
from reexist.intelligence.github import (
    GitHubBudgetExhaustedError,
    GitHubClient,
    GitHubClientError,
    GitHubNotFoundError,
    GitHubRepository,
    commit_to_evidence,
    repository_to_evidence,
    to_investigation_error,
)
from reexist.models import (
    EvidenceRecord,
    InvestigationError,
    InvestigationRequest,
    InvestigationResult,
    InvestigationStatus,
    MaintenanceStatus,
)
from reexist.models.cross_lifecycle import (
    CrossLifecycleDiscovery,
    OpportunityRelationship,
    RelationshipStatus,
    SurvivingProblemStatus,
    ValidatedProblem,
)


@dataclass
class LinkedDiscovery:
    discovery: CrossLifecycleDiscovery
    evidence: list[EvidenceRecord] = field(default_factory=list)
    errors: list[InvestigationError] = field(default_factory=list)
    budget_exhausted: bool = False
    incomplete: bool = False


class LinkedResearchCancelled(asyncio.CancelledError):
    """Cancellation with findings completed before the interrupted stage."""

    def __init__(
        self, findings: LinkedDiscovery, beforelife: InvestigationResult | None = None
    ) -> None:
        super().__init__("Cross-lifecycle research cancelled.")
        self.findings = findings
        self.beforelife = beforelife


class CrossLifecycleRepositoryResearch:
    """Search and validate once per unique candidate, within a caller-owned allocation."""

    def __init__(self, github: GitHubClient) -> None:
        self._github = github
        self._search = ProblemRepositorySearch(RepositoryDiscoveryService(github).discover)

    async def discover(
        self,
        request: InvestigationRequest,
        problem: ValidatedProblem,
        *,
        successors: tuple[str, ...] = (),
        exclude: str | None = None,
        excluded_repositories: Mapping[str, str] | Iterable[str] = (),
    ) -> LinkedDiscovery:
        findings = LinkedDiscovery(CrossLifecycleDiscovery(problems=[problem]))
        start = self._github.requests_used
        try:
            async with asyncio.timeout(request.budget.max_duration_seconds):
                await self._collect(
                    request,
                    problem,
                    findings,
                    start,
                    successors,
                    exclude,
                    excluded_repositories,
                )
        except TimeoutError:
            findings.incomplete = findings.budget_exhausted = True
            findings.discovery.uncertainties.append(
                "Repository relationship research reached its deadline."
            )
        except asyncio.CancelledError as exc:
            findings.incomplete = True
            raise LinkedResearchCancelled(findings) from exc
        findings.discovery.maintained_alternatives = maintained_alternatives(
            findings.discovery.relationships, exclude=exclude
        )
        return findings

    async def research_repository_problem(
        self,
        repository_request: InvestigationRequest,
        problem_request: InvestigationRequest,
        report: AfterlifeCandidateReport,
        investigate: Callable[[InvestigationRequest], Awaitable[InvestigationResult]],
        *,
        search_alternatives: bool = True,
    ) -> tuple[LinkedDiscovery, InvestigationResult | None]:
        """Follow one sourced repository hypothesis into problem and alternative research."""
        hypothesis = repository_problem_hypothesis(
            report, investigation_id=problem_request.request_id
        )
        if hypothesis is None:
            return LinkedDiscovery(
                CrossLifecycleDiscovery(uncertainties=["Repository purpose could not be sourced."]),
                incomplete=True,
            ), None
        relationship, records = hypothesis
        beforelife = await investigate(surviving_demand_request(problem_request, relationship))
        assessed = assess_surviving_demand(
            relationship, beforelife, as_of=problem_request.created_at
        )
        problem = validated_problem(beforelife)
        if (
            search_alternatives
            and problem
            and assessed.surviving_problem is SurvivingProblemStatus.CURRENT
            and beforelife.status is not InvestigationStatus.CANCELLED
        ):
            try:
                result = await self.discover(
                    repository_request,
                    problem,
                    successors=tuple(successor_targets(report.history.successors))
                    if report.history
                    else (),
                    exclude=report.repository,
                    excluded_repositories=(
                        report.history.successors.excluded_repositories if report.history else ()
                    ),
                )
            except LinkedResearchCancelled as exc:
                exc.findings.discovery.relationships.insert(0, assessed)
                exc.findings.evidence.extend(records)
                exc.beforelife = beforelife
                raise
        else:
            result = LinkedDiscovery(CrossLifecycleDiscovery())
        result.discovery.relationships.insert(0, assessed)
        result.evidence.extend(records)
        return result, beforelife

    async def _collect(
        self,
        request: InvestigationRequest,
        problem: ValidatedProblem,
        findings: LinkedDiscovery,
        start: int,
        successors: tuple[str, ...],
        exclude: str | None,
        excluded_repositories: Mapping[str, str] | Iterable[str] = (),
    ) -> None:
        limit = request.budget.max_candidates
        candidate_map: dict[str, DiscoveryCandidate] = {}
        seen: set[str] = {(exclude or "").casefold()}
        seen.update(item.casefold() for item in excluded_repositories)
        if isinstance(excluded_repositories, Mapping):
            findings.discovery.excluded_repositories.update(excluded_repositories)

        def eligible(repo: GitHubRepository, slug: str, *, summary: bool) -> bool:
            id_key = f"id:{repo.id}"
            if id_key in seen:
                return False
            reason = ""
            if not canonical_repository(repo, slug) or repo.disabled:
                reason = "Invalid repository identity or disabled repository."
            elif request.preferences:
                blocked, note = exclusion(
                    request.preferences, slug, f"{repo.name} {repo.description or ''}", repo.topics
                )
                if blocked:
                    reason = note
                elif request.preferences.excluded_domains and (
                    "topics" not in repo.model_fields_set or (summary and not repo.topics)
                ):
                    reason = "Repository topics unavailable. Domain eligibility unknown."
                elif note:
                    findings.discovery.uncertainties.append(f"{slug}: {note}")
            if reason:
                seen.add(id_key)
                findings.discovery.excluded_repositories.update(
                    {slug.casefold(): reason, id_key: reason}
                )
                findings.discovery.uncertainties.append(f"{slug}: {reason}")
                return False
            return True

        for slug in successors[:limit]:
            key = slug.casefold()
            if key in seen:
                continue
            seen.add(key)
            if self._remaining(request, start) < 2:
                self._mark_exhausted(findings)
                break
            try:
                if request.preferences:
                    blocked, reason = exclusion(request.preferences, slug, "", [])
                    if blocked:
                        findings.discovery.excluded_repositories[key] = reason
                        continue
                repo = await self._github.get_repository(slug)
                if eligible(repo, slug, summary=False):
                    candidate_map[key] = DiscoveryCandidate(repository=repo)
            except (GitHubClientError, ValidationError, ValueError) as exc:
                self._record_error(findings, exc)

        if len(candidate_map) < limit and (remaining := self._remaining(request, start)) > 0:
            allocated = request.model_copy(
                update={
                    "budget": request.budget.model_copy(
                        update={
                            "max_requests": max(1, remaining // 2),
                            "max_candidates": limit - len(candidate_map),
                        }
                    )
                }
            )
            search = await self._search.search(allocated, problem)
            findings.errors.extend(search.errors)
            findings.discovery.uncertainties.extend(search.unknowns)
            findings.incomplete |= search.partial_info.is_partial
            findings.budget_exhausted |= search.partial_info.budget_exhausted
            for filtered in search.rejected_candidates:
                if request.preferences:
                    repo = filtered.repository
                    blocked, reason = exclusion(
                        request.preferences, repo.full_name, repo.description or "", repo.topics
                    )
                    if blocked:
                        # Keep rejected search hits out of public repository listings.
                        id_key = f"id:{repo.id}"
                        seen.update((repo.full_name.casefold(), id_key))
                        findings.discovery.excluded_repositories[id_key] = reason
            for candidate in search.candidates:
                repo = candidate.repository
                key = repo.full_name.casefold()
                if key in seen:
                    continue
                seen.add(key)
                if eligible(repo, repo.full_name, summary=True):
                    candidate_map[key] = candidate

        for candidate in list(candidate_map.values())[:limit]:
            if f"id:{candidate.repository.id}" in seen:
                continue
            relationship, evidence = await self._inspect(
                request, problem, candidate, findings, start
            )
            findings.discovery.relationships.append(relationship)
            findings.evidence.extend(evidence)

    async def _inspect(
        self,
        request: InvestigationRequest,
        problem: ValidatedProblem,
        candidate: DiscoveryCandidate,
        findings: LinkedDiscovery,
        start: int,
    ) -> tuple[OpportunityRelationship, list[EvidenceRecord]]:
        repo = candidate.repository
        readme = None
        if self._remaining(request, start) > 0:
            try:
                readme = await self._github.get_readme(repo.full_name)
            except GitHubNotFoundError:
                pass
            except (GitHubClientError, ValidationError, ValueError) as exc:
                self._record_error(findings, exc)
        else:
            self._mark_exhausted(findings)
        relationship, evidence = assess_repository_relationship(
            problem, candidate, investigation_id=request.request_id, readme=readme
        )
        if not candidate.provenance:
            record = repository_to_evidence(repo, investigation_id=request.request_id)
            evidence.append(record)
            relationship.implementation.evidence_refs.append(record.to_reference())
            relationship.evidence_refs.append(record.to_reference())
        if relationship.status is not RelationshipStatus.CONFIRMED or repo.archived:
            return relationship, evidence
        if self._remaining(request, start) <= 0:
            self._mark_exhausted(findings)
            return relationship, evidence
        try:
            commits = await self._github.list_commits(repo.full_name, max_pages=1, max_items=10)
        except (GitHubClientError, ValidationError, ValueError) as exc:
            self._record_error(findings, exc)
            return relationship, evidence
        signals = extract_maintenance_signals(
            repo,
            repository_name=repo.full_name,
            commits=commits,
            readme_text=readme.decoded_text if readme else None,
            observed_at=request.created_at,
        )
        maintenance = classify_dormancy(signals)
        if (
            maintenance.status is MaintenanceStatus.ACTIVE
            and signals.days_since_last_commit is None
        ):
            return relationship, evidence
        relationship.implementation.maintenance = maintenance.status
        records = [
            commit_to_evidence(
                commit,
                repository=repo.full_name,
                ref=repo.default_branch,
                investigation_id=request.request_id,
            )
            for commit in commits
        ]
        relationship.implementation.evidence_refs.extend(
            record.to_reference() for record in records
        )
        return relationship, [*evidence, *records]

    def _remaining(self, request: InvestigationRequest, start: int) -> int:
        return max(0, request.budget.max_requests - (self._github.requests_used - start))

    @staticmethod
    def _record_error(findings: LinkedDiscovery, exc: Exception) -> None:
        findings.incomplete = True
        findings.budget_exhausted |= isinstance(exc, GitHubBudgetExhaustedError)
        findings.errors.append(
            to_investigation_error(exc, component="cross_lifecycle.repositories")
        )

    @staticmethod
    def _mark_exhausted(findings: LinkedDiscovery) -> None:
        if not findings.budget_exhausted:
            findings.discovery.uncertainties.append(
                "The request allocation ended before repository verification completed."
            )
        findings.incomplete = findings.budget_exhausted = True
