"""Read-only diagnostic inspector for interactive AI rule adoption and updates.

Never modifies any files in the target or parent repository. Produces
deterministic JSON or Markdown facts so an AI agent (or human) can run an
interactive interview to decide exceptions, collision handling, and merge plans.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence

from sync_rules_lib.fs import (
    find_root_file_case_insensitive,
    get_upstream_rule_path,
    get_upstream_template_relpath,
    read_source_version,
    read_utf8,
    scan_name_collisions,
)
from sync_rules_lib.logic import (
    build_unified_diff,
    resolve_domain_filenames,
    resolve_profile,
)
from sync_rules_lib.models import DEFAULT_PROFILE, IGNORED_SCAN_DIRS, META_FILENAME
from sync_rules_lib.upgrade_cmd import inspect_project

_OTHER_AGENT_PATHS: tuple[str, ...] = (
    "CLAUDE.md",
    "GEMINI.md",
    ".cursorrules",
    ".cursor/rules",
    ".agents/rules",
    ".github/copilot-instructions.md",
)

_VERIFY_SCRIPT_KEYS: tuple[str, ...] = (
    "build",
    "typecheck",
    "type-check",
    "check",
    "lint",
    "test",
)


def _read_json_safe(path: Path) -> dict[str, object] | None:
    if not path.is_file():
        return None
    try:
        parsed = json.loads(read_utf8(path))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _find_chrome_manifest(target: Path) -> dict[str, object] | None:
    for rel in ("manifest.json", "public/manifest.json", "src/manifest.json"):
        data = _read_json_safe(target / rel)
        if data is not None and "manifest_version" in data:
            return data
    return None


def _collect_package_deps(pkg: dict[str, object]) -> set[str]:
    deps: set[str] = set()
    for key in ("dependencies", "devDependencies"):
        section = pkg.get(key)
        if isinstance(section, dict):
            deps.update(str(k).lower() for k in section.keys())
    return deps


def _audit_gitignore(
    target: Path,
    has_node: bool,
    has_python: bool,
) -> dict[str, object]:
    gitignore_path = target / ".gitignore"
    if not gitignore_path.is_file():
        recommended = [".env", "*.incoming", "*.bak"]
        if has_node:
            recommended.append("node_modules/")
        if has_python:
            recommended.extend([".venv/", "__pycache__/"])
        return {"exists": False, "missing_recommended": recommended}

    try:
        content = read_utf8(gitignore_path)
    except (OSError, UnicodeDecodeError):
        return {"exists": True, "missing_recommended": [], "read_error": True}

    lines = [
        line.strip()
        for line in content.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]

    def _has_pattern(tokens: Sequence[str]) -> bool:
        return any(any(tok in line for tok in tokens) for line in lines)

    missing: list[str] = []
    if not _has_pattern((".env",)):
        missing.append(".env")
    if not _has_pattern(("*.incoming", ".incoming")):
        missing.append("*.incoming")
    if not _has_pattern(("*.bak", ".bak")):
        missing.append("*.bak")
    if has_node and not _has_pattern(("node_modules",)):
        missing.append("node_modules/")
    if has_python:
        if not _has_pattern((".venv", "venv")):
            missing.append(".venv/")
        if not _has_pattern(("__pycache__",)):
            missing.append("__pycache__/")

    return {"exists": True, "missing_recommended": missing}


_OTHER_CODE_EXTENSIONS: frozenset[str] = frozenset(
    {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".cs", ".c", ".cpp"}
)


def _has_markdown_and_code_signals(target: Path) -> tuple[bool, bool]:
    """Scan root and immediate non-ignored subdirs for .md and non-Python/Node code files."""
    has_md = False
    has_other_code = False
    scan_dirs: list[Path] = [target]
    try:
        for entry in target.iterdir():
            if entry.is_dir() and entry.name not in IGNORED_SCAN_DIRS and not entry.name.startswith("."):
                scan_dirs.append(entry)
    except OSError:
        return False, False

    for directory in scan_dirs:
        try:
            for item in directory.iterdir():
                if not item.is_file():
                    continue
                suffix = item.suffix.lower()
                if suffix == ".md":
                    has_md = True
                elif suffix in _OTHER_CODE_EXTENSIONS:
                    has_other_code = True
        except OSError:
            continue
    return has_md, has_other_code


def detect_project_facts(target: Path) -> dict[str, object]:
    """Inspect a project directory read-only and summarize stack/tool facts."""
    detected_domains: list[str] = []
    stack_notes: list[str] = []
    verify_commands: list[str] = []

    pkg = _read_json_safe(target / "package.json")
    pkg_deps = _collect_package_deps(pkg) if pkg is not None else set()
    has_node = pkg is not None

    manifest = _find_chrome_manifest(target)
    if manifest is not None:
        detected_domains.append("chrome")
        if manifest.get("manifest_version") != 3:
            stack_notes.append(
                "Chrome拡張が Manifest V3 以外（MV2等）です（DOMAIN_CHROME_EXT.md は MV3 準拠）。例外または移行方針を確認してください。"
            )
        if "react" in pkg_deps:
            stack_notes.append(
                "Chrome拡張に React が導入済みです（DOMAIN_CHROME_EXT.md は原則 React 不使用）。既存UI維持の例外記載候補です。"
            )
        if "webpack" in pkg_deps:
            stack_notes.append(
                "Chrome拡張に Webpack が導入済みです（DOMAIN_CHROME_EXT.md は Vite/esbuild 推奨）。既存ビルド維持の例外記載候補です。"
            )

    has_python = (
        (target / "pyproject.toml").is_file()
        or (target / "requirements.txt").is_file()
        or (target / "setup.py").is_file()
        or any(target.glob("*.py"))
        or any((target / "src").glob("*.py"))
        or any((target / "tools").glob("*.py"))
    )
    if has_python:
        detected_domains.append("python")
        if (target / "requirements.txt").is_file():
            stack_notes.append(
                "requirements.txt を検出しました（DOMAIN_PYTHON.md は標準ライブラリ優先）。既存の外部依存は維持する方針を確認してください。"
            )

    if pkg is not None and "chrome" not in detected_domains:
        if pkg_deps & {"react", "vite", "next", "vue", "svelte"} or (target / "index.html").is_file():
            detected_domains.append("web")
            if "next" in pkg_deps:
                stack_notes.append(
                    "Next.js を検出しました（DOMAIN_WEB_TS.md は Vite 標準）。既存フレームワーク維持の例外記載候補です。"
                )
            if pkg_deps & {"redux", "@reduxjs/toolkit", "zustand"}:
                stack_notes.append(
                    "状態管理ライブラリ（Redux/Zustand等）を検出しました（DOMAIN_WEB_TS.md は標準フック優先）。例外記載候補です。"
                )

    if pkg is not None and isinstance(pkg.get("scripts"), dict):
        scripts = pkg["scripts"]
        for key in _VERIFY_SCRIPT_KEYS:
            if key in scripts:
                verify_commands.append(f"npm run {key}")
    if has_python and (target / "tests").is_dir():
        verify_commands.append("python -m unittest discover -s tests -v")

    existing_agent_files = [
        rel for rel in _OTHER_AGENT_PATHS if (target / rel).exists()
    ]

    has_md, has_other_code = _has_markdown_and_code_signals(target)
    detected_profile = (
        "docs"
        if not detected_domains and not has_node and not has_python and not has_other_code and has_md
        else DEFAULT_PROFILE
    )
    if detected_profile == "docs":
        stack_notes.append(
            "実装コードが見当たらず Markdown 中心の構成です（--profile docs 候補）。コードを持たないドキュメント・横断管理リポジトリか確認してください。"
        )

    return {
        "detected_profile": detected_profile,
        "detected_domains": detected_domains,
        "detected_stack_notes": stack_notes,
        "detected_verify_commands": verify_commands,
        "existing_agent_files": existing_agent_files,
        "gitignore_audit": _audit_gitignore(target, has_node=has_node, has_python=has_python),
    }


def _format_cli_target(target: Path) -> str:
    """Format a target path cleanly for copy-paste without noisy JSON escapes."""
    resolved = target.resolve()
    try:
        if resolved == Path.cwd().resolve():
            return "."
    except OSError:
        pass
    posix = resolved.as_posix()
    return f'"{posix}"' if " " in posix else posix


def _build_adopt_section(
    target: Path,
    domains: Sequence[str],
    profile: str = DEFAULT_PROFILE,
) -> dict[str, object]:
    profile_spec = resolve_profile(profile)
    domain_files = resolve_domain_filenames(domains, profile=profile_spec.name)
    planned_names = [
        profile_spec.core_filename,
        *domain_files,
        "AGENTS.md",
        "SPEC.md",
        "LESSONS.md",
    ]
    collisions = scan_name_collisions(target, planned_names)

    target_arg = _format_cli_target(target)
    domain_flags = " ".join(f"--domain {d}" for d in domains)
    base_cmd = f"ai-rules init {target_arg}"
    if profile_spec.name != DEFAULT_PROFILE:
        base_cmd = f"{base_cmd} --profile {profile_spec.name}"
    if domain_flags:
        base_cmd = f"{base_cmd} {domain_flags}"
    base_cmd = f"{base_cmd} --existing"

    commands = [f"{base_cmd} --dry-run"]
    if collisions:
        commands.append(f"{base_cmd} --allow-existing-collisions --write-incoming")
    else:
        commands.append(base_cmd)

    return {
        "selected_profile": profile_spec.name,
        "selected_domains": list(domains),
        "planned_files": planned_names,
        "collisions": [
            {
                "location": hit.location,
                "relative_path": hit.relative_path,
                "conflicts_with": hit.canonical_name,
            }
            for hit in collisions
        ],
        "recommended_commands": commands,
    }


def _build_update_section(source_root: Path, target: Path) -> dict[str, object]:
    report = inspect_project(source_root, target)
    synced_entries: list[dict[str, object]] = []
    has_conflict = False

    for item in report.synced_files:
        entry: dict[str, object] = {
            "filename": item.filename,
            "state": item.state,
            "detail": item.detail,
        }
        if item.state in ("LOCALLY_MODIFIED", "CONFLICT"):
            has_conflict = True
        if item.state != "UP_TO_DATE":
            upstream_path = get_upstream_rule_path(source_root, item.filename)
            if upstream_path.is_file():
                actual_path = find_root_file_case_insensitive(target, item.filename)
                try:
                    local_text = read_utf8(actual_path) if actual_path is not None else ""
                    upstream_text = read_utf8(upstream_path)
                    entry["diff"] = build_unified_diff(local_text, upstream_text, item.filename)
                except (OSError, UnicodeDecodeError):
                    entry["diff"] = ""
        synced_entries.append(entry)

    target_arg = _format_cli_target(target)
    target_suffix = "" if target_arg == "." else f" {target_arg}"
    commands = [f"ai-rules pull{target_suffix} --dry-run --diff"]
    if has_conflict:
        commands.append(f"ai-rules pull{target_suffix} --write-incoming --diff")
        commands.append(f"ai-rules pull{target_suffix} --force  # 共通規約を最新へ統一（.bak保存）")
    else:
        commands.append(f"ai-rules pull{target_suffix}")

    return {
        "error": report.error,
        "profile": report.profile,
        "installed_version": report.installed_version,
        "latest_version": report.latest_version,
        "domains": list(report.domains),
        "synced_files": synced_entries,
        "template_updates": [
            {
                "target_file": name,
                "upstream_template": get_upstream_template_relpath(
                    name, profile=report.profile
                ),
            }
            for name in report.template_updates
        ],
        "subdir_collisions": [
            {"relative_path": h.relative_path, "conflicts_with": h.canonical_name}
            for h in report.subdir_collisions
        ],
        "recommended_commands": commands,
    }


def build_ai_mode_report(
    source_root: Path,
    target: Path,
    requested_domains: Sequence[str] = (),
    requested_profile: str | None = None,
) -> dict[str, object]:
    """Build a complete read-only diagnostic payload for interactive AI guidance."""
    resolved_target = target.expanduser().resolve()
    if not resolved_target.exists() or not resolved_target.is_dir():
        raise ValueError(f"Target directory not found: {resolved_target}")

    facts = detect_project_facts(resolved_target)
    managed = (resolved_target / META_FILENAME).is_file()
    mode = "update" if managed else "adopt"

    payload: dict[str, object] = {
        "schema_version": 1,
        "read_only": True,
        "mode": mode,
        "source_root": str(source_root.expanduser().resolve()),
        "target": str(resolved_target),
        "latest_rules_version": read_source_version(source_root),
        "project_summary": facts,
    }

    if mode == "adopt":
        has_explicit_domains = any(
            d.strip().lower() not in ("", "none") for d in requested_domains
        )
        if requested_profile is not None:
            effective_profile = resolve_profile(requested_profile).name
        elif has_explicit_domains:
            effective_profile = DEFAULT_PROFILE
        else:
            effective_profile = str(facts["detected_profile"])

        detected = facts["detected_domains"]
        if effective_profile == "docs" and not requested_domains:
            effective_domains: list[str] = []
        elif requested_domains:
            effective_domains = list(requested_domains)
        else:
            effective_domains = list(detected) if isinstance(detected, list) else []

        payload["adopt"] = _build_adopt_section(
            resolved_target, effective_domains, profile=effective_profile
        )
    else:
        payload["update"] = _build_update_section(source_root, resolved_target)

    return payload


def format_ai_mode_markdown(report: dict[str, object]) -> str:
    """Format the diagnostic payload as a ready-to-paste interactive AI brief."""
    mode = str(report.get("mode", "adopt"))
    mode_label = (
        "初回段階導入（adopt）" if mode == "adopt" else "新ルール・差分反映（update）"
    )
    lines = [
        f"# ai-rules ai-mode 診断レポート — {mode_label}",
        "",
        "> **重要（読み取り専用ポリシー）**: AI エージェントはファイルを編集せず、以下の事実データをもとにユーザーと対話し、合意した方針に沿ったドラフト（`AGENTS.md` / `SPEC.md` / `.gitignore` 等）と手動実行コマンドだけを提示してください。",
        "",
        "```json",
        json.dumps(report, ensure_ascii=False, indent=2),
        "```",
    ]
    return "\n".join(lines) + "\n"
