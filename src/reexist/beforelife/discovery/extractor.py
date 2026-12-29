"""Deterministic extraction of source-backed ProblemObservations from candidates."""

from __future__ import annotations

import re
from uuid import uuid4

from reexist.beforelife.discovery.models import (
    DiscoveryCandidate,
    DiscoveryStrategyKind,
    ProblemObservation,
)
from reexist.discovery.preferences import normalized
from reexist.models import (
    ClaimEpistemicStatus,
    EvidenceRecord,
    EvidenceReliability,
    ProblemSeverity,
    SourceType,
)
from reexist.tools.research import sanitize_untrusted_text

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_WORKAROUND_CUES = (
    "workaround",
    "currently have to",
    "manual script",
    "bash script",
    "shell script",
    "for now we",
    "instead we",
    "hack",
)
_CONSEQUENCE_CUES = (
    "fails",
    "broken",
    "blocked",
    "crash",
    "error",
    "lose hours",
    "wasted",
    "slow",
    "incompatible",
    "drift",
)


def problem_sentence(body: str, terms: set[str]) -> str | None:
    """Return the corroborating sentence from the bounded source extract."""
    cleaned, _ = sanitize_untrusted_text(body, max_chars=2400)
    for sentence in _SENTENCE_SPLIT_RE.split(cleaned):
        words = normalized(sentence)
        if terms.issubset(words.split()) and any(
            cue not in terms and f" {cue} " in f" {words} "
            for cue in _CONSEQUENCE_CUES + _WORKAROUND_CUES
        ):
            return sentence.strip()
    return None


def assess_reliability(candidate: DiscoveryCandidate) -> EvidenceReliability:
    if candidate.source_type in {SourceType.GITHUB_ISSUE, SourceType.GITHUB_DISCUSSION}:
        return EvidenceReliability.HIGH
    if candidate.source_type == SourceType.FORUM:
        return (
            EvidenceReliability.HIGH
            if (candidate.engagement_score or 0) >= 10 or (candidate.comment_count or 0) >= 3
            else EvidenceReliability.MODERATE
        )
    return (
        EvidenceReliability.MODERATE if len(candidate.raw_text) >= 60 else EvidenceReliability.LOW
    )


def _infer_severity(text_lower: str) -> ProblemSeverity:
    if any(cue in text_lower for cue in ("crash", "data loss", "security", "blocked", "blocker")):
        return ProblemSeverity.HIGH
    if any(cue in text_lower for cue in ("fails", "broken", "error", "lose hours", "incompatible")):
        return ProblemSeverity.MEDIUM
    if any(cue in text_lower for cue in ("annoying", "minor", "nice to have")):
        return ProblemSeverity.LOW
    return ProblemSeverity.UNKNOWN


def _infer_workflow(candidate: DiscoveryCandidate, text_lower: str) -> str | None:
    if "ci" in text_lower or "pipeline" in text_lower or "github actions" in text_lower:
        return "CI/CD pipeline execution"
    if "lockfile" in text_lower or "install" in text_lower or "packaging" in text_lower:
        return "Dependency and environment setup"
    if candidate.strategy == DiscoveryStrategyKind.DOCUMENTATION_GAP:
        return "Developer onboarding and documentation lookup"
    return None


class ObservationExtractor:
    """Normalizes DiscoveryCandidates into ProblemObservations without LLM fabrication."""

    def extract_one(
        self,
        candidate: DiscoveryCandidate,
        *,
        investigation_id: str,
    ) -> ProblemObservation:
        """Extract a structured, source-backed ProblemObservation from one candidate."""
        cleaned_title, _ = sanitize_untrusted_text(candidate.title, max_chars=250)
        cleaned_body, truncated = sanitize_untrusted_text(
            candidate.raw_text or candidate.title, max_chars=2400
        )
        if len(cleaned_title) < 3:
            cleaned_title = f"Reported issue ({candidate.source_type.value})"
        if len(cleaned_body) < 10:
            cleaned_body = f"{cleaned_title}: {cleaned_body}".strip()
        if len(cleaned_body) < 10:
            cleaned_body = f"Observed problem report: {cleaned_title}"

        sentences = [
            s.strip() for s in _SENTENCE_SPLIT_RE.split(cleaned_body) if len(s.strip()) >= 8
        ]
        workarounds = [
            s[:300] for s in sentences if any(cue in s.lower() for cue in _WORKAROUND_CUES)
        ][:3]
        consequences = [
            s[:300] for s in sentences if any(cue in s.lower() for cue in _CONSEQUENCE_CUES)
        ][:3]

        text_lower = f"{cleaned_title} {cleaned_body}".lower()
        severity = _infer_severity(text_lower)
        workflow = _infer_workflow(candidate, text_lower)

        uncertainties: list[str] = []
        if candidate.published_at is None:
            uncertainties.append("Publication timestamp unavailable from source.")
        if severity == ProblemSeverity.UNKNOWN:
            uncertainties.append("Problem severity not explicitly established in source text.")
        if truncated:
            uncertainties.append("Source text truncated to bounded extract length.")
        if not candidate.raw_text or candidate.raw_text.strip() == candidate.title.strip():
            uncertainties.append("Only title/headline available without detailed body.")

        evidence = EvidenceRecord(
            evidence_id=f"ev-{uuid4().hex[:12]}",
            investigation_id=investigation_id,
            source_url=candidate.source_url,
            source_type=candidate.source_type,
            retrieved_at=candidate.retrieved_at,
            published_at=candidate.published_at,
            claim=cleaned_title,
            extract=cleaned_body[:5000],
            epistemic_status=ClaimEpistemicStatus.VERIFIED_OBSERVATION,
            reliability=assess_reliability(candidate),
            metadata=candidate.to_source_metadata(),
        )

        relevant_users = (
            f"Contributors/users in {candidate.community_or_repo}"
            if candidate.community_or_repo
            else None
        )

        return ProblemObservation(
            strategy=candidate.strategy,
            title=cleaned_title,
            problem_description=cleaned_body[:2500],
            affected_workflow=workflow,
            relevant_users=relevant_users,
            source_evidence=evidence,
            reported_consequences=consequences,
            existing_workarounds=workarounds,
            severity=severity,
            published_at=candidate.published_at,
            retrieved_at=candidate.retrieved_at,
            uncertainties=uncertainties,
            is_model_interpretation=False,
        )

    def extract_many(
        self,
        candidates: list[DiscoveryCandidate],
        *,
        investigation_id: str,
    ) -> list[ProblemObservation]:
        """Normalize a batch of DiscoveryCandidates into ProblemObservations."""
        return [self.extract_one(c, investigation_id=investigation_id) for c in candidates]
