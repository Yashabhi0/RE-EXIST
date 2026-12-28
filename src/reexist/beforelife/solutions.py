"""Existing solution discovery and AlternativeSolution normalization for BEFORELIFE."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from pydantic import AnyHttpUrl, Field, TypeAdapter

from reexist.beforelife.intelligence import BeforelifeIntelligenceGateway
from reexist.discovery.preferences import DiscoveryPreferences, exclusion
from reexist.intelligence.github import GitHubRepository
from reexist.models import (
    AlternativeSolution,
    ClaimEpistemicStatus,
    EvidenceRecord,
    EvidenceReliability,
    InvestigationError,
    MaintenanceStatus,
    PartialResultInfo,
    ReexistBaseModel,
    SolutionType,
    SourceType,
)
from reexist.tools.research import SearchRequest, WebSearchProvider, sanitize_untrusted_text

_URL_ADAPTER = TypeAdapter(AnyHttpUrl)


def _infer_repo_maintenance(
    repo: GitHubRepository,
    *,
    now: datetime,
) -> MaintenanceStatus:
    if repo.archived:
        return MaintenanceStatus.ARCHIVED
    if repo.pushed_at is None:
        return MaintenanceStatus.UNKNOWN
    age = now - repo.pushed_at
    if age <= timedelta(days=180):
        return MaintenanceStatus.ACTIVE
    if age <= timedelta(days=365):
        return MaintenanceStatus.LOW_ACTIVITY
    return MaintenanceStatus.POTENTIALLY_DORMANT


def _infer_solution_type(description: str, *, is_pypi: bool = False) -> SolutionType:
    lower = description.lower()
    if is_pypi or "library" in lower or "sdk" in lower or "framework" in lower:
        return SolutionType.LIBRARY_OR_FRAMEWORK
    if "cli" in lower or "command-line" in lower or "command line" in lower:
        return SolutionType.CLI_TOOL
    return SolutionType.OPEN_SOURCE


class SolutionDiscoveryResult(ReexistBaseModel):
    """Normalized existing solutions, supporting evidence, and provider diagnostics."""

    uncertainties: list[str] = Field(default_factory=list)
    solutions: list[AlternativeSolution] = Field(default_factory=list)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    errors: list[InvestigationError] = Field(default_factory=list)
    partial_info: PartialResultInfo = Field(default_factory=PartialResultInfo)


class SolutionDiscoveryService:
    """Discovers and normalizes existing OSS, PyPI, and commercial alternatives."""

    def __init__(
        self,
        *,
        intelligence: BeforelifeIntelligenceGateway | None = None,
        web_search: WebSearchProvider | None = None,
    ) -> None:
        self._intelligence = intelligence
        self._web_search = web_search

    async def discover(
        self,
        query: str,
        *,
        investigation_id: str,
        preferences: DiscoveryPreferences | None = None,
        language: str | None = None,
        candidate_packages: list[str] | None = None,
        max_results: int = 8,
        reference_time: datetime | None = None,
    ) -> SolutionDiscoveryResult:
        """Search GitHub, PyPI, and web search for existing solutions."""
        now = reference_time or datetime.now(UTC)
        solutions: list[AlternativeSolution] = []
        evidence: list[EvidenceRecord] = []
        errors: list[InvestigationError] = []
        completed_stages: list[str] = []
        incomplete_stages: list[str] = []
        uncertainties: list[str] = []
        seen_names: set[str] = set()

        # 1. GitHub Repository Search
        if self._intelligence is not None and self._intelligence.github is not None:
            repo_res, repo_errs = await self._intelligence.search_repositories(
                query,
                language=language,
                max_results=min(100, max_results * 2)
                if preferences
                and (preferences.excluded_domains or preferences.excluded_opportunities)
                else max_results,
            )
            errors.extend(repo_errs)
            if repo_res is not None:
                for repo in repo_res.items:
                    if len(solutions) >= max_results:
                        break
                    if preferences:
                        blocked, note = exclusion(
                            preferences,
                            repo.full_name,
                            f"{repo.name} {repo.description or ''}",
                            repo.topics,
                        )
                        if blocked:
                            continue
                        if note:
                            uncertainties.append(f"{repo.full_name}: {note}")
                    desc = (repo.description or repo.full_name).strip()
                    status = _infer_repo_maintenance(repo, now=now)
                    ev = EvidenceRecord(
                        evidence_id=f"ev-sol-{uuid4().hex[:10]}",
                        investigation_id=investigation_id,
                        source_url=_URL_ADAPTER.validate_python(str(repo.html_url)),
                        source_type=SourceType.GITHUB_REPO,
                        published_at=repo.pushed_at,
                        claim=f"Existing GitHub repository {repo.full_name} ({status.value}).",
                        extract=desc[:5000],
                        epistemic_status=ClaimEpistemicStatus.VERIFIED_OBSERVATION,
                        reliability=EvidenceReliability.HIGH,
                    )
                    evidence.append(ev)
                    strengths = [f"{repo.stargazers_count} GitHub stars"]
                    if repo.language:
                        strengths.append(f"Written in {repo.language}")
                    gaps: list[str] = []
                    if status in {
                        MaintenanceStatus.ARCHIVED,
                        MaintenanceStatus.POTENTIALLY_DORMANT,
                    }:
                        gaps.append(f"Repository appears {status.value.replace('_', ' ')}")
                    solutions.append(
                        AlternativeSolution(
                            name=repo.full_name,
                            url=ev.source_url,
                            maintenance_status=status,
                            solution_type=_infer_solution_type(desc),
                            pricing_summary="Open source",
                            summary=desc[:1000],
                            strengths=strengths,
                            gaps=gaps,
                            evidence_refs=[ev.to_reference("Existing repository alternative")],
                        )
                    )
                    seen_names.add(repo.name.lower())
                completed_stages.append("github_repositories")
            elif repo_errs:
                incomplete_stages.append("github_repositories")

        # 2. PyPI Package Metadata
        if self._intelligence is not None and self._intelligence.pypi is not None:
            for pkg_name in (candidate_packages or [])[:4]:
                pkg, pkg_errs = await self._intelligence.get_pypi_package(pkg_name)
                errors.extend(pkg_errs)
                if pkg is not None and pkg.name.lower() not in seen_names:
                    summary = (pkg.summary or f"PyPI package {pkg.name}").strip()
                    pkg_url = f"https://pypi.org/project/{pkg.name}/"
                    ev = EvidenceRecord(
                        evidence_id=f"ev-pypi-{uuid4().hex[:10]}",
                        investigation_id=investigation_id,
                        source_url=_URL_ADAPTER.validate_python(pkg_url),
                        source_type=SourceType.PYPI_PACKAGE,
                        claim=(
                            f"Published PyPI package {pkg.name} "
                            f"(version {pkg.version or 'unknown'})."
                        ),
                        extract=summary[:5000],
                        epistemic_status=ClaimEpistemicStatus.VERIFIED_OBSERVATION,
                        reliability=EvidenceReliability.HIGH,
                    )
                    evidence.append(ev)
                    strengths = ["Installable via PyPI"]
                    if pkg.requires_python:
                        strengths.append(f"requires-python {pkg.requires_python}")
                    solutions.append(
                        AlternativeSolution(
                            name=pkg.name,
                            url=ev.source_url,
                            maintenance_status=MaintenanceStatus.UNKNOWN,
                            solution_type=_infer_solution_type(summary, is_pypi=True),
                            pricing_summary="Open source / PyPI"
                            if not pkg.license
                            else f"License: {pkg.license[:100]}",
                            summary=summary[:1000],
                            strengths=strengths,
                            gaps=[],
                            evidence_refs=[ev.to_reference("Existing PyPI package")],
                        )
                    )
                    seen_names.add(pkg.name.lower())
            completed_stages.append("pypi_packages")

        # 3. Complementary Web Search for commercial/SaaS/other alternatives
        if self._web_search is not None:
            web_res = await self._web_search.search(
                SearchRequest(query=f"{query} existing tool alternative", max_results=5)
            )
            errors.extend(web_res.errors)
            for hit in web_res.hits:
                clean_title, _ = sanitize_untrusted_text(hit.title, max_chars=200)
                if clean_title.lower() in seen_names:
                    continue
                clean_snippet, _ = sanitize_untrusted_text(hit.snippet or hit.title, max_chars=1000)
                ev = EvidenceRecord(
                    evidence_id=f"ev-web-{uuid4().hex[:10]}",
                    investigation_id=investigation_id,
                    source_url=hit.url,
                    source_type=SourceType.WEB_PAGE,
                    retrieved_at=hit.retrieved_at,
                    claim=f"Web-discovered alternative: {clean_title}.",
                    extract=clean_snippet[:5000],
                    epistemic_status=ClaimEpistemicStatus.VERIFIED_OBSERVATION,
                    reliability=EvidenceReliability.MODERATE,
                )
                evidence.append(ev)
                sol_type = (
                    SolutionType.COMMERCIAL_SAAS
                    if any(
                        w in clean_snippet.lower()
                        for w in ("pricing", "saas", "enterprise", "plan")
                    )
                    else SolutionType.UNKNOWN
                )
                solutions.append(
                    AlternativeSolution(
                        name=clean_title,
                        url=hit.url,
                        maintenance_status=MaintenanceStatus.UNKNOWN,
                        solution_type=sol_type,
                        summary=clean_snippet[:1000],
                        strengths=[],
                        gaps=[],
                        evidence_refs=[ev.to_reference("Web-discovered alternative")],
                    )
                )
                seen_names.add(clean_title.lower())
            if web_res.errors:
                incomplete_stages.append("web_alternatives")
            else:
                completed_stages.append("web_alternatives")

        return SolutionDiscoveryResult(
            uncertainties=uncertainties,
            solutions=solutions[:max_results],
            evidence=evidence,
            errors=errors,
            partial_info=PartialResultInfo(
                is_partial=bool(errors or incomplete_stages),
                completed_stages=completed_stages,
                incomplete_stages=incomplete_stages,
                reason="Some alternative discovery sources failed."
                if (errors or incomplete_stages)
                else None,
            ),
        )
