"""Data models and constants for ai-rules synchronization."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_REGISTRY_PATH = REPO_ROOT / "tools" / "projects.local.json"
META_FILENAME = ".ai-rules.json"
VERSION_FILENAME = "VERSION"
GITIGNORE_FILENAME = ".gitignore"
GITIGNORE_TEMPLATE_FILENAME = "GITIGNORE_TEMPLATE"

DOMAIN_MAP: dict[str, str] = {
    "chrome": "DOMAIN_CHROME_EXT.md",
    "python": "DOMAIN_PYTHON.md",
    "web": "DOMAIN_WEB_TS.md",
}

ProfileName = Literal["code", "docs"]
DEFAULT_PROFILE: ProfileName = "code"


@dataclass(frozen=True)
class ProfileSpec:
    name: ProfileName
    core_filename: str
    template_subdir: str
    allowed_domains: frozenset[str]


PROFILE_SPECS: dict[str, ProfileSpec] = {
    "code": ProfileSpec(
        name="code",
        core_filename="CORE_RULES.md",
        template_subdir="",
        allowed_domains=frozenset(DOMAIN_MAP.keys()),
    ),
    "docs": ProfileSpec(
        name="docs",
        core_filename="CORE_DOCS_RULES.md",
        template_subdir="docs",
        allowed_domains=frozenset(),
    ),
}

CORE_RULE_FILENAMES: frozenset[str] = frozenset(
    spec.core_filename for spec in PROFILE_SPECS.values()
)

TEMPLATE_MAP: dict[str, str] = {
    "AGENTS.md": "AGENTS_TEMPLATE.md",
    "SPEC.md": "SPEC_TEMPLATE.md",
    "LESSONS.md": "LESSONS_TEMPLATE.md",
}

PROJECT_OWNED_FILES: frozenset[str] = frozenset(TEMPLATE_MAP.keys())

IGNORED_SCAN_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "dist",
        "build",
        ".next",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
    }
)

FileSyncState = Literal[
    "UP_TO_DATE",
    "UPDATE_AVAILABLE",
    "LOCALLY_MODIFIED",
    "CONFLICT",
    "MISSING",
]


@dataclass(frozen=True)
class CollisionHit:
    canonical_name: str
    relative_path: str
    location: Literal["ROOT", "SUBDIR"]


@dataclass(frozen=True)
class SyncFileStatus:
    filename: str
    state: FileSyncState
    detail: str


@dataclass
class ProjectMeta:
    """Typed schema for per-project .ai-rules.json metadata."""

    schema_version: int
    rules_version: str
    domains: tuple[str, ...]
    existing_project_adoption: bool
    installed_at: str
    updated_at: str
    files: dict[str, str] = field(default_factory=dict)
    template_hashes: dict[str, str] = field(default_factory=dict)
    known_subdir_collisions: tuple[str, ...] = ()
    profile: str = DEFAULT_PROFILE

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> ProjectMeta:
        raw_schema = data.get("schema_version", 1)
        schema_version = (
            raw_schema
            if isinstance(raw_schema, int) and not isinstance(raw_schema, bool)
            else 1
        )
        rules_version = str(data.get("rules_version", "unknown"))
        raw_profile = str(data.get("profile", DEFAULT_PROFILE) or DEFAULT_PROFILE).strip().lower()
        profile = raw_profile or DEFAULT_PROFILE

        raw_domains = data.get("domains", [])
        domains = (
            tuple(str(item) for item in raw_domains if isinstance(item, str))
            if isinstance(raw_domains, list)
            else ()
        )

        existing_adoption = bool(data.get("existing_project_adoption", False))
        installed_at = str(data.get("installed_at", ""))
        updated_at = str(data.get("updated_at", ""))

        raw_files = data.get("files", {})
        files = (
            {str(k): str(v) for k, v in raw_files.items()}
            if isinstance(raw_files, dict)
            else {}
        )

        raw_tpl_hashes = data.get("template_hashes", {})
        template_hashes = (
            {str(k): str(v) for k, v in raw_tpl_hashes.items()}
            if isinstance(raw_tpl_hashes, dict)
            else {}
        )

        raw_subdirs = data.get("known_subdir_collisions", [])
        known_subdirs = (
            tuple(str(item) for item in raw_subdirs if isinstance(item, str))
            if isinstance(raw_subdirs, list)
            else ()
        )

        return cls(
            schema_version=schema_version,
            rules_version=rules_version,
            domains=domains,
            existing_project_adoption=existing_adoption,
            installed_at=installed_at,
            updated_at=updated_at,
            files=files,
            template_hashes=template_hashes,
            known_subdir_collisions=known_subdirs,
            profile=profile,
        )

    def to_dict(self) -> dict[str, object]:
        # Intentionally omits machine-specific paths (e.g. legacy source_repo).
        return {
            "schema_version": self.schema_version,
            "rules_version": self.rules_version,
            "profile": self.profile,
            "domains": list(self.domains),
            "existing_project_adoption": self.existing_project_adoption,
            "installed_at": self.installed_at,
            "updated_at": self.updated_at,
            "files": dict(self.files),
            "template_hashes": dict(self.template_hashes),
            "known_subdir_collisions": list(self.known_subdir_collisions),
        }


@dataclass(frozen=True)
class ProjectStatusReport:
    target: Path
    exists: bool
    managed: bool
    installed_version: str | None
    latest_version: str
    domains: tuple[str, ...]
    synced_files: tuple[SyncFileStatus, ...]
    template_updates: tuple[str, ...]
    subdir_collisions: tuple[CollisionHit, ...] = ()
    error: str | None = None
    profile: str = DEFAULT_PROFILE
