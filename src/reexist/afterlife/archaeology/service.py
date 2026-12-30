"""Bounded, read-only technical archaeology service."""

from __future__ import annotations

import asyncio
from hashlib import sha256

from pydantic import AnyUrl, Field, ValidationError

from reexist.afterlife.archaeology.manifests import ParsedManifest, parse_manifest_file
from reexist.afterlife.archaeology.planner import (
    InspectionPlan,
    StaticInspectionBudget,
    plan_static_inspection,
)
from reexist.afterlife.archaeology.python_ast import PythonFileAnalysis, analyze_python_source
from reexist.afterlife.archaeology.structure import (
    RepositoryStructure,
    analyze_repository_structure,
)
from reexist.afterlife.archaeology.testing_ci import TestAndCIAssessment, assess_testing_and_ci
from reexist.intelligence.github import (
    GitHubClient,
    GitHubClientError,
    GitHubResponseError,
    GitHubTree,
    to_investigation_error,
)
from reexist.models import (
    ClaimEpistemicStatus,
    EvidenceRecord,
    EvidenceReference,
    EvidenceReliability,
    InvestigationError,
    PartialResultInfo,
    ReexistBaseModel,
    Risk,
    RiskSeverity,
    SourceType,
)


class TechnicalArchaeologyAssessment(ReexistBaseModel):
    """Structured read-only technical archaeology findings for a repository."""

    repository: str = Field(min_length=3)
    commit_sha: str | None = Field(default=None)
    tree_sha: str | None = Field(default=None)
    structure: RepositoryStructure | None = Field(default=None)
    plan: InspectionPlan | None = Field(default=None)
    manifests: list[ParsedManifest] = Field(default_factory=list)
    python_files: list[PythonFileAnalysis] = Field(default_factory=list)
    testing_ci: TestAndCIAssessment | None = Field(default=None)
    technical_risks: list[Risk] = Field(default_factory=list)
    inspected_files_count: int = Field(default=0, ge=0)
    inspected_bytes_count: int = Field(default=0, ge=0)
    unsupported_files: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    errors: list[InvestigationError] = Field(default_factory=list)
    partial_info: PartialResultInfo = Field(default_factory=PartialResultInfo)

    @property
    def inspection_complete(self) -> bool:
        """Whether the planned static scope was covered, not whether tests passed."""
        return (
            self.structure is not None
            and self.structure.tree_truncated is False
            and not self.structure.unsupported_entry_types
            and not self.partial_info.is_partial
            and not self.errors
            and not self.unsupported_files
        )


class TechnicalArchaeologyService:
    """Executes bounded, read-only static archaeology via GitHubClient."""

    def __init__(self, client: GitHubClient) -> None:
        self._client = client

    async def inspect(
        self,
        full_name: str,
        *,
        investigation_id: str,
        ref: str = "HEAD",
        commit_sha: str | None = None,
        budget: StaticInspectionBudget | None = None,
    ) -> TechnicalArchaeologyAssessment:
        """Inspect repository structure, manifests, Python ASTs, and test/CI config."""
        cfg = budget or StaticInspectionBudget()
        content_ref = commit_sha or ref
        errors: list[InvestigationError] = []
        unknowns: list[str] = []
        evidence: list[EvidenceRecord] = []
        risks: list[Risk] = []

        tree: GitHubTree | None = None
        try:
            tree = await self._client.get_repository_tree(
                full_name, ref=content_ref, recursive=True
            )
        except asyncio.CancelledError:
            raise
        except (GitHubClientError, ValidationError, ValueError) as exc:
            # A malformed page may contain many errors. Keep the diagnostic bounded.
            error = (
                GitHubResponseError("GitHub returned invalid repository tree metadata.")
                if isinstance(exc, ValidationError)
                else exc
            )
            errors.append(to_investigation_error(error, component="afterlife.archaeology.tree"))
            unknowns.append("Repository file tree could not be retrieved.")
            return TechnicalArchaeologyAssessment(
                repository=full_name,
                unknowns=unknowns,
                errors=errors,
                partial_info=PartialResultInfo(
                    is_partial=True,
                    incomplete_stages=["repository_tree"],
                    reason="Failed to retrieve git tree.",
                ),
            )

        structure = analyze_repository_structure(tree)
        plan = plan_static_inspection(tree, repository=full_name, budget=cfg)
        tree_url = tree.url or f"https://api.github.com/repos/{full_name}/git/trees/{content_ref}"
        tree_identity = f"{full_name}:{tree.sha}:{content_ref}"
        evidence.append(
            EvidenceRecord(
                evidence_id=f"arch-tree-{sha256(tree_identity.encode()).hexdigest()}",
                investigation_id=investigation_id,
                source_url=AnyUrl(str(tree_url)),
                source_type=SourceType.GITHUB_REPO,
                claim=f"GitHub returned a repository tree for {full_name} at {content_ref}.",
                extract=(
                    f"Tree {tree.sha} contains {len(tree.entries)} entries. "
                    f"Truncated: {tree.truncated if tree.truncated is not None else 'unknown'}."
                ),
                reliability=EvidenceReliability.HIGH,
            )
        )

        if structure.unsupported_entry_types:
            unknowns.append(
                "Repository tree contained unsupported entry type(s): "
                + ", ".join(structure.unsupported_entry_types)
            )
        if tree.truncated:
            unknowns.append("GitHub git tree was truncated; inspection scope is incomplete.")
        elif tree.truncated is None:
            unknowns.append("GitHub did not confirm whether the repository tree was complete.")

        manifests: list[ParsedManifest] = []
        python_files: list[PythonFileAnalysis] = []
        unsupported_files: list[str] = []
        manifest_texts: dict[str, str] = {}
        workflow_texts: dict[str, str] = {}
        inspected_count = 0
        inspected_bytes = 0
        budget_limited = False

        for path in plan.prioritized_paths:
            if self._client.remaining_budget <= 0:
                unknowns.append("Request budget exhausted during static file inspection.")
                budget_limited = True
                break
            try:
                file_obj = await self._client.get_file_content(
                    full_name,
                    path,
                    ref=content_ref,
                )
            except asyncio.CancelledError:
                raise
            except (GitHubClientError, ValidationError, ValueError) as exc:
                errors.append(to_investigation_error(exc, component="afterlife.archaeology.file"))
                unknowns.append(f"Could not inspect '{path}'.")
                continue

            actual_size = max(file_obj.size, len((file_obj.decoded_text or "").encode("utf-8")))
            if actual_size > cfg.max_total_bytes - inspected_bytes:
                unknowns.append("Byte budget exhausted during static file inspection.")
                budget_limited = True
                break
            inspected_count += 1
            inspected_bytes += actual_size

            if (
                file_obj.is_binary
                or file_obj.truncated_or_oversized
                or file_obj.decoded_text is None
            ):
                unsupported_files.append(path)
                continue

            text = file_obj.decoded_text
            lower_name = path.rsplit("/", 1)[-1].lower()
            src_url = AnyUrl(
                str(
                    file_obj.html_url or f"https://github.com/{full_name}/blob/{content_ref}/{path}"
                )
            )

            if lower_name in {
                "pyproject.toml",
                "setup.cfg",
                "setup.py",
                "pipfile",
                "uv.lock",
                "poetry.lock",
            } or ("requirements" in lower_name and lower_name.endswith(".txt")):
                manifest = parse_manifest_file(path, text)
                identity = f"{full_name}:{content_ref}:{path}:{file_obj.sha}"
                manifests.append(manifest)
                manifest_texts[path] = text
                if manifest.is_dynamic_incomplete:
                    risks.append(
                        Risk(
                            title=f"Dynamic or incomplete manifest ({path})",
                            description="; ".join(manifest.warnings)
                            or "Static manifest extraction is incomplete.",
                            severity=RiskSeverity.MEDIUM,
                        )
                    )
                evidence.append(
                    EvidenceRecord(
                        evidence_id=f"arch-manifest-{sha256(identity.encode()).hexdigest()}",
                        investigation_id=investigation_id,
                        source_url=src_url,
                        source_type=SourceType.GITHUB_REPO,
                        claim=f"Parsed manifest {path} at Git ref {content_ref}.",
                        extract=(
                            f"requires_python={manifest.requires_python}, "
                            f"deps={len(manifest.dependencies)}"
                        ),
                        epistemic_status=ClaimEpistemicStatus.VERIFIED_OBSERVATION,
                        reliability=EvidenceReliability.HIGH,
                    )
                )
            elif path.lower().startswith(".github/workflows/"):
                workflow_texts[path] = text
            elif path.lower().endswith(".py"):
                analysis = analyze_python_source(path, text)
                python_files.append(analysis)
                if not analysis.parsed_successfully:
                    risks.append(
                        Risk(
                            title=f"Python AST parse failure ({path})",
                            description=analysis.parse_error or "Syntax or size error.",
                            severity=RiskSeverity.MEDIUM,
                        )
                    )
                elif analysis.obsolete_constructs:
                    risks.append(
                        Risk(
                            title=f"Obsolete Python constructs in {path}",
                            description="; ".join(analysis.obsolete_constructs),
                            severity=RiskSeverity.HIGH,
                        )
                    )

        testing_ci = assess_testing_and_ci(
            structure,
            tree=tree,
            manifest_texts=manifest_texts,
            workflow_texts=workflow_texts,
        )
        unknowns.append("Test suite and CI runtime execution were not performed (read-only mode).")

        is_partial = bool(
            errors
            or tree.truncated is not False
            or plan.skipped_paths
            or budget_limited
            or unsupported_files
        )
        return TechnicalArchaeologyAssessment(
            repository=full_name,
            commit_sha=commit_sha,
            tree_sha=tree.sha,
            structure=structure,
            plan=plan,
            manifests=manifests,
            python_files=python_files,
            testing_ci=testing_ci,
            technical_risks=risks,
            inspected_files_count=inspected_count,
            inspected_bytes_count=inspected_bytes,
            unsupported_files=unsupported_files,
            unknowns=unknowns,
            evidence=evidence,
            evidence_refs=[ev.to_reference() for ev in evidence],
            errors=errors,
            partial_info=PartialResultInfo(
                is_partial=is_partial,
                completed_stages=["tree", "structure", "planning", "static_inspection"],
                incomplete_stages=["full_tree_coverage"] if is_partial else [],
                reason="Inspection bounded by budget or tree truncation." if is_partial else None,
                budget_exhausted=budget_limited
                or any(e.code == "GITHUB_BUDGET_EXHAUSTED" for e in errors),
            ),
        )
