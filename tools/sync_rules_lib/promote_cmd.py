"""Child-to-parent promotion workflows: propose and collect.

Extracts [汎用] lessons from child projects' LESSONS.md (never mutating
project-owned files) and appends strictly anonymous, hash-deduplicated
entries to the parent repository's PROMOTION_INBOX.md.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
from typing import Sequence

from sync_rules_lib.fs import read_utf8, write_utf8_atomic
from sync_rules_lib.logic import normalize_newlines

INBOX_FILENAME = "PROMOTION_INBOX.md"
PENDING_HEADING = "## 未審査（Pending）"
RESOLVED_HEADING = "## 処理済み（Resolved）"
UNIVERSAL_TAG = "[汎用]"

_ID_PATTERN = re.compile(r"\[id:([0-9a-f]{12})\]")


# ---------------------------------------------------------------------------
# Pure logic helpers (no filesystem I/O)
# ---------------------------------------------------------------------------


def normalize_proposal_body(text: str) -> str:
    """Normalize whitespace and optional leading bullet so hashing is stable."""
    cleaned = text.strip()
    if cleaned.startswith("- "):
        cleaned = cleaned[2:].strip()
    return " ".join(cleaned.split())


def compute_proposal_id(lesson_body: str) -> str:
    """Return deterministic 12-char SHA-256 prefix for a normalized lesson."""
    normalized = normalize_proposal_body(lesson_body)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]


def extract_universal_lessons(lessons_text: str) -> list[str]:
    """Extract active bullet lines containing [汎用], skipping HTML comments."""
    results: list[str] = []
    in_comment = False
    for raw_line in normalize_newlines(lessons_text).splitlines():
        stripped = raw_line.strip()
        if in_comment:
            if "-->" in stripped:
                in_comment = False
            continue
        if "<!--" in stripped:
            if "-->" not in stripped:
                in_comment = True
            continue
        if stripped.startswith("- ") and UNIVERSAL_TAG in stripped:
            body = normalize_proposal_body(stripped)
            if body:
                results.append(body)
    return results


def parse_inbox_ids(inbox_text: str) -> set[str]:
    """Collect all existing proposal IDs across Pending and Resolved sections."""
    return set(_ID_PATTERN.findall(inbox_text))


def format_inbox_entry(proposal_id: str, lesson_body: str, date_str: str) -> str:
    """Format a strictly anonymous inbox line (no project name or local path)."""
    normalized = normalize_proposal_body(lesson_body)
    return f"- [ ] `[id:{proposal_id}]` ({date_str}) {normalized}"


def render_initial_inbox() -> str:
    """Return initial PROMOTION_INBOX.md skeleton."""
    return "\n".join(
        [
            "# PROMOTION_INBOX.md（子プロジェクトからの昇格候補）",
            "",
            "> `ai-rules propose` / `ai-rules collect --all` が自動追記する匿名・重複排除済みの昇格審査キューです。",
            "> 親リポジトリ側で汎用性・機密情報の有無・既存ルールとの重複（引き算含む）を審査し、",
            "> 承認したものだけを `CORE_RULES.md` / `DOMAIN_*.md` / `templates/` へ統合してください。",
            "",
            PENDING_HEADING,
            "<!-- 未審査の昇格候補がここに追加されます -->",
            "",
            RESOLVED_HEADING,
            "<!-- 昇格済・却下済へ移した項目の [id:...] は再提案・再収集で重複追記されません -->",
            "",
        ]
    )


def insert_pending_entries(inbox_text: str, new_entries: Sequence[str]) -> str:
    """Insert new entries at the end of the Pending section without touching Resolved."""
    if not new_entries:
        return normalize_newlines(inbox_text)

    lines = normalize_newlines(inbox_text).splitlines()
    resolved_idx: int | None = None
    pending_idx: int | None = None
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped == PENDING_HEADING and pending_idx is None:
            pending_idx = idx
        elif stripped == RESOLVED_HEADING and resolved_idx is None:
            resolved_idx = idx

    if pending_idx is None:
        if lines and lines[-1] != "":
            lines.append("")
        lines.append(PENDING_HEADING)
        lines.extend(new_entries)
        return "\n".join(lines) + "\n"

    if resolved_idx is not None and resolved_idx > pending_idx:
        insert_at = resolved_idx
        while insert_at > pending_idx + 1 and lines[insert_at - 1].strip() == "":
            insert_at -= 1
        updated = [*lines[:insert_at], *new_entries, "", *lines[resolved_idx:]]
        return "\n".join(updated) + "\n"

    while lines and lines[-1].strip() == "":
        lines.pop()
    lines.extend(new_entries)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Command workflows (filesystem I/O)
# ---------------------------------------------------------------------------


def _append_proposals_to_inbox(
    source_root: Path,
    candidates: Sequence[str],
    dry_run: bool,
) -> tuple[list[str], int, int]:
    """Deduplicate candidates against PROMOTION_INBOX.md and append new entries."""
    inbox_path = source_root / INBOX_FILENAME
    inbox_text = read_utf8(inbox_path) if inbox_path.is_file() else render_initial_inbox()
    existing_ids = parse_inbox_ids(inbox_text)

    date_str = datetime.now(timezone.utc).date().isoformat()
    actions: list[str] = []
    new_lines: list[str] = []
    seen_batch: set[str] = set()
    skipped = 0

    for raw_candidate in candidates:
        body = normalize_proposal_body(raw_candidate)
        if not body:
            continue
        pid = compute_proposal_id(body)
        if pid in existing_ids or pid in seen_batch:
            skipped += 1
            actions.append(f"SKIP_DUPLICATE [id:{pid}] {body}")
            continue
        seen_batch.add(pid)
        entry = format_inbox_entry(pid, body, date_str)
        new_lines.append(entry)
        actions.append(f"ADD_PROPOSAL [id:{pid}] {body}")

    if new_lines:
        updated_inbox = insert_pending_entries(inbox_text, new_lines)
        if not dry_run:
            write_utf8_atomic(inbox_path, updated_inbox)
        actions.append(f"UPDATE_INBOX {inbox_path} (+{len(new_lines)} new, {skipped} skipped)")
    else:
        actions.append(f"NO_NEW_PROPOSALS ({skipped} already in {INBOX_FILENAME})")

    return actions, len(new_lines), skipped


def run_propose(
    source_root: Path,
    target: Path,
    manual_notes: Sequence[str],
    dry_run: bool,
) -> tuple[list[str], bool]:
    """Propose [汎用] lessons from a child project (or manual --note) to parent inbox."""
    if not (source_root / "CORE_RULES.md").is_file():
        return [f"ERROR invalid parent source repository: {source_root}"], True

    candidates: list[str] = []
    if manual_notes:
        candidates.extend(note for note in manual_notes if note.strip())
    else:
        if not target.exists() or not target.is_dir():
            return [f"ERROR target directory not found: {target}"], True
        lessons_path = target / "LESSONS.md"
        if not lessons_path.is_file():
            return [f"NO_LESSONS_FILE {lessons_path}"], False
        try:
            lessons_text = read_utf8(lessons_path)
        except (OSError, UnicodeDecodeError) as exc:
            return [f"ERROR READ_ERROR ({lessons_path}): {exc}"], True
        candidates.extend(extract_universal_lessons(lessons_text))

    if not candidates:
        return ["NO_UNIVERSAL_LESSONS found to propose."], False

    actions, _, _ = _append_proposals_to_inbox(source_root, candidates, dry_run=dry_run)
    return actions, False


def run_collect(
    source_root: Path,
    targets: Sequence[Path],
    dry_run: bool,
) -> tuple[list[str], bool]:
    """Collect [汎用] lessons across multiple child projects into parent inbox."""
    if not (source_root / "CORE_RULES.md").is_file():
        return [f"ERROR invalid parent source repository: {source_root}"], True

    actions: list[str] = []
    all_candidates: list[str] = []
    had_error = False

    for target in targets:
        if not target.exists() or not target.is_dir():
            had_error = True
            actions.append(f"ERROR {target}: NOT_FOUND")
            continue
        lessons_path = target / "LESSONS.md"
        if not lessons_path.is_file():
            actions.append(f"SKIP_NO_LESSONS {target}")
            continue
        try:
            lessons_text = read_utf8(lessons_path)
        except (OSError, UnicodeDecodeError) as exc:
            had_error = True
            actions.append(f"ERROR {target}: READ_ERROR (LESSONS.md): {exc}")
            continue
        found = extract_universal_lessons(lessons_text)
        actions.append(f"SCAN {target}: {len(found)} universal lesson(s)")
        all_candidates.extend(found)

    if not all_candidates:
        actions.append("NO_UNIVERSAL_LESSONS found across target projects.")
        return actions, had_error

    inbox_actions, _, _ = _append_proposals_to_inbox(
        source_root, all_candidates, dry_run=dry_run
    )
    actions.extend(inbox_actions)
    return actions, had_error
