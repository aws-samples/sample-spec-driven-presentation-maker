# Web UI — Spec-Driven Presentation Maker

> 📝 [English README](README.md)

Spec-Driven Presentation Maker の Layer 4 Web UI コンポーネント。
チャットベースの対話でプレゼンテーションの設計・生成・プレビューを行う React アプリケーション。

![デッキ画面。左にスライド、右にチャット（修正依頼とエージェントの返答）](../docs/assets/screenshots/webui-deck.png)

---

## 技術スタック

| カテゴリ | 技術 |
|---|---|
| フレームワーク | Next.js 16 (Turbopack) / React 19 / TypeScript 5 |
| スタイリング | Tailwind CSS v4 / shadcn/ui / Radix UI |
| 認証 | react-oidc-context (Cognito User Pool) |
| その他 | react-markdown, Lucide React, sonner |
| ビルド | Static export (`output: "export"`, `distDir: "build"`) |

---

## 前提条件

- Node.js 20+
- npm

---

## クイックスタート

```bash
cd web-ui
npm ci
npm run dev
```

[http://localhost:3000](http://localhost:3000) をブラウザで開く。

---

<a id="local-mode"></a>

## ローカルモード（Kiro ACP バックエンド）

**[Kiro](https://kiro.dev/) CLI** を [ACP](https://agentclientprotocol.com/)
（Agent Client Protocol）経由のバックエンドとして使い、フル機能の Web UI をローカルで実行します。
AWS へのデプロイは不要です。

### 導入と起動

インストーラーは Kiro CLI などの依存関係を導入し、Web UI をビルドして（「What to install」で
「Browser Web UI」を on のまま）、`sdpm` ランチャーとデスクトップショートカットを作成します。

```bash
curl -fsSL https://raw.githubusercontent.com/aws-samples/sample-spec-driven-presentation-maker/main/scripts/install/dist/install.sh | bash
sdpm webui
```

Windows 対応は CI でのみ検証済みです。

```powershell
irm https://raw.githubusercontent.com/aws-samples/sample-spec-driven-presentation-maker/main/scripts/install/dist/install.ps1 | iex
sdpm webui
```

MCP のみで入れた場合は `sdpm update --with-webui` で後から Web UI を追加できます。

### 開発者向けの手動起動

[Kiro CLI インストールガイド](https://kiro.dev/docs/cli/install/)に従って `kiro-cli` を
`PATH` に追加してから、次を実行します。

```bash
cd web-ui
npm ci
npm run dev:local
```

[http://localhost:3000](http://localhost:3000) をブラウザで開きます（3000 が使用中の場合は Next.js が自動で空きポートを選びます）。

### 動作の仕組み

`NEXT_PUBLIC_MODE=local` が設定されると、`src/app/api/` 以下の Next.js API Routes が有効になり、アクティブなチャットごとに `kiro-cli acp --agent-engine v3` を子プロセスとして起動し、セッションをそのエージェントのモード（デッキは `sdpm-orchestrator`）で始めます（kiro-cli 3.0 以降）。正規の Agent 定義は [`servers/local/.kiro/acp-agents/`](../servers/local/.kiro/acp-agents/) に、MCP ツールは [`servers/local/server_acp.py`](../servers/local/server_acp.py) に格納されています。新しいチャットを始めるたびに、これらから `servers/local/.kiro/agents/` を kiro-cli の両方のエンジンが読める形で生成し直し、変更がなければそのままにします。

kiro-cli の V2 エンジン（`kiro-cli acp --agent sdpm-orchestrator`）で動かすには、Settings → **エージェントエンジン** で V2 を選ぶか、`servers/local/.sdpm/acp-config.json` に `{"version": 2, "engine": "v2"}` と書きます。選択は次のメッセージから反映されます。

`~/.kiro/steering` の常に読み込まれるルールは、V2 と同じく V3 でも sdpm のエージェントの文脈に入ります。

### バックグラウンドでのスライド作成

Cloud と同じく、オーケストレーターは `compose_slides` でコンポーザーに作業を渡してターンを終えます。コンポーザーは Local サーバーが起動し、スライドを書いている間もチャットは使えます。Compose カードには各グループの進み具合が表示されます。方針が変わったらチャットで伝えてください。オーケストレーターが `message_composer` で作業中のコンポーザーに伝えます。すべてのグループが終わると、オーケストレーターがレポートを受け取り、デッキの完成を知らせます。Stop でコンポーザーは止まりますが、タブを閉じても止まりません。デッキは最後まで作られ、開き直すと結果が表示されます。composer はそれぞれ専用の kiro-cli で動き、同時に最大 4 つ。1 つあたり約 0.5 GB、プレビューを描画している間は最大約 0.7 GB です。V3 でも V2 でも動きます。

### モデルと思考の深さ

チャット入力欄の上のボタンに、そのチャットのモデル（V3 では思考の深さも）が表示され、押すとメニューで変更できます。変更はこのチャットの kiro セッションに反映されます。チャットが待機中ならすぐに、応答中なら次のメッセージからです。V3 ではモデルと、対応するモデルなら思考の深さを選べます。V2 で選べるのはモデルだけです。kiro-cli が選択をセッションに保存するため、デッキを開き直しても同じ設定で続きます。Settings → **モデル** は新しいチャットの既定値のままで、コンポーザーもチャットの選択に従います。一覧は最後にモデルを報告した kiro-cli セッションのもの（`servers/local/.sdpm/acp-models.json`）を使うため、このボタンも Settings も kiro-cli を起動しません。初回はエージェントが最初に応答した後に表示されます。

---

## 認証

### 認証設定

認証は `public/aws-exports.json` から読み込まれる。`public/aws-exports.example.json` をコピーして設定する。

```bash
cp public/aws-exports.example.json public/aws-exports.json
```

環境変数で個別に上書きも可能（優先度: 環境変数 > aws-exports.json）:

```bash
export NEXT_PUBLIC_COGNITO_REGION=ap-northeast-1
export NEXT_PUBLIC_COGNITO_USER_POOL_ID=ap-northeast-1_XXXXXXX
export NEXT_PUBLIC_COGNITO_CLIENT_ID=xxxxxxxxxxxxxxxxxxxxxxxxxx
export NEXT_PUBLIC_COGNITO_REDIRECT_URI=http://localhost:3000
```

### 認証の構造

認証は Next.js の Route Group `(authenticated)` で制御されている。

```
src/app/
├── layout.tsx                  # RootLayout（認証なし）
└── (authenticated)/
    ├── layout.tsx              # AuthProvider でラップ
    ├── page.tsx                # / → /decks にリダイレクト
    └── decks/page.tsx          # メインページ
```

- `RootLayout` (`src/app/layout.tsx`) には AuthProvider は含まれない
- `AuthProvider` は `src/app/(authenticated)/layout.tsx` にのみ配置
- `(authenticated)` 配下の全ページが自動的に認証必須になる

### ローカル開発での認証無効化

認証なしで UI を開発する場合は、`src/app/(authenticated)/layout.tsx` の AuthProvider ラッパーを外す。

変更前:

```tsx
import { AuthProvider } from "@/components/auth/AuthProvider"

export default function AuthenticatedLayout({ children }: { children: React.ReactNode }) {
  return <AuthProvider>{children}</AuthProvider>
}
```

変更後:

```tsx
export default function AuthenticatedLayout({ children }: { children: React.ReactNode }) {
  return <>{children}</>
}
```

> ⚠️ この変更はローカル開発専用。本番環境にデプロイしないこと。

---

## テスト

```bash
npm test          # ユニットテスト（Vitest + Testing Library）
npm run test:e2e  # E2E テスト（Playwright — 初回は npx playwright install chromium）
```

E2E テストはスタブ ACP エージェント（`e2e/stub-agent.mjs`）を使って Web UI を
ローカルモードで起動するため、AWS も `kiro-cli` も不要。デッキとエージェント設定は
`e2e/.tmp/` 配下にサンドボックス化され、実際の `~/Documents/SDPM-Presentations` や
`servers/local/.sdpm/` には触れない。

---

## プロジェクト構成

```
web-ui/
├── src/
│   ├── app/
│   │   ├── layout.tsx              # RootLayout（認証なし）
│   │   ├── globals.css
│   │   ├── tokens.css              # MCP Apps の view と共通の配色・文字（生成物: `make tokens`）
│   │   ├── theme-names.css         # 配色の色と角の丸みに Tailwind が付ける名前
│   │   └── (authenticated)/
│   │       ├── layout.tsx          # AuthProvider ラッパー
│   │       ├── page.tsx            # / → /decks リダイレクト
│   │       └── decks/page.tsx      # メインページ
│   ├── components/
│   │   ├── ui/                     # shadcn/ui コンポーネント
│   │   ├── auth/                   # AuthProvider, AutoSignin
│   │   ├── chat/                   # ChatPanel, ChatMessage, ToolCard 等
│   │   ├── deck/                   # DeckCard, DeckListView, useDeckSurfacePorts（面の口）等
│   │   └── AppShell.tsx            # ヘッダー付きレイアウトシェル
│   ├── deck-surface/               # デッキの面（DeckSurface: スライド、アウトライン、ブリーフ、アートディレクション、コメント）。ページとは口（ports.ts）だけで話す。
│   │                               #   外からは "@/deck-surface" を import する
│   ├── hooks/                      # useAuth, useDeckList, useWorkspace 等
│   ├── lib/                        # auth.ts（Cognito設定）, utils.ts
│   ├── services/                   # deckService, uploadService, agentCoreService
│   └── types/
├── public/
│   ├── aws-exports.example.json    # 認証設定テンプレート
│   ├── manifest.json               # PWA マニフェスト
│   └── sw.js                       # Service Worker
├── package.json
├── next.config.ts
├── tsconfig.json
├── components.json                 # shadcn/ui 設定
└── postcss.config.mjs
```

---

## 主要コンポーネント

### chat

チャットインターフェース。ユーザーとエージェントの対話、ファイルアップロード、ツール実行状況の表示を担当。

- `ChatPanel` — メインのチャット UI
- `ChatMessage` — メッセージの描画（Markdown 対応）
- `ToolCard` — エージェントのツール実行表示
- `FileDropZone` / `AttachmentPreview` — ファイルアップロード

### deck

デッキ一覧と、開いたデッキを面（`src/deck-surface/`）に渡す部分。

- `DeckCard` / `DeckListView` — デッキ一覧と検索
- `useDeckSurfacePorts` — 面の口（デッキの読み、保存、チャットへの送信、操作）を組み立てる
- `DeckSurface`（`src/deck-surface/`）— デッキの面: タブ（ブリーフ、アートディレクション、アウトライン、スライド）とその中身

### auth

Cognito OIDC 認証フロー。

- `AuthProvider` — OIDC 設定の非同期読み込みとプロバイダーラップ
- `AutoSignin` — 自動サインインとリダイレクト処理

---

## ドキュメント

| ドキュメント | 説明 |
|---|---|
| [はじめに](../docs/ja/getting-started.md) | 利用ガイド: インストール、AI エージェント、Web UI、HTML デッキ |
| [開発者ガイド](../docs/en/developer-guide.md) | checkout での開発と CDK デプロイ（英語） |
| [アーキテクチャ](../docs/en/architecture.md) | 4 層設計、データフロー、認証モデル（英語） |
| [デプロイガイド](../docs/en/deploy-cloudshell.md) | AWS デプロイの推奨手順（CloudShell・ローカル対応、英語） |

---

## ライセンス

[MIT-0](../LICENSE)
