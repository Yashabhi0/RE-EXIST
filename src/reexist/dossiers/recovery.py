"""Project existing AFTERLIFE reports and shared recovery findings."""

from __future__ import annotations

from reexist.afterlife.investigation.models import (
    AfterlifeCandidateReport,
    AfterlifeInvestigationOutput,
)
from reexist.dossiers.models import DossierFinding, DossierSection, RecoveryDossierAssessment
from reexist.models import EvidenceRecord, InvestigationMode, InvestigationResult


def _sourced_findings(label: str, records: list[EvidenceRecord]) -> list[DossierFinding]:
    return [
        DossierFinding(label=label, detail=item.claim, evidence_refs=[item.to_reference()])
        for item in records
    ]


def _sections(report: AfterlifeCandidateReport) -> list[DossierSection]:
    sections: list[DossierSection] = []

    def include(title: str, findings: list[DossierFinding]) -> None:
        if findings:
            sections.append(DossierSection(title=title, findings=findings))

    if report.history is not None:
        history = report.history
        lifecycle = history.lifecycle
        include(
            "Repository history",
            _sourced_findings("Historical observation", history.evidence)
            + (
                [
                    DossierFinding(
                        label="Stated reason for discontinuation",
                        detail=lifecycle.abandonment_cause_stated,
                    )
                ]
                if lifecycle.abandonment_cause_stated
                else []
            ),
        )
        include(
            "Forks and successors",
            [
                DossierFinding(
                    label=item.full_name,
                    detail=f"{item.classification.value.replace('_', ' ')}. {item.rationale}",
                    evidence_refs=item.evidence_refs,
                )
                for item in history.successors.candidates
            ],
        )
    if report.demand is not None:
        demand = report.demand
        historical = demand.historical_evidence_ids
        include(
            "Surviving demand",
            [
                DossierFinding(
                    label="Independent signals", detail=str(demand.independent_signal_count)
                ),
                DossierFinding(label="Negative signals", detail=str(demand.negative_signal_count)),
                *_sourced_findings(
                    "Demand evidence",
                    [e for e in demand.evidence if e.evidence_id not in historical],
                ),
                *_sourced_findings(
                    "Historical interest",
                    [e for e in demand.evidence if e.evidence_id in historical],
                ),
                *(
                    DossierFinding(label="Contradiction", detail=item)
                    for item in demand.contradictions
                ),
            ],
        )
    if report.archaeology is not None:
        archaeology = report.archaeology
        include(
            "Technical archaeology",
            [
                DossierFinding(
                    label="Static inspection",
                    detail=(
                        f"{archaeology.inspected_files_count} files and "
                        f"{len(archaeology.manifests)} manifests inspected."
                    ),
                    evidence_refs=archaeology.evidence_refs,
                ),
                *(
                    DossierFinding(
                        label=risk.title, detail=risk.description, evidence_refs=risk.evidence_refs
                    )
                    for risk in archaeology.technical_risks
                ),
            ],
        )
    if report.dependency_health is not None:
        health = report.dependency_health
        include(
            "Dependency findings",
            [
                *(
                    DossierFinding(
                        label=item.dependency.normalized_name,
                        detail=item.status.value.replace("_", " ")
                        + (
                            f". Observed latest version {item.latest_version}."
                            if item.latest_version
                            else ""
                        ),
                    )
                    for item in health.items
                ),
                *_sourced_findings("Dependency evidence", health.evidence),
            ],
        )
    if report.vulnerabilities is not None:
        vulnerabilities = report.vulnerabilities
        include(
            "Security findings",
            [
                *(
                    DossierFinding(
                        label=item.dependency.normalized_name,
                        detail=" | ".join(
                            [
                                item.status.value.replace("_", " "),
                                *(advisory.id for advisory in item.advisories),
                            ]
                        ),
                    )
                    for item in vulnerabilities.items
                ),
                *_sourced_findings("Security evidence", vulnerabilities.evidence),
            ],
        )
    if report.license_assessment is not None:
        licensing = report.license_assessment
        include(
            "Licensing",
            [
                DossierFinding(
                    label="License eligibility",
                    detail=f"{licensing.spdx_id or 'Unidentified'} | {licensing.status.value}",
                    evidence_refs=[item.to_reference() for item in licensing.evidence],
                ),
                *(
                    DossierFinding(label="Obligation", detail=item)
                    for item in licensing.obligations
                ),
                *(
                    DossierFinding(label="Open legal question", detail=item)
                    for item in licensing.legal_questions
                ),
                *(DossierFinding(label="Conflict", detail=item) for item in licensing.conflicts),
            ],
        )
    return sections


def assemble_recovery(
    result: InvestigationResult,
    details: AfterlifeInvestigationOutput | None,
    target_repository: str | None,
) -> list[RecoveryDossierAssessment]:
    """Use exact repository reports or unambiguously attributed standalone fields."""
    standalone = result.mode is InvestigationMode.AFTERLIFE
    if details is None or not details.candidate_reports:
        if not standalone or not target_repository:
            return []
        return [
            RecoveryDossierAssessment(
                repository=target_repository,
                alternatives=result.alternatives,
                feasibility=result.feasibility,
                risks=result.risks,
            )
        ]

    observed_repositories = {
        item.repository.full_name: item.repository
        for item in (details.discovery.candidates if details.discovery else [])
    }
    assessments: list[RecoveryDossierAssessment] = []
    for index, report in enumerate(details.candidate_reports):
        repo = observed_repositories.get(report.repository)
        recovery = report.recovery
        primary_standalone = standalone and index == 0
        purpose = report.history.lifecycle.stated_purpose if report.history else None
        assessments.append(
            RecoveryDossierAssessment(
                repository=report.repository,
                source_url=repo.html_url if repo else None,
                purpose=purpose or (repo.description if repo else None),
                maintenance=report.dormancy.status if report.dormancy else None,
                surviving_demand=report.demand.status if report.demand else None,
                sections=_sections(report),
                alternatives=result.alternatives if primary_standalone else [],
                feasibility=recovery.to_shared_feasibility()
                if recovery
                else (result.feasibility if primary_standalone else None),
                risks=recovery.to_shared_risks()
                if recovery
                else (result.risks if primary_standalone else []),
                roadmap=recovery.modernization_tasks if recovery else [],
                strategy_options=recovery.strategy_options if recovery else [],
                preliminary_rationale=recovery.preliminary_rationale if recovery else None,
                unknowns=report.unknowns,
            )
        )
    return assessments
