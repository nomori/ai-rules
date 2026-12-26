"""CLI command dispatch, status formatting, and entrypoint."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import sys
from typing import Sequence

from sync_rules_lib.ai_mode import build_ai_mode_report, format_ai_mode_markdown
from sync_rules_lib.cli_parser import build_parser
from sync_rules_lib.fs import load_registry, register_project, unregister_project
from sync_rules_lib.html_report import (
    generate_html_dashboard,
    resolve_default_html_path,
)
from sync_rules_lib.init_cmd import run_init
from sync_rules_lib.models import ProjectStatusReport, REPO_ROOT
from sync_rules_lib.promote_cmd import run_collect, run_propose
from sync_rules_lib.source import (
    is_valid_source_root,
    resolve_registry_path,
    resolve_source_root,
    run_setup,
    validate_source_root,
)
from sync_rules_lib.upgrade_cmd import inspect_project, run_upgrade

LOGGER = logging.getLogger("ai_rules.sync")


def format_status_report(report: ProjectStatusReport) -> str:
    lines: list[str] = [f"=== {report.target} ==="]
    if report.error is not None:
        lines.append(f"  status : {report.error}")
        return "\n".join(lines)

    lines.append(
        f"  version: {report.installed_version} (latest: {report.latest_version})"
    )
    lines.append(f"  profile: {report.profile}")
    lines.append(
        f"  domains: {', '.join(report.domains) if report.domains else 'none'}"
    )
    for item in report.synced_files:
        lines.append(f"  [{item.state:16}] {item.filename} - {item.detail}")
    for tpl_name in report.template_updates:
        lines.append(
            f"  [TEMPLATE_NOTICE ] {tpl_name} - upstream template changed (manual review)"
        )
    for hit in report.subdir_collisions:
        lines.append(
            f"  [SUBDIR_SAME_NAME] {hit.relative_path} - same name as root {hit.canonical_name}"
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


def _pick_setup_source(explicit_source: Path | None, source_dir: Path | None) -> Path:
    if source_dir is not None:
        return source_dir
    if explicit_source is not None:
        return explicit_source
    cwd = Path.cwd()
    if is_valid_source_root(cwd):
        return cwd
    return REPO_ROOT


def _emit_ai_mode(
    source_root: Path,
    target: Path,
    domains: Sequence[str],
    fmt: str,
    profile: str | None = None,
) -> int:
    report = build_ai_mode_report(
        source_root=source_root,
        target=target,
        requested_domains=domains,
        requested_profile=profile,
    )
    if fmt == "markdown":
        sys.stdout.write(format_ai_mode_markdown(report))
    else:
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    config_path: Path = args.config.expanduser().resolve()

    try:
        if args.command == "setup":
            setup_source = _pick_setup_source(args.source, args.source_dir)
            actions = run_setup(
                source_root=setup_source,
                config_path=config_path,
                remote_url=args.remote_url,
                dry_run=args.dry_run,
                install_skill=args.install_skill,
                skill_dest_dir=args.skill_dir,
            )
            prefix = "[dry-run] " if args.dry_run else ""
            for act in actions:
                sys.stdout.write(f"{prefix}{act}\n")
            return 0

        source_root = resolve_source_root(args.source, config_path=config_path)
        if args.command in (
            "ai-mode",
            "init",
            "status",
            "dashboard",
            "upgrade",
            "pull",
            "propose",
            "collect",
        ):
            source_root = validate_source_root(source_root)
        registry_path = resolve_registry_path(args.registry, source_root)

        if args.command == "ai-mode":
            return _emit_ai_mode(
                source_root, args.target, args.domain, args.format, profile=args.profile
            )

        if args.command == "init":
            if args.ai_mode:
                return _emit_ai_mode(
                    source_root,
                    args.target,
                    args.domain,
                    args.format,
                    profile=args.profile,
                )
            actions, blocked = run_init(
                source_root=source_root,
                target=args.target,
                domains=args.domain,
                existing_project=args.existing,
                issue_mode=args.issue_mode,
                registry_path=registry_path,
                register=not args.no_register,
                dry_run=args.dry_run,
                allow_existing_collisions=args.allow_existing_collisions,
                write_incoming=args.write_incoming,
                profile=args.profile,
            )
            prefix = "[dry-run] " if args.dry_run else ""
            for act in actions:
                sys.stdout.write(f"{prefix}{act}\n")
            return 1 if blocked else 0

        if args.command == "status":
            targets = resolve_targets(args.targets, args.all, registry_path)
            if not targets and args.html is None:
                sys.stdout.write("No target projects specified or registered.\n")
                return 0
            has_error = False
            for target in targets:
                try:
                    report = inspect_project(source_root, target)
                    sys.stdout.write(format_status_report(report) + "\n")
                    if report.error is not None:
                        has_error = True
                except (ValueError, OSError, json.JSONDecodeError) as exc:
                    has_error = True
                    sys.stdout.write(f"=== {target} ===\n  status : ERROR: {exc}\n")
            if args.html is not None:
                out_path = (
                    resolve_default_html_path(source_root)
                    if args.html == "__DEFAULT__"
                    else Path(args.html)
                )
                actions, html_err = generate_html_dashboard(
                    source_root=source_root,
                    targets=targets,
                    output_path=out_path,
                    dry_run=args.dry_run,
                    open_browser=args.open,
                )
                prefix = "[dry-run] " if args.dry_run else ""
                for act in actions:
                    sys.stdout.write(f"{prefix}{act}\n")
                has_error = has_error or html_err
            return 1 if has_error else 0

        if args.command == "dashboard":
            use_all = args.all or not args.targets
            targets = resolve_targets(args.targets, use_all, registry_path)
            out_path = (
                args.output
                if args.output is not None
                else resolve_default_html_path(source_root)
            )
            actions, has_error = generate_html_dashboard(
                source_root=source_root,
                targets=targets,
                output_path=out_path,
                dry_run=args.dry_run,
                open_browser=args.open,
            )
            prefix = "[dry-run] " if args.dry_run else ""
            for act in actions:
                sys.stdout.write(f"{prefix}{act}\n")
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
                try:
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
                except (ValueError, OSError, json.JSONDecodeError) as exc:
                    any_conflict = True
                    sys.stdout.write(f"  {prefix}ERROR {target}: {exc}\n")
            return 1 if any_conflict else 0

        if args.command == "pull":
            if args.ai_mode:
                return _emit_ai_mode(source_root, args.target, (), args.format)
            target = args.target.resolve()
            prefix = "[dry-run] " if args.dry_run else ""
            sys.stdout.write(f"=== {target} (source: {source_root}) ===\n")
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
            if args.register and (target / ".ai-rules.json").is_file():
                added = register_project(registry_path, target, dry_run=args.dry_run)
                word = "REGISTER" if added else "ALREADY_REGISTERED"
                sys.stdout.write(f"  {prefix}{word} {target}\n")
            return 1 if had_conflict else 0

        if args.command == "propose":
            target = args.target.resolve()
            actions, had_error = run_propose(
                source_root=source_root,
                target=target,
                manual_notes=args.note,
                dry_run=args.dry_run,
            )
            prefix = "[dry-run] " if args.dry_run else ""
            for act in actions:
                sys.stdout.write(f"{prefix}{act}\n")
            return 1 if had_error else 0

        if args.command == "collect":
            targets = resolve_targets(args.targets, args.all, registry_path)
            if not targets:
                sys.stdout.write("No target projects specified or registered.\n")
                return 0
            actions, had_error = run_collect(
                source_root=source_root,
                targets=targets,
                dry_run=args.dry_run,
            )
            prefix = "[dry-run] " if args.dry_run else ""
            for act in actions:
                sys.stdout.write(f"{prefix}{act}\n")
            return 1 if had_error else 0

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


def cli_entry() -> None:
    """Console-script entrypoint referenced by pyproject.toml."""
    raise SystemExit(main())
