# Architecture

This document describes spec-driven-presentation-maker's overall architecture, data flow, authentication and authorization model,
data model, CDK stack structure, and deployment patterns.

---

## 4-Layer Architecture

spec-driven-presentation-maker consists of 4 layers. The engine and the tool contract
(`sdpm.tools`) sit in the middle. The local server (Layer 2) and the remote server
(Layer 3) both bind that same contract; neither wraps the other. Layer 4 (agent, Web UI,
API) uses the remote server. Use only the layers you need.

![4layer-architecture](../assets/4layer-architecture-en.png)

### Dependency Direction

Python imports point inward: the servers import `sdpm.tools`, which imports the engine and
knowledge. The core imports nothing from the servers or from `shared`.

![dependency-direction](../assets/dependency-direction-en.png)

---

## Entry tools, prompts and role documents

```
sdpm/        Engine (json <-> pptx) + Knowledge (references, assets, templates)
             references/workflows/ — role documents (orchestrator, composer, style),
             delivered to any MCP client by the start_* entry tools
servers/     local (stdio, no AWS) / remote (HTTP, S3 + DynamoDB) — thin binds of one tool contract
             local/client_config.py wires the server into MCP clients (sdpm register)
scripts/install/   installer + `sdpm` launcher for macOS / Linux / Windows; scripts/mcpb/ the Claude Desktop bundle
agent/ api/ infra/ web-ui/   Optional AWS cloud stack (Strands Agent, REST API, CDK, React UI)
```

Each role (orchestrator, composer, style) has one document in
`sdpm/references/workflows/`. The composer has one per output format: `composer.md` (PPTX)
and `composer-html.md` (HTML). A role's entry tool (`start_presentation`, `start_composing`,
`start_style`) returns that document plus what the role reads first, such as the style and
template lists or the deck's specs. Editing existing material is not a role of its own: the
orchestrator reads a guide for it (`import-pptx`, `hand-edit-sync`, `translate`). A
translation that keeps the original imports the source deck into a new deck
(`import_attachment` takes an sdpm deck as its source: its directory locally, its deck id on
the AWS stack) and translates the copy; a PPTX is imported and translated in place.

An agent does not need to pick a mode: asking for slides makes it call `start_presentation`
and follow the document. The `sdpm-*` prompts (`sdpm-vibe`, `sdpm-spec`, `sdpm-style`,
`sdpm-translate`) let a user choose explicitly. Each prompt only names its role's entry tool
(`sdpm-translate` names `start_presentation`, with the deck and the language);
the behaviour itself lives in `sdpm/references/workflows/`, in one place. The spawner
chooses the composer's mode when it dispatches one: `start_composing(..., mode="pptx"|"html")`.

Everything an agent needs (tools, workflows, guides, role behaviour) is served by the MCP
server. Nothing lives on the client side: a client only holds the one line that starts the
server, and `sdpm register` writes that line.

---

## Layer 1: Engine + Knowledge (`sdpm/`)

The core presentation engine. No network, no AWS, no MCP — just Python.

- **sdpm/sdpm/engine/** — json↔pptx conversion: builder, converter, layout engine, schema lint, preview, checks, diff, analyzer
- **sdpm/sdpm/engine/html/** — HTML output mode: converts a .pptx template to `theme.css` / `template.json` / decoration SVGs, assembles slide HTML files into a single offline `output.html` (vendored reveal.js under `sdpm/vendor/revealjs/`), and runs the static slide checks
- **sdpm/sdpm/knowledge/** — knowledge retrieval: references (guides/workflows/examples) and asset search; colour themes ([Colour themes](#colour-themes))
- **sdpm/sdpm/tools/** — the MCP tool contract: every tool's name, schema, docstring, and logic defined once; both servers register these functions directly
- **sdpm/references/** — workflows (role documents: orchestrator/composer/style),
  spec (slide JSON schema), guides (design rules), examples (bundled styles)
- **sdpm/templates/** — Sample .pptx templates (dark/light)
- **sdpm/scripts/** — CLI entry point (`pptx_builder.py`), asset download scripts

Key capabilities:
- Analyze any .pptx template (layouts, colors, fonts, placeholders)
- Build slides from JSON with automatic layout optimization
- Generate PPTX files from `presentation.json`
- Convert existing PPTX back to JSON (via upload-time conversion)
- Multi-source asset search (AWS icons, Material Symbols, Lucide, custom)

### Colour themes

The Web UI and the MCP Apps views draw with 75 colour tokens, each with a dark and a light value
(`--dark-NAME` / `--light-NAME`). A colour theme is one set of those values. Themes are data:
`sdpm.knowledge.themes` reads a theme file, derives the tokens from it and checks the result, and
this is the one implementation. A browser reads generated values and computes no colour.

**Format 1.** One JSON file per theme (`sdpm/sdpm/knowledge/themes/builtin/<id>.json`): `format`,
`id`, `name`, and the roles for `dark` and for `light`. It holds values only.

| Role | Stated | When it is left out |
|---|---|---|
| `ground`, `text`, `here` (the colour of the current tab, the selection, the main button) | required | — |
| `nav` (the navigation's ground) | optional | the ground |
| `surface`, `panel`, `hover` | optional | steps of lightness from the ground |
| `textSecondary`, `textMuted` | optional | points between the text and the ground that reach a contrast target |
| `line` (what borders and faint surfaces are tinted with) | optional | the text |
| `hereFill`, `hereInk` (a button filled with "here", and the words on it) | optional | `here`, and the dark or pale ink that reads better on it |
| `navHere` | optional | `here`, moved in lightness until it reads on the navigation |
| `comment`, `error`, `warning`, `success`, `info` | optional | the product's standard colours |
| `agents` (`layout`, `content`, `visual`, `data`, `decorator`) | optional | the standard colours; only the ones stated change |
| `chapters` (six colours) | optional | six cool and green hues |
| `overrides` (token name → value) | optional | the derived value is used |

- A colour is `#rrggbb` or `oklch(L C H)`. `line` also takes an alpha (`oklch(L C H / A%)`,
  `#rrggbbaa`), and so do the tokens under `overrides` that are a tint or a hairline (`here-soft`,
  `neutral-soft`, `border`, `border-hover`, `input`, `ring`, `overlay`, `slide-edge`, `nav-hover`,
  `nav-border`, `nav-here-soft`); a ground, a word or an icon stated with an alpha is refused. The
  whole string has to match, so `var(…)`, `url(…)`, `;` or `}` are refused. What is written to a
  stylesheet is built again from the numbers; nothing a file says is copied.
- `id` is `[a-z][a-z0-9-]{0,31}`, `name` at most 40 characters, the file at most 32 KB. An unknown
  key or role, a missing required role or a `chapters` list that is not six colours is refused
  with every reason. An unknown name under `overrides` is skipped and reported, so a theme written
  for other token names still loads.
- `format` is an integer. A reader accepts its own format and lower ones and refuses a higher one.

**Derivation** (`derive(theme, "dark" | "light")`). Surfaces are steps of lightness and chroma
from the ground. The secondary and supporting text are points on the line from the text to the
ground, placed where the lowest contrast over the reading surfaces meets a target (4.6:1 for the
supporting text). Borders, the overlay and the faint surfaces are shares of `line`. The "here"
colour gives the focus ring and its faint surface; a filled button takes `hereFill` and the ink
that reads on it. The navigation has its own text, hover, border and "here" values, computed on
its ground. Meaning colours (the comment yellow, the five agent colours, error, warning, success,
info) and the chapter colours start from the standard or the stated colour and move in lightness
only, by the smallest step that reaches their contrast target. Derivation never moves a hue: a
meaning colour that sits too close to "here" fails the check, and the theme states another one.
Red is one family: `danger` is its fill and its line, `danger-text` its words and icons (the
Tailwind name `destructive`, which the `ui/` primitives use, reads `danger-text`). Two agent
colours are also drawn as small words on a tint, inline code and the hearing card's
"recommended" badge; those words read `agent-content-text` and `agent-data-text`, the agent
colour made readable on that tint. "Here" is drawn as words on a tint of itself too (a soft
button, its badge, a text button under the pointer); those words read `here-text`, "here" made
readable from the bare surface up to a 30% tint of "here", the strongest in use, and held 0.10
apart from the meaning colours by a further move in lightness. Where "here" is the text colour
(Monochrome) `here-text` is the same colour. The status words (`danger-text`, `warning-text`,
`success-text`, `info-text`) are made readable on the strongest tint of their own colour in use
as well (25% of `danger` and 10% of `danger-text` for the red, 10% of the fill for the others).
These are derived after the overrides, so a theme that overrides a ground, a tint or the colour
itself and does not state them still gets readable words. The tint ceilings are written into
`themes.generated.json` (`wordTints`, in percent), where the Web UI's tests read them.

**Checks** (`check(theme)`, 246 measurements per brightness, on the values as they are written to
the stylesheet). One pair short refuses the whole theme, and every short pair is reported with
what was measured and what is needed.

- Contrast, WCAG 2. Every measured colour is opaque: only tints and hairlines may be
  translucent, and a tint is measured as the ground it makes, laid over each surface it can be
  on. 4.5:1: the three text levels on every surface they are read on (the raised surface
  included), the words of a card, a menu and a hover row on theirs, `here` on the ground, the
  card and the chat panel, the ink on each fill, the navigation's text and "here" on the
  navigation, the status text colours on each surface bare and under the strongest tint of their
  own colour, the chapter colours; the two agent text colours on the
  tint they are drawn on (6% of the text colour over each surface for inline code; 16% of
  `agent-data` over an option row and over a chosen one for the badge); `here-text` on each
  surface and on `accent` and `background-hover`, bare, under 30% of `here` and under
  `here-soft`; the main text on `here-soft` and on
  `neutral-soft` over each surface; and the navigation's text on `nav-hover`. 3:1 (shapes): the
  agent colours, an icon in `here` on `here-soft`, and the navigation's `nav-here` on
  `nav-here-soft`. A tint stated at full strength therefore fails as the ground of what is
  drawn on it.
- Distance in OKLab of 0.10 or more: `here`, `nav-here`, `primary` and `here-text` from each of the 16 meaning
  colours, and each chapter colour from `here`, the error red and the comment yellow.
- Not checked: the comment frame `human` (its words are `human-text`), the status fills (their
  words are the `-text` tokens), hairlines (a theme can make a border as faint as it likes), the mark, and the distance
  between two meaning colours.

```bash
uv run python -m sdpm.knowledge.themes check path/to/theme.json
# exit 0: "theme <id> passes 492 checks"; exit 1 with every reason, for example
#   dark: foreground-muted on background is 3.73:1, needs 4.5:1
```

**Generated files** (`make tokens`, i.e. `scripts/build_theme_tokens.py`; committed, and
`tests/test_mcp_apps_view_tokens.py` fails on drift): `sdpm/sdpm/tools/apps/views/tokens.css`
(the default theme), `web-ui/src/app/tokens.css` (the same file; the Web UI's build sees `web-ui/`
alone), `web-ui/src/app/themes.css` (every other theme under `:root[data-color-theme="<id>"]`) and
`web-ui/src/lib/themes.generated.json` (the list the Web UI offers: id, name, kind, swatch
colours, the browser's theme colour, and the tint ceilings `wordTints`). A bundled theme that fails
its checks stops the build.

**In the Web UI** the theme is `<html data-color-theme="<id>">` (no attribute for the default),
next to next-themes' `data-theme` for brightness. The id is kept in `localStorage`
(`sdpm-color-theme`), and a script in `<head>` puts the attribute on before the first paint; every
theme's values are in the stylesheet from the start. The same script makes
`<meta name="theme-color">` with the navigation's ground of the stored theme and brightness, so
the browser's own chrome has the right colour from the start as well; the exported HTML carries
no such meta (React would add a second one beside a meta whose colour had been changed before
hydration). The navigation is a scope (`.header-glass`)
in which the ordinary names (`--background`, `--foreground`, `--here`, …) point at the `nav-*`
tokens, so components inside it keep their classes.

**Adding a bundled theme**: put `<id>.json` in `sdpm/sdpm/knowledge/themes/builtin/`, add the id
to `BUILTIN` in `sdpm/sdpm/knowledge/themes/__init__.py`, run `make tokens`, and name it in
`web-ui/messages/en.json` and `ja.json` (`settings.colorThemes.<id>`). `tests/test_themes.py`
checks every bundled theme in both brightnesses.

**Organisation themes** travel in the [organisation pack](org-pack.md) (`themes/<id>.json`,
`kind: "org"`) and pass the same `check` wherever the pack is installed, deployed or read.
`GET /org-pack` (the AWS stack) and `GET /api/org-pack` (Local mode) give the browser each
theme as a table of token name → colour value for both brightnesses. The browser uses a theme
only when the table has every token name of `themes.generated.json` and every value matches the
colour grammar, then sets the values on `<html>` with `style.setProperty`; it builds no CSS
text. The pack's themes come first in the list, a pack theme with a bundled id is drawn instead
of the bundled one, and the policy's `defaultTheme` is drawn until the user chooses a theme. The
last answer is kept in `localStorage` (`sdpm-org-themes`), so the script in `<head>` draws an
organisation theme before the first paint. **User themes** are planned, not built: the format,
the checks and `kind: "user"` are what they will use.

---

## Layer 2: Local MCP Server (`servers/local/`)

A thin bind of the `sdpm.tools` contract. Runs as a stdio server (plus an ACP variant for the local Web UI).

- Registers the contract tools on the MCP SDK's `MCPServer` — no tool logic of its own
- **Role entry tools `start_presentation` / `start_composing` / `start_style`** — any MCP client (including ones with no skill/sub-agent mechanism, e.g. Claude Desktop) gets the role document as a tool response, together with what that role reads first (style/template catalogues; the deck's specs and assigned slides; a base style). The entry is carried by the tool surface itself, so nothing depends on skills, agent definitions or MCP Server Instructions (`SDPM_DISABLE_INSTRUCTIONS=1` turns the latter off).
- No AWS required — all files stored locally

---

## Layer 3: Remote MCP Server

The same `sdpm.tools` contract bound to an HTTP transport, with storage swapped to Amazon DynamoDB + S3 plus authentication and authorization. Bundled knowledge (references, templates) is baked into the container image; only user data (decks, uploads, user templates/styles) and the organisation pack (`org/` in the resource bucket) live in S3/DynamoDB.

```
MCP Client → AgentCore Runtime → MCP Server Container
                                   ├── 20 MCP tools (21 with search_slides)
                                   ├── LibreOffice (PPTX → PDF/SVG)
                                   ├── DynamoDB (decks, templates)
                                   ├── S3 (PPTX, previews, references, assets)
                                   └── Code Interpreter (run_python)
```

Differences from Layer 2:
- `get_preview` — returns the preview images of a deck's slides (remote only; the local server returns previews from `run_python` as `preview_files`)
- `run_python` — runs in an Amazon Bedrock AgentCore Code Interpreter sandbox instead of a local process
- `search_slides` — semantic slide search through an Amazon Bedrock Knowledge Base, registered only when one is configured
- `import_attachment` also takes a deck id as its source: it copies that deck's files between S3 prefixes into the new deck, after checking the caller's read access on the source (the new deck's record, owned by the caller, is the one `init_deck_workspace` created)
- `run_python`'s `translate_extract()` / `translate_apply()` run the same two scripts in the Code Interpreter session; the `translate/` dictionary is kept with the deck between calls

HTML decks (`deck.json` `outputFormat: "html"`) use the same tools with these differences:

| Tool | HTML deck behaviour |
|------|---------------------|
| `init_deck_workspace` | `output_format="html"` creates an HTML deck (default `pptx`) and returns `format_notes` (guide `html-deck`) for the orchestrator |
| `start_composing` | `mode="html"` returns the HTML composer document, the template converted for HTML and the deck's `deck.css` |
| `run_python` | After a change to an HTML build input, rebuilds `output.html` and the changed slides' thumbnails, runs the browser check on the changed slides (and `measure_slides`) and uploads thumbnails and PNGs under `html/` |
| `generate_pptx` | Finalizes the deck as HTML: full build, every thumbnail, deck record update, knowledge-base sync (`search_slides` indexes HTML slides); no browser check (every slide was checked when it was written) |
| `get_preview` | Returns the PNGs the browser check made (`html/{deckId}/png/{slug}_{epoch}.png`); a slug without one gets a text line |

The remote build reads and updates the deck record under the caller's user id, as the PPTX
build does. `run_python` / `generate_pptx` need the owner role (see
[Authorization](#authorization-role-based-access-control)), so only the deck owner rebuilds an
HTML deck on S3.
### Storage

```
DynamoDB:
  USER#{userId}/DECK#{deckId}       — deck metadata
  USER#{userId}/ASSET#{source}#{name} — one user asset; the sort key holds its reference key
                                      (`key`), and the item mirrors the sdpm-assets/2 item fields
                                      (file, tags, description, kind, background, aspectRatio)
                                      plus s3Key, format, bytes and what the SVG clean-up removed
  USER#{userId}/HIDDEN_BUILTINS     — hidden built-ins; disabledAssetSources lists the
                                      asset sources left out of search
  TEMPLATE#{id}/META                — template metadata
  ORG_TEMPLATE#{name}/META          — analysis of an organisation pack template (s3ETag says
                                      which version it is of)

S3 (pptx bucket):
  decks/{deckId}/deck.json          — deck metadata (template, fonts, defaultTextColor)
  decks/{deckId}/slides/{slug}.json — per-slide data
  decks/{deckId}/specs/             — brief.md, outline.md, art-direction.html
  decks/{deckId}/includes/          — code block JSON, HTML block files
  decks/{deckId}/compose/           — per-slide SVG compose JSON (for Web UI animation)
  previews/{deckId}/{slideId}.png   — slide previews
  pptx/{deckId}/{build}.pptx        — built PPTX (DynamoDB pptxS3Key)
  pptx/{deckId}/{build}.notes.md    — its speaker notes with speakerNotes "markdown" (notesS3Key)
  pptx/{deckId}/{build}.nonotes.pptx — copy without speaker notes, made on the first such download
  html/{deckId}/{uuid}.html         — HTML deck output.html (DynamoDB htmlS3Key)
  html/{deckId}/preview/{slug}_{epoch}.html — HTML slide thumbnails (latest epoch wins)
  html/{deckId}/block/{slug}_{epoch}_{n}.html — n-th HTML block of a PPTX slide, beside
                                      compose/{slug}_{epoch}.json (run in the Web UI slide view)
  template-html-cache/{cacheKey}/   — template HTML conversion (theme.css, template.json,
                                      layouts/*.svg); expires after 30 days
  user-prompts/{userId}/{id}.json   — Web UI prompt presets ({title, description, body})
  uploads/{userId}/{uploadId}/source{ext} — an asset file staged by a presigned PUT; the
                                      register call checks it, then deletes it
  user-assets/{userId}/{source}/{assetId}{ext} — a checked user asset (SVGs cleaned up)

S3 (resource bucket):
  references/                       — examples, workflows, guides
  templates/                        — .pptx template files
  assets/                           — icons and images
  org/                              — the organisation pack, written only by SdpmOrg;
                                      org/version.json last (docs/en/org-pack.md)
```

The Web UI's API and the MCP server read `org/` through `shared/org_pack.py`: they look at
`org/version.json` at most every 15 seconds and read the pack again when its ETag changed,
keeping the pack read before when the bucket cannot be read. They have read access only.

### Asset resolution

Assets resolve per request, never through process-wide state. Each remote build (`generate_pptx`,
the PPTX refresh after `run_python`, the HTML refresh and finalize) copies the built-in
manifests and the files its deck refers to into a temporary directory, adds the organisation
pack's under an `org-assets/` sub directory and the caller's own assets referred to as
`assets:<source>/<key>` under a `user-assets/` sub directory, and resolves inside
`assets_dir_scope(directory, user_dir=..., org_dir=...)` (a ContextVar, entered only through
`build_scope` in `servers/remote/tools/generate.py`), so overlapping builds each see their own
copy. A reference with its source takes the highest layer that has the key (user, then
organisation, then built-in). A bare name (`icons:logo`) never resolves a user asset, on
either server, so a deck resolves the same way in Local mode and on AWS.

`search_assets` answers in the same shape on both servers (`sdpm.knowledge.assets.search_response`):
`queries` holds up to 10 searches, each of words that must all match a key, alias or
description. Four filters (`source_filter`, `kind_filter`, `theme_filter`, `tag_filter`), each
taking one value or many, select what is searched: OR within a filter, AND across them, applied
to every search. There are three answers. With searches, `results` has one
`{query, total, matches}` per search, each match with its `ref` and `owner` (`user`, `org` or `builtin`),
plus a `hint` when nothing matched or the list was cut. With filters and no searches, `listing`
holds the `total` and up to `limit` selected assets. With neither, `sources` has one row per
source and owner with its count, kinds and most used tags. A filter value outside the allowed
ones answers `error` with the `allowed` values, a tag no enabled source has answers `error` with
a `hint`, and a `limit` outside 1-100 answers `error`; none of them searches. The remote server searches the
built-in catalog of the resource bucket plus the caller's records in DynamoDB, without the
caller's disabled sources; when only the user part cannot be read it answers the built-in
results with a `warning`. The Web UI's Assets page calls the same search through the REST API
(`GET /assets/search`), and manages user assets through `/assets/**` routes of the API Lambda
(the Local Web UI answers the same paths under `/api/assets/**`, writing
`<user-config>/assets/<source>/`).

Asset manifests are read and written by `sdpm.knowledge.assets.manifest` only: it reads the
earlier formats and the current one (`sdpm-assets/2`, published as a JSON Schema next to it,
`sdpm-assets-2.schema.json`) into one item shape, and every writer (the Local library, the
Cloud build copy of user assets, `scripts/upload_assets.py`, the download scripts) builds its
manifest through `dump_manifest`. The engine reads only what a manifest states; what a vendor's
file names mean (AWS categories, types, `_Dark` / `_Light`) lives in the per-vendor importers,
`sdpm.knowledge.assets.importers`, which the download scripts and the built-in catalog install run.
The Material importer reads the icons' categories from the Google Fonts metadata. Each importer
writes an import record to the manifest's top-level `attrs` (`attrs.sdpm.importer`, its version,
and what was imported); a catalog without the current version is re-installed on start and by
the SdpmData deploy.

### Deck Workspace

Using `run_python(deck_id=...)` loads the entire deck workspace into the sandbox.
The agent can read and write files using standard Python file I/O (`open`, `json.load`, etc.); modified files are written back to S3 automatically after every execution.

```
deck.json           — deck metadata (template, fonts, defaultTextColor, outputFormat)
slides/{slug}.json  — per-slide data (one file per slide, slug from outline)
slides/{slug}.html  — per-slide HTML fragment (HTML decks)
deck.css            — shared slide CSS (HTML decks)
specs/brief.md          — briefing (audience, purpose, key messages)
specs/outline.md        — one line per slide: - [slug] message
specs/art-direction.html — visual design direction (HTML style guide)
includes/           — code block JSON files, HTML block files
```

### Authentication

- JWT Bearer authentication via Amazon Bedrock AgentCore Runtime's `customJwtAuthorizer`
- Default is Amazon Cognito User Pool; supports any OIDC-compliant IdP
- User identity: JWT `sub` claim propagated through the entire stack
- Authorization: role-based per deck (owner / viewer)

### Preview Generation

The MCP Server container includes LibreOffice and poppler-utils for synchronous preview generation.
When `generate_pptx` is called, previews are generated inline:

```
generate_pptx:
  1. Build PPTX from deck workspace (deck.json + slides/*.json)
  2. LibreOffice: PPTX → PDF
  3. pdftoppm: PDF → per-page PNG
  4. Pillow: PNG → WebP (quality=85)
  5. Upload WebP previews to S3
  6. LibreOffice: PPTX → SVG (for compose + text measurement)
  7. SVG → per-slide compose JSON (for Web UI animation)
```

The agent uses `get_preview` to retrieve preview images and visually review slides.

The compose pipeline (step 6–7) extracts optimized SVG components per slide and uploads them as JSON to S3. The Web UI uses these to render animated slide transitions without re-fetching full preview images. The extraction and the per-component change marking live in `sdpm.engine.preview.compose` and are shared by both servers; the local server writes the same JSON to `compose/` in the deck directory.

Compose data and preview images follow the change, not the measure list: after `run_python`,
every slide the written files can alter is re-rendered — the edited `slides/<slug>.json`, slides
that reference a changed `includes/` file, slides that inherit from an affected one via
`override`, and every slide when `deck.json` or `specs/outline.md` changed
(`sdpm.engine.schema.affected_slugs`) — plus the `measure_slides` slugs.

For PPTX decks this post-processing is one core function, `sdpm.api.refresh_pptx`: the
`output.pptx` build, the partial build of the slides to render (with their `override`
bases) and its SVG export, the measurement, and the compose payloads and PNGs
(`PptxRefresh.compose()` / `previews()`). Both servers only do the I/O around it: the local
server writes `compose/` and `preview/` in the deck directory; the remote server materializes
the S3 workspace, uploads the PPTX artifact and finishes the render (unless `measure_slides`
needs it in the call), the WebP previews and the compose upload in the background.

### HTML Deck Security

An HTML deck runs scripts, so it is never served from the Web UI's origin:

- `output.html` carries a Content-Security-Policy `<meta>` that allows only the engine's own
  scripts (reveal.js, the notes plugin, the config, the speaker view and, with
  `"narration": true`, the narration player with its phrases), the bundled
  libraries a deck declares (ECharts, D3) and each slide's inline scripts, all by sha256
  hash computed at assembly, plus `data:` images, fonts and media; `connect-src` and
  `form-action` are `'none'`. A script added to `output.html` afterwards, a `<script src>`,
  an `on*` handler or a `javascript:` URL does not run. It also sets
  `<meta name="referrer" content="no-referrer">` so slide links do not leak the signed URL.
  Thumbnails carry a CSP without scripts.
- The narration player reads the notes with the Web Speech API and uses only an on-device
  voice (`localService: true`) of the deck's language; with none it shows captions only.
  `connect-src` does not reach the browser's own speech service, so an online voice would
  send the notes' text to its provider: the player never picks one.
- Slide scripts can still open tabs, and navigate a deck opened on its own (the HTML
  download, the PDF print view): no directive in the deck's own policy stops that. In the
  Web UI, Present included, the page around the player stops the frame navigating to another
  site (`frame-src`, below). The static
  checks warn on `location`, `window.open`, `top.` and external URLs in slide scripts
  (`script-external`), and the deck always plays in the sandboxed iframe described below.
  The checks also flag `RTCPeerConnection` and `stun:` / `turn:` URLs. In the cloud each
  build keeps these findings (slide and kind: navigation, popup, external URL, WebRTC) on the
  deck record (`htmlScriptExternal`); `GET /decks/{id}` returns them as `scriptWarnings`
  and the deck page shows a warning next to Present / Download, on public decks too.
- After each build that changes slides, the browser check (`sdpm.engine.html.browser_check`)
  opens `output.html` in a browser over the DevTools protocol, shows each changed slide with
  every fragment and finished animations, measures placeholders and blocks (layout
  rules in `layout_judge.py`), collects JS errors and captures a 1280 px PNG. The browser
  comes from a seam in the core, `sdpm.engine.html.browser`: `SDPM_BROWSER=none` turns it
  off, then a source registered by an adapter, then `SDPM_BROWSER=<path>`, then an
  auto-detected Chrome / Edge. Locally that is headless Chrome or Edge with networking
  disabled (proxy to a closed port, host resolution off, no non-proxied WebRTC), a throwaway
  profile and `--remote-debugging-port=0`, so DevTools listens on 127.0.0.1 at a random port.
  In the cloud, `servers/remote/tools/agentcore_browser.py` registers AgentCore Browser
  (`aws.browser.v1`): it starts a session sized to the deck, connects to the automation
  stream with SigV4-signed headers and always stops the session. The AWS code lives in
  `servers/remote` because dependencies point inward and the core never imports boto3. Both
  sources fail every `http(s)://` and `ws(s)://` request of the page, navigations included
  (the DevTools `Fetch` domain; `Network.setBlockedURLs` lets top-level navigations through
  in AgentCore Browser), and close pages the deck opens before they load; a browser that rejects the block fails the check before any slide
  runs. WebRTC and WebTransport do not go through `Fetch`, so before any deck code runs a
  guard (`Page.addScriptToEvaluateOnNewDocument`, also sent to every iframe target the page
  attaches) removes the WebRTC constructors and `WebTransport` and makes `window.open`
  return null. After the deck loads, a probe looks for those names in the page, a new
  iframe, a `srcdoc` iframe and `window.open`; any name still reachable fails the check before any slide
  runs. The result's `network_blocked` is true only when the `Fetch` block was accepted and
  the probe passed. A canary run against AgentCore Browser in ap-northeast-1
  (`scripts/verify_agentcore_browser_egress.py`) confirmed both: WebRTC was unavailable to
  the slide and `network_blocked` was true. DNS resolution hints (`dns-prefetch`,
  `preconnect`) are not proven blocked there; the canary did not test DNS egress. The runtime role gets `bedrock-agentcore:StartBrowserSession`,
  `StopBrowserSession` and `ConnectBrowserAutomationStream` on the
  `aws.browser.v1` ARN only. A check that is skipped, stopped by a slide that navigates the
  page away (the slide helper logs `pagehide`), or does not finish within
  `min(30 + 3 × slides, 110)` s (starting the browser included; a first start on a fresh
  machine can take tens of seconds) adds a one-line `output.html: Browser check …` warning.
- HTML objects live under `html/` in the deck bucket. No CloudFront behaviour serves
  `html/*` and the CloudFront OAC bucket-policy grant does not include it.
- The API returns S3 presigned URLs on the bucket's regional host (a different origin from
  the Web UI), with `text/html; charset=utf-8`: the in-app view and thumbnails for 900 s in
  `GET /decks/{id}`, and `GET /decks/{id}/html?purpose=print` (900 s, inline, the PDF print
  view) or `purpose=download` (900 s, attachment); any other purpose is a 400. Both go
  through the deck's `read` authorization. No URL of an HTML deck lives longer than 900 s.
- The Web UI plays the deck in an iframe with `sandbox="allow-scripts allow-popups
  allow-popups-to-escape-sandbox"` (no `allow-same-origin`, so it gets an opaque origin; no
  `allow-top-navigation`) and renders thumbnails in `sandbox=""` iframes. The engine gives
  every external link `target="_blank" rel="noopener noreferrer"`; the escape token lets
  the linked site load normally in its new tab, while the deck stays sandboxed.
- Present is a Web UI page, `/present/#<deckId>`, behind the same sign-in as every
  other page (the `(authenticated)` layout). It is for the signed-in reader only: it has no
  link of its own to share, and the deck id in its address is all it carries. The page
  fetches the in-app URL (`GET /decks/{id}`, 900 s) and fetches it again every 10 minutes,
  plays the deck in the same sandboxed iframe as the deck page (filling the window, with
  `allow="fullscreen *"`), and gives it the keys when it loads. The deck already playing
  does not reload for a re-signed URL, so a talk runs past the URL's 15 minutes. The
  speaker view is the Web UI's own (`HtmlSpeakerView`), as on the deck page; the deck's own
  `S` is turned off. The PDF button opens the print view top level from a `print` URL.
- The local Web UI serves `output.html` with `Content-Security-Policy: sandbox allow-scripts
  allow-popups allow-popups-to-escape-sandbox` and thumbnails with
  `Content-Security-Policy: sandbox`, both `nosniff`.
- The Web UI pages carry a Content-Security-Policy of their own, the `web-ui` entry of
  `sdpm/sdpm/engine/html/outer_page_csp.json` (the file that also holds the MCP Apps view's
  policy, below): `frame-src` names only where decks, blocks and thumbnails come from (the
  deck bucket's regional host, through a CloudFront response headers policy on the AWS
  stack; `'self'` in the local Web UI, through `web-ui/next.config.ts`, on every path but
  `/api/`). A `<meta>` policy inside a document has no say over where that document
  navigates, and the sandbox lets a frame navigate itself; the page's `frame-src` refuses
  that navigation, for a deck, a block and a complete document from an import alike, without
  changing the document. `srcdoc` frames are not affected.
- An HTML block of a PPTX slide runs in the slide view the same way: the document the build
  put into the PPTX, stored as `html/{deckId}/block/{slug}_{epoch}_{n}.html` and given to the
  Web UI as a 900 s presigned URL (`blockUrls` in `GET /decks/{id}`), in an iframe with
  `sandbox="allow-scripts"` and `referrerpolicy="no-referrer"` over the block's box. Locally
  `compose/block/` is served with `Content-Security-Policy: sandbox allow-scripts` and
  `nosniff`. The iframe's ground is white, as in PowerPoint.
- The deck viewer of an MCP Apps client runs a block too: the same document, handed to the
  view by `app_action` (`slide_blocks`, after the caller's `read` check on the remote), in a
  `srcdoc` iframe with `sandbox="allow-scripts"` and `referrerpolicy="no-referrer"` inside
  the view's own frame. The block has an opaque origin, so it reads neither the view nor the
  host. It can post messages to both: the view's bridge takes messages only from its parent,
  and a host must take a view's calls only from the view's own frame. A `srcdoc` frame takes the
  policy of the document around it. The view carries a policy of its own, so it holds on every
  host, also one that gives the view none: a `<meta>` right after `<meta charset>`, the
  `mcp-view` entry of `sdpm/sdpm/engine/html/outer_page_csp.json` (`default-src 'none'`,
  inline scripts and styles, `data:` / `blob:` images and media, `data:` fonts,
  `connect-src 'none'`, `frame-src 'none'`, `form-action 'none'`, `base-uri 'none'`).
  So a block loads nothing from the network and cannot send its own frame to another site, a
  complete document from an import included, and the document itself is not changed. A host's
  own policy (the MCP Apps default has no connections, no remote resources and
  `frame-src 'none'`) applies on top. The policy has no `'unsafe-eval'`: a block that calls
  `eval` or `new Function` (PowerPoint was seen running `eval` in a block) gets an `EvalError`
  in the viewer.
- A style's HTML is shown in `srcdoc` frames: on the Web UI's styles page (the cards and a
  style's preview), the deck page's Art direction tab (the gallery, a style's preview, the
  deck's own art direction) and the chat's style picker, and in the MCP Apps style gallery and
  the deck viewer's Art direction tab. A `srcdoc` frame takes the policy of the page around it,
  and the Web UI pages name only `frame-src`. So every style frame's document opens with a
  policy of its own, the `style-frame` entry of `sdpm/sdpm/engine/html/outer_page_csp.json`
  (`default-src 'none'`, `script-src 'none'`, inline styles, `data:` images and fonts,
  `base-uri 'none'`, `form-action 'none'`), as a `<meta>` before the style's first character
  (after a doctype the document starts with, so the style keeps its rendering mode). A policy
  can be added to but never loosened, so nothing in the style undoes it, however its markup is
  written: the frame runs no script and sends no request. `styleFrameDoc`
  (`web-ui/src/deck-surface/ui/styleFrame.ts`, a copy of the entry that a test holds equal)
  puts it in: in the deck surface's `ScaledFrame`, which draws the Art direction tab on the
  Web UI's deck page and in the MCP Apps deck viewer, and in `components/StyleSlidePreview.tsx`
  for the styles page and the chat. The style gallery's frames get it in `bridge.styleSlide`,
  which takes the entry where the view is served. The frames are also sandboxed with no scripts and take no
  pointer events, and the style gallery carries the views' own policy (`mcp-view`) as the deck
  viewer does.

Accepted risks:

- All HTML decks are served from one origin, the deck bucket's regional host. This is
  bounded by reads that each need their own signature, `connect-src 'none'` in every deck,
  and the player iframe's sandbox without `allow-same-origin`, which gives each deck an
  opaque origin.
- An HTML block that came in as a complete document from an import runs as it is, with no
  policy of SDPM's, so it can reach the network from the slide view. A block the build wraps
  carries the network-blocking policy; both run in an opaque origin.
- In the cloud browser check (AgentCore Browser), DNS resolution hints (`dns-prefetch`,
  `preconnect`) are not proven blocked; the egress canary does not test DNS. A slide's
  script could leak a short value through a DNS lookup during the check. Every other
  channel the canary probes is blocked, and a published deck keeps `connect-src 'none'`.

### Text Measurement

The `run_python(measure_slides=[...])` parameter triggers LibreOffice SVG export to measure text bounding boxes,
enabling overflow detection during the Build loop without visual review. Measurement (overflow,
layout bias, invalid layouts) covers only those slugs. The result is the same on both servers:
`measure` (the text report, with a "⚠ Layout issues" section when the judge finds collisions,
overflow or low contrast, and a "⚠ Fonts not found" line when the machine lacks a font the
deck names, since the sizes were then measured in a substitute; `{"error": …}` JSON when
nothing could be measured),
`warnings.layoutBias` and `warnings.build` (the measured pages' build warnings) and
`errors.<slug>.invalidLayout`.

---

## Layer 4: Agent + Web UI

A reference implementation of a full-stack application.

- **Agent** — Strands Agent on Amazon Bedrock AgentCore Runtime, connects to Layer 3 MCP Server. Includes built-in tools: `web_fetch` (URL → Markdown, supports HTML/PDF/images)
- **Web UI** — React + Tailwind CSS + shadcn/ui, deployed via S3 + Amazon CloudFront. Features animated slide preview via SVG compose pipeline
- **API** — Lambda-backed REST API (deck CRUD, file upload, chat history)
- **Auth** — Amazon Cognito User Pool with hosted UI

The agent fetches its role documents through the entry tools (`start_presentation`, `start_composing`, `start_style`) and places them in its system prompt, so the MCP server stays the single source of truth for workflow text. The agent itself has no `start_*` tools. Its `compose_slides` tool runs `check_specs` and then dispatches one composer agent per group it is given, up to 10 at a time. The agent calls it twice: once for the recurring elements pass over all slides, then once for the content groups, which run in parallel.

The agent runs every session on a session runtime (`agent/session_runtime.py`) behind two entries: `/ws`, the Web UI's WebSocket (`prompt`, `steer`, `cancel`, `resume`, `prepare`, `ping`), and `/invocations`, HTTP streaming for Local and external clients. A session keeps its MCP clients, Agent and Memory session manager across turns, with the JWT swapped per turn. While a turn runs the session is working: it holds HealthyBusy on `/ping`, a message sent then is a steer that reaches the running turn and is stored in Memory where it arrived, and every event is numbered so a client that reconnects gets what it missed. Only the stop button, a 60-minute watchdog and SIGTERM stop a turn; a disconnect does not. `compose_slides` runs as a background task of the orchestrator: the call returns at once, the session stays working while the composers write, and the report reaches the orchestrator in a turn the session starts for it when none runs.

---

## Data Flow

### Layer 4 (Full Stack) Data Flow


![data-flow](../assets/data-flow-en.png)

### Slide Generation Steps

1. The user describes the presentation in the chat, with attachments or URLs
2. The agent creates a deck (`init_deck_workspace`, PPTX or HTML)
3. Writes the brief (`specs/brief.md`)
4. Applies a template and a style (`apply_style`, writes `specs/art-direction.html` and `deck.json`)
5. Writes the outline (`specs/outline.md`)
6. Validates the specs (`check_specs`)
7. Composes the slides (`compose_slides`): a recurring elements pass over all slides, then content groups in parallel
8. Reviews the previews (`get_preview`) and dispatches a composer for any slide to change
9. Finalizes the deck (`generate_pptx`), saved to S3 with previews

---

## Authentication and Authorization Model

### JWT Bearer Authentication

spec-driven-presentation-maker integrates with any OIDC-compliant IdP (Identity Provider).

![jwt-auth-flow](../assets/jwt-auth-flow-en.png)

- Amazon Bedrock AgentCore Runtime's `customJwtAuthorizer` validates the JWT
- The JWT `sub` claim is propagated as `user_id` to the application
- By default, CDK creates an Amazon Cognito User Pool (for demo/quick start)
- For external IdPs, set `oidcDiscoveryUrl` and `allowedClients` in `config.yaml`

### Authorization (Role-Based Access Control)

Access is controlled per deck (presentation).

#### Role Resolution Priority

```
1. Is the user the deck creator?     → owner
2. Is the deck set to public?        → viewer
3. None of the above                 → none (access denied)
```

#### Permission Matrix

| Action | owner | viewer | none |
|---|:---:|:---:|:---:|
| read (view deck info) | ✅ | ✅ | — |
| preview (get preview images) | ✅ | ✅ | — |
| edit_slide (edit slides) | ✅ | — | — |
| generate_pptx (generate PPTX) | ✅ | — | — |
| update (update deck info) | ✅ | — | — |
| delete_deck (delete deck) | ✅ | — | — |
| change_visibility (change public setting) | ✅ | — | — |

Authorization logic is centralized in `shared/authz.py`, used by both the API and MCP Server.
To add custom roles (e.g., team-based access), modify the `resolve_role` function.

---

## MCP Tool Reference

### Layer 2 Tools

| Category | Tool | Description |
|----------|------|-------------|
| Prompts | `sdpm-vibe`, `sdpm-spec`, `sdpm-style`, `sdpm-translate` | User-invoked (slash-command) entry points; `vibe` / `spec` set the interaction mode |
| Entry | `start_presentation`, `start_composing`, `start_style` | Role document + what the role reads first (orchestrator, composer, style). `start_composing(mode="pptx"\|"html")` picks the composer document for the deck's output format |
| Workflow | `init_deck_workspace`, `check_specs`, `apply_style`, `analyze_template`, `show_deck` | Create deck workspace (`output_format="pptx"\|"html"`), validate specs, apply style, analyze template. In MCP Apps clients `check_specs` also shows the deck viewer on its Outline tab with the check results, and `show_deck` (listed to MCP Apps clients only) shows it on the Slides tab. The local stdio server adds `note_for_user`, a sentence for the user that names `sdpm open <deck>`, to the `init_deck_workspace` result when the Web UI is installed and the client did not declare MCP Apps |
| Generation | `generate_pptx` | Generate PPTX (local `generate_pptx` refuses HTML decks; `run_python` builds them). Carries `note_for_user` under the same conditions |
| Attachments | `read_attachment`, `import_attachment` | Read an attached file (PDF, DOCX, XLSX, PPTX, text, images) with byte-offset paging; import it into the deck workspace. An sdpm deck directory as the source is copied into the new, empty deck (`deck.json`, `slides/`, `specs/`, `includes/`, `attachments/`) |
| Sandbox | `run_python`, `run_style_python` | Run Python against the deck workspace in a local process (edits, measuring, previews returned as `preview_files`); the style variant for the style workflow. `run_python`'s `translate_extract()` / `translate_apply()` run the translate scripts on the deck it runs in, so translating needs no shell |
| Assets | `search_assets`, `list_templates` | Search icons and images (empty `queries` = listing), list templates |
| References | `list_styles` | Bundled and user styles. For a client that declares MCP Apps, the result shows as a style gallery in the chat; the user's pick comes back as their message |
| References | `list_guides` | Which guides exist for a role and what each one decides. Bundled and user guides in one list, with any invalid entry named and any shadowing loss warned. What a role *must* read is not here: each role document declares it on its own **Read first** line |
| References | `read_guides` | Guides by name, as one text. Design rules, the slide JSON spec (`slide-json-spec`), and anything the user added. Fills to the result budget and names what did not fit |
| Layout | `grid`, `arch_diagram` | CSS Grid coordinate calculation; architecture diagram layout |
| Utility | `code_to_slide` | Code highlighting |

**MCP Apps.** `sdpm.tools.apps` registers the style gallery view (`ui://sdpm/style-gallery-<hash>.html`,
`text/html;profile=mcp-app`) on `list_styles`, and `app_action`, the app-only tool the view calls for
previews. `app_action` is listed only for clients that declare `io.modelcontextprotocol/ui`, in
initialize or in the request's `_meta`; the initialize result declares the extension too. Both servers
register it; the remote reads the user's own styles from S3. A client without MCP Apps gets the same
text result as before.

The deck viewer (`ui://sdpm/deck-viewer-<hash>.html`) hangs on `check_specs`, which opens it on the
Outline tab, and on `show_deck(deck_id)`, which opens it on Slides. It is the Web UI's deck surface
(`web-ui/src/deck-surface/`) inside the view's own outer part (`web-ui/views/deck-viewer/`), built by
`make views` into `sdpm/tools/apps/views/built/deck-viewer.html`: the Brief, Art direction, Outline and
Slides tabs, and the view's controls (reload, settings, fold, full screen). The outer part reads the
deck through `app_action` (`deck`: brief, outline, check result, slide list, `name`, `writable`;
`slide_preview`: one slide as compose SVG parts with their `detail`, the newest
`compose/<slug>_<epoch>.json` with only the defs it references, or a JPEG of the preview image when
there is none; `slide_blocks`; `art_direction`: `specs/art-direction.html` cut into its sample slides
the way `style_previews` cuts a style; `styles`, `templates` and `style_previews` for choosing a
style. `deck` carries a stamp of the art direction and not the file, since the view reads `deck`
again every few seconds: the file's time and size on the Local server, the object's ETag on the
remote), with each server's storage passed in as a `DeckAccess` (`servers/local/deck_access.py`
reads the deck directory, `servers/remote/tools/deck_access.py` reads S3 after the caller's `read`
permission check). Slide comments go through `submit_review`, which writes `reviews/<id>.json` with
`shared/review.py` (the Web UI's review contract, `edit_slide` permission on the remote) and returns
the Web UI's review message; the view passes it to the chat with `ui/message`. An outline edit goes
through `save_outline`, which writes `specs/outline.md`, and the view then passes the edit as a diff
to the chat, as the Web UI does. A chosen style or template is passed to the chat as a sentence.
`show_deck` is listed with `app_action`: only to clients that declare MCP Apps. The `check_specs`
result is unchanged.

`save_outline` writes `specs/outline.md`:
the view passes `deck_id`, `text` and `base` (the outline it loaded) and no path, and gets back
`{bytes, replaced}`, `replaced` saying that the file was no longer `base` when it was overwritten.
The rules are the Web UI's own outline write: text of at most 256 KiB in UTF-8 without NUL (and not
empty, since an argument a view leaves out arrives as the empty string), written as the bytes given
so untouched lines keep their line ends, by a caller who may write to the deck. On the remote that
is the `edit_slide` permission (the deck's owner), and the object key is fixed to
`decks/{deck_id}/specs/outline.md`; on the Local server a deck is a folder that holds a
`deck.json`, the file is that folder's `specs/outline.md`, a `specs` or `outline.md` that is a link
is refused, and the text goes to a temporary file that then replaces the outline. As with
`submit_review`, the Local server's deck is whatever folder holding a `deck.json` the view names,
inside the deck root or not, and the outline keeps its file mode. `styles` and
`templates` return what `list_styles` and `list_templates` list (the caller's own lists on the
remote), cut to `{name, description, kind}`. `deck` carries the deck's `name` and `writable`
(whether the caller may comment and save), and an SVG `slide_preview` carries `detail`, each
component's class, box, changed flag and text length, for a view that draws a slide part by part.
The full list of actions:

| Action | Returns | Writes | Permission on the remote |
|---|---|---|---|
| `style_previews` | Named styles cut into slides | — | Signed-in user |
| `styles`, `templates` | What can be chosen: `{name, description, kind}` | — | Signed-in user (their own lists) |
| `deck` | Brief, outline, check result, slide list, `name`, `writable` | — | `read` |
| `art_direction` | The deck's style, cut into slides | — | `read` |
| `slide_preview` | One slide as SVG parts (with `detail`), else a JPEG | — | `read` |
| `slide_blocks` | One slide's HTML blocks and their boxes | — | `read` |
| `submit_review` | The review id and the chat message | `reviews/<id>.json` | `edit_slide` |
| `save_outline` | `{bytes, replaced}` | `specs/outline.md` | `edit_slide` |
| `open` (Local only) | The opened file or folder name | — (opens it on the user's machine) | Not offered |

A PPTX slide's HTML blocks run in the deck viewer over the slide, as in the Web UI's slide view.
`slide_preview` gives each block's box (`blocks`, fractions of the slide, from the compose payload),
and `slide_blocks` the documents the servers stored beside that payload (`compose/block/` locally,
`html/{deckId}/block/` in S3), found by the payload's own epoch, each with the CRC-32 of its bytes.
The view asks for them only for the slide on its stage and keeps only that slide's, runs each in a
`srcdoc` iframe with `sandbox="allow-scripts"` over its box, and leaves the picture of the block
where the documents are not that payload's, are larger than 4 MB together, or did not arrive as
they were sent (a host may redact strings in a view's call results, and the view then says it is
showing the slide's preview image). A block stops when its slide leaves the stage, another tab
shows or the view is folded away, and starts over on return; full screen leaves it as it was. A
block that was clicked has the keys until the reader clicks outside it.

The slide takes a drag to mark a part of it for a comment only while **Comment** is pressed (the
button over the slide, or C; Escape lets it go), as the Web UI's comment tool does. While it is
pressed the blocks do not take the pointer, so a part of a block is marked like any other part of
the slide and the block keeps the state it was left in. A frame opens a card beside it for the
comment; the comments wait in the tray and go to `submit_review` together with **Request changes**.

Both views are read in Japanese or English, and both offer the reader Default / English / 日本語
(`bridge.setLanguage`; Default is `hostContext.locale`, else `navigator.language`). The deck viewer's
words are the Web UI's: the `deckSurface` and `mcpViews.deckViewer` messages of
`web-ui/messages/{en,ja}.json`, built into the view. The style gallery holds its own words as one
pair per key in its `TEXT` object, with the chrome's words set from there rather than typed into the
markup; `tests/test_mcp_apps_view_text.py` holds the pairs to two filled languages and checks that
no key is asked for without existing and none sits unused. What the deck holds is never translated.

Both views fold away to their header (`bridge.foldable`, which the deck viewer's `host.ts` attaches
to its fold button). MCP Apps has display modes for more room
and none for less, and a host need not offer a way to put a view away, so the view hides everything
under its header and the size it reports (`ui/notifications/size-changed`) becomes the header's: a
host that sizes the frame from that report draws one row. On a host whose frame is fixed, or only
ever grows, folding leaves the space under the header empty rather than giving it back; nothing else
changes. The status line is the one thing kept while folded, because the header's buttons still work
there and their answer belongs somewhere visible; an empty one is hidden, so a folded view with
nothing to report is still one row. The state lasts as long as the view is mounted. In `fullscreen`
the host owns the frame's height, so the button is not offered and a folded view opens.

A view is one document and cannot load a file, so what the views share are files beside them in
`sdpm/tools/apps/views/` that `view_html` puts in at a placeholder comment when it serves a view:
`bridge.js` (the protocol, and the controls every view has: `bridge.foldable`, `bridge.fullScreen`,
`bridge.menu` for the settings, `bridge.styleSlide` for one slide of a style), `icons.svg`, and for
the style gallery `base.css` (the palette, the header row, the buttons, the settings panel, the
scrolling document). The deck viewer is drawn with the deck surface's own Tailwind stylesheet and
takes no `base.css`; `web-ui/views/deck-viewer/host-theme.css` gives the surface's colour names the
host's `--color-*` variables where the host sends them, else the default theme's. The colours come
from `tokens.css`, the default colour theme ([Colour themes](#colour-themes)): `view_html` puts in
only the tokens that view reads (14 colours in each brightness for the gallery, about 1.2 KB; 38 for
the deck viewer, about 3.2 KB), not the file. A view draws the default theme whatever the Web UI's
setting is, and a host that passes its own `--color-*` variables still wins.
`tests/test_mcp_apps_view_look_browser.py` reads the header controls off both rendered views and
holds each control drawn alike; the deck viewer's header is the surface's row of tabs, so its height
is that row's. The full-screen button is the one thing in a view that asks the host for a display
mode.

A view is one height whatever it holds, and is that height from its first frame. The deck viewer's
four tabs are panels stacked in one cell of a grid: the Slides panel keeps its place in the cell while
another tab is shown, drawn but not visible, so the cell is as tall as the Slides tab, and Brief, Art
direction and Outline are stretched to it with their content scrolling inside. Before the deck
arrives the Slides panel's placeholder is as tall, and a deck the reader may comment on keeps the
tray's row under the slide while the tray is empty, so the first comment does not move the view.
Pressing a tab reports no size to the host. Only the Brief shown whole (**Show all**) and the Art
direction on a wide screen are as tall as their content, and the room is given back when the reader
leaves that tab. Nothing in the gallery scrolls inside it in a conversation: below 1024 px it shows
the first two rows of cards (or of one style's slides) and **Show all (n)** under them, which grows
the frame to the rest; from 1024 px it shows every card, and only a full screen scrolls the list
inside the room the host gives. Until there is content, what stands in its room is a ring and a line
while the deck or the styles are on their way (the deck viewer draws its tabs, not yet pressable),
the reason and a way to ask again when they could not be had, a line when there are none. A reload
that fails with a deck on screen leaves the deck and says so. A slide on its way keeps the one
before it on the stage, dimmed.

Inline, a view's own page does not scroll: the host makes the frame as tall as the size the view
reports, and where a scrollbar takes room one left behind made the view 15 px narrower and its slide
8 px shorter. `bridge.js` lets the page scroll only when the frame is still shorter than the content
300 ms after a size was reported (a host with a fixed frame, or a ceiling on it), and in full screen,
where the host owns the height. The size reported is the content's without that scrollbar, also
while the page scrolls: beside it the content is 8 px shorter, and under a ceiling within 8 px of the
view's height the two sizes were reported in turn for as long as the view was open. After a resize of the frame a size report waits behind the messages
already on their way, since a resize is as often as not the host changing the display mode, and the
size measured before the view has heard so is the inline one.

The remote server runs stateless HTTP and keeps no initialize params, so it lists `app_action` and
`show_deck` only to a client that declares MCP Apps in each request's `_meta`
(`io.modelcontextprotocol/clientCapabilities`), which no host in use today sends.
`tools/call` does not check the listing, so the view still loads previews wherever the host passes
its calls through. A host that passes only calls to listed tools shows the remote gallery's cards with
names and descriptions, a "Previews could not be loaded" line, and a working **Use this style**.

### Layer 3 Differences

| Tool | Description |
|------|-------------|
| `get_preview` | Preview images of a deck's slides (remote only) |
| `run_python` | Runs in an Amazon Bedrock AgentCore Code Interpreter sandbox |
| `search_slides` | Semantic slide search; registered only when an Amazon Bedrock Knowledge Base is configured |
| `import_attachment` | Also takes a deck id as its source: copies that deck (S3 to S3) after a read check on it |

### Agent-Level Tools (Layer 4)

| Tool | Description |
|------|-------------|
| `web_fetch` | Fetch a URL and convert to Markdown (supports HTML, PDF, images) |

### Tool Surface Design Notes

Deliberate asymmetries between surfaces — these are design decisions, not gaps:

- **`hearing` is ACP-only (Local) / agent-level (Cloud).** Interactive hearing
  depends on a client-side UI (the ACP session prompt on Local, the Strands
  agent loop on Cloud). Plain MCP has no interaction channel, so `hearing` is
  intentionally not part of the `sdpm.tools` contract — it is a
  transport-specific addition, which the local server is allowed to carry.
- **ACP agents load fixed-role workflows directly.** Each canonical definition in `servers/local/.kiro/acp-agents/` points its `prompt` at `file://../../../../sdpm/references/workflows/<role>.md`, so the role is fixed without embedding or fetching a second copy.
- **The CLI surface is kept even where MCP tools overlap.** The CLI +
  `sdpm/SKILL.md` form the no-MCP adapter (Layer 1). CLI subcommands cost no
  MCP schema tokens and are the only operability for agents without MCP
  support, so overlap with MCP tools is acceptable — they are two adapters
  over the same engine.
- **HTML output mode adds no MCP tool.** `run_python` rebuilds `output.html`
  through `sdpm.api.refresh_html` after every change to an HTML deck, the CLI
  has `generate_html` for the no-MCP path, and on the remote server
  `generate_pptx` finalizes an HTML deck as HTML (see Layer 3).
- **`search_slides` redesign is deferred.** The KB-backed search tool is kept
  as-is on Layer 3; rethinking it (scope, index lifecycle) is a separate
  theme, tracked outside the attachment/tool-cleanup work.

---

## CDK Stack Structure

### Stack Dependencies

![cdk-dependencies](../assets/cdk-dependencies.png)

### Stack Roles

| Stack | Resources | config.yaml Key |
|---|---|---|
| SdpmData | Amazon DynamoDB table, S3 buckets ×2, reference deployment | `stacks.data` |
| SdpmRuntime | Amazon Bedrock AgentCore Runtime + ECR | `stacks.runtime` |
| SdpmAgent | Strands Agent (Amazon Bedrock AgentCore Runtime) | `stacks.agent` |
| SdpmWebUi | S3 + Amazon CloudFront + Amazon API Gateway + Lambda | `stacks.webUi` |
| SdpmAuth | Amazon Cognito User Pool (auto-created when agent or webUi enabled) | (auto) |
| SdpmCloudFrontWaf | AWS WAF WebACL for CloudFront (us-east-1) | `waf.*` |
| SdpmOrg | The organisation pack in `org/` of SdpmData's resource bucket (two BucketDeployments; `deploy.sh` deploys it only with `--stack "SdpmOrg --exclusively"`, [Organisation pack](org-pack.md#aws-stack)) | `org.dir` |

---

## Deployment Patterns

Select which stacks to enable in `config.yaml` for incremental deployment.

### Pattern 1: MCP server only (Layer 3)

Minimum deployment. Connect directly from MCP clients. Slide previews are built in the MCP
server container, so agents can review slides visually. One-Click Deploy calls this
`layer3`.

### Pattern 2: Full stack (Layer 4)

Complete deployment including the Web UI. Create slides through the browser chat.
One-Click Deploy calls this `layer4`.

For `config.yaml` examples and deployment instructions, see the [Developer guide — Remote MCP server](developer-guide.md#remote-mcp-server-aws).

---

## Related Documents

- [Getting Started](getting-started.md) — install and use SDPM (AI agent, Web UI, HTML decks)
- [Developer guide](developer-guide.md) — checkout setup and CDK deployment
- [Security](security.md) — what the AWS stack sets up and what to review
- [Custom Templates](custom-template.md) — Adding templates and assets
- [Organisation pack](org-pack.md) — The pack's format, checks and deployment
- [Connecting Agents](add-to-gateway.md) — MCP client connection guide
