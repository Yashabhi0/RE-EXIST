"""Typed, forward-compatible Pydantic v2 models for GitHub REST API responses."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import (
    AnyHttpUrl,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidatorFunctionWrapHandler,
    field_validator,
    model_validator,
)

from reexist.intelligence.github.transport import GitHubRateLimitState
from reexist.models.evidence import is_bot_login

_REPO_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def parse_repo_slug(full_name: str) -> tuple[str, str]:
    """Validate and split an `owner/repo` identifier into `(owner, repo)`."""
    cleaned = full_name.strip()
    parts = cleaned.split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError(f"Invalid repository identifier {full_name!r}; expected 'owner/repo'.")
    owner, repo = parts
    if owner in {".", ".."} or repo in {".", ".."}:
        raise ValueError(f"Invalid repository identifier {full_name!r}.")
    if not _REPO_SEGMENT_RE.match(owner) or not _REPO_SEGMENT_RE.match(repo):
        raise ValueError(f"Invalid characters in repository identifier {full_name!r}.")
    return owner, repo


def validate_repo_path(path: str) -> str:
    """Validate a repository-relative file path against traversal and unsafe characters."""
    cleaned = path.strip()
    if not cleaned:
        raise ValueError("Repository path must not be empty.")
    if (
        cleaned.startswith("/")
        or "\\" in cleaned
        or "\x00" in cleaned
        or "?" in cleaned
        or "#" in cleaned
        or any(ord(ch) < 32 for ch in cleaned)
    ):
        raise ValueError(f"Unsafe repository path {path!r}.")
    segments = cleaned.split("/")
    if any(seg in {"", ".", ".."} for seg in segments):
        raise ValueError(f"Invalid path traversal or empty segment in {path!r}.")
    return cleaned


def validate_git_ref(ref: str) -> str:
    """Validate a git branch, tag, or commit reference against URL/path injection."""
    if (
        not ref
        or ref.startswith("/")
        or ".." in ref
        or "\\" in ref
        or "?" in ref
        or "#" in ref
        or any(ch.isspace() or ord(ch) < 32 for ch in ref)
    ):
        raise ValueError(f"Invalid git reference {ref!r}.")
    return ref


class GitHubApiModel(BaseModel):
    """Base model for external GitHub API payloads (forward-compatible extra='ignore')."""

    model_config = ConfigDict(
        extra="ignore",
        str_strip_whitespace=True,
        populate_by_name=True,
    )


class GitHubActor(GitHubApiModel):
    """GitHub user, organization, or bot account."""

    id: int = Field(ge=1)
    login: str = Field(min_length=1)
    html_url: AnyHttpUrl | None = Field(default=None)
    type: str | None = Field(default=None)

    @property
    def is_bot(self) -> bool:
        return (self.type or "").casefold() == "bot" or is_bot_login(self.login)


class GitHubLicenseSummary(GitHubApiModel):
    """License metadata embedded in repository or license payloads."""

    key: str = Field(min_length=1)
    name: str = Field(min_length=1)
    spdx_id: str | None = Field(default=None)
    url: AnyHttpUrl | None = Field(default=None)


class GitHubRepository(GitHubApiModel):
    """Typed metadata for a GitHub repository."""

    id: int = Field(ge=1)
    owner: str = Field(min_length=1)
    name: str = Field(min_length=1)
    full_name: str = Field(min_length=3)
    description: str | None = Field(default=None)
    html_url: AnyHttpUrl
    language: str | None = Field(default=None)
    topics: list[str] = Field(default_factory=list)
    default_branch: str = Field(min_length=1)
    created_at: AwareDatetime
    updated_at: AwareDatetime
    pushed_at: AwareDatetime | None = Field(default=None)
    stargazers_count: int = Field(default=0, ge=0)
    forks_count: int = Field(default=0, ge=0)
    open_issues_count: int = Field(default=0, ge=0)
    archived: bool = Field(default=False)
    disabled: bool = Field(default=False)
    fork: bool = Field(default=False)
    visibility: str | None = Field(default=None)
    license: GitHubLicenseSummary | None = Field(default=None)

    @model_validator(mode="before")
    @classmethod
    def _extract_owner_login(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("topics") is None and "topics" in data:
            # Null and omitted lists both leave domain eligibility unresolved.
            data = dict(data)
            del data["topics"]
        if isinstance(data, dict) and isinstance(data.get("owner"), dict):
            copied = dict(data)
            copied["owner"] = data["owner"].get("login", "")
            return copied
        return data


class GitHubPaginationInfo(GitHubApiModel):
    """Pagination metadata for bounded GitHub collection queries."""

    page: int = Field(default=1, ge=1)
    per_page: int = Field(default=30, ge=1, le=100)
    pages_fetched: int = Field(default=1, ge=0)
    has_more: bool = Field(default=False)
    total_count: int | None = Field(default=None, ge=0)
    incomplete_results: bool | None = Field(default=None)


class GitHubRepositorySearchResult(GitHubApiModel):
    """Typed result for GitHub repository search queries."""

    total_count: int = Field(ge=0)
    incomplete_results: bool = Field(default=False)
    items: list[GitHubRepository] = Field(default_factory=list)
    pagination: GitHubPaginationInfo


class GitHubCommit(GitHubApiModel):
    """Typed commit entry preserving SHA, author, and timestamps."""

    sha: str = Field(min_length=7)
    html_url: AnyHttpUrl | None = Field(default=None)
    message: str = Field(default="")
    author_name: str | None = Field(default=None)
    author_email: str | None = Field(default=None)
    authored_at: AwareDatetime | None = Field(default=None)
    committer_name: str | None = Field(default=None)
    committed_at: AwareDatetime | None = Field(default=None)
    author_login: str | None = Field(default=None)

    @model_validator(mode="before")
    @classmethod
    def _flatten_commit_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict) or "commit" not in data:
            return data
        commit_obj = data.get("commit") or {}
        author_obj = commit_obj.get("author") or {}
        committer_obj = commit_obj.get("committer") or {}
        gh_author = data.get("author") or {}
        return {
            "sha": data.get("sha"),
            "html_url": data.get("html_url"),
            "message": commit_obj.get("message", ""),
            "author_name": author_obj.get("name"),
            "author_email": author_obj.get("email"),
            "authored_at": author_obj.get("date"),
            "committer_name": committer_obj.get("name"),
            "committed_at": committer_obj.get("date"),
            "author_login": gh_author.get("login") if isinstance(gh_author, dict) else None,
        }


class GitHubRelease(GitHubApiModel):
    """Typed repository release entry."""

    id: int = Field(ge=1)
    tag_name: str = Field(min_length=1)
    name: str | None = Field(default=None)
    body: str | None = Field(default=None)
    draft: bool = Field(default=False)
    prerelease: bool = Field(default=False)
    created_at: AwareDatetime
    published_at: AwareDatetime | None = Field(default=None)
    html_url: AnyHttpUrl
    author: GitHubActor | None = Field(default=None)

    @property
    def confirmed_publication(self) -> AwareDatetime | None:
        """Creation timestamps and draft metadata do not establish publication."""
        return None if self.draft else self.published_at


class GitHubContributor(GitHubApiModel):
    """Typed repository contributor summary."""

    id: int | None = Field(default=None, ge=1)
    login: str | None = Field(default=None)
    contributions: int = Field(default=0, ge=0)
    html_url: AnyHttpUrl | None = Field(default=None)
    type: str | None = Field(default=None)


class GitHubFork(GitHubApiModel):
    """Typed repository fork summary."""

    id: int = Field(ge=1)
    full_name: str = Field(min_length=3)
    owner_login: str = Field(min_length=1)
    topics: list[str] | None = None
    html_url: AnyHttpUrl
    created_at: AwareDatetime
    updated_at: AwareDatetime
    pushed_at: AwareDatetime | None = Field(default=None)
    stargazers_count: int = Field(default=0, ge=0)
    forks_count: int = Field(default=0, ge=0)
    archived: bool = Field(default=False)
    default_branch: str = Field(min_length=1)

    @model_validator(mode="before")
    @classmethod
    def _extract_owner(cls, data: Any) -> Any:
        if isinstance(data, dict) and "owner_login" not in data:
            owner = data.get("owner")
            if isinstance(owner, dict):
                copied = dict(data)
                copied["owner_login"] = owner.get("login", "")
                return copied
        return data


class GitHubIssue(GitHubApiModel):
    """Typed GitHub issue (distinct from pull requests)."""

    id: int = Field(ge=1)
    number: int = Field(ge=1)
    title: str = Field(min_length=1)
    body: str | None = Field(default=None)
    state: str = Field(min_length=1)
    html_url: AnyHttpUrl
    user: GitHubActor | None = Field(default=None)
    labels: list[str] = Field(default_factory=list)
    comments: int = Field(default=0, ge=0)
    created_at: AwareDatetime
    updated_at: AwareDatetime
    closed_at: AwareDatetime | None = Field(default=None)
    is_pull_request: bool = Field(default=False)

    @model_validator(mode="before")
    @classmethod
    def _normalize_labels_and_pr_flag(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        copied = dict(data)
        raw_labels = data.get("labels", [])
        if isinstance(raw_labels, list):
            copied["labels"] = [
                lbl["name"] if isinstance(lbl, dict) and "name" in lbl else str(lbl)
                for lbl in raw_labels
            ]
        if "pull_request" in data and data["pull_request"] is not None:
            copied["is_pull_request"] = True
        return copied


class GitHubIssueComment(GitHubApiModel):
    """Typed comment on a GitHub issue."""

    id: int = Field(ge=1)
    issue_number: int | None = Field(default=None, ge=1)
    body: str | None = Field(default=None)
    html_url: AnyHttpUrl
    user: GitHubActor | None = Field(default=None)
    created_at: AwareDatetime
    updated_at: AwareDatetime


class GitHubPullRequest(GitHubApiModel):
    """Typed GitHub pull request."""

    id: int = Field(ge=1)
    number: int = Field(ge=1)
    title: str = Field(min_length=1)
    body: str | None = Field(default=None)
    state: str = Field(min_length=1)
    html_url: AnyHttpUrl | None = None
    user: GitHubActor | None = Field(default=None)
    draft: bool = Field(default=False)
    merged_at: AwareDatetime | None = Field(default=None)
    created_at: AwareDatetime
    updated_at: AwareDatetime
    closed_at: AwareDatetime | None = Field(default=None)

    @field_validator("html_url", mode="wrap")
    @classmethod
    def _quarantine_invalid_link(
        cls, value: Any, handler: ValidatorFunctionWrapHandler
    ) -> AnyHttpUrl | None:
        # Preserve other PRs on the page. Unusable links cannot become citations.
        try:
            url: AnyHttpUrl | None = handler(value)
            return url
        except ValidationError:
            return None


class GitHubTreeEntry(GitHubApiModel):
    """Single entry in a GitHub git tree."""

    path: str = Field(min_length=1)
    mode: str = Field(min_length=1)
    type: Literal["blob", "tree", "commit"]
    sha: str = Field(min_length=7)
    size: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _validate_mode_and_type(self) -> GitHubTreeEntry:
        if self.type == "tree" and self.mode != "040000":
            raise ValueError(f"Invalid mode {self.mode!r} for tree entry.")
        if self.type == "blob" and self.mode not in {"100644", "100755", "120000"}:
            raise ValueError(f"Invalid mode {self.mode!r} for blob entry.")
        if self.type == "commit" and self.mode != "160000":
            raise ValueError(f"Invalid mode {self.mode!r} for commit entry.")
        return self


class GitHubTree(GitHubApiModel):
    """Typed GitHub repository git tree with truncation flag."""

    sha: str = Field(min_length=7)
    url: AnyHttpUrl | None = Field(default=None)
    truncated: bool | None = Field(default=None, strict=True)
    entries: list[GitHubTreeEntry] = Field(alias="tree")


class GitHubFileContent(GitHubApiModel):
    """Typed repository file metadata and safely decoded text content."""

    model_config = ConfigDict(
        extra="ignore",
        str_strip_whitespace=False,
        populate_by_name=True,
    )

    name: str = Field(min_length=1)
    path: str = Field(min_length=1)
    sha: str = Field(min_length=7)
    size: int = Field(ge=0)
    type: str = Field(min_length=1)
    encoding: str | None = Field(default=None)
    html_url: AnyHttpUrl | None = Field(default=None)
    decoded_text: str | None = Field(default=None)
    is_binary: bool = Field(default=False)
    truncated_or_oversized: bool = Field(default=False)


class GitHubLicenseInfo(GitHubApiModel):
    """Typed response for a repository's detected license file."""

    model_config = ConfigDict(
        extra="ignore",
        str_strip_whitespace=False,
        populate_by_name=True,
    )

    name: str = Field(min_length=1)
    path: str = Field(min_length=1)
    sha: str = Field(min_length=7)
    size: int = Field(ge=0)
    html_url: AnyHttpUrl | None = Field(default=None)
    license: GitHubLicenseSummary | None = Field(default=None)
    decoded_text: str | None = Field(default=None)


__all__ = [
    "GitHubActor",
    "GitHubApiModel",
    "GitHubCommit",
    "GitHubContributor",
    "GitHubFileContent",
    "GitHubFork",
    "GitHubIssue",
    "GitHubIssueComment",
    "GitHubLicenseInfo",
    "GitHubLicenseSummary",
    "GitHubPaginationInfo",
    "GitHubPullRequest",
    "GitHubRateLimitState",
    "GitHubRelease",
    "GitHubRepository",
    "GitHubRepositorySearchResult",
    "GitHubTree",
    "GitHubTreeEntry",
    "parse_repo_slug",
    "validate_git_ref",
    "validate_repo_path",
]
