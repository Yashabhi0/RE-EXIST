"""Repository structure and entry-point analysis without judging quality by names."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from reexist.intelligence.github import GitHubTree
from reexist.models import ReexistBaseModel

_VENDOR_PREFIXES = ("vendor/", "third_party/", "node_modules/", "dist/", "build/")


class RepositoryStructure(ReexistBaseModel):
    """Observed directory layout, package roots, and configuration locations."""

    layout_style: Literal["src_layout", "flat_layout", "unknown"] = "unknown"
    package_roots: list[str] = Field(default_factory=list)
    entry_point_candidates: list[str] = Field(default_factory=list)
    test_directories: list[str] = Field(default_factory=list)
    ci_workflow_paths: list[str] = Field(default_factory=list)
    manifest_paths: list[str] = Field(default_factory=list)
    vendored_or_generated_paths: list[str] = Field(default_factory=list)
    unsupported_entry_types: list[str] = Field(default_factory=list)
    total_files_in_tree: int = Field(default=0, ge=0)
    tree_truncated: bool | None = False


def analyze_repository_structure(tree: GitHubTree) -> RepositoryStructure:
    """Inspect git tree entries to map layout, entry points, tests, and manifests."""
    package_roots: set[str] = set()
    entry_points: list[str] = []
    test_dirs: set[str] = set()
    ci_paths: list[str] = []
    manifest_paths: list[str] = []
    vendored_paths: list[str] = []
    has_src_pkg = False
    has_flat_pkg = False

    manifest_names = {
        "pyproject.toml",
        "requirements.txt",
        "requirements-dev.txt",
        "setup.cfg",
        "setup.py",
        "pipfile",
        "uv.lock",
        "poetry.lock",
    }

    blob_count = 0
    unsupported_types: set[str] = set()
    for entry in tree.entries:
        if entry.type not in {"blob", "tree", "commit"}:
            unsupported_types.add(str(entry.type))
            continue
        if entry.type != "blob":
            continue
        blob_count += 1
        path = entry.path
        lower = path.lower()
        parts = path.split("/")
        filename = parts[-1].lower()

        if lower.startswith(_VENDOR_PREFIXES) or ".egg-info/" in lower:
            vendored_paths.append(path)
            continue

        if filename in manifest_names:
            manifest_paths.append(path)

        if lower.startswith(".github/workflows/") and lower.endswith((".yml", ".yaml")):
            ci_paths.append(path)

        if parts[0].lower() in {"test", "tests"} and len(parts) > 1:
            test_dirs.add(parts[0])

        if filename == "__init__.py":
            if len(parts) >= 3 and parts[0].lower() == "src":
                has_src_pkg = True
                package_roots.add(f"src/{parts[1]}")
            elif len(parts) >= 2 and parts[0].lower() not in {"test", "tests", "docs"}:
                has_flat_pkg = True
                package_roots.add(parts[0])

        if filename in {"__main__.py", "cli.py", "main.py", "app.py"}:
            entry_points.append(path)

    layout: Literal["src_layout", "flat_layout", "unknown"] = "unknown"
    if has_src_pkg:
        layout = "src_layout"
    elif has_flat_pkg:
        layout = "flat_layout"

    return RepositoryStructure(
        layout_style=layout,
        package_roots=sorted(package_roots),
        entry_point_candidates=sorted(entry_points),
        test_directories=sorted(test_dirs),
        ci_workflow_paths=sorted(ci_paths),
        manifest_paths=sorted(manifest_paths),
        vendored_or_generated_paths=sorted(vendored_paths)[:25],
        unsupported_entry_types=sorted(unsupported_types),
        total_files_in_tree=blob_count,
        tree_truncated=tree.truncated,
    )
