"""Pure logic helpers for ai-rules synchronization (no filesystem I/O)."""

from __future__ import annotations

import difflib
import hashlib
from typing import Literal, Sequence

from sync_rules_lib.models import (
    CollisionHit,
    DEFAULT_PROFILE,
    DOMAIN_MAP,
    PROFILE_SPECS,
    ProfileSpec,
    SyncFileStatus,
)


def normalize_newlines(text: str) -> str:
    """Normalize CRLF/CR to LF so hashing is stable across platforms."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def sha256_text(text: str) -> str:
    """Return SHA-256 hex digest of normalized UTF-8 text."""
    normalized = normalize_newlines(text)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def resolve_profile(profile: str | None) -> ProfileSpec:
    """Validate and resolve a project profile name to its ProfileSpec."""
    key = (profile or DEFAULT_PROFILE).strip().lower()
    if key not in PROFILE_SPECS:
        valid = ", ".join(sorted(PROFILE_SPECS.keys()))
        raise ValueError(f"Unknown profile '{profile}'. Choose from: {valid}")
    return PROFILE_SPECS[key]


def resolve_domain_filenames(
    domains: Sequence[str],
    profile: str = DEFAULT_PROFILE,
) -> list[str]:
    """Validate and deduplicate domain keys into canonical DOMAIN_*.md names."""
    profile_spec = resolve_profile(profile)
    resolved: list[str] = []
    seen: set[str] = set()
    for raw in domains:
        key = raw.strip().lower()
        if not key or key == "none":
            continue
        if key not in DOMAIN_MAP:
            valid = ", ".join(sorted(DOMAIN_MAP.keys()) + ["none"])
            raise ValueError(f"Unknown domain '{raw}'. Choose from: {valid}")
        if key not in profile_spec.allowed_domains:
            allowed = (
                ", ".join(sorted(profile_spec.allowed_domains))
                if profile_spec.allowed_domains
                else "none"
            )
            raise ValueError(
                f"Domain '{raw}' is not allowed for profile '{profile_spec.name}' "
                f"(allowed: {allowed})."
            )
        filename = DOMAIN_MAP[key]
        if filename not in seen:
            seen.add(filename)
            resolved.append(filename)
    return resolved


def render_agents_template(
    template_text: str,
    domain_filenames: Sequence[str],
    existing_project: bool,
    subdir_collisions: Sequence[CollisionHit] = (),
    profile: str = DEFAULT_PROFILE,
) -> str:
    """Customize AGENTS.md template for selected domains and adoption mode."""
    profile_spec = resolve_profile(profile)
    lines = normalize_newlines(template_text).splitlines()
    rendered: list[str] = []
    for line in lines:
        if line.lstrip().startswith("- `DOMAIN_*.md`"):
            if domain_filenames:
                for domain_file in domain_filenames:
                    rendered.append(
                        f"- `{domain_file}` — 適用ドメイン固有の技術・テスト規約"
                    )
            continue
        rendered.append(line)

    if existing_project or subdir_collisions:
        if profile_spec.name == "docs":
            rendered.extend(
                [
                    "",
                    "## 既存プロジェクト導入時の例外・段階適用メモ",
                    "- 既存ドキュメントへの一括遡及改変・無断再構成は禁止（新規・変更箇所から段階適用）。",
                    "- 既存構成の例外（該当があれば記入）: （例: 既存の旧ディレクトリ構造は維持し、新規ドキュメントのみ規約適用）",
                ]
            )
        else:
            rendered.extend(
                [
                    "",
                    "## 既存プロジェクト導入時の例外・段階適用メモ",
                    "- 既存コードへの一括遡及適用・無断リファクタは禁止（新規・変更箇所から段階適用）。",
                    "- 既存スタックの例外（該当があれば記入）: （例: 既存UIは現行構成を維持、新規ロジックのみ規約適用）",
                ]
            )
        if subdir_collisions:
            paths_str = ", ".join(f"`{hit.relative_path}`" for hit in subdir_collisions)
            rendered.append(
                f"- 別ディレクトリの既存同名ファイル（二重管理に注意・無断統合しない）: {paths_str}"
            )
    return "\n".join(rendered) + "\n"


def render_spec_template(
    template_text: str,
    domain_filenames: Sequence[str],
    issue_mode: Literal["none", "enabled"],
    profile: str = DEFAULT_PROFILE,
) -> str:
    """Customize SPEC.md template with selected domains and Issue mode."""
    profile_spec = resolve_profile(profile)
    text = normalize_newlines(template_text)
    if domain_filenames:
        domain_display = " / ".join(f"`{name}`" for name in domain_filenames)
    elif profile_spec.name == "docs":
        domain_display = f"なし（`{profile_spec.core_filename}` のみ）"
    else:
        domain_display = f"なし（汎用 `{profile_spec.core_filename}` のみ）"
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
        return SyncFileStatus(
            filename="", state="UP_TO_DATE", detail="matches latest upstream"
        )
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


def find_missing_gitignore_patterns(
    content: str,
    *,
    has_node: bool = False,
    has_python: bool = False,
) -> list[str]:
    """Return recommended .gitignore patterns missing from the given content."""
    lines = [
        line.strip()
        for line in normalize_newlines(content).splitlines()
        if line.strip()
        and not line.strip().startswith("#")
        and not line.strip().startswith("!")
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
    return missing
