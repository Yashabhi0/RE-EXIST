"""Bounded, dormancy-aware GitHub search strategy builder for AFTERLIFE discovery."""

from __future__ import annotations

import re
from datetime import date, timedelta

from reexist.afterlife.discovery.models import (
    DiscoveryIntent,
    DiscoveryRequest,
    RepositoryFilter,
    SearchStrategy,
    SearchStrategyKind,
)
from reexist.discovery.context import research_query
from reexist.models import utc_now

_CONTROL_OR_OPERATOR_RE = re.compile(r"[\x00-\x1f\x7f\"`]+")
_WHITESPACE_RE = re.compile(r"\s+")
_QUALIFIER_PREFIX_RE = re.compile(r"\b[a-zA-Z0-9_-]+:")

_MATURE_STAR_FLOOR = 25
_ADOPTED_STAR_FLOOR = 50


def sanitize_search_term(text: str) -> str:
    """Sanitize a free-text search term to prevent GitHub qualifier injection."""
    cleaned = _CONTROL_OR_OPERATOR_RE.sub(" ", text)
    cleaned = _QUALIFIER_PREFIX_RE.sub("", cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    return cleaned


def _topic_slug(text: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-")


def _or_terms(text: str, *, max_terms: int = 6, max_chars: int = 120) -> str:
    """Join free-text tokens with OR so multi-word domains are not exact phrases.

    GitHub repository search treats space-separated terms as AND, so a phrase
    such as "cli devtools" matches almost nothing. OR keeps discovery recall
    bounded and interpretable without scraping or bypassing provider limits.
    The term budget stays well below GitHub's query-length limit so filter
    qualifiers are never truncated.
    """
    tokens = list(dict.fromkeys(token for token in text.split() if token))
    if len(tokens) <= 1:
        return text
    selected: list[str] = []
    used = 0
    for token in tokens[:max_terms]:
        addition = len(token) + (4 if selected else 0)  # len(" OR ")
        if selected and used + addition > max_chars:
            break
        selected.append(token)
        used += addition
    return " OR ".join(selected) if len(selected) > 1 else selected[0]


def _stars_qualifier(min_stars: int | None, max_stars: int | None) -> str | None:
    if min_stars is not None and max_stars is not None:
        return f"stars:{min_stars}..{max_stars}"
    if min_stars is not None:
        return f"stars:>={min_stars}"
    if max_stars is not None:
        return f"stars:<={max_stars}"
    return None


def _format_qualifier_filters(flt: RepositoryFilter) -> list[str]:
    qualifiers: list[str] = []
    for lang in flt.languages[:3]:
        safe_lang = sanitize_search_term(lang)
        if safe_lang:
            qualifiers.append(f"language:{safe_lang}")

    stars = _stars_qualifier(flt.min_stars, flt.max_stars)
    if stars is not None:
        qualifiers.append(stars)

    if flt.pushed_after is not None and flt.pushed_before is not None:
        qualifiers.append(f"pushed:{flt.pushed_after.isoformat()}..{flt.pushed_before.isoformat()}")
    elif flt.pushed_after is not None:
        qualifiers.append(f"pushed:>={flt.pushed_after.isoformat()}")
    elif flt.pushed_before is not None:
        qualifiers.append(f"pushed:<={flt.pushed_before.isoformat()}")

    if flt.allow_archived is False:
        qualifiers.append("archived:false")
    elif flt.allow_archived is True:
        qualifiers.append("archived:true")

    if flt.allow_forks is False:
        qualifiers.append("fork:false")
    elif flt.allow_forks is True:
        qualifiers.append("fork:true")

    return qualifiers


def _replace_stars_qualifier(
    qualifiers: list[str], min_stars: int | None, max_stars: int | None
) -> list[str]:
    remaining = [item for item in qualifiers if not item.lower().startswith("stars:")]
    stars = _stars_qualifier(min_stars, max_stars)
    return [stars, *remaining] if stars is not None else remaining


def _force_archived_qualifier(qualifiers: list[str], archived: bool) -> list[str]:
    remaining = [item for item in qualifiers if not item.lower().startswith("archived:")]
    return [f"archived:{'true' if archived else 'false'}", *remaining]


def _reference_date(request: DiscoveryRequest) -> date:
    return request.reference_date or utc_now().date()


def _dormant_cutoff(request: DiscoveryRequest) -> date:
    return _reference_date(request) - timedelta(days=request.dormant_after_days)


def _with_dormant_cutoff(qualifiers: list[str], request: DiscoveryRequest) -> list[str]:
    """Add a bounded inactivity cutoff unless the caller supplied an explicit window."""
    if request.filters.pushed_before is not None:
        return qualifiers
    cutoff = _dormant_cutoff(request)
    pushed_after = request.filters.pushed_after
    if pushed_after is not None and pushed_after >= cutoff:
        return qualifiers
    return [*qualifiers, f"pushed:<{cutoff.isoformat()}"]


def _query(*parts: str) -> str:
    return " ".join(part for part in parts if part).strip()


def _append_unique(
    strategies: list[SearchStrategy],
    seen: set[tuple[str, str | None, str]],
    strategy: SearchStrategy,
) -> None:
    key = (strategy.query, strategy.sort, strategy.order)
    if strategy.query and key not in seen:
        seen.add(key)
        strategies.append(strategy)


def build_search_strategies(request: DiscoveryRequest) -> list[SearchStrategy]:
    """Construct bounded GitHub search strategies from a DiscoveryRequest.

    Revival intent biases discovery toward potentially dormant, archived, mature
    or historically adopted projects. Inactivity is only an ordering signal; it
    never establishes abandonment. Active intent preserves actively maintained
    repositories for alternative discovery.
    """
    if request.strategies:
        return list(request.strategies)

    if request.intent == DiscoveryIntent.EXPLICIT:
        return []

    # Explicit repository targets without a domain need no broad search.
    if request.target_repositories and not request.domain:
        return []

    objective = request.search_objective or request.objective
    # Linked research carries the original objective and the problem narrative
    # separately. Its domain label may only be a generic display headline.
    raw_topic = (
        research_query(request.search_objective, request.objective)
        if request.search_objective
        else request.domain or objective
    )
    sanitized_topic = sanitize_search_term(raw_topic)
    if not sanitized_topic:
        return []

    terms = _or_terms(sanitized_topic)
    topic_slug = _topic_slug(sanitized_topic)
    filters = request.filters
    base_qualifiers = _format_qualifier_filters(filters)
    strategies: list[SearchStrategy] = []
    seen: set[tuple[str, str | None, str]] = set()
    revival = request.intent in {DiscoveryIntent.REVIVAL, DiscoveryIntent.BROAD}

    if (prefs := request.preferences) and request.request_budget > 1:
        hints = [*prefs.domains[:1], *prefs.interests[:1]]
        if not filters.languages:
            hints.extend(prefs.languages[:1])
        safe = sanitize_search_term(" ".join(hint[:40] for hint in hints)).replace(":", " ")
        if safe.strip():
            qualifiers = (
                _with_dormant_cutoff(base_qualifiers, request)
                if request.intent == DiscoveryIntent.REVIVAL
                else base_qualifiers
            )
            variant = _query(sanitized_topic[:60], safe, *qualifiers)
            if len(variant) <= 256:
                _append_unique(
                    strategies,
                    seen,
                    SearchStrategy(
                        name="preferred_keywords",
                        kind=SearchStrategyKind.ACTIVE_REFERENCE
                        if request.intent == DiscoveryIntent.ACTIVE
                        else SearchStrategyKind.DOMAIN_KEYWORDS,
                        query=variant,
                        sort="updated",
                        order="asc" if request.intent == DiscoveryIntent.REVIVAL else "desc",
                        max_pages=1,
                        max_results=min(10, request.max_candidates),
                        rationale="Sample preferred keywords alongside broad searches.",
                    ),
                )
    if request.intent == DiscoveryIntent.ACTIVE:
        _append_unique(
            strategies,
            seen,
            SearchStrategy(
                name="active_domain_keywords",
                kind=SearchStrategyKind.ACTIVE_REFERENCE,
                query=_query(terms, *base_qualifiers),
                sort="updated",
                order="desc",
                max_pages=2,
                max_results=min(30, request.max_candidates * 2),
                rationale=(
                    "Find actively maintained repositories in the domain for alternative "
                    "and comparison research. This strategy makes no dormancy claim."
                ),
            ),
        )
        if topic_slug and len(topic_slug) <= 50:
            _append_unique(
                strategies,
                seen,
                SearchStrategy(
                    name="active_topic_tagged",
                    kind=SearchStrategyKind.ACTIVE_REFERENCE,
                    query=_query(f"topic:{topic_slug}", *base_qualifiers),
                    sort="updated",
                    order="desc",
                    max_pages=1,
                    max_results=min(20, request.max_candidates),
                    rationale=(
                        "Find actively updated repositories explicitly tagged with the topic."
                    ),
                ),
            )
        _append_unique(
            strategies,
            seen,
            SearchStrategy(
                name="active_historically_adopted",
                kind=SearchStrategyKind.ACTIVE_REFERENCE,
                query=_query(
                    terms,
                    *_replace_stars_qualifier(
                        base_qualifiers,
                        max(_ADOPTED_STAR_FLOOR, filters.min_stars or 0),
                        filters.max_stars,
                    ),
                ),
                sort="stars",
                order="desc",
                max_pages=1,
                max_results=min(20, request.max_candidates),
                rationale="Find widely adopted active references. Popularity is not revival value.",
            ),
        )
        return strategies

    if revival:
        dormant_qualifiers = (
            _with_dormant_cutoff(base_qualifiers, request)
            if request.intent == DiscoveryIntent.REVIVAL
            else base_qualifiers
        )
        _append_unique(
            strategies,
            seen,
            SearchStrategy(
                name="domain_keywords",
                kind=SearchStrategyKind.DOMAIN_KEYWORDS,
                query=_query(terms, *dormant_qualifiers),
                sort="updated",
                order="asc" if request.intent == DiscoveryIntent.REVIVAL else "desc",
                max_pages=2,
                max_results=min(30, request.max_candidates * 2),
                rationale=(
                    "Find domain-relevant repositories whose last push predates the bounded "
                    "inactivity cutoff. Inactivity is a discovery signal, not proof of abandonment."
                ),
            ),
        )
        if topic_slug and len(topic_slug) <= 50:
            _append_unique(
                strategies,
                seen,
                SearchStrategy(
                    name="topic_tagged",
                    kind=SearchStrategyKind.TOPIC_TAGGED,
                    query=_query(f"topic:{topic_slug}", *dormant_qualifiers),
                    sort="updated",
                    order="asc" if request.intent == DiscoveryIntent.REVIVAL else "desc",
                    max_pages=1,
                    max_results=min(20, request.max_candidates),
                    rationale=(
                        "Find domain-tagged repositories with reduced recent activity. "
                        "Topic ownership does not imply abandonment."
                    ),
                ),
            )

    if request.intent in {DiscoveryIntent.REVIVAL, DiscoveryIntent.BROAD}:
        if filters.allow_archived is not False:
            _append_unique(
                strategies,
                seen,
                SearchStrategy(
                    name="archived_repositories",
                    kind=SearchStrategyKind.ARCHIVED_REPOSITORIES,
                    query=_query(terms, *_force_archived_qualifier(base_qualifiers, True)),
                    sort="updated",
                    order="asc",
                    max_pages=1,
                    max_results=min(20, request.max_candidates),
                    rationale=(
                        "Find explicitly archived repositories. Archival is lifecycle evidence, "
                        "not evidence of remaining demand or revival value."
                    ),
                ),
            )

        mature_qualifiers = _replace_stars_qualifier(
            base_qualifiers, max(_MATURE_STAR_FLOOR, filters.min_stars or 0), filters.max_stars
        )
        if revival:
            mature_qualifiers = _with_dormant_cutoff(mature_qualifiers, request)
        _append_unique(
            strategies,
            seen,
            SearchStrategy(
                name="mature_low_activity",
                kind=SearchStrategyKind.MATURE_LOW_ACTIVITY,
                query=_query(terms, *mature_qualifiers),
                sort="stars",
                order="desc",
                max_pages=1,
                max_results=min(20, request.max_candidates),
                rationale=(
                    "Find mature projects with reduced maintenance activity. Lower activity "
                    "can indicate stability, not necessarily abandonment."
                ),
            ),
        )

        adopted_qualifiers = _replace_stars_qualifier(
            base_qualifiers, max(_ADOPTED_STAR_FLOOR, filters.min_stars or 0), filters.max_stars
        )
        _append_unique(
            strategies,
            seen,
            SearchStrategy(
                name="historically_adopted",
                kind=SearchStrategyKind.HISTORICALLY_ADOPTED,
                query=_query(terms, *adopted_qualifiers),
                sort="stars",
                order="desc",
                max_pages=1,
                max_results=min(20, request.max_candidates),
                rationale=(
                    "Find historically adopted projects, including active ones, for comparison. "
                    "Historical popularity alone does not establish revival value."
                ),
            ),
        )

        # Linked strategies already lead with the objective. Only standalone
        # domain searches need a separate objective-only variant.
        if request.search_objective:
            return strategies
        domain_tokens = {
            token.lower() for token in sanitize_search_term(request.domain or "").split()
        }
        objective_tokens = [
            token
            for token in sanitize_search_term(objective).split()
            if token.lower() not in domain_tokens
        ][:8]
        if len(objective_tokens) >= 2:
            objective_terms = _or_terms(" ".join(objective_tokens))
            _append_unique(
                strategies,
                seen,
                SearchStrategy(
                    name="dormant_domain_implementations",
                    kind=SearchStrategyKind.DORMANT_DOMAIN,
                    query=_query(
                        objective_terms,
                        *(
                            _with_dormant_cutoff(base_qualifiers, request)
                            if revival
                            else base_qualifiers
                        ),
                    ),
                    sort="updated",
                    order="asc" if revival else "desc",
                    max_pages=1,
                    max_results=min(20, request.max_candidates),
                    rationale=(
                        "Find domain-relevant dormant implementations using the investigation "
                        "objective rather than the broad domain label."
                    ),
                ),
            )

    return strategies
