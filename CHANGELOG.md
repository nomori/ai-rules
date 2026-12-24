# CHANGELOG.md

## 1.2.0 (2026-12-25)
- 追加: 既存プロジェクトへの初回段階導入（`adopt`）と導入済み案件への新ルール・コンフリクト・テンプレート更新反映（`update`）を自動判定し、読み取り専用で構造化診断（JSON / Markdown）を返す `ai-mode` コマンドおよび `init --ai-mode` / `pull --ai-mode` オプションを追加（`tools/sync_rules_lib/ai_mode.py`）
- 追加: 読み取り専用で対話インタビュー→ドラフト・手動コマンド提示まで行う Antigravity スキル `skills/ai-rules-interactive/SKILL.md` と、グローバル配置を行う `ai-rules setup --install-skill` オプションを追加
- 変更: `README.md` に `ai-mode` と `ai-rules-interactive` スキルの利用手順を追記し、`assets/ai-rules-overview.jpg` を双方向・`ai-mode` 対応へ刷新、初見向け詳細図 `assets/ai-rules-architecture-detail.jpg` を新設・埋め込み

## 1.1.0 (2026-12-25)
- 追加: 子プロジェクトから親リポジトリの最新規約を取得する `pull` コマンド、および `[汎用]` 教訓を親の `PROMOTION_INBOX.md` へ匿名・重複排除（冪等）で送る `propose` / 一括収集 `collect` コマンドを追加
- 追加: `~/.ai-rules/config.json` および環境変数 `AI_RULES_HOME` で親パスを管理する `setup` コマンド（将来の GitHub 連携用 `remote_url` 予約済み）と、外部依存ゼロの `pyproject.toml`（`pip install -e .` で `ai-rules` コマンド化）を追加
- 追加: 親リポジトリ側の匿名昇格審査キュー `PROMOTION_INBOX.md` と、`README.md` に双方向ワークフロー・昇格審査プロンプトを追記
- 変更: `CORE_RULES.md` §8 に `propose` / `collect` を用いた昇格還流フローを追記し、`.gitignore` に `*.egg-info/` を追加

## 1.0.1 (2026-12-25)
- 修正: `templates/LESSONS_TEMPLATE.md` のサンプル2行をコメント内へ移し、新規案件に架空の `[汎用]` 教訓が混入しないように変更
- 修正: `templates/SPEC_TEMPLATE.md` §7 を Phase 1（コード無改変の事前点検・合意）と Phase 2（合意後の事前固定テスト追加・実装）に分離し、`CORE_RULES.md` / `AGENTS_TEMPLATE.md` / `README.md` と整合
- 変更: `CORE_RULES.md` の Git 自動 push 条件を `SPEC.md` で Private 明記・合意済み時のみへフェイルセーフ化し、バージョン定義ファイル・`ARCHITECTURE.md` 項目を汎用表現へ整理（`.gitignore` 推奨に `*.incoming` / `*.bak` を追記）
- 修正: `tools/sync_rules.py` で `.ai-rules.json` へのマシン固有パス `source_repo` 出力を廃止、上流ファイル欠損時の `upgrade` クラッシュ修正、`--all` 実行時のプロジェクト単位例外分離、UTF-8 BOM 対応、`init` 再実行時の `existing_project_adoption` 維持と解決済み `known_subdir_collisions` の整理、大文字小文字違いルートファイルの判定整合性を修正
- 変更: `tools/sync_rules.py` を `ProjectMeta` 型化しつつ責務別モジュール `tools/sync_rules_lib/`（`models` / `logic` / `fs` / `init_cmd` / `upgrade_cmd` / `cli`）へ分割し、`tools/sync_rules.py` は薄い CLI 入口・互換ファサードに整理
- 変更: `README.md` に `tools/sync_rules_lib/` 構成、`register` / `upgrade --force` / 手動コピー後の管理取り込み手順、テンプレート更新通知と `*.incoming` / `*.bak` の扱いを追記
- 変更: `assets/ai-rules-overview.jpg` から固定バージョン表記（`v1.0.0`）を撤去し、教訓ループ表現を「`LESSONS.md` へ1行記録」に統一
- 追加: `tests/test_sync_rules.py` にバグ・境界ケースおよび `ProjectMeta` シリアライズの回帰テスト8件を追加

## 1.0.0 (2026-12-25)
- 追加: `CORE_RULES.md` にテスト・回帰保護ルール、変更規模別フロー、自己組織化ルール、自己改善プロセスを追加
- 追加: 各 `domains/DOMAIN_*.md` にドメイン固有のテスト・回帰保護セクションを追加
- 追加: `templates/AGENTS_TEMPLATE.md`・`templates/LESSONS_TEMPLATE.md` を新設し、`templates/SPEC_TEMPLATE.md` に回帰チェックと検証コマンド欄を追加
- 追加: 導入・状態確認・バージョンアップ・一括管理を行う CLI ツール `tools/sync_rules.py`（ルート・別ディレクトリ同名ファイルの事前衝突検知とデフォルト停止保護つき）と自動テスト `tests/test_sync_rules.py` を追加
- 追加: 全体アーキテクチャ図 `assets/ai-rules-overview.jpg` を追加し、`README.md` 冒頭に埋め込み
- 変更: `README.md` に既存プロジェクト段階導入手順、振り返り・代謝プロンプト、CLI 利用手順を追記
