<!-- project-owned: 本ファイルは案件固有のため sync_rules.py の upgrade で上書きされません -->
# AGENTS.md

このリポジトリで作業する AI エージェントは、作業開始前に以下の規約・ドキュメントを参照し、遵守してください。

## 必須参照ファイル
- `CORE_RULES.md` — 全般ルール（開発プロセス、テスト・回帰保護、Git運用）
- `DOMAIN_*.md` — 適用ドメイン固有の技術・テスト規約（※該当ファイル名に書き換え、不要なら削除）
- `SPEC.md` — 仕様・設計合意シートおよび検証コマンド
- `LESSONS.md` — 過去の教訓・盲点メモ（実装前点検で必ず確認）

## 基本ルール
- **適用優先順位**: 案件固有（`AGENTS.md` / `SPEC.md`） ＞ ドメイン規約 ＞ 全体共通（`CORE_RULES.md`）。共通規約ファイルは直接編集せず、案件固有の例外・上書きは本ファイルまたは `SPEC.md` に記載する。
- **新規作成・構造変更**: まず `SPEC.md` を埋める壁打ちから入り、ユーザーの合意前に実装へ進まない。
- **既存への機能追加・改修**: コードを書く前に `CORE_RULES.md` の `Testing & Regression Protection` と `SPEC.md` の `Pre-Implementation Regression Check`（Phase 1）に従い、点検結果だけ報告する。
- **自己改善（事象発生時のみ）**: 手戻り・盲点・軌道修正が起きた場合は `CORE_RULES.md` §8 に従い `LESSONS.md` へ1行追記して完了報告で共有する（案件固有ルール変更は `AGENTS.md` / `SPEC.md` への提案・承認必須。`CORE_RULES.md` / `DOMAIN_*.md` は直接編集せず `[汎用]` として記録し親 `ai-rules` 側で扱う）。
