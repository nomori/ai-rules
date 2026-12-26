"""Pure HTML/CSS/JS rendering helpers for the ai-rules status dashboard.

Zero external dependencies or CDNs (works offline via file://). All dynamic
values are strictly escaped via html.escape(..., quote=True) to prevent XSS.
"""

from __future__ import annotations

import html
from typing import Sequence

_DASHBOARD_CSS = """
:root {
  --bg: #f6f7f9;
  --surface: #ffffff;
  --navy: #1e3246;
  --teal: #1f8a8c;
  --orange: #e87a45;
  --green: #2e8b57;
  --red: #c93b3b;
  --muted: #5f6f81;
  --border: #dce2e8;
  --code-bg: #f0f3f6;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Yu Gothic UI", sans-serif;
  background: var(--bg);
  color: var(--navy);
  line-height: 1.5;
}
header {
  background: var(--navy);
  color: #fff;
  padding: 20px 28px;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
header h1 { margin: 0; font-size: 1.35rem; }
header .meta { font-size: 0.85rem; opacity: 0.88; }
main { max-width: 1180px; margin: 22px auto; padding: 0 18px 40px; }
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(165px, 1fr));
  gap: 12px;
  margin-bottom: 18px;
}
.kpi {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
}
.kpi .label { font-size: 0.78rem; color: var(--muted); }
.kpi .val { font-size: 1.55rem; font-weight: 700; margin-top: 2px; }
.kpi.ok .val { color: var(--green); }
.kpi.warn .val { color: var(--orange); }
.kpi.err .val { color: var(--red); }
.kpi.teal .val { color: var(--teal); }
.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin-bottom: 16px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
}
.toolbar input[type="search"], .toolbar select {
  padding: 7px 10px;
  border: 1px solid var(--border);
  border-radius: 6px;
  font-size: 0.9rem;
  background: #fff;
}
.toolbar input[type="search"] { flex: 1 1 240px; }
.filter-btn {
  border: 1px solid var(--border);
  background: #fff;
  color: var(--navy);
  padding: 6px 12px;
  border-radius: 999px;
  font-size: 0.82rem;
  cursor: pointer;
}
.filter-btn.active { background: var(--navy); color: #fff; border-color: var(--navy); }
.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-left: 5px solid var(--teal);
  border-radius: 10px;
  padding: 16px 18px;
  margin-bottom: 14px;
}
.card.state-OK { border-left-color: var(--green); }
.card.state-ATTENTION { border-left-color: var(--orange); }
.card.state-ERROR { border-left-color: var(--red); }
.card-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
}
.proj-name { font-size: 1.08rem; font-weight: 700; }
.proj-path { font-size: 0.8rem; color: var(--muted); font-family: ui-monospace, Consolas, monospace; word-break: break-all; }
.badges { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.badge {
  display: inline-block;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 0.76rem;
  font-weight: 600;
  background: var(--code-bg);
  color: var(--navy);
}
.badge.ok { background: #e3f5ec; color: #1d6b43; }
.badge.warn { background: #fff0e5; color: #b24f1c; }
.badge.err { background: #fdeaea; color: #a62626; }
.badge.teal { background: #e1f3f4; color: #126163; }
.file-table {
  width: 100%;
  border-collapse: collapse;
  margin-top: 12px;
  font-size: 0.86rem;
}
.file-table th, .file-table td {
  text-align: left;
  padding: 6px 8px;
  border-top: 1px solid var(--border);
  vertical-align: top;
}
.file-table th { color: var(--muted); font-weight: 600; border-top: none; }
.notice-list { margin: 10px 0 0; padding-left: 18px; font-size: 0.85rem; }
.notice-list li { margin: 3px 0; }
details.diff-box { margin-top: 8px; }
details.diff-box summary {
  cursor: pointer;
  font-size: 0.82rem;
  color: var(--teal);
  font-weight: 600;
}
pre.diff {
  margin: 6px 0 0;
  padding: 10px;
  background: #17212b;
  color: #e6edf3;
  border-radius: 6px;
  overflow-x: auto;
  font-size: 0.78rem;
  line-height: 1.45;
}
.diff-add { color: #7ee787; }
.diff-del { color: #ff7b72; }
.diff-hunk { color: #79c0ff; }
.cmd-row {
  margin-top: 12px;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  background: var(--code-bg);
  padding: 8px 10px;
  border-radius: 6px;
}
.cmd-row code {
  flex: 1 1 260px;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 0.82rem;
  word-break: break-all;
}
.copy-btn {
  border: 1px solid var(--border);
  background: #fff;
  color: var(--navy);
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 0.78rem;
  cursor: pointer;
}
.copy-btn:hover { background: var(--navy); color: #fff; }
.empty-msg {
  text-align: center;
  padding: 36px;
  color: var(--muted);
  background: var(--surface);
  border: 1px dashed var(--border);
  border-radius: 10px;
}
"""

_DASHBOARD_JS = """
(function () {
  var stateFilter = "ALL";
  var domainSelect = document.getElementById("domain-filter");
  var searchInput = document.getElementById("search-input");
  var cards = Array.prototype.slice.call(document.querySelectorAll(".card"));
  var emptyNotice = document.getElementById("filter-empty");

  function applyFilters() {
    var domain = domainSelect ? domainSelect.value : "ALL";
    var q = (searchInput ? searchInput.value : "").trim().toLowerCase();
    var visible = 0;
    cards.forEach(function (card) {
      var cState = card.getAttribute("data-state") || "";
      var cDomains = (card.getAttribute("data-domains") || "").split(",");
      var cSearch = (card.getAttribute("data-search") || "").toLowerCase();
      var okState = stateFilter === "ALL" || cState === stateFilter;
      var okDomain = domain === "ALL" || cDomains.indexOf(domain) !== -1;
      var okQuery = !q || cSearch.indexOf(q) !== -1;
      var show = okState && okDomain && okQuery;
      card.style.display = show ? "" : "none";
      if (show) visible += 1;
    });
    if (emptyNotice) {
      emptyNotice.style.display = cards.length > 0 && visible === 0 ? "" : "none";
    }
  }

  document.querySelectorAll(".filter-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      document.querySelectorAll(".filter-btn").forEach(function (b) {
        b.classList.remove("active");
      });
      btn.classList.add("active");
      stateFilter = btn.getAttribute("data-filter") || "ALL";
      applyFilters();
    });
  });

  if (domainSelect) domainSelect.addEventListener("change", applyFilters);
  if (searchInput) searchInput.addEventListener("input", applyFilters);

  document.querySelectorAll(".copy-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var text = btn.getAttribute("data-copy") || "";
      if (!text) return;
      var done = function () {
        var orig = btn.textContent;
        btn.textContent = "コピー済み";
        setTimeout(function () { btn.textContent = orig; }, 1200);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done).catch(function () {
          window.prompt("コマンドをコピーしてください:", text);
        });
      } else {
        window.prompt("コマンドをコピーしてください:", text);
      }
    });
  });
})();
"""


def esc(value: str) -> str:
    """HTML-escape text including quotes."""
    return html.escape(value, quote=True)


def render_diff_html(diff_text: str) -> str:
    """Render unified diff lines with safe HTML escaping and semantic coloring."""
    if not diff_text.strip():
        return ""
    rendered_lines: list[str] = []
    for raw in diff_text.splitlines():
        safe = esc(raw)
        if raw.startswith("+++") or raw.startswith("---") or raw.startswith("@@"):
            rendered_lines.append(f'<span class="diff-hunk">{safe}</span>')
        elif raw.startswith("+"):
            rendered_lines.append(f'<span class="diff-add">{safe}</span>')
        elif raw.startswith("-"):
            rendered_lines.append(f'<span class="diff-del">{safe}</span>')
        else:
            rendered_lines.append(safe)
    body = "\n".join(rendered_lines)
    return (
        '<details class="diff-box">'
        "<summary>差分プレビュー（unified diff）</summary>"
        f'<pre class="diff">{body}</pre>'
        "</details>"
    )


def render_dashboard_page(
    *,
    latest_version: str,
    source_label: str,
    generated_at: str,
    kpi_html: str,
    domain_options: Sequence[str],
    cards_html: str,
) -> str:
    """Wrap KPI cards and project cards into a standalone offline HTML page."""
    options_html = ['<option value="ALL">すべてのドメイン</option>']
    for dom in domain_options:
        safe_dom = esc(dom)
        options_html.append(f'<option value="{safe_dom}">{safe_dom}</option>')

    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ai-rules 適用プロジェクト ダッシュボード</title>
<style>{_DASHBOARD_CSS}</style>
</head>
<body>
<header>
  <div>
    <h1>ai-rules 適用プロジェクト ダッシュボード</h1>
    <div class="meta">親リポジトリ: {esc(source_label)}</div>
  </div>
  <div class="meta">最新規約: v{esc(latest_version)} ｜ 生成日時: {esc(generated_at)}</div>
</header>
<main>
  <section class="kpi-grid">{kpi_html}</section>
  <section class="toolbar" aria-label="フィルタ">
    <button type="button" class="filter-btn active" data-filter="ALL">すべて</button>
    <button type="button" class="filter-btn" data-filter="ERROR">コンフリクト・エラー</button>
    <button type="button" class="filter-btn" data-filter="ATTENTION">要対応</button>
    <button type="button" class="filter-btn" data-filter="OK">最新</button>
    <select id="domain-filter" aria-label="ドメイン絞り込み">{"".join(options_html)}</select>
    <input id="search-input" type="search" placeholder="プロジェクト名・パスで検索...">
  </section>
  <section id="project-list">
    {cards_html}
    <div id="filter-empty" class="empty-msg" style="display:none;">条件に一致するプロジェクトがありません。</div>
  </section>
</main>
<script>{_DASHBOARD_JS}</script>
</body>
</html>
"""
