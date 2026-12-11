"""Unit tests for AFTERLIFE bounded search strategy builder."""

from datetime import date

import pytest

from reexist.afterlife.discovery import (
    DiscoveryIntent,
    DiscoveryRequest,
    RepositoryFilter,
    SearchStrategyKind,
    build_search_strategies,
    sanitize_search_term,
)


@pytest.mark.unit
def test_sanitize_search_term_strips_qualifiers_and_control_chars() -> None:
    """User input is sanitized to prevent arbitrary GitHub search qualifier injection."""
    cleaned = sanitize_search_term('cli "tool" org:evil user:admin\n\tdevtools')
    assert "org:" not in cleaned
    assert "user:" not in cleaned
    assert "\n" not in cleaned
    assert cleaned == "cli tool evil admin devtools"


@pytest.mark.unit
def test_build_search_strategies_includes_filters_and_activity_window() -> None:
    """Strategy builder constructs domain and topic queries with configured filters."""
    req = DiscoveryRequest(
        investigation_id="inv-001",
        objective="Find dormant Python CLI tools",
        domain="cli-tools",
        reference_date=date(2026, 12, 10),
        filters=RepositoryFilter(
            languages=["Python"],
            min_stars=10,
            max_stars=500,
            pushed_after=date(2020, 1, 1),
            pushed_before=date(2024, 1, 1),
            allow_archived=False,
            allow_forks=False,
        ),
    )
    strategies = build_search_strategies(req)
    assert len(strategies) >= 2
    assert strategies[0].kind == SearchStrategyKind.DOMAIN_KEYWORDS
    assert "language:Python" in strategies[0].query
    assert "stars:10..500" in strategies[0].query
    assert "pushed:2020-01-01..2024-01-01" in strategies[0].query
    assert "archived:false" in strategies[0].query
    assert "fork:false" in strategies[0].query
    assert strategies[1].kind == SearchStrategyKind.TOPIC_TAGGED
    assert "topic:cli-tools" in strategies[1].query


@pytest.mark.unit
def test_build_search_strategies_skips_search_for_explicit_repos_only() -> None:
    """Explicit repository targets without a domain do not trigger broad search queries."""
    req = DiscoveryRequest(
        investigation_id="inv-002",
        objective="Inspect specific repo",
        target_repositories=["org/repo"],
    )
    assert build_search_strategies(req) == []


@pytest.mark.unit
def test_revival_intent_uses_bounded_dormancy_and_lifecycle_strategies() -> None:
    """Default revival discovery is dormancy-aware and explains each strategy."""
    req = DiscoveryRequest(
        investigation_id="inv-revival",
        objective="Revive abandoned Python CLI developer tools",
        domain="cli devtools",
        reference_date=date(2026, 12, 10),
    )
    strategies = build_search_strategies(req)
    kinds = [strategy.kind for strategy in strategies]
    assert SearchStrategyKind.DOMAIN_KEYWORDS in kinds
    assert SearchStrategyKind.ARCHIVED_REPOSITORIES in kinds
    assert SearchStrategyKind.MATURE_LOW_ACTIVITY in kinds
    assert SearchStrategyKind.HISTORICALLY_ADOPTED in kinds

    domain = next(s for s in strategies if s.kind == SearchStrategyKind.DOMAIN_KEYWORDS)
    assert domain.order == "asc"
    assert "pushed:<2025-12-10" in domain.query
    assert "cli OR devtools" in domain.query
    assert "dormancy" in domain.rationale.lower() or "inactivity" in domain.rationale.lower()

    archived = next(s for s in strategies if s.kind == SearchStrategyKind.ARCHIVED_REPOSITORIES)
    assert "archived:true" in archived.query
    assert "not evidence" in archived.rationale.lower()

    adopted = next(s for s in strategies if s.kind == SearchStrategyKind.HISTORICALLY_ADOPTED)
    assert "stars:>=50" in adopted.query
    assert "pushed:<" not in adopted.query
    assert "popularity" in adopted.rationale.lower()


@pytest.mark.unit
def test_active_intent_preserves_recent_repositories_without_dormant_cutoff() -> None:
    """Active intent searches for maintained references instead of dormant candidates."""
    req = DiscoveryRequest(
        investigation_id="inv-active",
        objective="Find active Python CLI references",
        domain="cli devtools",
        intent=DiscoveryIntent.ACTIVE,
        reference_date=date(2026, 12, 10),
    )
    strategies = build_search_strategies(req)
    assert strategies
    for strategy in strategies:
        assert strategy.kind == SearchStrategyKind.ACTIVE_REFERENCE
        assert "pushed:<" not in strategy.query
        assert strategy.order == "desc"


@pytest.mark.unit
def test_broad_intent_combines_active_and_dormant_strategies() -> None:
    """Broad intent keeps active repositories while also including dormant strategies."""
    req = DiscoveryRequest(
        investigation_id="inv-broad",
        objective="Compare active and dormant Python CLI projects",
        domain="cli devtools",
        intent=DiscoveryIntent.BROAD,
        reference_date=date(2026, 12, 10),
    )
    strategies = build_search_strategies(req)
    kinds = {strategy.kind for strategy in strategies}
    assert SearchStrategyKind.DOMAIN_KEYWORDS in kinds
    assert SearchStrategyKind.ARCHIVED_REPOSITORIES in kinds
    domain = next(s for s in strategies if s.kind == SearchStrategyKind.DOMAIN_KEYWORDS)
    assert domain.order == "desc"
    assert "pushed:<" not in domain.query


@pytest.mark.unit
def test_archived_strategy_respects_explicit_exclusion() -> None:
    """When archived repositories are excluded, no archived search is generated."""
    req = DiscoveryRequest(
        investigation_id="inv-no-archived",
        objective="Find dormant Python tools",
        domain="cli",
        filters=RepositoryFilter(allow_archived=False),
        reference_date=date(2026, 12, 10),
    )
    kinds = {s.kind for s in build_search_strategies(req)}
    assert SearchStrategyKind.ARCHIVED_REPOSITORIES not in kinds


@pytest.mark.unit
def test_query_length_stays_bounded_for_long_domains() -> None:
    """Long free-text domains cannot create GitHub queries beyond the provider limit."""
    domain = " ".join(f"domaintoken{index}alpha" for index in range(10))
    req = DiscoveryRequest(
        investigation_id="inv-long-domain",
        objective="Find dormant projects in a verbose domain",
        domain=domain,
        reference_date=date(2026, 12, 10),
        filters=RepositoryFilter(languages=["Python"], min_stars=10),
    )
    strategies = build_search_strategies(req)
    assert strategies
    assert all(len(strategy.query) <= 256 for strategy in strategies)
    assert all("language:Python" in strategy.query for strategy in strategies)


@pytest.mark.unit
def test_explicit_intent_requires_targets() -> None:
    """Explicit intent without a repository target is rejected early."""
    with pytest.raises(ValueError, match="target repository"):
        DiscoveryRequest(
            investigation_id="inv-explicit",
            objective="Inspect only",
            intent=DiscoveryIntent.EXPLICIT,
        )
