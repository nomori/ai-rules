# ai-rules

Google Antigravity 等の AI コーディングエージェント向けに、個人開発・ローカルツールの共通規約とテンプレートを一元管理するリポジトリです。

## ディレクトリ構成

| パス | 役割 | 新規案件への持ち込み |
| :--- | :--- | :--- |
| `CORE_RULES.md` | 全案件共通ルール（設計ゲート、バージョニング、必須ドキュメント、自走Git、テスト・コメント規約） | **必須** |
| `domains/DOMAIN_CHROME_EXT.md` | Chrome拡張固有（Manifest V3、TypeScriptのみ・Reactなし、セレクタ定数化、Shadow DOM） | Chrome拡張時のみ |
| `domains/DOMAIN_PYTHON.md` | Python固有（標準ライブラリ優先、型ヒント、冪等性、`--dry-run`、`logging`） | Python/CLI/バッチ時のみ |
| `domains/DOMAIN_WEB_TS.md` | Web/PWA固有（TypeScript + React + Vite、状態管理ミニマル、API境界集約） | Webアプリ/PWA時のみ |
| `templates/SPEC_TEMPLATE.md` | 実装前に壁打ちして埋める仕様・設計合意シートの雛形 | **推奨**（`SPEC.md` にリネーム） |
| `templates/LESSONS_TEMPLATE.md` | 過去の失敗・盲点を1行で記録し、実装前点検に還流する教訓シートの雛形 | **推奨**（`LESSONS.md` にリネーム） |

## 新規プロジェクト立ち上げ手順

1. **必要なファイルだけを新規リポジトリのルートにコピーする**
   - 例（Chrome拡張の場合）:
     ```bash
     cp /path/to/ai-rules/CORE_RULES.md ./
     cp /path/to/ai-rules/domains/DOMAIN_CHROME_EXT.md ./
     cp /path/to/ai-rules/templates/SPEC_TEMPLATE.md ./SPEC.md
     cp /path/to/ai-rules/templates/LESSONS_TEMPLATE.md ./LESSONS.md
     ```
   - 複合構成（例: Chrome拡張＋Pythonブリッジ）の場合は、メイン層の `DOMAIN_*.md` を配置し、連携プロトコルは `SPEC.md` に記載します。

2. **Antigravity への初回プロンプトを投げる**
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
