"""GitHub issue and pull request community demand analysis."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from reexist.afterlife.demand.models import DemandObservation, DemandSignalKind
from reexist.intelligence.github import GitHubIssue, GitHubPullRequest, issue_to_evidence
from reexist.models import ClaimEpistemicStatus, EvidenceReliability, utc_now
from reexist.models.evidence import CURRENT_DEMAND_WINDOW, matches_github_pr

_COMPATIBILITY_RE = re.compile(
    r"\b(python\s*3\.\d+|compatibility|support\s+for|broken\s+on|fails\s+on|"
    r"deprecated|upgrade\s+dependency|pydantic\s*v?2|windows\s+support)\b",
    re.IGNORECASE,
)
_CONTINUED_USAGE_RE = re.compile(
    r"\b(still\s+using|still\s+maintained|anyone\s+maintaining|is\s+this\s+alive|"
    r"still\s+works|using\s+in\s+production|need\s+this)\b",
    re.IGNORECASE,
)
_REPLACEMENT_RE = re.compile(
    r"\b(maintained\s+fork|active\s+fork|alternative\s+to|replacement\s+for|"
    r"successor)\b",
    re.IGNORECASE,
)
_DECLINING_RE = re.compile(
    r"\b(obsolete|superseded\s+by\s+stdlib|no\s+longer\s+needed|use\s+\S+\s+instead)\b",
    re.IGNORECASE,
)
_FEATURE_RE = re.compile(
    r"\b(feature\s+request|would\s+be\s+great|please\s+add|enhancement)\b",
    re.IGNORECASE,
)


def _classify_text(text: str) -> DemandSignalKind | None:
    if _DECLINING_RE.search(text):
        return DemandSignalKind.DECLINING_RELEVANCE
    if _REPLACEMENT_RE.search(text):
        return DemandSignalKind.REPLACEMENT_REQUEST
    if _COMPATIBILITY_RE.search(text):
        return DemandSignalKind.COMPATIBILITY_REQUEST
    if _CONTINUED_USAGE_RE.search(text):
        return DemandSignalKind.CONTINUED_USAGE
    if _FEATURE_RE.search(text):
        return DemandSignalKind.FEATURE_REQUEST
    return None


def is_historical(item: GitHubIssue | GitHubPullRequest, now: datetime) -> bool:
    """Apply the same eligibility rule before and after demand classification."""
    return (
        item.state.casefold() != "open"
        or item.closed_at is not None
        or not timedelta(0) <= now - item.updated_at <= CURRENT_DEMAND_WINDOW
    )


def analyze_community_demand(
    *,
    repository: str,
    investigation_id: str,
    issues: list[GitHubIssue] | None = None,
    pull_requests: list[GitHubPullRequest] | None = None,
    historical_issue_ids: set[str] | None = None,
    quarantined_notes: list[str] | None = None,
) -> list[DemandObservation]:
    """Extract non-bot community demand signals from bounded issues and pull requests."""
    observations: list[DemandObservation] = []
    now = utc_now()

    for issue in issues or []:
        # Timeline evidence reaches shared scoring even without a demand observation.
        historical_only = is_historical(issue, now)
        ev = issue_to_evidence(issue, repository=repository, investigation_id=investigation_id)
        if historical_only and historical_issue_ids is not None:
            historical_issue_ids.add(ev.evidence_id)
        author = issue.user.login if issue.user else None
        if issue.user and issue.user.is_bot:
            continue
        blob = f"{issue.title}\n{issue.body or ''}"
        kind = _classify_text(blob)
        if kind is None:
            continue
        observations.append(
            DemandObservation(
                observation_id=f"gh-issue-dem-{issue.id}",
                kind=kind,
                summary=f"Issue #{issue.number}: {issue.title[:200]}",
                epistemic_status=ClaimEpistemicStatus.VERIFIED_OBSERVATION,
                reliability=EvidenceReliability.MODERATE,
                source_url=issue.html_url,
                author_login=author,
                observed_at=issue.updated_at,
                historical_only=historical_only,
                evidence_record=ev,
            )
        )

    seen_prs: dict[int, int] = {}
    for pr in pull_requests or []:
        if pr.html_url is None or not matches_github_pr(pr.html_url, repository, pr.number):
            if quarantined_notes is not None:
                quarantined_notes.append(
                    f"Rejected PR #{pr.number}: URL does not match GitHub repository "
                    f"{repository} and pull request number."
                )
            continue
        if seen_prs.setdefault(pr.id, pr.number) != pr.number:
            if quarantined_notes is not None:
                quarantined_notes.append(f"Rejected PR #{pr.number}: conflicting PR ID {pr.id}.")
            continue
        if pr.user is None or pr.user.is_bot:
            continue
        blob = f"{pr.title}\n{pr.body or ''}"
        kind = _classify_text(blob)
        if kind is None:
            continue
        observations.append(
            DemandObservation(
                observation_id=f"gh-pr-dem-{pr.id}",
                kind=kind,
                summary=f"PR #{pr.number}: {pr.title[:200]}",
                epistemic_status=ClaimEpistemicStatus.VERIFIED_OBSERVATION,
                reliability=EvidenceReliability.MODERATE,
                source_url=pr.html_url,
                author_login=pr.user.login,
                observed_at=pr.updated_at,
                historical_only=is_historical(pr, now) or pr.merged_at is not None,
                evidence_record=issue_to_evidence(
                    pr, repository=repository, investigation_id=investigation_id
                ),
            )
        )

    return observations
