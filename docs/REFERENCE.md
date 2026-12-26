# リファレンス（仕組み・構成・CLI 全コマンド・安全仕様）

## 全体アーキテクチャ詳細図

親リポジトリ（ルール母艦）・双方向 CLI（`ai-rules`）・子プロジェクトの 2 層分離・開発＆学習の循環フローをまとめた詳細図です。

![ai-rules 全体アーキテクチャ詳細図](../assets/ai-rules-architecture-detail.jpg)

---

## 仕組み：管理ファイルと状態判定

| ファイル | 置き場所 | Git 管理 | 役割 |
| :--- | :--- | :--- | :--- |
| `.ai-rules.json` | 各子プロジェクト直下 | **可**（ローカルパス非保存） | **適用の実体（台帳）**。バージョン・プロファイル（`code` / `docs`）・ドメイン・各規約の SHA-256 ハッシュを保持 |
| `tools/projects.local.json` | 親リポジトリ内 | 不可（`.gitignore` 済） | **巡回用の住所録**。`--all` / `dashboard` で見に行く子プロジェクトのパス一覧のみ |
| `~/.ai-rules/config.json` | ユーザーホーム配下 | 不可（マシンローカル） | 子プロジェクト側から親リポジトリを参照するための親パス設定（`ai-rules setup` で保存） |

- **3 点比較による状態判定**: `status` / `dashboard` / `upgrade` は「子の現在ファイル」「`.ai-rules.json` の記録ハッシュ」「親の最新ファイル」を比較し、`UP_TO_DATE` / `UPDATE_AVAILABLE` / `LOCALLY_MODIFIED` / `CONFLICT` / `MISSING` を判定します。
- **住所録と台帳の独立性**: `projects.local.json` に載っていても子側に `.ai-rules.json` が無ければ `NOT_MANAGED` 扱いになり、逆に住所録未登録でも子側に `.ai-rules.json` があれば子から `ai-rules pull` できます（後から `ai-rules register` で一括管理へ追加可能）。
- **親リポジトリの解決優先順位**: `--source` 引数 ＞ 環境変数 `AI_RULES_HOME` ＞ `~/.ai-rules/config.json` ＞ スクリプト位置の自動検出。
- **AI が規約を認識しているかの確認**: 子プロジェクトのチャットで「このリポジトリで適用中の規約と基本ルールを 3 行で答えて」と聞くか、改修依頼時にコードを書かず Phase 1（事前点検報告）で止まるかで確認できます。

---

## ディレクトリ構成

| パス | 役割 | 新規案件への持ち込み |
| :--- | :--- | :--- |
| `CORE_RULES.md` | コード案件向け共通規約（`--profile code` デフォルト） | **必須**（`code` 案件） |
| `CORE_DOCS_RULES.md` | 非コード／Markdown 案件向け共通規約（`--profile docs`） | **必須**（`docs` 案件） |
| `domains/DOMAIN_CHROME_EXT.md` | Chrome 拡張固有（MV3、TS のみ・React なし、セレクタ定数化、Shadow DOM） | 該当時のみ |
| `domains/DOMAIN_PYTHON.md` | Python 固有（標準ライブラリ優先、型ヒント、冪等性、`--dry-run`、`logging`） | 該当時のみ |
| `domains/DOMAIN_WEB_TS.md` | Web / PWA 固有（TypeScript + React + Vite、状態管理ミニマル、API 境界集約） | 該当時のみ |
| `templates/` | コード案件用 `AGENTS_TEMPLATE.md` / `SPEC_TEMPLATE.md` / `LESSONS_TEMPLATE.md` と汎用 `GITIGNORE_TEMPLATE` | **推奨**（`init` で自動展開） |
| `templates/docs/` | 非コード／Markdown 案件（`--profile docs`）用テンプレート一式 | **推奨**（`docs` 案件で自動展開） |
| `tools/sync_rules.py` / `tools/sync_rules_lib/` | CLI 入口および責務別内部モジュール（Python 3.12+ 標準ライブラリのみ） | 親側で管理（`pip install -e .` で `ai-rules` 化） |
| `skills/ai-rules-interactive/` | 読み取り専用・対話形式で導入／更新を支援する Antigravity スキル | `ai-rules setup --install-skill` で配置 |
| `PROMOTION_INBOX.md` | 子から上がった `[汎用]` 教訓の匿名・重複排除済み昇格審査キュー | 親側で管理 |
| `docs/` | プロンプト集（`PROMPTS.md`）・既存導入ガイド（`GUIDE_EXISTING.md`）・本リファレンス（`REFERENCE.md`） | 親側で管理 |
| `tests/test_sync_rules.py` | CLI 自動回帰テスト（一時ディレクトリ使用・実環境非汚染） | 親側で実行 |
| `VERSION` / `CHANGELOG.md` / `pyproject.toml` | バージョン定義・変更履歴・外部依存ゼロのパッケージ定義 | 親側で管理 |

---

## CLI コマンド一覧

※ `pip install -e .` 未実行時は `ai-rules` を `python tools/sync_rules.py` に置き換えて実行できます。

### 初回セットアップ（マシン 1 回）
```powershell
pip install -e .
ai-rules setup                  # ~/.ai-rules/config.json に親パスを保存
ai-rules setup --install-skill  # Antigravity 対話スキルもグローバル配置
# ai-rules setup --remote-url "https://github.com/<user>/ai-rules"  # 将来のリモート連携用予約
```

### 導入・ドメイン後付け（`init`）
```powershell
# コード案件（ドメイン指定・複数指定・Issue 有効化）
ai-rules init "C:\project\my-ext" --domain chrome --dry-run
ai-rules init "C:\project\my-ext" --domain chrome
ai-rules init "C:\project\my-tool" --domain chrome --domain python --issue-mode enabled

# コード案件（未登録スタック または 対話でスタック決定 → 決定後に既存ドメインを後付け）
ai-rules init "C:\project\my-idea" --dry-run
ai-rules init "C:\project\my-idea"
ai-rules init "C:\project\my-idea" --domain python --dry-run
ai-rules init "C:\project\my-idea" --domain python

# 非コード／Markdown 案件
ai-rules init "C:\project\my-hub" --profile docs --dry-run
ai-rules init "C:\project\my-hub" --profile docs

# 既存プロジェクト（衝突保護・*.incoming 出力）
ai-rules init "C:\project\legacy-app" --domain python --existing --allow-existing-collisions --write-incoming
```
- `.gitignore` が未存在なら `templates/GITIGNORE_TEMPLATE` から自動生成し、既存時は上書きせず不足推奨項目だけを `WARN_GITIGNORE_MISSING` で警告します。
- 管理済み案件へ `--domain` を後付けした場合、固有ファイル（`AGENTS.md` / `SPEC.md`）は上書きせず、参照未記載分だけを `HINT_UPDATE_OWNED` として案内します。

### 読み取り専用診断（`ai-mode`）
```powershell
ai-rules ai-mode .                   # adopt / update を自動判定して JSON 出力
ai-rules ai-mode . --format markdown # 他 AI チャット貼付用 Markdown 出力
ai-rules init . --existing --ai-mode
ai-rules pull --ai-mode
```

### 子プロジェクト側（子 ⇄ 親：`pull` / `propose`）
```powershell
# 親の最新規約を安全に取得
ai-rules pull --dry-run --diff
ai-rules pull

# 子の LESSONS.md から [汎用] 教訓を親の PROMOTION_INBOX.md へ匿名送信（冪等・重複排除）
ai-rules propose --dry-run
ai-rules propose
ai-rules propose --note "[汎用][運用] 変更内容 -> 起きた問題 -> 次回の確認観点"
```

### 親リポジトリ側（一括管理：`list` / `status` / `dashboard` / `upgrade` / `collect` / `register`）
```powershell
ai-rules list
ai-rules status --all
ai-rules dashboard --open                  # スタンドアロン HTML ダッシュボード生成・ブラウザ表示
ai-rules status --all --html --open        # status と同時出力（既定: tools/status.local.html）

ai-rules collect --all --dry-run           # 全子案件の [汎用] 教訓を一括匿名収集
ai-rules collect --all

ai-rules upgrade --all --dry-run --diff    # 差分確認後に全案件へ一括配信
ai-rules upgrade --all
ai-rules upgrade "C:\project\my-tool" --write-incoming --diff  # ローカル改変を .incoming で安全比較
ai-rules upgrade "C:\project\my-tool" --force                  # .bak 保存つきで最新規約へ統一（固有ファイルは対象外）

ai-rules register "C:\project\moved-tool"
ai-rules unregister "C:\project\old-tool"
```

---

## 手動コピーと後からの管理取り込み

CLI を使わず手動コピーする場合（PowerShell 例）：
```powershell
Copy-Item "C:\path\to\ai-rules\CORE_RULES.md" .\
Copy-Item "C:\path\to\ai-rules\domains\DOMAIN_CHROME_EXT.md" .\
Copy-Item "C:\path\to\ai-rules\templates\AGENTS_TEMPLATE.md" .\AGENTS.md
Copy-Item "C:\path\to\ai-rules\templates\SPEC_TEMPLATE.md" .\SPEC.md
Copy-Item "C:\path\to\ai-rules\templates\LESSONS_TEMPLATE.md" .\LESSONS.md
Copy-Item "C:\path\to\ai-rules\templates\GITIGNORE_TEMPLATE" .\.gitignore
```
手動コピー済み案件を後から CLI 管理下へ取り込む場合は以下を実行します（未改変の共通規約を登録し、固有ファイルは上書きしません）：
```powershell
ai-rules init "<案件パス>" --domain chrome --allow-existing-collisions
```

---

## 安全仕様（2 層分離と保護ルール）

- **適用優先順位**: 案件固有（`AGENTS.md` / `SPEC.md`） ＞ ドメイン規約（`DOMAIN_*.md`） ＞ 全体共通（`CORE_RULES.md` / `CORE_DOCS_RULES.md`）。
- **同期対象（`CORE_RULES.md` / `CORE_DOCS_RULES.md` / `DOMAIN_*.md`）**: 未改変なら自動更新。ローカル改変がある場合は無断上書きせず停止します（`--write-incoming` で `.incoming` 出力、`--force` 時のみ `.bak` バックアップ付き上書き）。マージ後の `*.incoming` / `*.bak` は削除し、`.gitignore` にも登録しておきます。
- **案件固有（`AGENTS.md` / `SPEC.md` / `LESSONS.md` / `.gitignore`）**: `--force` を含め**絶対上書きしません**。テンプレート更新時のみ通知します（`upgrade` 本実行時に確認済みとして基準ハッシュを更新するため、事前 `status` または `--dry-run` を推奨）。
- **プライバシー保護**: `.ai-rules.json` にローカル絶対パスは保存せず、`propose` / `collect` もプロジェクト名・パスを一切記録しない匿名フォーマット（本文ハッシュ `[id:...]` で重複排除）を使用します。`tools/projects.local.json` と `tools/status.local.html` は `.gitignore` 済みです。
