"""Structured terminal rendering for standalone and saved investigations."""

from __future__ import annotations

from rich.console import Console, RenderableType

from reexist.afterlife.investigation.models import (
    AfterlifeCandidateReport,
    AfterlifeInvestigationOutput,
)
from reexist.cli.presentation import fields, panel, status_text, summary_text, text
from reexist.cli.presentation.errors import issue_text
from reexist.models import InvestigationMode, InvestigationResult


def _render_candidate(console: Console, report: AfterlifeCandidateReport) -> None:
    rows: list[tuple[str, RenderableType]] = []
    if report.dormancy is not None:
        dormancy = report.dormancy
        maintenance = f"{dormancy.status.value} ({dormancy.confidence.value} confidence)"
        rows.append(("Maintenance", text(maintenance)))
        for factor in dormancy.reasoning_factors[:2]:
            rows.append(("Maintenance signal", text(factor.explanation)))
    if report.demand is not None:
        demand = report.demand
        rows.append(
            (
                "Surviving demand",
                text(
                    f"{demand.status.value} | "
                    f"{demand.independent_signal_count} independent signals | "
                    f"{demand.negative_signal_count} negative signals"
                ),
            )
        )
    if report.archaeology is not None:
        archaeology = report.archaeology
        rows.append(
            (
                "Static inspection",
                text(
                    f"{archaeology.inspected_files_count} files | "
                    f"{archaeology.inspected_bytes_count:,} bytes | "
                    f"{len(archaeology.manifests)} manifests"
                ),
            )
        )
        for risk in archaeology.technical_risks[:3]:
            rows.append(("Technical finding", text(f"{risk.severity.value} | {risk.title}")))
    if report.dependency_health is not None:
        health = report.dependency_health
        rows.append(("Dependency records", text(len(health.items))))
        for risk in health.migration_risks[:3]:
            rows.append(("Dependency finding", text(risk.title)))
    if report.vulnerabilities is not None:
        vulnerabilities = report.vulnerabilities
        advisory_count = sum(len(item.advisories) for item in vulnerabilities.items)
        rows.append(
            (
                "Security records",
                text(
                    f"{len(vulnerabilities.items)} dependency records | "
                    f"{advisory_count} advisory observations"
                ),
            )
        )
        for risk in vulnerabilities.security_risks[:3]:
            rows.append(("Security finding", text(f"{risk.severity.value} | {risk.title}")))
    if report.license_assessment is not None:
        license_assessment = report.license_assessment
        rows.append(
            (
                "License",
                text(
                    f"{license_assessment.spdx_id or 'Unknown'} | {license_assessment.status.value}"
                ),
            )
        )
        for obligation in license_assessment.obligations:
            rows.append(("License obligation", text(obligation)))
        for question in license_assessment.legal_questions:
            rows.append(("Legal question", text(question)))
    if report.recovery is not None:
        for task in report.recovery.modernization_tasks[:3]:
            rows.append(("Modernization task", text(task.title)))
    if rows:
        console.print(panel(console, fields(*rows), report.repository, accent="afterlife"))


def render_investigation(
    console: Console,
    result: InvestigationResult,
    *,
    repository: str | None = None,
    details: AfterlifeInvestigationOutput | None = None,
) -> None:
    """Render the available result data without inferring missing assessments."""
    accent = {
        InvestigationMode.AFTERLIFE: "afterlife",
        InvestigationMode.BEFORELIFE: "beforelife",
    }.get(result.mode, "brand")
    rows: list[tuple[str, RenderableType]] = [
        ("Investigation ID", text(result.investigation_id)),
        ("Status", status_text(result.status.value)),
        ("Summary", summary_text(result.summary)),
    ]
    if repository is not None:
        rows.insert(0, ("Repository", text(repository, style="bold")))
    if result.verdict is not None:
        label = "Verdict"
        if result.mode == InvestigationMode.AFTERLIFE and result.opportunity_verdict is None:
            label = "Preliminary strategy"
        rows.append((label, text(result.verdict.value, style=accent)))
    if result.verdict_rationale:
        rows.append(("Rationale", text(result.verdict_rationale)))
    if result.partial_info.is_partial:
        reason = result.partial_info.reason or "Some stages could only provide partial findings."
        rows.append(("Coverage", text(reason, style="partial")))
        if result.partial_info.incomplete_stages:
            rows.append(("Incomplete", text(", ".join(result.partial_info.incomplete_stages))))
        if result.partial_info.budget_exhausted:
            rows.append(("Next step", text("Narrow the scope or increase the relevant limit.")))
    if result.feasibility is not None:
        rows.append(("Feasibility", text(result.feasibility.status.value)))
        rows.append(("Technical condition", text(result.feasibility.technical_summary)))
        for blocker in result.feasibility.blockers:
            rows.append(("Blocker", text(blocker, style="partial")))
    console.print(
        panel(console, fields(*rows), f"{result.mode.value.upper()} investigation", accent=accent)
    )

    if details is not None:
        for candidate in details.candidate_reports:
            _render_candidate(console, candidate)

    console.print(text(f"Evidence records: {len(result.evidence)}", style="brand"))
    for evidence in result.evidence[:3]:
        console.print(text(f"{evidence.claim} [{evidence.evidence_id}]"))
        console.print(text(evidence.source_url, style="muted"))

    if result.unknowns:
        console.print(text("Unknowns", style="partial"))
        for unknown in result.unknowns:
            console.print(text(f"- {unknown}"))
    for error in result.errors:
        console.print(issue_text(error))
