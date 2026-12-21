[English](custom-template.md) | [日本語](../ja/custom-template.md)

# Custom Templates, Styles, and Assets

spec-driven-presentation-maker works with any `.pptx` file as a template.
It automatically analyzes the template's layouts, colors, fonts, and placeholders — no manual configuration needed.

Beyond templates, three other resource types can be customized per-user:

- **Templates** (`.pptx`) — slide masters
- **Styles** (`.html`) — design guides used by the agent
- **Assets** (images such as `.svg`, `.png`) — icons, logos, illustrations
- **Config** (`config.json`) — output directory, extra asset sources, etc.

All four support user-local placement so your customizations survive
`pip install --upgrade` or a repository re-clone.

To give everyone in an organisation the same templates, styles, colour themes and assets, put
them in an [organisation pack](org-pack.md): one folder, installed on each machine in Local mode
or deployed once on the AWS stack.

---

## How Template Analysis Works

When you call `analyze_template`, the engine inspects the .pptx file and extracts:

- **Slide layouts** — Name, dimensions, placeholder positions and sizes
- **Theme colors** — Background, accent colors, text colors
- **Fonts** — Heading and body fonts
- **Placeholders** — Title, body, footer with exact coordinates

The agent uses this information to place elements precisely within the template's design system.

### HTML decks

HTML decks (`deck.json` `outputFormat: "html"`) use the same `.pptx` templates. The engine
converts a template into a `theme.css` (canvas size, theme colors, fonts, placeholder
positions and text styles), a `template.json` (layouts, placeholders, slide-number and footer
chrome) and one SVG per layout for the decorations the master and layouts draw (logos,
bands, background art). The result is cached by the template's content hash under
`sdpm/.cache/template-html/`, so editing the `.pptx` triggers a fresh conversion. Rendering
the decorations needs LibreOffice and poppler; without them the structure still converts
and the build reports the missing tools once. A template that draws nothing besides its
placeholders (such as the bundled `blank-light` / `blank-dark`) never needs them.

---

## Creating a Template

Design your template in PowerPoint, Google Slides, or Keynote (export as .pptx):

1. **Define slide layouts** — At minimum, create:
   - A title slide layout
   - A content slide layout (title placeholder + body area)
   - A section divider layout (optional)
   - A blank layout (for custom designs)

2. **Set theme colors** — Define your brand colors in the slide master's color theme. The agent reads these and uses them consistently.

3. **Set fonts** — Define heading and body fonts in the slide master. The agent extracts these automatically.

4. **Keep it clean** — Remove sample content from layouts. The agent works with placeholder positions, not sample text.

5. **Add layout instructions via speaker notes** — Write usage instructions in the speaker notes of each layout's sample slide. The agent reads these when analyzing the template and follows them when building slides with that layout.

   Examples:
   - "Use this layout for two-column comparisons"
   - "Place images on the right side only"
   - "Title should be kept to one line"

### Tips

- Use descriptive layout names (e.g., "Content with Image", "Two Column") — the agent reads these names
- Ensure background-to-text color contrast ratio of at least 4.5:1
- Test your template by running `analyze_template` and reviewing the output

### Slide size (aspect ratio)

Any slide size works — 16:9, 4:3, 16:10, and other ratios are all supported.
The engine derives the drawing canvas from your template's actual dimensions.

The coordinate system is **1920 px wide, with height following the aspect ratio**:

| Template slide size | Canvas in slide JSON |
|---|---|
| 16:9 (13.33 × 7.5 in) | 1920 × 1080 px |
| 4:3 (10 × 7.5 in) | 1920 × 1440 px |
| 16:10 | 1920 × 1200 px |

`analyze_template` reports the canvas size as `slide_size`, and the agent records
it in `deck.json` as `slideSize` so that slide composition uses the full canvas.

Known limitations for non-16:9 templates:

- **Architecture diagram boxes** — fixed in #285. Box auto-height is now
  calibrated using `slideSize.ptPerPx` (the pt-to-px conversion rate reported
  by `analyze_template` and stored in `deck.json`). Explicit `box.height` is
  still accepted for manual fine-tuning.
- **Style demos** — the bundled style gallery HTML files use a fixed 16:9 canvas.
  This does not affect generated slides (only the design tokens are consumed).
- **Deck list thumbnails** — the Web UI deck list crops thumbnails to a fixed
  ratio so that card heights stay aligned in the grid. Slide previews
  (workspace, carousel) follow the real aspect ratio.

---

## Analyzing a Template

### Layer 1 (CLI)

```bash
# Layouts with their placeholders, theme colors and fonts
uv run python3 scripts/pptx_builder.py analyze_template my-template.pptx
```

### Layer 2 (MCP)

The agent calls `analyze_template` automatically during the design phase. You can also ask directly:

> "Analyze the template and show me the available layouts"

### Layer 3 (Remote)

Templates are stored in S3 (DynamoDB caches their metadata). The agent calls `list_templates` to see available templates, then `analyze_template` with the selected template ID.

---

## Registering a Template

### Layer 2 (Local MCP)

Place your .pptx file anywhere accessible and specify the path when initializing:

```json
{
  "tool": "init_deck_workspace",
  "arguments": {
    "name": "My Deck"
  }
}
```

Or simply tell the agent: "Use my-template.pptx for this presentation."

Place templates in `<user-config>/templates/` (see **User-local templates** below) to have
them appear in `list_templates` automatically. `sdpm/templates/` holds the bundled ones; in
an installed SDPM it is part of `~/.sdpm/checkout`, which `sdpm update` manages, so keep your
own templates out of it.

Included sample templates:

```
sdpm/templates/
├── blank-dark.pptx
└── blank-light.pptx
```

#### User-local templates

Custom templates can also be placed outside the package, so they survive a
`pip install --upgrade` or a re-clone of the repository. Kiro CLI / `pptx_builder.py`
searches the following locations in order and merges the results in
`list_templates`:

1. Directories listed in `$SDPM_TEMPLATES_DIR` (platform path separator: `:` on Unix, `;` on Windows — same semantics as `PATH`)
2. `<user-config>/templates/` — see **User-local directory layout** below
3. The [organisation pack](org-pack.md)'s `templates/`, when there is one (installed, or the folder `org_dir` names)
4. `sdpm/templates/` (package-bundled)

A user-local template shadows a bundled one with the same file name, which
makes it easy to override sample templates without editing the repository. The Web UI does
not save a template of your own under a name the organisation pack uses.

#### User-local directory layout

The user-local base directory is platform-aware:

| Platform | Location |
|----------|----------|
| macOS / Linux | `$XDG_CONFIG_HOME/sdpm/` (default: `~/.config/sdpm/`) |
| Windows | `%APPDATA%/sdpm/` (default: `C:\Users\<you>\AppData\Roaming\sdpm\`) |

Layout:

```
<user-config>/sdpm/
├── templates/          # User-local .pptx templates
├── styles/             # User-local style HTMLs (see "Custom Styles" below)
├── prompts/            # Prompt presets from the Web UI (one JSON file each)
├── assets/             # User-local asset sources (see "Custom Assets" below)
│   └── my-company/
│       ├── manifest.json
│       └── logo.svg
└── config.json         # Per-user config overrides (output_dir, extra_sources, …)
```

None of these paths exist by default — create only what you need
(`mkdir -p ~/.config/sdpm/styles` etc.).

### Layer 3 (Remote MCP)

A template for everyone in your deployment goes in the
[organisation pack](org-pack.md)'s `templates/` (`<name>.pptx`, with an optional
`<name>.md` description), deployed with
`bash scripts/deploy.sh --stack "SdpmOrg --exclusively"`. Each user uploads templates of
their own on the Web UI's Templates page. `scripts/upload_template.py` was removed: the
templates it uploaded were replaced by the next SdpmData deploy.

In the cloud Web UI, each user can add a private note to built-in, organisation and user
templates from the Templates page. The agent considers these notes—including intended use cases, preferences, and default-use requests—when proposing or selecting a template.
The local Web UI offers the same notes. Builtin-template notes are stored in
`state.json` under `builtin_template_notes` (`~/.config/sdpm/state.json` on macOS/Linux,
`%APPDATA%/sdpm/state.json` on Windows), where the CLI and the local MCP server read them too.

---

## Custom Styles

A style is one short HTML file. Its `:root` tokens (colours, `--fs-*` font sizes, geometry)
are machine-read by `apply_style` and the build-time lint. Four frame comments (cover,
content, divider, closing) say what every slide of that kind repeats, and one paragraph of
rules says what makes the style recognisable: surfaces, borders, how colour is spent, title
grammar. A style carries the look; how many things a slide holds and how they are arranged is
left to the composer. Composers read the file as `specs/art-direction.html` and build every
slide type from those parts. The file's one slide is a style tile — the colours, type, parts,
chart marks and icons on one sheet — and is what the gallery shows. The orchestrator reads the
frames and rules before writing the outline. The format and token contract are
defined in the `style` workflow (returned by `start_style()`).

### Bundled styles

Bundled styles come in two tiers, plus two styles written for Japanese decks. The **orthodox** tier is for when you do not want to
think about looks: any subject, any audience, light or dark. The **concept** tier is
chosen by look — each style commits to one visual idea and states how far it may be
pushed. Purpose-specific structure (how a lesson or a workshop deck is organised) belongs
to the outline, not the style, so any concept style can carry any kind of deck.

**Orthodox — pick one of these when in doubt**

| Style | Built for | Look |
|---|---|---|
| `report` | Documents read alone; numbers, tables and findings first | White, serif findings, one deep-green accent, tables and small multiples, greyscale-safe |
| `briefing` | Decks spoken to a room, re-read afterwards | Dark, one teal accent, noun-phrase titles with a topic sentence, header bands and rules instead of cards |
| `aws-dark` / `aws-light` | Decks about AWS services, architectures and cost — talks/demos (dark) or documents/print (light) | Squid Ink or white ground, official service-category colours for identification, official icons, one Smile Orange emphasis |

**Concept — choose by look**

| Style | Idea | Look |
|---|---|---|
| `neo-brutalist` | Blunt hierarchy over polish; "zero apology" | Cream ground, 6px black borders, hard 12px offset shadows, flat primary fills, uppercase labels, square corners |
| `typographic` | Type is the image; one beat per slide | White, display type at 384px that bleeds off the left edge, focus stacks in black and light grey, one red word or number at most, no shapes or rules at all |
| `signal` | Warning-sign vocabulary; one thing is highlighted | Near-black, one safety-yellow panel per slide, upright ultra-bold headlines, huge numerals, monospaced metadata, one hazard stripe |
| `racing` | Momentum; every slide hands off to the next | Near-black, italic condensed headlines, blue-violet-red top stripe, thin white speed lines, one red element |
| `bento` | One fact per tile; modular product-story rhythm | Soft grey ground, white rounded tiles (20px) on a 24px grid, exactly one dark tile and at most one blue accent tile per slide, faint shadow |
| `newspaper` | Broadsheet; the deck is meant to be read | Aged paper, near-black serif headlines, 3px masthead rule and 1px hairlines, 2–3 justified columns, drop cap, one red figure or rule |
| `swiss-poster` | One red geometric shape anchors the page | White, black type at poster sizes that never bleeds, exactly one red circle / bar / band / square (may bleed), 1–2 grid lines, a vertical label |
| `duotone` | One hard edge, two fields: claim on one, evidence on the other | Near-black and vivid orange, 50/50 or 33/67 split (vertical or horizontal); near-black type on orange, white and orange type on near-black, grey only for meta; shape bar charts with one white bar |
| `agent-spectrum` | Made to be watched (screen recordings, animated previews, README stills); colour only tells the parts of a figure apart | Flat near-black ground, light type, five builder colours (blue, teal, violet, amber, pink) always in that order, a five-segment stripe on every slide, monospaced labels and tags, dashed region frames; no gradients, glow or shadows |
| `prism-dark` | The gradient is a pointer: it marks the one thing the title is talking about, everything else is flat | Near-black ground, one violet-to-pink gradient used as gradient text on the key figure, a 4px outline + one filled pill on the chosen card, or one gradient bar; a 40px gradient bar down the left edge is the only constant. No gradient panels, no blur or glow |
| `prism-light` | Same rule set as `prism-dark` for lit rooms and print | White ground, near-black type, flat white cards with 1px borders, the same violet-to-pink gradient in the same pointer roles |
| `aws-console` | The deck is an AWS Management Console screen; every piece of chrome carries deck information | Two dark header bands (aws wordmark, search box showing the deck title and slide index, notification badge = open actions, date and presenter where region and account sit; a favourites row of numbered section chips with the current section lit) over a white toolbar; page title with an Info link and an outline + orange button pair; white 2px-bordered containers with drag handle, Info, kebab and resize handle; blue links and blue metrics; three fixed status colours; dense 56px rows, no prose |

**Japanese — sample text and title grammar in Japanese**

| Style | Built for | Look |
|---|---|---|
| `gradient-card` | Technical walkthroughs on a shared screen, where the listener follows one item at a time | Black ground, rules, bands, round icon nodes and connectors; a thin blue-to-violet gradient on lines and node rims; outlines only around things with a boundary, one magenta outline for the subject; noun-phrase titles with a lead sentence |
| `mono-blue` | Internal and customer briefings shown once, then read alone as the reference copy | White ground, monotone ink, dark-slate numbered markers and outlined cards, sentence titles ending in です/ます, a grey takeaway band on every slide, exactly one blue outline or pale-blue zone |

### User-local styles

Use the `style` workflow (agent-driven) to generate a new style HTML.
The workflow writes to `<user-config>/styles/{name}.html` — i.e.
`~/.config/sdpm/styles/` on macOS/Linux or `%APPDATA%/sdpm/styles/` on Windows.

You can also copy an existing style manually:

```bash
mkdir -p ~/.config/sdpm/styles
cp sdpm/references/examples/styles/report.html \
   ~/.config/sdpm/styles/my-style.html
```

Search order (first match wins on same file name):

1. Directories listed in `$SDPM_STYLES_DIR` (platform path separator, like `PATH`)
2. `<user-config>/styles/`
3. The [organisation pack](org-pack.md)'s `styles/`, when there is one (installed, or the folder `org_dir` names)
4. `sdpm/references/examples/styles/` (package-bundled samples)

`list_styles` (the MCP tool and the CLI command) scans all of these locations and
returns them in a single list; in a client that shows MCP Apps, the tool's result
appears as a style gallery in the chat. User-local styles
shadow bundled ones of the same name so you can override samples without
touching the repository. A bundled or organisation style or template you hide on the Web
UI's Styles or Templates page is left out of these lists (and of the agents' lists) until you
show it again there; it still works by name.

---

### User-local guides

Guides are the documents the roles read: the slide format, the design rules, how to pick
a story line, how to write a slide's notes, what a finished slide owes. Yours join the same collection as the bundled
ones, so you can add a guide of your own or replace a bundled one for yourself.

Write to `<user-config>/guides/{name}.md` — i.e. `~/.config/sdpm/guides/` on macOS/Linux
or `%APPDATA%/sdpm/guides/` on Windows:

```bash
mkdir -p ~/.config/sdpm/guides
cat > ~/.config/sdpm/guides/house-style.md <<'EOF'
---
description: "Read when the deck is for an external audience — our wording rules"
tags: [orchestrator, composer]
---

# House style

- Spell out a number's unit on first use.
EOF
```

Search order (first match wins on same file name):

1. Directories listed in `$SDPM_GUIDES_DIR` (platform path separator, like `PATH`)
2. `<user-config>/guides/`
3. `sdpm/references/guides/` (package-bundled)

`list_guides` scans all three and returns **two blocks**: `user_guides` first, then
`bundled_guides`. A role can therefore tell your guides from the project's at a glance,
which matters because yours are the only ones no role document can name. An entry carries
no `source` field — the block it is in says whose guide it is.

A guide of yours shadows the bundled guide of the same name, for you and for nobody else,
and then appears once, in your block. Four names are reserved and cannot be shadowed:
`deck-json-spec`, `slide-html-spec`, `slide-json-spec` and `verify` — the deck and slide
formats, and the checks. Those are what the role documents say a guide of your own does not
override, and resolution is user-first for reading as well as for listing, so without the
reservation a copy of one could outrank every later correction to it with nothing reported.
Taking one is refused on write and reported as `reserved-name` in the listing.

On the AWS stack the same collection is served from `user-guides/{user}/` through
`GET /guides`, `POST /guides/user`, `DELETE /guides/user/<name>` and
`PATCH /guides/user/<name>`, and the Web UI writes there.

#### The frontmatter

The frontmatter is the contract. How it is read:

- The block must open on the file's first line, as `---`, and close with `---`.
- Keys are `key: value`, one per line. A nested key, an indented continuation or a
  missing value makes the guide invalid.
- **An unrecognised key is an error, not ignored.** If you have used a tool that skips
  keys it does not know, this one does the opposite, so a typo is reported instead of
  silently doing nothing.

| Field | Required | Description |
|---|---|---|
| `description` | yes | What the guide decides, and when to read it. This is what a role matches against when choosing whether to read it, so it has to say both. At most 400 characters. |
| `tags` | yes | Which roles can see the guide, as `[a, b]`. Closed vocabulary: `orchestrator`, `composer`, `composer-pptx`, `composer-html`, `style`, `translate`, `management`. A tag outside it makes the guide invalid. |

There is no third key. In particular there is no way to mark a guide mandatory: what a role
must read is named in its own workflow document, which a guide cannot replace. A file
carrying `always` is reported as an unrecognised key.

A guide's text is capped at 24,000 bytes, because it has to arrive in one `read_guides`
result. Past that budget the client files the result away and hands the model only its
ends, so a guide nobody can read in one call would be accepted and then lost.

#### When a role reads your guide

`tags` decide which roles see it at all; the `description` decides whether they read it.

| Tagged for the role | What the role does |
|---|---|
| yes | Listed in that role's `user_guides` block, with your `description`. The role reads it when the description says it applies — so write the condition into that line, not just the subject |
| no | Not listed for that role at all. `tags` is the only thing that decides this |

The roles and the tags they carry: orchestrator → `orchestrator`; PPTX composer →
`composer`, `composer-pptx`; HTML composer → `composer`, `composer-html`; style → `style`.
`translate` marks a guide for translating a deck: translating is an edit the orchestrator
makes, and the bundled `translate` guide has it read `list_guides("translate")`, where yours
is listed. `management` is for guides about sdpm itself, which no role's workflow document
names.

Where your guide disagrees with a bundled one about wording, structure or look, the role
documents tell the role to follow yours — that is what your guides are for. They do not
override the slide format (a field, a structure, a limit the build enforces) or `verify`'s
checks: those are not preferences, and no guide makes an invalid slide valid.

Taking a bundled guide's name replaces what it says, for you. Every later change the project
makes to that guide then stops reaching you, and nothing reports it — the right trade only
when you want the bundled text gone. What does **not** freeze is the set of guides: it is
recomputed from all three directories on every call, so a guide the project adds later still
arrives whatever you have replaced.

#### When a guide is refused

An invalid guide is never silently dropped. It is left out of the collection and reported
in `list_guides` under `invalid`, as the file's path and the first thing wrong with it —
one of `name`, `frontmatter`, `unknown-key`, `description`, `tags`, `tag-value` or
`size`. A write through `POST /guides/user` is refused with the same cause.

Shadowing a bundled guide is reported too, when it loses something. If you take a bundled
guide's name and your version drops one of its tags, `list_guides` says so under
`warnings`: a role that reached that guide through the dropped tag no longer finds it in
its listing. What it loses is discovery, not the guide — a role whose **Read first** line
names it still reads your version, because `read_guides` resolves by name. Replacing a
bundled guide with your own wording, keeping its tags, is the point of the feature and says
nothing.

#### If your guide is not being read

1. Check `list_guides` for it. If it is under `invalid`, the cause is named there.
2. If it is listed but the role never reads it, the `description` is doing the deciding.
   Say when to read it, not only what it covers — "Read when the deck's language is
   Japanese — …" rather than "Japanese writing".
3. Check it is tagged for that role, in the table above. A guide the role cannot see is
   never read however its description reads.
4. If the role should read it on every deck, say so in the `description` as a plain
   instruction — there is no flag that forces it, by design: what a role must read is
   named in its workflow document.

The bundled `writing-a-guide` guide covers the rest: when one guide should become two,
which tags to set, how a guide of yours gets read, and how to bring in a document you
already have. Read it with `read_guides(["writing-a-guide"])`.

---

### Built-in Asset Sources

spec-driven-presentation-maker includes download scripts for three icon sets:

```bash
# AWS Architecture Icons
uv run python3 scripts/download_aws_icons.py

# Material Symbols (Google)
uv run python3 scripts/download_material_icons.py

# Lucide
uv run python3 scripts/download_lucide_icons.py
```

Icons are stored in `sdpm/assets/` with a `manifest.json` per source:

```
sdpm/assets/
├── config.json          # Optional: user settings (gitignored, see config.example.json)
├── config.example.json  # Example config (git-managed)
├── aws/
│   ├── manifest.json    # sdpm-assets/2, see below
│   └── *.svg
├── material/
│   ├── manifest.json
│   └── *.svg
└── lucide/
    ├── manifest.json
    ├── LICENSE.txt      # Lucide's licence (ISC; the icons derived from Feather: MIT)
    └── *.svg
```

| Source | Icons | Licence |
|---|---|---|
| `aws` | AWS Architecture Icons | AWS's terms (aws.amazon.com/architecture/icons) |
| `material` | Material Symbols (outlined, weight 400) | Apache-2.0 |
| `lucide` | Lucide line icons | ISC; the icons derived from Feather MIT (`lucide/LICENSE.txt`) |

The download scripts write each catalog with the importer for that vendor
(`sdpm.knowledge.assets.importers`). The AWS importer sets `background` from AWS's own
`_Dark` / `_Light` file naming, which marks the background an icon is drawn for, and tags
each icon with the category folder it comes from. The Material importer tags each icon with
its Material Symbols category, read from the Google Fonts metadata. Each catalog's top-level
`attrs` records the import (`attrs.sdpm.importer`, the importer's version); a catalog
without the current version is re-installed on the next start.

When the Google Fonts metadata cannot be fetched, the Material icons are installed without
categories and the failure is recorded in the manifest's `attrs.material.categories.error`.
Run the Material download script again to fetch them.

The Lucide importer takes the icons of a fixed Lucide release (the tag and its commit in
`importers/lucide.py`; the import stops when the tag points elsewhere) and copies the SVGs
unchanged. Each icon is tagged with its Lucide categories; its aliases are the earlier names
Lucide records for it, after the key, so the label stays the key. Lucide's own keywords are
not used. The catalog carries Lucide's licence as `LICENSE.txt`: the set is ISC (the
manifest's `license`), and the icons Lucide lists as derived from Feather carry `license:
"MIT"` and the MIT copyright line.

A built-in source that is missing while another one is installed is installed on the next
start or `sdpm update`, so a new built-in source reaches existing installs; the source switch
on the Assets page hides one you do not want. When a name is in more than one built-in
source, a reference by name only and equal search results take the source that was built in
first (`aws`, `material`, then `lucide`).

#### The manifest format (`sdpm-assets/2`)

A `manifest.json` names its format and keeps its assets under their reference keys:

```json
{
  "$schema": "https://raw.githubusercontent.com/aws-samples/sample-spec-driven-presentation-maker/main/sdpm/sdpm/knowledge/assets/sdpm-assets-2.schema.json",
  "format": "sdpm-assets/2",
  "source": "my-company",
  "kind": "logo",
  "assets": {
    "logo": {"file": "logo.svg", "aliases": ["Company logo"], "tags": ["brand"], "background": "light"},
    "logo-white": {"file": "logo-white.svg", "aliases": ["Company logo (white)"], "background": "dark"}
  }
}
```

The key under `assets` is what a slide refers to (`assets:my-company/logo`); it is separate
from the file name. At the top level, `source`, `description`, `license`, `kind`, `recolor`
and `attrs` are optional; `kind` and `recolor` are defaults for every item, and `attrs` holds
the source's own values by namespace (the built-in catalogs keep their import record there).
Each item has:

| Field | Meaning |
|---|---|
| key (property name) | The reference key: up to 200 characters, `/` allowed between parts, no `:` or `\`, not ending in an image extension |
| `file` (required) | Path of the file, relative to the manifest |
| `aliases` | Names people use for the asset (abbreviations, former names), up to 200 characters each; the first is the label shown for the asset, the key when there is none. Query words match them; they are not references |
| `description` | What the agent reads when it searches: what the asset shows and when to use it |
| `tags` | Categories of the asset. `search_assets`' `tag_filter` selects by them; query words do not match them |
| `kind` | `icon`, `logo`, `photo`, `illustration` or `diagram`. `search_assets`' `kind_filter` matches it |
| `background` | The background the asset is drawn for: `dark`, `light`, or `both` (made for either). Leave it out when it is not decided |
| `aspectRatio` | Width / height; 1 when absent |
| `recolor` | `false` keeps the builder from recolouring the asset to the theme |
| `license` | SPDX licence expression |
| `creditText` | Credit line that has to be shown |
| `copyrightHolder` | Copyright holder |
| `attrs` | Values of the vendor's own, by namespace. `attrs.<source>.type` shows in `search_assets` results as `type` |

The full rules are in the JSON Schema,
[`sdpm/sdpm/knowledge/assets/sdpm-assets-2.schema.json`](../../sdpm/sdpm/knowledge/assets/sdpm-assets-2.schema.json).
An item the engine cannot read (a bad key or file) is skipped with a warning.

Earlier manifests (a list, `{"icons": [...]}` or `{"assets": [...]}`, the reference key being
the file name without its extension) are still read. An item's `name` (else its file name)
becomes its first alias when it differs from the key, and its `tags` stay tags, so
`tag_filter` selects by them and query words do not match them. They have no `kind` or
`background`, so `search_assets`' `theme_filter` does not narrow them.

### Referencing Assets in Slides

```json
{
  "type": "image",
  "src": "assets:aws/Lambda",
  "x": 100, "y": 200, "width": 64, "height": 64
}
```

Reference formats:
- `assets:{source}/{key}` — From a specific source (e.g., `assets:aws/Lambda`)
- `icons:{name}` — Search by name only (backward compatible). A bare name looks in
  `extra_sources`, the built-in sources and hand-placed sources, never in sources made on
  the Web UI's Assets page (see **Priority order**)

### The Assets page (Web UI)

The Web UI's **Assets** page (both Local mode and the AWS stack) is where you add your own
logos, icons and images and see what the agent can use:

- **Sources** are listed on the left: your own, the **Standard** ones (the
  [organisation pack](org-pack.md)'s and the built-in ones) and, in Local mode, the
  hand-placed ones (**External**). Pick one to see its assets; pick an asset to see it on a
  light, dark or checkerboard background and copy its reference (`assets:<source>/<key>`).
- **What the agent finds** runs the same search as the agent's `search_assets`.
- **Add assets** opens a large dialog: drop files, folders or ZIP files on it, choose them,
  or paste an image. Dropping on the page (or pasting) opens the dialog with the files
  already in it. Each SVG, PNG or JPEG of up to 5 MB (500 files per import) shows as a tile;
  other files stay dimmed at the end and are not saved, and a file with the same bytes as an
  earlier one says so under its name. Everything goes to one destination: one of your
  sources, or a new source named on the spot (a dropped folder whose name already follows
  the source rule is proposed as one). The folder's name (and each sub folder's, except a
  kind word) becomes a tag of every file from it; it shows once next to the destination and
  can be taken off. An sdpm `manifest.json` at the top of the folder supplies names, keys,
  tags and descriptions.
- File names stay as the first alias, the label shown, Japanese ones included; the agent
  searches them too.
  The reference key (`assets:<source>/<key>`) is made when you save: a name written only in
  ASCII characters (letters, digits, spaces and symbols) with at least one letter becomes its
  key, lowercased, with every other run of characters turned into `-` (`logo_final(2)` →
  `logo_final-2`). Any other name (`2026`, a Japanese name) gets `asset-<n>`, numbered on from the largest `asset-<n>` of the destination in the order the
  files arrived, and a key that is already taken gets `-2`. Opening a file shows its key.
- Select tiles (Shift for a range, ⌘A / Ctrl+A or **Select all** for everything) and the bar
  at the bottom names them from a pattern (`office-{number}`), sets the kind or the
  background in one click, adds tags or leaves them out. Open one file to name it from the
  keyboard: Enter saves the name and goes to the next file. Tag suggestions come from the
  destination's tags and the tags of this import; typing a kind or background word offers
  that value instead.
- After saving, one line on the page says how many were added and, in red, how many could
  not be, with the reasons on request and **Add again** when saving again can fix them. An
  SVG with scripts (or CSS that cannot be cleaned) is refused; comments, metadata, external
  images and external CSS references are removed, and the line lists the SVGs that look
  different after that with a before / after view.
- The description is what the agent reads when it searches, so say what the asset shows
  and when to use it.
- The kind (icon, logo, photo, illustration, diagram) and the intended background can be set
  in the dialog, for one file or for the selected files, and in the detail panel of an asset of
  your own. The background has two buttons, dark and light, that you press on their own:
  both pressed means the asset is made for either background, neither means not set.
  `search_assets`' `theme_filter` follows the background: `dark` finds assets for dark and
  for both backgrounds, `light` likewise, and assets without a background are always found.
- Every source has a switch. A disabled source leaves the agent's search; decks that
  already use its assets keep showing them.
- Assets of your own sources can get a new reference key, new tags, or be deleted. Changing
  the key or deleting an asset breaks the decks that use its old reference. Standard and
  hand-placed sources are view-only here.

Names (aliases) are free text up to 200 characters. Reference keys use 1-64 lowercase letters,
digits, `-` or `_`; source names 1-32 lowercase letters,
digits or `-`. Built-in source names, the organisation pack's source names and a few route
words (`items`, `names`, `tags`, `search`, `sources`, ...) are reserved.

Where the assets live:

- **Local mode:** `<user-config>/assets/<source>/` with a `manifest.json` marked
  `"managedBy": "sdpm"`. The Web UI writes these sources; leave them to it. Disabled sources
  are listed in `<user-config>/state.json` as `disabled_asset_sources`.
- **AWS stack:** per user in the pptx bucket (`user-assets/{userId}/...`) and the DynamoDB
  table; each user sees only their own assets. The agent's builds copy the assets a deck
  refers to.

### Adding Custom Asset Sources

There are two ways to add a custom asset source (e.g. your company logos):

#### Option A — Drop-in under `<user-config>/assets/` (auto-discovered)

Place the source directory under the user-local assets path. It is automatically
scanned at runtime — no config changes required. A hand-placed source (its
`manifest.json` has no `managedBy` key) shows on the Assets page as **External**: you can
view it and switch it on or off there, and edit it only by hand:

```
~/.config/sdpm/assets/my-company/     # (Windows: %APPDATA%/sdpm/assets/my-company/)
├── manifest.json
└── logo.svg
```

`manifest.json` follows the built-in format (see **The manifest format** above):

```json
{
  "format": "sdpm-assets/2",
  "source": "my-company",
  "assets": {
    "logo": {"file": "logo.svg", "aliases": ["my-logo"], "tags": ["brand"], "kind": "logo"}
  }
}
```

Reference in `slides.json`:

```json
{ "type": "image", "src": "assets:my-company/logo", "x": 100, "y": 200, "width": 64, "height": 64 }
```

#### Option B — Explicit registration via `config.json`

Use this when the files live anywhere on disk (e.g. a shared network drive),
or when you want to point at an existing directory without moving it:

```json
{
  "extra_sources": [
    {
      "source": "mybrand",
      "manifest": "/path/to/my-icons/manifest.json",
      "files_dir": "/path/to/my-icons/"
    }
  ]
}
```

Save as `<user-config>/config.json` (see **User config** below).

### Priority order

A reference with its source (`assets:<source>/<key>`) is looked up by layer when more than one
layer has a source of that name: your own sources (`extra_sources`, hand-placed and Assets page
ones) first, then the [organisation pack](org-pack.md)'s, then the built-in ones. When the key
is not in the first, the next one is tried.

A reference by name only (`icons:logo`, `assets:logo`, `logo`) takes the first source in this
order that has the name:

1. `extra_sources` from `config.json` — explicit override
2. `sdpm/assets/` — built-in sources (aws, material, lucide)
3. Legacy `icons/` directory (only if present)
4. The organisation pack's sources
5. `<user-config>/assets/` — hand-placed user-local sources

It skips the sources made on the Assets page, so an asset you add there never takes over a
built-in name: refer to it as `assets:<source>/<key>`. Hand-placed user-local sources still
resolve bare names that no other source has. Registering a built-in name in `extra_sources` is
an intentional way to replace a bundled icon with your own.

A source in `disabled_asset_sources` (`<user-config>/state.json`, written by the Assets
page's switch) is left out of `search_assets` and the source list the agent reads. It still
resolves, so existing decks keep their assets.

---

## User config

Per-user configuration lives in `<user-config>/config.json` (that is,
`~/.config/sdpm/config.json` on macOS/Linux or `%APPDATA%/sdpm/config.json`
on Windows). The file is optional; missing keys fall back to defaults.

Full schema with defaults:

```json
{
  "output_dir": "~/Documents/SDPM-Presentations",
  "extra_sources": [],
  "org_dir": ""
}
```

- `output_dir` — Deck root: where the CLI and the MCP servers write decks and generated
  PPTX files, and where the Local Web UI lists them. Supports `~` expansion; empty means
  the default. `$SDPM_DECK_ROOT`, then `$SDPM_OUTPUT_DIR`, override it.
- `extra_sources` — Additional asset manifests (see **Option B** above).
- `org_dir` — The full path of an organisation pack folder to read instead of the installed
  pack, for the people who keep the pack in a working copy
  ([Organisation pack](org-pack.md#a-pack-folder-you-keep-org_dir)). Empty means not set.

The previously-shipped `sdpm/assets/config.json` is no longer read — it was
lost on `pip install --upgrade` and is replaced entirely by the user-local
path above.

---

### Uploading Assets to S3 (Layer 3)

For assets that everyone in your deployment uses, prefer an
[organisation pack](org-pack.md): its `assets/<source>/` is checked before every deploy and
deployed with the pack. [Moving organisation assets into a pack](migration/org-pack.md)
moves sources uploaded with this script under the same source names.

```bash
uv run python scripts/upload_assets.py \
  --dir ./my-icons/ \
  --bucket <ResourceBucketName> \
  --source my-brand
```

The script uploads the files under `assets/<source>/` with a `sdpm-assets/2` manifest: a
`manifest.json` in the directory is checked (an earlier format is converted), otherwise one
is generated with each file's path without its extension as the reference key. When a key
or a file would be skipped by the engine, the script prints each problem, uploads nothing
and exits with code 1; rename the file or fix the manifest and run it again.

`--source` names a folder under `assets/` in the resource bucket. The bundled
catalog names (`aws`, `material`, `lucide`) are refused: SdpmData deploys those folders and replaces
their contents on every deploy.

---

## Related Documents

- [Getting Started](getting-started.md) — Install and use SDPM
- [Organisation pack](org-pack.md) — Templates, styles, themes and assets for everyone in an organisation
- [Developer guide](developer-guide.md) — CDK deployment
- [Architecture](architecture.md) — How the asset resolver works
