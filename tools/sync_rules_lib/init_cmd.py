"""Project initialization workflow (init command)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Sequence

from sync_rules_lib.fs import (
    compute_template_hashes,
    find_root_file_case_insensitive,
    get_upstream_gitignore_template_path,
    get_upstream_rule_path,
    get_upstream_template_path,
    load_meta,
    read_source_version,
    read_utf8,
    register_project,
    save_meta,
    scan_name_collisions,
    write_utf8_atomic,
)
from sync_rules_lib.logic import (
    find_missing_gitignore_patterns,
    render_agents_template,
    render_spec_template,
    resolve_domain_filenames,
    resolve_profile,
    sha256_text,
)
from sync_rules_lib.models import (
    CollisionHit,
    DEFAULT_PROFILE,
    GITIGNORE_FILENAME,
    META_FILENAME,
    PROJECT_OWNED_FILES,
    ProjectMeta,
)


def run_init(
    source_root: Path,
    target: Path,
    domains: Sequence[str],
    existing_project: bool,
    issue_mode: Literal["none", "enabled"],
    registry_path: Path,
    register: bool,
    dry_run: bool,
    allow_existing_collisions: bool = False,
    write_incoming: bool = False,
    profile: str | None = None,
) -> tuple[list[str], bool]:
    """Initialize or migrate a target project to ai-rules.

    Stops without writing anything if same-name files already exist in root
    or subdirectories on initial adoption unless allow_existing_collisions=True.
    Returns (action_log, blocked_by_collision).
    """
    actions: list[str] = []
    version = read_source_version(source_root)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if '"' in str(target):
        raise ValueError(
            f"Invalid target path (contains literal quote character): {target}. "
            "Remove escaped quotes (e.g. use '.' or an unescaped path)."
        )

    if target.exists() and not target.is_dir():
        raise ValueError(f"Target path is not a directory: {target}")

    if target.expanduser().resolve() == source_root.expanduser().resolve():
        raise ValueError(
            f"Target project cannot be the same directory as parent ai-rules repository: {target}"
        )

    existing_meta = load_meta(target) if target.exists() else None
    is_initial_adoption = existing_meta is None

    if existing_meta is not None:
        existing_profile = resolve_profile(existing_meta.profile).name
        if profile is not None:
            requested_profile = resolve_profile(profile).name
            if requested_profile != existing_profile:
                raise ValueError(
                    f"Target project is already managed with profile '{existing_profile}'; "
                    f"cannot switch profile to '{requested_profile}' via init."
                )
        effective_profile = existing_profile
    else:
        effective_profile = resolve_profile(profile or DEFAULT_PROFILE).name

    profile_spec = resolve_profile(effective_profile)
    domain_files = resolve_domain_filenames(domains, profile=effective_profile)

    upstream_core = get_upstream_rule_path(source_root, profile_spec.core_filename)
    if not upstream_core.is_file():
        raise ValueError(
            f"Upstream core rule file missing for profile '{effective_profile}': {upstream_core}"
        )
    for target_name in ("AGENTS.md", "SPEC.md", "LESSONS.md"):
        tpl_path = get_upstream_template_path(
            source_root, target_name, profile=effective_profile
        )
        if not tpl_path.is_file():
            raise ValueError(
                f"Upstream template file missing for profile '{effective_profile}': {tpl_path}"
            )

    recorded_files = dict(existing_meta.files) if existing_meta is not None else {}
    effective_existing_project = (
        existing_meta.existing_project_adoption if existing_meta is not None else False
    ) or existing_project
    known_subdirs = (
        set(existing_meta.known_subdir_collisions) if existing_meta is not None else set()
    )

    # Preserve previously selected domains when re-running init without overwriting
    existing_domains_set = (
        set(existing_meta.domains) if existing_meta is not None else set()
    )
    merged_domains: list[str] = (
        list(existing_meta.domains) if existing_meta is not None else []
    )
    newly_added_domains: list[str] = []
    for item in domain_files:
        if item not in merged_domains:
            merged_domains.append(item)
        if existing_meta is not None and item not in existing_domains_set:
            newly_added_domains.append(item)

    sync_targets = [profile_spec.core_filename, *merged_domains]
    planned_names = [*sync_targets, "AGENTS.md", "SPEC.md", "LESSONS.md"]

    # Pre-flight collision scan across root AND subdirectories
    all_collisions = scan_name_collisions(target, planned_names) if target.exists() else []
    subdir_collisions = [h for h in all_collisions if h.location == "SUBDIR"]
    blocking_collisions: list[CollisionHit] = []

    if is_initial_adoption:
        blocking_collisions = list(all_collisions)
    else:
        for hit in all_collisions:
            if hit.location == "SUBDIR" and hit.relative_path not in known_subdirs:
                blocking_collisions.append(hit)
            elif (
                hit.location == "ROOT"
                and hit.canonical_name not in PROJECT_OWNED_FILES
                and hit.canonical_name not in recorded_files
            ):
                blocking_collisions.append(hit)

    for hit in blocking_collisions:
        actions.append(
            f"COLLISION_{hit.location} {hit.relative_path} (conflicts with {hit.canonical_name})"
        )

    if blocking_collisions and not allow_existing_collisions:
        actions.append(
            "ABORTED_ON_COLLISION: Existing same-name files detected in root or subdirectories. Nothing was written."
        )
        actions.append(
            "HINT: Review/consolidate existing files first, or re-run with --allow-existing-collisions (add --write-incoming to export *.incoming files for safe merge)."
        )
        return actions, True

    if not target.exists():
        actions.append(f"CREATE_DIR {target}")
        if not dry_run:
            target.mkdir(parents=True, exist_ok=True)

    for hit in subdir_collisions:
        actions.append(
            f"WARN_SUBDIR_COLLISION {hit.relative_path} (kept untouched; watch for duplicate with root {hit.canonical_name})"
        )

    for filename in sync_targets:
        upstream_path = get_upstream_rule_path(source_root, filename)
        if not upstream_path.is_file():
            actions.append(
                f"SKIP_MISSING_UPSTREAM {filename} (upstream file missing in ai-rules)"
            )
            continue
        upstream_text = read_utf8(upstream_path)
        upstream_hash = sha256_text(upstream_text)
        dest_path = target / filename

        # Prefer on-disk casing from scan_name_collisions so Windows/POSIX behave consistently
        root_case_hits = [
            h for h in all_collisions if h.location == "ROOT" and h.canonical_name == filename
        ]
        if root_case_hits or dest_path.exists():
            actual_path = (
                target / root_case_hits[0].relative_path
                if root_case_hits
                else dest_path
            )
            try:
                current_hash: str | None = sha256_text(read_utf8(actual_path))
            except UnicodeDecodeError:
                current_hash = None
            if current_hash == upstream_hash and actual_path.name == filename:
                actions.append(f"UNCHANGED {filename}")
                recorded_files[filename] = upstream_hash
            else:
                # Never overwrite pre-existing rule files and never record an unmanaged
                # file's hash as a clean baseline (prevents accidental overwrite on upgrade).
                actions.append(
                    f"SKIP_EXISTING {actual_path.name} (preserved untouched; unmanaged baseline)"
                )
                if write_incoming:
                    incoming_path = target / f"{filename}.incoming"
                    actions.append(f"WRITE_INCOMING {incoming_path.name}")
                    if not dry_run:
                        write_utf8_atomic(incoming_path, upstream_text)
        else:
            actions.append(f"COPY {filename}")
            if not dry_run:
                write_utf8_atomic(dest_path, upstream_text)
            recorded_files[filename] = upstream_hash

    # Project-owned files: NEVER overwrite if already present
    for target_name in ("AGENTS.md", "SPEC.md", "LESSONS.md"):
        dest_path = target / target_name
        root_case_hits = [
            h for h in all_collisions if h.location == "ROOT" and h.canonical_name == target_name
        ]
        tpl_text = read_utf8(
            get_upstream_template_path(source_root, target_name, profile=effective_profile)
        )
        if target_name == "AGENTS.md":
            rendered = render_agents_template(
                tpl_text,
                merged_domains,
                effective_existing_project,
                subdir_collisions=subdir_collisions,
                profile=effective_profile,
            )
        elif target_name == "SPEC.md":
            rendered = render_spec_template(
                tpl_text,
                merged_domains,
                issue_mode,
                profile=effective_profile,
            )
        else:
            rendered = tpl_text

        if root_case_hits or dest_path.exists():
            actual_name = (
                root_case_hits[0].relative_path if root_case_hits else dest_path.name
            )
            actions.append(f"SKIP_OWNED {actual_name} (never overwritten)")
            if write_incoming:
                incoming_path = target / f"{target_name}.incoming"
                actions.append(f"WRITE_INCOMING {incoming_path.name}")
                if not dry_run:
                    write_utf8_atomic(incoming_path, rendered)
            continue

        actions.append(f"CREATE {target_name}")
        if not dry_run:
            write_utf8_atomic(dest_path, rendered)

    # When attaching domains to an already-managed project, remind the user/AI
    # to reference newly added DOMAIN_*.md files in project-owned AGENTS.md / SPEC.md.
    if newly_added_domains and target.exists():
        agents_path = find_root_file_case_insensitive(target, "AGENTS.md")
        if agents_path is not None:
            try:
                agents_text = read_utf8(agents_path)
            except (OSError, UnicodeDecodeError):
                agents_text = ""
            missing_in_agents = [d for d in newly_added_domains if d not in agents_text]
            for domain_file in missing_in_agents:
                actions.append(
                    f"HINT_UPDATE_OWNED {agents_path.name} "
                    f"(add reference for newly attached domain: - `{domain_file}` — 適用ドメイン固有の技術・テスト規約)"
                )

        spec_path = find_root_file_case_insensitive(target, "SPEC.md")
        if spec_path is not None:
            try:
                spec_text = read_utf8(spec_path)
            except (OSError, UnicodeDecodeError):
                spec_text = ""
            missing_in_spec = [d for d in newly_added_domains if d not in spec_text]
            if missing_in_spec:
                refs = " / ".join(f"`{d}`" for d in missing_in_spec)
                actions.append(
                    f"HINT_UPDATE_OWNED {spec_path.name} "
                    f"(update 適用ドメイン規約 to include: {refs})"
                )

    # .gitignore: single universal template, created only when absent (never blocks collisions, never overwritten)
    gitignore_tpl_path = get_upstream_gitignore_template_path(source_root)
    existing_gitignore = (
        find_root_file_case_insensitive(target, GITIGNORE_FILENAME)
        if target.exists()
        else None
    )
    if existing_gitignore is not None:
        actions.append(f"SKIP_OWNED {existing_gitignore.name} (never overwritten)")
        has_node = effective_profile != "docs" and (
            "DOMAIN_WEB_TS.md" in merged_domains
            or "DOMAIN_CHROME_EXT.md" in merged_domains
            or (target / "package.json").is_file()
        )
        has_python = effective_profile != "docs" and (
            "DOMAIN_PYTHON.md" in merged_domains
            or (target / "pyproject.toml").is_file()
            or (target / "requirements.txt").is_file()
        )
        try:
            missing_patterns = find_missing_gitignore_patterns(
                read_utf8(existing_gitignore),
                has_node=has_node,
                has_python=has_python,
            )
        except (OSError, UnicodeDecodeError):
            actions.append(
                f"WARN_GITIGNORE_UNREADABLE {existing_gitignore.name} (could not inspect recommended patterns)"
            )
        else:
            if missing_patterns:
                actions.append(
                    f"WARN_GITIGNORE_MISSING {existing_gitignore.name} (missing recommended: {', '.join(missing_patterns)})"
                )
    elif gitignore_tpl_path.is_file():
        actions.append(f"CREATE {GITIGNORE_FILENAME}")
        if not dry_run:
            write_utf8_atomic(
                target / GITIGNORE_FILENAME, read_utf8(gitignore_tpl_path)
            )

    current_known_subdirs = tuple(
        sorted({h.relative_path for h in subdir_collisions}, key=str.lower)
    )
    meta = ProjectMeta(
        schema_version=1,
        rules_version=version,
        domains=tuple(merged_domains),
        existing_project_adoption=effective_existing_project,
        installed_at=(
            existing_meta.installed_at
            if existing_meta is not None and existing_meta.installed_at
            else now_iso
        ),
        updated_at=now_iso,
        files=recorded_files,
        template_hashes=compute_template_hashes(source_root, profile=effective_profile),
        known_subdir_collisions=current_known_subdirs,
        profile=effective_profile,
    )
    save_meta(target, meta, dry_run=dry_run)
    actions.append(f"WRITE {META_FILENAME} (v{version}, profile={effective_profile})")

    if register:
        added = register_project(registry_path, target, dry_run=dry_run)
        if added:
            actions.append(f"REGISTER {target.resolve()}")
        else:
            actions.append(f"ALREADY_REGISTERED {target.resolve()}")

    return actions, False
