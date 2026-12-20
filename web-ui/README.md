> 📝 [日本語版 README はこちら](README_ja.md)

# Web UI — Spec-Driven Presentation Maker

Layer 4 Web UI for [Spec-Driven Presentation Maker](../README.md).
A React-based chat interface for creating presentations through conversational AI — design your spec, then let the agent build the slides.

![The deck page: the slides on the left, the chat with a change request and the agent's reply on the right](../docs/assets/screenshots/webui-deck.png)

---

## Tech Stack

- **Next.js 16** with Turbopack (static export)
- **React 19** / TypeScript 5
- **Tailwind CSS v4** / shadcn/ui / Radix UI
- **react-oidc-context** — Cognito OIDC authentication
- **react-markdown** + remark-gfm — Markdown rendering
- **sonner** — Toast notifications
- **PWA** — Service Worker + Web App Manifest

---

## Prerequisites

- Node.js 20+
- npm

---

## Quick Start

```bash
cd web-ui
npm ci
npm run dev     # Starts dev server with Turbopack
```

Open [http://localhost:3000](http://localhost:3000).

> **Note:** Authentication is required by default. See the [Authentication](#authentication) section to configure or disable it.

---

<a id="local-mode"></a>

## Local Mode (Kiro ACP backend)

Run the full Web UI on your machine with **[Kiro](https://kiro.dev/) CLI** over
[ACP](https://agentclientprotocol.com/) (Agent Client Protocol). No AWS deployment is needed.

### Install and start

The installer adds Kiro CLI and the other dependencies, builds the Web UI (keep "Browser Web UI"
ticked in the "What to install" step), and creates the `sdpm` launcher and a desktop shortcut:

```bash
curl -fsSL https://raw.githubusercontent.com/aws-samples/sample-spec-driven-presentation-maker/main/scripts/install/dist/install.sh | bash
sdpm webui
```

Windows support is verified in CI only:

```powershell
irm https://raw.githubusercontent.com/aws-samples/sample-spec-driven-presentation-maker/main/scripts/install/dist/install.ps1 | iex
sdpm webui
```

An MCP-only installation adds the Web UI later with `sdpm update --with-webui`.

### Manual start for development

Install `kiro-cli` on `PATH` using the
[Kiro CLI install guide](https://kiro.dev/docs/cli/install/), then run:

```bash
cd web-ui
npm ci
npm run dev:local
```

Open [http://localhost:3000](http://localhost:3000) (Next.js picks the next free port if 3000 is taken).

### How it works

Setting `NEXT_PUBLIC_MODE=local` enables the Next.js API Routes under `src/app/api/` and spawns `kiro-cli acp --agent-engine v3` per active chat, with the session in its agent's mode (`sdpm-orchestrator` for decks; kiro-cli 3.0 or later). The canonical agent definitions live under [`servers/local/.kiro/acp-agents/`](../servers/local/.kiro/acp-agents/) and share the MCP toolset from [`servers/local/server_acp.py`](../servers/local/server_acp.py). Before each new chat, `servers/local/.kiro/agents/` is regenerated from them, in a form both kiro-cli engines read, and left as it is when nothing changed.

To run on kiro-cli's V2 engine instead (`kiro-cli acp --agent sdpm-orchestrator`), open Settings → **Agent engine** and pick V2, or write `{"version": 2, "engine": "v2"}` to `servers/local/.sdpm/acp-config.json`. The choice takes effect from the next message.

Rules in `~/.kiro/steering` that are always included reach the sdpm agents' context, under V3 as under V2.

### Compose in the background

The orchestrator dispatches the composers with `compose_slides` and ends its turn, as on Cloud: the Local server starts them, the chat stays usable while they write the slides, and the Compose card follows each group. When the direction changes, ask in the chat; the orchestrator passes it to a running composer with `message_composer`. When every group has finished, the orchestrator gets the report and tells you the deck is ready. Stop ends the composers, and closing the tab does not: the deck still completes, and the reopened deck shows the result. Each composer runs in its own kiro-cli, up to four at a time, about 0.5 GB each and up to about 0.7 GB while it renders previews. This works on V3 and V2.

### Model and effort

The pill above the chat input shows the chat's model (and, on V3, its effort) and opens a menu to change them. A change applies to this chat's kiro session: at once when the chat is idle, otherwise from your next message. On V3 you choose the model and, for models that have them, the effort level; on V2 only the model. kiro-cli keeps the choice with the session, so a reopened deck continues on it. Settings → **Model** stays the default for new chats; the composers follow the chat's choice. The list comes from the last kiro-cli session that reported one (`servers/local/.sdpm/acp-models.json`), so neither the pill nor Settings starts kiro-cli; on a first run the pill appears after the first reply.

### Continue from a kiro-cli session

Any chat you had in `kiro-cli` on this machine can become the starting point of a deck. The empty chat shows your sessions from the last 24 hours as cards; the **+** menu → **Continue from a kiro session** opens the full list grouped by project, newest first. Each session has a small badge for the agent engine that saved it: with the agent engine set to V3, the list has kiro-cli's V3 sessions (from kiro-cli's own session list) and the earlier V2 sessions (`~/.kiro/sessions/cli/`, or `$KIRO_HOME/sessions/cli/`); with V2, only the V2 sessions. Picking one forks it into a new session with the configured engine (on V3, kiro-cli imports a V2 session and forks it; on V2, the session's files are copied), loads it into the orchestrator, and the agent immediately replies with what the work was about and one question — who the audience is and how long the talk is. The original session is never changed. A chip above the chat shows which session the deck was forked from.

---

## Authentication

Authentication uses OIDC via Cognito User Pool. Configuration is loaded from `public/aws-exports.json` at runtime, with optional environment variable overrides.

### Setup

1. Copy the example config:

```bash
cp public/aws-exports.example.json public/aws-exports.json
```

2. Fill in your Cognito values:

```json
{
  "authority": "https://cognito-idp.<REGION>.amazonaws.com/<USER_POOL_ID>",
  "client_id": "<CLIENT_ID>",
  "redirect_uri": "http://localhost:3000",
  "post_logout_redirect_uri": "http://localhost:3000",
  "response_type": "code",
  "scope": "openid profile email",
  "automaticSilentRenew": true,
  "agentRuntimeArn": "arn:aws:bedrock-agentcore:<REGION>:<ACCOUNT_ID>:runtime/<NAME>",
  "apiBaseUrl": "https://<API_GW_ID>.execute-api.<REGION>.amazonaws.com/prod/",
  "awsRegion": "<REGION>"
}
```

### Environment Variable Override

Environment variables (`NEXT_PUBLIC_COGNITO_*`) take priority over `aws-exports.json`:

| Variable | Description |
|---|---|
| `NEXT_PUBLIC_COGNITO_REGION` | AWS region |
| `NEXT_PUBLIC_COGNITO_USER_POOL_ID` | Cognito User Pool ID |
| `NEXT_PUBLIC_COGNITO_CLIENT_ID` | Cognito App Client ID |
| `NEXT_PUBLIC_COGNITO_REDIRECT_URI` | OAuth redirect URI |
| `NEXT_PUBLIC_COGNITO_POST_LOGOUT_REDIRECT_URI` | Post-logout redirect URI |
| `NEXT_PUBLIC_COGNITO_RESPONSE_TYPE` | OAuth response type (default: `code`) |
| `NEXT_PUBLIC_COGNITO_SCOPE` | OAuth scopes (default: `email openid profile`) |
| `NEXT_PUBLIC_COGNITO_AUTOMATIC_SILENT_RENEW` | Auto token renewal (`true`/`false`) |

### Disabling Auth for Local Development

Authentication is enforced through a Next.js [Route Group](https://nextjs.org/docs/app/building-your-application/routing/route-groups). All protected pages live under `src/app/(authenticated)/`, which wraps children with `AuthProvider` in its `layout.tsx`:

```
src/app/
├── layout.tsx                    # RootLayout — no auth
└── (authenticated)/
    ├── layout.tsx                # AuthProvider wrapper
    ├── page.tsx                  # Redirects to /decks
    └── decks/page.tsx            # Main page
```

To bypass auth during local development, remove the `AuthProvider` wrapper in `src/app/(authenticated)/layout.tsx`:

Before:

```tsx
import { AuthProvider } from "@/components/auth/AuthProvider"

export default function AuthenticatedLayout({ children }: { children: React.ReactNode }) {
  return <AuthProvider>{children}</AuthProvider>
}
```

After:

```tsx
export default function AuthenticatedLayout({ children }: { children: React.ReactNode }) {
  return <>{children}</>
}
```

> ⚠️ This change is for local development only. Do not deploy to production.

---

## Testing

```bash
npm test          # Unit tests (Vitest + Testing Library)
npm run test:e2e  # E2E test (Playwright — first run: npx playwright install chromium)
```

The E2E test starts the Web UI in Local mode against a stub ACP agent
(`e2e/stub-agent.mjs`), so it needs no AWS and no `kiro-cli`. Decks and agent
config are sandboxed under `e2e/.tmp/` — your real `~/Documents/SDPM-Presentations`
and `servers/local/.sdpm/` are never touched.

---

## Project Structure

```
web-ui/
├── src/
│   ├── app/
│   │   ├── layout.tsx                  # RootLayout (Geist font, Toaster, PWA)
│   │   ├── globals.css
│   │   ├── tokens.css                  # The default colour theme + type, shared with the MCP Apps views (generated: `make tokens`)
│   │   ├── themes.css                  # The other colour themes, under :root[data-color-theme="<id>"] (generated: `make tokens`)
│   │   ├── theme-names.css             # The names Tailwind gives the palette's colours, and the radii
│   │   └── (authenticated)/
│   │       ├── layout.tsx              # AuthProvider wrapper
│   │       ├── page.tsx                # Root → /decks redirect
│   │       └── decks/page.tsx          # Main deck workspace
│   ├── components/
│   │   ├── ui/                         # shadcn/ui primitives
│   │   ├── auth/                       # AuthProvider, AutoSignin
│   │   ├── chat/                       # ChatPanel, ChatMessage, ToolCard, FileDropZone, etc.
│   │   ├── deck/                       # DeckCard, SlideCarousel, DeckListView, useDeckSurfacePorts (the deck surface's ports), etc.
│   │   └── AppShell.tsx                # Header + layout shell
│   ├── deck-surface/                   # What a reader sees and does with a deck: slides, outline, brief, art direction, comments.
│   │                                   #   Talks to the page only through its ports (ports.ts); import it from "@/deck-surface"
│   ├── hooks/                          # useAuth, useDeckList, useWorkspace, useSwipe, etc.
│   ├── lib/                            # auth.ts (Cognito config), utils.ts, colorTheme.ts + themes.generated.json (the colour themes offered; generated: `make tokens`)
│   ├── services/                       # deckService, uploadService, agentCoreService, parsers
│   └── types/
├── public/
│   ├── aws-exports.example.json        # Auth config template
│   ├── manifest.json                   # PWA manifest
│   └── sw.js                           # Service Worker
├── package.json
├── next.config.ts                      # Static export, build → build/
├── tsconfig.json
├── components.json                     # shadcn/ui config
└── postcss.config.mjs
```

---

## Key Components

### Chat (`components/chat/`)

Conversational interface for interacting with the agent. Includes message rendering with Markdown support, tool execution cards, file drag-and-drop upload, mention overlays, and slide tag references.

### Deck (`components/deck/`)

Presentation management — deck cards with thumbnails, slide carousel viewer, outline view, spec step navigation, search results grid, and deck CRUD actions.

### Auth (`components/auth/`)

OIDC authentication flow — `AuthProvider` wraps the Cognito OIDC context, `AutoSignin` handles automatic redirect-based sign-in.

---

## Documentation

| Document | Description |
|---|---|
| [Getting Started](../docs/en/getting-started.md) | User guide: install, AI agent, Web UI, HTML decks |
| [Developer guide](../docs/en/developer-guide.md) | Checkout setup and CDK deployment |
| [Architecture](../docs/en/architecture.md) | 4-layer design, data flow, auth model |
| [Deploy guide](../docs/en/deploy-cloudshell.md) | Recommended path for AWS deployments (CloudShell or local) |

---

## License

[MIT-0](../LICENSE)
