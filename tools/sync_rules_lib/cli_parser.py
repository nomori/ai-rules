"""Argument parser definition for ai-rules / sync_rules.py CLI."""

from __future__ import annotations

import argparse
from pathlib import Path

from sync_rules_lib.source import (
    DEFAULT_HOME_CONFIG_PATH,
    DEFAULT_SKILL_DEST_DIR,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ai-rules",
        description="Initialize, pull, inspect, upgrade, and promote ai-rules across projects.",
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=None,
        help="Path to ai-rules parent repository (overrides AI_RULES_HOME and ~/.ai-rules/config.json).",
    )
    parser.add_argument(
        "--registry",
        type=Path,
        default=None,
        help="Path to local project registry JSON (default: <source>/tools/projects.local.json).",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_HOME_CONFIG_PATH,
        help="Path to user-home config JSON (default: ~/.ai-rules/config.json).",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # setup
    setup_p = subparsers.add_parser(
        "setup",
        help="Save the parent ai-rules repository path in ~/.ai-rules/config.json.",
    )
    setup_p.add_argument(
        "source_dir",
        nargs="?",
        type=Path,
        default=None,
        help="Path to ai-rules parent repository (default: current dir or auto-detected).",
    )
    setup_p.add_argument(
        "--remote-url",
        default=None,
        help="Optional GitHub remote URL reserved for future remote sync.",
    )
    setup_p.add_argument(
        "--install-skill",
        action="store_true",
        help="Also install the Antigravity interactive skill into ~/.gemini/config/skills/.",
    )
    setup_p.add_argument(
        "--skill-dir",
        type=Path,
        default=DEFAULT_SKILL_DEST_DIR,
        help="Destination directory for --install-skill (default: ~/.gemini/config/skills).",
    )
    setup_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview config/skill update without writing any files.",
    )

    # ai-mode (read-only diagnostic for interactive adoption / update)
    aimode_p = subparsers.add_parser(
        "ai-mode",
        help="Read-only structured diagnostic for interactive AI rule adoption or updates.",
    )
    aimode_p.add_argument(
        "target",
        nargs="?",
        type=Path,
        default=Path("."),
        help="Target project directory (default: current directory).",
    )
    aimode_p.add_argument(
        "--profile",
        choices=("code", "docs"),
        default=None,
        help="Optional profile override for adopt mode: code or docs.",
    )
    aimode_p.add_argument(
        "--domain",
        action="append",
        default=[],
        help="Optional domain override for adopt mode: chrome, python, web, none (repeatable).",
    )
    aimode_p.add_argument(
        "--format",
        choices=("json", "markdown"),
        default="json",
        help="Output format (default: json).",
    )

    # init
    init_p = subparsers.add_parser(
        "init", help="Apply ai-rules to a new or existing project."
    )
    init_p.add_argument("target", type=Path, help="Target project directory.")
    init_p.add_argument(
        "--profile",
        choices=("code", "docs"),
        default=None,
        help="Project profile: code (default) or docs (Markdown-only, no implementation code).",
    )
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
        "--allow-existing-collisions",
        action="store_true",
        help="Proceed even when same-name files exist in root or subdirectories (existing files are never overwritten).",
    )
    init_p.add_argument(
        "--write-incoming",
        action="store_true",
        help="When skipping existing root files with --allow-existing-collisions, write *.incoming files for safe merge.",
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
    init_p.add_argument(
        "--ai-mode",
        action="store_true",
        help="Read-only mode: output structured diagnostic report without writing any files.",
    )
    init_p.add_argument(
        "--format",
        choices=("json", "markdown"),
        default="json",
        help="Output format when --ai-mode is set (default: json).",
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
    status_p.add_argument(
        "--html",
        nargs="?",
        const="__DEFAULT__",
        default=None,
        help="Also generate a standalone HTML dashboard (optional output path; default: <source>/tools/status.local.html).",
    )
    status_p.add_argument(
        "--open",
        action="store_true",
        help="Open the generated HTML dashboard in the default browser (used with --html).",
    )
    status_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview HTML generation without writing files (used with --html).",
    )

    # dashboard (standalone HTML status report)
    dash_p = subparsers.add_parser(
        "dashboard",
        help="Generate a standalone offline HTML dashboard of managed projects.",
    )
    dash_p.add_argument(
        "targets",
        nargs="*",
        help="Target project directories (defaults to all registered projects).",
    )
    dash_p.add_argument(
        "--all",
        action="store_true",
        help="Include all registered projects (default when no targets are given).",
    )
    dash_p.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output HTML file path (default: <source>/tools/status.local.html).",
    )
    dash_p.add_argument(
        "--open",
        action="store_true",
        help="Open the generated HTML file in the default browser.",
    )
    dash_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview dashboard generation without writing any files.",
    )

    # upgrade (parent -> children)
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

    # pull (child <- parent)
    pull_p = subparsers.add_parser(
        "pull",
        help="Pull latest rules from parent ai-rules into current (or target) child project.",
    )
    pull_p.add_argument(
        "target",
        nargs="?",
        type=Path,
        default=Path("."),
        help="Child project directory (default: current directory).",
    )
    pull_p.add_argument("--dry-run", action="store_true", help="Preview without modifying files.")
    pull_p.add_argument(
        "--write-incoming",
        action="store_true",
        help="Write *.incoming files when local modifications prevent auto-update.",
    )
    pull_p.add_argument(
        "--diff",
        action="store_true",
        help="Show unified diff for updated or conflicting files.",
    )
    pull_p.add_argument(
        "--force",
        action="store_true",
        help="Overwrite locally modified synced rules after creating a .bak backup.",
    )
    pull_p.add_argument(
        "--register",
        action="store_true",
        help="Also register this child project in the parent's local registry.",
    )
    pull_p.add_argument(
        "--ai-mode",
        action="store_true",
        help="Read-only mode: output structured diagnostic report with diffs without modifying files.",
    )
    pull_p.add_argument(
        "--format",
        choices=("json", "markdown"),
        default="json",
        help="Output format when --ai-mode is set (default: json).",
    )

    # propose (child -> parent inbox)
    propose_p = subparsers.add_parser(
        "propose",
        help="Propose [汎用] lessons from child LESSONS.md (or --note) to parent PROMOTION_INBOX.md.",
    )
    propose_p.add_argument(
        "target",
        nargs="?",
        type=Path,
        default=Path("."),
        help="Child project directory (default: current directory).",
    )
    propose_p.add_argument(
        "--note",
        action="append",
        default=[],
        help="Manual anonymous proposal line to add directly (repeatable; skips reading LESSONS.md).",
    )
    propose_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview extracted proposals without modifying PROMOTION_INBOX.md.",
    )

    # collect (parent <- registered children)
    collect_p = subparsers.add_parser(
        "collect",
        help="Collect [汎用] lessons across child projects into parent PROMOTION_INBOX.md.",
    )
    collect_p.add_argument("targets", nargs="*", help="Target child project directories.")
    collect_p.add_argument(
        "--all",
        action="store_true",
        help="Collect from all registered child projects.",
    )
    collect_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview collected proposals without modifying PROMOTION_INBOX.md.",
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
