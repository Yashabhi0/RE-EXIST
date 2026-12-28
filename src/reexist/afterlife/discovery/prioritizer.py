"""Deterministic candidate filtering and investigation prioritization."""

from __future__ import annotations

import re

from reexist.afterlife.discovery.models import (
    DiscoveryCandidate,
    DiscoveryIntent,
    DiscoveryRequest,
    FilterEvaluation,
    FilterOutcome,
    RepositoryFilter,
)
from reexist.discovery.preferences import exclusion, relevance
from reexist.intelligence.github import GitHubRepository
from reexist.models import utc_now

_WORD_RE = re.compile(r"[a-z0-9]{3,}")


def evaluate_candidate_filters(
    repo: GitHubRepository,
    flt: RepositoryFilter,
) -> list[FilterEvaluation]:
    """Evaluate a repository against filter criteria, keeping unknowns distinct from failures."""
    evaluations: list[FilterEvaluation] = []

    if flt.languages:
        allowed = {lang.lower() for lang in flt.languages}
        if repo.language is None:
            evaluations.append(
                FilterEvaluation(
                    filter_name="language",
                    outcome=FilterOutcome.UNKNOWN,
                    reason="Primary repository language is missing.",
                )
            )
        elif repo.language.lower() in allowed:
            evaluations.append(
                FilterEvaluation(
                    filter_name="language",
                    outcome=FilterOutcome.PASSED,
                    reason=f"Language '{repo.language}' matches filter.",
                )
            )
        else:
            evaluations.append(
                FilterEvaluation(
                    filter_name="language",
                    outcome=FilterOutcome.FAILED,
                    reason=f"Language '{repo.language}' is outside {flt.languages}.",
                )
            )

    if flt.min_stars is not None and repo.stargazers_count < flt.min_stars:
        evaluations.append(
            FilterEvaluation(
                filter_name="min_stars",
                outcome=FilterOutcome.FAILED,
                reason=f"Stars ({repo.stargazers_count}) below minimum ({flt.min_stars}).",
            )
        )
    if flt.max_stars is not None and repo.stargazers_count > flt.max_stars:
        evaluations.append(
            FilterEvaluation(
                filter_name="max_stars",
                outcome=FilterOutcome.FAILED,
                reason=f"Stars ({repo.stargazers_count}) above maximum ({flt.max_stars}).",
            )
        )

    if flt.pushed_after is not None or flt.pushed_before is not None:
        if repo.pushed_at is None:
            evaluations.append(
                FilterEvaluation(
                    filter_name="activity_window",
                    outcome=FilterOutcome.UNKNOWN,
                    reason="Repository pushed_at timestamp is missing.",
                )
            )
        else:
            pushed_date = repo.pushed_at.date()
            in_after = flt.pushed_after is None or pushed_date >= flt.pushed_after
            in_before = flt.pushed_before is None or pushed_date <= flt.pushed_before
            if in_after and in_before:
                evaluations.append(
                    FilterEvaluation(
                        filter_name="activity_window",
                        outcome=FilterOutcome.PASSED,
                        reason=f"Last push {pushed_date.isoformat()} is within window.",
                    )
                )
            else:
                evaluations.append(
                    FilterEvaluation(
                        filter_name="activity_window",
                        outcome=FilterOutcome.FAILED,
                        reason=f"Last push {pushed_date.isoformat()} is outside window.",
                    )
                )

    if flt.allow_archived is False and repo.archived:
        evaluations.append(
            FilterEvaluation(
                filter_name="archived",
                outcome=FilterOutcome.FAILED,
                reason="Repository is archived and allow_archived=False.",
            )
        )
    if flt.allow_forks is False and repo.fork:
        evaluations.append(
            FilterEvaluation(
                filter_name="fork",
                outcome=FilterOutcome.FAILED,
                reason="Repository is a fork and allow_forks=False.",
            )
        )

    if flt.license_spdx or flt.require_known_license:
        spdx = repo.license.spdx_id if repo.license else None
        if not spdx or spdx.upper() == "NOASSERTION":
            evaluations.append(
                FilterEvaluation(
                    filter_name="license",
                    outcome=FilterOutcome.UNKNOWN,
                    reason="Repository SPDX license is missing or NOASSERTION.",
                )
            )
        elif flt.license_spdx and spdx.upper() not in {x.upper() for x in flt.license_spdx}:
            evaluations.append(
                FilterEvaluation(
                    filter_name="license",
                    outcome=FilterOutcome.FAILED,
                    reason=f"License '{spdx}' is not in {flt.license_spdx}.",
                )
            )
        else:
            evaluations.append(
                FilterEvaluation(
                    filter_name="license",
                    outcome=FilterOutcome.PASSED,
                    reason=f"License '{spdx}' satisfies filter.",
                )
            )

    return evaluations


def score_candidate_priority(
    candidate: DiscoveryCandidate,
    request: DiscoveryRequest,
) -> tuple[float, list[str]]:
    """Compute a deterministic discovery-ordering score (0-100).

    This orders candidates for bounded investigation. It is not the global
    opportunity score, confidence, or a revival recommendation. Popularity and
    inactivity contribute small, explicitly labelled amounts so neither can
    masquerade as proof of revival value.
    """
    repo = candidate.repository
    score = 0.0
    reasons: list[str] = []

    if any(p.strategy_name == "explicit_repository" for p in candidate.provenance):
        score += 30.0
        reasons.append("Explicitly requested repository (+30)")

    query_text = f"{request.search_objective or request.objective} {request.domain or ''}".lower()
    query_tokens = set(_WORD_RE.findall(query_text))
    repo_text = " ".join([repo.name, repo.description or "", " ".join(repo.topics)]).lower()
    repo_tokens = set(_WORD_RE.findall(repo_text))
    if query_tokens:
        overlap = len(query_tokens & repo_tokens) / len(query_tokens)
        relevance_pts = round(min(25.0, overlap * 25.0), 2)
        if relevance_pts > 0:
            score += relevance_pts
            reasons.append(f"Objective/domain keyword match (+{relevance_pts})")

    if (
        request.filters.languages
        and repo.language
        and repo.language.lower() in {lang.lower() for lang in request.filters.languages}
    ):
        score += 10.0
        reasons.append(f"Language match: {repo.language} (+10)")

    metadata_pts = 0.0
    if repo.description:
        metadata_pts += 3.0
    if repo.topics:
        metadata_pts += 2.0
    if repo.license and repo.license.spdx_id:
        metadata_pts += 3.0
    if repo.pushed_at is not None:
        metadata_pts += 2.0
    if metadata_pts > 0:
        score += metadata_pts
        reasons.append(f"Metadata completeness (+{metadata_pts})")

    adoption_pts = 0.0
    if repo.stargazers_count >= 1000:
        adoption_pts += 6.0
    elif repo.stargazers_count >= 100:
        adoption_pts += 4.0
    elif repo.stargazers_count >= 10:
        adoption_pts += 2.0
    if repo.forks_count >= 200:
        adoption_pts += 4.0
    elif repo.forks_count >= 20:
        adoption_pts += 2.0
    elif repo.forks_count >= 1:
        adoption_pts += 1.0
    adoption_pts = min(10.0, adoption_pts)
    if adoption_pts > 0:
        score += adoption_pts
        reasons.append(
            f"Adoption signal: stars={repo.stargazers_count}, forks={repo.forks_count} "
            f"(+{adoption_pts}); popularity is not revival evidence"
        )

    reference_date = request.reference_date or utc_now().date()
    activity_ts = repo.pushed_at or repo.updated_at
    days_since_activity = max(0, (reference_date - activity_ts.date()).days)
    inactivity_pts = 0.0
    if days_since_activity > 730:
        inactivity_pts = 12.0
    elif days_since_activity > 365:
        inactivity_pts = 10.0
    elif days_since_activity > 180:
        inactivity_pts = 6.0
    elif days_since_activity > 90:
        inactivity_pts = 3.0
    if inactivity_pts > 0 and request.intent in {DiscoveryIntent.REVIVAL, DiscoveryIntent.BROAD}:
        score += inactivity_pts
        reasons.append(
            f"Reduced recent maintenance: last push {activity_ts.date().isoformat()} "
            f"(+{inactivity_pts}); inactivity alone does not establish abandonment"
        )

    if repo.archived and request.intent in {DiscoveryIntent.REVIVAL, DiscoveryIntent.BROAD}:
        score += 8.0
        reasons.append(
            "Archived on GitHub (+8); archival is lifecycle evidence, not opportunity proof"
        )

    if request.preferences:
        bonus, matches = relevance(
            request.preferences,
            repo_text,
            repo.language,
            repo.license.spdx_id if repo.license else None,
        )
        score += bonus
        reasons.extend(matches)
    return min(100.0, round(score, 2)), reasons


def filter_and_prioritize_candidates(
    candidates: list[DiscoveryCandidate],
    request: DiscoveryRequest,
) -> tuple[list[DiscoveryCandidate], list[DiscoveryCandidate]]:
    """Filter candidates deterministically and sort accepted ones by investigation priority."""
    accepted: list[DiscoveryCandidate] = []
    rejected: list[DiscoveryCandidate] = []

    for candidate in candidates:
        evals = evaluate_candidate_filters(candidate.repository, request.filters)
        if request.preferences:
            repo = candidate.repository
            blocked, note = exclusion(
                request.preferences,
                repo.full_name,
                f"{repo.name} {repo.description or ''}",
                repo.topics,
            )
            if blocked and repo.full_name.casefold() in {
                target.casefold() for target in request.target_repositories
            }:
                blocked = False
                note = f"Warning: explicitly selected {repo.full_name} overrides exclusion. {note}"
            if note:
                evals.append(
                    FilterEvaluation(
                        filter_name="explicit_exclusion",
                        outcome=FilterOutcome.FAILED if blocked else FilterOutcome.UNKNOWN,
                        reason=note[:500],
                    )
                )
        has_failed = any(ev.outcome == FilterOutcome.FAILED for ev in evals)
        has_unknown = any(ev.outcome == FilterOutcome.UNKNOWN for ev in evals)
        priority, reasons = score_candidate_priority(candidate, request)

        if has_failed:
            reasons = [reason for reason in reasons if "retained" not in reason]
        else:
            reasons.extend(ev.reason for ev in evals if ev.filter_name == "explicit_exclusion")
        updated = candidate.model_copy(
            update={
                "filter_evaluations": evals,
                "has_unknown_metadata": has_unknown,
                "priority_score": priority,
                "priority_reasons": reasons,
            }
        )
        if has_failed:
            rejected.append(updated)
        else:
            accepted.append(updated)

    accepted.sort(key=lambda item: (-item.priority_score, item.repository.full_name.lower()))
    return accepted[: request.max_candidates], rejected
