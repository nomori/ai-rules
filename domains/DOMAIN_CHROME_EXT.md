<!-- managed-by: ai-rules（本ファイルは直接編集しない。案件固有の例外は AGENTS.md / SPEC.md に記載） -->
# DOMAIN_CHROME_EXT.md（Chrome拡張 固有規約）

本ファイルは `CORE_RULES.md` を補完する、Chrome拡張機能（Manifest V3）専用のルールです。

## 1. 技術スタック・構成
- **マニフェスト**: **Manifest V3** 準拠。Service Worker は非永続（アイドル時に停止する）前提で設計し、状態は必ず `chrome.storage` に保存する。
- **言語**: **TypeScript**（`strict: true`）を原則とする。
  - **UIライブラリ（React等）は原則不使用**（素のDOM操作＋HTML/CSS、または必要最小限のテンプレート関数で組む）。
  - ビルドは軽量な **Vite**（または `esbuild` / `tsc`）を使用し、Webpack等の重い構成は避ける。
- **型定義のルール**:
  - `any` の使用は原則禁止。外部レスポンスや `chrome.storage` の取得値は `unknown` で受け、型ガードや最小限のチェックで安全に扱う。
  - Chrome APIの型は `@types/chrome` を使用する。
  - Service Worker / Content Script / Popup 間のメッセージ型は1箇所（例: `src/types/messages.ts`）に集約する。

## 2. DOM操作・UI注入ルール
- **セレクタ定数化**: 対象サイトのDOM変更に備え、CSSセレクタやXPathは1箇所（例: `src/selectors.ts`）に定数として集約し、ロジック内に直書きしない。
- **イベント発火**: フォームの値をプログラムから書き換える際は、React等のフレームワーク側に検知させるため、必要に応じて `input` / `change` イベントを発火させる（ネイティブセッター経由の更新も検討）。
- **CSS干渉防止**: 対象ページ内にUIを注入する場合は、**Shadow DOM** を使用してスタイルを隔離する。
- **防御的処理**: 対象DOMが見つからない場合でもサイレントにクラッシュせず、プレフィックス付き（例: `[ToolName]`）で `console.warn` を出力して安全に抜ける。

## 3. 権限・セキュリティ境界
- **最小権限の原則**: `permissions` および `host_permissions` は必要な最小限（対象ドメインのみ）に絞り、`<all_urls>` は明示的な理由と合意がない限り使用しない。
- **外部通信の制限**: 原則として外部サーバーへのデータ送信は行わない。行う場合は送信先と送信内容を `ARCHITECTURE.md`（または `README.md`）に明記する。

## 4. テスト・回帰保護
- **純粋ロジックの分離検証**: テストは `chrome.*` API 全体を過剰にモックせず、純粋なロジック（抽出・変換・判定）を分離して単体テストで固定する。
- **DOM・メッセージ互換性**: 依存する DOM セレクタやメッセージング（`sendMessage` / `onMessage`）のペイロード形式は、fixture HTML と型定義・契約テストで変更前後の互換性を検証する。