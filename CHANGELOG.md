# CHANGELOG.md

## 1.0.0 (2026-12-25)
- 追加: `CORE_RULES.md` にテスト・回帰保護ルール、変更規模別フロー、自己組織化ルール、自己改善プロセスを追加
- 追加: 各 `domains/DOMAIN_*.md` にドメイン固有のテスト・回帰保護セクションを追加
- 追加: `templates/AGENTS_TEMPLATE.md`・`templates/LESSONS_TEMPLATE.md` を新設し、`templates/SPEC_TEMPLATE.md` に回帰チェックと検証コマンド欄を追加
- 追加: 導入・状態確認・バージョンアップ・一括管理を行う CLI ツール `tools/sync_rules.py`（ルート・別ディレクトリ同名ファイルの事前衝突検知とデフォルト停止保護つき）と自動テスト `tests/test_sync_rules.py` を追加
- 追加: 全体アーキテクチャ図 `assets/ai-rules-overview.jpg` を追加し、`README.md` 冒頭に埋め込み
- 変更: `README.md` に既存プロジェクト段階導入手順、振り返り・代謝プロンプト、CLI 利用手順を追記
