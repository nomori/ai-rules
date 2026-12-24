"""CLI tool to initialize, inspect, and safely upgrade ai-rules across projects.

Standard library only (Python 3.12+). Follows DOMAIN_PYTHON.md:
- Pure logic separated from filesystem I/O
- Explicit UTF-8 (no BOM) and atomic file writes
- Idempotent init/upgrade and --dry-run support
- Never overwrites project-owned files (SPEC.md, LESSONS.md, AGENTS.md)
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import difflib
import hashlib
import json
import logging
import os
from pathlib import Path
import sys
import tempfile
from typing import Literal, Sequence

LOGGER = logging.getLogger("ai_rules.sync")

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REGISTRY_PATH = REPO_ROOT / "tools" / "projects.local.json"
META_FILENAME = ".ai-rules.json"
VERSION_FILENAME = "VERSION"

DOMAIN_MAP: dict[str, str] = {
    "chrome": "DOMAIN_CHROME_EXT.md",
    "python": "DOMAIN_PYTHON.md",
    "web": "DOMAIN_WEB_TS.md",
}

TEMPLATE_MAP: dict[str, str] = {
    "AGENTS.md": "AGENTS_TEMPLATE.md",
    "SPEC.md": "SPEC_TEMPLATE.md",
    "LESSONS.md": "LESSONS_TEMPLATE.md",
}

PROJECT_OWNED_FILES: frozenset[str] = frozenset(TEMPLATE_MAP.keys())

FileSyncState = Literal[
    "UP_TO_DATE",
    "UPDATE_AVAILABLE",
    "LOCALLY_MODIFIED",
    "CONFLICT",
    "MISSING",
]


@dataclass(frozen=True)
class SyncFileStatus:
    filename: str
    state: FileSyncState
    detail: str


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
    error: str | None = None


# ---------------------------------------------------------------------------
# Pure logic helpers (no filesystem I/O)
# ---------------------------------------------------------------------------


def normalize_newlines(text: str) -> str:
    """Normalize CRLF/CR to LF so hashing is stable across platforms."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def sha256_text(text: str) -> str:
    """Return SHA-256 hex digest of normalized UTF-8 text."""
    normalized = normalize_newlines(text)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def resolve_domain_filenames(domains: Sequence[str]) -> list[str]:
    """Validate and deduplicate domain keys into canonical DOMAIN_*.md names."""
    resolved: list[str] = []
    seen: set[str] = set()
    for raw in domains:
        key = raw.strip().lower()
        if not key or key == "none":
            continue
        if key not in DOMAIN_MAP:
            valid = ", ".join(sorted(DOMAIN_MAP.keys()) + ["none"])
            raise ValueError(f"Unknown domain '{raw}'. Choose from: {valid}")
        filename = DOMAIN_MAP[key]
        if filename not in seen:
            seen.add(filename)
            resolved.append(filename)
    return resolved


def render_agents_template(
    template_text: str,
    domain_filenames: Sequence[str],
    existing_project: bool,
) -> str:
    """Customize AGENTS.md template for selected domains and adoption mode."""
    lines = normalize_newlines(template_text).splitlines()
    rendered: list[str] = []
    for line in lines:
        if "`DOMAIN_*.md`" in line:
            if domain_filenames:
                for domain_file in domain_filenames:
                    rendered.append(f"- `{domain_file}` — 適用ドメイン固有の技術・テスト規約")
            continue
        rendered.append(line)

    if existing_project:
        rendered.extend(
            [
                "",
                "## 既存プロジェクト導入時の例外・段階適用メモ",
                "- 既存コードへの一括遡及適用・無断リファクタは禁止（新規・変更箇所から段階適用）。",
                "- 既存スタックの例外（該当があれば記入）: （例: 既存UIは現行構成を維持、新規ロジックのみ規約適用）",
            ]
        )
    return "\n".join(rendered) + "\n"


def render_spec_template(
    template_text: str,
    domain_filenames: Sequence[str],
    issue_mode: Literal["none", "enabled"],
) -> str:
    """Customize SPEC.md template with selected domains and Issue mode."""
    text = normalize_newlines(template_text)
    domain_display = (
        " / ".join(f"`{name}`" for name in domain_filenames)
        if domain_filenames
        else "なし（汎用 `CORE_RULES.md` のみ）"
    )
    issue_display = "あり" if issue_mode == "enabled" else "なし"

    lines = text.splitlines()
    out: list[str] = []
    for line in lines:
        if line.startswith("- **適用ドメイン規約**:"):
            out.append(f"- **適用ドメイン規約**: {domain_display}")
        elif line.startswith("- **GitHub Issue 運用**:"):
            out.append(f"- **GitHub Issue 運用**: {issue_display}")
        else:
            out.append(line)
    return "\n".join(out) + "\n"


def classify_sync_file(
    current_hash: str | None,
    recorded_hash: str | None,
    upstream_hash: str,
) -> SyncFileStatus:
    """Determine sync state for a managed rule file without touching disk."""
    if current_hash is None:
        return SyncFileStatus(filename="", state="MISSING", detail="target file missing")
    if current_hash == upstream_hash:
        return SyncFileStatus(filename="", state="UP_TO_DATE", detail="matches latest upstream")
    if recorded_hash is None:
        return SyncFileStatus(
            filename="",
            state="CONFLICT",
            detail="no baseline hash recorded; manual review required",
        )
    if current_hash == recorded_hash:
        return SyncFileStatus(
            filename="",
            state="UPDATE_AVAILABLE",
            detail="clean local copy; safe to update",
        )
    if recorded_hash == upstream_hash:
        return SyncFileStatus(
            filename="",
            state="LOCALLY_MODIFIED",
            detail="locally customized (upstream unchanged)",
        )
    return SyncFileStatus(
        filename="",
        state="CONFLICT",
        detail="both local and upstream changed",
    )


def build_unified_diff(old_text: str, new_text: str, label: str) -> str:
    """Build a readable unified diff between local and upstream versions."""
    old_lines = normalize_newlines(old_text).splitlines(keepends=True)
    new_lines = normalize_newlines(new_text).splitlines(keepends=True)
    diff = difflib.unified_diff(
        old_lines,
        new_lines,
        fromfile=f"local/{label}",
        tofile=f"upstream/{label}",
    )
    return "".join(diff)


# ---------------------------------------------------------------------------
# Filesystem I/O helpers (UTF-8, atomic writes)
# ---------------------------------------------------------------------------


def read_utf8(path: Path) -> str:
    return path.read_text(encoding="utf-8")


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
    if filename == "CORE_RULES.md":
        return source_root / "CORE_RULES.md"
    return source_root / "domains" / filename


def get_upstream_template_path(source_root: Path, target_filename: str) -> Path:
    template_name = TEMPLATE_MAP[target_filename]
    return source_root / "templates" / template_name


def compute_template_hashes(source_root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for target_name in sorted(TEMPLATE_MAP.keys()):
        tpl_path = get_upstream_template_path(source_root, target_name)
        if tpl_path.is_file():
            hashes[target_name] = sha256_text(read_utf8(tpl_path))
    return hashes


def load_meta(target: Path) -> dict[str, object] | None:
    meta_path = target / META_FILENAME
    if not meta_path.is_file():
        return None
    data = json.loads(read_utf8(meta_path))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid metadata format in {meta_path}")
    return data


def save_meta(target: Path, meta: dict[str, object], dry_run: bool) -> None:
    meta_path = target / META_FILENAME
    serialized = json.dumps(meta, ensure_ascii=False, indent=2) + "\n"
    if dry_run:
        LOGGER.info("[dry-run] write %s", meta_path)
        return
    write_utf8_atomic(meta_path, serialized)


# ---------------------------------------------------------------------------
# Local project registry (excluded by .gitignore)
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Core commands: init, status, upgrade
# ---------------------------------------------------------------------------


def run_init(
    source_root: Path,
    target: Path,
    domains: Sequence[str],
    existing_project: bool,
    issue_mode: Literal["none", "enabled"],
    registry_path: Path,
    register: bool,
    dry_run: bool,
) -> list[str]:
    """Initialize or migrate a target project to ai-rules. Idempotent and safe."""
    actions: list[str] = []
    domain_files = resolve_domain_filenames(domains)
    version = read_source_version(source_root)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if not target.exists():
        actions.append(f"CREATE_DIR {target}")
        if not dry_run:
            target.mkdir(parents=True, exist_ok=True)
    elif not target.is_dir():
        raise ValueError(f"Target path is not a directory: {target}")

    existing_meta = load_meta(target) if target.exists() else None
    recorded_files: dict[str, str] = {}
    if isinstance(existing_meta, dict) and isinstance(existing_meta.get("files"), dict):
        recorded_files = {
            str(k): str(v) for k, v in existing_meta["files"].items()
        }

    # Preserve previously selected domains when re-running init without overwriting
    merged_domains: list[str] = []
    if isinstance(existing_meta, dict) and isinstance(existing_meta.get("domains"), list):
        for item in existing_meta["domains"]:
            if isinstance(item, str) and item not in merged_domains:
                merged_domains.append(item)
    for item in domain_files:
        if item not in merged_domains:
            merged_domains.append(item)

    sync_targets = ["CORE_RULES.md", *merged_domains]
    for filename in sync_targets:
        upstream_path = get_upstream_rule_path(source_root, filename)
        upstream_text = read_utf8(upstream_path)
        upstream_hash = sha256_text(upstream_text)
        dest_path = target / filename

        if dest_path.exists():
            current_hash = sha256_text(read_utf8(dest_path))
            if current_hash == upstream_hash:
                actions.append(f"UNCHANGED {filename}")
                recorded_files[filename] = upstream_hash
            else:
                actions.append(f"SKIP_EXISTING {filename} (already exists; use upgrade to sync)")
                recorded_files.setdefault(filename, current_hash)
        else:
            actions.append(f"COPY {filename}")
            if not dry_run:
                write_utf8_atomic(dest_path, upstream_text)
            recorded_files[filename] = upstream_hash

    # Project-owned files: NEVER overwrite if already present
    for target_name in ("AGENTS.md", "SPEC.md", "LESSONS.md"):
        dest_path = target / target_name
        if dest_path.exists():
            actions.append(f"SKIP_OWNED {target_name} (never overwritten)")
            continue
        tpl_text = read_utf8(get_upstream_template_path(source_root, target_name))
        if target_name == "AGENTS.md":
            rendered = render_agents_template(tpl_text, merged_domains, existing_project)
        elif target_name == "SPEC.md":
            rendered = render_spec_template(tpl_text, merged_domains, issue_mode)
        else:
            rendered = tpl_text
        actions.append(f"CREATE {target_name}")
        if not dry_run:
            write_utf8_atomic(dest_path, rendered)

    meta: dict[str, object] = {
        "schema_version": 1,
        "rules_version": version,
        "source_repo": str(source_root.resolve()),
        "domains": merged_domains,
        "existing_project_adoption": existing_project,
        "installed_at": (
            existing_meta.get("installed_at", now_iso)
            if isinstance(existing_meta, dict)
            else now_iso
        ),
        "updated_at": now_iso,
        "files": recorded_files,
        "template_hashes": compute_template_hashes(source_root),
    }
    save_meta(target, meta, dry_run=dry_run)
    actions.append(f"WRITE {META_FILENAME} (v{version})")

    if register:
        added = register_project(registry_path, target, dry_run=dry_run)
        if added:
            actions.append(f"REGISTER {target.resolve()}")
        else:
            actions.append(f"ALREADY_REGISTERED {target.resolve()}")

    return actions


def inspect_project(source_root: Path, target: Path) -> ProjectStatusReport:
    """Inspect a single project without modifying any files."""
    latest_version = read_source_version(source_root)
    if not target.exists():
        return ProjectStatusReport(
            target=target,
            exists=False,
            managed=False,
            installed_version=None,
            latest_version=latest_version,
            domains=(),
            synced_files=(),
            template_updates=(),
            error="NOT_FOUND",
        )

    try:
        meta = load_meta(target)
    except (ValueError, json.JSONDecodeError) as exc:
        return ProjectStatusReport(
            target=target,
            exists=True,
            managed=False,
            installed_version=None,
            latest_version=latest_version,
            domains=(),
            synced_files=(),
            template_updates=(),
            error=f"INVALID_META: {exc}",
        )

    if meta is None:
        return ProjectStatusReport(
            target=target,
            exists=True,
            managed=False,
            installed_version=None,
            latest_version=latest_version,
            domains=(),
            synced_files=(),
            template_updates=(),
            error="NOT_MANAGED (.ai-rules.json missing)",
        )

    installed_version = str(meta.get("rules_version", "unknown"))
    raw_domains = meta.get("domains", [])
    domains = tuple(str(d) for d in raw_domains) if isinstance(raw_domains, list) else ()
    raw_files = meta.get("files", {})
    recorded_files = (
        {str(k): str(v) for k, v in raw_files.items()}
        if isinstance(raw_files, dict)
        else {}
    )

    sync_statuses: list[SyncFileStatus] = []
    for filename in ("CORE_RULES.md", *domains):
        upstream_path = get_upstream_rule_path(source_root, filename)
        if not upstream_path.is_file():
            sync_statuses.append(
                SyncFileStatus(filename, "CONFLICT", "upstream file missing in ai-rules")
            )
            continue
        upstream_hash = sha256_text(read_utf8(upstream_path))
        dest_path = target / filename
        current_hash = (
            sha256_text(read_utf8(dest_path)) if dest_path.is_file() else None
        )
        classified = classify_sync_file(
            current_hash=current_hash,
            recorded_hash=recorded_files.get(filename),
            upstream_hash=upstream_hash,
        )
        sync_statuses.append(
            SyncFileStatus(filename=filename, state=classified.state, detail=classified.detail)
        )

    template_updates: list[str] = []
    raw_tpl_hashes = meta.get("template_hashes", {})
    recorded_tpl_hashes = (
        {str(k): str(v) for k, v in raw_tpl_hashes.items()}
        if isinstance(raw_tpl_hashes, dict)
        else {}
    )
    latest_tpl_hashes = compute_template_hashes(source_root)
    for tpl_target, latest_hash in latest_tpl_hashes.items():
        if recorded_tpl_hashes.get(tpl_target) != latest_hash:
            template_updates.append(tpl_target)

    return ProjectStatusReport(
        target=target,
        exists=True,
        managed=True,
        installed_version=installed_version,
        latest_version=latest_version,
        domains=domains,
        synced_files=tuple(sync_statuses),
        template_updates=tuple(template_updates),
    )


def run_upgrade(
    source_root: Path,
    target: Path,
    dry_run: bool,
    write_incoming: bool,
    force: bool,
    show_diff: bool,
) -> tuple[list[str], bool]:
    """Safely upgrade synced rule files in a managed project.

    Project-owned files (SPEC.md, LESSONS.md, AGENTS.md) are NEVER overwritten.
    Returns (action_log, had_conflict_or_error).
    """
    actions: list[str] = []
    report = inspect_project(source_root, target)
    if report.error is not None:
        actions.append(f"ERROR {target}: {report.error}")
        return actions, True

    meta = load_meta(target)
    assert meta is not None
    raw_files = meta.get("files", {})
    recorded_files = (
        {str(k): str(v) for k, v in raw_files.items()}
        if isinstance(raw_files, dict)
        else {}
    )

    had_conflict = False
    meta_dirty = False

    for file_status in report.synced_files:
        filename = file_status.filename
        if filename in PROJECT_OWNED_FILES:
            actions.append(f"SKIP_OWNED {filename} (never overwritten)")
            continue

        upstream_path = get_upstream_rule_path(source_root, filename)
        upstream_text = read_utf8(upstream_path)
        upstream_hash = sha256_text(upstream_text)
        dest_path = target / filename

        if file_status.state == "UP_TO_DATE":
            actions.append(f"UP_TO_DATE {filename}")
            if recorded_files.get(filename) != upstream_hash:
                recorded_files[filename] = upstream_hash
                meta_dirty = True
            continue

        if file_status.state in ("UPDATE_AVAILABLE", "MISSING"):
            verb = "RESTORE" if file_status.state == "MISSING" else "UPDATE"
            actions.append(f"{verb} {filename}")
            if show_diff and dest_path.is_file():
                diff_text = build_unified_diff(read_utf8(dest_path), upstream_text, filename)
                if diff_text:
                    actions.append(diff_text.rstrip("\n"))
            if not dry_run:
                write_utf8_atomic(dest_path, upstream_text)
            recorded_files[filename] = upstream_hash
            meta_dirty = True
            continue

        # LOCALLY_MODIFIED or CONFLICT
        local_text = read_utf8(dest_path) if dest_path.is_file() else ""
        if force:
            bak_path = target / f"{filename}.bak"
            actions.append(f"FORCE_UPDATE {filename} (backup -> {bak_path.name})")
            if not dry_run:
                write_utf8_atomic(bak_path, local_text)
                write_utf8_atomic(dest_path, upstream_text)
            recorded_files[filename] = upstream_hash
            meta_dirty = True
        else:
            had_conflict = True
            actions.append(f"SKIP_{file_status.state} {filename} ({file_status.detail})")
            if show_diff:
                diff_text = build_unified_diff(local_text, upstream_text, filename)
                if diff_text:
                    actions.append(diff_text.rstrip("\n"))
            if write_incoming:
                incoming_path = target / f"{filename}.incoming"
                actions.append(f"WRITE_INCOMING {incoming_path.name}")
                if not dry_run:
                    write_utf8_atomic(incoming_path, upstream_text)

    # Notify template changes without ever overwriting project-owned files
    for tpl_name in report.template_updates:
        actions.append(
            f"TEMPLATE_UPDATED {tpl_name} (project-owned: NOT overwritten; review {TEMPLATE_MAP[tpl_name]})"
        )

    latest_version = read_source_version(source_root)
    latest_tpl_hashes = compute_template_hashes(source_root)
    tpl_dirty = bool(report.template_updates)
    if not had_conflict and (
        meta_dirty or tpl_dirty or meta.get("rules_version") != latest_version
    ):
        meta["rules_version"] = latest_version
        meta["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        meta["files"] = recorded_files
        meta["template_hashes"] = latest_tpl_hashes
        save_meta(target, meta, dry_run=dry_run)
        actions.append(f"UPDATE_META {META_FILENAME} -> v{latest_version}")
    elif meta_dirty:
        meta["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        meta["files"] = recorded_files
        save_meta(target, meta, dry_run=dry_run)
        actions.append(f"UPDATE_META {META_FILENAME} (partial; conflicts remain)")

    return actions, had_conflict


# ---------------------------------------------------------------------------
# CLI presentation & entrypoint
# ---------------------------------------------------------------------------


def format_status_report(report: ProjectStatusReport) -> str:
    lines: list[str] = [f"=== {report.target} ==="]
    if report.error is not None:
        lines.append(f"  status : {report.error}")
        return "\n".join(lines)

    lines.append(
        f"  version: {report.installed_version} (latest: {report.latest_version})"
    )
    lines.append(
        f"  domains: {', '.join(report.domains) if report.domains else 'none'}"
    )
    for item in report.synced_files:
        lines.append(f"  [{item.state:16}] {item.filename} - {item.detail}")
    for tpl_name in report.template_updates:
        lines.append(
            f"  [TEMPLATE_NOTICE ] {tpl_name} - upstream template changed (manual review)"
        )
    return "\n".join(lines)


def resolve_targets(
    target_args: Sequence[str],
    all_flag: bool,
    registry_path: Path,
) -> list[Path]:
    if all_flag:
        registered = load_registry(registry_path)
        return [Path(p) for p in registered]
    return [Path(p) for p in target_args]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sync_rules.py",
        description="Initialize, inspect, and safely upgrade ai-rules across projects.",
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=REPO_ROOT,
        help="Path to ai-rules source repository (default: auto-detected).",
    )
    parser.add_argument(
        "--registry",
        type=Path,
        default=DEFAULT_REGISTRY_PATH,
        help="Path to local project registry JSON.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # init
    init_p = subparsers.add_parser(
        "init", help="Apply ai-rules to a new or existing project."
    )
    init_p.add_argument("target", type=Path, help="Target project directory.")
    init_p.add_argument(
        "--domain",
        action="append",
        default=[],
        help="Domain rule to include: chrome, python, web, none (repeatable).",
    )
    init_p.add_argument(
        "--existing",
        action="store_true",
        help="Existing project mode (adds gradual-adoption section to AGENTS.md).",
    )
    init_p.add_argument(
        "--issue-mode",
        choices=("none", "enabled"),
        default="none",
        help="Initial GitHub Issue mode recorded in SPEC.md (default: none).",
    )
    init_p.add_argument(
        "--no-register",
        action="store_true",
        help="Do not register target in local projects registry.",
    )
    init_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview changes without writing any files.",
    )

    # status
    status_p = subparsers.add_parser(
        "status", help="Inspect installed version and sync status."
    )
    status_p.add_argument("targets", nargs="*", help="Target project directories.")
    status_p.add_argument(
        "--all",
        action="store_true",
        help="Inspect all registered projects.",
    )

    # upgrade
    upgrade_p = subparsers.add_parser(
        "upgrade", help="Safely upgrade synced rule files in managed projects."
    )
    upgrade_p.add_argument("targets", nargs="*", help="Target project directories.")
    upgrade_p.add_argument(
        "--all",
        action="store_true",
        help="Upgrade all registered projects.",
    )
    upgrade_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview upgrade actions without modifying files.",
    )
    upgrade_p.add_argument(
        "--write-incoming",
        action="store_true",
        help="Write *.incoming files when local modifications prevent auto-update.",
    )
    upgrade_p.add_argument(
        "--diff",
        action="store_true",
        help="Show unified diff for updated or conflicting files.",
    )
    upgrade_p.add_argument(
        "--force",
        action="store_true",
        help="Overwrite locally modified synced rules after creating a .bak backup (project-owned files are still never overwritten).",
    )

    # list / register / unregister
    subparsers.add_parser("list", help="List registered projects.")

    reg_p = subparsers.add_parser(
        "register", help="Register an existing project path in local registry."
    )
    reg_p.add_argument("target", type=Path, help="Project directory to register.")
    reg_p.add_argument("--dry-run", action="store_true")

    unreg_p = subparsers.add_parser(
        "unregister", help="Remove a project path from local registry."
    )
    unreg_p.add_argument("target", type=Path, help="Project directory to unregister.")
    unreg_p.add_argument("--dry-run", action="store_true")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    source_root: Path = args.source.resolve()
    registry_path: Path = args.registry.resolve()

    try:
        if args.command == "init":
            actions = run_init(
                source_root=source_root,
                target=args.target,
                domains=args.domain,
                existing_project=args.existing,
                issue_mode=args.issue_mode,
                registry_path=registry_path,
                register=not args.no_register,
                dry_run=args.dry_run,
            )
            prefix = "[dry-run] " if args.dry_run else ""
            for act in actions:
                sys.stdout.write(f"{prefix}{act}\n")
            return 0

        if args.command == "status":
            targets = resolve_targets(args.targets, args.all, registry_path)
            if not targets:
                sys.stdout.write("No target projects specified or registered.\n")
                return 0
            has_error = False
            for target in targets:
                report = inspect_project(source_root, target)
                sys.stdout.write(format_status_report(report) + "\n")
                if report.error is not None:
                    has_error = True
            return 1 if has_error else 0

        if args.command == "upgrade":
            targets = resolve_targets(args.targets, args.all, registry_path)
            if not targets:
                sys.stdout.write("No target projects specified or registered.\n")
                return 0
            any_conflict = False
            prefix = "[dry-run] " if args.dry_run else ""
            for target in targets:
                sys.stdout.write(f"=== {target} ===\n")
                actions, had_conflict = run_upgrade(
                    source_root=source_root,
                    target=target,
                    dry_run=args.dry_run,
                    write_incoming=args.write_incoming,
                    force=args.force,
                    show_diff=args.diff,
                )
                for act in actions:
                    sys.stdout.write(f"  {prefix}{act}\n")
                if had_conflict:
                    any_conflict = True
            return 1 if any_conflict else 0

        if args.command == "list":
            projects = load_registry(registry_path)
            if not projects:
                sys.stdout.write("No registered projects.\n")
                return 0
            for item in projects:
                marker = "OK" if Path(item).exists() else "NOT_FOUND"
                sys.stdout.write(f"[{marker:9}] {item}\n")
            return 0

        if args.command == "register":
            added = register_project(registry_path, args.target, dry_run=args.dry_run)
            status_word = "REGISTERED" if added else "ALREADY_REGISTERED"
            sys.stdout.write(f"{status_word} {args.target.resolve()}\n")
            return 0

        if args.command == "unregister":
            removed = unregister_project(registry_path, args.target, dry_run=args.dry_run)
            status_word = "UNREGISTERED" if removed else "NOT_REGISTERED"
            sys.stdout.write(f"{status_word} {args.target.resolve()}\n")
            return 0

    except (ValueError, OSError, json.JSONDecodeError) as exc:
        LOGGER.error("%s", exc)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
