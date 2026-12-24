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

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))

import sync_rules  # noqa: E402


def _make_source_repo(root: Path, version: str = "1.0.0") -> Path:
    """Create an isolated copy of ai-rules inside a temporary directory."""
    src = root / "ai-rules-src"
    src.mkdir(parents=True, exist_ok=True)
    (src / "VERSION").write_text(f"{version}\n", encoding="utf-8")
    shutil.copy2(REPO_ROOT / "CORE_RULES.md", src / "CORE_RULES.md")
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


if __name__ == "__main__":
    unittest.main()
