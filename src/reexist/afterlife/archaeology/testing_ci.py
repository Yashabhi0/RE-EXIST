"""Non-executing assessment of repository testing and CI configuration."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field

from reexist.afterlife.archaeology.structure import RepositoryStructure
from reexist.intelligence.github import GitHubTree
from reexist.models import ReexistBaseModel

_PY_VERSION_RE = re.compile(r"['\"]?(3\.\d{1,2})['\"]?")


class TestAndCIAssessment(ReexistBaseModel):
    """Static assessment of tests, CI workflows, and declared Python matrices."""

    tests_presence: Literal["present", "absent_in_scope", "unknown"]
    test_files_count: int = Field(default=0, ge=0)
    test_framework_declared: str | None = Field(default=None)
    test_execution_status: Literal["unknown"] = "unknown"
    ci_presence: Literal["present", "absent_in_scope", "unknown"]
    ci_workflows: list[str] = Field(default_factory=list)
    declared_python_versions: list[str] = Field(default_factory=list)
    has_release_automation: bool = Field(default=False)
    ci_execution_status: Literal["unknown"] = "unknown"


def assess_testing_and_ci(
    structure: RepositoryStructure,
    *,
    tree: GitHubTree | None = None,
    manifest_texts: dict[str, str] | None = None,
    workflow_texts: dict[str, str] | None = None,
) -> TestAndCIAssessment:
    """Assess test and CI configuration without ever executing repository tests."""
    test_files_count = 0
    if tree is not None:
        test_files_count = sum(
            1
            for e in tree.entries
            if e.type == "blob"
            and (
                e.path.lower().startswith(("test/", "tests/"))
                or e.path.rsplit("/", 1)[-1].lower().startswith("test_")
            )
            and e.path.lower().endswith(".py")
        )

    tests_present = bool(structure.test_directories) or test_files_count > 0
    tests_presence: Literal["present", "absent_in_scope", "unknown"]
    if tests_present:
        tests_presence = "present"
    elif structure.tree_truncated is not False:
        tests_presence = "unknown"
    else:
        tests_presence = "absent_in_scope"

    ci_present = bool(structure.ci_workflow_paths)
    ci_presence: Literal["present", "absent_in_scope", "unknown"]
    if ci_present:
        ci_presence = "present"
    elif structure.tree_truncated is not False:
        ci_presence = "unknown"
    else:
        ci_presence = "absent_in_scope"

    framework: str | None = None
    for text in (manifest_texts or {}).values():
        lower = text.lower()
        if "pytest" in lower:
            framework = "pytest"
            break
        if "nose" in lower:
            framework = "nose"
            break

    py_versions: set[str] = set()
    has_release = False
    for path, wf_text in (workflow_texts or {}).items():
        lower_wf = wf_text.lower()
        if "pytest" in lower_wf and framework is None:
            framework = "pytest"
        elif "unittest" in lower_wf and framework is None:
            framework = "unittest"
        if "pypi" in lower_wf or "release" in path.lower() or "publish" in lower_wf:
            has_release = True
        for line in wf_text.splitlines():
            if "python-version" in line.lower() or "python_version" in line.lower():
                py_versions.update(_PY_VERSION_RE.findall(line))

    return TestAndCIAssessment(
        tests_presence=tests_presence,
        test_files_count=test_files_count,
        test_framework_declared=framework,
        ci_presence=ci_presence,
        ci_workflows=list(structure.ci_workflow_paths),
        declared_python_versions=sorted(py_versions),
        has_release_automation=has_release,
    )
