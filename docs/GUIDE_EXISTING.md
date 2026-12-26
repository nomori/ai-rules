# 既存プロジェクトへの段階導入ガイド

すでに動いているルール未導入のプロジェクトへ `ai-rules` を途中導入する際の手順と注意点です。
最終ゴールは **「全体層（`CORE_RULES.md` / `DOMAIN_*.md`：直接編集せず自動 `upgrade` 対象）」** と **「固有層（`AGENTS.md` / `SPEC.md` / `LESSONS.md`：案件固有の仕様・例外・教訓）」** の 2 層分離ですが、初日から既存コードへ一括適用せず段階的に進めます。

---

## 導入時の原則・注意点

- **同名ファイル（ルート・サブディレクトリ）を無断上書き・二重管理しない**
  - `ai-rules init` はルートおよびサブディレクトリ（`.git` / `node_modules` / `.venv` 等は除外）を事前スキャンし、同名ファイル（大文字小文字違い含む）を 1 件でも検知したら**何も書き込まず停止**します。
  - 確認のうえで進める場合のみ `--allow-existing-collisions`（比較用出力が必要なら `--write-incoming` 併用）を指定します。既存のルートファイルは絶対に上書きされません。
- **既存コードへの遡及適用を禁止（差分適用）**
  - 導入直後に全面リファクタせず、これから新規作成・変更する範囲だけへ規約を適用します。
- **既存技術スタックとの衝突は「例外」で吸収する**
  - 例: 既存の Chrome 拡張が React / Webpack 採用済みなら無理に載せ替えず、`AGENTS.md` / `SPEC.md` に例外を 1〜2 行明記します。
- **テストゼロから一気に網羅しない**
  - 次に触る箇所の周辺だけ特性テストを 1〜3 本追加して安全網を少しずつ広げます（未構築ならビルド確認＋手動確認 3 行から開始）。
- **ドキュメントは現行コードから逆生成する**
  - `SPEC.md` を白紙から手書きせず、まず AI に現行コードを読ませてドラフトを作らせます。
- **`.gitignore` と既存追跡ファイルを点検する**
  - `.env`・出力データ・キャッシュ等が Git 追跡済みになっていないか導入時に一度確認します。

---

## 導入手順（2 パターン）

### パターン A：対話で安全に設計してから導入する（推奨）

`ai-rules setup --install-skill` 実行済みなら、対象プロジェクトで `ai-rules-interactive` スキル（または `ai-rules ai-mode .`）を使うと、**一切ファイルを書き換えずに**スタック判定・衝突検知・`.gitignore` 点検・ドラフト作成まで対話で進められます。

```powershell
# 対象プロジェクト直下で読み取り専用診断を実行（JSON / --format markdown）
ai-rules ai-mode .
ai-rules ai-mode . --format markdown
```

### パターン B：CLI で段階導入する

1. **衝突チェック（`--dry-run`）＆配置**
   ```powershell
   # まずは --dry-run で衝突（ルート・別ディレクトリ同名ファイル）と予定操作を確認
   ai-rules init "C:\project\legacy-app" --domain python --existing --dry-run

   # 衝突がなければそのまま導入（未登録スタックなら --domain を省略）
   ai-rules init "C:\project\legacy-app" --domain python --existing

   # 同名ファイルがあり、既存を保護しつつ *.incoming 出力で安全マージする場合
   ai-rules init "C:\project\legacy-app" --domain python --existing --allow-existing-collisions --write-incoming
   ```
   - 未管理の既存規約ファイルは後の `upgrade` でも自動上書きされないよう保護されます。
   - サブディレクトリの同名ファイルは `AGENTS.md` の例外メモと `.ai-rules.json` に記録され、`status` でも `[SUBDIR_SAME_NAME]` として継続表示されます。

2. **現状棚卸しプロンプトを投げる（まだコードは変えない）**
   - [PROMPTS.md §2](PROMPTS.md#2-既存プロジェクト導入時の現状棚卸しコード無改変) のプロンプトを AI に投げ、構成・例外・検証コマンド・`SPEC.md` ドラフトを合意します。

3. **次の変更から通常ループを回す**
   - 以降の機能追加・改修から `Pre-Implementation Regression Check` と `LESSONS.md` 還流を適用し、節目で代謝診断プロンプト（[PROMPTS.md §4](PROMPTS.md#4-振り返り代謝プロンプト子プロジェクト用)）を使います。
