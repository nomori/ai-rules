# CHANGELOG.md

## 1.6.0 (2026-12-27)
- 追加: 既存 3 ドメイン（`chrome` / `python` / `web`）以外の技術スタック（Go / Rust / Node CLI / GAS / C# 等）および、実装コード案件で技術スタック・ドメインを AI との対話で決めていく「未確定スタート」の公式ワークフローを整備
- 追加: `ai-rules init` で管理済みプロジェクトへ後からドメインを追加（`ai-rules init <target> --domain <...>`）した際、固有ファイル（`AGENTS.md` / `SPEC.md`）を上書きせずに参照未記載分だけを `HINT_UPDATE_OWNED` として案内する機能を追加（`--dry-run` / 本実行共通、既に記載済みの場合は重複通知しない）
- 追加: `ai-mode` に未登録ドメインのスタック検出（`detected_unregistered_stacks`：Go / Rust / 非 Web Node・TS / C# / Java・Kotlin / Flutter / Ruby / PHP / C・C++ / Swift / GAS / Shell 等、および `go test ./...` / `cargo test` の検証コマンド候補）と、空ディレクトリ／`README.md` のみの初期リポジトリを `docs` へ誤判定せず「ドメイン未確定コード開始 or `--profile docs`」として案内する判定を追加
- 変更: `CORE_RULES.md`、`templates/AGENTS_TEMPLATE.md`、`templates/SPEC_TEMPLATE.md`、`skills/ai-rules-interactive/SKILL.md`、`README.md` に未登録ドメイン（`AGENTS.md` / `SPEC.md` へ記載・3案件以上で親 `domains/` へ昇格検討）と対話決定・ドメイン後付け手順および専用初回プロンプトを追記し、`tests/test_sync_rules.py` に回帰テストを追加
- 変更: `README.md` を入口・ケース別早見表・日常コマンド中心へ大幅スリム化し、詳細ガイドを `docs/PROMPTS.md`・`docs/GUIDE_EXISTING.md`・`docs/REFERENCE.md` へ分離。あわせて `CORE_RULES.md` / `CORE_DOCS_RULES.md` の重複表現を引き算して可読性を改善（ルール内容・安全仕様は維持）

## 1.5.0 (2026-12-27)
- 追加: 汎用 `.gitignore` ひな型 `templates/GITIGNORE_TEMPLATE`（`.env` / `*.incoming` / `*.bak` / ローカル出力・ログ・DB / Python / Node・Web / OS・エディタ生成物）を新設
- 追加: `ai-rules init` で対象プロジェクトに `.gitignore` が未存在の場合のみ `templates/GITIGNORE_TEMPLATE` から自動生成する機能を追加（既存 `.gitignore` は衝突ブロックせず無断上書きも禁止し、不足している推奨パターンだけを `WARN_GITIGNORE_MISSING` で警告表示；`template_hashes` の更新通知対象外）
- 変更: `.gitignore` 推奨パターン検査ロジックを `tools/sync_rules_lib/logic.py` の `find_missing_gitignore_patterns` へ共通化（否定行 `!` による誤判定も防止）し、`ai-mode` と `init` で共用
- 変更: `README.md` に `templates/GITIGNORE_TEMPLATE` と `init` 時の `.gitignore` 自動配置・不足警告の挙動を追記し、`tests/test_sync_rules.py` に回帰テストを追加

## 1.4.0 (2026-12-26)
- 追加: 実装コードを持たない Markdown 主体プロジェクト（複数プロジェクト横断管理・横断設計・調査/ナレッジ蓄積、画像・構造化データ併用）向けのプロファイル分離機能（`--profile docs`、デフォルト `--profile code`）を追加
- 追加: 非コード案件向け共通規約 `CORE_DOCS_RULES.md`（原則 MD 構成、SSOT、構成合意ゲート、既存記述・意思決定保護、事実/推測/未確認分離、リンク・データ整合性、`VERSION`/`CHANGELOG.md` 同期、2層自己改善）および専用テンプレート一式 `templates/docs/`（`AGENTS_TEMPLATE.md` / `SPEC_TEMPLATE.md` / `LESSONS_TEMPLATE.md`）を新設
- 変更: `tools/sync_rules_lib/`（`models` / `logic` / `fs` / `init_cmd` / `upgrade_cmd` / `ai_mode` / `cli_parser` / `cli` / `html_report`）をプロファイル対応へ拡張し、`.ai-rules.json` への `profile` 保存（既存 `profile` 未記載メタの後方互換維持）、`docs` 案件へのコードドメイン誤指定防止、プロファイル別テンプレートハッシュ管理、`ai-mode` での Markdown 中心ディレクトリ自動判定、HTML ダッシュボードへのプロファイルバッジ表示を追加
- 変更: `README.md` と `skills/ai-rules-interactive/SKILL.md` に `--profile docs` の導入・運用手順を追記し、`tests/test_sync_rules.py` に `docs` プロファイルの回帰テストを追加

## 1.3.1 (2026-12-26)
- 変更: `CORE_RULES.md` §8（および §9 チェックリスト）を「§8-1 プロジェクトの自己改善（子リポジトリ完結）」と「§8-2 親規約 `ai-rules` の自己改善・還流（親リポジトリへ分離）」へ明示分割し、子側での共通規約直接編集禁止との整合を統一
- 変更: `templates/AGENTS_TEMPLATE.md`・`templates/LESSONS_TEMPLATE.md`・`README.md` の振り返り／審査プロンプトを子プロジェクト用と親リポジトリ用の2ループへ明確に役割分離し、`README.md` に `.ai-rules.json` / `projects.local.json` / `~/.ai-rules/config.json` / `AGENTS.md` の仕組みと適用確認方法を追記

## 1.3.0 (2026-12-26)
- 追加: 適用済みプロジェクトのバージョン・ドメイン・各規約の同期状態・ローカル改変/コンフリクト時の unified diff プレビュー・テンプレート更新通知・サブディレクトリ衝突・未昇格 `[汎用]` 教訓数・フィルタ/検索・推奨コマンドコピーを1枚で確認できるスタンドアロン HTML ダッシュボード機能（`ai-rules dashboard` / `ai-rules status --all --html`、`--open`・`--dry-run` 対応、デフォルト出力 `tools/status.local.html`）を追加（`html_report.py` / `html_template.py`）
- 追加: `tests/test_sync_rules.py` に HTML ダッシュボード生成・diff 表示・XSS エスケープ・`--dry-run` / `--open`・エラー分離の回帰テストを追加
- 変更: `README.md` に `ai-rules dashboard --open` / `status --all --html` の利用手順を追記

## 1.2.1 (2026-12-26)
- 修正: 親リポジトリ検証（`is_valid_source_root` / `validate_source_root`）を厳格化し、`CORE_RULES.md` と `domains/` のみを持つ子プロジェクトを `setup` が親として誤登録する不具合および未設定時のサイレント `0.0.0` 応答を修正
- 修正: `ai-mode` の `recommended_commands` でカレントディレクトリは `.`、他パスもスラッシュ区切り（スペース時のみクォート）に統一して JSON コピペ時の `\"` / `\\` 崩れを防止し、`init` で引用符混入パスや親自身への適用を即時拒否するように強化
- 追加: 上記バグの回帰テスト2件を `tests/test_sync_rules.py` に追加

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
