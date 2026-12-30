"""Evidence-backed connections between developer problems and implementations."""

from enum import StrEnum
from typing import Self

from pydantic import AnyHttpUrl, Field, model_validator

from reexist.models.beforelife import DemandAssessment, ProblemCluster
from reexist.models.enums import MaintenanceStatus
from reexist.models.evidence import EvidenceReference, ReexistBaseModel


class RelationshipStatus(StrEnum):
    CONFIRMED = "confirmed"
    PLAUSIBLE = "plausible"
    UNSUPPORTED = "unsupported"


class ResearchDirection(StrEnum):
    PROBLEM_TO_REPOSITORY = "problem_to_repository"
    REPOSITORY_TO_PROBLEM = "repository_to_problem"


class SurvivingProblemStatus(StrEnum):
    CURRENT = "current"
    HISTORICAL_ONLY = "historical_only"
    ADEQUATELY_SOLVED = "adequately_solved"
    CONFLICTING = "conflicting"
    UNKNOWN = "unknown"


class ValidatedProblem(ReexistBaseModel):
    cluster: ProblemCluster
    demand: DemandAssessment
    affected_workflows: list[str] = Field(default_factory=list)
    target_users: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _matching_cluster(self) -> Self:
        if self.demand.cluster_id != self.cluster.cluster_id:
            raise ValueError("Demand must describe the same problem cluster.")
        return self


class RepositoryImplementation(ReexistBaseModel):
    repository: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", max_length=300)
    url: AnyHttpUrl
    purpose: str | None = None
    maintenance: MaintenanceStatus = MaintenanceStatus.UNKNOWN
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)


class OpportunityRelationship(ReexistBaseModel):
    direction: ResearchDirection
    problem_description: str = Field(min_length=1)
    problem_id: str | None = None
    implementation: RepositoryImplementation
    status: RelationshipStatus
    surviving_problem: SurvivingProblemStatus | None = None
    rationale: str = Field(min_length=1)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    counterevidence_refs: list[EvidenceReference] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _require_sources(self) -> Self:
        if self.status is RelationshipStatus.CONFIRMED and not self.evidence_refs:
            raise ValueError("A confirmed relationship requires supporting evidence.")
        return self


class CrossLifecycleDiscovery(ReexistBaseModel):
    excluded_repositories: dict[str, str] = Field(default_factory=dict, exclude_if=lambda v: not v)
    problems: list[ValidatedProblem] = Field(default_factory=list)
    relationships: list[OpportunityRelationship] = Field(default_factory=list)
    maintained_alternatives: list[RepositoryImplementation] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
