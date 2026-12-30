"""Normalize dossier citations against the investigation's evidence catalog."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel

from reexist.models import (
    EvidenceRecord,
    EvidenceReference,
    InvestigationMode,
    ReexistBaseModel,
    SourceType,
)
from reexist.models.assessments import ScoreBreakdown
from reexist.models.cross_lifecycle import OpportunityRelationship, RelationshipStatus
from reexist.models.evidence import valid_pr_evidence

if TYPE_CHECKING:
    from reexist.dossiers.models import OpportunityDossier


class DossierEvidenceIssue(ReexistBaseModel):
    """An evidence integrity finding at a specific dossier field."""

    evidence_id: str
    location: str
    reason: Literal[
        "foreign_record", "duplicate_record", "ambiguous_id", "missing", "source_mismatch"
    ]


class _EvidenceCatalog:
    def __init__(self, dossier: OpportunityDossier) -> None:
        self.records: dict[str, EvidenceRecord] = {}
        self.ambiguous: set[str] = set()
        self.issues: list[DossierEvidenceIssue] = list(dossier.evidence_issues)
        self._seen_issues = {
            (issue.evidence_id, issue.location, issue.reason) for issue in self.issues
        }
        standalone = dossier.mode in {InvestigationMode.BEFORELIFE, InvestigationMode.AFTERLIFE}
        for record in dossier.evidence:
            key = record.evidence_id
            if standalone and record.investigation_id != dossier.investigation_id:
                self.note(key, "evidence", "foreign_record")
                continue
            if record.source_type is SourceType.GITHUB_PR and not valid_pr_evidence(
                record, dossier.target_repository or dossier.pr_repositories.get(key)
            ):
                self.note(key, "evidence", "source_mismatch")
                continue
            if key in self.ambiguous:
                continue
            existing = self.records.get(key)
            if existing is None:
                self.records[key] = record
            elif existing == record:
                self.note(key, "evidence", "duplicate_record")
            else:
                del self.records[key]
                self.ambiguous.add(key)
                self.note(key, "evidence", "ambiguous_id")

    def note(
        self,
        evidence_id: str,
        location: str,
        reason: Literal[
            "foreign_record", "duplicate_record", "ambiguous_id", "missing", "source_mismatch"
        ],
    ) -> None:
        key = (evidence_id, location, reason)
        if key not in self._seen_issues:
            self._seen_issues.add(key)
            self.issues.append(
                DossierEvidenceIssue(evidence_id=evidence_id, location=location, reason=reason)
            )

    def resolve(self, reference: EvidenceReference, location: str) -> EvidenceReference | None:
        key = reference.evidence_id
        record = self.records.get(key)
        if record is None:
            self.note(key, location, "ambiguous_id" if key in self.ambiguous else "missing")
            return None
        if record.source_url != reference.source_url or record.source_type != reference.source_type:
            self.note(key, location, "source_mismatch")
            return None
        return reference


def _score_sources(
    score: ScoreBreakdown, catalog: _EvidenceCatalog, location: str
) -> ScoreBreakdown:
    rationales = {}
    for dimension, rationale in score.dimension_rationales.items():
        # The current rubric serializes citation IDs at the end of its rationale.
        prose, separator, names = rationale.rpartition(" Evidence: ")
        if not separator or not names.endswith("."):
            rationales[dimension] = rationale
            continue
        valid: list[str] = []
        for key in dict.fromkeys(names[:-1].split(", ")):
            if key in catalog.records:
                valid.append(key)
            else:
                catalog.note(
                    key,
                    f"{location}.dimension_rationales.{dimension.value}",
                    "ambiguous_id" if key in catalog.ambiguous else "missing",
                )
        rationales[dimension] = f"{prose} Evidence: {', '.join(valid)}." if valid else prose
    return score.model_copy(update={"dimension_rationales": rationales})


def _normalize(value: object, catalog: _EvidenceCatalog, location: str) -> object:
    if isinstance(value, EvidenceReference):
        return catalog.resolve(value, location)
    if isinstance(value, ScoreBreakdown):
        return _score_sources(value, catalog, location)
    if isinstance(value, list):
        seen: set[str] = set()
        retained: list[object] = []
        for index, item in enumerate(value):
            if isinstance(item, EvidenceReference):
                ref = catalog.resolve(item, location)
                if ref is not None and ref.evidence_id not in seen:
                    retained.append(ref)
                    seen.add(ref.evidence_id)
            else:
                retained.append(_normalize(item, catalog, f"{location}[{index}]"))
        return retained
    if isinstance(value, BaseModel):
        fields = {
            name: _normalize(getattr(value, name), catalog, f"{location}.{name}")
            for name in type(value).model_fields
        }
        if (
            isinstance(value, OpportunityRelationship)
            and value.status is RelationshipStatus.CONFIRMED
            and any(
                catalog.resolve(ref, f"{location}.evidence_refs") is None
                for ref in value.evidence_refs
            )
        ):
            fields["status"] = (
                RelationshipStatus.PLAUSIBLE
                if fields["evidence_refs"]
                else RelationshipStatus.UNSUPPORTED
            )
            fields["rationale"] = "One or more sources required for confirmation were unavailable."
            fields["uncertainties"] = [
                *value.uncertainties,
                "Review the relationship's source references.",
            ]
        return value.model_copy(update=fields)
    return value


def normalize_evidence(dossier: OpportunityDossier) -> None:
    """Retain an unambiguous catalog and remove unsupported typed references."""
    catalog = _EvidenceCatalog(dossier)
    for name in type(dossier).model_fields:
        if name not in {"evidence", "evidence_issues"}:
            setattr(dossier, name, _normalize(getattr(dossier, name), catalog, name))
    dossier.evidence = list(catalog.records.values())
    dossier.evidence_issues = catalog.issues
