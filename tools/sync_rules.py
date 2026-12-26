"""CLI entrypoint and public facade for ai-rules synchronization.

Standard library only (Python 3.12+). Implementation is split by responsibility
under tools/sync_rules_lib/:
- models.py      : constants, dataclasses, typed ProjectMeta schema
- logic.py       : pure functions (hashing, template rendering, sync state classification)
- fs.py          : UTF-8 atomic I/O, metadata persistence, collision scan, registry
- source.py      : ~/.ai-rules/config.json management and parent source resolution
- init_cmd.py    : init workflow
- upgrade_cmd.py : inspect_project and upgrade workflows
- promote_cmd.py : child-to-parent propose and collect workflows (PROMOTION_INBOX.md)
- ai_mode.py       : read-only diagnostic report for interactive AI adoption/updates
- html_report.py   : standalone offline HTML dashboard data & generation
- html_template.py : pure HTML/CSS/JS dashboard rendering (XSS-escaped)
- cli_parser.py    : argparse subcommand definitions
- cli.py         : command dispatch, status formatting, and main()
"""

from __future__ import annotations

from pathlib import Path
import sys

_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from sync_rules_lib.ai_mode import (  # noqa: E402
    build_ai_mode_report,
    detect_project_facts,
    format_ai_mode_markdown,
)
from sync_rules_lib.cli import (  # noqa: E402
    cli_entry,
    format_status_report,
    main,
    resolve_targets,
)
from sync_rules_lib.cli_parser import build_parser  # noqa: E402
from sync_rules_lib.fs import (  # noqa: E402
    compute_template_hashes,
    find_root_file_case_insensitive,
    get_upstream_gitignore_template_path,
    get_upstream_rule_path,
    get_upstream_template_path,
    get_upstream_template_relpath,
    load_meta,
    load_registry,
    read_source_version,
    read_utf8,
    register_project,
    save_meta,
    save_registry,
    scan_name_collisions,
    unregister_project,
    write_utf8_atomic,
)
from sync_rules_lib.html_report import (  # noqa: E402
    DEFAULT_HTML_FILENAME,
    HtmlDiffItem,
    HtmlProjectEntry,
    collect_html_entries,
    generate_html_dashboard,
    render_dashboard_html,
    resolve_default_html_path,
)
from sync_rules_lib.init_cmd import run_init  # noqa: E402
from sync_rules_lib.logic import (  # noqa: E402
    build_unified_diff,
    classify_sync_file,
    find_missing_gitignore_patterns,
    normalize_newlines,
    render_agents_template,
    render_spec_template,
    resolve_domain_filenames,
    resolve_profile,
    sha256_text,
)
from sync_rules_lib.models import (  # noqa: E402
    CORE_RULE_FILENAMES,
    CollisionHit,
    DEFAULT_PROFILE,
    DEFAULT_REGISTRY_PATH,
    DOMAIN_MAP,
    FileSyncState,
    GITIGNORE_FILENAME,
    GITIGNORE_TEMPLATE_FILENAME,
    IGNORED_SCAN_DIRS,
    META_FILENAME,
    PROFILE_SPECS,
    PROJECT_OWNED_FILES,
    ProfileName,
    ProfileSpec,
    ProjectMeta,
    ProjectStatusReport,
    REPO_ROOT,
    SyncFileStatus,
    TEMPLATE_MAP,
    VERSION_FILENAME,
)
from sync_rules_lib.promote_cmd import (  # noqa: E402
    INBOX_FILENAME,
    compute_proposal_id,
    extract_universal_lessons,
    format_inbox_entry,
    insert_pending_entries,
    parse_inbox_ids,
    render_initial_inbox,
    run_collect,
    run_propose,
)
from sync_rules_lib.source import (  # noqa: E402
    DEFAULT_HOME_CONFIG_PATH,
    DEFAULT_SKILL_DEST_DIR,
    ENV_SOURCE_VAR,
    INTERACTIVE_SKILL_NAME,
    UserConfig,
    is_valid_source_root,
    load_user_config,
    resolve_registry_path,
    resolve_source_root,
    run_setup,
    save_user_config,
    validate_source_root,
)
from sync_rules_lib.upgrade_cmd import inspect_project, run_upgrade  # noqa: E402

__all__ = [
    "CORE_RULE_FILENAMES",
    "CollisionHit",
    "DEFAULT_HOME_CONFIG_PATH",
    "DEFAULT_HTML_FILENAME",
    "DEFAULT_PROFILE",
    "DEFAULT_REGISTRY_PATH",
    "DEFAULT_SKILL_DEST_DIR",
    "DOMAIN_MAP",
    "ENV_SOURCE_VAR",
    "FileSyncState",
    "GITIGNORE_FILENAME",
    "GITIGNORE_TEMPLATE_FILENAME",
    "HtmlDiffItem",
    "HtmlProjectEntry",
    "IGNORED_SCAN_DIRS",
    "INBOX_FILENAME",
    "INTERACTIVE_SKILL_NAME",
    "META_FILENAME",
    "PROFILE_SPECS",
    "PROJECT_OWNED_FILES",
    "ProfileName",
    "ProfileSpec",
    "ProjectMeta",
    "ProjectStatusReport",
    "REPO_ROOT",
    "SyncFileStatus",
    "TEMPLATE_MAP",
    "UserConfig",
    "VERSION_FILENAME",
    "build_ai_mode_report",
    "build_parser",
    "build_unified_diff",
    "classify_sync_file",
    "cli_entry",
    "collect_html_entries",
    "compute_proposal_id",
    "compute_template_hashes",
    "detect_project_facts",
    "extract_universal_lessons",
    "find_missing_gitignore_patterns",
    "find_root_file_case_insensitive",
    "format_ai_mode_markdown",
    "format_inbox_entry",
    "format_status_report",
    "generate_html_dashboard",
    "get_upstream_gitignore_template_path",
    "get_upstream_rule_path",
    "get_upstream_template_path",
    "get_upstream_template_relpath",
    "insert_pending_entries",
    "inspect_project",
    "is_valid_source_root",
    "load_meta",
    "load_registry",
    "load_user_config",
    "main",
    "normalize_newlines",
    "parse_inbox_ids",
    "read_source_version",
    "read_utf8",
    "register_project",
    "render_agents_template",
    "render_dashboard_html",
    "render_initial_inbox",
    "render_spec_template",
    "resolve_default_html_path",
    "resolve_domain_filenames",
    "resolve_profile",
    "resolve_registry_path",
    "resolve_source_root",
    "resolve_targets",
    "run_collect",
    "run_init",
    "run_propose",
    "run_setup",
    "run_upgrade",
    "save_meta",
    "save_registry",
    "save_user_config",
    "scan_name_collisions",
    "sha256_text",
    "unregister_project",
    "validate_source_root",
    "write_utf8_atomic",
]

if __name__ == "__main__":
    raise SystemExit(main())
