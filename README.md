# ai-rules

Google Antigravity 等の AI コーディングエージェント向けに、個人開発・ローカルツールの共通規約とテンプレートを一元管理するリポジトリです。

![ai-rules エコシステム全体図](assets/ai-rules-overview.jpg)

## 全体アーキテクチャ詳細図

初めてこのプロジェクトを見る方向けに、親リポジトリ（ルール母艦）・双方向 CLI（`ai-rules`）・子プロジェクトの2層分離・開発＆学習の循環フローを1枚にまとめた詳細図です。

![ai-rules 全体アーキテクチャ詳細図](assets/ai-rules-architecture-detail.jpg)

## 仕組み：ルール適用の判定と AI への効かせ方

「ルールが正しく適用されているか」は、**ファイル管理（CLI側）** と **AI の読み込み（エージェント側）** の2層で成り立っています。

### 1. 管理ファイルの役割分担（CLI 側の適用判定）
| ファイル | 置き場所 | Git 管理 | 役割 |
| :--- | :--- | :--- | :--- |
| `.ai-rules.json` | 各子プロジェクト直下 | **可**（ローカルパス非保存） | **適用の実体（台帳）**。適用バージョン・プロファイル（`code` / `docs`）・ドメイン・各規約の SHA-256 ハッシュを保持 |
| `tools/projects.local.json` | 親リポジトリ内 | 不可（`.gitignore` 済） | **巡回用の住所録**。`--all` や `dashboard` で見に行く子プロジェクトのパス一覧のみ |
| `~/.ai-rules/config.json` | ユーザーホーム配下 | 不可（マシンローカル） | 子プロジェクト側から親リポジトリを参照するための親パス設定（`ai-rules setup` で保存） |

- **状態の判定方法**: `status` / `dashboard` / `upgrade` は、**「子の現在ファイル」「`.ai-rules.json` の記録ハッシュ」「親の最新ファイル」** の3点比較で `UP_TO_DATE` / `UPDATE_AVAILABLE` / `LOCALLY_MODIFIED` / `CONFLICT` / `MISSING` を判定します。
- `projects.local.json` に載っていても子側に `.ai-rules.json` が無ければ未適用（`NOT_MANAGED`）扱いになり、逆に住所録未登録でも子側に `.ai-rules.json` があれば子から `ai-rules pull` できます（後から `ai-rules register` で一括管理へ追加可能）。

### 2. AI エージェントへの効かせ方と確認方法
- **自動読み込みの入口**: Antigravity 等のエージェントはリポジトリルートの `AGENTS.md` を自動読み込みします。`AGENTS.md` には最重要4原則を直書きし、詳細は `CORE_RULES.md` / `DOMAIN_*.md` / `SPEC.md` / `LESSONS.md` を参照する設計です。
- **適用できているかの確認**:
  - **ファイル配置・バージョン**: `ai-rules dashboard --open` または `ai-rules status --all`
  - **AI が認識しているか**: 子プロジェクトのチャットで「このリポジトリで適用中の規約と基本ルールを3行で答えて」と聞くか、改修依頼時にコードを書かず Phase 1（事前点検報告）で止まるかで確認できます。

## ディレクトリ構成

| パス | 役割 | 新規案件への持ち込み |
| :--- | :--- | :--- |
| `CORE_RULES.md` | コード案件向け共通ルール（`--profile code` デフォルト：設計ゲート、バージョニング、必須ドキュメント、自走Git、テスト・コメント規約） | **必須**（`code` 案件） |
| `CORE_DOCS_RULES.md` | 非コード／Markdown 案件向け共通ルール（`--profile docs`：原則 MD・画像・データ構成、SSOT、整合性保護、事実/推測分離、バージョニング、自走Git、自己改善） | **必須**（`docs` 案件） |
| `domains/DOMAIN_CHROME_EXT.md` | Chrome拡張固有（Manifest V3、TypeScriptのみ・Reactなし、セレクタ定数化、Shadow DOM） | Chrome拡張時のみ |
| `domains/DOMAIN_PYTHON.md` | Python固有（標準ライブラリ優先、型ヒント、冪等性、`--dry-run`、`logging`） | Python/CLI/バッチ時のみ |
| `domains/DOMAIN_WEB_TS.md` | Web/PWA固有（TypeScript + React + Vite、状態管理ミニマル、API境界集約） | Webアプリ/PWA時のみ |
| `templates/AGENTS_TEMPLATE.md` | コード案件向けの薄い入口ファイル（規約・教訓の参照先を集約） | **推奨**（`AGENTS.md` にリネーム） |
| `templates/SPEC_TEMPLATE.md` | コード案件向けの仕様・設計合意シートの雛形 | **推奨**（`SPEC.md` にリネーム） |
| `templates/LESSONS_TEMPLATE.md` | コード案件向けの教訓シートの雛形（過去の失敗・盲点を1行記録） | **推奨**（`LESSONS.md` にリネーム） |
| `templates/GITIGNORE_TEMPLATE` | 共通 `.gitignore` の汎用雛形（`.env` / `*.incoming` / `*.bak` / ローカル出力・Python・Node・OS生成物） | **推奨**（未存在時に `.gitignore` へ自動配置） |
| `templates/docs/` | 非コード／Markdown 案件（`--profile docs`）向けの `AGENTS_TEMPLATE.md` / `SPEC_TEMPLATE.md` / `LESSONS_TEMPLATE.md` 一式 | **推奨**（`docs` 案件で自動展開） |
| `tools/sync_rules.py` | 導入（新規/既存）・取得（`pull`）・昇格提案（`propose` / `collect`）・状態確認・一括管理を行う CLI 入口（Python 3.12+ 標準ライブラリのみ） | 本リポジトリ側で実行（`pip install -e .` で `ai-rules` 化可） |
| `tools/sync_rules_lib/` | `sync_rules.py` の責務別内部モジュール（`models` / `logic` / `fs` / `source` / `init_cmd` / `upgrade_cmd` / `promote_cmd` / `ai_mode` / `html_report` / `html_template` / `cli_parser` / `cli`） | 本リポジトリ側で管理 |
| `skills/ai-rules-interactive/` | 既存プロジェクトへの初回導入・新ルール反映を**読み取り専用・対話形式**で進める Antigravity スキル | 本リポジトリ側で管理（`ai-rules setup --install-skill` で配置可） |
| `pyproject.toml` | 外部依存ゼロのパッケージ定義（`pip install -e .` でどこからでも `ai-rules` コマンドを利用可能） | 本リポジトリ側で管理 |
| `PROMOTION_INBOX.md` | 子プロジェクトから上がってきた `[汎用]` 教訓の匿名・重複排除済み昇格審査キュー | 本リポジトリ側で管理 |
| `tests/test_sync_rules.py` | `tools/sync_rules.py` の自動回帰テスト（一時ディレクトリ使用・実環境非汚染） | 本リポジトリ側で実行 |
| `VERSION` / `CHANGELOG.md` | `ai-rules` 本体のバージョン定義と変更履歴 | 本リポジトリ側で管理 |
| `assets/ai-rules-overview.jpg` / `ai-rules-architecture-detail.jpg` | エコシステム概要図および初見向け全体アーキテクチャ詳細図 | 本リポジトリ側で管理 |

## 新規プロジェクト立ち上げ手順

1. **導入ツールで必要ファイルを配置する（推奨）**
   - 新規プロジェクト（例: Chrome拡張）:
     ```powershell
     python tools/sync_rules.py init "C:\project\my-ext" --domain chrome --dry-run
     python tools/sync_rules.py init "C:\project\my-ext" --domain chrome
     ```
   - 複数ドメインや Issue 運用ありの場合:
     ```powershell
     python tools/sync_rules.py init "C:\project\my-tool" --domain chrome --domain python --issue-mode enabled
     ```
   - 既存 3 ドメイン以外の実装案件（例: Go / Rust / Node CLI / GAS / C# / Flutter 等）の場合:
     ```powershell
     ai-rules init "C:\project\my-go-tool" --dry-run
     ai-rules init "C:\project\my-go-tool"
     ```
     - `--domain` を省略（または `--domain none`）すると `CORE_RULES.md` のみを同期対象として配置します。そのスタック固有の技術制約・検証コマンドは案件固有層（`AGENTS.md` / `SPEC.md`）へ記載し、同じスタックの案件が 3 件以上になったら親リポジトリの `domains/` へ昇格を検討します（3の法則）。
   - 実装コード案件だが、技術スタック／ドメインを AI との対話で決めたい場合（未確定スタート）:
     ```powershell
     # 1) まずは CORE_RULES.md のみ（--domain なし）で立ち上げて壁打ち開始
     ai-rules init "C:\project\my-idea" --dry-run
     ai-rules init "C:\project\my-idea"

     # 2) 壁打ちで既存ドメイン（例: python）に決まったら実装前に後付け（既存固有ファイルは無改変・追記ヒント表示）
     ai-rules init "C:\project\my-idea" --domain python --dry-run
     ai-rules init "C:\project\my-idea" --domain python
     ```
     - 後付け時は `DOMAIN_*.md` のコピーと `.ai-rules.json` 更新が行われ、`AGENTS.md` / `SPEC.md` に参照が未記載の場合は追記ヒントが表示されます（`AGENTS.md` / `SPEC.md` は上書きされないため、指示どおり追記して実装へ進みます）。既存ドメイン外のスタックに決まった場合は後付け不要で、`AGENTS.md` / `SPEC.md` に合意した技術制約を記載して進めます。
   - 非コード／Markdown 案件（プロジェクト横断管理・横断設計・調査/ナレッジ蓄積、画像・データファイル併用）の場合:
     ```powershell
     ai-rules init "C:\project\my-project-hub" --profile docs --dry-run
     ai-rules init "C:\project\my-project-hub" --profile docs
     ```
     - `--profile docs` を指定すると、`CORE_DOCS_RULES.md` と `templates/docs/`（`AGENTS.md` / `SPEC.md` / `LESSONS.md`）が配置され、`.ai-rules.json` に `"profile": "docs"` が記録されます（`status` / `upgrade` / `pull` / `propose` / `dashboard` でコード案件と一緒に一元管理できます）。
   - 手動コピーする場合（PowerShell 例／bash 環境では `cp` で同様に配置）:
     ```powershell
     Copy-Item "C:\path\to\ai-rules\CORE_RULES.md" .\
     Copy-Item "C:\path\to\ai-rules\domains\DOMAIN_CHROME_EXT.md" .\
     Copy-Item "C:\path\to\ai-rules\templates\AGENTS_TEMPLATE.md" .\AGENTS.md
     Copy-Item "C:\path\to\ai-rules\templates\SPEC_TEMPLATE.md" .\SPEC.md
     Copy-Item "C:\path\to\ai-rules\templates\LESSONS_TEMPLATE.md" .\LESSONS.md
     Copy-Item "C:\path\to\ai-rules\templates\GITIGNORE_TEMPLATE" .\.gitignore
     ```
     - 手動コピーした案件を後から `sync_rules.py` 管理下へ取り込む場合は、`python tools/sync_rules.py init "<案件パス>" --domain chrome --allow-existing-collisions` を実行すると、未改変の共通規約を管理対象として登録できます（固有ファイルは上書きされません）。
   - `sync_rules.py init` は `AGENTS.md` の `DOMAIN_*.md` 行の自動置換、`.gitignore` の初期配置（未存在時のみ `templates/GITIGNORE_TEMPLATE` をコピー／既存時は上書きせず不足推奨項目だけ警告）、管理メタ `.ai-rules.json` の生成とローカル登録（`tools/projects.local.json`・`.gitignore` 済み）まで行います。
   - 複合構成（例: Chrome拡張＋Pythonブリッジ）の場合は、連携プロトコルを `SPEC.md` に記載します。

2. **`.gitignore` と初期設定を確認する**
   - `init` で `.gitignore` が自動生成されます（既に `.gitignore` がある場合は上書きせず、`.env` / `*.incoming` / `*.bak` 等の不足があれば警告表示します）。案件固有の出力データ（CSV 等）があれば必要に応じて追記してください。
   - `SPEC.md` で「GitHub Issue 運用（なし / あり）」を選択しておきます。

3. **Antigravity への初回プロンプトを投げる**
   - コード案件（`--profile code`・ドメイン確定済み）:
     ```text
     CORE_RULES.md と DOMAIN_CHROME_EXT.md を前提規約として遵守してください。
     まずは実装に入らず、SPEC.md を一緒に埋めるための壁打ちをしたいです。

     作りたいもの：
     （ここにアイデアを3行程度で記載）

     足りない前提、エッジケース、もっとシンプルな代替案があれば逆質問してください。
     ```
   - コード案件（`--profile code`・ドメイン未確定／対話で技術スタックを決めたい、または既存 3 ドメイン以外）:
     ```text
     CORE_RULES.md を前提規約として遵守してください（ドメイン規約は未確定／対象外スタックです）。
     まずは実装に入らず、SPEC.md を一緒に埋めるための壁打ちをしたいです。

     作りたいもの：
     （ここにアイデアや解決したい課題を3行程度で記載）

     実現形態・技術スタックの候補（Chrome拡張 / Python / Webアプリ / その他スタック）も含めて、
     トレードオフ・足りない前提・エッジケース・もっとシンプルな代替案を逆質問・提案してください。
     方針が決まったら、既存ドメインを後付けするか、案件固有の技術制約として SPEC.md / AGENTS.md に書くかもあわせて確認したいです。
     ```
   - 非コード／Markdown 案件（`--profile docs`）:
     ```text
     CORE_DOCS_RULES.md を前提規約として遵守してください。
     まずは新規ドキュメント作成に入らず、SPEC.md（役割・ディレクトリ構成・正本ルール・非ゴール）を一緒に埋めるための壁打ちをしたいです。

     このリポジトリで管理・設計したいもの：
     （ここに目的や管理対象を3行程度で記載）

     足りない前提、正本（SSOT）の切り方、もっとシンプルな構成案があれば逆質問してください。
     ```

## 既存プロジェクト（ルール未導入）への適用手順・注意点

すでに動いているルール未導入のプロジェクトへ本規約を途中導入する場合、**最終的には「全体層（`CORE_RULES.md` / `DOMAIN_*.md`：直接編集せず自動 `upgrade` 対象）」と「固有層（`AGENTS.md` / `SPEC.md` / `LESSONS.md`：案件固有の仕様・例外・教訓を集約）」の2層分離をゴール**にします。
ただし初日から全コードへ一括適用しようとすると破綻しやすいため、以下の注意点と段階導入を守ってください。

### 適用時の注意点
- **同一ファイル・別ディレクトリの同名ファイルに細心の注意を払う**:
  - ルート直下にすでに `CORE_RULES.md` / `AGENTS.md` / `SPEC.md` / `LESSONS.md` 等がある場合、絶対に無断上書きしない。
  - 別ディレクトリ配下（例: `docs/SPEC.md`、`packages/web/AGENTS.md`、`notes/LESSONS.md`、大文字小文字違い含む）に同名ファイルがある場合も、そのままルートへ同名ファイルを置くと **二重管理や AI エージェントの誤読・競合** を招くため、必ず事前に棚卸しして統合方針を決める。
  - `sync_rules.py init` は初回適用時にルートおよび全サブディレクトリ（`.git` / `node_modules` / `.venv` 等は除外）を自動スキャンし、**同名ファイルを1件でも検知したら何も書き込まず停止**します。確認のうえ進める場合のみ `--allow-existing-collisions`（安全マージ用に `--write-incoming` 併用可）を指定してください。
- **既存コードへの遡及適用を禁止（差分適用）**: 導入直後に既存コードを規約に合わせて全面リファクタしない。**これから新規作成・変更する範囲だけ**に適用し、既存部分の整理は別ターンの代謝タスクに回す。
- **既存技術スタックとの衝突は「例外」で吸収する**: たとえば既存の Chrome 拡張が React / Webpack を採用済みなど `DOMAIN_*.md` の制約と合わない場合、無理に載せ替えず `AGENTS.md` または `SPEC.md` に例外を1〜2行明記する（例: `既存UIはReact維持、新規ロジックのみ規約適用`）。
- **テストゼロから一気に網羅しない**: 既存コード全体のテスト整備を先にやろうとせず、**次に触る箇所の周辺だけ特性テストを1〜3本追加**して安全網を少しずつ広げる（テスト環境自体が未構築なら、最初はビルド確認＋手動確認3行から始める）。
- **ドキュメントは現行コードから逆生成する**: `SPEC.md` を白紙から手書きせず、まず AI に現行コードを読ませて「構成・検証コマンド・壊れポイント」の叩き台を作らせ、誤認だけ人間が直す。
- **`.gitignore` と既存追跡ファイルを最初に点検する**: ルール未導入の期間に `.env`・出力データ・キャッシュ等が Git 追跡済みになっていないか導入時に一度確認する。

### 段階導入ステップ
1. **既存プロジェクト向けフラグ付きで衝突チェック＆配置する**:
   ```powershell
   # まずは --dry-run で衝突（ルート・別ディレクトリ同名ファイル）と予定操作を確認
   python tools/sync_rules.py init "C:\project\legacy-app" --domain python --existing --dry-run

   # 衝突がなければそのまま導入
   python tools/sync_rules.py init "C:\project\legacy-app" --domain python --existing

   # 同名ファイルが既存にあり、確認のうえで既存を保護しつつ並置（*.incoming 出力）して導入する場合
   python tools/sync_rules.py init "C:\project\legacy-app" --domain python --existing --allow-existing-collisions --write-incoming
   ```
   - 既存のルートファイルは `--allow-existing-collisions` でも**一切上書きせず**、未管理の既存規約ファイルは後の `upgrade` でも自動上書きされないよう保護します。
   - 別ディレクトリの同名ファイルが見つかった場合は `AGENTS.md` の例外メモと `.ai-rules.json` に記録され、`status` でも `[SUBDIR_SAME_NAME]` として継続表示されます。
2. **現状棚卸しプロンプトを投げる（まだコードは変えない）**:
   ```text
   この既存プロジェクトへ CORE_RULES.md を段階導入したいです。
   既存コードの変更やリファクタは行わず、まずは現行コードを読み取って以下を報告してください。
   1) 現在のファイル構成・利用スタックと、DOMAIN_*.md との差異（例外として明記すべき点）
   2) 現在使える検証コマンド（ビルド・型チェック・Lint・テスト）の有無
   3) .gitignore の漏れや、機密情報・ローカル出力データの混入リスク
   4) 現行仕様をベースにした SPEC.md のドラフト案
   5) 既存の独自ルール・ドキュメント（別ディレクトリ同名ファイル含む）を「全体層（ai-rules そのまま）」と「固有層（AGENTS.md / SPEC.md / LESSONS.md へ集約）」へ段階分離する移行案
   ```
3. **次の変更から通常ループを回す**: 以降の機能追加・修正から `Pre-Implementation Regression Check` と `LESSONS.md` 還流を適用し、節目で「振り返り・代謝プロンプト」を使って少しずつ構造を整える。

## 機能追加・改修時（または既存ドキュメント改訂時）のプロンプト

チャットで機能追加・改訂を依頼するとき、毎回長文を貼る代わりに以下の1行を添えるだけで規約・`SPEC.md`・`LESSONS.md` の3ファイルが連動しやすくなります。

- コード案件（`--profile code`）:
  ```text
  CORE_RULES.md の Testing & Regression Protection と SPEC.md の Pre-Implementation Regression Check（Phase 1）に従い、まずはコードを書かずに点検結果だけ報告してください。
  ```
- 非コード／Markdown 案件（`--profile docs`）:
  ```text
  CORE_DOCS_RULES.md の Consistency & Integrity Protection と SPEC.md の Pre-Edit Consistency Check（Phase 1）に従い、まずはファイルを編集せずに点検結果だけ報告してください。
  ```

## 振り返り・代謝プロンプト（子プロジェクト用：構造整理 ＆ 教訓棚卸し）

機能追加の節目や `LESSONS.md` が 15〜20 行を超えたとき（**機能追加とは別ターン**）に子プロジェクトで以下を投げると、コード構造の歪み・案件固有ルール・教訓の棚卸しと、`ai-rules` へ送る `[汎用]` 候補の抽出を一括診断できます（※共通規約 `CORE_RULES.md` / `DOMAIN_*.md` 自体の改変や剪定は、下の「親リポジトリでの自己改善・昇格審査プロンプト」で行います）。

```text
CORE_RULES.md §8-1（プロジェクトの自己改善）に従い、このプロジェクトの代謝診断と棚卸しを行ってください。
1) 構造の代謝候補（肥大ファイル・3回以上の重複・未使用コード・ドキュメント乖離）
2) テスト・型・Linter で機械化して LESSONS.md から削除できる項目
3) 案件固有ルール（AGENTS.md / SPEC.md）へ昇格すべき反復項目と、不要になって削れる固有例外・古い教訓
4) 親リポジトリ（ai-rules）へ ai-rules propose で匿名送信すべき [汎用] 候補（※CORE_RULES.md / DOMAIN_*.md は直接編集しない）
に分けて、まだファイルは編集せず優先度付きで提案だけ報告してください。
```

## 適用済みプロジェクトの状態確認・バージョンアップ・双方向還流（`ai-rules` / `sync_rules.py`）

親リポジトリからの一括配信（親→子）だけでなく、**子プロジェクト側からの最新規約取得（`pull`）**および**子→親への `[汎用]` 教訓の昇格提案（`propose` / `collect`）**の両方向に対応しています。

### 事前セットアップ（初回1回・どこからでも `ai-rules` を叩く）
```powershell
# 親リポジトリ直下で実行（外部依存ゼロ）
pip install -e .

# 親リポジトリのパスを ~/.ai-rules/config.json へ保存（Git管理外・マシンローカル）
ai-rules setup

# Antigravity の対話スキル（ai-rules-interactive）もグローバル配置する場合（任意）
ai-rules setup --install-skill

# ※将来の GitHub 連携用リモートURLを控えておく場合:
# ai-rules setup --remote-url "https://github.com/<user>/ai-rules"
```
- 親リポジトリの解決優先順位: `--source` 引数 ＞ 環境変数 `AI_RULES_HOME` ＞ `~/.ai-rules/config.json` ＞ スクリプト位置の自動検出。
- `pip install -e .` を使わず `python tools/sync_rules.py ...` のまま実行することも可能です。

### インタラクティブ適用（`ai-mode`：読み取り専用診断＋AI 対話）
既存プロジェクトへの**初回段階導入（`adopt`）**と、導入済みプロジェクトへの**新ルール・テンプレート・コンフリクト反映（`update`）**の両方を、ファイルを一切書き換えずに AI と対話しながら設計できます。

```powershell
# 対象プロジェクトで読み取り専用の構造化診断（JSON）を出力（adopt / update を自動判定）
ai-rules ai-mode .
ai-rules init . --existing --ai-mode
ai-rules pull --ai-mode

# Antigravity 以外の AI チャットへそのまま貼る場合は Markdown 形式で出力
ai-rules ai-mode . --format markdown
```
- **Antigravity での利用**: `ai-rules setup --install-skill` 実行後は、ルール未導入の既存プロジェクトを開いた状態でも「`ai-rules` を対話で導入したい」「新ルールを `ai-mode` で確認したい」と伝えるだけで `ai-rules-interactive` スキルが起動し、**ファイルの無断編集を一切行わず**に診断→対話合意→ドラフト＆手動実行コマンド提示まで完了します。

### 子プロジェクト側からのコマンド（子 ⇄ 親）
```powershell
# 子プロジェクトのルートで親の最新規約を安全に取得（--dry-run --diff で事前確認）
ai-rules pull --dry-run --diff
ai-rules pull

# 子の LESSONS.md から [汎用] 教訓を抽出し、親の PROMOTION_INBOX.md へ匿名で昇格提案
ai-rules propose --dry-run
ai-rules propose

# LESSONS.md を経由せず手動で匿名提案を1行送る場合
ai-rules propose --note "[汎用][運用] 変更内容 -> 起きた問題 -> 次回の確認観点"
```
- `propose` / `collect` は**プロジェクト名やローカルパスを一切記録しない匿名フォーマット**で `PROMOTION_INBOX.md` へ追記し、本文ハッシュ ID（`[id:...]`）で `Pending` / `Resolved` 双方と重複排除（完全冪等）します。
- 子プロジェクトの `LESSONS.md` は `project-owned` のため、提案・収集で自動書き換えしません。

### 親リポジトリ側のコマンド（一括管理・一括収集・昇格審査）
```powershell
# 登録済みプロジェクト一覧を確認
ai-rules list

# 全プロジェクトの適用バージョン・差分・ローカル改変有無・テンプレート更新通知を一括確認
ai-rules status --all

# 適用済みプロジェクトをスタンドアロン HTML ダッシュボードで確認（ブラウザ起動付き）
ai-rules dashboard --open
# または status から同時出力（出力先は .gitignore 済みの tools/status.local.html）
ai-rules status --all --html --open

# 全登録済み子プロジェクトの LESSONS.md から [汎用] 教訓を一括収集して PROMOTION_INBOX.md へ集約
ai-rules collect --all --dry-run
ai-rules collect --all

# 事前確認（--dry-run --diff）してから一括バージョンアップ
ai-rules upgrade --all --dry-run --diff
ai-rules upgrade --all

# 単一プロジェクト指定・ローカル改変があるファイルは .incoming として書き出して安全マージ
ai-rules upgrade "C:\project\my-tool" --write-incoming --diff

# ローカル改変を .bak バックアップ付きで最新規約へ強制上書き（固有ファイルは対象外）
ai-rules upgrade "C:\project\my-tool" --force

# 既存管理済み案件の登録 / 移動・削除した案件の登録解除
ai-rules register "C:\project\moved-tool"
ai-rules unregister "C:\project\old-tool"
```

### 親リポジトリでの自己改善・昇格審査プロンプト（`ai-rules` 本体用）
子から `PROMOTION_INBOX.md` へ提案が集まったときや、共通規約そのものを見直したいときに親リポジトリで AI に以下を投げます。承認後に `VERSION` / `CHANGELOG.md` を更新して `ai-rules upgrade --all`（または子側 `ai-rules pull`）で全案件へ還流します。

```text
CORE_RULES.md §8-2（親規約 ai-rules の自己改善）に従い、PROMOTION_INBOX.md の「未審査（Pending）」項目と現行共通規約を審査してください。
まだ規約ファイルは編集せず、以下を報告してください。
1) 各提案の汎用性（CORE_RULES.md / DOMAIN_*.md / templates/ のどこへ統合するか、あるいは却下するか）
2) 機密情報や案件固有語彙の混入有無と、一般化した文案
3) 既存共通規約の引き算（形骸化・過剰・重複しており、今回あわせて削れる／統合できるルール）
承認後に親リポジトリの規約へ反映し、処理した項目を PROMOTION_INBOX.md の「処理済み（Resolved）」へ移動してください。
```

### 安全仕様（2層分離とバージョン管理）
- **適用優先順位**: **案件固有（`AGENTS.md` / `SPEC.md`） ＞ ドメイン規約（`DOMAIN_*.md`） ＞ 全体共通（`CORE_RULES.md` / `CORE_DOCS_RULES.md`）**。案件ごとの例外や公開範囲変更は共通ファイルを直接編集せず、`AGENTS.md` / `SPEC.md` に書いて上書きします。
- **バージョン一元管理**: 各 `.md` 本文にはバージョン番号を持たせず、`.ai-rules.json`（バージョン・プロファイル・各ファイルのハッシュ）で管理します。`.ai-rules.json` にマシン固有の絶対パスは保存しないため、そのまま Git 管理してもローカル環境パスは露出しません。
- **同期対象（`CORE_RULES.md` / `CORE_DOCS_RULES.md` / `DOMAIN_*.md`）**: `.ai-rules.json` のハッシュと照合し、案件側で未改変なら自動更新。ローカル改変がある場合は無断上書きせず停止します（`--write-incoming` で `.incoming` 出力、`--force` 時のみ `.bak` バックアップ付き上書き）。生成された `*.incoming` / `*.bak` はマージ・確認後に削除し、誤コミット防止のため `.gitignore` へも登録してください。
- **案件固有（`SPEC.md` / `LESSONS.md` / `AGENTS.md`）**: `--force` を含め**絶対上書きしません**。雛形側に更新がある場合のみ通知します（`upgrade` 本実行時に確認済みとして基準ハッシュを更新するため、見落とし防止に事前 `status` または `--dry-run` の実行を推奨）。
- **登録一覧の保護**: 一括管理用の `tools/projects.local.json` は `.gitignore` 済みのため、マシン固有パスは Git に入りません。

### ツール検証コマンド
```powershell
python -m unittest discover -s tests -v
```
