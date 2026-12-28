"""Evidence-driven, budget-bounded problem discovery strategies for BEFORELIFE."""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from pydantic import AnyHttpUrl, TypeAdapter, ValidationError

from reexist.beforelife.discovery.models import (
    DiscoveryBatchResult,
    DiscoveryCandidate,
    DiscoveryStrategyKind,
)
from reexist.beforelife.intelligence import BeforelifeIntelligenceGateway
from reexist.discovery.preferences import exclusion, relevance, unique
from reexist.intelligence.github import GitHubClientError
from reexist.models import (
    ErrorSeverity,
    InvestigationError,
    InvestigationRequest,
    PartialResultInfo,
    SourceType,
)
from reexist.tools.budget import RequestBudgetExhaustedError
from reexist.tools.http import HttpTransportError, SharedHttpTransport
from reexist.tools.research import SearchRequest, WebSearchProvider

_URL_ADAPTER = TypeAdapter(AnyHttpUrl)
SleepFn = Callable[[float], Awaitable[None]]


def _sha256_text(*parts: str) -> str:
    joined = " ".join(part.strip().lower() for part in parts if part.strip())
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def _parse_unix_timestamp(raw: object) -> datetime | None:
    if isinstance(raw, (int, float)) and raw > 0:
        return datetime.fromtimestamp(float(raw), tz=UTC)
    return None


class HackerNewsForumAdapter:
    """Bounded Hacker News Algolia Search adapter using SharedHttpTransport."""

    _ENDPOINT = "https://hn.algolia.com/api/v1/search"

    def __init__(self, transport: SharedHttpTransport) -> None:
        self._transport = transport

    async def search(
        self,
        query: str,
        *,
        max_results: int = 10,
    ) -> tuple[list[DiscoveryCandidate], list[InvestigationError]]:
        """Query HN Algolia stories/Ask HN and return DiscoveryCandidates."""
        try:
            payload = await self._transport.get_json(
                self._ENDPOINT,
                params={"query": query, "tags": "story", "hitsPerPage": max_results},
                component="beforelife.discovery.hackernews",
            )
        except (HttpTransportError, RequestBudgetExhaustedError) as exc:
            return [], [
                InvestigationError(
                    code=exc.code,
                    message=str(exc),
                    component="beforelife.discovery.hackernews",
                    severity=ErrorSeverity.RECOVERABLE,
                    retryable=exc.retryable,
                )
            ]

        if not isinstance(payload, dict):
            return [], []
        hits = payload.get("hits", [])
        if not isinstance(hits, list):
            return [], []

        candidates: list[DiscoveryCandidate] = []
        for hit in hits[:max_results]:
            if not isinstance(hit, dict):
                continue
            object_id = str(hit.get("objectID") or "").strip()
            title = str(hit.get("title") or "").strip()
            if not title or not object_id:
                continue
            raw_url = str(
                hit.get("url") or f"https://news.ycombinator.com/item?id={object_id}"
            ).strip()
            story_text = str(hit.get("story_text") or "").strip()
            try:
                url = _URL_ADAPTER.validate_python(raw_url)
            except Exception:
                url = _URL_ADAPTER.validate_python(
                    f"https://news.ycombinator.com/item?id={object_id}"
                )
            points = hit.get("points")
            num_comments = hit.get("num_comments")
            candidates.append(
                DiscoveryCandidate(
                    candidate_id=f"hn-{object_id}",
                    strategy=DiscoveryStrategyKind.TECHNICAL_FORUM,
                    title=title[:500],
                    raw_text=story_text[:10_000] or title[:500],
                    source_url=url,
                    source_type=SourceType.FORUM,
                    community_or_repo="Hacker News",
                    author_handle=str(hit.get("author") or "")[:120] or None,
                    published_at=_parse_unix_timestamp(hit.get("created_at_i")),
                    engagement_score=int(points) if isinstance(points, int) and points >= 0 else 0,
                    comment_count=(
                        int(num_comments)
                        if isinstance(num_comments, int) and num_comments >= 0
                        else 0
                    ),
                    content_hash=_sha256_text(title, story_text),
                )
            )
        return candidates, []


class StackExchangeForumAdapter:
    """Bounded Stack Exchange v2.3 search adapter honoring `backoff` directives."""

    _ENDPOINT = "https://api.stackexchange.com/2.3/search/advanced"

    def __init__(
        self,
        transport: SharedHttpTransport,
        *,
        site: str = "stackoverflow",
        sleep_fn: SleepFn = asyncio.sleep,
    ) -> None:
        self._transport = transport
        self._site = site
        self._sleep_fn = sleep_fn
        self._last_backoff_seconds: float = 0.0

    @property
    def last_backoff_seconds(self) -> float:
        """Most recent `backoff` seconds requested by Stack Exchange."""
        return self._last_backoff_seconds

    async def search(
        self,
        query: str,
        *,
        tagged: str | None = None,
        max_results: int = 10,
    ) -> tuple[list[DiscoveryCandidate], list[InvestigationError]]:
        """Query Stack Exchange /search/advanced and normalize questions."""
        params: dict[str, Any] = {
            "order": "desc",
            "sort": "votes",
            "q": query,
            "site": self._site,
            "pagesize": min(50, max_results),
        }
        if tagged:
            params["tagged"] = tagged

        try:
            payload = await self._transport.get_json(
                self._ENDPOINT,
                params=params,
                component="beforelife.discovery.stackexchange",
            )
        except (HttpTransportError, RequestBudgetExhaustedError) as exc:
            return [], [
                InvestigationError(
                    code=exc.code,
                    message=str(exc),
                    component="beforelife.discovery.stackexchange",
                    severity=ErrorSeverity.RECOVERABLE,
                    retryable=exc.retryable,
                )
            ]

        if not isinstance(payload, dict):
            return [], []
        backoff = payload.get("backoff")
        if isinstance(backoff, (int, float)) and backoff > 0:
            self._last_backoff_seconds = float(backoff)
            await self._sleep_fn(min(30.0, float(backoff)))

        items = payload.get("items", [])
        if not isinstance(items, list):
            return [], []

        candidates: list[DiscoveryCandidate] = []
        for item in items[:max_results]:
            if not isinstance(item, dict):
                continue
            q_id = item.get("question_id")
            title = str(item.get("title") or "").strip()
            link = str(item.get("link") or "").strip()
            if not title or not link or q_id is None:
                continue
            try:
                url = _URL_ADAPTER.validate_python(link)
            except Exception:
                continue
            score = item.get("score")
            answer_count = item.get("answer_count")
            raw_owner = item.get("owner")
            owner: dict[str, Any] = raw_owner if isinstance(raw_owner, dict) else {}
            tags = [str(t) for t in item.get("tags", []) if isinstance(t, str)]
            body_excerpt = str(item.get("body_markdown") or item.get("body") or title).strip()
            candidates.append(
                DiscoveryCandidate(
                    candidate_id=f"se-{self._site}-{q_id}",
                    strategy=DiscoveryStrategyKind.TECHNICAL_FORUM,
                    title=title[:500],
                    raw_text=body_excerpt[:10_000],
                    source_url=url,
                    source_type=SourceType.FORUM,
                    community_or_repo=self._site,
                    author_handle=str(owner.get("display_name") or "")[:120] or None,
                    published_at=_parse_unix_timestamp(item.get("creation_date")),
                    engagement_score=int(score) if isinstance(score, int) and score >= 0 else 0,
                    comment_count=(
                        int(answer_count)
                        if isinstance(answer_count, int) and answer_count >= 0
                        else 0
                    ),
                    content_hash=_sha256_text(title, body_excerpt),
                    labels=tags,
                )
            )
        return candidates, []


class BeforelifeDiscoveryService:
    """Orchestrates bounded multi-source discovery strategies for BEFORELIFE."""

    def __init__(
        self,
        *,
        intelligence: BeforelifeIntelligenceGateway | None = None,
        hackernews: HackerNewsForumAdapter | None = None,
        stackexchange: StackExchangeForumAdapter | None = None,
        web_search: WebSearchProvider | None = None,
    ) -> None:
        self._intelligence = intelligence
        self._hackernews = hackernews
        self._stackexchange = stackexchange
        self._web_search = web_search

    async def discover(self, request: InvestigationRequest) -> DiscoveryBatchResult:
        """Execute bounded discovery strategies and preserve partial findings."""
        candidates: list[DiscoveryCandidate] = []
        errors: list[InvestigationError] = []
        completed_stages: list[str] = []
        incomplete_stages: list[str] = []
        budget_exhausted = False

        max_per_source = max(2, min(15, request.budget.max_candidates))
        language = request.languages[0] if request.languages else None
        query = request.objective
        prefs = request.preferences
        variants = [query]
        if prefs:
            for term in unique(prefs.domains[:1] + prefs.interests[:2]):
                if term.casefold() not in query.casefold() and ":" not in term:
                    variant = f"{query} {term[:60]}"
                    if len(variant) <= 256:
                        variants.append(variant)
        variants = variants[:3]

        # 1. GitHub Issues (general + feature requests + documentation gaps)
        if self._intelligence is not None and self._intelligence.github is not None:
            for index, (strategy, labels) in enumerate(
                (
                    (DiscoveryStrategyKind.GITHUB_ISSUE, None),
                    (DiscoveryStrategyKind.FEATURE_REQUEST, ["enhancement"]),
                    (DiscoveryStrategyKind.DOCUMENTATION_GAP, ["documentation"]),
                )
            ):
                res = await self._intelligence.search_issues(
                    variants[index % len(variants)],
                    repository=request.target_repository,
                    language=language,
                    labels=labels,
                    max_results=max_per_source,
                )
                for hit in res.items:
                    body = (hit.body or hit.title).strip()
                    candidates.append(
                        DiscoveryCandidate(
                            candidate_id=f"gh-issue-{hit.id}",
                            strategy=strategy,
                            title=hit.title[:500],
                            raw_text=body[:10_000],
                            source_url=_URL_ADAPTER.validate_python(str(hit.html_url)),
                            source_type=SourceType.GITHUB_ISSUE,
                            community_or_repo=hit.repository,
                            labels=hit.labels,
                            published_at=hit.created_at,
                            retrieved_at=hit.retrieved_at,
                            comment_count=hit.comments,
                            content_hash=_sha256_text(hit.title, body),
                        )
                    )
                if res.errors:
                    errors.extend(res.errors)
                    if any("BUDGET_EXHAUSTED" in err.code for err in res.errors):
                        budget_exhausted = True
                        incomplete_stages.append(strategy.value)
                        break
            else:
                completed_stages.append("github_issues")

            # 2. GitHub Discussions when target repository is specified
            if request.target_repository and not budget_exhausted:
                disc_page = await self._intelligence.list_discussions(
                    request.target_repository, page_size=max_per_source
                )
                for disc in disc_page.items:
                    body = (disc.body or disc.title).strip()
                    candidates.append(
                        DiscoveryCandidate(
                            candidate_id=f"gh-disc-{disc.id}",
                            strategy=DiscoveryStrategyKind.GITHUB_DISCUSSION,
                            title=disc.title[:500],
                            raw_text=body[:10_000],
                            source_url=_URL_ADAPTER.validate_python(str(disc.url)),
                            source_type=SourceType.GITHUB_DISCUSSION,
                            community_or_repo=request.target_repository,
                            published_at=disc.created_at,
                            retrieved_at=disc_page.retrieved_at or datetime.now(UTC),
                            content_hash=_sha256_text(disc.title, body),
                        )
                    )
                if disc_page.availability == "available":
                    completed_stages.append("github_discussions")

        # 3. Hacker News technical forum
        if self._hackernews is not None and not budget_exhausted:
            hn_items, hn_errs = await self._hackernews.search(query, max_results=max_per_source)
            candidates.extend(hn_items)
            errors.extend(hn_errs)
            if any("BUDGET_EXHAUSTED" in err.code for err in hn_errs):
                budget_exhausted = True
                incomplete_stages.append("hackernews")
            elif hn_errs:
                incomplete_stages.append("hackernews")
            else:
                completed_stages.append("hackernews")

        # 4. Stack Exchange technical forum
        if self._stackexchange is not None and not budget_exhausted:
            se_items, se_errs = await self._stackexchange.search(
                query,
                tagged=language or (prefs.languages[0] if prefs and prefs.languages else None),
                max_results=max_per_source,
            )
            candidates.extend(se_items)
            errors.extend(se_errs)
            if any("BUDGET_EXHAUSTED" in err.code for err in se_errs):
                budget_exhausted = True
                incomplete_stages.append("stackexchange")
            elif se_errs:
                incomplete_stages.append("stackexchange")
            else:
                completed_stages.append("stackexchange")

        # 5. Complementary Web Search (workflow frustrations)
        if self._web_search is not None and not budget_exhausted:
            web_res = await self._web_search.search(
                SearchRequest(query=f"{query} workaround problem", max_results=max_per_source)
            )
            for web_hit in web_res.hits:
                candidates.append(
                    DiscoveryCandidate(
                        candidate_id=f"web-{_sha256_text(str(web_hit.url))[:16]}",
                        strategy=DiscoveryStrategyKind.WORKFLOW_FRUSTRATION,
                        title=web_hit.title[:500],
                        raw_text=web_hit.snippet[:10_000] or web_hit.title[:500],
                        source_url=web_hit.url,
                        source_type=SourceType.WEB_PAGE,
                        community_or_repo=web_hit.source_provider,
                        retrieved_at=web_hit.retrieved_at,
                        content_hash=_sha256_text(web_hit.title, web_hit.snippet),
                    )
                )
            errors.extend(web_res.errors)
            if web_res.partial_info.budget_exhausted:
                budget_exhausted = True
                incomplete_stages.append("web_search")
            elif web_res.errors:
                incomplete_stages.append("web_search")
            else:
                completed_stages.append("web_search")

        notes: dict[str, list[str]] = {}
        if prefs and prefs.model_dump(exclude_defaults=True):
            ranked = []
            # Resolve only after all source searches, within the same GitHub allocation.
            topics_by_repo: dict[str, list[str] | None] = {}
            github = self._intelligence.github if self._intelligence else None
            seen_ids: set[str] = set()
            for item in candidates:
                if item.candidate_id in seen_ids:
                    continue
                seen_ids.add(item.candidate_id)
                content = f"{item.title} {item.raw_text}"
                slug = item.community_or_repo or ""
                topics = item.labels
                unavailable = False
                if item.source_type in (SourceType.GITHUB_ISSUE, SourceType.GITHUB_DISCUSSION):
                    topics = []
                    if prefs.excluded_domains and not exclusion(prefs, slug, "", [])[0]:
                        key = slug.casefold()
                        if key not in topics_by_repo:
                            resolved = None
                            if (
                                github
                                and github.remaining_budget > 0
                                and len(topics_by_repo) < max_per_source
                            ):
                                try:
                                    resolved = (await github.get_repository(slug)).topics
                                except (
                                    GitHubClientError,
                                    ValidationError,
                                    RequestBudgetExhaustedError,
                                ):
                                    resolved = None
                            topics_by_repo[key] = resolved
                        unavailable = topics_by_repo[key] is None
                        topics = topics_by_repo[key] or []
                blocked, note = exclusion(
                    prefs,
                    slug,
                    content,
                    topics,
                    repository_topics=item.source_type
                    in (SourceType.GITHUB_ISSUE, SourceType.GITHUB_DISCUSSION),
                )
                if unavailable:
                    note = "Domain exclusion unknown: repository topics unavailable."
                if blocked or item.title.casefold() in {
                    v.casefold() for v in prefs.excluded_opportunities
                }:
                    notes[item.candidate_id] = [
                        note if blocked else "Excluded by explicit opportunity constraint"
                    ]
                    continue
                points, reasons = relevance(prefs, content, tags=item.labels)
                if note:
                    reasons.append(note)
                ranked.append((points, item, reasons))
            ranked.sort(key=lambda pair: -pair[0])
            candidates = [item for _, item, _ in ranked]
            notes = {item.candidate_id: reasons for _, item, reasons in ranked if reasons} | notes
        return DiscoveryBatchResult(
            preference_reasons=notes,
            candidates=candidates,
            errors=errors,
            partial_info=PartialResultInfo(
                is_partial=bool(errors or incomplete_stages),
                completed_stages=completed_stages,
                incomplete_stages=incomplete_stages,
                reason="One or more discovery providers failed or hit budget."
                if (errors or incomplete_stages)
                else None,
                budget_exhausted=budget_exhausted,
            ),
        )
