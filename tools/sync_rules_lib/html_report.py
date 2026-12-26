"""Data collection and HTML dashboard generation for managed ai-rules projects."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, Sequence
import webbrowser

from sync_rules_lib.fs import (
    find_root_file_case_insensitive,
    get_upstream_rule_path,
    read_source_version,
    read_utf8,
    write_utf8_atomic,
)
from sync_rules_lib.html_template import esc, render_dashboard_page, render_diff_html
from sync_rules_lib.logic import build_unified_diff
from sync_rules_lib.models import ProjectStatusReport
from sync_rules_lib.promote_cmd import (
    INBOX_FILENAME,
    compute_proposal_id,
    extract_universal_lessons,
    parse_inbox_ids,
)
from sync_rules_lib.upgrade_cmd import inspect_project

DEFAULT_HTML_FILENAME = "status.local.html"
OverallState = Literal["OK", "ATTENTION", "ERROR"]


@dataclass(frozen=True)
class HtmlDiffItem:
    filename: str
    state: str
    detail: str
    diff: str = ""


@dataclass(frozen=True)
class HtmlProjectEntry:
    report: ProjectStatusReport
    overall_state: OverallState
    file_items: tuple[HtmlDiffItem, ...]
    pending_universal_lessons: int
    recommended_command: str


def resolve_default_html_path(source_root: Path) -> Path:
    return source_root / "tools" / DEFAULT_HTML_FILENAME


def _count_pending_universal_lessons(target: Path, inbox_ids: set[str]) -> int:
    lessons_path = target / "LESSONS.md"
    if not lessons_path.is_file():
        return 0
    try:
        text = read_utf8(lessons_path)
    except (OSError, UnicodeDecodeError):
        return 0
    count = 0
    seen: set[str] = set()
    for lesson in extract_universal_lessons(text):
        pid = compute_proposal_id(lesson)
        if pid not in inbox_ids and pid not in seen:
            seen.add(pid)
            count += 1
    return count


def _format_target_arg(target: Path) -> str:
    posix = target.as_posix()
    return f'"{posix}"' if " " in posix else posix


def _classify_entry(
    report: ProjectStatusReport,
    pending_lessons: int,
) -> tuple[OverallState, str]:
    target_arg = _format_target_arg(report.target)
    if report.error is not None:
        if report.error == "NOT_FOUND":
            return "ERROR", f"ai-rules unregister {target_arg}"
        if report.error.startswith("NOT_MANAGED"):
            return "ERROR", f"ai-rules ai-mode {target_arg}"
        return "ERROR", f"ai-rules status {target_arg}"

    states = {item.state for item in report.synced_files}
    if "CONFLICT" in states or "MISSING" in states:
        return "ERROR", f"ai-rules upgrade {target_arg} --write-incoming --diff"
    if "LOCALLY_MODIFIED" in states:
        return "ATTENTION", f"ai-rules upgrade {target_arg} --write-incoming --diff"
    if "UPDATE_AVAILABLE" in states or report.installed_version != report.latest_version:
        return "ATTENTION", f"ai-rules upgrade {target_arg} --dry-run --diff"
    if report.template_updates or report.subdir_collisions:
        return "ATTENTION", f"ai-rules ai-mode {target_arg}"
    if pending_lessons > 0:
        return "ATTENTION", f"ai-rules collect {target_arg} --dry-run"
    return "OK", ""


def collect_html_entries(
    source_root: Path,
    targets: Sequence[Path],
) -> list[HtmlProjectEntry]:
    """Inspect all target projects read-only and attach unified diffs and metrics."""
    latest_version = read_source_version(source_root)
    inbox_path = source_root / INBOX_FILENAME
    inbox_ids = (
        parse_inbox_ids(read_utf8(inbox_path)) if inbox_path.is_file() else set()
    )

    entries: list[HtmlProjectEntry] = []
    for target in targets:
        try:
            report = inspect_project(source_root, target)
        except (ValueError, OSError) as exc:
            report = ProjectStatusReport(
                target=target,
                exists=target.exists(),
                managed=False,
                installed_version=None,
                latest_version=latest_version,
                domains=(),
                synced_files=(),
                template_updates=(),
                error=f"ERROR: {exc}",
            )

        file_items: list[HtmlDiffItem] = []
        for item in report.synced_files:
            diff_text = ""
            if item.state != "UP_TO_DATE":
                upstream_path = get_upstream_rule_path(source_root, item.filename)
                if upstream_path.is_file():
                    actual_path = find_root_file_case_insensitive(target, item.filename)
                    try:
                        local_text = read_utf8(actual_path) if actual_path is not None else ""
                        diff_text = build_unified_diff(
                            local_text, read_utf8(upstream_path), item.filename
                        )
                    except (OSError, UnicodeDecodeError):
                        diff_text = ""
            file_items.append(
                HtmlDiffItem(
                    filename=item.filename,
                    state=item.state,
                    detail=item.detail,
                    diff=diff_text,
                )
            )

        pending_lessons = (
            _count_pending_universal_lessons(target, inbox_ids)
            if report.exists and report.error is None
            else 0
        )
        overall_state, rec_cmd = _classify_entry(report, pending_lessons)
        entries.append(
            HtmlProjectEntry(
                report=report,
                overall_state=overall_state,
                file_items=tuple(file_items),
                pending_universal_lessons=pending_lessons,
                recommended_command=rec_cmd,
            )
        )
    return entries


def _state_badge_class(state: str) -> str:
    if state in ("UP_TO_DATE", "OK"):
        return "ok"
    if state in ("UPDATE_AVAILABLE", "LOCALLY_MODIFIED", "ATTENTION"):
        return "warn"
    return "err"


def _render_project_card(entry: HtmlProjectEntry) -> str:
    rep = entry.report
    name = rep.target.name or str(rep.target)
    domains_attr = ",".join(rep.domains)
    search_attr = f"{name} {rep.target} {rep.profile} {' '.join(rep.domains)}"

    badges: list[str] = [
        f'<span class="badge {_state_badge_class(entry.overall_state)}">{esc(entry.overall_state)}</span>'
    ]
    if rep.installed_version is not None:
        ver_cls = "ok" if rep.installed_version == rep.latest_version else "warn"
        badges.append(
            f'<span class="badge {ver_cls}">v{esc(rep.installed_version)}</span>'
        )
    if rep.managed:
        badges.append(f'<span class="badge">profile: {esc(rep.profile)}</span>')
    for dom in rep.domains:
        badges.append(f'<span class="badge teal">{esc(dom)}</span>')
    if entry.pending_universal_lessons > 0:
        badges.append(
            f'<span class="badge warn">未昇格 [汎用]: {entry.pending_universal_lessons}件</span>'
        )

    body_parts: list[str] = []
    if rep.error is not None:
        body_parts.append(
            f'<p style="color:var(--red);margin:10px 0 0;"><strong>エラー:</strong> {esc(rep.error)}</p>'
        )
    elif entry.file_items:
        rows: list[str] = []
        for item in entry.file_items:
            badge_cls = _state_badge_class(item.state)
            diff_block = render_diff_html(item.diff)
            rows.append(
                "<tr>"
                f"<td><code>{esc(item.filename)}</code></td>"
                f'<td><span class="badge {badge_cls}">{esc(item.state)}</span></td>'
                f"<td>{esc(item.detail)}{diff_block}</td>"
                "</tr>"
            )
        body_parts.append(
            '<table class="file-table"><thead><tr>'
            "<th>ファイル</th><th>状態</th><th>詳細・差分</th>"
            f"</tr></thead><tbody>{''.join(rows)}</tbody></table>"
        )

    notices: list[str] = []
    for tpl in rep.template_updates:
        notices.append(
            f"<li><strong>[TEMPLATE_NOTICE]</strong> <code>{esc(tpl)}</code> の上流テンプレートが更新されています（手動確認）</li>"
        )
    for hit in rep.subdir_collisions:
        notices.append(
            f"<li><strong>[SUBDIR_SAME_NAME]</strong> <code>{esc(hit.relative_path)}</code>（ルート <code>{esc(hit.canonical_name)}</code> と同名）</li>"
        )
    if notices:
        body_parts.append(f'<ul class="notice-list">{"".join(notices)}</ul>')

    if entry.recommended_command:
        cmd_safe = esc(entry.recommended_command)
        body_parts.append(
            '<div class="cmd-row">'
            f"<code>{cmd_safe}</code>"
            f'<button type="button" class="copy-btn" data-copy="{cmd_safe}">コピー</button>'
            "</div>"
        )

    return (
        f'<article class="card state-{esc(entry.overall_state)}" '
        f'data-state="{esc(entry.overall_state)}" '
        f'data-domains="{esc(domains_attr)}" '
        f'data-search="{esc(search_attr)}">'
        '<div class="card-head">'
        f'<div class="proj-name">{esc(name)}</div>'
        f'<div class="proj-path">{esc(str(rep.target))}</div>'
        "</div>"
        f'<div class="badges">{"".join(badges)}</div>'
        f'{"".join(body_parts)}'
        "</article>"
    )


def render_dashboard_html(
    source_root: Path,
    entries: Sequence[HtmlProjectEntry],
    generated_at: str | None = None,
) -> str:
    """Render complete standalone HTML dashboard string from collected entries."""
    latest_version = read_source_version(source_root)
    timestamp = generated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    total = len(entries)
    ok_count = sum(1 for e in entries if e.overall_state == "OK")
    attn_count = sum(1 for e in entries if e.overall_state == "ATTENTION")
    err_count = sum(1 for e in entries if e.overall_state == "ERROR")
    lesson_total = sum(e.pending_universal_lessons for e in entries)

    kpi_html = "".join(
        [
            f'<div class="kpi"><div class="label">登録プロジェクト</div><div class="val">{total}</div></div>',
            f'<div class="kpi ok"><div class="label">最新（OK）</div><div class="val">{ok_count}</div></div>',
            f'<div class="kpi warn"><div class="label">要対応</div><div class="val">{attn_count}</div></div>',
            f'<div class="kpi err"><div class="label">コンフリクト・エラー</div><div class="val">{err_count}</div></div>',
            f'<div class="kpi teal"><div class="label">未昇格 [汎用] 教訓</div><div class="val">{lesson_total}</div></div>',
        ]
    )

    all_domains = sorted(
        {dom for entry in entries for dom in entry.report.domains}
    )
    cards_html = (
        "".join(_render_project_card(entry) for entry in entries)
        if entries
        else '<div class="empty-msg">対象プロジェクトがまだ登録されていません。<code>ai-rules init</code> または <code>ai-rules register</code> で登録してください。</div>'
    )

    return render_dashboard_page(
        latest_version=latest_version,
        source_label=str(source_root),
        generated_at=timestamp,
        kpi_html=kpi_html,
        domain_options=all_domains,
        cards_html=cards_html,
    )


def generate_html_dashboard(
    source_root: Path,
    targets: Sequence[Path],
    output_path: Path,
    dry_run: bool = False,
    open_browser: bool = False,
) -> tuple[list[str], bool]:
    """Generate standalone HTML status dashboard and optionally open it."""
    entries = collect_html_entries(source_root, targets)
    html_text = render_dashboard_html(source_root, entries)
    resolved_out = output_path.expanduser().resolve()

    actions: list[str] = [
        f"SCAN_PROJECTS {len(entries)} project(s)",
        f"WRITE_HTML {resolved_out}",
    ]
    if not dry_run:
        write_utf8_atomic(resolved_out, html_text)
        if open_browser:
            webbrowser.open(resolved_out.as_uri())
            actions.append(f"OPEN_BROWSER {resolved_out.as_uri()}")
    elif open_browser:
        actions.append(f"OPEN_BROWSER {resolved_out.as_uri()} (skipped in dry-run)")

    has_error = any(e.overall_state == "ERROR" for e in entries)
    return actions, has_error
