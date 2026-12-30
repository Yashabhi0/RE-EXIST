"""Fork and successor classification for AFTERLIFE historical archaeology."""

from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from urllib.parse import urlsplit

from pydantic import AnyHttpUrl, AwareDatetime, Field

from reexist.afterlife.dormancy import classify_dormancy, extract_maintenance_signals
from reexist.discovery.preferences import DiscoveryPreferences, exclusion
from reexist.intelligence.github import (
    GitHubClient,
    GitHubClientError,
    GitHubFork,
    GitHubRepository,
    commit_to_evidence,
    repository_to_evidence,
)
from reexist.intelligence.github.models import parse_repo_slug
from reexist.models import (
    EvidenceRecord,
    EvidenceReference,
    MaintenanceStatus,
    ReexistBaseModel,
    utc_now,
)


class ForkClassification(StrEnum):
    """Distinguishes unmodified forks from maintained forks and explicit successors."""

    UNMODIFIED_FORK = "unmodified_fork"
    POTENTIALLY_MAINTAINED_FORK = "potentially_maintained_fork"
    EXPLICIT_SUCCESSOR = "explicit_successor"
    ALTERNATIVE_IMPLEMENTATION = "alternative_implementation"
    UNVERIFIED_RELATIONSHIP = "unverified_relationship"


class ForkCandidate(ReexistBaseModel):
    """Classified fork or referenced successor repository."""

    full_name: str = Field(min_length=1, max_length=300)
    html_url: AnyHttpUrl | None = Field(default=None)
    classification: ForkClassification
    topics: list[str] | None = None
    pushed_at: AwareDatetime | None = Field(default=None)
    stargazers_count: int = Field(default=0, ge=0)
    archived: bool = Field(default=False)
    rationale: str = Field(min_length=1, max_length=500)
    maintenance_status: MaintenanceStatus = MaintenanceStatus.UNKNOWN
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)


class SuccessorAnalysis(ReexistBaseModel):
    """Bounded analysis of forks and explicit successor references."""

    repository: str = Field(min_length=3)
    candidates: list[ForkCandidate] = Field(default_factory=list)
    has_maintained_fork: bool = Field(default=False)
    explicit_successor: str | None = Field(default=None)
    excluded_repositories: dict[str, str] = Field(default_factory=dict)
    unknowns: list[str] = Field(default_factory=list)


def _successor_slug(statement: str) -> str | None:
    """Accept a GitHub repository link or slug, never the surrounding prose."""
    target = re.split(
        r"\b(?:moved to|replaced by|superseded by)\s+", statement, maxsplit=1, flags=re.I
    )[-1]
    target = re.sub(r"^\[[^\]]*\]\(", "", target.strip()).strip("`<")
    if not target:
        return None
    target = target.split()[0].rstrip(".,;:!?)>`")
    try:
        if "://" in target:
            url = urlsplit(target)
            if url.scheme not in {"https", "http"} or url.netloc.casefold() != "github.com":
                return None
            target = url.path.removeprefix("/")
        target = target.rstrip("/").removesuffix(".git")
        owner, name = parse_repo_slug(target)
    except ValueError:
        return None
    if len(target) > 300 or "." in owner:
        return None
    return f"{owner}/{name}"


def canonical_repository(repo: GitHubRepository | GitHubFork, slug: str) -> bool:
    """Check all available identity fields before using a provider link."""
    try:
        owner, name = parse_repo_slug(slug)
    except ValueError:
        return False
    url = urlsplit(str(repo.html_url))
    return (
        url.netloc.casefold() == "github.com"
        and url.path.removesuffix("/").casefold() == f"/{slug.casefold()}"
        and repo.full_name.casefold() == slug.casefold()
        and (repo.owner if isinstance(repo, GitHubRepository) else repo.owner_login).casefold()
        == owner.casefold()
        and (not isinstance(repo, GitHubRepository) or repo.name.casefold() == name.casefold())
    )


async def verify_successor(
    client: GitHubClient,
    candidate: ForkCandidate,
    upstream: GitHubRepository,
    investigation_id: str,
    preferences: DiscoveryPreferences | None = None,
    rejected: dict[str, str] | None = None,
) -> list[EvidenceRecord] | None:
    """Return None for an excluded successor, empty evidence for unverified activity."""
    slug = candidate.full_name
    try:
        repo = await client.get_repository(slug)
        blocked = rejected if rejected is not None else {}
        key = slug.casefold()
        id_key = f"id:{repo.id}"
        if key in blocked or id_key in blocked:
            blocked.setdefault(key, blocked.get(id_key, "Previously excluded repository."))
            return None
        if repo.id == upstream.id or not canonical_repository(repo, slug):
            candidate.html_url = None
            blocked[key] = "Successor identity could not be verified."
            return []
        if preferences:
            denied, reason = exclusion(preferences, slug, repo.description or "", repo.topics)
            if denied:
                blocked[key] = blocked[id_key] = reason
                return None
            # A full repository response can explicitly confirm an empty topic list.
            if preferences.excluded_domains and "topics" not in repo.model_fields_set:
                candidate.rationale = "Successor topics unavailable. Domain eligibility unknown."
                blocked[key] = blocked[id_key] = candidate.rationale
                return []
        if repo.archived or repo.disabled or client.remaining_budget <= 0:
            return []
        commits = await client.list_commits(slug, max_pages=1, max_items=10)
    except (GitHubClientError, ValueError):
        return []
    now = utc_now()
    commits = [
        commit
        for commit in commits
        if (date := commit.authored_at or commit.committed_at) is not None and date <= now
    ]
    signals = extract_maintenance_signals(
        repo, repository_name=slug, commits=commits, observed_at=now
    )
    if classify_dormancy(signals).status != MaintenanceStatus.ACTIVE:
        return []
    records = [repository_to_evidence(repo, investigation_id=investigation_id)]
    records.extend(
        commit_to_evidence(
            c, repository=slug, ref=repo.default_branch, investigation_id=investigation_id
        )
        for c in commits
    )
    candidate.maintenance_status = MaintenanceStatus.ACTIVE
    candidate.rationale = (
        "Referenced successor with verified repository identity and recent commit activity."
    )
    candidate.evidence_refs = [record.to_reference() for record in records]
    return records


def analyze_forks_and_successors(
    repo: GitHubRepository | None,
    *,
    repository_name: str,
    forks: list[GitHubFork] | None = None,
    explicit_successor: str | None = None,
    preferences: DiscoveryPreferences | None = None,
    rejected: dict[str, str] | None = None,
) -> SuccessorAnalysis:
    """Classify forks without treating a fork's existence alone as a viable successor."""
    target_name = repo.full_name if repo is not None else repository_name
    upstream_pushed: datetime | None = repo.pushed_at if repo is not None else None
    candidates: list[ForkCandidate] = []
    unknowns: list[str] = []
    # A README reference must not reintroduce an excluded fork under the same slug.
    excluded = dict(rejected or {})
    for fork in forks or []:
        fork_key = fork.full_name.casefold()
        if preferences:
            blocked, reason = exclusion(preferences, fork.full_name, "", fork.topics or [])
            if blocked:
                excluded[fork_key] = excluded[f"id:{fork.id}"] = (
                    reason or "Excluded by discovery preferences."
                )
                continue
        if not canonical_repository(fork, fork.full_name) or (repo and fork.id == repo.id):
            excluded[fork_key] = excluded[f"id:{fork.id}"] = "Invalid canonical fork identity."
            unknowns.append(f"Rejected fork '{fork.full_name}' due to identity mismatch.")

    for fork in forks or []:
        if prior_reason := excluded.get(f"id:{fork.id}"):
            excluded[fork.full_name.casefold()] = prior_reason

    if explicit_successor:
        explicit_successor = _successor_slug(explicit_successor)
        if not explicit_successor or explicit_successor.casefold() == target_name.casefold():
            unknowns.append(
                "No distinct GitHub repository could be identified in the successor reference."
            )
            explicit_successor = None
        elif explicit_successor.casefold() in excluded:
            explicit_successor = None
        elif preferences:
            blocked, reason = exclusion(preferences, explicit_successor, "", [])
            if blocked:
                excluded[explicit_successor.casefold()] = (
                    reason or "Excluded by discovery preferences."
                )
                explicit_successor = None
    if explicit_successor:
        candidates.append(
            ForkCandidate(
                full_name=explicit_successor,
                html_url=AnyHttpUrl(f"https://github.com/{explicit_successor}"),
                classification=ForkClassification.EXPLICIT_SUCCESSOR,
                rationale="Referenced successor. Active maintenance is unverified.",
            )
        )

    if forks is None:
        unknowns.append("Repository forks were not retrieved.")
    else:
        for fork in forks:
            if fork.full_name.casefold() in excluded:
                continue
            if explicit_successor and fork.full_name.lower() == explicit_successor.lower():
                continue
            if preferences and preferences.excluded_domains and not fork.topics:
                classification = ForkClassification.UNVERIFIED_RELATIONSHIP
                rationale = "Fork topics unavailable or empty. Domain eligibility unknown."
            elif fork.archived:
                classification = ForkClassification.UNMODIFIED_FORK
                rationale = "Fork is archived."
            elif fork.pushed_at is None or upstream_pushed is None:
                classification = ForkClassification.UNVERIFIED_RELATIONSHIP
                rationale = "Cannot compare fork activity without push timestamps."
            elif fork.pushed_at > upstream_pushed:
                classification = ForkClassification.POTENTIALLY_MAINTAINED_FORK
                rationale = (
                    f"Fork pushed ({fork.pushed_at.date().isoformat()}) more recently "
                    f"than upstream ({upstream_pushed.date().isoformat()})."
                    " Maintenance is unverified."
                )
            else:
                classification = ForkClassification.UNMODIFIED_FORK
                rationale = "Fork has no commits pushed after upstream's last push."

            candidates.append(
                ForkCandidate(
                    full_name=fork.full_name,
                    topics=fork.topics,
                    html_url=fork.html_url,
                    classification=classification,
                    pushed_at=fork.pushed_at,
                    stargazers_count=fork.stargazers_count,
                    archived=fork.archived,
                    rationale=rationale,
                )
            )

    # Only verified activity can set has_maintained_fork in the investigation workflow.
    return SuccessorAnalysis(
        repository=target_name,
        candidates=candidates,
        explicit_successor=explicit_successor,
        excluded_repositories=excluded,
        unknowns=unknowns,
    )
