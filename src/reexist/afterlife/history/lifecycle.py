"""Extraction of project purpose and explicit lifecycle statements."""

from __future__ import annotations

import re
from enum import StrEnum

from pydantic import AnyHttpUrl, Field

from reexist.intelligence.github import (
    GitHubFileContent,
    GitHubIssue,
    GitHubRelease,
    GitHubRepository,
)
from reexist.models import ClaimEpistemicStatus, ReexistBaseModel

_PURPOSE_HEADING_RE = re.compile(r"^#{1,3}\s+.*$", re.MULTILINE)
_DISCONTINUATION_LINE_RE = re.compile(
    r"([^\n.]*(?:no longer maintained|unmaintained|deprecated|discontinued|"
    r"moved to|replaced by|superseded by|feature[- ]complete|maintenance[- ]only)"
    r"(?:[^\n.]|\.(?=\S))*\.?)",
    re.IGNORECASE,
)


class LifecycleStatementKind(StrEnum):
    """Category of extracted project purpose or lifecycle statement."""

    PURPOSE = "purpose"
    DISCONTINUATION = "discontinuation"
    SUCCESSOR = "successor"
    STABILITY = "stability"


class LifecycleExtract(ReexistBaseModel):
    """Traceable text extract from repository documentation or maintainer issues."""

    kind: LifecycleStatementKind
    epistemic_status: ClaimEpistemicStatus = Field(
        default=ClaimEpistemicStatus.VERIFIED_OBSERVATION
    )
    source_url: AnyHttpUrl
    source_label: str = Field(min_length=1, max_length=100)
    extract: str = Field(min_length=1, max_length=1000)


class ProjectLifecycleSummary(ReexistBaseModel):
    """Structured summary of stated project purpose and lifecycle evidence."""

    repository: str = Field(min_length=3)
    stated_purpose: str | None = Field(default=None, max_length=1000)
    purpose_extracts: list[LifecycleExtract] = Field(default_factory=list)
    lifecycle_extracts: list[LifecycleExtract] = Field(default_factory=list)
    abandonment_cause_stated: str | None = Field(default=None, max_length=500)
    unknowns: list[str] = Field(default_factory=list)


def _extract_readme_summary(text: str) -> str | None:
    """Extract the first non-heading, non-badge paragraph from a README."""
    paragraphs: list[str] = []
    current: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        if line.startswith("#") or line.startswith("[![") or line.startswith("!["):
            continue
        current.append(line)
    if current:
        paragraphs.append(" ".join(current))
    for para in paragraphs:
        cleaned = _PURPOSE_HEADING_RE.sub("", para).strip()
        if len(cleaned) >= 15:
            return cleaned[:600]
    return None


def _classify_statement_kind(quote: str) -> LifecycleStatementKind:
    lower = quote.lower()
    if any(kw in lower for kw in ("moved to", "replaced by", "superseded by")):
        return LifecycleStatementKind.SUCCESSOR
    if any(kw in lower for kw in ("feature-complete", "feature complete", "maintenance-only")):
        return LifecycleStatementKind.STABILITY
    return LifecycleStatementKind.DISCONTINUATION


def extract_project_lifecycle(
    repo: GitHubRepository | None,
    *,
    repository_name: str,
    readme: GitHubFileContent | None = None,
    releases: list[GitHubRelease] | None = None,
    issues: list[GitHubIssue] | None = None,
) -> ProjectLifecycleSummary:
    """Extract stated purpose and lifecycle statements without inventing causes."""
    target_name = repo.full_name if repo is not None else repository_name
    repo_url = (
        repo.html_url if repo is not None else AnyHttpUrl(f"https://github.com/{target_name}")
    )
    purpose_extracts: list[LifecycleExtract] = []
    lifecycle_extracts: list[LifecycleExtract] = []
    unknowns: list[str] = []

    if repo is not None and repo.description:
        purpose_extracts.append(
            LifecycleExtract(
                kind=LifecycleStatementKind.PURPOSE,
                source_url=repo.html_url,
                source_label="repository_description",
                extract=repo.description[:600],
            )
        )

    if readme is not None and readme.decoded_text:
        readme_url = readme.html_url or repo_url
        if summary := _extract_readme_summary(readme.decoded_text):
            purpose_extracts.append(
                LifecycleExtract(
                    kind=LifecycleStatementKind.PURPOSE,
                    source_url=readme_url,
                    source_label="readme",
                    extract=summary,
                )
            )
        for match in _DISCONTINUATION_LINE_RE.finditer(readme.decoded_text):
            quote = match.group(1).strip()
            if quote:
                lifecycle_extracts.append(
                    LifecycleExtract(
                        kind=_classify_statement_kind(quote),
                        source_url=readme_url,
                        source_label="readme",
                        extract=quote[:600],
                    )
                )
    else:
        unknowns.append("README text was not available for purpose/lifecycle extraction.")

    for rel in (releases or [])[:10]:
        if rel.confirmed_publication is not None and rel.body:
            for match in _DISCONTINUATION_LINE_RE.finditer(rel.body):
                quote = match.group(1).strip()
                if quote:
                    lifecycle_extracts.append(
                        LifecycleExtract(
                            kind=_classify_statement_kind(quote),
                            source_url=rel.html_url,
                            source_label=f"release:{rel.tag_name}",
                            extract=quote[:600],
                        )
                    )

    owner_login = repo.owner.lower() if repo is not None else ""
    if issues is not None and owner_login:
        for issue in issues:
            if issue.user and issue.user.login.lower() == owner_login:
                text = f"{issue.title}. {issue.body or ''}"
                for match in _DISCONTINUATION_LINE_RE.finditer(text):
                    quote = match.group(1).strip()
                    if quote:
                        lifecycle_extracts.append(
                            LifecycleExtract(
                                kind=_classify_statement_kind(quote),
                                source_url=issue.html_url,
                                source_label=f"maintainer_issue:#{issue.number}",
                                extract=quote[:600],
                            )
                        )

    stated_purpose = purpose_extracts[0].extract if purpose_extracts else None
    if not stated_purpose:
        unknowns.append("Project purpose could not be verified from description or README.")
    if not lifecycle_extracts:
        unknowns.append("No explicit maintainer statement explaining lifecycle status or cause.")

    return ProjectLifecycleSummary(
        repository=target_name,
        stated_purpose=stated_purpose,
        purpose_extracts=purpose_extracts,
        lifecycle_extracts=lifecycle_extracts,
        abandonment_cause_stated=None,
        unknowns=unknowns,
    )
