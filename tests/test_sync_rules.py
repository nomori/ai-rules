"""Automated regression tests for tools/sync_rules.py.

Uses temporary directories exclusively so the real workspace and local
registry are never touched. Covers DOMAIN_PYTHON.md requirements:
- --dry-run vs real execution difference
- Idempotency (running init / upgrade twice yields identical state)
- Local modification protection, --write-incoming, and --force backup
- Project-owned files (SPEC.md, LESSONS.md, AGENTS.md) are never overwritten
- Bulk --all status/upgrade including missing project paths
"""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))

import sync_rules  # noqa: E402


def _make_source_repo(root: Path, version: str = "1.0.0") -> Path:
    """Create an isolated copy of ai-rules inside a temporary directory."""
    src = root / "ai-rules-src"
    src.mkdir(parents=True, exist_ok=True)
    (src / "VERSION").write_text(f"{version}\n", encoding="utf-8")
    shutil.copy2(REPO_ROOT / "CORE_RULES.md", src / "CORE_RULES.md")
    shutil.copy2(REPO_ROOT / "CORE_DOCS_RULES.md", src / "CORE_DOCS_RULES.md")
    shutil.copytree(REPO_ROOT / "domains", src / "domains")
    shutil.copytree(REPO_ROOT / "templates", src / "templates")
    return src


class TestPureLogic(unittest.TestCase):
    def test_sha256_ignores_crlf_vs_lf(self) -> None:
        self.assertEqual(
            sync_rules.sha256_text("line1\r\nline2\r\n"),
            sync_rules.sha256_text("line1\nline2\n"),
        )

    def test_resolve_domain_filenames_deduplicates_and_validates(self) -> None:
        self.assertEqual(
            sync_rules.resolve_domain_filenames(["chrome", "PYTHON", "chrome", "none"]),
            ["DOMAIN_CHROME_EXT.md", "DOMAIN_PYTHON.md"],
        )
        with self.assertRaises(ValueError):
            sync_rules.resolve_domain_filenames(["rust"])

    def test_classify_sync_file_contract(self) -> None:
        self.assertEqual(
            sync_rules.classify_sync_file(None, "a", "b").state, "MISSING"
        )
        self.assertEqual(
            sync_rules.classify_sync_file("b", "a", "b").state, "UP_TO_DATE"
        )
        self.assertEqual(
            sync_rules.classify_sync_file("a", "a", "b").state, "UPDATE_AVAILABLE"
        )
        self.assertEqual(
            sync_rules.classify_sync_file("c", "a", "a").state, "LOCALLY_MODIFIED"
        )
        self.assertEqual(
            sync_rules.classify_sync_file("c", "a", "b").state, "CONFLICT"
        )

    def test_render_agents_template_existing_mode(self) -> None:
        tpl = "- `CORE_RULES.md`\n- `DOMAIN_*.md` — desc\n"
        rendered = sync_rules.render_agents_template(
            tpl, ["DOMAIN_PYTHON.md"], existing_project=True
        )
        self.assertIn("`DOMAIN_PYTHON.md`", rendered)
        self.assertNotIn("`DOMAIN_*.md`", rendered)
        self.assertIn("既存プロジェクト導入時の例外", rendered)

    def test_render_spec_template_substitutes_domains_and_issue_mode(self) -> None:
        tpl = (
            "- **適用ドメイン規約**: placeholder\n"
            "- **GitHub Issue 運用**: なし / あり\n"
        )
        rendered_multi = sync_rules.render_spec_template(
            tpl, ["DOMAIN_CHROME_EXT.md", "DOMAIN_PYTHON.md"], issue_mode="enabled"
        )
        self.assertIn(
            "- **適用ドメイン規約**: `DOMAIN_CHROME_EXT.md` / `DOMAIN_PYTHON.md`",
            rendered_multi,
        )
        self.assertIn("- **GitHub Issue 運用**: あり", rendered_multi)

        rendered_none = sync_rules.render_spec_template(tpl, [], issue_mode="none")
        self.assertIn("なし（汎用 `CORE_RULES.md` のみ）", rendered_none)
        self.assertIn("- **GitHub Issue 運用**: なし", rendered_none)

    def test_lessons_template_starts_without_active_entries(self) -> None:
        lessons_tpl = (REPO_ROOT / "templates" / "LESSONS_TEMPLATE.md").read_text(
            encoding="utf-8"
        )
        in_comment = False
        active_bullets: list[str] = []
        for raw_line in lessons_tpl.splitlines():
            line = raw_line.strip()
            if "<!--" in line and "-->" not in line:
                in_comment = True
                continue
            if in_comment:
                if "-->" in line:
                    in_comment = False
                continue
            if line.startswith("- "):
                active_bullets.append(line)
        self.assertEqual(active_bullets, [])

    def test_project_meta_roundtrip_and_strips_legacy_source_repo(self) -> None:
        raw: dict[str, object] = {
            "schema_version": 1,
            "rules_version": "1.0.1",
            "source_repo": r"C:\Users\local\ai-rules",
            "domains": ["DOMAIN_PYTHON.md"],
            "existing_project_adoption": True,
            "installed_at": "2026-12-25T00:00:00+00:00",
            "updated_at": "2026-12-25T01:00:00+00:00",
            "files": {"CORE_RULES.md": "abc123"},
            "template_hashes": {"SPEC.md": "def456"},
            "known_subdir_collisions": ["docs/SPEC.md"],
        }
        meta = sync_rules.ProjectMeta.from_dict(raw)
        self.assertEqual(meta.rules_version, "1.0.1")
        self.assertEqual(meta.domains, ("DOMAIN_PYTHON.md",))
        self.assertTrue(meta.existing_project_adoption)
        self.assertEqual(meta.known_subdir_collisions, ("docs/SPEC.md",))

        serialized = meta.to_dict()
        self.assertNotIn("source_repo", serialized)
        self.assertEqual(serialized["domains"], ["DOMAIN_PYTHON.md"])
        self.assertEqual(serialized["files"], {"CORE_RULES.md": "abc123"})

    def test_extract_universal_lessons_skips_comments_and_non_universal(self) -> None:
        sample = "\n".join(
            [
                "# LESSONS.md",
                "<!--",
                "- [汎用][テスト] コメント内の例は抽出しない",
                "-->",
                "- [仕様] 案件固有の教訓は抽出しない",
                "- [汎用][テスト] 境界値テスト -> 漏れ -> 1ケース固定",
                "<!-- - [汎用] 1行コメントも除外 -->",
                "- [汎用][運用]   余分な  空白   の正規化",
            ]
        )
        extracted = sync_rules.extract_universal_lessons(sample)
        self.assertEqual(
            extracted,
            [
                "[汎用][テスト] 境界値テスト -> 漏れ -> 1ケース固定",
                "[汎用][運用] 余分な 空白 の正規化",
            ],
        )

    def test_insert_pending_entries_preserves_resolved_section(self) -> None:
        initial = sync_rules.render_initial_inbox()
        entry = sync_rules.format_inbox_entry("abcdef012345", "[汎用] test lesson", "2026-12-25")
        updated = sync_rules.insert_pending_entries(initial, [entry])
        self.assertLess(
            updated.index("[id:abcdef012345]"),
            updated.index("## 処理済み（Resolved）"),
        )
        self.assertIn("abcdef012345", sync_rules.parse_inbox_ids(updated))


class TestInitAndUpgradeWorkflows(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.source = _make_source_repo(self.tmp_root, version="1.0.0")
        self.registry = self.tmp_root / "projects.local.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_init_dry_run_makes_zero_side_effects(self) -> None:
        target = self.tmp_root / "new-proj"
        actions, blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=True,
        )
        self.assertFalse(blocked)
        self.assertTrue(any(a.startswith("COPY CORE_RULES.md") for a in actions))
        self.assertFalse(target.exists())
        self.assertFalse(self.registry.exists())

    def test_init_is_idempotent_and_preserves_existing_owned_files(self) -> None:
        target = self.tmp_root / "existing-proj"
        target.mkdir()
        custom_spec = "# My custom SPEC\nkeep-me\n"
        (target / "SPEC.md").write_text(custom_spec, encoding="utf-8")

        # Initial adoption MUST block by default when same-name file exists in root
        blocked_actions, blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["chrome"],
            existing_project=True,
            issue_mode="enabled",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )
        self.assertTrue(blocked)
        self.assertTrue(any("COLLISION_ROOT SPEC.md" in a for a in blocked_actions))
        self.assertFalse((target / "CORE_RULES.md").exists())
        self.assertFalse((target / ".ai-rules.json").exists())
        self.assertFalse(self.registry.exists())

        # Re-running with allow_existing_collisions proceeds while keeping SPEC.md untouched
        _, blocked_after = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["chrome"],
            existing_project=True,
            issue_mode="enabled",
            registry_path=self.registry,
            register=True,
            dry_run=False,
            allow_existing_collisions=True,
        )
        self.assertFalse(blocked_after)

        # Existing SPEC.md must not be overwritten
        self.assertEqual((target / "SPEC.md").read_text(encoding="utf-8"), custom_spec)
        self.assertTrue((target / "CORE_RULES.md").is_file())
        self.assertTrue((target / "DOMAIN_CHROME_EXT.md").is_file())
        self.assertIn(
            "既存プロジェクト導入時の例外",
            (target / "AGENTS.md").read_text(encoding="utf-8"),
        )
        self.assertIn(str(target.resolve()), sync_rules.load_registry(self.registry))

        # Running init a second time on already-managed project must be idempotent
        before_agents = (target / "AGENTS.md").read_text(encoding="utf-8")
        before_lessons = (target / "LESSONS.md").read_text(encoding="utf-8")
        second_actions, second_blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["chrome"],
            existing_project=True,
            issue_mode="enabled",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )
        self.assertFalse(second_blocked)
        self.assertIn("UNCHANGED CORE_RULES.md", second_actions)
        self.assertIn("SKIP_OWNED AGENTS.md (never overwritten)", second_actions)
        self.assertEqual((target / "AGENTS.md").read_text(encoding="utf-8"), before_agents)
        self.assertEqual((target / "LESSONS.md").read_text(encoding="utf-8"), before_lessons)
        self.assertEqual(len(sync_rules.load_registry(self.registry)), 1)

    def test_init_blocks_on_subdir_collision_and_ignores_vendor_dirs(self) -> None:
        target = self.tmp_root / "subdir-proj"
        (target / "docs").mkdir(parents=True)
        (target / "packages" / "web").mkdir(parents=True)
        (target / "node_modules" / "pkg").mkdir(parents=True)

        # Subdir collisions (case-insensitive) + vendor noise that should be ignored
        (target / "docs" / "spec.md").write_text("# Old docs spec\n", encoding="utf-8")
        (target / "packages" / "web" / "AGENTS.md").write_text("# Sub AGENTS\n", encoding="utf-8")
        (target / "node_modules" / "pkg" / "SPEC.md").write_text("# Ignored\n", encoding="utf-8")

        exit_code = sync_rules.main(
            [
                "--source",
                str(self.source),
                "--registry",
                str(self.registry),
                "init",
                str(target),
                "--domain",
                "web",
                "--existing",
            ]
        )
        self.assertEqual(exit_code, 1)
        self.assertFalse((target / "CORE_RULES.md").exists())
        self.assertFalse((target / ".ai-rules.json").exists())

        # Verify scan_name_collisions ignores node_modules
        hits = sync_rules.scan_name_collisions(
            target, ["CORE_RULES.md", "DOMAIN_WEB_TS.md", "AGENTS.md", "SPEC.md", "LESSONS.md"]
        )
        hit_paths = [h.relative_path for h in hits]
        self.assertEqual(hit_paths, ["docs/spec.md", "packages/web/AGENTS.md"])

        # With --allow-existing-collisions, init succeeds, warns, and records subdir files in AGENTS.md & status
        actions, blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["web"],
            existing_project=True,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
            allow_existing_collisions=True,
        )
        self.assertFalse(blocked)
        self.assertTrue(any("WARN_SUBDIR_COLLISION docs/spec.md" in a for a in actions))
        agents_text = (target / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("`docs/spec.md`", agents_text)
        self.assertIn("`packages/web/AGENTS.md`", agents_text)

        report = sync_rules.inspect_project(self.source, target)
        self.assertEqual(
            [h.relative_path for h in report.subdir_collisions],
            ["docs/spec.md", "packages/web/AGENTS.md"],
        )
        formatted = sync_rules.format_status_report(report)
        self.assertIn("[SUBDIR_SAME_NAME] docs/spec.md", formatted)

    def test_preexisting_root_core_rules_never_auto_overwritten_on_later_upgrade(self) -> None:
        target = self.tmp_root / "legacy-rules-proj"
        target.mkdir()
        legacy_core = "# Legacy project rules\nDO NOT OVERWRITE\n"
        (target / "CORE_RULES.md").write_text(legacy_core, encoding="utf-8")

        actions, blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=True,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
            allow_existing_collisions=True,
            write_incoming=True,
        )
        self.assertFalse(blocked)
        self.assertEqual((target / "CORE_RULES.md").read_text(encoding="utf-8"), legacy_core)
        self.assertTrue((target / "CORE_RULES.md.incoming").is_file())
        self.assertTrue(any("SKIP_EXISTING CORE_RULES.md" in a for a in actions))

        # Baseline hash must NOT have been recorded for the unmanaged pre-existing file
        meta = json.loads((target / ".ai-rules.json").read_text(encoding="utf-8"))
        self.assertNotIn("CORE_RULES.md", meta["files"])

        # Subsequent upstream release & upgrade MUST treat it as CONFLICT and keep legacy file intact
        (self.source / "VERSION").write_text("2.0.0\n", encoding="utf-8")
        upgrade_actions, had_conflict = sync_rules.run_upgrade(
            source_root=self.source,
            target=target,
            dry_run=False,
            write_incoming=False,
            force=False,
            show_diff=False,
        )
        self.assertTrue(had_conflict)
        self.assertTrue(any("SKIP_CONFLICT CORE_RULES.md" in a for a in upgrade_actions))
        self.assertEqual((target / "CORE_RULES.md").read_text(encoding="utf-8"), legacy_core)

    def test_upgrade_updates_clean_files_and_notifies_template_changes(self) -> None:
        target = self.tmp_root / "clean-proj"
        sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["web"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )

        # Customize project-owned files
        (target / "SPEC.md").write_text("# Project Spec v1\n", encoding="utf-8")
        (target / "LESSONS.md").write_text("# Project Lessons\n- custom\n", encoding="utf-8")

        # Release v1.1.0 in upstream source repo
        (self.source / "VERSION").write_text("1.1.0\n", encoding="utf-8")
        updated_core = (self.source / "CORE_RULES.md").read_text(encoding="utf-8") + "\n<!-- v1.1.0 -->\n"
        (self.source / "CORE_RULES.md").write_text(updated_core, encoding="utf-8")
        updated_tpl = (self.source / "templates" / "SPEC_TEMPLATE.md").read_text(encoding="utf-8") + "\n## New\n"
        (self.source / "templates" / "SPEC_TEMPLATE.md").write_text(updated_tpl, encoding="utf-8")

        # Dry-run upgrade leaves everything untouched
        dry_actions, dry_conflict = sync_rules.run_upgrade(
            source_root=self.source,
            target=target,
            dry_run=True,
            write_incoming=False,
            force=False,
            show_diff=True,
        )
        self.assertFalse(dry_conflict)
        self.assertIn("UPDATE CORE_RULES.md", dry_actions)
        self.assertNotIn("<!-- v1.1.0 -->", (target / "CORE_RULES.md").read_text(encoding="utf-8"))

        # Real upgrade updates CORE_RULES.md and metadata, never touches SPEC/LESSONS
        actions, had_conflict = sync_rules.run_upgrade(
            source_root=self.source,
            target=target,
            dry_run=False,
            write_incoming=False,
            force=False,
            show_diff=False,
        )
        self.assertFalse(had_conflict)
        self.assertIn("UPDATE CORE_RULES.md", actions)
        self.assertTrue(any(a.startswith("TEMPLATE_UPDATED SPEC.md") for a in actions))
        self.assertIn("<!-- v1.1.0 -->", (target / "CORE_RULES.md").read_text(encoding="utf-8"))
        self.assertEqual((target / "SPEC.md").read_text(encoding="utf-8"), "# Project Spec v1\n")
        self.assertEqual((target / "LESSONS.md").read_text(encoding="utf-8"), "# Project Lessons\n- custom\n")

        meta = json.loads((target / ".ai-rules.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["rules_version"], "1.1.0")

        # Running upgrade a second time is idempotent and clears template notice
        second_actions, second_conflict = sync_rules.run_upgrade(
            source_root=self.source,
            target=target,
            dry_run=False,
            write_incoming=False,
            force=False,
            show_diff=False,
        )
        self.assertFalse(second_conflict)
        self.assertIn("UP_TO_DATE CORE_RULES.md", second_actions)
        self.assertFalse(any(a.startswith("TEMPLATE_UPDATED") for a in second_actions))

    def test_upgrade_protects_locally_modified_rule_and_supports_incoming_and_force(self) -> None:
        target = self.tmp_root / "custom-proj"
        sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )

        # Local edit to CORE_RULES.md + upstream release v1.2.0
        local_core = (target / "CORE_RULES.md").read_text(encoding="utf-8") + "\n<!-- local custom -->\n"
        (target / "CORE_RULES.md").write_text(local_core, encoding="utf-8")

        (self.source / "VERSION").write_text("1.2.0\n", encoding="utf-8")
        upstream_core = (self.source / "CORE_RULES.md").read_text(encoding="utf-8") + "\n<!-- upstream v1.2.0 -->\n"
        (self.source / "CORE_RULES.md").write_text(upstream_core, encoding="utf-8")

        # Default upgrade with --write-incoming skips overwrite and creates .incoming
        actions, had_conflict = sync_rules.run_upgrade(
            source_root=self.source,
            target=target,
            dry_run=False,
            write_incoming=True,
            force=False,
            show_diff=True,
        )
        self.assertTrue(had_conflict)
        self.assertTrue(any(a.startswith("SKIP_CONFLICT CORE_RULES.md") for a in actions))
        self.assertIn("<!-- local custom -->", (target / "CORE_RULES.md").read_text(encoding="utf-8"))
        self.assertTrue((target / "CORE_RULES.md.incoming").is_file())
        self.assertIn("<!-- upstream v1.2.0 -->", (target / "CORE_RULES.md.incoming").read_text(encoding="utf-8"))

        # --force creates .bak backup before updating synced rule, still preserves SPEC.md
        (target / "SPEC.md").write_text("# Owned Spec\n", encoding="utf-8")
        force_actions, force_conflict = sync_rules.run_upgrade(
            source_root=self.source,
            target=target,
            dry_run=False,
            write_incoming=False,
            force=True,
            show_diff=False,
        )
        self.assertFalse(force_conflict)
        self.assertTrue(any(a.startswith("FORCE_UPDATE CORE_RULES.md") for a in force_actions))
        self.assertIn("<!-- local custom -->", (target / "CORE_RULES.md.bak").read_text(encoding="utf-8"))
        self.assertIn("<!-- upstream v1.2.0 -->", (target / "CORE_RULES.md").read_text(encoding="utf-8"))
        self.assertEqual((target / "SPEC.md").read_text(encoding="utf-8"), "# Owned Spec\n")

    def test_bulk_all_handles_multiple_projects_and_missing_paths(self) -> None:
        proj_a = self.tmp_root / "proj-a"
        proj_b = self.tmp_root / "proj-b"
        ghost = self.tmp_root / "deleted-proj"

        for proj in (proj_a, proj_b):
            sync_rules.run_init(
                source_root=self.source,
                target=proj,
                domains=["python"],
                existing_project=False,
                issue_mode="none",
                registry_path=self.registry,
                register=True,
                dry_run=False,
            )
        sync_rules.register_project(self.registry, ghost, dry_run=False)

        # Bump upstream version
        (self.source / "VERSION").write_text("1.3.0\n", encoding="utf-8")
        (self.source / "CORE_RULES.md").write_text(
            (self.source / "CORE_RULES.md").read_text(encoding="utf-8") + "\n<!-- v1.3.0 -->\n",
            encoding="utf-8",
        )

        # CLI upgrade --all should update proj_a & proj_b and report error for ghost without crashing
        exit_code = sync_rules.main(
            [
                "--source",
                str(self.source),
                "--registry",
                str(self.registry),
                "upgrade",
                "--all",
            ]
        )
        self.assertEqual(exit_code, 1)  # ghost caused error
        self.assertIn("<!-- v1.3.0 -->", (proj_a / "CORE_RULES.md").read_text(encoding="utf-8"))
        self.assertIn("<!-- v1.3.0 -->", (proj_b / "CORE_RULES.md").read_text(encoding="utf-8"))

        # Unregister ghost -> status --all now exits cleanly with 0
        sync_rules.unregister_project(self.registry, ghost, dry_run=False)
        status_exit = sync_rules.main(
            [
                "--source",
                str(self.source),
                "--registry",
                str(self.registry),
                "status",
                "--all",
            ]
        )
        self.assertEqual(status_exit, 0)

    def test_init_meta_omits_source_repo_and_preserves_existing_flag(self) -> None:
        target = self.tmp_root / "meta-proj"
        target.mkdir()
        _, blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=True,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )
        self.assertFalse(blocked)

        meta = json.loads((target / ".ai-rules.json").read_text(encoding="utf-8"))
        self.assertNotIn("source_repo", meta)
        self.assertTrue(meta["existing_project_adoption"])

        # Re-running init to add a domain without --existing must keep existing_project_adoption=True
        _, blocked_rerun = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["web"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )
        self.assertFalse(blocked_rerun)
        meta_after = json.loads((target / ".ai-rules.json").read_text(encoding="utf-8"))
        self.assertTrue(meta_after["existing_project_adoption"])
        self.assertNotIn("source_repo", meta_after)

        # Legacy source_repo in an older .ai-rules.json is stripped on next upgrade
        meta_after["source_repo"] = r"C:\Users\example\ai-rules"
        (target / ".ai-rules.json").write_text(
            json.dumps(meta_after, indent=2) + "\n", encoding="utf-8"
        )
        (self.source / "VERSION").write_text("1.0.1\n", encoding="utf-8")
        _, had_conflict = sync_rules.run_upgrade(
            source_root=self.source,
            target=target,
            dry_run=False,
            write_incoming=False,
            force=False,
            show_diff=False,
        )
        self.assertFalse(had_conflict)
        meta_upgraded = json.loads((target / ".ai-rules.json").read_text(encoding="utf-8"))
        self.assertNotIn("source_repo", meta_upgraded)

    def test_init_prunes_resolved_subdir_collisions_from_meta(self) -> None:
        target = self.tmp_root / "prune-subdir-proj"
        (target / "docs").mkdir(parents=True)
        old_spec = target / "docs" / "SPEC.md"
        old_spec.write_text("# Old\n", encoding="utf-8")

        _, blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=True,
            issue_mode="none",
            registry_path=self.registry,
            register=False,
            dry_run=False,
            allow_existing_collisions=True,
        )
        self.assertFalse(blocked)
        meta_before = json.loads((target / ".ai-rules.json").read_text(encoding="utf-8"))
        self.assertEqual(meta_before["known_subdir_collisions"], ["docs/SPEC.md"])

        # After consolidating/removing docs/SPEC.md, re-running init clears stale entry
        old_spec.unlink()
        _, blocked_after = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=True,
            issue_mode="none",
            registry_path=self.registry,
            register=False,
            dry_run=False,
        )
        self.assertFalse(blocked_after)
        meta_after = json.loads((target / ".ai-rules.json").read_text(encoding="utf-8"))
        self.assertEqual(meta_after["known_subdir_collisions"], [])

    def test_upgrade_handles_missing_upstream_rule_without_breaking_bulk_all(self) -> None:
        proj_broken = self.tmp_root / "a-broken-upstream"
        proj_ok = self.tmp_root / "z-healthy"
        for proj in (proj_broken, proj_ok):
            sync_rules.run_init(
                source_root=self.source,
                target=proj,
                domains=["python"],
                existing_project=False,
                issue_mode="none",
                registry_path=self.registry,
                register=True,
                dry_run=False,
            )

        # Simulate a defunct domain name remaining in proj_broken's metadata
        meta_path = proj_broken / ".ai-rules.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["domains"].append("DOMAIN_OBSOLETE.md")
        meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

        # Release v1.1.0 upstream
        (self.source / "VERSION").write_text("1.1.0\n", encoding="utf-8")
        (self.source / "CORE_RULES.md").write_text(
            (self.source / "CORE_RULES.md").read_text(encoding="utf-8") + "\n<!-- v1.1.0 -->\n",
            encoding="utf-8",
        )

        # upgrade --all must NOT crash on proj_broken and MUST still upgrade proj_ok
        exit_code = sync_rules.main(
            [
                "--source",
                str(self.source),
                "--registry",
                str(self.registry),
                "upgrade",
                "--all",
            ]
        )
        self.assertEqual(exit_code, 1)
        self.assertIn("<!-- v1.1.0 -->", (proj_ok / "CORE_RULES.md").read_text(encoding="utf-8"))

        # Even --force must safely skip a missing upstream file instead of crashing
        actions, had_conflict = sync_rules.run_upgrade(
            source_root=self.source,
            target=proj_broken,
            dry_run=False,
            write_incoming=False,
            force=True,
            show_diff=False,
        )
        self.assertTrue(had_conflict)
        self.assertTrue(any("SKIP_CONFLICT DOMAIN_OBSOLETE.md" in a for a in actions))

    def test_bulk_all_isolates_non_utf8_file_and_accepts_utf8_bom(self) -> None:
        proj_sjis = self.tmp_root / "a-sjis-proj"
        proj_bom = self.tmp_root / "m-bom-proj"
        proj_ok = self.tmp_root / "z-ok-proj"

        for proj in (proj_sjis, proj_bom, proj_ok):
            sync_rules.run_init(
                source_root=self.source,
                target=proj,
                domains=["python"],
                existing_project=False,
                issue_mode="none",
                registry_path=self.registry,
                register=True,
                dry_run=False,
            )

        # Write non-UTF-8 bytes (Shift_JIS) to proj_sjis/CORE_RULES.md
        (proj_sjis / "CORE_RULES.md").write_bytes("日本語シフトJIS\n".encode("cp932"))

        # Add UTF-8 BOM to proj_bom's CORE_RULES.md and .ai-rules.json
        for fname in ("CORE_RULES.md", ".ai-rules.json"):
            p = proj_bom / fname
            p.write_bytes(b"\xef\xbb\xbf" + p.read_bytes())

        # status --all reports error for proj_sjis but succeeds cleanly for proj_bom & proj_ok
        bom_report = sync_rules.inspect_project(self.source, proj_bom)
        self.assertIsNone(bom_report.error)
        self.assertEqual(bom_report.synced_files[0].state, "UP_TO_DATE")

        sjis_report = sync_rules.inspect_project(self.source, proj_sjis)
        self.assertIsNotNone(sjis_report.error)
        self.assertIn("READ_ERROR", sjis_report.error or "")

        # Bump upstream and run upgrade --all: proj_bom and proj_ok must still upgrade
        (self.source / "VERSION").write_text("1.2.0\n", encoding="utf-8")
        (self.source / "CORE_RULES.md").write_text(
            (self.source / "CORE_RULES.md").read_text(encoding="utf-8") + "\n<!-- v1.2.0 -->\n",
            encoding="utf-8",
        )
        exit_code = sync_rules.main(
            [
                "--source",
                str(self.source),
                "--registry",
                str(self.registry),
                "upgrade",
                "--all",
            ]
        )
        self.assertEqual(exit_code, 1)
        self.assertIn("<!-- v1.2.0 -->", (proj_bom / "CORE_RULES.md").read_text(encoding="utf-8"))
        self.assertIn("<!-- v1.2.0 -->", (proj_ok / "CORE_RULES.md").read_text(encoding="utf-8"))

    def test_case_mismatched_root_file_consistent_across_init_status_and_upgrade(self) -> None:
        target = self.tmp_root / "case-proj"
        target.mkdir()
        lowercase_path = target / "core_rules.md"
        legacy_text = "# Lowercase legacy core rules\n"
        lowercase_path.write_text(legacy_text, encoding="utf-8")

        actions, blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=True,
            issue_mode="none",
            registry_path=self.registry,
            register=False,
            dry_run=False,
            allow_existing_collisions=True,
            write_incoming=True,
        )
        self.assertFalse(blocked)
        self.assertTrue(any("SKIP_EXISTING core_rules.md" in a for a in actions))
        self.assertTrue((target / "CORE_RULES.md.incoming").is_file())
        meta = json.loads((target / ".ai-rules.json").read_text(encoding="utf-8"))
        self.assertNotIn("CORE_RULES.md", meta["files"])

        # status MUST classify case-mismatched root file as CONFLICT (never MISSING or UP_TO_DATE)
        report = sync_rules.inspect_project(self.source, target)
        core_status = next(s for s in report.synced_files if s.filename == "CORE_RULES.md")
        self.assertEqual(core_status.state, "CONFLICT")
        self.assertIn("case mismatch", core_status.detail)

        # Default upgrade MUST skip without overwriting or duplicating
        upgrade_actions, had_conflict = sync_rules.run_upgrade(
            source_root=self.source,
            target=target,
            dry_run=False,
            write_incoming=False,
            force=False,
            show_diff=False,
        )
        self.assertTrue(had_conflict)
        self.assertTrue(any("SKIP_CONFLICT CORE_RULES.md" in a for a in upgrade_actions))
        self.assertEqual(lowercase_path.read_text(encoding="utf-8"), legacy_text)

        # --force backs up legacy content and normalizes filename casing to CORE_RULES.md
        _, force_conflict = sync_rules.run_upgrade(
            source_root=self.source,
            target=target,
            dry_run=False,
            write_incoming=False,
            force=True,
            show_diff=False,
        )
        self.assertFalse(force_conflict)
        self.assertEqual((target / "CORE_RULES.md.bak").read_text(encoding="utf-8"), legacy_text)
        root_names = [p.name for p in target.iterdir() if p.is_file()]
        self.assertIn("CORE_RULES.md", root_names)
        self.assertNotIn("core_rules.md", root_names)


class TestBidirectionalPullAndPromotion(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.source = _make_source_repo(self.tmp_root, version="1.1.0")
        self.registry = self.tmp_root / "projects.local.json"
        self.config_path = self.tmp_root / "home-config" / "config.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_setup_and_source_resolution_precedence(self) -> None:
        # Dry-run writes nothing
        dry_code = sync_rules.main(
            [
                "--config",
                str(self.config_path),
                "setup",
                str(self.source),
                "--remote-url",
                "https://github.com/example/ai-rules",
                "--dry-run",
            ]
        )
        self.assertEqual(dry_code, 0)
        self.assertFalse(self.config_path.exists())

        # Real setup persists config
        code = sync_rules.main(
            [
                "--config",
                str(self.config_path),
                "setup",
                str(self.source),
                "--remote-url",
                "https://github.com/example/ai-rules",
            ]
        )
        self.assertEqual(code, 0)
        cfg = sync_rules.load_user_config(self.config_path)
        self.assertIsNotNone(cfg)
        assert cfg is not None
        self.assertEqual(Path(cfg.default_source), self.source.resolve())
        self.assertEqual(cfg.remote_url, "https://github.com/example/ai-rules")

        # Precedence: explicit > AI_RULES_HOME > config.json
        alt_env = self.tmp_root / "env-src"
        alt_cli = self.tmp_root / "cli-src"
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(sync_rules.ENV_SOURCE_VAR, None)
            self.assertEqual(
                sync_rules.resolve_source_root(None, config_path=self.config_path),
                self.source.resolve(),
            )
            os.environ[sync_rules.ENV_SOURCE_VAR] = str(alt_env)
            self.assertEqual(
                sync_rules.resolve_source_root(None, config_path=self.config_path),
                alt_env.resolve(),
            )
            self.assertEqual(
                sync_rules.resolve_source_root(alt_cli, config_path=self.config_path),
                alt_cli.resolve(),
            )

        # Rejects non-parent directory
        not_parent = self.tmp_root / "empty-dir"
        not_parent.mkdir()
        bad_code = sync_rules.main(
            ["--config", str(self.config_path), "setup", str(not_parent)]
        )
        self.assertEqual(bad_code, 1)

    def test_pull_from_child_uses_home_config_and_updates_safely(self) -> None:
        sync_rules.run_setup(self.source, self.config_path, remote_url=None, dry_run=False)
        child = self.tmp_root / "secret-child-app"
        sync_rules.run_init(
            source_root=self.source,
            target=child,
            domains=["python"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=False,
            dry_run=False,
        )

        # Upstream releases v1.2.0
        (self.source / "VERSION").write_text("1.2.0\n", encoding="utf-8")
        (self.source / "CORE_RULES.md").write_text(
            (self.source / "CORE_RULES.md").read_text(encoding="utf-8") + "\n<!-- v1.2.0 -->\n",
            encoding="utf-8",
        )

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(sync_rules.ENV_SOURCE_VAR, None)
            # Dry-run pull makes zero changes
            dry_exit = sync_rules.main(
                [
                    "--config",
                    str(self.config_path),
                    "--registry",
                    str(self.registry),
                    "pull",
                    str(child),
                    "--dry-run",
                ]
            )
            self.assertEqual(dry_exit, 0)
            self.assertNotIn("<!-- v1.2.0 -->", (child / "CORE_RULES.md").read_text(encoding="utf-8"))

            # Real pull updates child and registers when --register is set
            pull_exit = sync_rules.main(
                [
                    "--config",
                    str(self.config_path),
                    "--registry",
                    str(self.registry),
                    "pull",
                    str(child),
                    "--register",
                ]
            )
            self.assertEqual(pull_exit, 0)

        self.assertIn("<!-- v1.2.0 -->", (child / "CORE_RULES.md").read_text(encoding="utf-8"))
        self.assertIn(str(child.resolve()), sync_rules.load_registry(self.registry))

    def test_propose_is_anonymous_idempotent_and_preserves_child_lessons(self) -> None:
        child = self.tmp_root / "confidential-client-proj"
        child.mkdir()
        lessons_body = (
            "# LESSONS.md\n"
            "- [仕様] 案件固有メモ\n"
            "- [汎用][テスト] UTF-8 BOM付き既存ファイル -> ハッシュ不一致 -> utf-8-sigで読む\n"
        )
        (child / "LESSONS.md").write_text(lessons_body, encoding="utf-8")

        # Dry-run writes no inbox
        dry_actions, dry_err = sync_rules.run_propose(
            source_root=self.source, target=child, manual_notes=(), dry_run=True
        )
        self.assertFalse(dry_err)
        self.assertTrue(any(a.startswith("ADD_PROPOSAL") for a in dry_actions))
        self.assertFalse((self.source / sync_rules.INBOX_FILENAME).exists())

        # First real propose writes anonymous entry to PROMOTION_INBOX.md
        actions, err = sync_rules.run_propose(
            source_root=self.source, target=child, manual_notes=(), dry_run=False
        )
        self.assertFalse(err)
        self.assertTrue(any(a.startswith("UPDATE_INBOX") for a in actions))

        inbox_path = self.source / sync_rules.INBOX_FILENAME
        inbox_text = inbox_path.read_text(encoding="utf-8")
        self.assertIn("UTF-8 BOM付き既存ファイル", inbox_text)
        # Strictly anonymous: child directory name and path must NEVER appear in inbox
        self.assertNotIn("confidential-client-proj", inbox_text)
        self.assertNotIn(str(child), inbox_text)
        # Child LESSONS.md must remain completely untouched
        self.assertEqual((child / "LESSONS.md").read_text(encoding="utf-8"), lessons_body)

        # Second propose is completely idempotent
        second_actions, second_err = sync_rules.run_propose(
            source_root=self.source, target=child, manual_notes=(), dry_run=False
        )
        self.assertFalse(second_err)
        self.assertTrue(any(a.startswith("NO_NEW_PROPOSALS") for a in second_actions))
        self.assertEqual(inbox_path.read_text(encoding="utf-8"), inbox_text)

        # Moving entry to Resolved still prevents duplicate re-proposal
        resolved_inbox = inbox_text.replace("- [ ] ", "- [x] ")
        inbox_path.write_text(resolved_inbox, encoding="utf-8")
        third_actions, third_err = sync_rules.run_propose(
            source_root=self.source, target=child, manual_notes=(), dry_run=False
        )
        self.assertFalse(third_err)
        self.assertTrue(any(a.startswith("NO_NEW_PROPOSALS") for a in third_actions))

        # Manual --note proposal works via CLI
        note_code = sync_rules.main(
            [
                "--source",
                str(self.source),
                "--config",
                str(self.config_path),
                "propose",
                "--note",
                "[汎用][運用] 手動提案のテスト -> 確認 -> 追記",
            ]
        )
        self.assertEqual(note_code, 0)
        self.assertIn("手動提案のテスト", inbox_path.read_text(encoding="utf-8"))

    def test_collect_all_deduplicates_across_projects_and_isolates_errors(self) -> None:
        child_a = self.tmp_root / "private-alpha"
        child_b = self.tmp_root / "private-beta"
        child_bad = self.tmp_root / "missing-child"
        child_a.mkdir()
        child_b.mkdir()

        shared_lesson = "- [汎用][設計] 共通の教訓 -> 問題 -> 対策\n"
        (child_a / "LESSONS.md").write_text(
            shared_lesson + "- [汎用][テスト] Alpha固有の汎用教訓 -> A -> B\n",
            encoding="utf-8",
        )
        (child_b / "LESSONS.md").write_text(
            shared_lesson + "- [汎用][運用] Beta固有の汎用教訓 -> C -> D\n",
            encoding="utf-8",
        )

        for p in (child_a, child_b, child_bad):
            sync_rules.register_project(self.registry, p, dry_run=False)

        exit_code = sync_rules.main(
            [
                "--source",
                str(self.source),
                "--registry",
                str(self.registry),
                "--config",
                str(self.config_path),
                "collect",
                "--all",
            ]
        )
        self.assertEqual(exit_code, 1)  # child_bad missing caused non-zero exit

        inbox_text = (self.source / sync_rules.INBOX_FILENAME).read_text(encoding="utf-8")
        # Shared lesson appears exactly once, both unique lessons present, zero project names
        self.assertEqual(inbox_text.count("共通の教訓"), 1)
        self.assertIn("Alpha固有の汎用教訓", inbox_text)
        self.assertIn("Beta固有の汎用教訓", inbox_text)
        self.assertNotIn("private-alpha", inbox_text)
        self.assertNotIn("private-beta", inbox_text)


class TestAiModeAndSkillInstall(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.source = _make_source_repo(self.tmp_root, version="1.2.0")
        shutil.copytree(REPO_ROOT / "skills", self.source / "skills")
        self.registry = self.tmp_root / "projects.local.json"
        self.config_path = self.tmp_root / "home-config" / "config.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_ai_mode_adopt_detects_stack_collisions_gitignore_and_makes_zero_writes(self) -> None:
        target = self.tmp_root / "legacy-chrome-react"
        (target / "docs").mkdir(parents=True)
        (target / "manifest.json").write_text(
            json.dumps({"manifest_version": 3, "name": "Demo"}), encoding="utf-8"
        )
        (target / "package.json").write_text(
            json.dumps(
                {
                    "dependencies": {"react": "^19.0.0"},
                    "devDependencies": {"webpack": "^5.0.0"},
                    "scripts": {"build": "webpack", "test": "vitest"},
                }
            ),
            encoding="utf-8",
        )
        (target / "CLAUDE.md").write_text("# Existing Claude rules\n", encoding="utf-8")
        (target / "docs" / "SPEC.md").write_text("# Old spec\n", encoding="utf-8")
        (target / ".gitignore").write_text("node_modules/\n", encoding="utf-8")

        before_snapshot = sorted(
            str(p.relative_to(target)) for p in target.rglob("*")
        )

        # Call via `init <target> --existing --ai-mode` -> must stay strictly read-only
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = sync_rules.main(
                [
                    "--source",
                    str(self.source),
                    "--config",
                    str(self.config_path),
                    "init",
                    str(target),
                    "--existing",
                    "--ai-mode",
                ]
            )
        self.assertEqual(code, 0)
        report = json.loads(buf.getvalue())

        self.assertTrue(report["read_only"])
        self.assertEqual(report["mode"], "adopt")
        summary = report["project_summary"]
        self.assertEqual(summary["detected_domains"], ["chrome"])
        self.assertTrue(any("React" in note for note in summary["detected_stack_notes"]))
        self.assertTrue(any("Webpack" in note for note in summary["detected_stack_notes"]))
        self.assertIn("npm run build", summary["detected_verify_commands"])
        self.assertIn("npm run test", summary["detected_verify_commands"])
        self.assertEqual(summary["existing_agent_files"], ["CLAUDE.md"])
        self.assertIn(".env", summary["gitignore_audit"]["missing_recommended"])
        self.assertIn("*.incoming", summary["gitignore_audit"]["missing_recommended"])
        self.assertEqual(len(report["adopt"]["collisions"]), 1)
        self.assertEqual(
            report["adopt"]["collisions"][0]["relative_path"], "docs/SPEC.md"
        )
        self.assertTrue(
            any("--allow-existing-collisions" in cmd for cmd in report["adopt"]["recommended_commands"])
        )

        # Zero files created or modified in target or registry
        after_snapshot = sorted(
            str(p.relative_to(target)) for p in target.rglob("*")
        )
        self.assertEqual(before_snapshot, after_snapshot)
        self.assertFalse(self.registry.exists())

    def test_ai_mode_update_reports_diffs_templates_markdown_and_zero_writes(self) -> None:
        target = self.tmp_root / "managed-py-proj"
        sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )

        # Local edit + upstream release v1.3.0 with template change
        (target / "CORE_RULES.md").write_text(
            (target / "CORE_RULES.md").read_text(encoding="utf-8") + "\n<!-- local -->\n",
            encoding="utf-8",
        )
        (self.source / "VERSION").write_text("1.3.0\n", encoding="utf-8")
        (self.source / "CORE_RULES.md").write_text(
            (self.source / "CORE_RULES.md").read_text(encoding="utf-8") + "\n<!-- v1.3.0 -->\n",
            encoding="utf-8",
        )
        (self.source / "templates" / "SPEC_TEMPLATE.md").write_text(
            (self.source / "templates" / "SPEC_TEMPLATE.md").read_text(encoding="utf-8") + "\n## Extra\n",
            encoding="utf-8",
        )

        before_core = (target / "CORE_RULES.md").read_text(encoding="utf-8")

        # Call via `pull <target> --ai-mode` -> JSON report, zero writes
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = sync_rules.main(
                [
                    "--source",
                    str(self.source),
                    "--config",
                    str(self.config_path),
                    "pull",
                    str(target),
                    "--ai-mode",
                ]
            )
        self.assertEqual(code, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["mode"], "update")
        self.assertEqual(report["update"]["installed_version"], "1.2.0")
        self.assertEqual(report["update"]["latest_version"], "1.3.0")

        core_entry = next(
            f for f in report["update"]["synced_files"] if f["filename"] == "CORE_RULES.md"
        )
        self.assertEqual(core_entry["state"], "CONFLICT")
        self.assertIn("<!-- v1.3.0 -->", core_entry["diff"])
        self.assertTrue(
            any(t["target_file"] == "SPEC.md" for t in report["update"]["template_updates"])
        )
        self.assertEqual((target / "CORE_RULES.md").read_text(encoding="utf-8"), before_core)
        self.assertFalse((target / "CORE_RULES.md.incoming").exists())

        # Markdown format renders interactive brief
        md_buf = io.StringIO()
        with redirect_stdout(md_buf):
            md_code = sync_rules.main(
                [
                    "--source",
                    str(self.source),
                    "--config",
                    str(self.config_path),
                    "ai-mode",
                    str(target),
                    "--format",
                    "markdown",
                ]
            )
        self.assertEqual(md_code, 0)
        md_out = md_buf.getvalue()
        self.assertIn("ai-rules ai-mode 診断レポート", md_out)
        self.assertIn("読み取り専用ポリシー", md_out)

    def test_setup_install_skill_respects_dry_run_and_writes_skill_file(self) -> None:
        skill_dir = self.tmp_root / "gemini-skills"

        dry_code = sync_rules.main(
            [
                "--config",
                str(self.config_path),
                "setup",
                str(self.source),
                "--install-skill",
                "--skill-dir",
                str(skill_dir),
                "--dry-run",
            ]
        )
        self.assertEqual(dry_code, 0)
        self.assertFalse(skill_dir.exists())

        real_code = sync_rules.main(
            [
                "--config",
                str(self.config_path),
                "setup",
                str(self.source),
                "--install-skill",
                "--skill-dir",
                str(skill_dir),
            ]
        )
        self.assertEqual(real_code, 0)
        installed_skill = skill_dir / "ai-rules-interactive" / "SKILL.md"
        self.assertTrue(installed_skill.is_file())
        content = installed_skill.read_text(encoding="utf-8")
        self.assertIn("name: ai-rules-interactive", content)
        self.assertIn("Read-Only", content)

    def test_setup_and_ai_mode_reject_child_repo_with_core_and_domains_only(self) -> None:
        # Reproduce real-world child project containing CORE_RULES.md + domains/ without VERSION/templates
        fake_parent = self.tmp_root / "network-detect"
        (fake_parent / "domains").mkdir(parents=True)
        (fake_parent / "CORE_RULES.md").write_text("# Old rules\n", encoding="utf-8")
        (fake_parent / "domains" / "DOMAIN_CHROME_EXT.md").write_text("# Old domain\n", encoding="utf-8")

        # setup MUST reject fake_parent
        setup_code = sync_rules.main(
            ["--config", str(self.config_path), "setup", str(fake_parent)]
        )
        self.assertEqual(setup_code, 1)
        self.assertFalse(self.config_path.exists())

        # Even if an old config.json already pointed to fake_parent, ai-mode MUST fail fast
        sync_rules.save_user_config(
            self.config_path,
            sync_rules.UserConfig(default_source=str(fake_parent)),
            dry_run=False,
        )
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(sync_rules.ENV_SOURCE_VAR, None)
            ai_code = sync_rules.main(
                ["--config", str(self.config_path), "pull", str(fake_parent), "--ai-mode"]
            )
        self.assertEqual(ai_code, 1)

    def test_init_rejects_escaped_quote_in_target_and_ai_mode_uses_clean_target(self) -> None:
        child = self.tmp_root / "clean-child"
        child.mkdir()

        # Stray literal quote from copying JSON-escaped command must raise ValueError
        with self.assertRaises(ValueError):
            sync_rules.run_init(
                source_root=self.source,
                target=Path('"C:\\project\\demo"'),
                domains=["chrome"],
                existing_project=True,
                issue_mode="none",
                registry_path=self.registry,
                register=False,
                dry_run=True,
            )

        # ai-mode recommended_commands must not wrap space-free path in escaped quotes
        report = sync_rules.build_ai_mode_report(self.source, child, requested_domains=["chrome"])
        self.assertEqual(report["source_root"], str(self.source.resolve()))
        cmds = report["adopt"]["recommended_commands"]
        self.assertTrue(all('\\"' not in c and '\\\\' not in c for c in cmds))
        self.assertIn(child.resolve().as_posix(), cmds[0])


class TestHtmlDashboard(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.source = _make_source_repo(self.tmp_root, version="1.3.0")
        self.registry = self.tmp_root / "projects.local.json"
        self.config_path = self.tmp_root / "home-config" / "config.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_dashboard_generates_rich_html_with_diffs_xss_escape_and_dry_run(self) -> None:
        proj_ok = self.tmp_root / "proj-ok"
        proj_conflict = self.tmp_root / "proj-conflict"
        proj_missing = self.tmp_root / "proj-gone"

        sync_rules.run_init(
            source_root=self.source,
            target=proj_ok,
            domains=["python"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )
        # Add 1 unpromoted [汎用] lesson to proj_ok
        (proj_ok / "LESSONS.md").write_text(
            "# LESSONS.md\n- [汎用][テスト] 境界チェック -> 漏れ -> 固定\n",
            encoding="utf-8",
        )

        (proj_conflict / "docs").mkdir(parents=True)
        (proj_conflict / "docs" / "SPEC.md").write_text("# Subdir spec\n", encoding="utf-8")
        sync_rules.run_init(
            source_root=self.source,
            target=proj_conflict,
            domains=["chrome"],
            existing_project=True,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
            allow_existing_collisions=True,
        )
        sync_rules.register_project(self.registry, proj_missing, dry_run=False)

        # Inject local edit containing XSS payload + upstream release v1.4.0 & template update
        (proj_conflict / "CORE_RULES.md").write_text(
            (proj_conflict / "CORE_RULES.md").read_text(encoding="utf-8")
            + "\n<script>alert('xss')</script>\n",
            encoding="utf-8",
        )
        (self.source / "VERSION").write_text("1.4.0\n", encoding="utf-8")
        (self.source / "CORE_RULES.md").write_text(
            (self.source / "CORE_RULES.md").read_text(encoding="utf-8") + "\n<!-- v1.4.0 -->\n",
            encoding="utf-8",
        )
        (self.source / "templates" / "SPEC_TEMPLATE.md").write_text(
            (self.source / "templates" / "SPEC_TEMPLATE.md").read_text(encoding="utf-8")
            + "\n## Added\n",
            encoding="utf-8",
        )

        out_html = self.tmp_root / "dashboard.local.html"

        # --dry-run writes nothing and never opens browser
        with mock.patch("sync_rules_lib.html_report.webbrowser.open") as mock_open:
            dry_code = sync_rules.main(
                [
                    "--source",
                    str(self.source),
                    "--registry",
                    str(self.registry),
                    "--config",
                    str(self.config_path),
                    "dashboard",
                    "--output",
                    str(out_html),
                    "--open",
                    "--dry-run",
                ]
            )
        self.assertEqual(dry_code, 1)  # proj_conflict / proj_missing are ERROR
        self.assertFalse(out_html.exists())
        mock_open.assert_not_called()

        # Real execution via `status --all --html <out> --open` writes HTML and calls webbrowser.open
        with mock.patch("sync_rules_lib.html_report.webbrowser.open") as mock_open:
            real_code = sync_rules.main(
                [
                    "--source",
                    str(self.source),
                    "--registry",
                    str(self.registry),
                    "--config",
                    str(self.config_path),
                    "status",
                    "--all",
                    "--html",
                    str(out_html),
                    "--open",
                ]
            )
        self.assertEqual(real_code, 1)
        self.assertTrue(out_html.is_file())
        mock_open.assert_called_once_with(out_html.resolve().as_uri())

        html_text = out_html.read_text(encoding="utf-8")
        self.assertIn("ai-rules 適用プロジェクト ダッシュボード", html_text)
        self.assertIn("proj-ok", html_text)
        self.assertIn("proj-conflict", html_text)
        self.assertIn("proj-gone", html_text)
        self.assertIn("未昇格 [汎用]: 1件", html_text)
        self.assertIn("TEMPLATE_NOTICE", html_text)
        self.assertIn("SUBDIR_SAME_NAME", html_text)
        self.assertIn("差分プレビュー（unified diff）", html_text)
        self.assertIn("<!-- v1.4.0 -->".replace("<", "&lt;").replace(">", "&gt;"), html_text)
        # Strict XSS escape check
        self.assertNotIn("<script>alert('xss')</script>", html_text)
        self.assertIn("&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;", html_text)


class TestDocsProfile(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.source = _make_source_repo(self.tmp_root, version="1.4.0")
        self.registry = self.tmp_root / "projects.local.json"
        self.config_path = self.tmp_root / "home-config" / "config.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_docs_lessons_template_starts_without_active_entries(self) -> None:
        lessons_tpl = (REPO_ROOT / "templates" / "docs" / "LESSONS_TEMPLATE.md").read_text(
            encoding="utf-8"
        )
        self.assertEqual(sync_rules.extract_universal_lessons(lessons_tpl), [])
        in_comment = False
        active_bullets: list[str] = []
        for raw_line in lessons_tpl.splitlines():
            line = raw_line.strip()
            if "<!--" in line and "-->" not in line:
                in_comment = True
                continue
            if in_comment:
                if "-->" in line:
                    in_comment = False
                continue
            if line.startswith("- "):
                active_bullets.append(line)
        self.assertEqual(active_bullets, [])

    def test_docs_init_dry_run_idempotency_and_validation(self) -> None:
        target = self.tmp_root / "project-hub"

        # Code-only domain must be rejected for docs profile
        with self.assertRaises(ValueError):
            sync_rules.run_init(
                source_root=self.source,
                target=target,
                domains=["python"],
                existing_project=False,
                issue_mode="none",
                registry_path=self.registry,
                register=True,
                dry_run=True,
                profile="docs",
            )
        self.assertFalse(target.exists())

        # Dry-run creates nothing
        dry_code = sync_rules.main(
            [
                "--source",
                str(self.source),
                "--registry",
                str(self.registry),
                "--config",
                str(self.config_path),
                "init",
                str(target),
                "--profile",
                "docs",
                "--dry-run",
            ]
        )
        self.assertEqual(dry_code, 0)
        self.assertFalse(target.exists())

        # Real init creates CORE_DOCS_RULES.md + docs templates (never CORE_RULES.md)
        real_code = sync_rules.main(
            [
                "--source",
                str(self.source),
                "--registry",
                str(self.registry),
                "--config",
                str(self.config_path),
                "init",
                str(target),
                "--profile",
                "docs",
                "--issue-mode",
                "enabled",
            ]
        )
        self.assertEqual(real_code, 0)
        self.assertTrue((target / "CORE_DOCS_RULES.md").is_file())
        self.assertFalse((target / "CORE_RULES.md").exists())
        agents_text = (target / "AGENTS.md").read_text(encoding="utf-8")
        spec_text = (target / "SPEC.md").read_text(encoding="utf-8")
        self.assertIn("`CORE_DOCS_RULES.md`", agents_text)
        self.assertNotIn("`DOMAIN_*.md`", agents_text)
        self.assertIn("Pre-Edit Consistency Check", spec_text)
        self.assertIn("- **GitHub Issue 運用**: あり", spec_text)

        meta = json.loads((target / ".ai-rules.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["profile"], "docs")
        self.assertIn("CORE_DOCS_RULES.md", meta["files"])
        self.assertNotIn("CORE_RULES.md", meta["files"])

        # Re-running init without --profile preserves docs profile idempotently
        rerun_actions, rerun_blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=[],
            existing_project=False,
            issue_mode="enabled",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )
        self.assertFalse(rerun_blocked)
        self.assertIn("UNCHANGED CORE_DOCS_RULES.md", rerun_actions)
        self.assertEqual((target / "AGENTS.md").read_text(encoding="utf-8"), agents_text)

        # Attempting to switch profile via init must raise ValueError
        with self.assertRaises(ValueError):
            sync_rules.run_init(
                source_root=self.source,
                target=target,
                domains=[],
                existing_project=False,
                issue_mode="none",
                registry_path=self.registry,
                register=False,
                dry_run=True,
                profile="code",
            )

    def test_docs_upgrade_isolates_code_templates_and_supports_propose_and_dashboard(self) -> None:
        docs_proj = self.tmp_root / "my-hub"
        code_proj = self.tmp_root / "my-app"

        sync_rules.run_init(
            source_root=self.source,
            target=docs_proj,
            domains=[],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
            profile="docs",
        )
        sync_rules.run_init(
            source_root=self.source,
            target=code_proj,
            domains=["python"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
            profile="code",
        )

        # Simulate legacy code project .ai-rules.json without 'profile' key (backward compatibility)
        code_meta_path = code_proj / ".ai-rules.json"
        legacy_meta = json.loads(code_meta_path.read_text(encoding="utf-8"))
        legacy_meta.pop("profile", None)
        code_meta_path.write_text(json.dumps(legacy_meta, indent=2) + "\n", encoding="utf-8")
        legacy_report = sync_rules.inspect_project(self.source, code_proj)
        self.assertIsNone(legacy_report.error)
        self.assertEqual(legacy_report.profile, "code")

        # Update ONLY code's SPEC_TEMPLATE.md -> docs project must NOT see a template notice
        (self.source / "templates" / "SPEC_TEMPLATE.md").write_text(
            (self.source / "templates" / "SPEC_TEMPLATE.md").read_text(encoding="utf-8")
            + "\n## Code Only\n",
            encoding="utf-8",
        )
        docs_report_before = sync_rules.inspect_project(self.source, docs_proj)
        self.assertEqual(docs_report_before.template_updates, ())
        code_report_before = sync_rules.inspect_project(self.source, code_proj)
        self.assertEqual(code_report_before.template_updates, ("SPEC.md",))

        # Release v1.5.0 updating CORE_DOCS_RULES.md and templates/docs/SPEC_TEMPLATE.md
        (self.source / "VERSION").write_text("1.5.0\n", encoding="utf-8")
        (self.source / "CORE_DOCS_RULES.md").write_text(
            (self.source / "CORE_DOCS_RULES.md").read_text(encoding="utf-8") + "\n<!-- v1.5.0 -->\n",
            encoding="utf-8",
        )
        (self.source / "templates" / "docs" / "SPEC_TEMPLATE.md").write_text(
            (self.source / "templates" / "docs" / "SPEC_TEMPLATE.md").read_text(encoding="utf-8")
            + "\n## Docs Extra\n",
            encoding="utf-8",
        )

        upgrade_actions, had_conflict = sync_rules.run_upgrade(
            source_root=self.source,
            target=docs_proj,
            dry_run=False,
            write_incoming=False,
            force=False,
            show_diff=False,
        )
        self.assertFalse(had_conflict)
        self.assertIn("UPDATE CORE_DOCS_RULES.md", upgrade_actions)
        self.assertTrue(
            any("templates/docs/SPEC_TEMPLATE.md" in a for a in upgrade_actions)
        )
        self.assertIn("<!-- v1.5.0 -->", (docs_proj / "CORE_DOCS_RULES.md").read_text(encoding="utf-8"))

        # Propose [汎用] lesson from docs project works anonymously
        (docs_proj / "LESSONS.md").write_text(
            "# LESSONS.md\n- [汎用][整合] 台帳を2箇所に重複記載 -> 状態が矛盾 -> 正本を1箇所に統一\n",
            encoding="utf-8",
        )
        prop_actions, prop_err = sync_rules.run_propose(
            source_root=self.source, target=docs_proj, manual_notes=(), dry_run=False
        )
        self.assertFalse(prop_err)
        self.assertTrue(any(a.startswith("UPDATE_INBOX") for a in prop_actions))
        inbox_text = (self.source / sync_rules.INBOX_FILENAME).read_text(encoding="utf-8")
        self.assertIn("台帳を2箇所に重複記載", inbox_text)
        self.assertNotIn("my-hub", inbox_text)

        # Dashboard shows profile badges for both docs and code projects
        out_html = self.tmp_root / "mixed-dashboard.html"
        _, _ = sync_rules.generate_html_dashboard(
            source_root=self.source,
            targets=[docs_proj, code_proj],
            output_path=out_html,
            dry_run=False,
            open_browser=False,
        )
        html_text = out_html.read_text(encoding="utf-8")
        self.assertIn("profile: docs", html_text)
        self.assertIn("profile: code", html_text)

    def test_ai_mode_autodetects_docs_profile_read_only(self) -> None:
        md_repo = self.tmp_root / "existing-hub"
        (md_repo / "projects").mkdir(parents=True)
        (md_repo / "README.md").write_text("# Hub\n", encoding="utf-8")
        (md_repo / "projects" / "overview.md").write_text("# Overview\n", encoding="utf-8")

        before_snapshot = sorted(str(p.relative_to(md_repo)) for p in md_repo.rglob("*"))

        buf = io.StringIO()
        with redirect_stdout(buf):
            code = sync_rules.main(
                [
                    "--source",
                    str(self.source),
                    "--config",
                    str(self.config_path),
                    "ai-mode",
                    str(md_repo),
                ]
            )
        self.assertEqual(code, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["mode"], "adopt")
        self.assertEqual(report["project_summary"]["detected_profile"], "docs")
        self.assertEqual(report["adopt"]["selected_profile"], "docs")
        self.assertIn("CORE_DOCS_RULES.md", report["adopt"]["planned_files"])
        self.assertTrue(
            any("--profile docs" in cmd for cmd in report["adopt"]["recommended_commands"])
        )

        # Strictly read-only
        after_snapshot = sorted(str(p.relative_to(md_repo)) for p in md_repo.rglob("*"))
        self.assertEqual(before_snapshot, after_snapshot)


class TestGitignoreTemplate(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.source = _make_source_repo(self.tmp_root, version="1.5.0")
        self.registry = self.tmp_root / "projects.local.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_find_missing_gitignore_patterns_and_template_completeness(self) -> None:
        tpl_text = (REPO_ROOT / "templates" / "GITIGNORE_TEMPLATE").read_text(
            encoding="utf-8"
        )
        self.assertEqual(
            sync_rules.find_missing_gitignore_patterns(
                tpl_text, has_node=True, has_python=True
            ),
            [],
        )
        # Negation line must not falsely satisfy .env
        missing = sync_rules.find_missing_gitignore_patterns(
            "!.env.example\n# *.incoming\n", has_node=True, has_python=True
        )
        self.assertEqual(
            missing,
            [".env", "*.incoming", "*.bak", "node_modules/", ".venv/", "__pycache__/"],
        )

    def test_init_creates_gitignore_when_absent_and_excludes_from_template_hashes(self) -> None:
        target = self.tmp_root / "fresh-app"

        # Dry-run logs CREATE .gitignore without writing
        dry_actions, dry_blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=True,
        )
        self.assertFalse(dry_blocked)
        self.assertIn("CREATE .gitignore", dry_actions)
        self.assertFalse(target.exists())

        # Real init creates .gitignore identically to templates/GITIGNORE_TEMPLATE
        actions, blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )
        self.assertFalse(blocked)
        self.assertIn("CREATE .gitignore", actions)
        expected_text = (self.source / "templates" / "GITIGNORE_TEMPLATE").read_text(
            encoding="utf-8"
        )
        self.assertEqual((target / ".gitignore").read_text(encoding="utf-8"), expected_text)

        # .gitignore must NOT be tracked in template_hashes (no upgrade notification noise)
        meta = json.loads((target / ".ai-rules.json").read_text(encoding="utf-8"))
        self.assertNotIn(".gitignore", meta["template_hashes"])

        (self.source / "templates" / "GITIGNORE_TEMPLATE").write_text(
            expected_text + "\n# extra\n", encoding="utf-8"
        )
        report = sync_rules.inspect_project(self.source, target)
        self.assertEqual(report.template_updates, ())

        # Re-running init is idempotent and emits no missing warnings
        rerun_actions, rerun_blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )
        self.assertFalse(rerun_blocked)
        self.assertIn("SKIP_OWNED .gitignore (never overwritten)", rerun_actions)
        self.assertFalse(any(a.startswith("WARN_GITIGNORE_") for a in rerun_actions))

    def test_init_preserves_existing_gitignore_without_collision_and_warns_missing(self) -> None:
        target = self.tmp_root / "legacy-with-gitignore"
        (target / "sub").mkdir(parents=True)
        existing_content = "# Existing ignore\ndist/\n"
        (target / ".gitignore").write_text(existing_content, encoding="utf-8")
        (target / "sub" / ".gitignore").write_text("*.tmp\n", encoding="utf-8")

        # Existing root & subdir .gitignore must NOT trigger collision block
        actions, blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=True,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )
        self.assertFalse(blocked)
        self.assertEqual((target / ".gitignore").read_text(encoding="utf-8"), existing_content)
        self.assertIn("SKIP_OWNED .gitignore (never overwritten)", actions)
        warn_lines = [a for a in actions if a.startswith("WARN_GITIGNORE_MISSING")]
        self.assertEqual(len(warn_lines), 1)
        for token in (".env", "*.incoming", "*.bak", ".venv/", "__pycache__/"):
            self.assertIn(token, warn_lines[0])
        self.assertNotIn("node_modules/", warn_lines[0])

        # Subdir .gitignore must not be reported as a subdir collision
        report = sync_rules.inspect_project(self.source, target)
        self.assertEqual(report.subdir_collisions, ())

        # Docs profile checks only base recommended patterns (.env, *.incoming, *.bak)
        docs_target = self.tmp_root / "docs-with-gitignore"
        docs_target.mkdir()
        (docs_target / ".gitignore").write_text(".env\n", encoding="utf-8")
        docs_actions, docs_blocked = sync_rules.run_init(
            source_root=self.source,
            target=docs_target,
            domains=[],
            existing_project=True,
            issue_mode="none",
            registry_path=self.registry,
            register=False,
            dry_run=False,
            profile="docs",
        )
        self.assertFalse(docs_blocked)
        docs_warns = [a for a in docs_actions if a.startswith("WARN_GITIGNORE_MISSING")]
        self.assertEqual(len(docs_warns), 1)
        self.assertIn("*.incoming, *.bak", docs_warns[0])
        self.assertNotIn("node_modules/", docs_warns[0])
        self.assertNotIn(".venv/", docs_warns[0])


class TestUnregisteredAndUndecidedDomains(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.source = _make_source_repo(self.tmp_root, version="1.6.0")
        self.registry = self.tmp_root / "projects.local.json"
        self.config_path = self.tmp_root / "home-config" / "config.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_undecided_code_start_and_later_domain_attach_emits_owned_update_hints(self) -> None:
        target = self.tmp_root / "idea-app"

        # 1) Start code project with no domain selected (undecided / dialogue-first)
        init_actions, blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=[],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )
        self.assertFalse(blocked)
        self.assertIn("COPY CORE_RULES.md", init_actions)
        self.assertFalse(any(a.startswith("HINT_UPDATE_OWNED") for a in init_actions))
        meta_initial = json.loads((target / ".ai-rules.json").read_text(encoding="utf-8"))
        self.assertEqual(meta_initial["profile"], "code")
        self.assertEqual(meta_initial["domains"], [])

        original_agents = (target / "AGENTS.md").read_text(encoding="utf-8")
        original_spec = (target / "SPEC.md").read_text(encoding="utf-8")
        self.assertNotIn("DOMAIN_PYTHON.md", original_agents)
        self.assertIn("なし（汎用 `CORE_RULES.md` のみ）", original_spec)

        # 2) Dry-run attach of python domain hints both AGENTS.md and SPEC.md without writing
        dry_attach_actions, dry_blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=True,
        )
        self.assertFalse(dry_blocked)
        self.assertIn("COPY DOMAIN_PYTHON.md", dry_attach_actions)
        self.assertTrue(
            any(
                a.startswith("HINT_UPDATE_OWNED AGENTS.md") and "DOMAIN_PYTHON.md" in a
                for a in dry_attach_actions
            )
        )
        self.assertTrue(
            any(
                a.startswith("HINT_UPDATE_OWNED SPEC.md") and "DOMAIN_PYTHON.md" in a
                for a in dry_attach_actions
            )
        )
        self.assertFalse((target / "DOMAIN_PYTHON.md").exists())

        # 3) Real attach copies DOMAIN_PYTHON.md, preserves owned files, emits hints
        attach_actions, attach_blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )
        self.assertFalse(attach_blocked)
        self.assertTrue((target / "DOMAIN_PYTHON.md").is_file())
        self.assertEqual((target / "AGENTS.md").read_text(encoding="utf-8"), original_agents)
        self.assertEqual((target / "SPEC.md").read_text(encoding="utf-8"), original_spec)
        self.assertTrue(any(a.startswith("HINT_UPDATE_OWNED AGENTS.md") for a in attach_actions))
        self.assertTrue(any(a.startswith("HINT_UPDATE_OWNED SPEC.md") for a in attach_actions))

        meta_after = json.loads((target / ".ai-rules.json").read_text(encoding="utf-8"))
        self.assertEqual(meta_after["domains"], ["DOMAIN_PYTHON.md"])
        self.assertIn("DOMAIN_PYTHON.md", meta_after["files"])

        # 4) Idempotent re-run with same domain emits NO new hints
        rerun_actions, rerun_blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["python"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )
        self.assertFalse(rerun_blocked)
        self.assertFalse(any(a.startswith("HINT_UPDATE_OWNED") for a in rerun_actions))

        # 5) If AGENTS.md already references the domain being attached, skip AGENTS hint
        (target / "AGENTS.md").write_text(
            original_agents + "\n- `DOMAIN_WEB_TS.md`\n", encoding="utf-8"
        )
        second_attach, second_blocked = sync_rules.run_init(
            source_root=self.source,
            target=target,
            domains=["web"],
            existing_project=False,
            issue_mode="none",
            registry_path=self.registry,
            register=True,
            dry_run=False,
        )
        self.assertFalse(second_blocked)
        self.assertFalse(any(a.startswith("HINT_UPDATE_OWNED AGENTS.md") for a in second_attach))
        self.assertTrue(
            any(
                a.startswith("HINT_UPDATE_OWNED SPEC.md") and "DOMAIN_WEB_TS.md" in a
                for a in second_attach
            )
        )

    def test_ai_mode_detects_unregistered_stacks_and_starter_repos_read_only(self) -> None:
        # Case 1: Go repository (unregistered stack)
        go_repo = self.tmp_root / "go-cli"
        go_repo.mkdir()
        (go_repo / "go.mod").write_text("module example.com/cli\n\ngo 1.23\n", encoding="utf-8")
        (go_repo / "main.go").write_text("package main\nfunc main() {}\n", encoding="utf-8")

        go_report = sync_rules.build_ai_mode_report(self.source, go_repo)
        go_summary = go_report["project_summary"]
        self.assertEqual(go_summary["detected_profile"], "code")
        self.assertEqual(go_summary["detected_domains"], [])
        self.assertIn("Go", go_summary["detected_unregistered_stacks"])
        self.assertIn("go test ./...", go_summary["detected_verify_commands"])
        self.assertTrue(
            any("未登録ドメインのスタック" in note for note in go_summary["detected_stack_notes"])
        )
        self.assertEqual(go_report["adopt"]["selected_domains"], [])
        self.assertEqual(go_report["adopt"]["planned_files"][0], "CORE_RULES.md")

        # Case 2: Non-web Node/TS CLI (unregistered stack)
        node_cli = self.tmp_root / "node-cli"
        node_cli.mkdir()
        (node_cli / "package.json").write_text(
            json.dumps({"name": "my-cli", "scripts": {"test": "node --test"}}),
            encoding="utf-8",
        )
        node_report = sync_rules.build_ai_mode_report(self.source, node_cli)
        node_summary = node_report["project_summary"]
        self.assertEqual(node_summary["detected_profile"], "code")
        self.assertEqual(node_summary["detected_domains"], [])
        self.assertIn("Node.js / TypeScript", node_summary["detected_unregistered_stacks"])
        self.assertIn("npm run test", node_summary["detected_verify_commands"])

        # Case 3: README.md-only starter repo must NOT be misclassified as docs
        starter_repo = self.tmp_root / "starter-repo"
        starter_repo.mkdir()
        (starter_repo / "README.md").write_text("# New Idea\n", encoding="utf-8")
        starter_report = sync_rules.build_ai_mode_report(self.source, starter_repo)
        starter_summary = starter_report["project_summary"]
        self.assertEqual(starter_summary["detected_profile"], "code")
        self.assertEqual(starter_summary["detected_domains"], [])
        self.assertEqual(starter_summary["detected_unregistered_stacks"], [])
        self.assertTrue(
            any("README.md のみ" in note and "対話で決める" in note for note in starter_summary["detected_stack_notes"])
        )

        # Case 4: Empty directory stays code + undecided note
        empty_repo = self.tmp_root / "empty-repo"
        empty_repo.mkdir()
        empty_report = sync_rules.build_ai_mode_report(self.source, empty_repo)
        self.assertEqual(empty_report["project_summary"]["detected_profile"], "code")
        self.assertTrue(
            any("空ディレクトリ" in note for note in empty_report["project_summary"]["detected_stack_notes"])
        )


if __name__ == "__main__":
    unittest.main()
