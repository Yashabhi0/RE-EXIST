"""Bounded static inspection planner for AFTERLIFE technical archaeology."""

from __future__ import annotations

from pydantic import Field

from reexist.intelligence.github import GitHubTree, GitHubTreeEntry
from reexist.models import ReexistBaseModel

_MANIFEST_NAMES = {
    "pyproject.toml",
    "requirements.txt",
    "requirements-dev.txt",
    "dev-requirements.txt",
    "setup.cfg",
    "setup.py",
    "pipfile",
    "uv.lock",
    "poetry.lock",
}


class StaticInspectionBudget(ReexistBaseModel):
    """Resource limits for bounded read-only repository inspection."""

    max_files: int = Field(default=25, ge=1, le=200)
    max_total_bytes: int = Field(default=500_000, ge=1024, le=5_000_000)
    max_requests: int = Field(default=25, ge=1, le=200)
    max_duration_seconds: float = Field(default=60.0, gt=0.0, le=600.0)


class InspectionPlan(ReexistBaseModel):
    """Prioritized, budget-bounded plan of repository files to inspect."""

    repository: str = Field(min_length=3)
    commit_sha: str = Field(min_length=7)
    prioritized_paths: list[str] = Field(default_factory=list)
    skipped_paths: list[str] = Field(default_factory=list)
    estimated_bytes: int = Field(default=0, ge=0)
    tree_truncated: bool | None = False


def _path_priority(path: str) -> tuple[int, str]:
    lower = path.lower()
    name = lower.rsplit("/", 1)[-1]

    if name.startswith("readme"):
        return (0, lower)
    if name.startswith("license") or name.startswith("copying"):
        return (1, lower)
    if name in _MANIFEST_NAMES:
        return (2, lower)
    if lower.startswith(".github/workflows/") and lower.endswith((".yml", ".yaml")):
        return (3, lower)
    if lower.endswith(".py") and (
        name in {"__init__.py", "main.py", "cli.py", "app.py"} or lower.startswith("src/")
    ):
        return (4, lower)
    if lower.endswith(".py") and not lower.startswith("tests/"):
        return (5, lower)
    if lower.endswith(".py") and lower.startswith("tests/"):
        return (6, lower)
    return (9, lower)


def plan_static_inspection(
    tree: GitHubTree,
    *,
    repository: str,
    budget: StaticInspectionBudget | None = None,
) -> InspectionPlan:
    """Select and prioritize inspectable files within file, byte, and request budgets."""
    cfg = budget or StaticInspectionBudget()
    blobs: list[GitHubTreeEntry] = [
        entry for entry in tree.entries if entry.type == "blob" and entry.mode != "120000"
    ]
    blobs.sort(key=lambda entry: _path_priority(entry.path))

    selected: list[str] = []
    skipped: list[str] = []
    total_bytes = 0
    max_items = min(cfg.max_files, cfg.max_requests)

    for entry in blobs:
        prio, _ = _path_priority(entry.path)
        if prio >= 9:
            continue
        est_size = entry.size or 0
        if len(selected) >= max_items or (total_bytes + est_size > cfg.max_total_bytes):
            skipped.append(entry.path)
            continue
        selected.append(entry.path)
        total_bytes += est_size

    return InspectionPlan(
        repository=repository,
        commit_sha=tree.sha,
        prioritized_paths=selected,
        skipped_paths=skipped,
        estimated_bytes=total_bytes,
        tree_truncated=tree.truncated,
    )
