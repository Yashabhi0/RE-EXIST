"""Research a repository's historical workflow with the BEFORELIFE pipeline."""

import re
from datetime import datetime, timedelta

from reexist.evidence.references import EvidenceIndex
from reexist.models import InvestigationMode, InvestigationRequest, InvestigationResult
from reexist.models.cross_lifecycle import OpportunityRelationship, SurvivingProblemStatus
from reexist.models.evidence import CURRENT_DEMAND_WINDOW


def surviving_demand_request(
    request: InvestigationRequest, hypothesis: OpportunityRelationship
) -> InvestigationRequest:
    return request.model_copy(
        update={
            "mode": InvestigationMode.BEFORELIFE,
            # A user-seeded investigation already has a scoped objective.
            "objective": request.objective
            if request.target_repository
            else hypothesis.problem_description[:2000],
            "target_repository": hypothesis.implementation.repository,
        }
    )


def assess_surviving_demand(
    hypothesis: OpportunityRelationship, findings: InvestigationResult, *, as_of: datetime
) -> OpportunityRelationship:
    """Keep current demand, historical evidence, and resolution signals separate."""
    assessment = findings.beforelife_assessment
    if assessment is None:
        return hypothesis.model_copy(update={"surviving_problem": SurvivingProblemStatus.UNKNOWN})
    cluster_words = set(
        re.findall(r"[^\W_]{4,}", assessment.primary_cluster.canonical_title.casefold())
    )
    purpose_words = set(re.findall(r"[^\W_]{4,}", hypothesis.problem_description.casefold()))
    if len(cluster_words & purpose_words) < 2:
        return hypothesis.model_copy(
            update={
                "surviving_problem": SurvivingProblemStatus.UNKNOWN,
                "uncertainties": [
                    *hypothesis.uncertainties,
                    "Research focused on a different workflow.",
                ],
            }
        )
    demand = assessment.demand
    index = EvidenceIndex(findings.evidence)
    supporting = [
        record for ref in demand.supporting_evidence_refs if (record := index.resolve(ref))
    ]
    opposing = [
        record for ref in demand.contradictory_evidence_refs if (record := index.resolve(ref))
    ]
    recent = any(
        (
            published := record.published_at
            or (record.metadata.published_at if record.metadata else None)
        )
        is not None
        and timedelta(0) <= as_of - published <= CURRENT_DEMAND_WINDOW
        for record in supporting
    )
    outcomes = (
        (bool(supporting and opposing), SurvivingProblemStatus.CONFLICTING),
        (
            bool(opposing) and demand.is_unresolved is False,
            SurvivingProblemStatus.ADEQUATELY_SOLVED,
        ),
        (recent and demand.is_unresolved is True, SurvivingProblemStatus.CURRENT),
        (
            bool(supporting)
            and all(
                record.published_at and record.published_at < as_of - CURRENT_DEMAND_WINDOW
                for record in supporting
            ),
            SurvivingProblemStatus.HISTORICAL_ONLY,
        ),
    )
    status = next(
        (status for applies, status in outcomes if applies), SurvivingProblemStatus.UNKNOWN
    )
    return hypothesis.model_copy(
        update={
            "problem_id": assessment.primary_cluster.cluster_id,
            "surviving_problem": status,
            "evidence_refs": [
                *hypothesis.evidence_refs,
                *(record.to_reference() for record in supporting),
            ],
            "counterevidence_refs": [record.to_reference() for record in opposing],
            "uncertainties": (
                ["The capability and scope of maintained solutions still require verification."]
                if status is SurvivingProblemStatus.CURRENT
                else hypothesis.uncertainties
            ),
        }
    )
