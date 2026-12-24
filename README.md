# ai-rules

Google Antigravity 等の AI コーディングエージェント向けに、個人開発・ローカルツールの共通規約とテンプレートを一元管理するリポジトリです。

## ディレクトリ構成

| パス | 役割 | 新規案件への持ち込み |
| :--- | :--- | :--- |
| `CORE_RULES.md` | 全案件共通ルール（設計ゲート、バージョニング、必須ドキュメント、自走Git、テスト・コメント規約） | **必須** |
| `domains/DOMAIN_CHROME_EXT.md` | Chrome拡張固有（Manifest V3、TypeScriptのみ・Reactなし、セレクタ定数化、Shadow DOM） | Chrome拡張時のみ |
| `domains/DOMAIN_PYTHON.md` | Python固有（標準ライブラリ優先、型ヒント、冪等性、`--dry-run`、`logging`） | Python/CLI/バッチ時のみ |
| `domains/DOMAIN_WEB_TS.md` | Web/PWA固有（TypeScript + React + Vite、状態管理ミニマル、API境界集約） | Webアプリ/PWA時のみ |
| `templates/AGENTS_TEMPLATE.md` | AIエージェントが自動読み込みする薄い入口ファイル（規約・教訓の参照先を集約） | **推奨**（`AGENTS.md` にリネーム） |
| `templates/SPEC_TEMPLATE.md` | 実装前に壁打ちして埋める仕様・設計合意シートの雛形 | **推奨**（`SPEC.md` にリネーム） |
| `templates/LESSONS_TEMPLATE.md` | 過去の失敗・盲点を1行で記録し、実装前点検に還流する教訓シートの雛形 | **推奨**（`LESSONS.md` にリネーム） |

## 新規プロジェクト立ち上げ手順

1. **必要なファイルだけを新規リポジトリのルートにコピーする**
   - 例（Chrome拡張の場合）:
     ```bash
     cp /path/to/ai-rules/CORE_RULES.md ./
     cp /path/to/ai-rules/domains/DOMAIN_CHROME_EXT.md ./
     cp /path/to/ai-rules/templates/AGENTS_TEMPLATE.md ./AGENTS.md
     cp /path/to/ai-rules/templates/SPEC_TEMPLATE.md ./SPEC.md
     cp /path/to/ai-rules/templates/LESSONS_TEMPLATE.md ./LESSONS.md
     ```
   - `AGENTS.md` 内の `DOMAIN_*.md` は実際に配置したファイル名へ書き換えます（自動読み込み対応エージェントなら以降の貼り忘れを防げます）。
   - 複合構成（例: Chrome拡張＋Pythonブリッジ）の場合は、メイン層の `DOMAIN_*.md` を配置し、連携プロトコルは `SPEC.md` に記載します。

2. **`.gitignore` と初期設定を確認する**
   - `.env`、ローカル出力データ（CSV・SQLite・ログ等）、キャッシュ、依存ディレクトリ（`node_modules/` / `.venv/` 等）を最初に `.gitignore` へ登録します。
   - `SPEC.md` で「GitHub Issue 運用（なし / あり）」を選択しておきます。

3. **Antigravity への初回プロンプトを投げる**
   ```text
   CORE_RULES.md と DOMAIN_CHROME_EXT.md を前提規約として遵守してください。
   まずは実装に入らず、SPEC.md を一緒に埋めるための壁打ちをしたいです。

   作りたいもの：
   （ここにアイデアを3行程度で記載）

   足りない前提、エッジケース、もっとシンプルな代替案があれば逆質問してください。
   ```

## 機能追加・改修時のプロンプト

チャットで機能追加を依頼するとき、毎回長文を貼る代わりに以下の1行を添えるだけで `CORE_RULES.md`・`SPEC.md`・`LESSONS.md` の3ファイルが連動しやすくなります。

```text
CORE_RULES.md の Testing & Regression Protection と SPEC.md の Pre-Implementation Regression Check に従い、まずはコードを書かずに点検結果だけ報告してください。
```

## 振り返り・代謝プロンプト（構造整理 ＆ `ai-rules` 還流）

機能追加の節目や `LESSONS.md` が 15〜20 行を超えたとき（**機能追加とは別ターン**）に以下を投げると、コード構造の歪み・教訓の棚卸し・`ai-rules` 本体への昇格候補を一括診断できます。

```text
CORE_RULES.md の自己改善プロセスに従い、プロジェクト全体の代謝診断と棚卸しを行ってください。
1) 構造の代謝候補（肥大ファイル・3回以上の重複・未使用コード・ドキュメント乖離）
2) テストやツールで機械化できて LESSONS.md から削除できる項目
3) [汎用] 付きなど親リポジトリ（ai-rules）へ昇格すべき候補
4) 形骸化・過剰で削れる既存ルール
に分けて、まだファイルは編集せず優先度付きで提案だけ報告してください。
```
