"""Project inspection (status) and upgrade workflows."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from sync_rules_lib.fs import (
    compute_template_hashes,
    find_root_file_case_insensitive,
    get_upstream_rule_path,
    get_upstream_template_relpath,
    load_meta,
    read_source_version,
    read_utf8,
    save_meta,
    scan_name_collisions,
    write_utf8_atomic,
)
from sync_rules_lib.logic import (
    build_unified_diff,
    classify_sync_file,
    resolve_profile,
    sha256_text,
)
from sync_rules_lib.models import (
    META_FILENAME,
    PROJECT_OWNED_FILES,
    ProjectStatusReport,
    SyncFileStatus,
)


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
    except (ValueError, json.JSONDecodeError, OSError) as exc:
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

    try:
        profile_spec = resolve_profile(meta.profile)
    except ValueError as exc:
        return ProjectStatusReport(
            target=target,
            exists=True,
            managed=True,
            installed_version=meta.rules_version,
            latest_version=latest_version,
            domains=meta.domains,
            synced_files=(),
            template_updates=(),
            error=f"INVALID_PROFILE: {exc}",
            profile=meta.profile,
        )

    sync_statuses: list[SyncFileStatus] = []
    for filename in (profile_spec.core_filename, *meta.domains):
        upstream_path = get_upstream_rule_path(source_root, filename)
        if not upstream_path.is_file():
            sync_statuses.append(
                SyncFileStatus(filename, "CONFLICT", "upstream file missing in ai-rules")
            )
            continue
        upstream_hash = sha256_text(read_utf8(upstream_path))
        actual_path = find_root_file_case_insensitive(target, filename)
        if actual_path is not None and actual_path.name != filename:
            sync_statuses.append(
                SyncFileStatus(
                    filename=filename,
                    state="CONFLICT",
                    detail=f"case mismatch with existing root file '{actual_path.name}'; manual review required",
                )
            )
            continue
        try:
            current_hash = (
                sha256_text(read_utf8(actual_path)) if actual_path is not None else None
            )
        except (OSError, UnicodeDecodeError) as exc:
            return ProjectStatusReport(
                target=target,
                exists=True,
                managed=True,
                installed_version=meta.rules_version,
                latest_version=latest_version,
                domains=meta.domains,
                synced_files=tuple(sync_statuses),
                template_updates=(),
                error=f"READ_ERROR ({filename}): {exc}",
                profile=profile_spec.name,
            )
        classified = classify_sync_file(
            current_hash=current_hash,
            recorded_hash=meta.files.get(filename),
            upstream_hash=upstream_hash,
        )
        sync_statuses.append(
            SyncFileStatus(
                filename=filename, state=classified.state, detail=classified.detail
            )
        )

    latest_tpl_hashes = compute_template_hashes(source_root, profile=profile_spec.name)
    template_updates = tuple(
        tpl_target
        for tpl_target, latest_hash in latest_tpl_hashes.items()
        if meta.template_hashes.get(tpl_target) != latest_hash
    )

    subdir_hits = tuple(
        h
        for h in scan_name_collisions(
            target,
            (
                profile_spec.core_filename,
                *meta.domains,
                "AGENTS.md",
                "SPEC.md",
                "LESSONS.md",
            ),
        )
        if h.location == "SUBDIR"
    )

    return ProjectStatusReport(
        target=target,
        exists=True,
        managed=True,
        installed_version=meta.rules_version,
        latest_version=latest_version,
        domains=meta.domains,
        synced_files=tuple(sync_statuses),
        template_updates=template_updates,
        subdir_collisions=subdir_hits,
        profile=profile_spec.name,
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
    recorded_files = dict(meta.files)

    had_conflict = False
    meta_dirty = False

    for file_status in report.synced_files:
        filename = file_status.filename
        if filename in PROJECT_OWNED_FILES:
            actions.append(f"SKIP_OWNED {filename} (never overwritten)")
            continue

        upstream_path = get_upstream_rule_path(source_root, filename)
        if not upstream_path.is_file():
            had_conflict = True
            actions.append(f"SKIP_{file_status.state} {filename} ({file_status.detail})")
            continue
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
        actual_path = find_root_file_case_insensitive(target, filename) or dest_path
        local_text = read_utf8(actual_path) if actual_path.is_file() else ""
        if force:
            bak_path = target / f"{filename}.bak"
            actions.append(f"FORCE_UPDATE {filename} (backup -> {bak_path.name})")
            if not dry_run:
                write_utf8_atomic(bak_path, local_text)
                if actual_path.is_file() and actual_path.name != filename:
                    actual_path.unlink(missing_ok=True)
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
        tpl_rel = get_upstream_template_relpath(tpl_name, profile=report.profile)
        actions.append(
            f"TEMPLATE_UPDATED {tpl_name} (project-owned: NOT overwritten; review {tpl_rel})"
        )

    latest_version = read_source_version(source_root)
    latest_tpl_hashes = compute_template_hashes(source_root, profile=report.profile)
    tpl_dirty = bool(report.template_updates)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if not had_conflict and (
        meta_dirty or tpl_dirty or meta.rules_version != latest_version
    ):
        meta.rules_version = latest_version
        meta.updated_at = now_iso
        meta.files = recorded_files
        meta.template_hashes = latest_tpl_hashes
        save_meta(target, meta, dry_run=dry_run)
        actions.append(f"UPDATE_META {META_FILENAME} -> v{latest_version}")
    elif meta_dirty:
        meta.updated_at = now_iso
        meta.files = recorded_files
        save_meta(target, meta, dry_run=dry_run)
        actions.append(f"UPDATE_META {META_FILENAME} (partial; conflicts remain)")

    return actions, had_conflict
