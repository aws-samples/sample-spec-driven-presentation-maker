<!-- PUBLIC: This file is git-tracked and visible in the public repository. -->

# Principles

## Architecture

```
Layer 4: Agent + Web UI (agent/, web-ui/)
  ↓ uses
Layer 3: servers/remote   ← AWS (S3/DynamoDB), HTTP MCP
  ↓ binds
sdpm.tools (MCP tool contract — single definition)
  ↑ binds
Layer 2: servers/local    ← stdio MCP + ACP
  ↑ uses
Layer 1: CLI (sdpm/scripts/pptx_builder.py) + sdpm/SKILL.md
```

Layer 4 hosts the Strands Agent (SPEC agent + composer agents) and the React Web UI.
The SPEC agent handles user dialogue (Phase 1). Composer agents handle slide generation
(Phase 2+3) via the `compose_slides` tool (Agents as Tools pattern).

Role and procedure text lives in `sdpm/references/workflows/<role>.md` (orchestrator,
composer, style; the composer's html mode in `composer-html.md`) and reaches MCP
clients through the role's entry tool (`start_presentation` / `start_composing` /
`start_style`), which also returns what that role reads first (`sdpm.entry`). Edits of an
existing deck (importing a PPTX, syncing hand edits, translating) are guides the
orchestrator reads, not roles.
Client-side files are thin wiring (composer sub-agent registration) that name a role
document without restating it. The L4 agent fetches role documents through the same
port (`Source.mcp("start_*", pick="static.workflow")` in `agent/modes/`); only transport-specific
wiring (attachment wire format, compose_slides report format) lives in `agent/prompts/`.

## Design Philosophy — Ports and Adapters

The v0.5 structure is a deliberate Ports and Adapters (Hexagonal) architecture:

| Element | Pattern role |
|---|---|
| `sdpm.engine` / `sdpm.knowledge` | Core domain — pure logic, knows nothing about the outside |
| `sdpm.api` | Facade over the core (generate / preview / init / code_block) |
| `sdpm.tools` | The **port** — every operation defined once as a contract |
| `servers/local` | Adapter: stdio MCP + ACP transport |
| `servers/remote` | Adapter: HTTP MCP + AWS infrastructure (S3 / DynamoDB) |
| CLI + `sdpm/SKILL.md` | Adapter: no-MCP path |
| `agent/`, `web-ui/` | Outer applications consuming the port |

Rules that follow from this:

1. **Dependency rule** — dependencies point inward only
   (servers → tools → engine/knowledge). The core never imports from
   servers, clients, or infra.
2. **Adapters hold only transport/infrastructure differences.** If a piece of
   logic is not about transport or storage, it belongs in the core.
3. **Deliberate deviation: no storage port.** The core defines no Storage
   abstraction; S3/DynamoDB live entirely inside `servers/remote`. This trades
   hexagonal purity for one less abstraction — acceptable while there is a
   single cloud backend. Revisit only if a second backend appears.
4. **Role documents are content, not client config** ("server-driven behavior").
   Each role (orchestrator, composer, style) has exactly one document per
   mode, `sdpm/references/workflows/<role>.md`, served through the port via
   the role's `start_*` entry tool. The composer has two modes, pptx (`composer.md`) and
   html (`composer-html.md`); the spawner chooses the mode through the entry tool argument
   (`start_composing(..., mode=…)`) at dispatch time — never inferred from deck contents —
   and the entry tool's `static` part depends only on the mode. Entry points (the `sdpm-*` prompts, ACP agent
   definitions, `SKILL.md`, server instructions) only ever name a role document — they
   never restate or duplicate its content. Nothing else lives on the client side: a client
   holds the one line that starts the server, written by `sdpm register`.

   Role assignment is a dispatch-time decision, not a discovery-time one: a
   spawner (the orchestrator delegating to a composer, a prompt dispatching a
   role, a client picking a mode) tells the spawned agent which role — and, for the
   composer, which mode — to load in its first instruction. The agent then calls
   `start_<role>(...)` itself, passing the mode as an argument. There is no docstring heuristic to infer role from arguments, and no
   case where a role's text is embedded into a system prompt instead of fetched
   — every consumer, including the L4 agent, fetches it through the port (the L4 agent
   once per process).

   Writing role documents and guides: state what the agent can do (its tools and their
   range) and what it should do, in positive form rather than "X is not Y" / "do not X";
   give no concrete examples or form-to-interaction tables (models copy them); leave out
   what a check already stops (static checks, CSP, browser check) — the warning itself
   says how to fix it. Format-specific notes for the orchestrator come from
   `init_deck_workspace` (`format_notes`), keeping `orchestrator.md` format-neutral.
5. **Change-locality goal** — the structure is optimised so that:
   prompt changes touch only `sdpm/references/workflows/`; engine changes touch only
   `sdpm/sdpm/engine/`; a new MCP client touches only the client table in
   `servers/local/client_config.py`; a new tool touches only `sdpm/sdpm/tools/`.

Known debt against this philosophy:
- `api/index.py` has no test coverage (tracked for v0.5.x).

(v0.5.2 resolved: `converter/elements.py` monolith → `converter/elements/`
package with an enforced dependency DAG; scale state → ContextVar scope.
Resolved after v0.11.0: `shared/ingest.py` → `sdpm.tools.attachment.ingest`, removing
the core → `shared` → core import cycle.)

## Engine & Knowledge (`sdpm/sdpm/`)

The single source of truth for all business logic, split into two peer subpackages:

- `sdpm.engine` — json ↔ pptx conversion
  (`builder`, `converter`, `layout`, `schema`, `preview`, `checks`, `diff`, `analyzer`)
- `sdpm.knowledge` — knowledge storage & retrieval
  (`reference`, `assets`)
- `sdpm.api` — High-level API facade (generate, preview, init, code_block)
- `sdpm.config` — Config + path anchors (ASSETS_DIR, REFERENCES_DIR, TEMPLATES_DIR, ...)
- `sdpm.utils` — Shared utilities

## Skill root (`sdpm/`)

Distribution root containing the `sdpm` Python package + CLI + reference
documents + templates. Installed as `sdpm-skill` and consumed by Layer 2 and Layer 3.

## Tool contract (`sdpm.tools`)

Every MCP tool is defined once here: name, signature, docstring, and logic
(delegating to `sdpm.engine` / `sdpm.knowledge`). Servers register these
functions directly (`mcp.tool()(tools.xxx)`) — never redefine a tool body
in a server.

The `start_*` entry tools are part of the contract: each serves
`sdpm/references/workflows/<role>.md` plus that role's first inputs (`sdpm.entry`,
Path-based; the remote server materialises the deck from S3 and calls the same code).

The MCP Apps views live in `sdpm/sdpm/tools/apps/views/`. `sdpm/sdpm/tools/apps/views/built/`
is generated by `make views` (the deck viewer, from `web-ui/views/` and the deck surface);
never hand-edit it; CI fails on drift.

## Local server (`servers/local/`) — Layer 2

stdio MCP + ACP server for local environments. Must be a **thin bind** of
`sdpm.tools`. Local-transport specifics (session-scoped upload staging,
ACP hearing UI, the deck viewer's file access `deck_access.py`) are the only allowed additions.

The installed `sdpm` command is a bootstrap (`scripts/install/launcher.*`, `sdpm-bootstrap 1`):
it resolves uv, fetches, and hands `update` to `servers/local/checkout_update.py` and every
other command to `servers/local/sdpm_command.py`. It changes only if that contract does. An
update runs released code only: the installed version selects the target and moves the
checkout, the target's own `finish` prepares it. Main's code runs only through the installer.

`servers/local/client_config.py` is the one place that knows about MCP clients: one
server template (absolute `uv` + absolute checkout, never a launcher or `PATH`), per-client
registration through the client's own CLI, a dedicated agent for Kiro CLI, detection of the
old installer's leftovers. The `sdpm` launcher (`scripts/install/launcher.{sh,ps1}`) only
delegates to it — never reimplement client logic in shell.

## Onboarding — one install, one launcher

Users install once (`scripts/install/dist/install.{sh,ps1}` → `~/.sdpm/checkout`) and get
every surface from that checkout: `sdpm webui`, `sdpm register` (MCP clients), `sdpm update`.
Nothing behavioural lives on the client side — a client holds the one line that starts the
server; Kiro CLI holds it inside a generated `sdpm` agent (wiring only: no prompt, no
`file://`, sub-agents restricted to itself). Rules that follow:

- Never write another application's config file; use the client's CLI (`kiro-cli mcp`,
  `claude mcp`, `code --add-mcp`, `codex mcp`) or print the JSON. Files we create must carry
  our marker and be removed by `unregister` / `uninstall`; a user's own file of the same
  name is left alone.
- Environment gaps are reported at the point of need, once (`preview` →
  `{"status": "unavailable", "install": …}`; `search_assets` → catalog missing / installing).
  `start_presentation` carries no environment or update nags.
- Developers run their clone *next to* the installed release: `make register-dev`
  (agent `sdpm-dev`), `cd web-ui && npm run dev:local`. Never re-point the installed `sdpm`
  agent at a working tree.
- Change anything under `scripts/install/` → `bash scripts/install/build.sh` (CI rejects
  drift) and read `scripts/install/README.md` for the isolated-home smoke test.

Read before touching onboarding: `docs/en/getting-started.md` (user contract),
`docs/en/migration/onboarding.md` (what was removed and why), `scripts/install/README.md`
(build + smoke), `tests/test_client_config.py` (the guarded invariants).

## Remote server (`servers/remote/`) — Layer 3

HTTP MCP server running on AWS with S3/DynamoDB dependencies.

- Binds contract tools where possible; workspace tools materialize the S3
  deck into a tmpdir and delegate to `sdpm.api` (same code path as local)
- Infrastructure-dependent operations (user templates/styles on S3, DynamoDB
  records, presigned URLs, Code Interpreter) may have independent implementations
- However, use Engine logic when equivalent functionality exists
- Server instructions are a deliberate divergence: Local serves the shared
  interactive menu (`sdpm.tools.instructions`); Remote serves a short
  agent-facing form (its client is the L4 agent, which already knows its
  role) — see the comment above `_INSTRUCTIONS` in `servers/remote/server.py`

## Logic Sharing Principles

### Engine is the source of truth
The Engine API is the canonical implementation. CLI, MCP Local, and MCP Remote are consumers.

### What to share

Share:
- Data retrieval and transformation logic (file scanning, frontmatter stripping, pptx notes extraction)
- Business rules (template resolution, icon validation, autofit, imbalance check)
- Computation logic (grid calculation, code highlighting, layout)

Do not share:
- I/O format differences (CLI: print/stdin, MCP Local: JSON, MCP Remote: S3/DynamoDB)
- Environment-specific processing (MCP Remote S3 Storage, CLI argparse)
- UI layer concerns (error message formatting, browser launch behavior)

### Decision flow when uncertain
1. Does the logic exist in the Engine? → Use it
2. Is it infrastructure-dependent? → S3/DynamoDB dependencies allow MCP Remote independent implementation
3. Is the difference only in presentation/output? → Engine API returns data, each layer controls output

## PR前ローカルチェック

PR作成前に以下をローカルで実行し、CI待ちを減らす:

```bash
ash scan --mode local --fail-on-findings
```

## Web UI: Dual-Mode (Cloud / Local)

Single Next.js codebase serves two modes via build-time feature toggle `NEXT_PUBLIC_MODE`.
Cloud mode is the primary target; Local mode exists for users who want to try the app without deploying to AWS.

```
Cloud (default)  — AWS direct (AgentCore, S3, Cognito), static export via CloudFront
Local            — Next.js API Routes → kiro-cli ACP, filesystem storage
```

### Branching rules

| Layer | How to branch |
|-------|--------------|
| UI components | `<CloudOnly>` / `<LocalOnly>` (declarative) |
| Service layer | `IS_LOCAL` early return at function entry point |
| API Routes (`src/app/api/`) | Local-only. Excluded from cloud build by `build:cloud` |
| Request guard (`src/proxy.ts`) | Runs whenever the API routes are served, in either mode (no `IS_LOCAL` check). Refuses a non-loopback `Host` on every request; excluded from cloud build by `build:cloud` |
| Local-only logic | Isolated in `src/lib/local/` |

### Web-first principle
- Web (Cloud) code must remain the cleanest path — no Local logic mixed in
- Local is a subset: no auth, no public/shared decks, no Bedrock search
- `build:cloud` output must be identical whether Local code exists or not

### Build strategy
- `output: "export"` and `trailingSlash: true` are cloud-only (`next.config.ts`)
- `build:cloud` temporarily moves `src/app/api/` and `src/proxy.ts` out to enable static export (with `trap EXIT` for safe restore)
- This is a known workaround — Next.js does not support `output: "export"` + API Routes / Proxy coexistence

### Session persistence (Local)
- `.session` file in deck directory — ACP sessionId
- `.chat.json` file in deck directory — chat messages for UI display
- `session/load` restores agent context; replay is not used for UI (Obsidian agent-client pattern)

## Web UI: Deck surface

`web-ui/src/deck-surface/` is what a reader sees and does with a deck (slides, outline, brief,
art direction, comments), one implementation drawn in two places: the Web UI's deck page and the
MCP Apps deck viewer (`web-ui/views/deck-viewer/`, built into `views/built/` by `make views`).

- The surface reaches what is outside it only through its props and ports (`ports.ts`: the
  deck's reads, saving the outline, sending comments, the chat, storage, the deck's
  operations). The Web UI's ports are `components/deck/useDeckSurfacePorts.ts`; the view's are
  `views/deck-viewer/ports.ts`.
- What is outside imports the surface from `@/deck-surface` (its `index.ts`) alone; the surface
  imports only React, next-intl, lucide-react, react-textarea-autosize (and `marked`, in
  `markdown/tokens.ts`) and its own files.
- Lint holds both directions (`deckSurfaceLayer()` and `deckViewerLayer()` in
  `web-ui/eslint.config.mjs`; `src/deck-surface/boundary.test.ts` checks the rules bite).
- Colours are the surface's tokens only (`deck-surface/tokens.ts`), and type is its own scale
  (`deck-surface/testing/typeScale.ts`: six sizes, three weights); `rules.test.ts` and
  `typeScale.test.ts` read the surface's sources.

## Adding a New Bedrock Model

Update these 3 files:

1. **`agent/model_profiles.py`** — Invocation profile (temperature, cache, compose_capable)
2. **`infra/lib/model-metadata.ts`** — Display name, description, composable flag
3. **`infra/config.yaml`** — Add to `model.allowedModelIds`

`compose_capable` / `composable` controls whether the model appears in the Create picker.
Set to `false` for models below Sonnet-class capability.

Optionally add the ID to `model.recommendedModelIds` to list it under the
"Recommended" heading in the picker (everything else goes under "Other models",
order follows `allowedModelIds`). Both `defaults.chat` / `defaults.create` must be
in that list when it is present; `infra/bin/infra.ts` validates this at synth.

Pick the profile from behaviour, not from the announcement: probe the model with
`aws bedrock-runtime converse` using `temperature=0.1`, `temperature=1.0`, no
temperature, and a `cachePoint` system block. `temperature=0.1` rejected while 1.0 and
omitted pass ("temperature is deprecated", or from Opus/Sonnet 5.6 "The provided request is
not valid") → `CLAUDE_EXTENDED_THINKING` (`CLAUDE_BOUND_THINKING` when the model also rejects
a replayed thinking block whose system prompt changed, as Opus/Sonnet 5.6 do); temperature
rejected at any value plus cachePoint
`AccessDeniedException` → `NO_TEMPERATURE_IMPLICIT_CACHE`.

Also probe an `image` block, in a user message and inside a `toolResult`. A model that
rejects it gets `text_only=True`: its agent is sent a note in place of each image, and the
history keeps the images. Keep such a model `compose_capable=False` (the composer checks
its slides by looking at previews). A non-Claude model that accepts `cachePoint` while
Strands' model data lists no prompt caching for its ID can take `cache_strategy="system"`:
the system prompt keeps its cache point before the per-user environment, without Strands'
per-request warning. Probe two calls whose system prompts differ only at the end, as the
environment of two users does, to see whether the model needs it (Amazon Ergo-1.0 read nothing from the cache without it).
Claude IDs keep `"auto"`, which Strands caches by name. If the model's replies carry
encrypted reasoning (`redactedContent`), check a model change to it and away from it in
one session: `DropForeignRedactedReasoning` keeps another model's encrypted reasoning
out of each request.

## Web UI: Typography & Sizing

### Tailwind class convention

Use Tailwind standard classes. Arbitrary values (`text-[Npx]`) are prohibited except `text-[11px]` and `text-[15px]`.

| Class | Size | Use for |
|-------|------|---------|
| `text-sm` | 14px | Body, chat, navigation, card titles, buttons |
| `text-xs` | 12px | Meta info, labels, secondary text |
| `text-[11px]` | 11px | Badges only (absolute floor, no TW equivalent) |
| `text-[15px]` | 15px | Outline headings (between sm and base) |

### Rules

- **11px absolute floor** — nothing smaller, ever
- **14px for anything users read** — body, chat messages, navigation, card titles
- **12px for supporting info** — timestamps, metadata, toolbar labels
- **No opacity-based text sizing** — use explicit Tailwind classes

### Rationale (ISO 9241-303)

At 60cm viewing distance, 10px text subtends only 7.9′ visual angle (ISO minimum: 16′).
14px at 50cm = 13.2′, comfortable for most adults including mild presbyopia.
13px→14px costs only 7% information density (33→31 lines per 700px).
