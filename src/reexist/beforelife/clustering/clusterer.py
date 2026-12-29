"""Explainable deterministic problem clustering preserving source independence."""

from __future__ import annotations

from urllib.parse import urlparse

from pydantic import Field

from reexist.beforelife.clustering.deduplicator import (
    ObservationDeduplicator,
    normalize_tokens,
)
from reexist.beforelife.discovery.extractor import problem_sentence
from reexist.beforelife.discovery.models import ProblemObservation
from reexist.discovery.preferences import normalized
from reexist.models import ProblemCluster, ReexistBaseModel

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "app",
        "are",
        "as",
        "at",
        "be",
        "bug",
        "by",
        "can",
        "code",
        "developer",
        "developers",
        "do",
        "error",
        "errors",
        "for",
        "from",
        "have",
        "help",
        "how",
        "in",
        "into",
        "is",
        "issue",
        "issues",
        "it",
        "make",
        "more",
        "need",
        "not",
        "of",
        "on",
        "or",
        "problem",
        "problems",
        "python",
        "software",
        "some",
        "system",
        "that",
        "the",
        "them",
        "they",
        "this",
        "to",
        "tool",
        "tools",
        "use",
        "using",
        "want",
        "what",
        "when",
        "with",
        "workflow",
        "your",
    }
)


def query_alignment(objective: str, title: str, body: str) -> tuple[int, int]:
    """Rank title overlap first, then additional body coverage."""
    tokens = set(normalized(objective).split())
    terms = tokens - _STOPWORDS or tokens
    hits = terms.intersection(normalized(title).split())
    if not hits:
        # One term can be incidental. Require every meaningful term together
        # with an independent problem cue for a body-only match.
        meaningful = tokens - _STOPWORDS
        if len(meaningful) >= 2 and problem_sentence(body, meaningful):
            return (0, len(meaningful))
        return (0, 0)
    return len(hits), len((terms - hits).intersection(normalized(body).split()))


def _meaningful_tokens(obs: ProblemObservation) -> set[str]:
    raw = normalize_tokens(f"{obs.title} {obs.problem_description}")
    return {tok for tok in raw if len(tok) >= 3 and tok not in _STOPWORDS}


def _origin_key(obs: ProblemObservation) -> tuple[str, str]:
    meta = obs.source_evidence.metadata
    host = (urlparse(str(obs.source_evidence.source_url)).hostname or "").lower()
    community = (meta.community_or_repo if meta and meta.community_or_repo else host).lower()
    author = (meta.author_handle if meta and meta.author_handle else "").lower()
    if author:
        return (f"{obs.source_evidence.source_type.value}:{community}", author)
    return (obs.source_evidence.source_type.value, community or str(obs.source_evidence.source_url))


class ClusteredProblemGroup(ReexistBaseModel):
    """A ProblemCluster paired with its member observations and clustering uncertainty."""

    cluster: ProblemCluster
    observations: list[ProblemObservation] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)


class ProblemClusterer:
    """Groups related ProblemObservations using explainable token-overlap similarity."""

    def __init__(
        self,
        *,
        similarity_threshold: float = 0.20,
        min_shared_tokens: int = 2,
        deduplicator: ObservationDeduplicator | None = None,
    ) -> None:
        self._similarity_threshold = similarity_threshold
        self._min_shared_tokens = min_shared_tokens
        self._deduplicator = deduplicator or ObservationDeduplicator()

    def cluster(
        self, observations: list[ProblemObservation], *, objective: str = ""
    ) -> list[ClusteredProblemGroup]:
        """Deduplicate then group observations into ranked ClusteredProblemGroups."""
        if not observations:
            return []

        if objective:
            observations = sorted(
                observations,
                key=lambda obs: query_alignment(objective, obs.title, obs.problem_description),
                reverse=True,
            )
        dedup = self._deduplicator.deduplicate(observations)
        groups: list[tuple[list[ProblemObservation], set[str], list[float]]] = []

        for obs in dedup.unique_observations:
            tokens = _meaningful_tokens(obs)
            best_idx: int | None = None
            best_sim = 0.0

            for idx, (_members, anchor_tokens, _sims) in enumerate(groups):
                shared = tokens & anchor_tokens
                if len(shared) < self._min_shared_tokens:
                    continue
                denom = min(len(tokens), len(anchor_tokens))
                sim = len(shared) / denom if denom else 0.0
                if sim >= self._similarity_threshold and sim > best_sim:
                    best_sim = sim
                    best_idx = idx

            if best_idx is not None:
                members, anchor_tokens, sims = groups[best_idx]
                members.append(obs)
                anchor_tokens |= tokens
                sims.append(round(min(1.0, best_sim + 0.25), 3))
            else:
                groups.append(([obs], set(tokens), [1.0]))

        result: list[ClusteredProblemGroup] = []
        for members, _tokens, sims in groups:
            lead = members[0]
            dup_count = sum(len(dedup.duplicate_map.get(m.observation_id, [])) for m in members)
            origins = {_origin_key(m) for m in members}
            confidences = {
                m.observation_id: max(0.1, min(1.0, sim))
                for m, sim in zip(members, sims, strict=True)
            }
            uncertainties: list[str] = []
            if len(members) == 1:
                uncertainties.append("Single-report cluster; cross-source corroboration pending.")
            elif len(origins) < len(members):
                uncertainties.append(
                    "Multiple reports share an origin or author; independent count is lower."
                )

            terms = set(normalized(objective).split()) - _STOPWORDS
            statement = problem_sentence(lead.problem_description, terms) if terms else None
            summary = (
                f"Reported: {statement}"
                if statement
                else f"{len(members)} unique report(s) across {len(origins)} independent "
                "origin(s). Specific problem details remain unverified."
            )
            cluster = ProblemCluster(
                canonical_title=lead.title,
                summary=summary[:3000],
                member_problem_ids=[m.observation_id for m in members],
                membership_confidences=confidences,
                duplicate_count=dup_count,
                independent_source_count=max(1, len(origins)),
                representative_evidence_refs=[
                    m.source_evidence.to_reference("Cluster member evidence") for m in members[:5]
                ],
            )
            result.append(
                ClusteredProblemGroup(
                    cluster=cluster,
                    observations=members,
                    uncertainties=uncertainties,
                )
            )

        result.sort(
            key=lambda g: (
                query_alignment(
                    objective, g.cluster.canonical_title, g.observations[0].problem_description
                ),
                g.cluster.independent_source_count,
                len(g.observations),
            ),
            reverse=True,
        )
        return result
