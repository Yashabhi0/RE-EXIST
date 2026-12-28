"""Unit tests for AFTERLIFE deterministic candidate filtering and prioritization."""

from datetime import UTC, date, datetime

import pytest

from reexist.afterlife.discovery import (
    CandidateProvenance,
    DiscoveryCandidate,
    DiscoveryRequest,
    FilterOutcome,
    RepositoryFilter,
    filter_and_prioritize_candidates,
)
from reexist.intelligence.github import GitHubRepository, repository_to_evidence


def _make_candidate(
    repo_id: int,
    full_name: str,
    *,
    language: str | None = "Python",
    description: str | None = "CLI tool for local development",
    stars: int = 10,
    forks: int = 2,
    license_spdx: str | None = "MIT",
    archived: bool = False,
    pushed_at: datetime = datetime(2023, 6, 1, tzinfo=UTC),
) -> DiscoveryCandidate:
    repo = GitHubRepository.model_validate(
        {
            "id": repo_id,
            "name": full_name.split("/")[1],
            "full_name": full_name,
            "owner": {"login": full_name.split("/")[0]},
            "description": description,
            "html_url": f"https://github.com/{full_name}",
            "language": language,
            "topics": ["cli", "devtools"],
            "default_branch": "main",
            "created_at": "2020-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:00:00Z",
            "pushed_at": pushed_at,
            "stargazers_count": stars,
            "forks_count": forks,
            "open_issues_count": 1,
            "archived": archived,
            "license": (
                {"key": license_spdx.lower(), "name": license_spdx, "spdx_id": license_spdx}
                if license_spdx
                else None
            ),
        }
    )
    ev = repository_to_evidence(repo, investigation_id="inv-1")
    return DiscoveryCandidate(
        repository=repo,
        provenance=[
            CandidateProvenance(
                source_url=repo.html_url,
                strategy_name="domain_keywords",
                query_used="cli",
                evidence_record=ev,
            )
        ],
    )


@pytest.mark.unit
def test_filter_keeps_unknown_metadata_and_rejects_explicit_failures() -> None:
    """Missing license yields UNKNOWN (accepted), while wrong language yields FAILED."""
    unknown_lic = _make_candidate(1, "org/unknown-lic", license_spdx=None)
    wrong_lang = _make_candidate(2, "org/wrong-lang", language="Go")
    req = DiscoveryRequest(
        investigation_id="inv-1",
        objective="Python CLI devtools",
        filters=RepositoryFilter(languages=["Python"], license_spdx=["MIT"]),
    )

    accepted, rejected = filter_and_prioritize_candidates([unknown_lic, wrong_lang], req)
    assert [c.repository.full_name for c in accepted] == ["org/unknown-lic"]
    assert accepted[0].has_unknown_metadata is True
    assert any(ev.outcome == FilterOutcome.UNKNOWN for ev in accepted[0].filter_evaluations)
    assert [c.repository.full_name for c in rejected] == ["org/wrong-lang"]


@pytest.mark.unit
def test_prioritization_does_not_rely_primarily_on_stars() -> None:
    """Relevant domain match outranks an unrelated high-star repository."""
    relevant = _make_candidate(
        1,
        "org/python-cli-devtools",
        description="Python CLI devtools utility",
        stars=15,
    )
    high_star_unrelated = _make_candidate(
        2,
        "org/unrelated",
        description="Unrelated game engine",
        stars=50000,
    )
    req = DiscoveryRequest(
        investigation_id="inv-1",
        objective="Python CLI devtools",
        domain="cli devtools",
        filters=RepositoryFilter(languages=["Python"]),
    )

    accepted, _ = filter_and_prioritize_candidates([high_star_unrelated, relevant], req)
    assert accepted[0].repository.full_name == "org/python-cli-devtools"
    assert accepted[0].priority_score > accepted[1].priority_score


@pytest.mark.unit
def test_priority_is_explicitly_discovery_ordering_not_opportunity_suitability() -> None:
    """Candidates carry a discovery-only scope and explainable ranking reasons."""
    candidate = _make_candidate(1, "org/old-cli", stars=500, forks=25)
    req = DiscoveryRequest(
        investigation_id="inv-scope",
        objective="Python CLI devtools",
        domain="cli devtools",
        reference_date=date(2026, 12, 10),
    )

    accepted, _ = filter_and_prioritize_candidates([candidate], req)
    ranked = accepted[0]
    assert ranked.priority_scope == "discovery"
    assert ranked.priority_reasons
    assert any("popularity is not revival evidence" in reason for reason in ranked.priority_reasons)
    assert any(
        "inactivity alone does not establish abandonment" in r for r in ranked.priority_reasons
    )


@pytest.mark.unit
def test_archived_status_contributes_lifecycle_priority_without_opportunity_proof() -> None:
    """Archival raises discovery priority but is labelled as lifecycle evidence only."""
    archived = _make_candidate(1, "org/archived-cli", archived=True)
    active = _make_candidate(2, "org/active-cli", pushed_at=datetime(2026, 12, 1, tzinfo=UTC))
    req = DiscoveryRequest(
        investigation_id="inv-archived",
        objective="Python CLI devtools",
        domain="cli devtools",
        reference_date=date(2026, 12, 10),
    )

    accepted, _ = filter_and_prioritize_candidates([active, archived], req)
    by_name = {item.repository.full_name: item for item in accepted}
    archived_reasons = by_name["org/archived-cli"].priority_reasons
    assert any("not opportunity proof" in reason for reason in archived_reasons)
    assert by_name["org/archived-cli"].priority_score > by_name["org/active-cli"].priority_score


@pytest.mark.unit
def test_active_repository_is_not_penalised_as_abandoned() -> None:
    """A recently pushed candidate receives no inactivity points and is retained."""
    recent = _make_candidate(1, "org/recent-cli", pushed_at=datetime(2026, 12, 5, tzinfo=UTC))
    req = DiscoveryRequest(
        investigation_id="inv-recent",
        objective="Python CLI devtools",
        domain="cli devtools",
        reference_date=date(2026, 12, 10),
    )

    accepted, _ = filter_and_prioritize_candidates([recent], req)
    reasons = accepted[0].priority_reasons
    assert not any("Reduced recent maintenance" in reason for reason in reasons)


def test_guided_priority_and_exclusions():
    from reexist.afterlife.discovery.strategies import build_search_strategies
    from reexist.models.preferences import DiscoveryPreferences

    prefs = DiscoveryPreferences(
        languages=["Python"],
        interests=["CLI"],
        domains=["devtools"],
        excluded_domains=["gaming"],
        excluded_opportunities=["owner/skip"],
    )
    request = DiscoveryRequest(investigation_id="run", objective="Build tools", preferences=prefs)
    queries = build_search_strategies(request)
    assert "devtools CLI Python" in queries[0].query and "pushed:<" in queries[0].query
    assert all("language:" not in strategy.query for strategy in queries)
    alternative = _make_candidate(1, "owner/alt", language="Rust", description="gaming example")
    preferred = _make_candidate(2, "owner/preferred")
    skipped = _make_candidate(3, "owner/skip")
    gaming = _make_candidate(4, "owner/game")
    gaming.repository.topics.append("gaming")
    accepted, rejected = filter_and_prioritize_candidates(
        [alternative, preferred, skipped, gaming], request
    )
    assert len(rejected) == 2
    assert 100 >= accepted[0].priority_score > accepted[1].priority_score
    assert any("Preferred language" in reason for reason in accepted[0].priority_reasons)
    assert any("Uncertain" in reason for reason in accepted[1].priority_reasons)
    assert any("Alternative retained" in reason for reason in accepted[1].priority_reasons)
