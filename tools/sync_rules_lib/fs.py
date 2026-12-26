"""Filesystem I/O, metadata persistence, collision scan, and local registry."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import tempfile
from typing import Literal, Sequence

from sync_rules_lib.logic import normalize_newlines, resolve_profile, sha256_text
from sync_rules_lib.models import (
    CORE_RULE_FILENAMES,
    CollisionHit,
    DEFAULT_PROFILE,
    GITIGNORE_TEMPLATE_FILENAME,
    IGNORED_SCAN_DIRS,
    META_FILENAME,
    ProjectMeta,
    TEMPLATE_MAP,
    VERSION_FILENAME,
)

LOGGER = logging.getLogger("ai_rules.sync")


def read_utf8(path: Path) -> str:
    """Read UTF-8 text, transparently stripping a leading UTF-8 BOM if present."""
    return path.read_text(encoding="utf-8-sig")


def find_root_file_case_insensitive(
    target: Path,
    canonical_name: str,
) -> Path | None:
    """Find a file in target root matching canonical_name case-insensitively.

    Inspects directory entries directly so actual on-disk casing is preserved
    even on case-insensitive filesystems (Windows/macOS).
    """
    if not target.is_dir():
        return None
    expected_lower = canonical_name.lower()
    case_match: Path | None = None
    for entry in target.iterdir():
        if not entry.is_file():
            continue
        if entry.name == canonical_name:
            return entry
        if entry.name.lower() == expected_lower and case_match is None:
            case_match = entry
    return case_match


def write_utf8_atomic(path: Path, content: str) -> None:
    """Write UTF-8 (LF, no BOM) atomically via a temp file in the same directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = normalize_newlines(content)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(normalized)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def read_source_version(source_root: Path) -> str:
    version_file = source_root / VERSION_FILENAME
    if not version_file.is_file():
        return "0.0.0"
    return read_utf8(version_file).strip() or "0.0.0"


def get_upstream_rule_path(source_root: Path, filename: str) -> Path:
    if filename in CORE_RULE_FILENAMES:
        return source_root / filename
    return source_root / "domains" / filename


def get_upstream_template_relpath(
    target_filename: str,
    profile: str = DEFAULT_PROFILE,
) -> str:
    spec = resolve_profile(profile)
    template_name = TEMPLATE_MAP[target_filename]
    if spec.template_subdir:
        return f"templates/{spec.template_subdir}/{template_name}"
    return f"templates/{template_name}"


def get_upstream_template_path(
    source_root: Path,
    target_filename: str,
    profile: str = DEFAULT_PROFILE,
) -> Path:
    spec = resolve_profile(profile)
    template_name = TEMPLATE_MAP[target_filename]
    if spec.template_subdir:
        return source_root / "templates" / spec.template_subdir / template_name
    return source_root / "templates" / template_name


def get_upstream_gitignore_template_path(source_root: Path) -> Path:
    return source_root / "templates" / GITIGNORE_TEMPLATE_FILENAME


def compute_template_hashes(
    source_root: Path,
    profile: str = DEFAULT_PROFILE,
) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for target_name in sorted(TEMPLATE_MAP.keys()):
        tpl_path = get_upstream_template_path(source_root, target_name, profile=profile)
        if tpl_path.is_file():
            hashes[target_name] = sha256_text(read_utf8(tpl_path))
    return hashes


def load_meta(target: Path) -> ProjectMeta | None:
    meta_path = target / META_FILENAME
    if not meta_path.is_file():
        return None
    data = json.loads(read_utf8(meta_path))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid metadata format in {meta_path}")
    return ProjectMeta.from_dict(data)


def save_meta(target: Path, meta: ProjectMeta, dry_run: bool) -> None:
    meta_path = target / META_FILENAME
    serialized = json.dumps(meta.to_dict(), ensure_ascii=False, indent=2) + "\n"
    if dry_run:
        LOGGER.info("[dry-run] write %s", meta_path)
        return
    write_utf8_atomic(meta_path, serialized)


def load_registry(registry_path: Path) -> list[str]:
    if not registry_path.is_file():
        return []
    data = json.loads(read_utf8(registry_path))
    if not isinstance(data, dict) or not isinstance(data.get("projects"), list):
        raise ValueError(f"Invalid registry format in {registry_path}")
    return [str(item) for item in data["projects"] if isinstance(item, str)]


def save_registry(registry_path: Path, projects: Sequence[str], dry_run: bool) -> None:
    payload = {"projects": sorted(set(projects), key=str.lower)}
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if dry_run:
        LOGGER.info("[dry-run] update registry %s", registry_path)
        return
    write_utf8_atomic(registry_path, serialized)


def register_project(registry_path: Path, target: Path, dry_run: bool) -> bool:
    normalized = str(target.resolve())
    existing = load_registry(registry_path)
    if any(Path(item).resolve() == Path(normalized) for item in existing):
        return False
    existing.append(normalized)
    save_registry(registry_path, existing, dry_run=dry_run)
    return True


def unregister_project(registry_path: Path, target: Path, dry_run: bool) -> bool:
    resolved_target = target.resolve()
    existing = load_registry(registry_path)
    remaining = [item for item in existing if Path(item).resolve() != resolved_target]
    if len(remaining) == len(existing):
        return False
    save_registry(registry_path, remaining, dry_run=dry_run)
    return True


def scan_name_collisions(
    target: Path,
    candidate_names: Sequence[str],
) -> list[CollisionHit]:
    """Scan target root and subdirectories for case-insensitive same-name files.

    Skips VCS/dependency/build directories listed in IGNORED_SCAN_DIRS.
    """
    if not target.exists() or not target.is_dir():
        return []

    lookup = {name.lower(): name for name in candidate_names}
    hits: list[CollisionHit] = []
    resolved_root = target.resolve()

    for current_dir, dirnames, filenames in os.walk(resolved_root, topdown=True):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_SCAN_DIRS]
        current_path = Path(current_dir)
        is_root = current_path == resolved_root
        for fname in filenames:
            canonical = lookup.get(fname.lower())
            if canonical is None:
                continue
            rel = (current_path / fname).relative_to(resolved_root).as_posix()
            location: Literal["ROOT", "SUBDIR"] = "ROOT" if is_root else "SUBDIR"
            hits.append(
                CollisionHit(
                    canonical_name=canonical,
                    relative_path=rel,
                    location=location,
                )
            )

    hits.sort(key=lambda h: (0 if h.location == "ROOT" else 1, h.relative_path.lower()))
    return hits
