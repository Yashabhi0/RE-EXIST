"""Explainable recovery blocker detection for AFTERLIFE."""

from __future__ import annotations

from reexist.afterlife.archaeology import TechnicalArchaeologyAssessment
from reexist.afterlife.dependencies import (
    DependencyHealthAssessment,
    DependencyHealthStatus,
    VulnerabilityAssessment,
    VulnerabilityExposureStatus,
)
from reexist.afterlife.licensing import LicenseAssessment, LicenseEligibilityStatus
from reexist.afterlife.recovery.models import BlockerCategory, RecoveryBlocker
from reexist.models import ClaimEpistemicStatus, SourceType


def detect_recovery_blockers(
    *,
    license_assessment: LicenseAssessment | None = None,
    archaeology: TechnicalArchaeologyAssessment | None = None,
    dependency_health: DependencyHealthAssessment | None = None,
    vulnerabilities: VulnerabilityAssessment | None = None,
) -> list[RecoveryBlocker]:
    """Detect hard blockers and severe recovery constraints from technical findings."""
    blockers: list[RecoveryBlocker] = []

    if license_assessment is not None:
        if license_assessment.status == LicenseEligibilityStatus.MISSING_LICENSE:
            blockers.append(
                RecoveryBlocker(
                    category=BlockerCategory.MISSING_REDISTRIBUTION_RIGHTS,
                    title="Missing repository license",
                    description=(
                        "No license was detected; public source availability does not grant "
                        "permission to modify or redistribute."
                    ),
                    is_hard_blocker=True,
                    evidence_refs=[ev.to_reference() for ev in license_assessment.evidence],
                )
            )
        elif license_assessment.status == LicenseEligibilityStatus.CONFLICTING:
            blockers.append(
                RecoveryBlocker(
                    category=BlockerCategory.LICENSE_CONFLICT,
                    title="Conflicting license metadata",
                    description="; ".join(license_assessment.conflicts)
                    or "Conflicting license declarations require legal resolution.",
                    is_hard_blocker=True,
                    evidence_refs=[ev.to_reference() for ev in license_assessment.evidence],
                )
            )
        elif license_assessment.status == LicenseEligibilityStatus.CUSTOM_OR_UNRECOGNIZED:
            blockers.append(
                RecoveryBlocker(
                    category=BlockerCategory.MISSING_REDISTRIBUTION_RIGHTS,
                    title="Unrecognized or custom license requires review",
                    description=(
                        "License could not be verified as standard SPDX; unconditional revival "
                        "is blocked until terms are reviewed."
                    ),
                    is_hard_blocker=True,
                    evidence_refs=[ev.to_reference() for ev in license_assessment.evidence],
                )
            )
        elif license_assessment.status == LicenseEligibilityStatus.UNKNOWN:
            blockers.append(
                RecoveryBlocker(
                    category=BlockerCategory.INSUFFICIENT_EVIDENCE,
                    title="Repository license could not be verified",
                    description="Verify license terms before modifying or redistributing the code.",
                    evidence_refs=[ev.to_reference() for ev in license_assessment.evidence],
                )
            )

    if archaeology is None or archaeology.structure is None:
        blockers.append(
            RecoveryBlocker(
                category=BlockerCategory.INSUFFICIENT_EVIDENCE,
                title="Insufficient technical archaeology evidence",
                description="Repository structure and manifests could not be inspected.",
                is_hard_blocker=archaeology is None,
            )
        )
    elif archaeology.inspection_complete and archaeology.structure.total_files_in_tree == 0:
        blockers.append(
            RecoveryBlocker(
                category=BlockerCategory.MISSING_CRITICAL_SOURCE,
                title="Repository tree contains no inspectable files",
                description="No source or manifest files were found in the inspected tree.",
                is_hard_blocker=True,
            )
        )

    if dependency_health is not None:
        unsupported = [
            item.dependency.normalized_name
            for item in dependency_health.items
            if item.status == DependencyHealthStatus.UNSUPPORTED_PYTHON
        ]
        if unsupported:
            blockers.append(
                RecoveryBlocker(
                    category=BlockerCategory.UNSUPPORTED_DEPENDENCIES,
                    title="Dependencies block target Python version",
                    description=(
                        f"Dependencies with incompatible Python constraints: "
                        f"{', '.join(unsupported)}."
                    ),
                    is_hard_blocker=False,
                    evidence_refs=[
                        ev.to_reference()
                        for ev in dependency_health.evidence
                        if ev.source_type == SourceType.PYPI_PACKAGE
                    ],
                )
            )

    if vulnerabilities is not None:
        confirmed = [
            item.dependency.normalized_name
            for item in vulnerabilities.items
            if item.status == VulnerabilityExposureStatus.CONFIRMED_AFFECTED
        ]
        if confirmed:
            blockers.append(
                RecoveryBlocker(
                    category=BlockerCategory.SECURITY_EXPOSURE,
                    title="Confirmed vulnerable pinned dependencies",
                    description=(
                        f"OSV reported advisories on pinned versions of: {', '.join(confirmed)}."
                    ),
                    is_hard_blocker=False,
                    evidence_refs=[
                        ev.to_reference()
                        for ev in vulnerabilities.evidence
                        if ev.epistemic_status == ClaimEpistemicStatus.VERIFIED_OBSERVATION
                    ],
                )
            )

    return blockers
