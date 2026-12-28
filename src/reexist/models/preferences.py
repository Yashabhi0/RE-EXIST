"""Serializable discovery preferences."""

from pydantic import Field

from reexist.models.evidence import ReexistBaseModel


class DiscoveryPreferences(ReexistBaseModel):
    languages: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)
    experience: str | None = Field(default=None, max_length=300)
    learning_objectives: list[str] = Field(default_factory=list)
    complexity: str | None = Field(default=None, max_length=120)
    licenses: list[str] = Field(default_factory=list)
    excluded_domains: list[str] = Field(default_factory=list)
    excluded_opportunities: list[str] = Field(default_factory=list)
