# ai-rules

Google Antigravity 等の AI コーディングエージェント向けに、個人開発・ローカルツールの共通規約とテンプレートを一元管理・双方向同期するリポジトリです。

![ai-rules エコシステム全体図](assets/ai-rules-overview.jpg)

## クイックスタート（初回 1 回のみ）

```powershell
# 親リポジトリ直下で実行（Python 3.12+・外部依存ゼロ）
pip install -e .
ai-rules setup --install-skill
```
※ `pip install -e .` 未実行時は `ai-rules` を `python tools/sync_rules.py` に読み替えてください。

## プロジェクトへの導入（ケース別早見表）

まず `--dry-run` で確認し、問題なければ `--dry-run` を外して実行します（`.gitignore` も未存在なら自動生成されます）。

| ケース | 最初に実行するコマンド | 補足 |
| :--- | :--- | :--- |
| **新規・コード（ドメイン確定）** | `ai-rules init <dir> --domain chrome` | `chrome` / `python` / `web`（複数指定可、`--issue-mode enabled` 可） |
| **新規・コード（未確定 / その他言語）** | `ai-rules init <dir>` | `CORE_RULES.md` のみ配置。対話後に既存ドメインへ決まったら `ai-rules init <dir> --domain <...>` で後付け。未登録言語は `AGENTS.md` / `SPEC.md` に固有制約を記載 |
| **新規・非コード／Markdown 案件** | `ai-rules init <dir> --profile docs` | `CORE_DOCS_RULES.md`＋`templates/docs/` を配置（横断管理・調査・ナレッジ向け） |
| **既存プロジェクトへの途中導入** | `ai-rules ai-mode .`（対象ディレクトリで） | 読み取り専用で診断し、Antigravity の `ai-rules-interactive` スキルで対話設計。CLI 直接導入は `--existing` を付与（詳細: [既存導入ガイド](docs/GUIDE_EXISTING.md)） |

導入後は AI チャットで壁打ちから開始します（コピペ用プロンプトは [docs/PROMPTS.md](docs/PROMPTS.md)）。

## 日常よく使うコマンド

```powershell
# 全管理案件のバージョン・差分・未昇格教訓をブラウザで一覧確認
ai-rules dashboard --open

# 子プロジェクト側：親の最新規約を安全に取得 / [汎用] 教訓を匿名で昇格提案
ai-rules pull --dry-run --diff
ai-rules pull
ai-rules propose

# 親リポジトリ側：全案件の [汎用] 教訓を一括収集 / 審査後に全案件へ一括配信
ai-rules collect --all
ai-rules upgrade --all --dry-run --diff
ai-rules upgrade --all
```

## 2 層分離の基本ルール

- **適用優先順位**: 案件固有（`AGENTS.md` / `SPEC.md`） ＞ ドメイン規約（`DOMAIN_*.md`・任意） ＞ 全体共通（`CORE_RULES.md` / `CORE_DOCS_RULES.md`）
- **同期対象（自動 `upgrade` 可）**: `CORE_RULES.md` / `CORE_DOCS_RULES.md` / `DOMAIN_*.md` は子側で直接編集せず、例外は固有層に書きます（ローカル改変時は無断上書きせず停止）。
- **案件固有（絶対上書き禁止）**: `AGENTS.md` / `SPEC.md` / `LESSONS.md` / `.gitignore` は `--force` でも上書きされません。AI はリポジトリルートの `AGENTS.md` を入口として規約を読み込みます。

## 詳細ドキュメント

- **[プロンプト集（`docs/PROMPTS.md`）](docs/PROMPTS.md)** — 新規壁打ち（ドメイン確定 / 未確定 / docs）・既存棚卸し・改修前点検・子代謝診断・親昇格審査
- **[既存プロジェクト段階導入ガイド（`docs/GUIDE_EXISTING.md`）](docs/GUIDE_EXISTING.md)** — 途中導入の注意点・同名衝突保護・対話導入（`ai-mode`）手順
- **[リファレンス（`docs/REFERENCE.md`）](docs/REFERENCE.md)** — 全体アーキテクチャ詳細図・仕組み（`.ai-rules.json` 等 3 点比較）・ディレクトリ構成・全 CLI オプション・手動コピー・安全仕様

## テスト実行

```powershell
python -m unittest discover -s tests -v
```
