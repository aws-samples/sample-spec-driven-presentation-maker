# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
(while in 0.x, breaking changes may occur in MINOR releases).

Entries before v0.5.0 were written retroactively as summaries.

Under an Upgrading section, the bullets after **Local installs (`sdpm update`).** are what
`sdpm update` prints when it brings that version in; each says what to do.

A pull request adds its entry as a fragment file in [`changelog.d/`](changelog.d/README.md)
rather than editing this file; each release collects the fragments into its section.

## [Unreleased]

Changes merged since the latest release are the fragments in [`changelog.d/`](changelog.d/).

<!-- towncrier release notes start -->

## [0.23.0] - 2026-12-21

An organisation can now give everyone its styles, templates, colour themes and asset sources
as one organisation pack. `sdpm org install` puts a pack on this machine, and the new SdpmOrg
stack deploys one to the AWS stack. The Web UI, the MCP tools and the builds list its items
between your own and the built-in ones, with the organisation's defaults first. Every frame
that shows a style's HTML now carries a Content-Security-Policy of its own, so a style can no
longer make the browser fetch anything from another site. `scripts/upload_template.py` and
two theme tokens are removed; nothing else changes for decks and scripts made for 0.22.

### Upgrading from 0.22

**Cloud deployments.**

- Deploy all stacks (`scripts/deploy.sh`), then the Web UI (`scripts/deploy_webui.sh`).
  Nothing in `infra/config.yaml` has to change: without `org.dir` there is no SdpmOrg stack.
- To deploy an organisation pack, set `org.dir` in `infra/config.yaml` and run
  `bash scripts/deploy.sh --stack "SdpmOrg --exclusively"` (`docs/en/org-pack.md`).
- **`scripts/upload_template.py` is gone.** Put a template for everyone in your deployment
  in the organisation pack's `templates/`; each user still uploads their own on the
  Templates page.
- The changes listed under Local installs, apart from restarting, apply to the AWS stack's
  MCP server and Web UI as well.

**Local installs (`sdpm update`).**

- **Restart open MCP clients and `sdpm webui`.** Sessions started before the update keep
  running the previous version.
- **A colour theme of your own that sets `storyboard-ink-2` or `storyboard-ink-3`** loads as
  before, and the two names are reported as unknown. Remove them from the theme.
- To use an organisation pack on this machine, run `sdpm org install <zip>`
  (`docs/en/org-pack.md`).

### Added

- **An organisation pack can be deployed to the AWS stack (SdpmOrg).** Set `org.dir` in
  `infra/config.yaml` to the pack folder or zip and run
  `bash scripts/deploy.sh --stack "SdpmOrg --exclusively"`: synth checks and builds the pack
  (it stops when the pack does not pass) and the new SdpmOrg stack syncs it into `org/` of the
  resource bucket, writing `org/version.json` last. A plain `deploy.sh`, or one that names
  other stacks, leaves the pack alone. Local CDK commands that bundle every stack also build
  the pack when `org.dir` is set; `SDPM_ORG_PACK= cdk deploy --all` leaves it out, and
  `SDPM_ORG_PACK=<path>` takes the place of `org.dir`. Building the pack needs uv. SdpmOrg
  uses SdpmData's existing exports, so SdpmData does not change; `deploy.sh --destroy`
  deletes SdpmOrg first, then the other stacks. The check's notices (an organisation item
  with the same name as a built-in, cleaned SVGs) are shown during synth. The API and the MCP
  server read the pack from there (Organisation pack in the AWS stack, below).
- **Organisation pack in the AWS stack.** The organisation's styles, templates, color themes
  and asset sources, read from `org/` in the resource bucket, appear in the Web UI API and
  in the remote MCP tools (`list_styles`, `list_templates`, `apply_style`, `analyze_template`,
  `search_assets` and the builds) between the user's own items and the built-ins: a user's
  item of the same name wins, the organisation's wins over a built-in. The pack's policy
  hides built-in or organisation items and sets the default style, template and theme, which
  come first in the lists. `GET /org-pack` returns the pack's name, version, defaults and
  themes. Creating or renaming a user style or template to an organisation name is refused
  with `409 name_reserved`, and `run_style_python` does not save over an organisation style.
  A newly deployed pack is picked up within about 15 seconds. AWS stack (SdpmRuntime and
  SdpmWebUi); the pack itself is deployed by the SdpmOrg stack (above).
- **Organisation packs on this machine.** `sdpm org install <zip>` checks a pack and makes
  it this machine's organisation pack in the user config's `org/` folder; `sdpm org remove`
  takes it away, `sdpm org status` shows it and `sdpm org check <dir|zip>` checks a pack
  without installing it. A zip that fails the checks leaves the installed pack as it was. A
  pack folder you keep yourself (a git working copy) is read when `org_dir` in `config.json`
  names it by its full path; the styles, templates and assets its checks leave out are not
  used. The pack's styles and templates appear in `list_styles`, `list_templates`,
  `start_presentation` and `start_style` as `kind: "org"`, its assets in `search_assets`
  with `owner: "org"`, and decks use them. The items its `policy.yaml` hides leave those
  lists and search but still build by name, and its default style and template come first
  with `default: true`. Your own asset sources and styles cannot take an organisation name.
  You can now hide organisation styles and templates as you hide built-in ones.
  `sdpm doctor` reports the pack's problems. Local mode.
- **The organisation pack in the Web UI.** The Styles, Templates and Assets pages, the `/`
  picker and the style gallery of MCP Apps list the organisation's items and the built-in
  ones together as "Standard" (「標準」): the organisation's default first with a Default
  mark, then its other items, then the built-in ones. A user style or template that hides
  an organisation item of the same name says so, and a name the organisation uses is
  refused with that reason. The organisation's colour themes are listed first in Settings
  and drawn before the first paint, its default theme applies until you choose another,
  and your choice, a built-in theme included, is kept. Settings has an "Organisation pack"
  section: in Local mode drop a pack zip to install it, replace or remove it, and see its
  problems and the reasons a zip was refused; in the AWS stack it shows the deployed pack's
  name and version. Local mode and the AWS stack (SdpmWebUi via `deploy_webui.sh`).

### Removed

- **Theme tokens `storyboard-ink-2` and `storyboard-ink-3`**. The storyboard outline that
  drew with them was replaced in 0.22.0. A colour theme that overrides them still loads; the
  override is skipped and reported like any unknown name. Local mode and the AWS stack
  (SdpmRuntime and the Web UI).
- **`scripts/upload_template.py`.** The templates it uploaded went to `templates/` of the
  resource bucket, which the next SdpmData deploy replaced with the bundled templates. Put a
  template for everyone in your deployment in the organisation pack's `templates/` and deploy
  it with `bash scripts/deploy.sh --stack "SdpmOrg --exclusively"` (docs/en/org-pack.md); each
  user still uploads their own on the Templates page. AWS stack.

### Fixed

- **Deck surface follow-ups.** In a narrow panel the header keeps one row when the deck
  arrives: the tabs' check marks and slide count give way first, and each tab is still read
  out with them. Check errors in the outline are drawn as errors, a warning is a triangle
  everywhere in the outline, and a slide's mark is read out as an error or a warning. Why
  "Outline looks good" cannot be pressed is reachable by keyboard and screen readers. The
  comment tool's keys (C, Esc, Delete, ⌘Z / Ctrl+Z) act only while the focus is in the deck
  (or nowhere). A panel fault clears when another deck is opened. The "Chat" button's word
  hides in a narrow deck page. The Web UI and the MCP Apps deck viewer, Local mode and the
  AWS stack (SdpmRuntime, Web UI via `scripts/deploy_webui.sh`).
- **Slide counts in the compose card, and named text fields.** The chat's compose card says
  "Composed 1 slide" (and "1 slide in production", "0 of 1 slide created") instead of
  "1 slides". The comment tray's note, the chat input and the hidden field that sizes growing
  text boxes carry a `name`, so Chrome DevTools no longer reports "A form field element should
  have an id or name attribute" in the deck viewer or the Web UI. The Web UI and the MCP Apps
  deck viewer, Local mode and the AWS stack (SdpmRuntime, Web UI via `scripts/deploy_webui.sh`).
- **`generate_pptx` and `run_python` take a deck path under `~`.** A `deck_id` such as
  `~/Documents/SDPM-Presentations/<deck>` now names the deck in the home folder, as it does
  for `show_deck`, instead of being refused. A missing deck is refused with the same words
  by all three tools. Local mode.
- **`generate_pptx` refuses a folder that is not a deck.** Given a deck name or a path
  without `deck.json`, it now says to pass the `output_dir` returned by
  `init_deck_workspace` and lists the decks with that name in the deck root, as `show_deck`
  and `run_python` do, and no longer leaves an empty `<name>/_work/` folder behind. Local
  mode.

### Security

- **A style's HTML loads nothing from outside wherever it is shown.** Every frame that shows a
  style (the Web UI's styles page, the deck page's Art direction tab and the chat's style picker;
  the MCP Apps style gallery and the deck viewer's Art direction tab) now opens its document with
  a Content-Security-Policy of its own (`style-frame` in
  `sdpm/sdpm/engine/html/outer_page_csp.json`): no script, no request of any kind (styles
  inline, images and fonts as `data:` only), no `<base>`, no form. Before, a style shown in the
  Web UI could make the browser fetch stylesheets, images and fonts from any site. A style
  cannot loosen the policy, however its markup is written. The bundled styles load nothing from
  outside and look the same. The MCP Apps style gallery also carries the views' own policy
  (`mcp-view`).
  Local mode and the AWS stack (redeploy the Web UI and SdpmRuntime).

## [0.22.0] - 2026-12-20

The Web UI's deck page and the deck viewer in MCP Apps clients are now one deck surface with
four tabs, Brief, Art direction, Outline and Slides: the outline reads as chapters and their
claims and is edited in place, the Slides tab shows one slide beside its thumbnails, comments
are drawn on the slide and sent from a tray with **Request changes**, and the surface follows
the agent while it works. The Web UI gains colour themes (Navy + Orange is the new default,
with Violet, Monochrome and Gruvbox-inspired), an Assets page for your own assets, prompt
presets and a speaker view for HTML decks; on the AWS stack, Present opens behind sign-in. A
PPTX slide can hold an HTML block that runs in PowerPoint, in the Web UI and in the deck
viewer (`htmlBlock`, experimental). Charts are one model across chart types, with axis titles,
per-series and per-point labels and markers, and a scatter type. Lucide icons are a third
built-in icon source, asset manifests move to the `sdpm-assets/2` format, and `search_assets`
takes several queries and filters by source, kind, background and tag. Organisation packs can
be checked and built, though nothing installs one yet. Amazon Ergo-1.0 can be picked as a
Chat model, and a translation is now an edit of one deck. Several changes break scripts,
decks and links made for 0.21, each with its step under Upgrading from 0.21: among them chart
fields, `search_assets`, the tags of the built-in icon catalogs, the `kind` field of style
and template listings, `analyze_template`, `start_translation`, style pins and Present links.

### Upgrading from 0.21

**Cloud deployments.**

- Deploy all stacks (`scripts/deploy.sh`), then the Web UI (`scripts/deploy_webui.sh`).
  SdpmData installs the built-in icon catalogs again (`aws`, `material` and the new `lucide`),
  each into its own `assets/<source>/` prefix. Nothing in `infra/config.yaml` has to change.
  To offer Amazon Ergo-1.0 as a Chat model, add `global.amazon.ergo-1.0` to
  `model.allowedModelIds` (`config.example.yaml` lists it); the account needs access to the
  model.
- **Present links stop working.** Present on an HTML deck opens `/present/#<deckId>` behind
  the Web UI's sign-in, and a link copied from an earlier Present tab no longer opens the
  deck. To show a deck to others, share your screen; to give it to them, download the PDF or
  the HTML. `GET /decks/{id}/html?purpose=present` answers 400.
- **Upload again the asset sources an earlier deploy deleted.** Every SdpmData deploy before
  this one deleted the sources that `scripts/upload_assets.py` had put under `assets/`;
  upload the ones you need with this release's script, which writes the `sdpm-assets/2`
  format and refuses the built-in names (`aws`, `material`, `lucide`). A source uploaded in
  the earlier format is still read, but its tags are no longer matched by search words: put
  such words into `aliases`.
- The changes listed under Local installs, apart from restarting, apply to the AWS stack's
  MCP server, decks and Web UI as well. The bundled guides and the Web UI use the new forms.

**Local installs (`sdpm update`).**

- **Restart open MCP clients and `sdpm webui`.** Sessions started before the update do not
  find the built-in icons until they are restarted.
- **Open deck viewers again.** A deck viewer opened before the update cannot send an outline
  edit: open it again with `show_deck`.
- **Charts with the old field names need renaming.** The build no longer reads `valueAxis`,
  `categoryAxis.tickMark`, `markers`, a chart's `numberFormat`, `pointColors`, `colors`,
  `_pointXml`, `style.markerSize`, `style.lineWidth`, `style.gapWidth`, `style.fontColor`,
  `style.fontSize`, `titleFontSize` or `titleFontColor`; lint's `chart-renamed-field` names
  the new field for each. A chart imported from a PPTX and not edited builds as before.
- **Lint reports `chart-field-no-effect` in place of `chart-holeSize-wrong-type` and
  `chart-stacked-wrong-type`.** A script that filters lint output by the old codes looks for the
  new one.
- **`search_assets` takes `queries` and `kind_filter`.** Pass `queries=["..."]` where
  `query="..."` was and `kind_filter` where `type_filter` was. The words of one query must now
  all match, and a match carries `ref` and `owner`; its `source` and `category`, and the
  answer's top-level `query`, are gone. The
  CLI takes one argument per search and `-k/--kind` in place of `-t/--type`.
- **Style and template listings carry `kind`, not `source`.** A script reading `source` from
  an entry of `list_styles`, `list_templates`, `start_presentation`'s `templates`,
  `start_style`'s `styles` or the Web UI's `/styles` and `/templates` reads `kind` (`builtin`
  or `user`) instead. `list_styles` no longer takes `include_all` (CLI `--all`) or returns
  `other_styles` and `hint`.
- **`start_translation` is gone.** Call `start_presentation()` and ask for the translation; a
  PPTX is translated in place in its imported deck, with no `<deck>-<language>` copy. The CLI
  `sdpm start translation` is gone too; the `sdpm-translate` prompt and agent still work.
- **`analyze_template` takes no `layout` argument.** Read `layouts[i].placeholders` where you
  read `layout_detail.placeholders`; the CLI drops `--layout`.
- **Style pins are gone.** Existing pins are no longer read, so every built-in style and
  template shows until you hide it on the Styles or Templates page.
- **Words in the tags of your own asset sources no longer match searches.** In a hand-placed
  `manifest.json` or an `extra_sources` source, put words that should be found into `aliases`
  (format `sdpm-assets/2`). A bare name such as `icons:logo` now finds a built-in asset before
  a hand-placed one: refer to yours as `assets:<source>/<key>`.
- **HTML decks colour a line icon with CSS `color`.** `fill` no longer fills its outlines;
  unset, it draws in the text colour.
- **Rewrite HTML blocks that call `eval` without it.** The MCP Apps deck viewer's new
  Content-Security-Policy has no `'unsafe-eval'`, so such a block gets an error there.
- **The Web UI's default look is navy and orange.** Settings → Appearance → Colour theme →
  Monochrome restores the previous one.

### Added

- **A PPTX slide can hold a block of HTML that runs in PowerPoint: the `htmlBlock`
  element** (experimental). `{"type": "htmlBlock", "src": "includes/latency.html", "x": …}`
  puts on the slide a figure that answers values changed in front of the audience, or one
  that shows a mechanism in motion; where it cannot run (iPhone, Android, a PDF, a print,
  sdpm's preview) a picture of it shows. It is written the way PowerPoint's *Create
  interactive slide* feature writes one, a form Microsoft has not published, so a block may
  one day show only its picture. Opened and ran in PowerPoint for the web and for Mac;
  Windows and iPad were not tried. A block can be moved and resized in PowerPoint, and the
  hand-edit diff brings its new box back apart from the size its HTML is laid out at
  (`stageWidth`, `stageHeight`). A build takes the picture in Chrome or Edge, under a second
  for each new or changed block. An import brings a block back as a block. See the
  `interactive-figures`, `animated-figures` and `slide-json-html-block` guides. Local mode;
  the AWS stack builds it from the same code (redeploy SdpmRuntime) and was not tried.
- **A speaker view for HTML decks in the Web UI.** Under the in-page player, **Speaker view**
  (or `S`) opens a window with the current and next slide, the slide's notes and a timer. Its
  keys move the deck in the page, and it follows the deck when you move it there. reveal.js's
  own speaker view could not run from the sandboxed player. Notes are shown as text. Local
  mode and the AWS stack (redeploy SdpmWebUi).
- **A world land map in `data-libs`: `world`.** `data-libs="d3 world"` on an `htmlBlock`'s
  stage, or on an HTML deck's `<section>`, embeds the land of the world at 1:110m
  (world-atlas 2.0.2, from Natural Earth) with its decoder topojson-client 3.1.0, about
  62 KB, and the script reads it as GeoJSON in `world.land`, ready for a D3 projection. It
  holds land only. Until now a map needed its own data file wrapped in JS. The
  `interactive-figures` and `animated-figures` guides now say what a block can draw and how
  it can be operated, `slide-json-html-block` lists the CSS and the input PowerPoint for Mac
  passes to a block, and the new `slide-json-html-block-3d` guide covers figures built with
  CSS 3D transforms. Local mode and the AWS stack (redeploy SdpmData and SdpmRuntime).
- **Amazon Ergo-1.0 can be picked as a Chat model** (`global.amazon.ergo-1.0`, #758). It is
  not offered for Create, and a Create model set to it falls back to the default Create
  model. It reads text only, so before each call the agent shows it a short note in place
  of every image (slide previews, fetched or attached images); the chat's history keeps the
  images. A chat can switch between Ergo and the other models in either direction. Ergo
  always reasons, and its reasoning counts as output, so short replies cost more output
  tokens than their text suggests. It is called through its global cross-Region inference
  profile. Where the account has no access to it, every call fails with "The provided model
  identifier is invalid." AWS stack (SdpmAgent and SdpmWebUi).
- **Assets page and your own assets in the Web UI.** A new Assets page lists every asset
  source (your own, built-in and, in Local mode, hand-placed ones) with its assets, a
  preview and the reference to copy, and a search box that shows what the agent's
  `search_assets` finds. Drop files, folders or ZIP files anywhere on the page, paste an
  image, or use Add assets: each SVG, PNG or JPEG (up to 5 MB, 500 per import) waits in a
  tray where you set its name, tags, description and source, one by one or in bulk, before
  it is checked and saved. The kind (icon, logo, photo, illustration, diagram) and the
  intended background (dark, light or both) can be chosen in the tray and in the detail panel.
  An SVG with scripts is refused; comments, metadata and links to
  external images are removed from it.
  The agent finds your assets through `search_assets` and places them as
  `assets:<source>/<key>`. Every source has a switch: a disabled source leaves the agent's
  search, and decks that already use it keep showing it. Your own assets can be renamed,
  retagged and deleted. Local mode and the AWS stack (SdpmRuntime, SdpmWebUi, Web UI via
  `scripts/deploy_webui.sh`).
- **Charts take axis titles, per-series and per-point labels and markers, text styles and frames.**
  Axes take a `title`. Data labels are set on the chart, a series or one point (`dataLabel`):
  their content, `position`, `numberFormat`, a point's own `text`, and `false` to drop one
  label. A series or a point takes its own `marker` (ten shapes, `size`, `fill` for hollow
  or white markers, `lineWidth`), `lineWidth` and `dashStyle`; a point takes its own
  `color`; `legend: false` leaves a series out of the legend. The text object `font`
  (`size`, `color`, `bold`, `italic`, `family`) sets the title, the axis titles, the tick
  labels, the legend, the data labels and a donut's new `centerLabel`. Axes take
  `tickLabels` (`numberFormat`, `rotation`, `position`, `font`); labels take a box
  (`fill`, `opacity`, `line`), a `separator` and, on a pie, `leaderLines`. Series and points
  take a border (`line`, `lineWidth`, `dashStyle`) and an `opacity`; a pie or donut slice
  takes an `explosion`. `style.chartArea` and `style.plotArea` set the chart's background
  and plot area, and `style.titlePosition: "topLeft"` puts the title at the top left.
  Japanese chart text is drawn in the deck's full-width font, and a Japanese vertical axis
  title is set vertically. A scatter chart's `dataLabels` now draws labels; lint used to
  report them as `chart-field-no-effect`. Every chart field is in the new `slide-json-chart`
  guide, and the chart guides now say to draw a chart natively and draw by hand only what
  its fields cannot express. Local mode and the AWS stack (SdpmRuntime and SdpmData).
- **Colour themes in the Web UI.** Settings → Appearance now has two settings: Brightness
  (light, dark, system; the former "Theme") and Colour theme, with four themes: Navy + Orange,
  Violet, Monochrome and Gruvbox-inspired (the Gruvbox palette with a red of its own), each in
  a light and a dark form. The choice is kept in the browser and applied before the first
  paint. A theme is a JSON file of colour values (`sdpm/sdpm/knowledge/themes/builtin/`): the
  74 colour tokens are derived from the few roles it states and checked for contrast (4.5:1
  for text, 3:1 for shapes) and for the "here" colour staying apart from the colours that
  carry a meaning. `uv run python -m sdpm.knowledge.themes check <file.json>` runs the same
  checks on any theme file. Local mode and the AWS stack (Web UI).
- **HTML blocks run in the deck viewer of MCP Apps clients.** The deck viewer (`show_deck`,
  `check_specs`) drew each `htmlBlock` of a PPTX slide as its picture. It now runs the block
  over its box, as the Web UI's slide view does: a slider moves and an animated figure plays
  in the chat. A block runs while its slide is the one shown and starts over when the reader
  comes back to it; full screen leaves it in the state it was in. Each block is in a frame
  sandboxed to scripts only. A slide keeps the pictures of its blocks where the client passes
  the view no tool calls, where it changes a document on its way to the view (the view says
  so under the slide), and where the slide's blocks are larger than 4 MB together. A view is
  served by the MCP server, so an existing install shows this once that server is updated and
  the view is drawn again. Local mode and the AWS stack (SdpmRuntime).
- **Lucide icons are built in.** 2,199 line icons from Lucide 1.94.0 are a third built-in
  source, `lucide`, next to `aws` and `material`, in new and existing installs alike. They are
  found by their names and the earlier names Lucide records, and tagged with Lucide's
  categories for `tag_filter`; they take the theme or `iconColor` colour in pptx and the text
  colour or CSS `color` in HTML decks. A name that `material` also has still resolves to
  `material` (`icons:<name>` or a name without a source), and equal search results keep
  `material` first. A built-in source that is missing while another one is installed is
  installed again; the Assets page switch hides a source. A source of your own named `lucide`
  keeps its assets and is shown as sharing a built-in name. Licence: ISC, the icons derived
  from Feather MIT (`LICENSE.txt` in the catalog). Local mode, the Claude Desktop bundle and
  the AWS stack.
- **Organisation packs can be checked and built.** A pack is a folder or a zip of one with
  `pack.yaml` (name and version), an optional `policy.yaml` (built-in or pack items to hide,
  and the default style, template and theme) and the organisation's `assets/`, `styles/`,
  `templates/` and `themes/`. `uv run python -m sdpm.knowledge.orgpack check <dir|zip>`
  prints every problem and notice and exits 0 when the pack passes, 1 when it does not, and 2
  on a wrong command line; `build <src> <out>` writes the checked pack. A pack can come from
  outside the organisation, so the checks refuse zip paths that leave the pack and links,
  YAML anchors and tags, style scripts and external loads, pptx macros and external links,
  and write SVGs sanitised. A pack style's `<style>` takes no attributes, and its sheet may
  not use `<` or `&`, so CSS nesting with `&` is refused. A theme must pass the same checks
  as the bundled themes.
  `python -m sdpm.knowledge.themes check` now also refuses a theme whose hairlines
  disappear (under 1.10:1 against the surfaces under them). Nothing reads a pack yet:
  installing and deploying one come in later releases.
- **Prompt presets in the Web UI.** A new Prompts page saves instructions you give often, with a
  name, a description and a body that may carry @template: / @style: / @format: tokens. Type / in
  the chat and choose one under Prompt: its whole body goes into the message as text, tokens
  included, where you can edit it before sending. The / picker also works in a prompt's body, so
  one prompt can start from a copy of another. Local mode (~/.config/sdpm/prompts/) and the AWS
  stack (SdpmWebUi).
- **Scatter charts** (`chartType: "scatter"`, #622; from #654 by @kushaldave002). A scatter
  chart takes no categories: each series carries `points: [[x, y], ...]` and is drawn as
  markers in its `color`, with `marker.size`; `yAxis` sets the Y axis and the X axis scales
  to the points unless `xAxis` sets its range. `dataLabels` labels its points. A point that is not two numbers gets
  a `chart-invalid-point` lint diagnostic and the build skips it. `pptx_to_json` reads a
  marker-only scatter chart back as `scatter`, pairing each point's X and Y by its index, so a
  blank cell drops that point and no other, and an edited one is rebuilt from its JSON. A
  scatter chart with lines, which `pptx_to_json` used to leave out of the slide, is now kept
  from its `_chartXml`. New `chart-scatter` guide, and scatter in `chart-choice`. Local mode
  and the AWS stack (SdpmRuntime and SdpmData).
- **The Web UI runs a PPTX slide's HTML blocks in its slide view.** A slide with an
  `htmlBlock` shows the block running over its box, moving and answering the mouse as in
  PowerPoint, instead of its picture. It runs the document the build put into the PPTX, in
  an iframe sandboxed to scripts only (on the AWS stack served from the bucket's own origin,
  like an HTML deck), while the slide is on screen and not being drawn; the grid of
  thumbnails keeps the pictures. Local and AWS stack (redeploy SdpmRuntime, SdpmWebUi and
  the Web UI).
- **The deck viewer and the style gallery fold away to one row.** A view sits in the
  conversation at the height of its content, a slide's worth for the deck viewer, and stays
  there, one for every tool call that drew one. MCP Apps has display modes for more room
  (fullscreen, pip) and none for less, and a host need not offer a way to put a view away —
  some offer only controls that make the frame larger. Each view now has a
  button in its header that hides everything under the header, and the size the view
  reports to the host becomes the header's, so a host that sizes the frame from that report
  draws one row: 58 px for either view, where an open deck viewer is 593 px in a 770 px
  panel. On a host whose frame is fixed, or only ever grows,
  folding leaves that space empty rather than giving it back. What stays is enough to tell
  the views in a conversation apart and to open the right one: the deck viewer keeps its
  tabs, the deck's name and its toolbar, and pressing a tab opens the view on that tab; the
  gallery keeps its heading and the count of styles. The status line is kept too, because
  the header's buttons still work while folded and their answer has to land somewhere
  visible; with nothing to report it is hidden and the view is still one row. The arrow keys
  move no slide while the deck viewer is
  folded. In full screen the host owns the frame's height, so the button is not offered
  there and a view that was folded opens. The state lasts as long as the view is mounted: a
  view's frame has no origin, so there is nowhere to remember it. A view is served by the
  MCP server, so an existing install shows the button once that server is updated and the
  view is drawn again; a view already on screen keeps the markup it was opened with. Local
  mode and the AWS stack (SdpmRuntime).
- **The deck viewer has an Art direction tab.** Its tabs are the Web UI's four steps, Brief,
  Art direction, Outline and Slides. The new one shows the deck's style
  (`specs/art-direction.html`) as its numbered sample slides, drawn as the style gallery
  draws a style's slides: a grid that scrolls in the tab in a chat column, a page of larger
  slides from 1024 px wide. A viewer left open draws another style by itself
  once it is applied. The tab also names the template the deck uses, and a style file that
  is there and cannot be read says so. The app-only `app_action` tool gains the action
  `art_direction`, and its `deck` result an `art_direction` stamp and the `template` name. With a fourth tab the tabs are icons
  wherever their words and the toolbar no longer share a row.
  Local mode and the AWS stack (SdpmRuntime).

### Changed

- **A pull request adds its CHANGELOG entry as a file in `changelog.d/`** instead of
  editing `CHANGELOG.md`, so pull requests no longer conflict there. The file is
  `+<slug>.<type>.md` (`added`, `changed`, `removed`, `fixed` or `security`) and holds the
  entry's bullet as it should read; at release time `uv run towncrier build` collects the
  files into the version's section. CI fails a pull request without one unless it is
  labelled `skip-changelog` or comes from Dependabot. How to write one:
  `changelog.d/README.md`. Contributors only; nothing changes for installs or the AWS stack.
- **A translation is one deck, made through `import_attachment`** (#829). Translating a PPTX
  used to leave two decks: the imported one and its `<deck>-<language>` copy. Now the PPTX is
  imported and translated in place, and the original is the PPTX in the import bundle. To keep
  an sdpm deck's original, the orchestrator creates a new deck with `init_deck_workspace` and
  calls `import_attachment(source=<the source deck>, deck_id=<the new deck>)`:
  `import_attachment` now takes an sdpm deck as its source (its directory on a local install,
  its deck id on the AWS stack, after a read check on it) and copies `deck.json`, `deck.css`,
  `slides/`, `specs/`, `includes/` and `attachments/` into the new deck, which has to be empty
  and neither inside the source nor holding it; symlinks stay symlinks. No tool creates a deck
  as a side effect any more. `run_python`'s `translate_extract()` / `translate_apply()` work
  on the deck `run_python` runs in, on the AWS stack too (the Code Interpreter session gets the two scripts), and `translate/` is now one
  of the places a deck keeps (`KEPT_DECK_PATHS`), so the dictionary survives between calls
  there. Local mode and the AWS stack (SdpmRuntime).
- **A view says it passed a message to the chat, not that it sent it to the agent.** A host
  may send a view's message at once or hold it in its own input until Enter is pressed
  (Kiro CLI does, with "Enter sends it as your message · Backspace drops it"), so "Sent
  review … to the agent." was not always true. The deck viewer's comments, outline edits
  and outline approval and the style gallery's "Use this style" now say "Passed … to the
  chat." Local mode and the AWS stack (SdpmRuntime).
- **Agents no longer add step-by-step builds on their own.** The guides told composers to use
  slide `override` (a slide that inherits another slide's elements) for progressive
  disclosure, highlights and agendas, so a request for an animated deck could turn ten slides
  into forty. `override` is gone from the guides and role documents: a slide is shown in steps
  only when the user asks, one slide per step, each written from a copy of the one before it.
  Decks that already use `override` still build. AWS stack: redeploy SdpmData and SdpmRuntime.
- **An animated figure whose motion ends also gets a control that moves its time, and
  interactive figures no longer prescribe a shape.** Beside the ↻ replay button, the
  `animated-figures` guide now gives motion that ends a control the presenter drags to set
  the moment shown, back and forth across the whole run; it stays on screen while the motion
  plays, and setting it stops the play. The `interactive-figures` guide asks that the answer,
  what it is compared with and what it is made of read from the figure, with the numbers as
  labels in it, and the figure's form is chosen as for any other figure of the deck. Local
  mode and the AWS stack (redeploy SdpmData and SdpmRuntime).
- **An animated figure whose motion ends now plays once and offers a replay button.** Every
  animated `htmlBlock` used to loop, including motion that has an end (a structure being
  assembled, layers stacking up). The `animated-figures` guide now has a mechanism that
  repeats loop, and a process that ends play once, stay on its last state (also the picture a
  PDF keeps) and show a ↻ button in a corner to play it again. AWS stack: redeploy SdpmData and
  SdpmRuntime.
- **An asset reference with a source takes your own source before a built-in one of the
  same name.** `assets:<source>/<key>` now resolves a source of yours (made in the Web UI,
  configured in `extra_sources` or placed by hand) before a built-in source of the same
  name, and falls back to the built-in one for keys yours lacks. Names without a source
  (`icons:x`) resolve as before. Local mode and the AWS stack (SdpmRuntime).
- **An asset's intended background can be `both`.** `background` in an `sdpm-assets/2`
  manifest takes `dark`, `light` or `both` (made for either background); an asset without one
  has not been decided. `search_assets`' `theme_filter="dark"` returns assets for dark and for
  both backgrounds, `"light"` likewise, and assets without a background are still returned.
  The built-in AWS catalog marks every icon that has no dark / light pair `both`, as AWS
  designs those icons for both backgrounds; the paired ones stay `dark` / `light`. Catalogs
  from v0.21.1 and earlier are re-installed once and get `both` on their own. In the Web UI's
  import tray and asset detail panel the background is two buttons, dark and light, that
  toggle on their own: both pressed saves `both`, neither saves none. Local mode and the AWS
  stack (SdpmData, SdpmRuntime, SdpmWebUi, Web UI via `scripts/deploy_webui.sh`).
- **Asset manifest format `sdpm-assets/2`.** An asset `manifest.json` now names its format
  (`"format": "sdpm-assets/2"`) and keeps its assets in an object keyed by reference key, each
  with `file`, `aliases`, `description`, `tags`, `kind`, `background`, `aspectRatio`,
  `recolor`, `license`, `creditText`, `copyrightHolder` and vendor values under `attrs`. The
  first alias is the label shown for the asset (the reference key when there is none). `tags`
  are categories: `search_assets`' `tag_filter` selects by them, and query words do not match
  them. A top-level `attrs` holds the source's own values, such as the import record of the
  built-in catalogs. The format is published as a JSON Schema
  (`sdpm/sdpm/knowledge/assets/sdpm-assets-2.schema.json`). Earlier manifests are still read:
  an item's `name` (else its file name) becomes its first alias when it differs from the key,
  and its `tags` stay tags. The engine no longer guesses from names: `search_assets`'
  `theme_filter` follows an asset's `background` (hand-placed sources in the earlier format
  are not narrowed by it), and search no longer ranks AWS service icons first. What AWS's file
  names mean (categories, types, `_Dark` / `_Light`) is read by a per-vendor importer that the
  download scripts run. The built-in icon catalog is re-installed once in the background on
  the first start, and by `sdpm update` during the update; the icon files are the same as
  before. `scripts/upload_assets.py` writes the new format and uploads nothing when a key or
  file would be skipped by the engine. Sessions started before the update (open MCP clients
  and `sdpm webui`) do not find the built-in icons until they are restarted. An earlier
  release reads the new built-in catalog as empty and does not re-install it when
  `extra_sources` or hand-placed sources exist. Local mode and the AWS stack (SdpmData,
  SdpmRuntime, SdpmWebUi).
- **Bare asset names resolve built-in assets before hand-placed ones.** A reference by
  name only (`icons:logo`, `assets:logo`, `logo`) now looks in `extra_sources`, then the
  built-in sources, then the legacy `icons/` directory, and only then in hand-placed
  sources under `<user-config>/assets/`; before, hand-placed sources came before the
  built-in ones. A bare name never resolves an asset added in the Web UI: refer to those as
  `assets:<source>/<key>`. The remote server's `search_assets` now answers in the same
  shape as the local one (`results` with `matches`, or `sources` for empty `queries` with no
  filters, a `listing` with filters). Local mode and the AWS stack (SdpmRuntime).
- **Breaking: Present opens a signed-in Web UI page instead of a link to the deck.** On the
  AWS stack, **Present** on an HTML deck now opens `/present/#<deckId>`, behind the same
  sign-in as the rest of the Web UI. The deck fills the window and takes the keys at once, and
  the bar under it has the Web UI's speaker view and full screen. Present is for the signed-in
  reader: there is no Present link to share any more, and a link copied from an earlier
  Present tab stops working. To show a deck to others, share your screen; to give it to them,
  download the PDF or the HTML. `GET /decks/{id}/html?purpose=present` now returns 400; the
  PDF button uses `purpose=print` (15 minutes). AWS stack (redeploy SdpmWebUi).
- **Breaking: `analyze_template` returns every listed layout's placeholders and takes no
  `layout` argument.** Each entry in `layouts` (the layouts the template's own slides use)
  now carries `placeholders`: `idx`, `x`, `y`, `width`, `height` in px, plus `fontSize` (pt)
  and `description` where the layout sets them. That is what `layout=<name>` used to return
  one layout at a time under `layout_detail.placeholders`; `layout_detail` and
  `layout_detail_error` are gone. `start_composing`'s `template_analysis` is the same
  analysis, so a slide-JSON composer has the positions from its first call. Before this, a
  composer that called `analyze_template` without `layout` found no positions and went
  looking for the .pptx itself, and the cloud's `analyze_template`, which never took
  `layout`, had no way to return them at all. The cloud server returns the same shape and
  re-analyzes a template whose cached analysis predates it. The CLI's
  `pptx_builder.py analyze_template` prints each layout's placeholders and drops `--layout`.
  Migration: read `layouts[i].placeholders` instead of calling with `layout=` and reading
  `layout_detail.placeholders`. The `grid`, `slide-json-spec` and `style-from-pptx` guides
  say so. Local mode (`sdpm update`) and the AWS stack (SdpmRuntime and SdpmData).
- **Breaking: built-in styles and templates are hidden instead of pinned.** Pinning a style
  is gone. On the Styles and Templates pages a built-in now has a hide button (with Undo in
  the notice that follows); a hidden one leaves the `/` picker, the deck's style and template
  pickers and every list the agents read (`list_styles`, `list_templates`,
  `start_presentation`, `start_style`), and "Hidden (N)" beside the section brings it back.
  It still works by name. The last style or template you can see cannot be hidden.
  `list_styles` lost its `include_all` argument and its `other_styles` / `hint` fields, and
  the CLI `list_styles` its `--all`. Existing pins are no longer read: everything shows until
  you hide something. Local mode and the AWS stack (SdpmData, SdpmRuntime, SdpmWebUi, Web UI).
- **Breaking: chart fields are one model — chart, axes, series, points.** A field that means
  the same thing has the same name on every chart type, and the build no longer reads the
  old names; lint's `chart-renamed-field` shows what the field becomes on that chart. The
  renames: `valueAxis` is `yAxis` (`xAxis` on a horizontal bar), the `tickMark` of
  `categoryAxis` goes to `xAxis` (`yAxis` on a horizontal bar), `markers: false` is
  `marker: {"shape": "none"}`, `numberFormat` is `dataLabels.numberFormat`,
  `style.markerSize` is `marker.size`, `style.lineWidth` is the element's `lineWidth`,
  `style.gapWidth` is the element's `gapWidth`, `pointColors`, `colors` and `_pointXml` are
  a series' `pointOverrides` (`color`, or a `gradient` in the form a shape takes),
  `style.fontColor` and `style.fontSize` are `style.font.color` and `.size`, and
  `titleFontSize` and `titleFontColor` are `style.titleFont.size` and `.color`. A chart
  imported from a PPTX and not edited is still rebuilt from its `_chartXml` and comes out
  as before, and lint says nothing about it. Lint reports a field that has no effect on the
  chart's type as `chart-field-no-effect`, which takes over `chart-holeSize-wrong-type` and
  `chart-stacked-wrong-type`; a chart with no valid `chartType` gets no `holeSize`
  diagnostic. Gridlines with `style.gridlineDash: "dot"` are drawn as OOXML `sysDot`, the
  dotted line a shape's or a series' `dot` is, where they were `dot`. The chart's
  `dashStyle` takes the eight dash names and draws the lines of a line or radar chart.
  `style.font.color` now reaches the tick labels and the legend as well as the title and
  the data labels, as the guide said it did. An invalid value in `style` no longer stops
  the build: that key takes its default and lint reports it. `holeSize` is written only as
  an integer from 10 to 90; another value leaves the template's hole (50) and lint reports
  it. Local mode and the AWS stack (SdpmRuntime and SdpmData).
- **Breaking: search_assets takes queries and selects by filters.** `search_assets(queries=[...])`
  runs up to 10 searches in one call; the words of each search must all match (until now every
  word was a separate search). Four filters select what is searched, each taking one value or
  many: `source_filter`, `kind_filter` (`icon`, `logo`, `photo`, `illustration`, `diagram`),
  `theme_filter` (`dark`, `light`) and the new `tag_filter`. Values of one filter are OR'ed,
  filters are AND'ed together, and they apply to every query. Assets without a kind or a
  background stay in; assets without tags are left out by `tag_filter`. Every word must match
  from the start of a word in an asset's reference key, aliases or description and may run on
  into the next words (words split at anything but letters and digits; case, width and
  katakana / hiragana ignored), and a non-ASCII word such as Japanese also matches inside them
  or when it contains one of 2 or more characters. Tags and source names are not matched by
  query words. Matches where every word is a whole word of the key or an alias come first,
  then the other matches, then those only in the description; within each, a key or alias
  equal to the whole query first, then shorter names, the user's own and bundled ones alike.
  Each match carries
  `ref` and `owner` (`user` or `builtin`), `label` only when it differs from the reference key,
  and `kind`, `background`, `type`, `description`, `size_hint` and `tags` when set; `source`,
  `category` and the top-level `query` are gone. A search with no match or a cut list carries
  a `hint` with the count for each word and what to try next. Empty `queries` with a filter
  answer a `listing` (`total` and up to `limit` items with `ref`, `label`, `kind` and
  `background`, by label); empty `queries` with no filters answer `sources`, each
  source with its owner, kinds and up to 50 most used tags. `limit` is 1 to 100 (per search,
  or assets listed). A value outside the allowed ones, or a tag no enabled source has, answers
  `error` (with the `allowed` values, or a `hint` for tags) and searches nothing. The CLI takes
  `search_assets <query>...` (one argument per search), `-k/--kind` in place of `-t/--type`,
  the new `--tag`, and repeats `-s`, `-k`, `--theme` and `--tag` for more values. To migrate,
  pass `kind_filter` where `type_filter` was and `queries=["..."]` where `query="..."` was.
  The bundled guides use the new form. Local mode and the AWS stack (SdpmData, SdpmRuntime,
  SdpmWebUi).
- **Breaking: style and template listings call the built-in / own field `kind`, not
  `source`.** Each entry of `list_styles`, `list_templates`, `start_presentation`'s
  `templates` and `start_style`'s `styles` now carries `kind: "builtin" | "user"` where it
  carried `source`; so do the Web UI's `GET /styles`, `GET /styles/<name>` and
  `GET /templates` (cloud API and Local routes) and the CLI's `list_templates` (`[builtin]`
  / `[user]` is printed as before). The values and the order are unchanged. Asset listings
  keep `source` (the source's name) and `owner`. A script that read `source` from a style or
  template entry reads `kind` instead. Local mode and the AWS stack (SdpmRuntime, SdpmWebUi,
  Web UI).
- **Breaking: the built-in icon catalogs are tagged by category.** The tags of the built-in
  `aws` icons are the AWS category folders the icons come from (icons outside a category
  folder have no tag; the icon type moved to `type`), and the tags of the `material` icons are
  the 17 Material Symbols categories from the Google Fonts metadata. When that metadata cannot
  be fetched, material is installed without categories and the failure is recorded in
  `attrs.material.categories.error`; re-run
  `uv run python3 sdpm/scripts/download_material_icons.py` to fetch them. AWS labels drop the
  size and the Dark / Light parts of the file name. The catalogs carry an import record
  (`attrs.sdpm.importer`) and are re-installed once, on the next start and on the next
  SdpmData deploy. Migration: the tags of hand-placed manifests in the earlier format and of
  `extra_sources` are no longer matched by query words; they are `tag_filter` values. Put
  words that should still be searchable into `aliases` (format `sdpm-assets/2`). Local mode
  and the AWS stack (SdpmData, SdpmRuntime, SdpmWebUi).
- **Comments are sent from a tray beside or below the slide, not from the chat.** The deck's
  tray lists the comments not sent yet, takes a note for the whole request and has
  **Request changes**; it sits beside the slide when the preview is 1100 px or wider and
  below it otherwise. The chat input no longer holds the draft list or a send override: above
  it, "n unsent comments" opens the tray. The tray says "Change requested" as soon as the
  request is in the chat; if the agent's turn fails, the comments go back into the drafts.
  Drawing stops at 100 comments, and the first comment no longer opens the chat. Local mode
  and the AWS stack (Web UI via `scripts/deploy_webui.sh`).
- **Deleting a comment on a deck offers Undo in the preview itself.** The notice with the
  Undo button used to appear as a toast in a corner of the window. It is now drawn at the
  bottom of the deck's preview, next to the slides the comment was on, and stays for 6
  seconds (5 before), or for as long as the pointer is on it. ⌘Z / Ctrl+Z undoes as before.
  The style page keeps the toast, now also for 6 seconds. Local mode and the AWS stack (Web
  UI via `scripts/deploy_webui.sh`).
- **HTML decks: an icon's colour is CSS `fill` and `color`.** An icon drawn with lines takes
  `color` and no longer has its outlines filled by `fill`; unset, it draws in the text colour.
  An icon drawn with shapes takes `fill` as before. Local mode and the AWS stack.
- **In the deck viewer of MCP Apps clients, a part of a slide is marked for a comment with
  Comment pressed.** A drag on the slide used to mark a part of it at any time. The slide now
  takes that drag only while **Comment** is pressed (the button over the slide, or C; Escape
  lets it go), as the Web UI's comment tool works, so a drag on a slide can operate an HTML
  block there. With it pressed, a part of a block is marked like any other part of the
  slide, and the block keeps the state it was left in. Local mode and the AWS stack
  (SdpmRuntime).
- **The Slides tab shows one slide with a column of thumbnails.** The grid and the stacked
  view are gone: the stage shows the selected slide with its title from the outline, and the
  thumbnails sit beside it (under it when the preview is narrower than 1024 px), with the
  number of comments on each. ← → move between slides. While the agent builds, the stage moves
  to the slide that changed (not within 3 seconds of choosing a slide yourself). A search
  result now opens the Slides tab at its slide. Local mode and the AWS stack (Web UI via
  `scripts/deploy_webui.sh`).
- **The Web UI adds assets through one dialog built for a hundred files at once.** "Add
  assets" (or a drop or paste on the Assets page) opens a large dialog in place of the import
  tray: a six-column grid, one destination (a new source can be named on the spot), the
  folder name as a tag of every file shown once, a bar for the selected files (names from a
  pattern such as `office-{number}`, kind and background in one click, tags), one file
  opened for keyboard naming (Enter goes to the next file), tag suggestions from the
  destination, byte-identical files noted, and files that cannot be added dimmed at the end.
  File names are kept as the first alias, the label shown (Japanese ones included), and
  searched by the agent; the reference key is made when saving (`logo_final(2)` →
  `logo_final-2`, other names `asset-<n>`). The result folds into one line on the page. API
  users: register items take a `key` and optional `aliases`, and
  `GET /assets/tags?source=S` answers
  `{"tags": [{"tag", "count", "lastUsed"}]}`; `tags` is now a reserved source name. Local
  mode and the AWS stack (SdpmRuntime, SdpmWebUi, Web UI via `scripts/deploy_webui.sh`).
- **The Web UI calls what you write on a slide a comment, everywhere.** A comment was a
  "frame" in some places and a "comment" in others ("Frame A", "2 frames", "Delete frame",
  "@ to reference another frame"). Now what is written and sent is a comment ("Comment A",
  "2 comments", "Delete comment", "@ to reference another comment"), and a frame is only the
  rectangle on the slide ("Click to place a frame"). English and Japanese; the deck page and
  the style page. Local mode and the AWS stack (Web UI via `scripts/deploy_webui.sh`).
- **The deck page is one deck surface: tabs with icons, no tab switch while you edit, and
  loading and failure states.** The four tabs (Brief, Art direction, Outline, Slides) show an
  icon and their word, a check mark once a spec is written, and the Slides count (`done/total`
  while some previews are missing); on a narrow surface only the icons stay. The tab still
  follows the agent (a spec written, the phase changing, the first slide), but not while you
  edit the outline, draw or drag a comment, or type in the surface: the tab it would have
  opened gets a dot, which goes when you open it. A deck with slides opens on the Slides tab
  in Local mode too, and the deck's operations (open, download, present, PDF) show on every
  tab. While a deck is read the surface says "Loading the deck…"; a deck that cannot be read
  says so after about 13 seconds, with the reason and Reload. On a phone, the chat tab keeps
  your unsent outline edits. Notices and the tray's "Change requested" line are read out by
  screen readers from live regions that are always there. Web UI: Local mode and the AWS
  stack's Web UI (via `scripts/deploy_webui.sh`).
- **The deck page's outline reads as a storyline: chapters and their claims, with the chosen
  slide's detail beside it.** Each chapter carries its colour, and the slide thumbnails on the
  Slides tab carry the same colour down their left edge. A slide moves by its grip or with ⌥↑
  / ⌥↓, across chapters too; a claim, a chapter title, a slide's slug and the preamble before
  the first chapter are edited in place. Edits stay while you switch tabs and are saved only
  when you send them, then passed to the chat; a CRLF file keeps its line ends. A deleted
  slide or chapter can be brought back with Undo in the deck's notice. Edit checks mark a slug
  of the wrong shape, a reserved or repeated slug, an empty claim or sub-item, and a `- key:`
  line read as prose. Beside the chat the list keeps its width and the detail narrows, so a
  7-slide deck fits one screen. Web UI: Local mode and the AWS stack's Web UI (via
  `scripts/deploy_webui.sh`).
- **The deck viewer follows the deck while the agent works on it.** A viewer left open
  (the one `check_specs` opened for the outline's review, in the chat or in Kiro CLI's
  browser tab) reads the deck again by itself and draws what changed: a slide that was made
  or made again draws its thumbnail and, when it is the one on the stage, itself; the
  outline loses its "not composed yet"; the Slides tab and the thumbnails say how far the deck
  has got ("2/3", "2 of 3 slides"). The first slide of a deck that had none opens the Slides
  tab, once. It reads every few seconds after a change, once a minute when nothing has
  changed for ten minutes, and not at all while the view cannot be seen.
  Local mode and the AWS stack (SdpmRuntime).
- **The deck viewer in MCP Apps clients is the Web UI's deck surface.** `show_deck` and
  `check_specs` open the Brief, Art direction, Outline and Slides tabs of the Web UI's deck
  page, with its words. A comment is a frame on the slide with a card beside it, and the
  comments are sent from a tray with **Request changes**; after sending, the tray says they
  were passed to the chat and offers to put them back as drafts. The outline is chapters and
  claims with the chosen slide's detail beside it, edited in place; **Send changes** saves
  `specs/outline.md` and then passes the diff to the chat, so the agent no longer applies it
  itself. The Art direction tab can choose a style or a template and pass the choice to the
  chat. A deleted comment, slide or chapter can be brought back with Undo. A slide the agent
  is building is drawn as it changes, and the stage moves to a slide the agent made again,
  not within 3 seconds of choosing one yourself. The thumbnails are always shown, beside the
  slide from 1024 px wide and under it below that; the strip no longer folds. A row of the
  outline no longer opens its slide. Below 481 px the header's controls go to a second row.
  In full screen the art direction's sample slides are one column. A view opened before the
  update cannot send an outline edit; open it again. Local mode and the AWS stack
  (SdpmRuntime).
- **The deck viewer is one height on every tab, and both views are that height from the
  moment they open.** For one deck in a 770 px panel the deck viewer was 561 px on Brief,
  556 on Outline and 669 on Slides, 141 px before the deck arrived, and a tab as short as
  its document (229 px for a brief of three lines), so the conversation under a view moved
  whenever a tab was pressed. The three tabs are now exactly as tall as the Slides tab,
  with a document scrolling in what is under its bar; pressing a tab reports no size to the
  host. A reader who shows a whole document gets the room on that tab and gives it
  back by leaving it. The style gallery opened as a header alone and grew
  twice; it now has its height from the first frame, and opening a style's slides no
  longer adds the bar that names the style to
  the view's height (45 px, taken back on **Back**): the bar comes out of the room under
  it, and a slide is as large as lets all of it show there. While a deck or the styles are on their way, the view says so where they
  will be, with a ring; when they could not be loaded it gives the reason there, in the
  colour of an error, with **Reload**; a deck with no slides and a gallery with no
  styles say that, where the deck viewer offered to "Select a slide" and the gallery showed
  a header over nothing. A reload that fails leaves the deck on screen. Stepping to a slide
  keeps the one before it, dimmed, until the new one lands, instead of emptying the stage
  first. The line a view answers a button on takes no room while it is empty (a view ended
  in 39 px of nothing where its other sides have 12) and is drawn as an error for what went
  wrong. Buttons and menus are 12 px where they were 12.5, the outline's section titles
  16 px where they were 15, and one weight is "bold" where three were. In the gallery a
  card's picture opens the style's slides, as **All slides** does. A view is served by the
  MCP server, so an existing install shows this once that server is updated and the view
  is drawn again. Local mode and the AWS stack (SdpmRuntime).
- **The deck's Brief and Art direction tabs are drawn by the deck surface.** The brief has a
  list of its headings, beside the text when the preview is 761 px or wider and above it
  otherwise; pressing one scrolls there. Its headings are smaller (the title 30 → 20 px, a
  section 18 → 16 px), a line an agent wrapped joins without a space in Japanese, and a link
  opens in a new tab. The art direction's sample slides and the style previews are drawn in
  frames with no scripts and no same-origin access (`sandbox=""`), and the style gallery has
  three columns when the preview is 1024 px or wider and two otherwise (the window's width
  decided before, so an open chat now gives two). A template card shows its name, description
  and whether it is your own, without the strip of its theme colours. The tab is now named
  "Art direction". "No brief yet" and "No art direction yet" are shown when there is none and
  the agent is not working. Local mode and the AWS stack
  (Web UI via `scripts/deploy_webui.sh`).
- **The default look is navy and orange.** The Web UI and the MCP Apps views (style gallery,
  deck viewer) now draw the Navy + Orange theme: a navy ground and navigation, with orange for
  the current tab, the selection, the main buttons and the focus ring. In the Web UI,
  Settings → Appearance → Colour theme → Monochrome restores the previous look; the views always
  draw the default, and still follow a host that passes its own colours. In every theme the
  selected Slides tab now looks like the other three tabs instead of amber (its line is in the
  theme's "here" colour, as much of it lit as the step is done); a slide on the
  Slides screen has the same outline as its thumbnail on the deck list; and the icon of an
  attachment is one grey for every kind of file, where an image was blue and a document
  orange. In the style gallery view the "use this style" button on each card is outlined, and
  the one in the opened detail stays filled. A view now carries only the colours it draws,
  which makes each view about 5 KB smaller. Local mode and the AWS stack (Web UI, SdpmRuntime).
- **The style gallery and the deck viewer are a page on a wide screen.** From 1024 px wide
  the views lay out as the Web UI's pages do: the gallery is a centred column of every style
  under "My styles" and "Built-in styles", and the deck viewer puts the thumbnails in a rail
  beside a slide of at most 1280 px, with Brief in a centred reading column.
  Narrower, nothing in the gallery scrolls inside it any more: it shows the first two rows
  of cards (or of one style's slides) and "Show all (n)", which grows the view to the rest. A
  host that sends no colours gets the Web UI's palette, read from the same file as the Web
  UI's (`tokens.css`), and the host's own page shows through behind the view. The thumbnail
  strip scrolls to the slide on the stage. The `ui://` resources declare the display modes
  they support.
  Local mode and the AWS stack (SdpmRuntime).
- **The style gallery looks like the deck viewer.** The two views a server draws in a
  conversation had parted. The gallery had a stylesheet of its own, written before the deck
  viewer's settled: its header held two bordered drop-downs where the deck viewer has icons,
  and its buttons were another button. Both views now start from one stylesheet and one set
  of icons, and the gallery's header is the deck viewer's row: its heading and the count of
  styles, then language and colour theme behind one settings button, the fold button, and a
  full-screen button, which it did not have. The row is 34 px in both. **All slides** no
  longer asks the host for the whole screen: the full-screen button is the one thing in a
  view that changes the host's layout, as in the deck viewer, and **Back** no longer ends a
  full screen the reader had chosen themselves. In full screen a slide is as wide as lets
  all of it show, where a slide as wide as the screen ran past the bottom of it. A view is
  served by the MCP server, so an existing install shows this once that server is updated
  and the view is drawn again. Local mode and the AWS stack (SdpmRuntime).

### Removed

- **`app_action` has no `outline_edit` any more.** The deck viewer saves an outline edit
  with `save_outline` and then passes the diff to the chat, so the action that returned a
  diff and wrote nothing is gone. Only sdpm's own views call `app_action`; a view opened
  before the update shows an error when it sends an outline edit and works once it is opened
  again. Local mode and the AWS stack (SdpmRuntime).
- **`start_translation` and the translate role document are removed** (#829). Translating a
  deck is now an edit the orchestrator makes, entered through `start_presentation` like
  importing a PPTX or syncing hand edits: `sdpm/references/workflows/translate.md` became
  the `translate` guide (`read_guides(["translate"])`), and the `sdpm start translation` CLI
  subcommand is gone with the tool. The `sdpm-translate` prompt, the `sdpm-translate` ACP agent
  and the local Web UI's translate entry still exist and now start the orchestrator with the
  request. A client or script that called `start_translation(deck_id, language)` calls
  `start_presentation()` and asks for the translation instead. The `translate` guide tag stays
  valid; `list_guides("translate")` lists those guides, and the `translate` guide sends the
  orchestrator there. Local mode and the AWS stack (SdpmRuntime).

### Fixed

- **A Stop during a compose's retry backoff now ends it as cancelled.** When the spec
  check (`check_specs`) or the final build (`generate_pptx`) hit a transport error and
  the Stop landed while it waited to retry, the compose could end before the Stop's
  cancel ran: the task failed with "check_specs not called: the work was stopped", or
  the report read `status: completed` with a `build_error`. Both now give the cancelled
  report. AWS stack: redeploy SdpmAgent.
- **A chat tab that reconnects no longer shows another tab's work as the rest of its reply.**
  A tab that lost its connection asked to resume from the last event number it had. Those
  numbers start at 1 again when the session is made again (a new agent instance, or the
  session reopened), and the server only keeps the current work period. So a tab that came
  back after another tab started a new period, or after a restart, was told it had
  everything: it lost the end of its reply and took the other tab's answer into it. The
  server also said `complete: false` when it had dropped events over its size limit, and the
  page ignored it. Now each session's events carry a ring id, the tab resumes from (ring id,
  number), and the server says `complete: false` when the tab missed events it cannot send
  again. The tab then keeps what it showed and adds a note to reload the page.
  AWS stack: redeploy SdpmAgent, then the Web UI (`scripts/deploy_webui.sh`).
- **A comment's card no longer covers its frame in a narrow window, and an interrupted drag
  leaves nothing behind.** The card went to the right of its frame, or to the left when the
  right had no room, even where neither side had room, and then sat on top of the frame. It
  now goes below the frame, or above it, before it covers anything. A drag that the browser
  takes away mid-way (the pointer capture is lost) is cancelled, so no half-drawn frame stays
  on the slide and a frame being moved goes back to where it was. An Esc that the comment
  tool used (closing a card, clearing a selection, leaving the tool) is no longer passed on
  to the browser. Local mode and the AWS stack (Web UI via `scripts/deploy_webui.sh`).
- **A rebuilt slide no longer puts one shape id on two shapes.** A group or shape the
  import keeps as verbatim XML (a rotated group, a group with a fill of its own, scaled
  vector art, WordArt) is written back with the ids it had in the source file, and
  references inside that XML name shapes by them — a connector's endpoints, preserved
  animation timing. Every other shape is numbered by python-pptx from the ids the slide
  holds at that moment, which does not yet include those, and a group is numbered by
  filling the lowest gap, so a built shape could land on an id the raw XML was about to
  bring in. Nothing visibly broke, but a reference aimed at one of the two shapes could
  resolve to the other. The built shapes now move off those ids; the raw XML keeps them,
  whether it is written on the slide or arrives through an `include`. A video that moves
  takes its play control with it, which names the video by that id. Rebuilding eight
  imported decks: 23 of 339 slides carried a repeated id before, with 149 ids in total,
  and none do now. Two copies of one imported group on a slide still share their ids:
  neither can give way without the references inside it being renumbered too. Local mode
  and the AWS stack (SdpmRuntime).
- **A run_python preview no longer loses its icons when the next call finishes first.**
  Each remote build used to point the process-wide asset lookup at its own temporary copy
  of the icons and delete that copy when it ended. A run_python's previews and live-preview
  compose run in the background for a few seconds, so when the next run_python or
  generate_pptx on the same server ended first, the earlier render looked for its icons in
  a deleted directory and failed with `Missing assets`. Now each call resolves icons
  against its own copy (`assets_dir_scope`), and its background job keeps that scope.
  AWS stack: redeploy SdpmRuntime.
- **A steer from an older chat tab no longer puts its expired token back.** A session's MCP
  requests use the token of the latest message, and each tab sends the token it connected
  with. So when a user had two tabs on one session and the older tab steered after its token
  expired, the session's MCP requests went out with that token and were refused (401) until
  a tab sent a fresh one. Now the session keeps the token that expires last (`exp`), and a
  token whose `exp` is missing or unreadable never replaces one that has an `exp`.
  AWS stack: redeploy SdpmAgent.
- **A stopped AWS agent no longer hangs when SIGTERM lands inside a lock.** AgentCore's
  SIGTERM (StopRuntimeSession, an idle reclaim) runs on the main thread between two
  bytecodes. When it landed while that thread held a turn's stop event lock (a Stop from
  the Web UI) or the session runtime's loop lock (a prompt, widest on the first one), the
  handler waited for itself: the exit watchdog never started, the sessions and MCP clients
  were not closed, telemetry was not flushed, and the process hung until the platform
  killed it. The handler now only closes the write gate and starts the watchdog; the turns
  are stopped on a side thread. AWS stack: redeploy SdpmAgent.
- **A styled-text link can now be colored, bold or italic.** `{{#FF0000,link:URL:text}}`
  and `{{bold,#FF0000,14pt,link:URL:text}}` build one linked run with those styles, and
  `{{#FF0000:{{link:URL:text}}}}` is read the same way. Before, only a size could come
  before `link:`: with a color the link was dropped and the URL printed as text, and the
  nested form printed its tag. A tag that names `link` but cannot be read (link not last,
  a `}` in the URL) is now reported by lint as `broken-link-in-styled-text`. PPTX import
  keeps a link's own color, bold and italic; a link in the theme's link color stays plain.
  Local mode and the AWS stack (SdpmRuntime).
- **An SdpmData deploy no longer deletes the asset sources an organization uploaded.**
  The bundled icon catalogs were deployed to `assets/` with CDK's default prune, so every
  deploy deleted each `assets/<source>/` that `scripts/upload_assets.py` had put there.
  Each bundled catalog now deploys into its own prefix (`assets/aws/`, `assets/material/`)
  and prunes only there, and `upload_assets.py` refuses those names as `--source`. AWS
  stack: redeploy SdpmData; sources already deleted by an earlier deploy need uploading
  again.
- **Comments on a style's slides are sent with the right coordinates, and the comment card
  keeps the keyboard.** On the Styles page the comment layer was about 1,920 px wide over a
  slide of about 830 px, so a frame was sent with its x and width shrunk to less than half
  (a frame over the middle of the slide went out as `[212, 271, 423, 542]` instead of about
  `[480, 270, 960, 540]`). Drawing the first frame opened the chat and moved the focus to the
  chat input; the focus now stays in the frame's card. Esc on a button of an open comment card
  on a deck closed the chat as well; it now closes the card only. Opening `/styles/#<name>`
  directly no longer gives a hydration error. Local mode and the AWS stack (Web UI).
- **SVG icons drawn in `currentColor` take the theme or `iconColor` colour in pptx.** Such
  icons (a root `fill="none"` with `stroke="currentColor"`, as line icon sets draw them) came
  out as invalid SVG and were not drawn. Local mode and the AWS stack.
- **Small faults in the deck viewer and the style gallery.** Where a scrollbar takes room
  (Windows, Linux, a Mac with a mouse) a view could keep a scrollbar with nothing to
  scroll, and was then 15 px narrower and its slide 8 px shorter, so one tab had two
  heights depending on the tab it was reached from; a view's own page no longer scrolls
  while its frame fits it, and still does in a frame the host does not make tall enough.
  In full screen on a screen wider than a slide, the Slides tab was 99 px taller than the
  screen and its thumbnail strip was under the bottom of it; the slide is now sized by the
  room between its own rows. Every slide with a dark background had a light hairline down
  its right edge and along its bottom in a dark view. The hint under the slide was three
  lines where it was written as one row. The deck's own name in the header lost its last
  letters while part of its folder path was still shown. A filled button in the dark theme
  was white on a light blue at 2.85:1 and is now 4.63:1 (WCAG AA asks 4.5:1). A long slug
  ran a narrow panel off its side. Under 480 px the Slides tab was a button with no
  accessible name, and the tabs now name their panels. A deck of one slide was counted as
  "1 slide" in Japanese; the Outline tab, the gallery's "yours" mark and its
  previews' titles are in Japanese when the view is; and each card's buttons say which
  style they are for, where every card's read "Use this style". A view could also report
  its inline size to a host that had just taken it to full screen. Local mode and the AWS
  stack (SdpmRuntime).
- **Status colours are readable in the light scheme.** In the Web UI's light scheme the error
  red was 3.3:1 against the page (2.7:1 where the lighter red was used for text) and the
  warning, success and info text colours were between 1.65:1 and 3:1. Every theme's status
  text now reaches 4.5:1 on the page, on cards and on the chat panel, and on the faint tint of
  its own colour it sits on; in Monochrome the light error red is `#ac0019`. The words of an
  error toast (Styles, Templates, Assets) follow the same red, where they were a pale red that
  could not be read in the light scheme. Inline code in a chat message and the "Recommended"
  badge of a question card are held to 4.5:1 as well, and so are the words of a soft button
  (Create on Prompts, Save in a preset or an asset, "Edit with AI" on a style, the default
  badge of the model picker), which take a darker or lighter form of the theme's "here"
  colour. The chevron of the model picker and the "Custom" label of a style or a template are
  no longer thinned. The reds are one family per scheme: in Monochrome's dark scheme the two
  lighter and stronger reds become `oklch(0.65 0.2 25)`, the red its errors already had, for
  fills and lines, and `#ff706a` for words. Local mode and the AWS stack (Web UI).
- **Status words read on the tint they sit on.** The words of an error toast, of a delete
  button under the pointer, of a notice and of a "Public" badge sit on a faint tint of their
  own colour, where they were between 3.1:1 and 4.4:1. Every theme's red, yellow, green and blue
  words now reach 4.5:1 on those tints as well: the light reds are darker (in the default theme
  `#c8063a` → `#9e002b`), the dark reds lighter (`#f14d4c` → `#ff7c90` in the default theme,
  `#ff647a` → `#ffa2a9` in Gruvbox-inspired), and the light warning, success and info words a
  little darker. The default theme's dark red moves towards pink (fill `#fb2c36` → `#ef4a6e`)
  so that it stays apart from its orange. The words of a soft button in "here" follow by a
  shade where they sat close to the new reds or to the comment yellow. Local mode and the AWS
  stack (Web UI, and the MCP Apps views, which draw the default theme).
- **Stop no longer waits for compose_slides' own MCP calls.** compose_slides made its
  spec check (`check_specs`, which backs off 2-3 s on a transport error), its composer
  prompt fetch and the final `generate_pptx` build (tens of seconds) as blocking calls on
  the chat's event loop, so a Stop during one of them, and the chat's events, waited for
  the call to end. These calls now run on a worker thread: Stop ends the compose at once,
  the call in flight finishes alone with its result dropped, and no retry starts after the
  Stop. AWS stack: redeploy SdpmAgent.
- **The build summary names a slide by its placeholder title** (#800). A slide whose title is
  set through `placeholders`, the way the bundled guides build slides, printed as
  `page01 - (no title)` in the `generate_pptx` summary while the built .pptx carried the text.
  The summary now reads placeholder `"0"`, the one the builder fills as the title, so a body or
  subtitle placeholder is never used as one and `"0": ""` means the slide has no title. It
  accepts the object form `{"text": ...}` and drops Styled Text markup. The speaker-notes heading
  (`speakerNotes: "markdown"`) reads a slide the same way, so a slide whose only placeholder is
  a body one now has no heading text where the body text used to be printed as the title. Local
  mode and the AWS stack (SdpmRuntime).
- **The deck viewer's Brief tab reads a brief as it is actually written.** A brief for a
  real deck is wrapped at a column, its marks straddle those wraps, and its tables carry the
  deck-relative path of every asset. Four things went wrong with that, all of them visible
  only once the view is laid out. Every line of a wrapped paragraph became a paragraph of its
  own and every continuation line of a numbered item became a new item, so a list of four read
  1, 2, 3 and then 1, 2, 3 again; a list that resumes after a table started over at 1 rather
  than at the number it is written with. A mark the wrap split in two was left as its
  characters, and `code` inside a bold phrase showed its backticks. An asset path has nowhere
  to break, so the table holding one was as wide as the path: it ran 800 px past the text and
  under the list of headings, and the whole document scrolled sideways — as did the brief at
  any width under 760 px, where the text was sized to its own content rather than to the
  panel, 593 px of it in a 262 px panel. The deck's name in the header is the whole path of
  its folder for a local deck, and asking for that width sent the toolbar to a second row
  under the tabs, which in turn opened the settings panel partly outside the view. The
  folders of a path now give way before the deck's own name, the toolbar keeps its row, a
  table too wide for the column scrolls inside its own box, and the settings panel is moved
  back inside however narrow the panel is. Writing indented under a bullet stays inside that
  bullet instead of ending the list. Local mode and the AWS stack (SdpmRuntime).
- **The picture of a block, and the HTML deck check's PNG, show the end of a transition
  that another transition started.** When a transition ending moved a value that a second
  transition follows (a registered custom property inside a `transform`, say), the build
  finished the first one and took the picture while the second was still under way, with no
  warning: a stack of layers that opens was pictured closed. The build now finishes what
  finishing starts, up to ten times. Local mode and the AWS stack (redeploy SdpmRuntime).
- **Translating a deck no longer needs a shell** (local installs). The translate role ran
  `scripts/translate_extract.py` and `scripts/translate_apply.py` from a shell, which the
  Kiro CLI agent `sdpm register` writes, the Web UI's translate agent and Claude Desktop do
  not have: an agent there reported it could not run the scripts and rewrote the slide JSON
  by hand. The two steps are now `run_python` helpers in the deck being translated:
  `translate_extract()` writes `translate/translation_map.json`, `translate_apply()`
  (`dry_run=True` to preview) writes the filled values into the slides and rebuilds the deck.
  They run the same scripts the CLI runs, and `run_python` keeps its limits: user code still
  cannot import, and both helpers read and write inside the deck folder only (a symlink
  leading out of it is refused). On the CLI,
  `scripts/translate_extract.py <deck> --dictionary-only` writes the dictionary
  (`--target-lang` without that flag still copies and extracts in one go).
- **Translucent greys in the Web UI no longer take a pink cast.** A grey drawn see-through
  or mixed with another grey (the Outline tab's pinned toolbar and the keyboard help under
  it, a chosen answer in the hearing card, tag suggestions; in the light theme also inline
  code in the chat and the hover and focus outlines of the outline's fields) was mixed in a
  colour space with a hue angle. A grey has no hue there and landed on red, so the surface
  came out pinker than the page behind it. These mixes now keep the grey's own tint: the
  toolbar goes from `#f8f6f6` to `#f7f6f4` in the light theme and from `#100e0e` to
  `#0f0e0c` in the dark theme. Local mode and the AWS stack (Web UI).
- **`code_to_slide` rebuilds the PPTX when it rewrites an include.** A slide that already
  used `includes/<name>.json` kept the old code in the downloadable PPTX and its previews
  until some other edit rebuilt the deck. The tool now rebuilds the PPTX the way a
  `run_python` write does. Local mode and the AWS stack (SdpmRuntime).
- **`dataLabels: true` on an area chart now draws the labels.** Before, it drew none: the
  area template's own label settings kept every value hidden, so `dataLabels` and the
  format given with it had no effect on an area chart. Local mode and the AWS stack
  (SdpmRuntime).
- **`run_python` no longer stops on a broken symlink in a deck (#824).** A link in
  `slides/` or `includes/` whose target was missing made `run_python` fail with a bare
  `FileNotFoundError` before the code ran. Such links are now skipped and named under
  `warnings.brokenLinks` in the result. Local mode.
- **`run_python` says which files it wrote that a deck does not keep.** The cloud server
  stores only the places a deck keeps (`deck.json`, `deck.css`, `slides/`, `specs/`,
  `includes/`, `attachments/`, `reviews/`), so a file written anywhere else, such as
  `data/stores.csv`, was dropped without a word and the next composer found no data. On the
  AWS stack the result now lists such files under `notSaved` (they are still not saved); on a
  local install it lists them as kept here but not saved on the cloud server, and the files
  stay. Files that were there before the call and files the server writes itself (build
  outputs, previews) are not listed. The list of kept places is now defined once in
  `sdpm.engine.schema` (`KEPT_DECK_PATHS`), and the orchestrator's brief rule says that
  source data it puts together goes under `attachments/` (outside the read-only
  `attachments/imports/`). Local mode and the AWS stack (SdpmRuntime, SdpmData).

### Security

- **A deck or HTML block framed in the Web UI can no longer send its frame to another site.**
  A policy inside a document cannot stop the document navigating itself, so a slide script or
  an imported block could replace the player or the slide view with another site's page. The
  Web UI pages now carry a Content-Security-Policy whose `frame-src` names only where decks
  and blocks are served from (`sdpm/sdpm/engine/html/outer_page_csp.json`); the documents
  themselves are not changed. Local mode (rebuild the Web UI: `sdpm update`) and the AWS stack
  (redeploy SdpmWebUi).
- **No HTML deck URL lives longer than 15 minutes.** The 4-hour presigned Present URL is
  gone, and with it the accepted risk that anyone holding the link could open the deck until
  it expired, even after the deck was made private. Present fetches the 15-minute in-app URL
  after sign-in, and the deck page's frame-src applies to it. AWS stack (redeploy SdpmWebUi).
- **The MCP Apps deck viewer carries a Content-Security-Policy of its own.** A host that gave
  the view no policy left an HTML block free to load from the network and to send its frame to
  another site. The view now sets a `<meta>` policy (`mcp-view` in
  `sdpm/sdpm/engine/html/outer_page_csp.json`) that every block inherits, an imported complete
  document included; the documents themselves are not changed. The policy has no
  `'unsafe-eval'`, so a block that calls `eval` gets an error in the viewer. Local mode and the
  AWS stack (redeploy SdpmRuntime).

## [0.21.1] - 2026-12-09

### Fixed

- **The deck list no longer takes seconds to open with many decks** (AWS stack). Each
  thumbnail URL was signed by starting `openssl` with the CloudFront private key written to a
  temp file, about 26 ms a URL: 13 s for a list of 499 decks on the development deployment,
  now 1.6 s. The deck detail and slide search paid the same per slide. URLs are now signed in
  the API's own process with the key parsed once, and the key is no longer written to disk.
  A thumbnail also keeps its URL for up to 15 minutes (a signed URL is valid for 15 to 30
  minutes, where it was exactly 15), so reloading the list reads thumbnails from the
  browser's cache, and the Web UI loads a card's thumbnail when the card comes into view.
  The list, the public list, favourites and the chat-history ownership check read every page
  of their DynamoDB query, where a user with more than 1 MB of deck records got a list with
  the rest left out. Redeploy SdpmWebUi (the API Lambda) and the Web UI
  (`scripts/deploy_webui.sh`).

## [0.21.0] - 2026-12-09

The deck viewer in MCP Apps clients puts the slide first, at the deck's own shape, with a
strip of slides that folds away; it reads the Brief and the Outline as documents, lets you
edit the Outline field by field, follows the host's theme and reads in Japanese or English.
A build and a text measurement now name the deck's fonts this machine does not have, an
inline `{{font=…}}` with a Latin family no longer sets Japanese text in it, speaker notes are
written whatever the template's notes master holds, and `measure_slides` reads every text
inside a group. Agents recover when a reply stops at the output limit with only thinking or
mid-call, and a message to a composer is no longer lost without a word. Parallel builds of a
Local HTML deck publish the newest slides, overlapping style, pin, guide and template changes
in the Web UI no longer lose each other, and preview and download readers keep up with a
rebuild.

### Upgrading from 0.20

**Cloud deployments.**

- Deploy all stacks (`scripts/deploy.sh`), in any order, and the Web UI
  (`scripts/deploy_webui.sh`). Nothing in `infra/config.yaml` changes.

**Local installs (`sdpm update`).**

- **Japanese text in a Latin `{{font=…}}` is now set in the deck's Japanese font.** `font=`
  names the East Asian font only for a family that sets CJK text (Meiryo, Yu Gothic, Noto Sans
  JP, …). To set Japanese text in a family the engine does not recognise, add
  `{{eafont=…}}`.
- **A placeholder's `fontColor` no longer recolours text you coloured inline**, and its
  `fontSize` now applies. Speaker notes are written in the notes page's own colour, not the
  deck's text colour.

### Added

- **The translate role says what a variant may change.** `workflows/translate.md` now
  separates what a translation keeps — the claim, the order, what each drawing means — from
  the geometry it may change, because Japanese sets wider and taller and on some slides
  keeping the source's boxes and looking right are incompatible. It also names two things
  about an imported deck: `lineSpacingPt` arrives per paragraph and overrides a percentage,
  so headings equal in position and size still sit at different heights; and nothing adds the
  space between Japanese and Latin, which the LibreOffice preview adds and PowerPoint does
  not. Local mode and the AWS stack (SdpmRuntime).
- **A build and a text measurement say which of the deck's fonts this machine does not have**
  (#721, part 2). A preview is laid out with the fonts LibreOffice finds, and fontconfig
  answers a request for a font that is not installed with another one and no error:
  `fc-match "Ember Modern Text"` prints Amazon Ember and exits 0. The substitute has other
  advance widths and line heights, so wrap positions and the overflow and collision findings
  were taken against metrics the deck does not have where the font is installed, and nothing
  in the render showed it. `generate_pptx` now adds one warning naming the fonts that came
  back as another family, and the `measure_slides` report ends with a "⚠ Fonts not found on
  this machine" line naming them, since its sizes were then measured in substitutes. The
  fonts asked about are the ones the slides' runs name, plus the theme's and the layouts'
  where a run leaves its font to them. The check runs fontconfig's `fc-match`; on a machine
  without it the build says the fonts were not checked instead of passing in silence (the
  measure report does not repeat that on every edit). It does not say which font is used
  instead: fontconfig's answer for a bare name need not be it (for Meiryo UI on one machine
  it was Cantarell, which has no Japanese glyphs).
  `SDPM_FONT_CHECK=none` turns the check off. HTML decks are not checked. Local mode and the
  AWS stack (SdpmRuntime; its image installs Noto Sans and Noto Sans CJK JP only).
- **The deck viewer and the style gallery paint in the host's theme, and offer the reader
  Default / Dark / Light.** Both views read the palette the host sends
  (`hostContext.styles.variables`, the spec's style-variable keys) and the theme beside it,
  and follow a theme change under them; before this they declared a light fallback for every
  colour and never read the host's, so a view sat white inside a dark dashboard. A host that
  sends no palette, or none this view trusts, now falls back to a light/dark pair resolved
  against the scheme in force rather than to the light half — so the OS decides when the host
  says nothing. That is a change in behaviour for such a host: with the OS in dark mode the
  view paints dark even where the host's own page is light, which is the spec's fallback
  guidance, and the theme control is the reader's way out of it. The theme control in each view's header overrides all of that: Dark and Light
  drop the host's colours (they belong to the host's theme) and paint the view's own, and the
  reader's choice stands while the host changes its own theme. The choice lasts as long as the
  view is mounted — a view frame has no origin, so there is nowhere to remember it.
  A host colour is only used when it is a CSS custom-property name with a value that cannot
  end the declaration, which keeps a `color-mix()` wash and refuses an injected `;}`.
  Local mode (`sdpm update`) and the AWS stack (redeploy SdpmRuntime).
- **The views sit on the host's own ground, not on a bordered card.** They painted the
  document with their own fallback colour and declared `prefersBorder: true`, which reads as
  a box bolted into the conversation. Both views now paint the host's *primary* background —
  the colour the host's own page uses — and declare `prefersBorder: false`, so the view meets
  the conversation on the same ground and the host adds no frame of its own. (Leaving the
  document unpainted was the first attempt, following Claude's guidance; measured in Kiro
  Crew it shows the card its panel draws the frame as, so the view came out lighter than the
  chat around it and lighter than the slide inside it.) The surfaces that need a colour of
  their own (text fields, the slide stage) keep one, and an empty stage is outlined, because its fill is the host's
  secondary surface and a host that draws the frame as a card uses that same colour for the
  card; a stage holding a slide is not outlined, since the slide fills it. Alongside the palette they now take the host's font families (`--font-sans`,
  `--font-mono`), corner radii (`--border-radius-sm/md/lg`), border width
  (`--border-width-regular`) and safe-area insets, each with the value the view drew before
  as its fallback, because a host sends these independently of the colours and of each other.
  No font is fetched: the views still declare no CSP and request nothing over the network, so
  a host font served from the host's own origin is not loaded and the local stack stands in.
  Local mode (`sdpm update`) and the AWS stack (redeploy SdpmRuntime).
- **The deck viewer puts the slide first: a strip of slides that folds away, and the deck's
  own shape.** The list of slides was a sidebar taking a third of the width to show what fits
  in a row of thumbnails, so the slide had two thirds of the panel. It is now a strip under
  the slide that starts folded to one line (`6 slides` and `Show`), and the slide takes the
  panel's width — or, for a deck that is not 16:9, as large as it can be without being cut or
  stretched: a 4:3 or a portrait deck is bound by the band's height and centres instead. The
  band is a function of the panel's width, never of the frame's height, because the frame is
  as tall as the view last reported and measuring against that would feed itself.
  The shape is the deck's `slideSize` where deck.json declares one, and otherwise the shape a
  preview draws, which the deck view now carries as well: a deck written from the schema
  default carries `slideSize: {}` while its template may be any shape, and taking 16:9 for one
  of those left a band of the view's own background above and below the slide. The px a
  review's rectangles are counted in do not change, so nothing a review records moves.
  Each thumbnail in the strip draws itself as it comes into view. Before, it stayed empty
  until its slide had been selected, so the strip only filled in as the slides were clicked
  through. A preview costs a tool call, so they are fetched one at a time and a slide the strip
  has not been scrolled to is not fetched at all.
  The header lost its word buttons for icons (`Brief` / `Outline` / `Slides` keep their
  labels), and the slide's number, title and slug moved to their own line above the slide
  rather than onto it, where a deck's own content lives. A button is a background on hover now
  rather than a bordered box, the thumbnails carry each slide's state as a dot, and the note
  and the send button arrive with the first mark instead of standing empty under every slide.
  The deck's path gives way first as the panel narrows; under 480 px the tabs keep their icons
  and drop their words, and the theme's own icon goes; narrower still, the controls wrap as one
  block, so the row breaks after the tabs or not at all and no control is ever off the side of
  the panel. There is no width in that last rule, because the width the controls need depends
  on how the platform draws a `<select>`.
  `←` / `→` move between slides, on the Slides tab only, and `F` goes full screen — which a
  view only receives once the reader has clicked inside it, and never while the focus sits in
  one of its own fields or on a control that reads the arrows itself.
  The style gallery is not restyled in this change.
  Local mode (`sdpm update`) and the AWS stack (redeploy SdpmRuntime).
- **The deck viewer reads and edits its Brief and Outline as documents, and no tab is taller
  than the slide.** `specs/brief.md` is markdown, and the Brief tab was the file's own
  characters in a monospace block: 102 lines of one real brief with every heading, bullet and
  table still spelled out in the marks they are written with. It is now the document it is
  written as — headings, lists, tables, quotes, code, and a bullet opened with a warning sign
  as the warning it is — with a list of its headings beside it to move around in. A link is
  its words with its address beside them, because a view fetches nothing and the bridge offers
  no way to open one.
  Both tabs are now as tall as a slide of this deck and scroll inside that, so opening one
  never makes the view taller than the Slides tab; that brief had grown the view to 2300 px,
  and the reader scrolled the whole conversation to get past it. A control in each tab's bar
  lifts the cap and gives the whole document, as a choice rather than as what a tab does on
  its own. In full screen the host owns the frame's height, so both tabs are bound by it as
  the slide is, where the cap against the panel's width ran past the bottom of a wide screen.
  The Outline tab leads with the slides. The writing that opens an outline says how the deck
  was planned, and spelled out in full it filled the panel — on a real deck not one slide was
  on screen until the reader scrolled; its first line is the deck's title and the rest folds
  away. A slide is a row with its number, slug, what it says and whether it has been composed,
  and its `body` / `visual` / `evidence` are chips that open one at a time, where four slides
  of them in full were the whole panel. Writing between the slides is kept, where the read
  view used to drop it.
  `check_specs` is reported by kind, not by line: eight warnings of the same sentence, one
  line each, was a box taller than the outline it was about. Each kind is said once with the
  slides it names as chips that go to the slide's own row, the row is marked, and the banner
  starts closed while the outline passes and open on an error, which is what holds up
  `Outline looks good`.
  Editing the outline is now field by field, the way the Web UI does it: the slug, the
  message and each sub-item, with move, duplicate, delete, add slide, add section, undo and
  redo, a count of the lines not yet sent, and the change itself in a drawer. Before, it was
  the whole file in one textarea, where the reader counted indents to find the slide a warning
  named. A field is one line of the file: Enter adds nothing and a pasted line break becomes
  a space, so a slide never loses the lines written under it. A line nobody edited is written
  back exactly as it came, so the agent is never handed
  a diff of the whole file reformatted, and what this edit runs into is told apart from what
  `check_specs` said about the file on disk.
  Local mode (`sdpm update`) and the AWS stack (redeploy SdpmRuntime).
- **The deck viewer and the style gallery are read in Japanese or English, and offer the
  reader Default / English / 日本語.** Default is the reader's own language: the locale the
  host sends if it sends one, and otherwise the browser's. Every word each view says of its
  own — tabs, buttons, counts, the hints and every status line — is in the language chosen,
  and `<html lang>` says which. What the deck holds is left as its author wrote it: a brief,
  an outline, a slug, a style's name and what `check_specs` found are the user's and the
  tool's words, so an English deck does not half-turn into Japanese around its own text.
  Each view carries its words as one pair per key (`edit: ["Edit", "編集"]`), so a key with
  a language missing cannot be written down and there is no second file to keep in step; a
  word that counts or names something is a function of what it says, because "1 slide" and
  「1 枚」 do not count alike. The chrome's words are set from that one place rather than
  typed into the markup, which is why the views' own attributes carry none.
  Language and colour theme are settings rather than things to reach for while reading a
  deck, so both sit behind one button at the end of the header: two drop-downs in the row
  competed with the tabs for attention and ran 47 px off the side of a 300 px panel. The row
  is icons only now and fits at every width.
  Local mode (`sdpm update`) and the AWS stack (redeploy SdpmRuntime).

### Removed

- **Pull requests no longer get the "Blog label" check**, which failed until a maintainer added a `blog:*` label and blocked nothing.

### Fixed

- **The agent's MCP clients start and stop when they should around a reconnect or a close.**
  Five races in the AWS stack's agent (redeploy SdpmAgent):
  - A Presentation Maker client whose reconnect fails keeps its holders, and one whose
    holders all left during the reconnect stops instead of running on with none.
  - A tool call made while another call reconnects the client waits for it and is sent,
    instead of failing with "the client session was not initialized".
  - One failed liveness check (a server error) no longer stops the AWS Knowledge or AWS
    Pricing client that the session's Agent and its composers still use; it is tried once
    more first.
  - SIGTERM's close stops an AWS Pricing or AWS Knowledge client that was still connecting.
  - A session closed (evicted, SIGTERM) while it prepares or starts a turn stops the client
    and Agent built after the close, and that turn fails.
- **Choosing a slide in the deck viewer no longer takes the chat to full screen.** The first
  click on a slide in the list asked the host for full screen, and a flag then suppressed it
  for the rest of the session once the reader had left full screen by hand — so the same
  click sometimes changed the layout and sometimes did not. Selecting a slide now only
  selects it; the full-screen control is the one place the view asks for a display mode.
- **A shape with no transform no longer stops the build.** A `p:sp` without an `a:xfrm` is
  legal OOXML, and PowerPoint takes its position from the placeholder or the layout. The layout
  balance check read `shape.left` on every shape, so a deck carrying one, such as a `rawShape`
  the importer kept verbatim, raised `TypeError` after the PPTX had already been written. The
  check now skips a shape with no position of its own, as it already did for placeholders.
  Local mode and the AWS stack (SdpmRuntime).
- **`measure_slides` reads every text inside a group, and judges it against what is behind
  it** (#808). LibreOffice writes a group as one node around its members, and the measurement
  and the layout judgments both took that node for one shape: a group got one row, the first
  box in it with the first text in it, and its other texts none. So overflow and collisions
  inside a group went unreported, a label beside a bar in its group was said to overflow the
  bar, and text near a group was read against the group's last fill colour. Each member is
  now measured and judged as the shape it is, nested groups included, so a grouped figure
  gets the rows and findings of the same shapes ungrouped. Contrast is also now against the
  topmost fill painted under the text, grouped or not: a card on a panel is read against the
  card, where both cover the text and the panel used to win; text covered by a later fill is
  not judged. A text LibreOffice turned (a rotated shape, or a member of a group flipped
  vertically) is judged where it is drawn instead of where it would run unturned, which for
  an imported flipped figure was off its own card; slanted lines are not judged for
  collision. A deck with groups gets more rows, and findings it was missing. Local mode and
  the AWS stack (SdpmRuntime).
- **A bar chart's gradient point XML sits where the schema puts it** (#700). A series'
  `_pointXml` was appended to `c:ser` last, so a bar chart wrote `c:dPt` after `c:cat` and
  `c:val`, while `CT_BarSer` orders it before them. PowerPoint tolerates the order; strict
  consumers and validators reject it. The gradient point is now inserted before `c:dLbls`,
  `c:trendline`, `c:errBars`, `c:cat`, `c:val`, `c:shape` or `c:extLst`, and after any point
  python-pptx already wrote, so a chart with both `pointColors` and `_pointXml` keeps both.
  Local mode and the AWS stack (SdpmRuntime).
- **`lint` reports a styled-text tag broken by a brace.** A styled-text tag ends at the first
  `}}`, so a `}` in the styled text has to be written `\}`, which the spec guide never said.
  Without it the tag closes at that brace: with nothing after it the brace alone loses the
  style, and with text after it the tag does not match and `{{font=Consolas:` goes onto the
  slide exactly as written. Both are silent at build time, and both come up for the same
  reason — a JSON snippet set in a code font, where every brace is a `}`. `lint` now reports
  it as `unescaped-brace-in-styled-text`, and the guide documents the escape. The parser is
  unchanged, so no existing deck renders differently. Local mode and the AWS stack
  (SdpmRuntime).
- **Lint stops calling a lowercase OOXML preset an unknown shape** (#713). The builder
  writes a `shape` name it has no mapping for straight into the geometry, so any preset
  draws, and lint let a camelCase one through on that basis (`round2SameRect`). A preset
  whose OOXML name is all lowercase has no uppercase letter to recognise, so lint could not
  tell `heart` from `rectangel` and reported 20 working shapes — `heart`, `cube`, `moon`,
  `octagon`, `teardrop`, `sun`, `plaque`, `wave`, `ribbon`, `frame`, `can`, `bevel`,
  `corner`, `funnel`, `plus`, `decagon`, `heptagon`, `dodecagon`, `ellipse`, `rect` — as
  typos. Those names are accepted now, a lowercase typo is still reported, and a test
  derives the set from the same enum the builder's map is built from, so the copy lint keeps
  (it stays free of python-pptx) cannot go stale. `slide-json-elements` now says the
  pass-through exists at all, which it never did, so a composer can reach these shapes.
- **`show_deck` names its view on the result too, so the deck viewer opens after a host
  reconnects.** SEP-1865 associates a tool with its `ui://` resource in the tool's
  declaration, which a host reads once when it lists the tools. A host that reconnects to the
  server after that — because the server restarted, or because it pools connections — holds
  no declaration for the new connection and renders the result as plain text; `show_deck`
  does nothing else, so the call is lost. Its result now carries `_meta.ui.resourceUri` as
  well. **That is a hint outside the spec**, where the declaration is the only source: a host
  that follows the spec ignores an unknown `_meta` key and is unaffected, and Kiro Crew's
  gateway reads it, which is where this was seen to fix the lost call. `check_specs`,
  `list_styles` and `app_action` results are unchanged: their payload is what the model
  reads, and the view beside them stays on the declaration.
- **Lint no longer crashes on non-object entries.** A `freeform` `path` entry or a
  `chart` `series` entry that is not an object now produces a diagnostic
  (`freeform-invalid-cmd` / `chart-series-not-object`) instead of raising
  `AttributeError`.
- **Speaker notes are written whatever the template's notes master holds, and a placeholder's
  `fontSize` is applied** (#719). Two places where a deck asked for something and the build
  dropped it without a word.
  A notes slide gets its placeholders from the notes master. PowerPoint writes the body
  placeholder onto the notes slide itself, so a deck can carry a whole script over a notes
  master with none, and a template taken from that deck has the master and not the slides.
  The builder then found no frame to write into and skipped the notes, leaving one empty notes
  slide per slide. One real deck (36 slides, 33 with notes) built with 33 notes slides and no
  character in them; it now builds with all 33, and the import reads the same text back from
  each. The notes slide gets the `body` placeholder PowerPoint would have written, placed on
  the notes page. If one cannot be added, the build goes on and names the slide on stderr.
  `placeholders["0"] = {"text": …, "fontSize": 28}` built at the layout's size: `fontSize` was
  never read, though the guide gives "Long title → reduce `fontSize`" as the first use of the
  object form. It is now the size of every run that names none inline. `fontColor` was written
  over every run, so `{{#FF9900:AWS}}` inside a placeholder that set `fontColor` lost its
  colour; an inline colour now keeps its own.
  Notes are also no longer written in the deck's text colour. On a dark deck that is white,
  and the notes page is white: rendered, the notes body of such a deck had no visible text.
  They take the notes master's colour, and a colour the notes name inline is kept.
  Local mode and the AWS stack (SdpmRuntime).
- **A view returns to the size of its content after full screen.** The deck viewer and the
  style gallery reported `documentElement.scrollHeight`, which is the larger of the content
  and the frame the host gives it. Once the host had grown that frame for full screen the
  view could never read smaller, and the guard against repeating a size then skipped the
  shrink, so coming back inline left the frame as tall as the full screen — the content at
  the top of a tall, mostly empty panel. Both views now measure their content (`body`, which
  has no height of its own there), say nothing while the host owns the frame in full screen,
  and measure again on the way back, so the host hears the size it needs even when the
  content never changed. The measurement on the way back does not rely on an animation frame
  alone: a host that keeps a view mounted out of sight serves none.
- **An agent recovers when a reply spends its whole output budget on thinking.** A model call
  that stopped at the output token limit with only thinking used to stay in the conversation,
  and every later call of that agent failed ("The final block in an assistant message cannot
  be `thinking`"), so a composer left its slides with only a title. The reply is now
  discarded and the model is called again, up to twice (`THINKING_ONLY_MAX_RETRIES`); past
  that the call fails with the conversation unchanged. Each discarded reply is logged as
  `thinking_only_max_tokens`.
- **A preview is laid out with the fonts the machine has, including the user's own.** Every
  `soffice` call kept LibreOffice's throwaway user profile out of the real home by pointing
  `HOME` at the output directory. fontconfig reads the user's fonts from
  `$HOME/.local/share/fonts` and its cache from `$HOME/.cache/fontconfig`, so that hid every
  font installed for the user — a brand typeface, a Japanese face — and the deck was laid out
  in whatever Latin fallback remained. On a Japanese deck that falls back to about 0.6 em of
  advance where a character has 1 em, so LibreOffice fitted 29 characters on a line that holds
  17 and still wrote `font-family="Meiryo"` into the export: every viewer that has the font
  then drew the line 1.66 times too wide for its text box, and the overflow disappeared under
  the next shape. The same file exported with `HOME` left alone breaks at 17, as PowerPoint
  does. The profile now goes in `-env:UserInstallation` on every platform, which is what the
  Windows branch already did, in the preview backend, the runtime's preview render and its
  LibreOffice warm-up — which now also primes the font cache the real exports read, instead of
  one it throws away. A deck whose preview was made before this needs composing again to pick
  up the correct line breaks. Local mode and the AWS stack (SdpmRuntime).
- **Overlapping style, pin, guide and template changes no longer lose each other** (AWS stack,
  Web UI API). A style saved while it was being renamed was lost, and two renames onto one
  name both reported success while one style disappeared (guides the same). Two quick pin
  clicks, or a pin beside a style delete, could drop a pin. Two renames of one template could
  leave two templates, and a description saved during a rename could vanish or bring the old
  name back as an empty entry. A rename now creates the new name only if it is free and
  removes the old one only if nobody changed it meanwhile; pins carry a version number and
  retry; a template's record goes before its file, so a build never finds a record without
  its file. The request that loses answers 409 with a message the Web UI shows. Request and
  response shapes are unchanged; no migration. Redeploy the API (SdpmWebUi stack).
- **An agent goes on when a reply is cut off at the output token limit mid-tool-call or
  mid-text.** Strands kept such a reply with its tool calls replaced by an error note and
  ended the call, so the conversation ended with that assistant message; calling the agent
  again sent it as a prefill, which Claude Sonnet 5.5 rejects, and a composer's retries all
  failed and left its slides with only a title. The reply now stays, followed by a message
  telling the model it was cut off and, when it had tool calls, that none of them ran and to
  write them again in smaller steps, and the model is called again, up to twice
  (`MAX_TOKENS_NUDGE_MAX_RETRIES`); past that the call fails with the conversation ending in
  that message, so the agent can be called again. Each nudge is logged as
  `max_tokens_nudge`. AWS stack (SdpmAgent).
- **The orchestrator workflow points Local mode at the PNGs under `<deck>/preview/`.** It
  named `get_preview` first, which the Local server does not serve. Local mode and the AWS
  stack (SdpmRuntime).
- **A Local HTML deck's `output.html` and previews follow the newest slides** (Local mode).
  When two composers rebuilt one HTML deck at once, the older build could write
  `output.html` or a slide's `preview/<slug>.html` and `preview/png/<slug>.png` last, or
  delete the previews of a slide another composer had just added. Its browser check could
  also load the other build's `output.html` and report that build's errors. HTML builds now
  work like PPTX builds: a per-deck build number, a private folder under `_work/`, and files
  moved into place only when no newer build has published them. The browser check reads the
  build's own file. Applies to the local MCP server and the Local Web UI: update the checkout
  (`sdpm update`).
- **Chart point metadata validation (#784).** The linter now warns about invalid or out-of-range `pointColors` and `_pointXml` indexes, and invalid `pointColors` values that are not `#RRGGBB`.
- **Preview and download readers keep up with a rebuild** (AWS stack). `get_preview` lists a
  deck's previews and then downloads them; when a newer build deleted a listed preview in
  between, it answered "Preview not available yet". It now reads the listing once more and
  serves the newer preview. When `run_python`'s background preview of a slide fails,
  `get_preview` no longer serves the older image as current: it adds a line saying the image
  is from an earlier build, until a later build refreshes that slide. The other slides of the
  build are still uploaded. If `run_python` cannot start its background thread, `get_preview`
  no longer waits 90 s for a job that never ran, and the build folder is removed. In the Web UI,
  a "without notes" download that raced a rebuild now uses the new build instead of failing
  with a 500. `get_deck`, search and the KB clean-up on a delete or visibility change read every
  page of a deck's S3 listing, so a deck with more than 1000 previews or slides no longer
  shows stale or missing previews.
  Redeploy SdpmRuntime (the MCP server) and SdpmWebUi (the API Lambda).
- **A message to a composer is no longer lost without a word** (AWS stack). When the repeat
  guard stopped a composer, a `message_composer` text that came at that moment was folded into
  the cancelled call, which no model call read; one that came just after re-ran the composer
  with no tool-call cap. A stopped composer now runs no more, and a text it never read, or one
  sent to a group whose start or retries failed, is listed in that group's
  `failed_groups[].undelivered_messages` in the compose report. A group retried after a failed
  late run takes messages again instead of answering that no composer is running. A composer
  note from a compose the user stopped no longer arrives in the next piece of work, and a note
  a Stop drops is marked "Not delivered" on its card. Redeploy SdpmAgent (the agent runtime)
  and SdpmWebUi (the Web UI).
- **An imported regular pentagon stays a regular pentagon.** `pptx_to_json` read both the
  OOXML `pentagon` (regular) and `homePlate` as `pentagon`, which the builder draws as a
  home plate, so a regular pentagon came back as an arrow-like home plate. It now reads as
  the new name `regular_pentagon`. `pentagon` still draws a home plate, so existing decks
  are unchanged. Local mode and the AWS stack (SdpmRuntime).
- **Japanese text is no longer set in a Latin font that `{{font=…}}` names** (#721, part 1).
  An inline `{{font=X:…}}` wrote X as the run's East Asian font (`a:ea`) as well as its Latin
  one, whatever X was. A Latin family has no Japanese glyphs, so the renderer chose a face of
  its own and nothing said so. Two routes led there without anyone writing it: `pptx_to_json`
  read only `a:latin` into `font=`, so text translated in place kept the English deck's family
  as its Japanese font, and a round trip replaced the East Asian face a run named with its
  Latin one. In four real decks, 3,370 full-width characters sit in runs that name an East
  Asian face: a round trip now returns all of them under it, where 1,714 came back under a
  Latin family.
  `font=` now names the East Asian font only for a family that sets CJK text, recognised by its
  name (Meiryo, Yu Gothic, Noto Sans JP, any name written in CJK characters, the theme's
  `+mn-ea`) so that a deck builds the same on every machine. For any other family the text
  stays in the deck's `fonts.fullwidth`, and in a placeholder it keeps the template's font.
  The new `{{eafont=…}}` names the East Asian font outright; the import writes it for a run
  that holds such text in a face `font=` does not already give it. In 88 decks, 1,602 of the
  1,869 `font=` on Japanese text name a CJK family and build as before; the other 267 name a
  Latin one. A deck that set Japanese text in a CJK family the engine does not recognise needs
  `eafont=` to keep it. A PPTX built before this change carries the Latin family as the East
  Asian font of that text, and importing it keeps what the file says, as `eafont=`: remove the
  `eafont=` to have the text set in the deck's font. A family whose name ends in "pt" (Segoe
  Script, Prompt) is also no longer read as a font size and dropped. Local mode and the AWS
  stack (SdpmRuntime).
- **A group that has been moved keeps the place of a child group kept verbatim.** A group
  whose `off` differs from its `chOff` — what PowerPoint writes once the group has been
  dragged — is taken apart on import, and every child's position is rewritten into slide
  space. A child group kept as its own XML (one carrying a flip, an effect, a rotation, or a
  scale with freeforms in it) was not: its `off` stayed in the parent's child space, so the
  whole child landed `chOff − off` away. Measured on a dragged group holding a flipped group
  of two freeforms: +952,500 EMU on both axes, about 100 px. Its offset is now rewritten with
  the others, in EMU, however deep it sits — a group two levels down moved by the same amount.
  A *scaled* group holding such a child is kept whole instead, because
  re-basing that offset would also have to scale the child's interior, which is why its XML
  was kept in the first place. Local mode and the AWS stack (SdpmRuntime).
- **A view follows the host out of full screen, not only into it.** A host ends full screen by
  itself (Esc, its own control) and says so in the host context, which answers nothing the view
  asked for: `bridge.onHostContext(fn)` now hands that to the view. The deck viewer kept the
  mode it had requested, so its button went on offering to exit full screen, and the slide went
  on being sized against the frame's height while inline — the loop the stage's own rule warns
  about. On a portrait deck that grew the frame from 861 px to 1,932 px.
  Local mode (`sdpm update`) and the AWS stack (redeploy SdpmRuntime).

## [0.20.0] - 2026-12-07

Composers draw with more of PowerPoint in PPTX decks: a group stays one object, a shape can
take a picture as its surface, strokes get caps and joins, and text can follow a curve. The
18 bundled styles now carry only their look (colours, type, surfaces, icons, and how their
slides are read) and the composer arranges each slide, so decks vary more in layout and draw
more. Each style shows one style tile in the gallery, and styles you made earlier keep
working. When parallel composers build one deck, its download, previews and thumbnail now
follow the newest slides, on the AWS stack and in Local mode, for PPTX and HTML decks. Slide
search returns only decks the caller may read, and a deck's search entries follow its
deletion and its visibility. Speaker notes can go to a Markdown file beside the deck, charts
gain an area type, and guides are one collection you can add your own to. Three changes to
the MCP entry tools break scripts that read their results directly.

### Upgrading from 0.19

**Cloud deployments.**

- Deploy all stacks (`scripts/deploy.sh`), in any order, and the Web UI
  (`scripts/deploy_webui.sh`). Nothing in `infra/config.yaml` changes. SdpmWebUi now grants
  the API Lambda `s3vectors:GetVectors` and `s3vectors:PutVectors` on the slide index.
- Search entries that earlier versions left behind (decks deleted, or made private) are no
  longer returned, but they stay in the index until removed. The cleanup steps are in
  [#765](https://github.com/aws-samples/sample-spec-driven-presentation-maker/pull/765).

**Local installs (`sdpm update`).**

- **A script that calls `start_*` or `read_guides` itself needs a change.**
  `start_*` no longer returns `static.slide_spec` or `static.deck_spec`: call `read_guides`
  with the names the role document gives. `read_guides` returns `{"guides_text": str}`
  instead of `{"documents": [...]}`. The guide `setup` is gone. The bundled agents and
  prompts need nothing.
- **Your own styles keep working.** Bundled styles moved to a shorter format that carries
  the look only, with one style tile; a style made in the earlier format is read as it is.

### Added

- **Drawn visuals at full range in PPTX decks.** The orchestrator now knows shapes can draw a
  picture of any thing, place or scene, not only a diagram. The new `drawing` guide
  (slide-JSON composer) treats a diagram and a picture alike: it sets the bar (reads at a
  glance, each named thing in its real shape and number), says how far shapes reach (depth,
  curvature, texture, light, form from a rule), leaves the composition, detail and manner to the
  composer who draws, and keeps the style's flat or unshadowed component rules on its
  components instead of the whole drawing. A drawing of what its subject is generally known to
  look like carries no caption qualifying it as a sketch; when it changes a count or a placement
  from the real thing, one short note says what was changed. HTML decks draw with SVG and take
  no guide.
- **Speaker notes in the deck detail** (#20, first step). Each slide entry of `GET /decks/{id}`
  (AWS stack) and `GET /api/decks/{id}` (Local Web UI) of a PPTX deck carries the slide's `notes` text as
  written in `slides/<slug>.json`; the key is left out for a slide without notes. On the AWS
  stack only the owner of a deck gets the notes; a viewer never does, because notes are often the
  presenter's private script.
  The Presenter view that reads them is not part of this change.
- **A `group` is one PowerPoint object** (#692). A `group` element used to be flattened onto
  the slide: a figure drawn out of 237 shapes arrived as 237 separate shapes, so nudging it
  meant selecting all of them and dragging one part took it out of the drawing. It is now
  written as a real group whose box is the children's bounding box, with the child coordinate
  space matched to it — so a child's `x`/`y` still means slide coordinates and no existing
  slide JSON changes meaning. `alt` / `decorative` on the group now describe the whole figure
  (before, only a child's survived), and the group comes back as a group on import. A group
  that does not scale its children now comes back with editable children even when it holds
  freeforms or sits in a few pixels — before, such a group was kept as verbatim XML, and an
  edit to one of its children was dropped on rebuild. A group that does scale its children
  is still kept verbatim, because flattening one loses the scaling. Local mode and the AWS
  stack (SdpmRuntime).
- **A picture as a shape's surface, `imageFill`** (#693). `{"src": "images/wall.png", "fit":
  "stretch|tile"}` on a `shape` or a `freeform` fills it with a picture while the shape keeps
  its own `line`, `text` and effects — a roof, water, a wall, a textured panel. An `image`
  element could not do this (its `mask` replaces the picture's geometry with a preset and
  carries nothing else), and a `freeform`'s own path could not be given a picture at all.
  `src` resolves through the same call an `image` makes, so `icons:`, `assets:` and
  deck-relative files mean the same thing and nothing new can be addressed; PNG and JPEG
  only. Such a shape now comes back as itself on import, where it used to be flattened into
  an `image` and lose its outline and text — a fill sdpm cannot author (a crop, an alpha, a
  duotone) still takes that older path, so nothing is read back shorn of what it carried.
  Local mode and the AWS stack (SdpmRuntime).
- **`lineCap` and `lineJoin` on `shape`, `freeform` and `line`** (#694). A thick stroke always
  ended in a square corner, so a pipe, a cable, a trail of steam or a rounded progress arc read
  as cut off; the round cap and round join are what make them read as one continuous object,
  and slide JSON had no way to ask. `lineCap` takes `flat` / `round` / `square` and `lineJoin`
  takes `round` / `bevel` / `miter`, both written in schema order and read back by import.
  Defaults are unchanged, so no existing deck moves: a freeform stays `flat`, and a preset
  shape and a `line` still write no cap at all. A value outside either enumeration is ignored
  with a warning rather than written, because PowerPoint repairs a file that carries one.
  Local mode and the AWS stack (SdpmRuntime).
- **Text that follows a curve, `textWarp`** (#695). `{"preset": "textArchUp"}` on a `textbox`
  or a `shape` writes `bodyPr/a:prstTxWarp`, so a label can sit on a ring and a caption can
  follow a sloped surface. Before this, warped text could only be imported, not authored:
  such a shape was kept as verbatim XML and the builder wrote no warp. Import now reads it
  back as the key on a `textbox`, so it stays editable after a round trip; a warped `shape`
  or `freeform` is still kept whole, because a run's gradient, pattern, effects, underline
  fill and typefaces are not read back on those paths (measured: twelve such properties),
  and keeping the XML loses none of them. Three caveats: a warped frame is
  pinned to no autofit, `measure` ignores the warp, and an `adjustments` value goes into the
  preset's own geometry guide, whose unit and usable range belong to that preset — so write
  the preset on its own first and check the preview. Local mode and the AWS stack
  (SdpmRuntime).
- **Inline colours are checked against the style's colour tokens** (part of #135, by
  @MaxonT). When a PPTX deck is built or previewed, `{{#RRGGBB:text}}` colours (also in
  `{{bold,#RRGGBB:text}}` and nested forms) that are not a `#RRGGBB` token in the `:root` of
  `specs/art-direction.html` are reported as warnings with an `:inline` location, like the
  font-size check. Colours set as JSON keys (`fill`, `color`) are not checked yet. Local mode
  and the AWS stack (SdpmRuntime).
- **Guides are one collection, classified by role tags, and you can add your own.** Every
  guide — the 34 bundled ones and any you write — carries `description` and `tags` in its
  frontmatter, and they all resolve from one merged list: your own guides first, then the
  bundled ones, so a guide of yours named `design-rules` replaces the bundled one for you and
  for nobody else. Locally that is `guides/` under your sdpm config directory, or
  `$SDPM_GUIDES_DIR`; on the AWS stack it is `user-guides/{user}/` with four endpoints
  (`GET /guides`, `POST /guides/user`, `DELETE` and `PATCH /guides/user/<name>`) and the Web
  UI wiring, the same shape styles and templates already have, minus the pin.
  New `list_guides(role)` tool answers which guides exist and what each decides, in two
  blocks — `user_guides` first, then `bundled_guides` — so a role can tell yours from the
  project's at a glance; before this, the only enumeration anywhere was an error message. The
  tag vocabulary is closed (`orchestrator`, `composer`, `composer-pptx`, `composer-html`,
  `style`, `translate`, `management`), and what makes a guide of yours read is its
  `description`: what a role cannot work without is named in that role's workflow document,
  the one layer a guide cannot replace. `composer.md`, `composer-html.md`, `orchestrator.md`
  and `translate.md` each name their guides on one line, `**Read first: `read_guides([...])`.**`
  — there is no `always` frontmatter key and no `must_read` payload key, and a guide carrying
  `always` is reported as an unrecognised key rather than having the line ignored. Neither key
  is in a release, so there is nothing to migrate. Declaring it in the
  guide instead would have meant copying a bundled guide into your own directory to mark it,
  which freezes its body: one frontmatter line would cost you every later change to that
  guide, with nothing reporting it. The hosted Agent surface reads guides the same way an
  interactive client does, so `read_guides` is available to every role including the style
  creator. An invalid guide is reported in the listing with the
  reason, never silently dropped; a write is refused with the reason named. Taking a bundled
  guide's name and dropping one of its tags is reported under `warnings`, because a role
  that reached it through that tag can no longer find it in its listing — it still reads
  yours where its **Read first** line names it. One guide's text is capped at 24,000
  bytes, derived from the 25,000-character tool-result budget so a guide that validates fits
  one `read_guides` call; a read of several fills to that budget — bundled guides first, then
  yours — and names what did not fit rather than letting the client file the result away and
  hand the model its ends.
  Where a guide of the user's own disagrees with a bundled one about wording, structure or
  look, the role documents say to follow theirs — the slide format and `verify`'s checks
  excepted, because those are not preferences. Before this nothing stated it, so a model
  reconciled a direct conflict with nothing to go on. Those two exceptions are also the
  four names a guide of yours cannot take (`deck-json-spec`, `slide-html-spec`,
  `slide-json-spec`, `verify`): resolution is user-first for reading as well as for listing
  and a faithful copy raises no shadowing warning, so otherwise the rule could be defeated
  in the one way nothing reports, on the one read a role cannot skip. Taking one is refused
  on write and reported as `reserved-name` in the listing — on every write path, the cloud
  rename and both local Web UI routes included, since a rename onto a reserved name deleted
  the working guide and reported success. Replacing taste is untouched — `storytelling-vocabulary` is
  mandatory too and stays replaceable.
  `init_deck_workspace`'s `format_notes` resolves through the collection as well: it is a
  guide's body, and it was read straight from the bundled directory, so a guide of yours named
  `html-deck` won `read_guides` and the listing while that one payload still handed out the
  bundled text.
  New `verify` guide (the rules a slide owes whatever its style says, read by both composer
  modes and by translation — a translation can change a number, reword a quote or drop a hedge
  and still build), `speaker-notes` (how to write a slide's notes — moved out of
  `slide-json-spec`, so disagreeing with it no longer means freezing the slide format, and the
  HTML composer gets it too) and `writing-a-guide` (how to write one, starting with reading the
  collection). The wrapping facts moved the other way, out of `writing-ja` and into each format
  guide's **Where a line breaks**, so taking the Japanese wording guide's name no longer takes
  the engine's behaviour with it. `writing-ja` is now listed for translation too, which is the
  role most likely to be writing Japanese that nothing else in the collection governs.
  `specs/outline.md` now opens with why that structure was chosen. Documented in
  `docs/en/custom-template.md` beside user styles and templates. Local mode and the AWS stack.

- **Eleven guide descriptions say what they decide and when to read it.** A description is all
  a caller sees before spending a whole-file read, and no code picks guides for them, so one
  that misleads costs either a wasted read or a guide never read when it was needed.
  `design-rules` and `design-vocabulary` said "read during art direction phase" — but only
  composers can see `design-rules`, and a composer receives an art direction already frozen,
  so the named phase has passed before its only reader exists. `hand-edit-sync`'s "only when
  requested" read as opt-in where its body requires the sync before any further edit, on pain
  of regenerating over the user's PowerPoint work. `grid`'s "read before placing elements"
  sounded universal for a guide that subdivides rectangles. `attachments` and `aws-design`
  named their subject without naming the situation that triggers the read, and `aws-design`'s
  "AWS-specific design conventions" promised a topic where the body answers two questions.
  `table` and the five `chart-*` guides now say which format they are the reference for.

- **A guide reaches the roles its format applies to, and taste reaches both composer modes.**
  `composer` means both modes, and `table`, `arch-elements`, `arch-layout-engine` carried it
  while describing a slide-JSON element or the `arch_diagram` tool's input — so an HTML
  composer was listed a field contract its slides do not have, under a description that
  matched any HTML table or diagram. They are `composer-pptx` now, and their descriptions say
  so. The five `chart-*` guides had the mirror-image problem: behind `composer-pptx` they hid
  the limits past which a chart stops being readable (six pie slices, two unstacked area
  series, one scale per chart), which hold wherever the chart is drawn — and an HTML deck has
  ECharts and D3. New **`chart-choice`** (`composer`) owns which chart the data calls for and
  those limits; the type guides stay the slide-JSON reference.
  The nine `style` fields every chart type reads are now stated once, in `slide-json-media`
  which owns the `chart` element: they had been copied into each type guide and drifted, so
  `axisColor` appeared under area and bar but not line or radar, and a composer could not tell
  an unsupported field from an uncopied one. Each type guide keeps only what the engine guards
  by type — `gapWidth` and `overlap` for bar, `lineWidth` and `markerSize` for line and radar.
  `design-rules` is the format-neutral design home: it gains table treatment and the block
  sizes and fill that `slide-json-spec` was carrying (a preference inside a reserved guide is
  unreplaceable twice over), and it no longer states that "pt is an absolute unit … No scaling
  needed", which is the PPTX build's behaviour and contradicted `--sdpm-pt-scale` for the HTML
  composer the same guide reaches. The four rules under any drawn diagram — along a grid,
  symmetric where it branches, one spacing value per kind of gap, hierarchy drawn rather than
  implied — moved from `arch-elements` to `visual-forms`, where both modes and the style
  author see them. `slide-json-effects` no longer recommends a use for each effect beside
  `design-rules`' own list, `slide-json-media` no longer restates `freeform`'s contract,
  `source-material-guide` no longer restates `attachments`', and `slide-html-spec` no longer
  restates the interaction policy its reader's workflow document already carries.

- **New `style-from-pptx` guide: reading a style off an existing deck.** The three lenses on a
  source PPTX — `analyze_template` for what its theme declares, its rendered slides for what
  each thing is *for*, pixel frequency for what it actually spends its surface on — and which
  of the three a given token may come from. This was reachable only by reading past
  `import-pptx`'s opening, which tells a style author using a PPTX as reference material to
  stop there; the style contract restated beside it had drifted to 5-6 specimen slides with
  `Cover Title` placeholder copy, against the style skeleton and its "Nothing is a specimen
  sheet". `import-pptx` Step 5 now defers to the `style` workflow for the parts and to this
  guide for the token sourcing, which takes the edit workflow from 22,375 bytes (93% of the
  per-guide cap) to 11,645 and off the style author's reading list.

- **An HTML deck carries its language.** `deck.json`'s `language` becomes `<html lang>`, so
  the browser's East-Asian line breaking has the deck's own answer to work from — the way the
  PPTX build already sets a run's language for CJK text. The plumbing existed and no caller
  passed it, so every HTML deck was emitted with no `lang` attribute whatever its `deck.json`
  said. HTML decks only.

- **`folded_corner` shape** (rebuilt from #150 by @mskt4440). A shape element can use
  `"shape": "folded_corner"` (a note with a turned-down corner). The builder writes the
  `foldedCorner` preset, the converter reads it back as `folded_corner`, and lint no longer
  flags the name. Local mode and the AWS stack (SdpmRuntime).
- **Speaker notes destination** (`deck.json` `"speakerNotes"`, #666). `"pptx"` (the
  default, unchanged behaviour) writes each slide's `notes` as speaker notes; `"markdown"`
  leaves them out of the .pptx and writes them to `<output stem>.notes.md` beside it (one
  `## pageNN — title` section per slide, `{{...}}` styling removed), returned as `notes_path`
  by `generate_pptx`. A deck handed to an audience no longer carries the presenter's script,
  which imported slides often bring along in their original notes. The slide files keep their
  `notes`, so composing is unchanged; an invalid value is a `check_specs` error and stops the
  build. Partial builds (`iso.pptx`) write no notes file; a full `"pptx"` build deletes a
  notes file left by an earlier `"markdown"` build. PPTX decks only. On the AWS stack the
  remote `generate_pptx` uploads the notes beside the deck (`pptx/<deckId>/<build>.notes.md`,
  deck record `notesS3Key`) and returns `notesS3Key` and a signed `notesUrl`; the rebuild
  after `run_python` uploads them and updates `notesS3Key` the same way.
- **Download PPTX with or without speaker notes** (Web UI, both modes). The deck list "⋯"
  menu has two download items, with speaker notes and without speaker notes; on the AWS
  stack the deck view's PPTX button opens a menu with the same two choices (the local
  "Open PPTX" button is unchanged). "With speaker notes" is unavailable for a deck built with `speakerNotes: "markdown"`,
  whose stored .pptx holds no notes. The copy without notes is made from the stored .pptx
  without a rebuild (`sdpm.engine.notes.strip_speaker_notes`): `GET /decks/{id}/pptx?notes=without`
  on the AWS stack, which keeps it beside the build as `pptx/<deckId>/<build>.nonotes.pptx`
  for later downloads, and `GET /api/decks/{id}/pptx?notes=without` locally. Deck list items
  and the deck detail carry `speakerNotes` (`"pptx"` | `"markdown"`) for the stored .pptx.
- **`deck-json-spec` guide.** Every `deck.json` field of PPTX and HTML decks in one list:
  required or optional, default, who writes it and which format it affects.
  The orchestrator's workflow document names it as one of the two guides that role reads
  first; `slide-json-spec` and `slide-html-spec` point to it.
- **Area charts** (`chartType: "area"`, #620). An area chart takes the same categories and
  series as a bar chart; `stacked: true` stacks the areas, and series `color`, `valueAxis`,
  `categoryAxis`, `style`, `legend` and `dataLabels` work as for `bar`. `pptx_to_json`
  reads an area or stacked area chart back as `area`, so an edited one is rebuilt from its
  JSON; a 100% stacked area chart still keeps its `_chartXml`. New `chart-area` guide.
  Local mode and the AWS stack (SdpmRuntime).
- **Context size report** (#679). `scripts/context_size.py` measures the text each session
  puts in front of the model: server instructions, tool definitions, prompts, `start_*`
  payloads, guides, bundled styles, the agent system prompts and the text the agent inserts,
  and client wiring text, per item and per role bundle (at start, and with the guides the role
  names), in chars, bytes and approximate tokens (tiktoken `o200k_base`). Contributor files
  (AGENTS.md, steering) get a table of their own, and the report lists what it does not
  measure. CI writes the table, with +/- against the base commit, to the `python` job
  summary. Report only; nothing fails on size. Development only.

### Changed

- **Bundled styles carry the look, and the composer arranges each slide.** Each of the 18
  bundled styles now holds its name and purpose, its tokens, four frames (cover, content,
  divider, closing), one paragraph of rules, and one style tile: a sheet of the look's parts —
  colours with their roles, type at each size, a plain and a selected part, chart marks and
  icons — which the style gallery shows. A file went from 30–44 KB to 7–12 KB. The
  per-slide-type patterns, the component definitions, the content specimen, and the counts,
  word budgets, columns and coordinates in the frames and rules are gone; one sentence in the
  rules says how the slides are read (at a glance, while explained, or alone), and the
  composer decides how much each slide holds and how it is arranged. In tests across four
  styles and two topics, the slides varied more in layout and drew more, while off-token
  colours and title placement stayed as before. The `style` workflow writes new styles in
  this format. Styles you made in the earlier format keep working unchanged: the composer
  reads whatever the file holds.
- **The layout pass is now the recurring elements pass** (`task_instruction: "Recurring elements
  pass."`). It draws what repeats across slides (the title, the section label, the style's
  decorations and anything else more than one slide carries) once for the whole deck, and picks
  each slide's layout. Layout regions are gone: the pass no longer divides a slide, the style
  patterns describe their `arrangement` for the composer to choose from once it knows how a
  slide shows its content, and the Web UI no longer outlines regions while a slide fills in.
  Where everything that appears on one slide sits, and how it is drawn, is the content
  composer's. A client that dispatches composers itself sends the new string. Slides that
  carry regions from an earlier version build unchanged; the regions draw nothing.
- **The orchestrator, the composer and `visual-forms` keep no list of visual forms to choose
  from** (#717). Three did, and they disagreed: `workflows/orchestrator.md` mapped 8 content
  shapes to forms, `workflows/composer.md` named 7 forms in a parenthesis, and `visual-forms`
  had a **Use for** column over 15. So six forms — timeline, stack, funnel, brace, progress,
  isotype — were never assigned to a slide, `matrix` was called `2×2` in one place and `matrix`
  in another, and a composer read the table as a menu to pick from. Nothing enforced any of it,
  and nothing outside the guide read the **Use for** column. The orchestrator still names a
  form per slide, which is what keeps parallel composers from each choosing the obvious one,
  but it now picks from the content's shape with the instruction to vary the form across the
  deck (adjacent slides share one when one continues the other, as a progressive build does)
  and to draw whatever form that shape calls for. `visual-forms` calls itself worked-out
  geometry for common forms and keeps the craft that any chosen form is judged against: the
  four rules, the node-count scale, connector routing, label clearance. The two counts that are
  limits rather than descriptions moved into the geometry they constrain (flow 3–6 steps, hub
  3–8 satellites).
- **Breaking: `start_*` no longer returns `static.slide_spec` or `static.deck_spec`.** A
  successful `start_presentation`, `start_composing`, `start_style` or `start_translation`
  returns `listing` — every guide that role can see — and `static` keeps only `workflow`.
  Callers that read the two removed keys call `read_guides` with the names their role document
  gives them. The payload is a tool result, and a client files a result past 30,000 characters
  and shows the model only its ends; carrying the guide text made that limit depend on how
  many guides the collection held (about 4,000 characters each), which put a composer with
  three slides at 30,750. It is about 11,800 now. Error returns are unchanged.
- **Breaking: `read_guides` returns `{"guides_text": str}`** instead of
  `{"documents": [{"name", "content"}]}` — one text, each guide under a `# Guide: <name>`
  heading, in ascending name order. One representation rather than a list that carries every
  body a second time, and a single string is what a system prompt can hold. Its `names`
  parameter is unchanged, and page specifiers (`name/3`) are gone with `documents`: they were
  a .pptx affordance and every guide is markdown.
- **Breaking: the guide `setup` is deleted.** Nothing referenced it, and it told the reader
  to enter a `skill/` directory this repository does not contain. A caller that names it now
  gets the unknown-guide error. Every other published guide name is unchanged, including
  `storytelling-vocabulary`, which is the orchestrator's mandatory reading in this release
  and keeps the text and the description it shipped with.
- **Shorter MCP tool descriptions and server instructions.** Every tool description,
  argument description and the server `instructions` were rewritten from what the model
  needs to call the tool: when to use it, what each argument means, and what the tool does
  not tell it back. Text the role documents, guides or the tool's own result already carry
  is gone. Tool names, arguments and behaviour are unchanged. The tool list every session
  loads is 21–24% smaller (Local MCP 3,533 → 2,669 tokens; Remote MCP 3,669 → 2,824;
  Local Web UI 3,716 → 2,942). Redeploy every MCP surface: Local MCP and the Local Web UI
  (`sdpm update`), and the AWS stack (SdpmRuntime; the agent uses the same tools).

### Fixed

- **Local deck files are replaced whole, so a reader never sees half a write.** `run_python`'s
  `write_json` / `write_text`, the lint pass that cleans a slide, `deck.json` updates and the
  Local Web UI's outline save wrote in place, so a build running at the same moment (another
  composer's `run_python`, or the HTML refresh after an outline save) could read a truncated
  `outline.md` or slide JSON: an HTML refresh dropped the cut-off slides and deleted their
  previews, and a PPTX build failed with `pptx_error`. Each write now goes to a temp file in
  the same folder and is swapped in with one rename. The lint pass also re-reads a slide before
  it writes the cleaned copy back, and leaves the slide alone when another composer rewrote it
  in the meantime. Redeploy: Local installs (`sdpm update`); the AWS stack needs no redeploy.
- **The `mono-blue` cover specimen fits its boxes.** The 60pt title (120 px at line height
  1.1, a 132 px line) sat in a 110 px box, and the 32pt subtitle (a 77 px line) in a 70 px
  box, so a composer copying the cover geometry got overflowing text boxes. The title box is
  now 130 px, from y 470 to the subtitle at y 600, with line height 1.07; the subtitle box is
  77 px. Tokens, positions and the rendered cover are unchanged apart from the title sitting
  about 2 px higher.
- **A Local PPTX deck's output, previews and live preview follow the newest slides**
  (Local mode). When two composers rebuilt one deck at once, the slower, older build could
  write `output.pptx`, a slide's `preview/<slug>.png` or its `compose/` payload last, so they
  missed a slide another composer had just saved. A download during a rebuild could get a
  half-written `output.pptx`. Each build now takes a per-deck build number before it reads the
  deck, builds into a private folder under `_work/`, and moves its files into place only when
  no newer build has published them. `output.pptx` is replaced whole, so a reader gets the
  old file or the new one. The layout check measures the build's own file, a stale
  `output.notes.md` that another build already removed is no longer an error, and a compose
  payload's `sourceHash` describes the slide version it draws. `generate_pptx` publishes the
  same way. On Windows, a build whose `output.pptx` is open in another app reports
  `pptx_error`, as before. Applies to the local MCP server and the Local Web UI: update the
  checkout (`sdpm update`).
- **An HTML deck keeps the style's ground on the cover and chapter slides.** On a template
  whose title and section layouts lay a full-slide picture over the ground (aws-brand-dark),
  the HTML composer could put the cover and dividers on those layouts, and the template's
  gradient showed through where a style such as gradient-card draws on black; PPTX decks of
  the same style use a plain layout and stay black. The HTML composer now gives a slide that
  the style draws on its own ground a layout without a `ground` decoration
  (`composer-html.md`). The engine is unchanged: a layout's picture still shows in both formats
  when a slide uses that layout.
- **A composer's first result fits the client's limit again** (Local mode). The local servers
  wrote a tool's JSON result indented by two spaces (the MCP SDK's rendering of a returned
  dict), and a client files a result past 30,000 characters and shows the model only its
  ends. `start_composing` for a 22-slide HTML deck came to 30,725 characters, about 6,500 of
  them indentation. Every server now writes that text without indentation; the JSON value and
  `structuredContent` are unchanged, and a tool that returns its own string is left as it is.
  The 22-slide HTML deck is now 24,234 characters (PPTX: 27,432 → 25,043). A 48-slide deck
  still passes the limit (HTML 30,999, PPTX 31,808). The AWS stack's tools already returned
  compact JSON.
- **Slides a composer never finished are no longer reported as done** (AWS stack, SdpmAgent).
  When the repeat guard stopped a composer, its group was counted as finished: the compose
  report said `completed`, and the slides the composer had not reached stayed blank frames
  with nothing offered to retry. Such a group is now a failed group with the guard's reason,
  so the report is `partial` (or `failed`), and the orchestrator tells the user which slides
  failed and offers to retry them. The guard also stops fewer composers that were working:
  it counted a third preview of one slide as a loop even when each preview followed an edit.
  It now counts a call as repeated only when its result is the same too. A composer also runs
  its tool calls one at a time, so a preview requested next to an edit shows the edited slide.
- **A long run no longer loses its sign-in partway** (AWS stack, Web UI). The agent uses the
  access token a run starts with until the run ends, and the browser renews its 60-minute
  token only a minute before it expires, so a run could start with a few minutes left; its
  last Presentation Maker calls were then refused (401) and the build failed. Before a prompt
  starts a run, and before the new deck screen prepares its session, the Web UI now renews
  the token when fewer than 45 minutes remain (the longest run seen took 33 minutes). When
  the renewal fails, the run starts with the current token, as before.
- **An expired sign-in says so** (AWS stack, SdpmAgent). When the Presentation Maker refuses
  the agent's access token (401) and no newer token has arrived, the agent ends the turn with
  the `auth` error, and the chat shows "Your session has expired or is not authorized. Please
  sign in again." once per run, instead of a build that failed for no stated reason. A turn
  that would start with the refused token ends at once the same way; a newer token (the next
  prompt after signing in) clears it.
- **A slide can no longer be named `defs` or `thumbnail`** (all surfaces). These two names are
  the deck's own files: a slide `defs` overwrote the deck's live-preview defs, so the Web UI
  live preview broke for every slide, and a slide `thumbnail` showed the deck thumbnail as its
  preview. The outline lint and `check_specs` now reject both with
  `reserved slug (defs and thumbnail name deck files); rename the slide`. A deck that already
  has such a slide gets this error until the slide is renamed. Update Local MCP
  (`sdpm update`) and redeploy SdpmRuntime.

- **`compose_slides` refuses a slug listed twice** (AWS stack, SdpmAgent; Local). The hosted
  agent accepted a slug in two groups, so two composers wrote the same slide and one's work was
  lost while the report said completed. Local refused that, but let a slug repeat inside one
  group. Both now return an error naming the slug and its groups before any composer starts;
  one shared check (`shared/compose_groups.py`) serves both. Redeploy SdpmAgent; Local installs
  get it with `sdpm update`.
- **The attachment clean-up no longer deletes a committed import** (AWS stack, Remote MCP).
  Before each `import_attachment`, the server removes old imports that never got a
  `manifest.json`. It reads only the first 1000 objects of the deck's imports, so when a
  deck held more, the last import on that page could show its files without its manifest,
  and its files were deleted. Re-importing then reported it as reused with files missing.
  Before deleting an import, the clean-up now checks that import's own `manifest.json` and
  keeps it when it exists. Redeploy the Remote MCP server.
- **A PPTX deck's download, previews and thumbnail follow the newest slides** (AWS stack, MCP
  server). When two builds of one deck overlapped (parallel composers' `run_python`, or
  `generate_pptx` beside them), the build that finished last won, even when it had read older
  slides. It could point the deck at its stale PPTX and delete the newer one, overwrite a newer
  slide preview or live-preview payload made in the same second, or delete a newer preview and
  the deck's thumbnail. Each build now takes a per-deck build number from the deck record
  before it reads the slides. Its keys carry that number, and it moves the deck record (PPTX and
  thumbnail) only while its number is the highest yet; a build that loses deletes only its own
  upload. Superseded files are deleted only after the record has moved past them. A retried
  DynamoDB update that already went through now counts as done, and a record update that
  timed out keeps its upload instead of deleting the file the record may now name. Key names
  and readers are unchanged; no migration. Redeploy SdpmRuntime (the MCP server).
- **An HTML deck's output, previews and thumbnail follow the newest slides** (AWS stack, MCP
  server). When two HTML builds of one deck overlapped (parallel composers' `run_python`, or
  `generate_pptx` beside them), the build that listed last won, even when it had read older
  slides. It could point the deck at its stale `output.html` and delete the newer one, delete
  the preview of a slide another composer had just created, or leave the deck's thumbnail on a
  deleted preview (also after the storyboard removed slide 1). HTML builds now use the same
  per-deck build number as PPTX builds: taken before the slides are read, carried by the
  preview keys, and checked when the record moves (`htmlRev`). A build that loses deletes only
  its own uploads, and a build that wins deletes only keys below its number. Every refresh
  uploads slide 1's preview, so the thumbnail always names a live key. A record update that
  timed out keeps its uploads instead of deleting the files the record may now name. Key
  names and readers are unchanged; no migration. Redeploy SdpmRuntime (the MCP server).
- **The hosted agent waits for a compose's report before it looks at the slides** (AWS stack,
  SdpmAgent). Right after dispatching composers, the orchestrator sometimes acted on a report
  that had not arrived. It started the next pass, built a deck with no slides yet, told the
  user the composers had failed, and in one case wrote the slides itself; the made-up report
  could show up in the chat as raw `<compose_result>` text. `compose_slides` now answers with
  its task id and the two messages that arrive later (`<composer_note>` while a composer works,
  `<compose_result>` when the task ends), and says the task is still running until its report
  arrives. Dispatching more composes stays allowed; they queue as before.
- **`web_fetch` no longer fails a composer on a large image** (AWS stack, the hosted agent).
  An image fetched from a URL, or a PDF page it renders, is scaled down to 1568 px on its long
  edge before it reaches the model, and the tool result gives the original size. A
  10795 × 6298 px figure used to be sent whole, Bedrock refused it ("image dimensions exceed
  max allowed size: 8000 pixels") and the composer working on those slides stopped. Claude
  reads an image larger than 1568 px at that size anyway, so the model sees the same picture.
  SdpmAgent.
- **Japanese text uses the font the deck asked for.** `fonts.fullwidth` reached the run as
  `<a:latin>` only, and PowerPoint resolves CJK glyphs through `<a:ea>`, which nothing wrote,
  so Japanese fell back to the template theme's East Asian font — empty in the bundled
  templates, leaving the choice to the renderer (measured: Noto Sans for a deck that asked
  for Noto Serif JP) or rendering tofu. Every run the builder fonts now names its East Asian
  typeface too, in textboxes, shapes, freeforms, tables, speaker notes and image labels; runs
  that inherit their font on purpose are unchanged. Latin runs carry `<a:ea>` as well, so a
  symbol of ambiguous width (`“ ” … → ×`) now comes from the fullwidth font instead of an
  environment-dependent fallback. Local mode and the AWS stack (SdpmRuntime).
- **`patternFill` works on a freeform.** The pattern was built on the preset-geometry path
  only, so a freeform carrying `patternFill` came out with no fill at all — the key was
  accepted and silently dropped, and hatching a cross-section meant drawing the diagonals by
  hand. Local mode and the AWS stack (SdpmRuntime).
- **The element guide names the gradient and arrowhead keys the builder honours.** Path
  gradients (`circle` for a radial, `rect`, `shape`) with `fillToRect`, `tileRect`, `flip`,
  `rotWithShape` and `scaled`, and arrowhead sizes on a line, were read by the builder and
  named nowhere — so they did not exist for a composer, which writes slide JSON from the
  guide and nothing else. One deck shaded a sphere with 2,800 dots and printed "PowerPoint
  has no radial gradient" on the slide. A contract test now fails when the guide stops naming
  a key either source reads. No build behaviour changes.
- **Lint knows the `cylinder` and `math_not_equal` shapes.** The builder already drew them,
  but lint warned `shape-unknown-name` and the slide-json-elements guide did not list them.
  A test now fails when lint's or the guide's shape list drifts from the builder's.
- **Text kept as raw DrawingML is translated, spaced and tagged like any other text**
  (#720). A rotated group, a group holding freeforms or sub-pixel children, and a group
  whose fill is a gradient are imported as the whole `p:grpSp` string, and that string is
  the copy PowerPoint renders — the group's children are extracted into the slide JSON
  beside it but never built. Being injected verbatim, it reached none of the text steps, so
  three things missed it at once: `translate_extract` / `translate_apply` did not see the
  text (editing the child copy changed the JSON and not the slide), `autoSpacing` had no
  effect on those shapes, and a Japanese run kept the source deck's `en-US`, which stops
  PowerPoint applying kinsoku to it — invisible in a LibreOffice PDF, which applies kinsoku
  whatever the language. The translation scripts now walk each run's text inside
  `_groupXml` and `_shapeXml` and substitute into the string, leaving every other byte of
  the XML alone, and the build applies the spacing and run-language steps to it. A
  paragraph split across runs reaches the dictionary in pieces, which `translate_extract`
  now names with its slide. A run already marked `zh-CN` or `ko-KR` keeps its language. A
  field's cached text — a date, a slide number — is left to PowerPoint on every surface: it
  is not offered for translation, not substituted, and not touched on build, because
  PowerPoint recomputes it when the deck opens.
- **Image paths resolve one way everywhere.** The image element, images inside imported
  groups and shapes, and video posters now all resolve their file through
  `resolve_image_path`, so they follow the same rules (relative to the deck directory, `~`
  expanded, no `..` segments). An image file that does not pass is skipped with a warning,
  as a missing image already was. The asset lookup behind `icons:`/`assets:` references
  refuses `..` segments too, for PPTX and HTML decks alike; such a reference is reported
  like a missing asset.
- **Video and include paths follow the image path rules.** A video `src` and an include
  `src` resolve through the same `resolve_deck_path` as images: relative to the deck
  directory, `~` expanded, no `..` segments. On MCP Remote, image, video and include paths
  must also resolve inside the deck's build directory (symlinks followed); `icons:` and
  `assets:` references keep the asset lookup's own `..` rule. MCP Local keeps accepting
  absolute paths. A path that does not pass is skipped with a warning, and the pre-build
  include check reports it.
- **The include guide says `src` is relative to the deck folder**, not to the slide JSON.
- **A textbox border keeps its `lineOpacity`** (#667). The textbox builder ignored
  `lineOpacity`, so a translucent border came out fully opaque, and a PPTX → JSON → PPTX
  round trip lost the opacity `pptx_to_json` had read. It now writes the border alpha as
  shapes do. Local mode and the AWS stack (SdpmRuntime).

- **Charts keep theme styling when `valueAxis` or `categoryAxis` is set.** Setting either
  no longer drops theme styling of the axis tick labels, axis lines and title. Only a chart
  read back from a PPTX keeps the styling it came with; JSON written by hand or by an agent
  (e.g. a radar chart that sets only the scoring scale) now gets the themed tick-label
  size, colour and font. Local mode and the AWS stack (SdpmRuntime). (#630)

- **Built PPTX decks carry a document title and language.** The PPTX title (`dc:title`)
  came from `deck.json` `title`, or, without one, from the first slide's title placeholder.
  The orchestrator did not write `title`, and a cover drawn with elements keeps no title
  placeholder, so many decks had no document title. The orchestrator now writes `title`
  (as the cover states it) and `language` into `deck.json` with the outline, and
  `check_specs` warns when a PPTX deck has no `title` (a warning; it does not stop the
  build). Translation now translates `title` along with the slides (`translate_extract.py`
  puts it in the dictionary, `translate_apply.py` writes it back) and sets the variant's
  `language` to `--target-lang`. Existing decks are unchanged until their `deck.json` gets a
  `title`. Local mode and the AWS stack (SdpmRuntime, SdpmData).
- **Moving between Decks, Styles and Templates no longer flashes the screen.** The rail and
  the logo were plain links, so every move reloaded the page: the whole screen was drawn
  again, the text showed in English for a moment before the chosen language, and the Cloud
  Web UI went blank while it checked the sign-in. They now change pages in place. The rail
  stays, and only the content changes, with a 150ms fade (none with reduced motion). Web UI
  only (`deploy_webui.sh`).
- **Chart XML follows the OOXML schema order** (#648). A chart's axis line, gridline and
  background styling (`c:spPr`, `c:majorGridlines`) was appended as the last child of its
  axis, plot area or chart space, out of schema order. PowerPoint accepts that, but strict
  readers and validators can reject the file. It is now inserted at its schema position.
  Local mode and the AWS stack (SdpmRuntime).
- **Bar chart gap width and overlap follow the OOXML schema order** (#665). A bar chart's
  `c:gapWidth` and `c:overlap` were appended after its axis IDs, out of schema order, for
  clustered and stacked bars. PowerPoint accepts that, but strict readers and validators can
  reject the file. They are now inserted before the axis IDs; their values are unchanged.
  Local mode and the AWS stack (SdpmRuntime).
- **A shape's `paragraphs` take the documented `list` key** (#586). `list: {"type": "disc"}`
  was ignored on shapes, so the paragraph had no bullet; it now makes a bullet, and a
  numbered `type` and `level` work as in a textbox. `bullet` still works as before. Local
  mode and the AWS stack (SdpmRuntime).
- **`lineOpacity` works on shapes** (#586). It was documented for shapes but only applied
  to freeforms, so a shape's outline stayed opaque. It is now applied, and `pptx_to_json`
  reads it back from a shape's outline as it does from a freeform's. Local mode and the
  AWS stack (SdpmRuntime).
- **An image's border survives `pptx_to_json`** (#586). The builder draws `line` /
  `lineWidth` on an image, but the converter did not read them back, so the border was
  lost when the deck was read and built again. Local mode and the AWS stack (SdpmRuntime).
- **A new deck or review never takes the id of one that exists (AWS stack and Local).** Deck
  ids are 8 random hex digits, and `init_deck_workspace` used to write the deck record and
  `deck.json` unconditionally, so an id drawn twice replaced the owner's deck or put a second
  owner's deck on the first one's S3 files. Now `deck.json` is created only where none exists
  (S3 `If-None-Match`) and the record only where the owner has none (DynamoDB
  `attribute_not_exists`); a taken id is drawn again, up to 5 times. The id format is
  unchanged. A change request (`POST /decks/{id}/reviews`, and the deck viewer's
  `submit_review`) now writes its file only where nothing is and then deletes only the older
  review files, so two overlapping submissions no longer overwrite or delete each other's new
  file. AWS stack: redeploy SdpmRuntime and SdpmWebUi (the API Lambda). Local installs get
  it with `sdpm update`.

### Security

- **Slide search returns only decks the caller may read now** (AWS stack). The Web UI's
  `GET /slides/search` and the remote MCP server's `search_slides` filtered results on the
  `author` and `visibility` stored with each Knowledge Base entry at sync time. That copy is
  not updated when a deck is made private or deleted, so such a deck could keep showing up
  in other users' searches. Each result's deck is now checked with the same
  `authorize(..., "read")` used to open the deck. Stale entries stay in the index until
  removed; see the PR for optional cleanup steps.
- **A deck's search entries follow its deletion and its visibility** (AWS stack, SdpmWebUi).
  Deleting a deck removed its Knowledge Base entries only when it had a `presentation.json`,
  so a split-format deck (`deck.json` + `slides/`) kept its slide text in the index. Making a
  deck private or public did not touch its entries at all. Deleting a deck now removes the
  entries of its slides in either format, and changing its visibility rewrites the
  `visibility` stored with each entry. The API Lambda is granted `s3vectors:GetVectors` and
  `s3vectors:PutVectors` for this. Redeploy SdpmWebUi.

## [0.19.0] - 2026-11-18

The Web UI is laid out anew. It has a left rail and a home screen that is the chat, with
the deck list below it. A deck's name, steps and tools share one row above the slides,
which get about 870px instead of 660px at 1440px. The `/` picker and the new Style and
Template chips show style covers and template themes. The chat keeps one conversation per
screen. SDPM gets its own icon, in the Web UI, the favicon, the PWA and the Claude Desktop
bundle. Charts gain a radar type, and `deploy.sh` checks who owns its source bucket.

### Upgrading from 0.18

**Cloud deployments.**

- Deploy all stacks (`scripts/deploy.sh`), in any order, and the Web UI
  (`scripts/deploy_webui.sh`). Nothing in `infra/config.yaml` changes.
- `deploy.sh` now uploads to a new source bucket, `sdpm-deploy-<account>-<region>-an`,
  and creates it on its first run (AWS CLI v2 2.34.8 or later). Keep the old
  `sdpm-deploy-<account>-<region>` bucket until every copy of `deploy.sh` you run is
  updated, then delete it; see
  [Deploy Guide — Source bucket](docs/en/deploy-cloudshell.md#source-bucket).

### Added

- **Radar charts** (`chartType: "radar"`, #621). A radar chart takes the same categories and
  series as a line chart; `markers` (default on), series `color`, `style.lineWidth` /
  `style.markerSize` and `valueAxis` (`min` / `max` / `majorUnit` / `gridlines`, the radial
  scale) work as for `line`. `pptx_to_json` reads a radar chart back as `radar`, so an
  edited one is rebuilt from its JSON; a filled radar chart still keeps its `_chartXml`.
  New `chart-radar` guide. Local mode and the AWS stack (SdpmRuntime).
- **An SDPM icon.** A slide frame holding a green and an amber face, with a violet block
  tilting in over its top-left corner. The Web UI uses it for the logo at the top of the
  rail (the mobile top bar too, drawn without a tile and following the dark/light theme),
  the favicon (also without a tile, so it fills the browser tab; the SVG favicon follows the
  dark/light colour scheme), `icon.svg` and the PWA icons, which were blank squares before.
  The Claude Desktop bundle (`sdpm.mcpb`) now carries it as its icon. Web UI
  (`deploy_webui.sh`) and the next release's bundle.

### Removed

- **Dead layout routing code.** The `_spread_overlapping_bends` pass and the bend-spreading
  helpers only it used (`_resolve_crossing_search`, `_separate_close_bends`,
  `_align_same_source_bends`, `_separate_close_horizontal_segments`, `_apply_bend_shift_*`,
  `_update_bend_x`, `_min_bend_separation`, `_find_first_crossing`) are gone from
  `sdpm.engine.layout`. Nothing called them, so generated layouts are unchanged.

### Security

- **deploy.sh: the source bucket is account-scoped and its owner is checked.** `deploy.sh`
  uploads the CodeBuild source to `sdpm-deploy-<account>-<region>-an` in the S3 account
  regional namespace and passes `--expected-bucket-owner` on every call to that bucket. It
  stops before uploading when the bucket belongs to another account or cannot be created
  there (creating it needs AWS CLI v2 2.34.8 or later; the namespace is not available in
  Middle East (Bahrain) and Middle East (UAE)). A bucket it creates gets all four Block Public
  Access settings and a 7-day expiry for source zips. Deployed stacks are unaffected and need
  no redeploy; the next run creates the new bucket. Keep the old `sdpm-deploy-<account>-<region>`
  bucket until every copy of `deploy.sh` you run is updated, then delete it. See
  [Deploy Guide — Source bucket](docs/en/deploy-cloudshell.md#source-bucket) for how to check it.

### Changed

- **The Web UI is laid out anew: a left rail, a home screen that is the chat, and a one-row
  deck bar.** Decks, Styles and Templates move to a rail on the left (a top bar on phones),
  with Settings as a gear at its foot; the user menu (name, sign out) is a Cloud-only item
  below it. The home screen opens on "What are we presenting?" with the chat input in the
  middle; under it, dashed Style and Template chips open a gallery of style covers and
  template themes, and choosing one puts the same `@style:` / `@template:` token in the
  input that `/` does. Once a conversation starts it fills the first screenful, with the deck
  list below it, until it creates a deck; the conversation then moves into the chat sheet
  beside the deck, its height and width animated rather than swapped. A deck's name, its
  steps (brief, art direction, outline, slides) as a progress track, and its tools share one
  row above the slides, so the slides get about 870px instead of 660px at 1440px with the
  chat open. The `/` picker is the same card gallery as the chips: up to 640px wide
  whatever the input's width, opening over the deck beside the chat sheet, with All /
  Template / Style / Format buttons (they rewrite `/sty` as `/style sty`) and arrow keys in
  all four directions. Text, surfaces and borders get more contrast steps (WCAG AA for
  secondary text), on a warm charcoal dark theme and the matching light one. Web UI only
  (`deploy_webui.sh`).
- **The chat has one conversation per screen; the New and deck tabs are gone.** The home
  screen's conversation stays while you open decks and come back, and only New chat clears
  it; a deck's sheet shows that deck's conversation only. The rail's chat button is gone
  too: with the sheet closed, Chat at the right of the deck bar opens it again. Web UI only.

### Fixed

- **Phones: the chat button no longer opens the side sheet over a deck's preview tab, and
  switching to the chat tab keeps the home conversation.** The header button marked the
  sheet open while the chat tab was showing, so it slid in, 440px wide, over the preview;
  the chat tab used a second chat panel, which dropped the home conversation (and one that
  had just created the deck) while it was shown. Web UI only.

## [0.18.0] - 2026-11-15

Japanese decks read more naturally: a `writing-ja` guide that the orchestrator and composers
read for a Japanese deck, and CJK↔Latin spacing that leaves Japanese punctuation, quotes
and apostrophes alone, gives styled text the same spaces as plain text, and now also
covers HTML decks and chart text. The MCP servers move to MCP Python SDK 2.x. Built PPTX
files carry accessibility metadata, the Local Web UI keeps its reads and writes inside
its data directories, and XML from outside the repository goes through one explicit parser.

### Upgrading from 0.17

**Cloud deployments.**

- Deploy all stacks (`scripts/deploy.sh`), in any order. The Web UI
  (`scripts/deploy_webui.sh`) changes only in its dependencies. Nothing in
  `infra/config.yaml` changes.

### Security

- **Local Web UI file access stays inside its data directories after symlinks are
  resolved.** The preview, deck list, deck detail, PPTX download, template download, style
  detail, change request and "open in app" endpoints, and the deck's chat files (`.session`,
  `.session-engine`, `.session-origin.json`, `.chat.json`), check the real path of both the
  data directory and the file, with a separator boundary, through one shared helper. A
  symlink leading out of the deck root, the templates or the styles directory is refused the
  same way as any other path outside it, for reads and for the chat-file and change-request
  writes; a file that does not exist yet is created only where its directory resolves inside.
  Files inside, including symlinks that stay inside, are served as before. User templates
  are now also found when the config directory itself is reached through a symlink.
  Saving an outline, a user style or template, an attachment, or the deck index checks the
  directory and the file the same way before anything is written, so a symlink leading out
  of the data directory is refused (400) instead of written through. Template rename
  validates the source name too. Local mode only.
- **One explicit XML parser for content from outside the repository.** Template and
  imported PPTX parts, the XML fragments a slide JSON carries for round trips, and SVG
  files are parsed through `sdpm.utils.xml_safe`, which states its settings instead of
  relying on the installed lxml's defaults: no entity substitution, no DTD loading, no
  network access, normal size limits. A DOCTYPE or entity declaration is refused outside
  SVG. SVG keeps its DOCTYPE and may declare short plain-text entities, as Adobe
  Illustrator does for its namespace URIs; external, nested or markup-bearing entities are
  refused. A refused file is named in the error. Attached SVGs are also parsed with DTDs
  refused.

### Added

- **Font-size token check covers inline directives.** `{{22pt:text}}`, `{{bold,18pt:text}}` and
  `{{24pt,link:URL:text}}` are now checked against the style's `--fs-*` tokens like `fontSize`
  fields, nested ones like `{{bold:{{22pt:text}}}}` included, and reported with an `:inline`
  location (part of #135).
- **A writing guide for Japanese decks (`writing-ja`).** For a Japanese deck the
  orchestrator reads it before writing the outline, and composers read it before writing any
  slide text in every pass, in both PPTX and HTML. It says how headlines, bullets, diagram labels and speaker notes are
  written: headlines state the slide's claim (or the lead does, when the style splits a topic
  title from a claim lead), a list's items end the same way, items are
  shortened from full sentences without losing who does what, notes are polite spoken
  Japanese, no em dashes or metaphor verbs, full-width Japanese punctuation, ・ only for
  listing words, numbered headings as a number, a period and a space, one spelling
  per term. Its symbol rules take precedence over the symbols in a style's examples. The
  guide is in Japanese. Local mode and the AWS stack (SdpmData and SdpmRuntime).
- **HTML decks get the same CJK↔Latin spacing as PPTX.** The PPTX builder puts a
  half-width space between Japanese (or other CJK) letters and Latin letters or digits; HTML
  decks kept the text as the composer wrote it. `output.html` and the slide previews now
  get those spaces too, also where emphasis or a link meets Japanese text
  (`<strong>AWS</strong>の`). Code, preformatted text, scripts, styles, form fields, inline
  SVG and MathML and attribute values are left as written, and the slide files are not
  changed. `"autoSpacing": false` in deck.json turns it off, as for PPTX. Local mode and the
  AWS stack (SdpmRuntime).
- **Accessibility metadata in built PPTX files.** Any element takes `alt` (written as the
  shape's alt text, `p:cNvPr@descr`) or `decorative: true` (PowerPoint's "Mark as
  decorative"), so images, icons, charts, tables and videos can pass PowerPoint's
  Accessibility Checker. `deck.json` takes `title` and `language` (BCP 47), written to the
  document properties; without `title` the first slide's title text is used. Importing a
  PPTX reads all of them back. Elements without `alt` are built as before.

### Changed

- **The MCP servers run on MCP Python SDK 2.x** (`mcp>=2.3,<3`, was `<2`; #301). The local
  stdio server, the ACP server, the remote streamable-HTTP server and the Cloud agent's MCP
  clients move from `FastMCP` to `MCPServer` and from `httpx` to `httpx2`; the agent drops
  the `bedrock-agentcore[strands-agents]` extra, which capped `mcp` below 2. Tools, their
  schemas and results are unchanged, and a failing tool still returns its reason to the
  agent (`Error executing tool <name>: <reason>`), including the text of an unexpected
  exception as in 1.x; the server now also logs such an exception at ERROR with its
  traceback. Differences you can see: tool descriptions lose their docstring indentation
  (about 270 characters fewer across the 20 local tools), the
  `initialize` result of a 2025-era connection no longer lists the MCP Apps extension under
  the server's capabilities (the SDK sends only fields that protocol version defines; MCP
  Apps hosts negotiate by their own declaration, and a 2026-07-28 `server/discover` result
  still lists it), `serverInfo.version` is empty instead of the SDK's version, and the
  remote server refuses a request body over 4 MiB with HTTP 413. Cloud deployments
  redeploy SdpmRuntime and SdpmAgent to pick it up.

- **Local notes on builtin templates have their own place in `state.json`.** They moved
  from the analysis cache (`template_metadata["builtin:<name>"].description`) to
  `builtin_template_notes`, so the cache can be rebuilt without losing them — the same
  split as the cloud's `BUILTIN_NOTE#` items. Existing notes move over on the first
  template listing (CLI, local MCP server or local Web UI); nothing to do. A 0.17 or older
  install that shares the same `state.json` (a dev checkout next to a release, or a rollback)
  no longer shows the moved notes; a note it edits moves over again on the next listing.
  `sdpm.api.list_templates_with_metadata` takes the notes as a `builtin_notes` argument
  instead of reading them from the cache (#222).

### Fixed

- **Fixed paragraph line spacing survives a rebuild.** `pptx_to_json` wrote a textbox
  paragraph's fixed line spacing as `lineSpacing` (1/100 pt), a key the builder did not
  read, so the spacing was lost when the JSON was built again. Paragraphs now use
  `lineSpacingPt` in pt, the same key and unit as element-level fixed spacing, in both the
  converter and the builder. JSON with the old `lineSpacing` key still builds (#586).
  `lineSpacingPt` wins over `lineSpacingPct` at both levels, and a paragraph's own spacing
  wins over the element's: a paragraph no longer gets two `a:lnSpc` (which PowerPoint may
  offer to repair) when both levels set one.
  Local mode and the AWS stack (SdpmRuntime).
- **A background compose that ends as the work stops is always reported.** When a
  compose was cancelled (Stop) or finished just as the session checked whether anything was
  still running, the session could go idle without its `taskEnd`: the compose card stayed
  running after Stop, an `/invocations` client never got the task's result, and a finished
  compose started no wake turn, so its report waited for the next prompt (#636). The session
  now checks the tasks once more before it goes idle. AWS stack (SdpmAgent).
- **No automatic space next to Japanese punctuation.** The CJK↔Latin spacing treated
  Japanese punctuation and full-width symbols like letters, so `DBは、DBを` built as
  `DB は、 DB を`, `A・B` as `A ・ B` and `AWS／Azure` as `AWS ／ Azure`, in slide text and
  speaker notes. Punctuation such as 、。・「」（）／：〜 now takes no space on either side,
  and half-width `: ; , . ! ?` stays attached to the Japanese word before it (`例: 説明`
  no longer builds as `例 : 説明`). Local mode and the AWS stack (SdpmRuntime).
- **Quotes and apostrophes no longer gain spaces.** The CJK↔Latin spacing put a space
  around every `'` `"` `` ` `` it counted as a quote, whatever stood next to it, in English
  text too: `It's` built as `It 's`, `AWS What's New` as `What 's New`, `the "best" option`
  with doubled spaces and `"hi".` as `"hi" .`; a deck rebuilt from its own output gained
  more each time. A quote now takes a space only on its outside and only toward a Japanese
  letter (`"AWS"の` → `"AWS" の`), and `'` between two Latin letters or digits is an
  apostrophe. `<` `>` are spaced like brackets (`<ファイル名>` keeps no inner space), and
  non-ASCII Latin letters count as Latin text (`Caféで` → `Café で`). Local mode and the
  AWS stack (SdpmRuntime).
- **Styling no longer changes where the spaces go.** Spaces are computed over a whole
  paragraph, so a bold or coloured run, a link, or an HTML inline element gets the same
  spaces as the same text without styling: `{{bold:サーバー}})` no longer builds as
  `サーバー )`, and a link next to Japanese text is spaced like plain text. Superscript and
  subscript runs (`baseline=`, `<sup>`, `<sub>`) and ruby text (`<rt>`) take no spaces
  inside or at their edges, so `説明<sup>1</sup>です` keeps its footnote marker attached. Local mode and the AWS stack
  (SdpmRuntime).
- **Chart text gets the same spacing.** A native chart's title, category names and series
  names get the CJK↔Latin spacing of slide text (`AWSの利用料` → `AWS の利用料`), and keep
  their text as written with `"autoSpacing": false`. Local mode and the AWS stack
  (SdpmRuntime).
- **PPTX import keeps every `rotation3d` preset and an orthographic rotation.** The
  presets `perspective-bottom`, `perspective-left-most` and `perspective-right-most` were
  dropped on import (#631), and a free rotation with `perspective: 0` came back without
  `perspective`, so a rebuild showed it at the default 120° (#632).
- **Imported `lumMod` / `lumOff` colors match PowerPoint.**
  Gradient stops on an `srgbClr` and system colors (`sysClr`) scaled RGB instead of HSL
  luminance, so `4F81BD` at lumMod 75% came out `3B608D` instead of `376092` (#633). Fills
  of theme table styles dropped `lumMod` / `lumOff` and mixed `tint` / `shade` in sRGB.
  These colors and every other transformed fill, line and text color now share one
  implementation, which rounds each channel instead of truncating it (transformed colors
  can move by 1 per channel). Table borders and table text from a theme table style still
  ignore color transforms.
- **Built decks no longer inherit the template's document properties.** A deck kept its
  template's author and last editor, description, created / modified dates and revision
  (`docProps/core.xml`), the template's slide titles and word counts (`docProps/app.xml`)
  and the bundled templates' custom properties (`docProps/custom.xml`). The builder now
  clears them and dates the deck at build time. A user template's custom properties, such
  as a sensitivity label, are kept.

- **Edits to a read-back chart show up in the rebuilt PPTX.** `pptx_to_json` keeps each
  chart's original XML in `_chartXml` so an unedited chart rebuilds exactly, but the builder
  restored that XML even after the chart's JSON (values, categories, series names and
  colours, title, axes, labels) had been edited, so the edits were lost. The converter now
  also writes `_chartFingerprint`, and the builder restores `_chartXml` only while the
  chart's fields still match it; an edited chart is built from its JSON, keeping the text
  drawn over it (`_chartUserShapes`) but not the styling the JSON does not describe. Moving
  or resizing a chart counts as unedited. A chart whose type or combination of plots
  `chartType` cannot describe (area, radar, 100% stacked, a column chart with a line plot,
  and so on) is marked `_chartRebuildable: false` and keeps its original chart when edited;
  the build reports `chart-edit-ignored` for it, and deleting `_chartXml` builds it from its
  JSON instead. JSON converted before this change has no fingerprint and rebuilds as before;
  convert the PPTX again to edit its charts. Local mode and the AWS stack (SdpmRuntime).
- **Smooth line charts read back as `smooth: true`.** The converter did not read `c:smooth`,
  so a smooth line chart rebuilt from `--minimal` JSON came back with straight segments.
  Local mode and the AWS stack (SdpmRuntime).
- **A slow first start of Chrome or Edge no longer fails the HTML browser check.** The
  check gave the local browser a fixed 15 s to start and reported `failed` (`could not run
  … DevTools did not start within 15 s`) when a first start on a fresh machine took longer,
  even with most of the check's time budget left. The start now may take what is left of
  that budget (`min(30 + 3 × slides, 110)` s, unchanged), and a browser that does not start
  in time is named in the note (`Google Chrome did not start within N s`). A check that
  runs out of time after a slow start says how long the start took. Local mode (#625).

## [0.17.0] - 2026-11-13

The Web UI question card asks one question at a time: chips across the top show every
question, each option has a one-line description, and the agent's recommendation carries a
"Recommended" badge. The card shows again in the Local Web UI. `fit: "contain"` images sit
in the middle of their box, and tables and videos inside a group survive a read-back.

### Upgrading from 0.16

**Cloud deployments.**

- Deploy all stacks (`scripts/deploy.sh`), in any order, and the Web UI
  (`scripts/deploy_webui.sh`). Nothing in `infra/config.yaml` changes.

### Changed

- **The Web UI question card shows one question at a time.** Header chips across the top
  show every question and how far you are; click one to jump to it. Options are rows with
  a label, a one-line description and a "Recommended" badge, with radio marks for single
  choice and check boxes for multiple choice, and the card adds an "Other" choice with a
  text field. A single choice moves on by itself; number keys pick, Enter moves on and
  ⌘↵ / Ctrl+↵ sends once the card has focus. After you send, or when you reply in the chat
  instead, the card folds into a short summary of your answers. The `hearing` tool now
  takes at most four questions, each with a short `header` and options as
  `{label, description, recommended}`, and no longer takes `inference`; the agent shares
  its hypothesis as the recommended option. Cards in older chats still show. Local mode
  and the AWS stack (SdpmAgent, SdpmRuntime for the import-pptx guide, and the Web UI).

### Fixed

- **Local Web UI: the question card shows again.** kiro-cli (engine V3) sends an MCP
  tool's input either wrapped as `{tool_id, arguments}` or as the arguments themselves; the
  Local Web UI read only the wrapped form, so a direct call reached the chat with an empty
  input and the question card never showed. Both forms are read now. Local mode only.
- **The `blank-light` title layout's subtitle prompt reads "Subtitle".** It read
  "Sustitle"; it now matches `blank-dark`. Only the empty-placeholder prompt changes —
  layout and placeholder names, and existing decks, are untouched.
- **`fit: "contain"` images sit in the middle of their box.** When a picture's aspect ratio
  differed from its `width` × `height` box, the PPTX placed it at the box's top-left corner
  and left the whole gap below or to the right. It is now centered in the box, as CSS
  `object-fit: contain` does; `cover` and `stretch` are unchanged.
- **Tables and videos inside a group are written to the PPTX.** The builder skipped a
  `table`, `video` or `rawShape` child of a `group` without a word, so a deck read back
  with `pptx_to_json` (which keeps them inside their group) lost them on the next build.
  They are now added like any other child, and a child of an unknown type is reported on
  stderr instead of vanishing. `pptx_to_json` also scales a grouped table's `colWidths` and
  `rowHeights` with the group, as it already did its frame, so a table in a resized group
  rebuilds at its shown size. Local mode and the AWS stack (SdpmRuntime).

## [0.16.0] - 2026-11-12

You can now ask for changes to your own styles by commenting on their slides, as on a deck,
and download a deck's PPTX straight from the deck list.
Creating a style no longer times out: the style author saves one slide at a time, and the
preview shows each save right away. A message sent while the agent works waits as a card
above the input until the agent reads it. Slide previews show the template's background
pictures again, and several chart and shape properties survive a read-back.

### Upgrading from 0.15

**Cloud deployments.**

- Deploy all stacks (`scripts/deploy.sh`), in any order. Nothing in `infra/config.yaml`
  changes.

### Added

- **Comment on your own styles in the Web UI.** On the Styles page, the Comment tool (`C`)
  frames areas of a style's slides like on a deck; the frames collect above the style chat
  and are sent together, and the style agent changes only the commented slides. Desktop,
  Local mode and the AWS stack.
- **Download a deck's PPTX from the deck list.** Each deck card's menu (`…`) has
  "Download PPTX", which saves the file as `<deck title>.pptx` without opening the deck; it
  is greyed out until the deck has a built PPTX (and for HTML decks). Works on the My Decks,
  Favorites and Internal tabs. In Local mode "Open PPTX" stays next to it. The deck list
  response carries `hasPptx` instead of a URL; the link is signed only when you click
  (`GET /decks/{id}/pptx`, same read permission as opening the deck). Local mode and the
  AWS stack.

### Changed

- **Messages sent while the agent works wait above the input until the agent reads them.**
  In the Web UI chat (decks and styles), such a message clears the input at once and shows
  as a card above it: "Sending…", then waiting for the agent's next step. Several stack in
  sent order, including ones sent from another tab. When the agent reads one, the card
  becomes a normal message at that point in the chat, the reply continues below it, and the
  bubble is highlighted briefly; the "Sent while the agent works" / "Read by the agent"
  labels are gone. A message the agent never got (stopped first) stays as a "Not delivered"
  card with "Back to input" and dismiss. If the message cannot be sent, its text goes back
  into the input. Local mode and the AWS stack.

### Fixed

- **Slide previews show the template's background pictures again.** On a slide with its
  own background, which every slide of a styled deck has (`defaultBackground`), the Web UI
  preview and the MCP Apps viewer drew only the solid colour and left out the layout's
  pictures, logo and footer that the PNG thumbnail shows. They are now drawn over that
  colour, and a slide that hides the master's shapes (`hideMasterShapes`) no longer shows
  them in the preview. Existing decks pick it up when their slides are rendered again (for
  example, ask the agent to re-measure every slide). Local mode and the AWS stack (SdpmRuntime).
- **A downloaded PPTX is named after the deck.** The Web UI saved it under a random
  `<uuid>.pptx` (its storage key); it is now `<deck title>.pptx`, Japanese and other
  non-ASCII titles included (path separators, quotes and control characters are dropped,
  the name is cut at 120 characters, and an empty title gives `deck.pptx`). The download
  still comes through CloudFront (inside its WAF): the signed link carries the file name,
  and a new cache policy for `pptx/*` passes it on to S3. AWS stack (deploy SdpmWebUi;
  Local mode too, for the download from the deck list).
- **Enter on a deck card's menu button opens the menu, not the deck.** The key also reached
  the card (and so did keys pressed in its menu), which opened the deck instead.
- **Chart titles keep their font colour and size when a deck is read back.** `pptx_to_json`
  looked for the title font only on the title's first run, but generated charts (and many
  others) set it on the paragraph, so `titleFontColor` and `titleFontSize` were dropped.
- **Pie and donut charts keep their slice colours after a `--minimal` conversion.** The
  converter writes slice colours as `pointColors`, but the builder read only `colors` for pie
  and donut charts, so rebuilding such JSON fell back to the theme palette. Both keys work
  now (`colors` wins when both are given).
- The animated slide preview in the Web UI shows a picture that appears more than once in
  the deck, such as a logo on the slide master or one picture on several slides. LibreOffice
  exports every repeat as a reference to an image it never names, so only the first copy
  was drawn; the thumbnails were unaffected.
- The animated slide preview no longer shows a layout placeholder's prompt text (the
  Title Slide layout's "Subtitle") behind a slide, whether or not the slide fills that
  placeholder in. The thumbnails never showed it.
- **Arrowheads and system dashes are written in the order the file format requires.** Shapes,
  freeforms and polylines wrote the end arrowhead before the start one, and lines with a
  `sys*` `dashStyle` wrote the dash after the arrowheads. Out-of-order line properties are
  ones PowerPoint may ignore; they are now sorted into schema order.
- **Paragraph line spacing comes before bullets.** A textbox paragraph with both a `list` and
  `lineSpacingPct` wrote the spacing after the bullet properties, out of schema order.
- **Block arcs keep their angles when a deck is read back.** `pptx_to_json` converted `arc`
  adjustments back to `[start, sweep]` but returned `block_arc` ones raw, so rebuilding the
  JSON drew a different ring.
- **Shape arrowheads survive a read-back.** `pptx_to_json` wrote a shape's arrowheads as
  `headEnd` / `tailEnd` (the freeform keys), which the shape builder does not read, so
  rebuilding the JSON dropped them. Shapes now get `arrowStart` / `arrowEnd`.
- **Dash styles survive a read-back.** `pptx_to_json` writes a line's dash under its OOXML
  name (`lgDash`, `dashDot`, `lgDashDot`, …), but the builder accepted only the friendly
  names and the `sys*` ones, so rebuilding the JSON drew those lines solid. Freeforms lost
  their dash entirely: it was never extracted. The builder now accepts every OOXML preset
  dash name, and freeforms extract `dashStyle`.
- **Creating a style in the Web UI no longer stops with "The model took too long to
  respond".** The style author wrote the whole style in one tool call, and the model sent
  nothing for longer than the 120-second read timeout while it wrote. The author now saves
  the style one slide at a time (the cover first, then each slide with the components it
  introduces, and a change rewrites only its slides), and every agent waits up to 600
  seconds for the model's next output.
- The style preview shows the agent's latest save right away. It used to redraw from the
  style list loaded before that save, so each change appeared only after the next save or a
  reload.
- The style chat empties its input as soon as a message is sent. It used to keep the text
  until the agent finished its reply.

## [0.15.0] - 2026-11-12

A Cloud deployment can now let your own automation (a script, cron job, Lambda function or
Step Functions state machine) create decks as you, through an opt-in programmatic client.
Decks created without a browser keep the chat that created them, attachments refuse more
SVG content that reaches outside the file, and the local Web UI serves deck files with
`nosniff` and a sandbox CSP.

### Upgrading from 0.14

**Cloud deployments.**

- Deploy all stacks (`scripts/deploy.sh`), in any order. With `auth.programmaticClient` off
  (the default) Cognito and the accepted client IDs stay as they are.
- To turn on programmatic access, set `auth.programmaticClient` in `infra/config.yaml` and
  deploy all stacks: `SdpmAuth` creates the client, `SdpmAgent` and `SdpmWebUi` accept it.
  See [Programmatic Access](docs/en/programmatic-access.md).

### Added

- **Cloud: programmatic access, for automation that creates decks as you.** A new opt-in
  Cognito app client (`auth.programmaticClient` in `infra/config.yaml`, off by default;
  default Cognito user pool only) lets a script, cron job, Lambda function or Step
  Functions state machine create decks as the signed-in user: public client,
  authorization code + PKCE, callback `http://127.0.0.1:8765`, refresh tokens valid for
  `refreshTokenValidityDays` (default 90) without rotation. When on, the Agent Runtime and
  the REST API accept the client's ID; when off, nothing changes. `GET /decks` items now
  carry the owner's `chatSessionId`, so a client finds the deck its session created with
  one call. A reference client (`examples/programmatic-client/`) signs in once in a
  browser, keeps the refresh token in a 0600 file or AWS Secrets Manager, starts a deck
  (`run`) and reports it (`status`): `running` until the session's work period has ended,
  then `done` when the deck has a PPTX, or `needs_input`, `failed` or `cancelled`.
  [Programmatic Access](docs/en/programmatic-access.md)
  ([日本語](docs/ja/programmatic-access.md)) describes the contract and a Lambda + Step
  Functions setup. (#574)

### Fixed

- **Imported DOCX and XLSX tables keep their cells intact.** A `|` or a line break inside a
  table cell split the cell in the Markdown that `import_attachment` writes: DOCX cells
  were escaped twice, XLSX cells not at all. Both now go through the same escaping as PDF
  tables (`\|`, line breaks as spaces).
- **Cloud: a deck keeps its chat history when the tab closes during creation.** The link
  from a deck to the chat that created it (`chatSessionId`) was written only by the
  browser after the deck appeared; closing the tab or a failed request before then left
  the deck with an empty chat for good. The MCP server now records the `Mcp-Session-Id`
  that created the deck (`createdInMcpSession`), and the API uses it as the deck's chat
  session when the browser's link is missing, so decks created without a browser have
  one too. (#574)
- **Docs: the AWS stack's authentication matches what CDK creates.** The guides said CDK
  creates a machine-to-machine (`client_credentials`) Cognito client with its ID and secret
  in the outputs, used the scope `sdpm/invoke`, and listed `M2M_*` agent environment
  variables; none of these exist. The scope is `sdpm-mcp/invoke`, and the Agent Runtime
  accepts `WebClient` tokens only. The [Teams & Slack](docs/en/teams-slack-integration.md#getting-a-jwt-token)
  guide now says which client to add for a bot (and that its decks then belong to that
  client ID, not to each user), and the [Developer guide](docs/en/developer-guide.md#verify-the-deployment)
  verifies a deployment by signing in through an MCP client.
- **Web UI: an agent error no longer runs into the reply.**
  When the agent failed mid-reply, the error text was glued to the last word streamed
  (`…outl⚠️ The model's usage quota…`). It now starts its own paragraph after the partial
  reply (`⚠`, as a failed Local turn already shows it), in both Cloud and Local mode. (#121)
- **Web UI: a failed send shows its error even after tool cards.** When the request itself
  failed (a network error, a busy or locked session) after the reply had shown text or a
  tool card, the chat kept showing the stale partial reply and the error never appeared.
  The reply now shows the error after its tool cards. (#121)
- **Installer (Windows): a dependency download that times out is retried.** winget fetches
  poppler from GitHub Releases, and a timeout or a 502/504 there stopped the install with
  `poppler installation failed or is not on PATH`. The installer now retries such a download twice (after 5 s
  and 10 s); any other winget error still stops it at once.

### Security

- **Attachments: stricter SVG content checks.** `read_attachment` / `import_attachment`
  now parse an SVG before accepting it and refuse more kinds of content that refers to
  something outside the file: CSS imports and resource functions, `url()` that names
  anything but an element of the document, animation of links and event handlers, and
  `data:` URLs other than a raster image in `<image>` / `<feImage>`. Malformed SVG is
  refused too. The bundled icon catalogs and generated QR codes pass unchanged.
- **Local Web UI: deck files are served with `nosniff` and a sandbox CSP.** Images, JSON
  and PPTX files from a deck (`/api/preview/…`) now carry the same kind of protection the
  HTML previews already had.
- **Local Web UI: `npm run start` listens on 127.0.0.1 only.** Started by hand, `next start`
  used to listen on every interface; `sdpm webui` already passed `--hostname 127.0.0.1`.

## [0.14.0] - 2026-11-10

MCP Apps clients (Claude Desktop, claude.ai connectors, Kiro Crew) now show a style
gallery and a deck viewer in the chat, from the local and the remote server. The orchestrator
picks a style through `list_styles`, new styles get a real name and description, two built-in
styles for Japanese decks join the catalogue, `sdpm open` opens a deck in the browser Web UI,
and the Local Web UI no longer loses or doubles a reply after a reload.

### Upgrading from 0.13

**Local installs (`sdpm update`).**

- **Styles come from `list_styles`.** `start_presentation` no longer returns `styles`. The
  bundled agents need nothing. A script or prompt of yours that reads
  `start_presentation()["styles"]` should call `list_styles()` instead, or
  `list_styles(include_all=true)` for every style.
- **The CLI `list_styles` opens no browser gallery and has no `--no-browse`.** Drop
  `--no-browse` from scripts. An MCP Apps client shows the gallery in the chat; other clients
  get the text listing as before.
- **MCP Apps clients show the style gallery and the deck viewer.** Claude Desktop: install the
  new `sdpm.mcpb` from the release. Kiro Crew: in MCP Management turn on sharing for the sdpm
  server, approve its launch, then restart the gateway (Settings → About → Restart gateway);
  "Apply and restart" restarts only the chat agents. Other clients see the same tools and
  results as before.
- **Keep your own templates in `~/.config/sdpm/templates/`** (Windows:
  `%APPDATA%\sdpm\templates\`), not in `~/.sdpm/checkout/sdpm/templates/`, which is SDPM's
  own code and is managed by `sdpm update`. Move any template you put there.

**Cloud deployments.**

- Deploy SdpmData, SdpmRuntime and SdpmAgent before the Web UI (`scripts/deploy_webui.sh`),
  or all of them together. The new Styles page opens a new style's chat without a
  `[Style: …]` prefix; until the agent stack is updated, its old prompt may save new styles
  as `style-<date>-<time>` again.
- The remote server serves the gallery and the deck viewer to MCP Apps clients, such as a
  claude.ai custom connector, with no configuration change.

### Added

- `sdpm open <deck>` opens a deck in the browser Web UI and starts the Web UI if it is not
  running. For clients that do not declare MCP Apps, the local MCP server adds a note for the
  user naming that command (`note_for_user`) to the result when it creates or builds a deck in
  the deck root `sdpm open` searches.
- **A style gallery in MCP Apps clients.** In a client that declares MCP Apps
  (`io.modelcontextprotocol/ui`), the `list_styles` result shows as cards in the chat with
  each style's slides; **Use this style** sends the choice back as the user's message. Both
  the local and the remote server serve it; the remote shows the user's own styles from S3.
  The view reads previews through `app_action`, a tool only the view calls, which clients
  without MCP Apps do not see in `tools/list`. Their `list_styles` result is unchanged. The
  servers declare the extension in their initialize result. The remote server is stateless,
  so it lists `app_action` only to clients that declare MCP Apps in each request's `_meta`;
  a host that refuses view calls to unlisted tools shows the remote gallery's cards without
  previews, and **Use this style** still works.
- **A deck viewer in MCP Apps clients**, on the local and the remote server. `check_specs`
  opens it on the Outline tab with the check's errors and warnings, and the new
  `show_deck(deck_id)` opens it on the Slides tab; one view holds the Brief, Outline and Slides
  tabs and a **Refresh** button. Slide previews are the compose SVG the Web UI's live preview
  draws, shown in its final state (a JPEG of the preview image when a slide has none, as for
  HTML decks), and a machine that cannot make previews says what to install. A host that
  redacts long base64 strings in a view's data (Kiro Crew does) leaves embedded images empty,
  and the view says so; text and shapes still show. Frames drawn on a slide with a comment are saved as
  `reviews/<id>.json` and sent as the Web UI's review message; outline edits come back as a
  diff for the agent to apply; **Outline looks good** confirms the outline. The slide view asks
  for full screen where the host offers it. Clients without MCP Apps see no new tool
  (`show_deck` is listed only to MCP Apps clients) and the same `check_specs` result; the
  remote server lists `show_deck` only to clients that declare MCP Apps in each request's
  `_meta`.
- **Local deck viewer: Open file and Open folder.** MCP Apps clients do not get the
  `sdpm open` note, so the deck viewer's header now opens the deck's built file
  (`output.pptx`, or `output.html` for an HTML deck) or the deck folder with the system's
  default app (`open` on macOS, `os.startfile` on Windows, `xdg-open` on Linux). **Open file**
  is disabled until the deck is built. The server finds the path from the deck id and opens
  only decks directly in the deck root; the view passes no path. It is the `open` action of
  `app_action`, offered by the local server only; the remote viewer shows neither button.
- **Two built-in styles for Japanese decks: `gradient-card` and `mono-blue`.**
  `gradient-card` is dark, for technical walkthroughs on a shared screen: rules, bands, icon
  nodes and connectors with a thin blue-to-violet gradient, and one magenta outline for the
  subject. `mono-blue` is white, for briefings read alone afterwards: sentence titles, a grey
  takeaway band and one blue pointer per slide. Both draw their own cover and closing, so
  they work with the bundled `blank-dark` and `blank-light` templates; the catalogue now has
  18 styles.

### Changed

- A deck made through an MCP client opens in the Local Web UI as a new chat on that deck
  without the "no Kiro session" notice.
- Clearer descriptions for the briefing, prism-dark, signal, aws-console, bento,
  neo-brutalist and prism-light styles: each now says when to use it.
- **The orchestrator picks a style through `list_styles`.** `start_presentation` no longer
  returns `styles` (with only the bundled styles its result shrinks from about 16,700 to about
  10,300 characters); it still returns the templates and the output directory. The orchestrator calls
  `list_styles()`, chooses from the user's pinned and own styles (every style when nothing
  is pinned), and calls `list_styles(include_all=true)` when none fits or the user wants to
  see others. In MCP Apps clients the style gallery now shows during a normal request. The
  Cloud agent's system prompt carries the templates only and lists styles with the same
  tool. `start_style` still returns every style. Pins that match no existing style now
  count as no pins: for a user with no styles of their own, `list_styles()` returns every
  style instead of none.

### Fixed

- **Cloud chat: a reply the model's content filter stopped now says so.** Strands ends such
  a turn normally with no text, so the chat showed an empty reply. The agent now sends a
  `content_filtered` error for a `content_filtered` or `guardrail_intervened` stop, and the
  Web UI shows "The model stopped its reply because of its content filter".
- **Cloud `run_python` and `run_style_python` stop user code after 120 seconds.** The tool
  returns `Error: execution timed out (120s)…` as a normal result, so the composer can go
  on. Before, a hung call blocked the composer for 10 minutes and then failed with
  `ConflictException … Session already terminated`, which hid the real cause. Stopping a
  session the sandbox already ended no longer replaces the result.
- **Cloud chat: throttling names the cause.** The message now says the model's usage quota
  or rate limit was reached and suggests waiting or choosing another model in Settings, in
  English and Japanese.
- **Local: `init_deck_workspace` refuses a path as the deck name.** Given a name such as
  `/Users/me/decks/q3`, it used to create `<deck root>/<timestamp>-/Users/me/decks/q3`, a
  folder nested under a date-only folder that the Web UI does not list. The tool (and the
  CLI `init_deck_workspace` without `-o`) now returns an error saying the name is a folder
  name without a path, and creates nothing; decks always go to `<deck root>/<timestamp>-<name>`.
  `make test` no longer leaves such folders in `~/Documents/SDPM-Presentations`.
- **New styles get a real name and description.** "Create with AI" on the Styles page used
  to save a placeholder right away as `style-<date>-<time>` with the title "Untitled Style"
  and told the agent to keep that name, so every new style (and every abandoned attempt)
  showed up that way in the gallery and `list_styles()`. The page now opens the chat with no
  file; the agent names the style after what it is for, writes the `<title>` description
  from the first save, and the page then moves to that style. Styles you already have keep
  their names.
- **Local Web UI: a reopened deck no longer loses or doubles a reply.** A reply that ended
  just before a reload or a closed tab, before the page saved the chat, used to be gone on
  reopen; the server now replays a finished work period until the page has saved the chat
  after reading it. A long reply could show twice after a reopen, because the 2,000-event
  replay buffer dropped the period's prompt; the buffer now keeps a run of streamed text as
  one event and never drops the period's prompt. A period with more than 2,000 other events
  (tool calls, compose progress) is replayed from its prompt without its oldest events, so the
  reopened chat shows that reply from the oldest part kept. A failed reconnect no longer shows
  a running compose task as stopped.
- **Local Web UI compose: `message_composer` input the tool refuses is not sent.** An empty
  text or a text over 10,000 characters used to reach the composer while the orchestrator read
  an error; the card now shows the tool's error and nothing is sent. A task
  whose 60-minute timeout came before a Stop its composers did not answer ends cancelled, as
  Stop does, instead of failed.

### Removed

- The local `list_styles` no longer opens a browser gallery or writes
  `/tmp/sdpm-styles-index.html` and `/tmp/sdpm-styles-gallery/`. The CLI `list_styles` prints
  the text listing only, and its `--no-browse` option is gone: drop it from scripts.
  `sdpm.knowledge.reference.open_styles_gallery` and `generate_styles_index` are removed
  with it.

### Security

- **Web UI: `next` and `eslint-config-next` 16.4.4 → 16.4.6.** 16.4.5 carries the Next.js
  November security fixes (moderate: `'use cache'` and Cache Components, image optimization,
  Edge runtime cookies, and self-hosted apps that forward fetched responses).

## [0.13.0] - 2026-11-09

The Local Web UI now runs kiro-cli on its V3 engine and composes slides in the background,
as the Cloud Web UI does. Local installs follow releases instead of `main`, the Kiro CLI
`sdpm` agent no longer hands requests to copies of itself, styles draw icons from the asset
catalog instead of embedding them, and `start_composing` returns under 25,000 characters
for a 3-slide deck instead of about 80,000.

### Upgrading from 0.12

**If `sdpm update` stops with "Your local changes to the following files would be
overwritten by merge"** (`sdpm/uv.lock`, `web-ui/next-env.d.ts`): the `sdpm` command of an
install from before this release cannot get past files its tools rewrote. Run the installer
again (it keeps your profile, agent name and registered clients), or set the changes aside
and update again:
`git -C ~/.sdpm/checkout -c user.name=sdpm -c user.email=sdpm@localhost stash && sdpm update`.
See [Troubleshooting](docs/en/getting-started.md#sdpm-update-stops).

**If you installed with `SDPM_LAUNCHER_DIR`** and that directory is not on `PATH`, set
`SDPM_LAUNCHER_DIR` again for the first `sdpm update` after 0.12, or run the installer
again. That update replaces the `sdpm` command only where it finds it.

**Local installs (`sdpm update`).**

- **sdpm follows releases.** `sdpm update` and the installer now move your install to the
  latest release, never back to an older commit. The first `sdpm update` after 0.12 pulls
  `main`, then moves to the latest release that contains the commit you had. An install
  ahead of the latest release (one updated before 0.13.0 was out) stays and says so
  (`Staying on …`) until a release contains it. To follow every merged change, run
  `sdpm update --channel main` once (`--channel release` goes back).
- **The `sdpm` command is a small bootstrap now.** The first `sdpm update` after 0.12
  replaces it; commands, options and output stay the same. `~/.sdpm/state.json` now records
  the installed version, the channel, the profile, the Kiro agent name and the registered
  clients. It replaces `~/.sdpm/.profile` and `~/.sdpm/.agent-name`: the first update keeps
  them, the next `sdpm update` or installer run removes them. Nothing to do, unless a script
  of yours reads those two files: read `state.json` instead.
- **Kiro CLI.** `sdpm update` has rewritten the `sdpm` agent (or the name you chose at
  install). kiro-cli 2.x and 3.x both load it as it is, and it waits for the sdpm server
  before its first turn, so kiro-cli 3.x no longer hands your request to a copy of itself.
  What other tools added to the agent is kept. Start it as its own agent:
  `kiro-cli chat --agent sdpm` (or `/agent sdpm`). Run `make register-dev` again for a
  development agent.
- **Browser Web UI (`sdpm webui`).** It now runs kiro-cli on its V3 engine, which needs
  kiro-cli 3.0 or later (`kiro-cli --version`). With an older kiro-cli the chat says
  kiro-cli could not start: update kiro-cli, or choose V2 in Settings → Agent engine. The
  other Web UI changes are under "Local Web UI" in the CHANGELOG.

**Local Web UI.** These items apply to the browser Web UI on your machine (`sdpm webui`, or
`npm run dev:local` in `web-ui/`). Each item below is "what changes / what to do".

- **The Local Web UI runs kiro-cli on its V3 agent engine.** New chats and reopened decks
  start `kiro-cli acp --agent-engine v3`; the sdpm agents run as V3 modes. / Check the
  kiro-cli version as in **Browser Web UI** above. To go back to the V2 engine, open
  Settings → Agent engine and pick V2, or write `{"version": 2, "engine": "v2"}` to
  `servers/local/.sdpm/acp-config.json`. The setting takes effect from the next message.
- **Agent definitions are generated in a form both engines read.**
  `servers/local/.kiro/agents/` now carries `permissions` rules, and its marker file is
  `README.txt` (V3 reads every `.md` there as an agent). The orchestrator dispatches
  composers with `@sdpm/compose_slides` instead of the `sdpm-composer` sub-agent. / Nothing;
  the directory is regenerated on the next chat. A definition you added to `acp-agents/`
  without `permissions` is converted the same way. One that has `permissions` is used as
  written.
- **An old `servers/local/.sdpm/acp-config.json` keeps only the command and environment.**
  Its `args` (for example `--agent sdpm-spec`) are no longer used: V2-only flags would keep
  kiro-cli on V2. / Nothing. The file is rewritten in the new form the first time you change
  the engine in Settings, and the old one is kept as `acp-config.v1.json.bak`.
- **Existing decks keep their conversation.** V3 loads the V2 session a deck's `.session`
  names and carries its history over. A deck whose session kiro-cli no longer has starts a
  new one and says so above the reply. / Nothing. If you switch back to V2, decks started
  under V3 start a new conversation, and decks you continued under V3 resume from where they
  were before the switch. The two engines keep separate histories after that: switching back
  and forth, each engine continues from its own last turn in that deck, so the turns made
  under the other engine are not in its context. When that happens, the chat says so above
  the reply; the deck files themselves are always up to date.
- **Each chat runs its own kiro-cli, on V3 as on V2.** At most three kiro-cli processes with
  a chat run at once; a new chat ends the least recently active idle one. A chat that is
  working (opening, running a turn, preparing its prompt or composing in the background) is
  never ended by that limit or by an engine switch; when every chat is working, one more
  kiro-cli starts. A chat whose kiro-cli was ended reopens its session with your next
  message. / Nothing.
- **Slides are composed in the background.** The orchestrator hands the slides to composers
  and ends its turn, so the chat answers while they work. Each composer runs in its own
  kiro-cli, up to four at a time, next to the chats' kiro-cli processes: about 0.5 GB of
  memory per idle composer, up to about 0.87 GB while it renders previews. Stop ends the
  composers within about 1 s, and a change of direction you send while they work reaches
  the running composers. A closed tab does not stop them; the reopened deck shows the
  result. / Nothing; there is no setting or restart.
- **Model and effort are chosen in the chat.** A pill above the chat input sets this chat's
  model and, on V3, its effort. Settings → Model stays the default for new chats. The
  composers run on the chat's model and effort instead of the Settings model. / Nothing.
- **The Web UI lists the decks in your `output_dir`.** If you set `output_dir` in
  `~/.config/sdpm/config.json` (or `SDPM_OUTPUT_DIR`), the Web UI now uses that folder, like
  the MCP server and the CLI. / Decks you made in the Web UI before stay in
  `~/Documents/SDPM-Presentations` and no longer show: move them into your `output_dir`, or
  set `SDPM_DECK_ROOT` to that old folder. Restart the Web UI after changing `output_dir`.
- **Your global Kiro steering applies to the sdpm agents.** Rules in `~/.kiro/steering` that
  are always included reach the sdpm agents' context, under V3 as under V2. / Nothing.

### Added

- **Local Web UI: send a message while the agent works.** As in Cloud, the chat input stays
  open during a turn, and a message sent then goes into the running turn through kiro-cli's
  `_session/steer`. The bubble shows "Sent while the agent works", then "Read by the agent".
  If the turn ends before the agent reads it, the turn continues with that message. Stop
  marks an unread message "Not delivered" and removes it from kiro-cli's queue, so it does
  not join your next message. When kiro-cli does not accept the message (no turn running any
  more), the chat says so and keeps the text in the input.
- **Local Web UI: kiro-cli's V3 engine can run the sdpm agents.** Settings has a new
  **Agent engine** section (Local only) to choose V3 or V2; the choice is saved in
  `servers/local/.sdpm/acp-config.json` and takes effect from the next message, and decks
  whose kiro-cli is idle reopen their session on the new engine. The agent definitions under
  `servers/local/.kiro/agents/` are now generated in a form both engines read (V3 permission
  rules next to the V2 fields; the marker file is `README.txt`). On V3 a deck keeps its
  conversation, including decks started on V2; when a deck's session also ran on the other
  engine, the chat says so above the reply, since each engine keeps its own history. kiro-cli's
  permission requests are answered automatically only within the safe default: sdpm MCP
  tools and file reads on the deck folder and kiro-cli's `tool-outputs/`, always with the
  offered allow-once option. / See Upgrading from 0.12.
- **Local Web UI: choose the model and effort in the chat.** A pill above the chat input
  shows the chat's model and opens a menu of the models kiro-cli offers and, on V3, the
  effort levels of the chosen model (V2 has no effort). The choice changes this chat's kiro
  session at once when it is idle, otherwise from the next message, and kiro-cli keeps it
  with the session. Settings → Model stays the default for new chats; the composers follow
  the chat's choice. Settings → Model lists the models without starting kiro-cli. /
  Nothing.
- **Local Web UI: slides are composed in the background.** As in Cloud, the orchestrator
  dispatches the composers with `compose_slides` and ends its turn, so you can keep chatting
  while they write the slides. A change of direction reaches a running composer through
  `message_composer`; when every group has finished, the orchestrator gets the report once
  and tells you. Stop ends the composers within about 1 s; a closed tab does not stop them,
  and the reopened deck shows the result. Each composer runs in its own kiro-cli, up to four
  at a time: about 0.5 GB of memory per idle composer, up to about 0.87 GB while it renders
  previews. On V3 and V2. / Nothing.

### Changed

- **Composers get their inputs inline and read the rest on demand.** `start_composing` now
  returns `deck.art_direction_toc` (each block of `specs/art-direction.html` as a line range
  with its comments) instead of the whole style in `deck.art_direction`, and `static.slide_spec`
  is the core of the slide format; element fields, effects, media and visual forms moved to
  the new guides `slide-json-elements`, `slide-json-media`, `slide-json-effects` and
  `visual-forms` (HTML: slide scripts to `slide-html-scripts`). The composer role documents
  say which parts to read. The result for a 3-slide deck with any bundled style stays under
  25,000 characters (it was about 80,000), so kiro-cli's V3 engine no longer moves it to a
  file. `apply_style`'s `style_toc` entries gain `start` / `end`, and each slide's `comment`
  now lists the comments inside its range. / A client that read `deck.art_direction` reads
  `specs/art-direction.html` instead.
- **The installer and `sdpm update` follow the latest release.** The install line is the
  same, but it installs the newest release tag (`vX.Y.Z`, no pre-releases) instead of the
  tip of `main`, and `sdpm update` moves to the next release. Neither ever moves an install
  backwards: one ahead of the latest release stays until a release contains it (exit 0, one
  line). `--channel main` (`-Channel main`, `SDPM_CHANNEL=main`) follows `main`; the choice
  is kept in `~/.sdpm/state.json` and `--channel release` goes back. The checkout is moved
  to the target commit (detached), changed tracked files go to a named git stash as before,
  and when the new version's Python environment or Web UI cannot be prepared, the install
  goes back to the commit it was on and re-syncs that environment (`Back on …, as before`).
  The Web UI is rebuilt only when the commit changed. / Nothing. Run
  `sdpm update --channel main` if you want every merged change.
- **The `sdpm` command is a small bootstrap.** It fetches and hands every command to the
  checkout (`servers/local/checkout_update.py` for `sdpm update`,
  `servers/local/sdpm_command.py` for the rest), so a fix to `sdpm update` reaches every
  install with the release that carries it. The installer stops writing the command itself:
  the installed version writes it. Commands, options and output stay the same; the status
  line also names the channel. / Nothing.
- **`~/.sdpm/state.json` records the install.** The installed release and commit, the
  channel, the profile, the Kiro agent name and the registered clients. It replaces
  `~/.sdpm/.profile` and `~/.sdpm/.agent-name`, which the first update or installer run
  with the new `sdpm` command moves into it and removes. `~/.sdpm/.uv-path` stays. / Nothing.
- **Nothing waits for input without a terminal.** Without a terminal (an agent, CI, a pipe)
  the installer behaves as with `--non-interactive`; when sudo needs a password there, it
  prints the commands to run and exits 1. `sdpm update` never prompts and reports through
  its exit code (0 updated, up to date or stayed; 1 failed; 2 usage; 130 interrupted).
  `sdpm register` without a terminal registers nothing unless given `--yes` or client names
  (exit 2), and `sdpm uninstall` asks to be run in a terminal. / Agents: see AGENTS.md
  "Updating it for a user".
- **Each release carries six small manifests.** `release-{macos,linux,windows}-{install,update}.json`,
  generated by `release.yml` from `scripts/release/manifest.toml`. Each install and update
  downloads the one for its OS and kind of run; GitHub counts these downloads, and nothing
  else is sent. A release without manifests, or one that cannot be fetched, falls back to
  the git tags. Release tags must be on `main`; other tags are published as pre-releases or
  refused. / Nothing.
- **`sdpm update` brings the whole install up to date.** After the pull and the rebuild it
  replaces the `sdpm` command with the checkout's launcher and registers SDPM again with
  the MCP clients that already have it: the Kiro CLI agent (under the name chosen at
  install), Claude Code and Codex. It adds no client; clients it finds without SDPM are
  named with the `sdpm register` command that adds them. VS Code and Cursor cannot report
  whether they have SDPM, so they are left as they are, and so is a Claude Code or Codex
  `sdpm` server that runs another checkout (`make register-dev`). It removes what earlier versions
  left and nothing uses: `servers/local/.venv` and `sdpm/.venv` (before 0.12), the files of
  the old Kiro installer, and the `.bak` copies kiro-cli 3.x made of the `sdpm` agent. Last,
  it prints the Upgrading notes for local installs that are new since your previous
  version. The `sdpm` command of an install made before this change does not replace
  itself; its first `sdpm update` does all of this once, and later updates run the new
  command. The "Installing icon catalogs" step is gone: it never installed anything (the
  installer installs the catalogs, and the MCP server does when they are missing). /
  Nothing, unless you installed with `SDPM_LAUNCHER_DIR`: see Upgrading from 0.12.
- **Running the installer over an install keeps its choices.** It uses the install's
  profile and Kiro agent name unless `--full`, `--mcp-only` or `--agent-name` says
  otherwise, and instead of the client checklist it registers SDPM again with the clients
  that have it, removes leftovers and prints the upgrading notes, as `sdpm update` does.
  `--register` also adds the detected clients without SDPM; `--no-register` touches no
  client. / Nothing.
- **Local Web UI runs kiro-cli on its V3 engine by default.** V2 stays selectable in
  Settings → Agent engine. / See Upgrading from 0.12.
- **Local Web UI: each chat runs its own kiro-cli, and a chat that is working is never
  ended** by the limit of three kiro-cli processes with a chat or by an engine switch, while
  it opens, runs a turn, prepares its prompt or composes in the background.
  `servers/local/.kiro/agents/` is left as it is when nothing changed. / Nothing.
- **The bundled `aws-light` and `aws-dark` styles have a new content-slide frame.** Every
  content slide now pairs a one-line topic title (a noun phrase) with a lead of up to two
  lines that states the slide's finding, in dark orange (`aws-light`) or amber (`aws-dark`).
  The section label above the title is gone and content starts lower, at y 350 in
  `aws-light` and y 340 in `aws-dark`. The lead colour is part of the frame, so each slide
  still has one orange emphasis. Service icons no longer sit on a category-tint circle with
  a border: the icon stands alone at the same sizes, and its own colours (the category
  square of an `Arch_` service icon, the category-coloured glyph of a `Res_` resource icon)
  identify the category. Category colour stays on labels, group borders and group fills.
  Style names and descriptions are unchanged; decks that
  already use either style keep their copy in `specs/art-direction.html` until
  `apply_style` is run again.
- **The AWS design guide (`guides/aws-design.md`) no longer lists the "AWS default
  template" colour palette.** No bundled template matches it. Icon selection and the AWS
  service category colours stay.
- **The agent runtime runs on AgentCore platform V2.** `platformVersion: "V2"` is now
  declared in `infra/lib/agent-stack.ts`, so the SdpmAgent deploy moves the agent runtime
  to V2, like the MCP runtime in 0.12.0. The agent's environment no longer carries
  `DEPLOY_TIMESTAMP`, so a deploy that changes neither the image nor the configuration no
  longer creates a runtime version. The agent draws the `random` module's values from the
  kernel (`shared/snapshot_random.py`), so OpenTelemetry trace and span ids and retry jitter
  do not repeat across instances restored from the same snapshot. / Nothing. To stay on
  V1, see [Security](docs/en/security.md#agentcore-runtime-platform-versions).
- **Styles carry icon references only.** The style rule (`workflows/style.md`) and the 16
  bundled styles no longer embed icon shapes (`<symbol>`): a style draws an icon with
  `<svg class="icon"><use href="#<source>/<name>"/></svg>`, and every place that shows a
  style (the Web UI gallery and previews in Cloud and Local, and the local browser gallery
  opened by `list_styles`) draws the shape from the asset catalog. Composers read 3–20%
  less per bundled style (`aws-dark` 20%). User styles that embed `<symbol>`s keep working
  as they are and need no rebuild; their own shapes are used. Decks keep their
  `specs/art-direction.html` copy until `apply_style` runs again. A style exported or
  copied to My Styles from the Web UI contains references only.

### Fixed

- **Kiro CLI 3.x: the `sdpm` agent no longer hands your request to a copy of itself.** On
  the V3 engine the first turn went out before the sdpm server had connected, so the only
  slide tool the agent could see was the sub-agent that starts another `sdpm`; it passed the
  whole request down, sometimes several levels, before any slide work began, and the
  innermost copy then wrote every slide alone. The agent now waits for the sdpm server
  (`waitForReady`) and its description says a sub-agent runs only the role its prompt names.
  The first sdpm tool now starts in 7–10 s instead of 16–41 s, and composers run in parallel
  again. / `sdpm update` brings an existing `sdpm` agent up to date.
- **The Local Web UI continues a deck made elsewhere on that deck.** A deck with no kiro
  session to resume (made by an MCP client or Kiro CLI, or whose session kiro-cli no longer
  has) started a new session whose first prompt did not say which deck it was, so the agent
  read other decks and asked which one to work on. That first prompt now starts with
  `Current deck: <deck directory>`, and the orchestrator workflow reads that deck's
  `deck.json` and `specs/` first and continues it. / Nothing.
- **`run_python` shows folders and suggests decks.** The sandbox's `list_files()` returned
  only files, so an agent looking at a deck concluded that `slides/` and `specs/` were
  missing; it now returns folders too, ending with `/` (`slides/`), on Local and Cloud. A
  `deck_id` that is not a deck directory names up to five deck folders called `<name>` or
  `…-<name>` (deck folders are `YYYYMMDD-HHMM-<name>`), newest first. / Code that filters
  `list_files()` by extension is unaffected; code that treats every entry as a file skips
  names ending with `/`.
- **The Local Web UI finds decks in the folder the MCP server writes to.** The Web UI and
  its MCP server (`server_acp.py`) read only `SDPM_DECK_ROOT`, while the CLI and the local
  MCP server (`server.py`) read `SDPM_OUTPUT_DIR` and `output_dir` in `config.json`, so a
  deck made over MCP after changing `output_dir` did not appear in the Web UI. All of them
  now use one order: `SDPM_DECK_ROOT` → `SDPM_OUTPUT_DIR` → `output_dir` in
  `~/.config/sdpm/config.json` (`~` expanded; empty means the default, no longer the
  current folder) → `~/Documents/SDPM-Presentations`. / See Upgrading from 0.12.
- **The Web UI's MCP server installs the icon catalogs by itself.** `server_acp.py` now
  fetches them in the background on first start when none is installed, as `server.py`
  does, instead of the agent asking the Web UI user to run an install command.
  `SDPM_AUTO_INSTALL_ASSETS=0` turns this off. / Nothing.
- **The installer says when its directory is not on `PATH`.** The hint never appeared,
  because the installer had already added the directory to its own `PATH`. / Nothing.
- **`sdpm doctor` no longer installs packages into the checkout.** It ran uv at the
  checkout root, which synced the whole workspace there (and the next `sdpm update` removed
  it again); it now runs in the MCP server's environment. / Nothing.
- **`sdpm webui` opens only an SDPM Web UI.** When its port was taken by another program it
  opened that program in the browser; it now says which port is in use and how to choose
  another (`SDPM_WEBUI_PORT`). Its wait for the server to start ends with a failed start.
  / Nothing.
- **Deploying `SdpmAuth` alone no longer removes the CloudFront URL from the Web UI's
  Cognito app client.** Each `SdpmAuth` deploy that changed the client reset its callback
  and logout URLs to `http://localhost:3000`, so nobody could sign in to the Web UI, and a
  routine `SdpmWebUi` deploy did not put the URL back. `SdpmAuth` now owns the whole list
  (`http://localhost:3000` and the Web UI's CloudFront URL, nothing else): `SdpmWebUi`
  publishes its URL in SSM (`/sdpm/web-ui/site-url`), and a function in `SdpmAuth` writes
  the list after every change to the client and whenever `SdpmWebUi` creates or changes its
  URL. / Deploy `SdpmAuth` before `SdpmWebUi` once (`./scripts/deploy.sh` does); after
  that, either stack can be deployed alone.
- **`sdpm update` gets past changed files in the checkout.** Tools of earlier versions
  rewrote tracked files in `~/.sdpm/checkout` (uv `sdpm/uv.lock`, the Web UI build
  `web-ui/next-env.d.ts`), and the pull then stopped with "Your local changes … would be
  overwritten". The update now moves changes to tracked files into a git stash named after
  the update, lists them and prints the `git stash apply` command that brings them back;
  nothing is reset or cleaned, and untracked files are not touched. The step is
  `servers/local/checkout_update.py`, run as of the fetched `main` before anything is
  checked out, so later fixes to it reach old checkouts too. Running the installer over an
  existing install does the same. Our tools no longer change tracked files: uv runs with
  `--frozen` in the launcher, the installer and the MCP client configuration (`sdpm update`
  registers the clients again with it), and the Web UI build (`npm run build`) leaves
  `web-ui/next-env.d.ts` as committed. / Nothing; an install from before this release, see
  Upgrading above.
- **The `sdpm` Kiro agent keeps what other tools added.** `sdpm register kiro-cli` and
  `sdpm update` rewrote `~/.kiro/agents/sdpm.json` whole, dropping other MCP servers, their
  tools, other tools' settings (for example `toolsSettings.execute_bash`) and kiro-cli's
  `kiroUpgrade`. They now update only what SDPM owns (the `sdpm` server, its tools, allowed
  tools, subagent settings and permission rules) and keep the rest. A file with only
  kiro-cli 2.x fields gets the 3.x permission rule of each addition that has one with the
  same meaning (an allowed MCP server, a trusted agent); when an addition has none, such as
  a 2.x deny list, the file is left as it is and the message names the setting. / Nothing.
  Settings already dropped by an earlier rewrite have to be added again by the tool that
  added them.
- **Registering with a Kiro CLI that is not signed in yet no longer fails.** `kiro-cli
  agent validate` refuses to run before `kiro-cli login`, so `sdpm register`, the
  installer's `--register` and `sdpm update` reported Kiro CLI as failed and exited with 1
  although the agent file was written correctly. The `--full` installer always hit this,
  having just installed kiro-cli. Registration now checks `kiro-cli whoami` first; when
  kiro-cli is not signed in it skips the validation, reports the agent as registered and
  says to run `kiro-cli login` first. / Nothing.
- **Result marks are coloured only on a terminal.** `sdpm register`, `sdpm update` and
  `sdpm doctor` printed ANSI colour codes into logs and agent output. They now colour the
  ✓ / ✗ / ! marks only when the output is a terminal and `NO_COLOR` is not set. / Nothing.
- **MCP runtime: OpenTelemetry ids no longer repeat across V2 restores.** Every microVM
  restored from the same snapshot started the `random` module from the same state, so
  OpenTelemetry trace and span ids (and botocore retry jitter) could be identical across
  instances. The MCP server now draws those values from the kernel
  (`shared/snapshot_random.py`, installed before the server starts). / Nothing.
- **The Web UI style covers and per-slide previews show their icons.** They showed empty
  circles, because the preview dropped the icon definitions placed before the first slide.
- **Local Web UI: a chat turn no longer hangs or ends silently.** When kiro-cli stops while
  it answers, the chat shows that it stopped instead of loading forever, and the next send
  works. A turn that ends because the model refused, or hit its output or step limit
  (`refusal`, `max_tokens`, `max_turn_requests`), closes with a message saying so. An error
  from another request during a turn no longer cuts the reply off. A kiro-cli that does not
  answer at start-up gives a "did not respond in time" message after 30 s (initialize) or
  3 minutes (session start or load) instead of waiting forever. kiro-cli's permission
  requests are answered with an option it offered, which kiro-cli V3 needs. (#518) / Nothing.
- **Local Web UI: Stop works while kiro-cli starts**, also when only `POST /api/agent/stop`
  is sent (another tab): no message is sent to the agent, and the reply's stream ends as
  stopped. / Nothing.
- **Local Web UI: a kiro-cli that exits, or is ended to make room for another chat, no longer
  loses a new chat's conversation.** The chat's next message reopens its session. / Nothing.
- **Local Web UI: decks without a saved Kiro session can be chatted with.** A deck made by
  an MCP client or Kiro CLI has no `.session` file, and sending a message in it answered
  HTTP 500 every time; so did a deck whose kiro session no longer exists (kiro-cli V2). The
  chat now starts a new kiro session, saves it to the deck's `.session` and says above the
  reply that the agent does not have the earlier conversation. Later messages, and the deck
  reopened after kiro-cli was stopped, continue that session. / Nothing.
- **Local Web UI: reconnecting to a running chat no longer repeats its events.** When the
  browser's stream to a running turn dropped and reconnected, it could show text and tool
  steps twice: the live stream numbered its events differently from the buffer the
  reconnect resumes from. The live stream and the replay now use the same event numbers.
  / Nothing.
- **Local Web UI: a deck created while no browser was listening keeps its conversation.**
  The deck's `.session` (and, for a chat continued from a kiro session, its origin) was only
  written while the chat's first stream was open, so a deck made after the tab was closed or
  the stream reconnected did not remember its conversation when reopened. The server now
  saves them as soon as the turn creates the deck. / Nothing.
- **Local Web UI: a reply that finished while the tab was closed shows when the deck is
  reopened.** A reopened deck's chat showed only what had been saved while the tab was open
  (on V3 often nothing), and a deck reopened while its reply still ran did not follow it: the
  reconnect of its own followed only text and tool steps, and only of a running turn. It now
  follows the chat's work the way Cloud's does. A reopened or reloaded deck replays the chat's
  last work once, with the messages sent during it, also when it ended while no tab was open,
  and then follows it live. A message sent while that work runs goes into it, and Stop stops
  it. / Nothing.
- **Local Web UI: kiro-cli start-up failures say what to do.** When kiro-cli is not
  installed or too old, is not signed in, starts another agent than the sdpm one (its
  definitions were rejected), or the sdpm MCP server fails to start, the chat now says which
  and what to do instead of a generic error or a reply from an agent without the sdpm tools.
  The start waits until the sdpm MCP server is ready, so a new or reopened chat no longer
  begins without its tools. A tool call that fails shows as failed. / Nothing.
- **Local Web UI: the Compose card shows each group's slides and finishes.** On both
  engines the card lists the slides each composer group was assigned (the `assigned_slugs`
  line of the delegation), marks every group done or failed as its composer ends, and closes
  once all of them have. Groups delegated in parallel share one card. A card could keep
  spinning after the turn was over (V3 never closed it, V2 kept groups without an end); now
  the end of the turn closes it, and a group still running then, after a Stop for example,
  shows as failed. / Nothing.
- **Local Web UI: "Continue from a kiro session" lists kiro-cli's V3 sessions.** The list
  read only V2's session files, so sessions saved by kiro-cli 3.x's default engine (V3) were
  missing. With the agent engine set to V3, the list now has V3's sessions, from kiro-cli's
  own session list, and the earlier V2 sessions next to them, newest first, each with a small
  V3 / V2 badge. Picking one branches it with kiro-cli's fork; a V2 session is imported by
  V3. With the agent engine set to V2, only V2 sessions are listed, and a line under the list
  says so. The original session is never changed. / Nothing.
- **Kiro CLI: the `sdpm` agent loads as-is in kiro-cli 3.x (V3).** `sdpm register` wrote
  the agent in the 2.x format only (`allowedTools`, `toolsSettings`). V3 converts such a
  file when it starts and saves the old one as `sdpm.json.bak`, `sdpm.json.bak.1`, and so
  on, once more after every `sdpm register`. With `chat.enableAutoAgentUpgrade` set to
  `false` it did not convert the file. Interactive chat then fell back to the default
  agent without the sdpm tools, and `--no-interactive` stopped with exit code 4. The agent
  file now also carries the V3 fields (`permissions.rules`, `subagent/<name>`), so V2 and
  V3 both read it unchanged and it is never rewritten. `sdpm unregister` also removes the
  `.bak` copies that V3 made of our file. Start the agent itself (`kiro-cli chat --agent
  sdpm` or `/agent sdpm`). When another agent delegates to `sdpm`, V3 asks you to approve
  each sdpm tool the sub-agent calls. / `sdpm update` rewrites the agent file (see
  Changed). Run `make register-dev` again for a development agent.
- **Web UI: a reload or a direct link opens the deck with its conversation.** Reloading a
  deck page, or opening `/decks/#<id>` from a link, put the chat on the empty "New" tab and
  closed it, so the deck's saved conversation looked gone; only opening the deck from the
  list showed it. Both now open the deck's chat tab (and the chat panel on a desktop
  window), as the list does. The address is read once the page has loaded, which also stops
  the hydration error React reported for direct links. / Nothing.
- **Local Web UI: no wording for features that only the cloud Web UI has.** The search box
  said "Search slides across the organization…", but the Local Web UI filters your decks by
  name; it now says "Search decks…". The deck header no longer shows the Private / Internal
  sharing button, since Local decks are never shared. The cloud Web UI is unchanged. /
  Nothing.

### Security

- **Local Web UI: the server answers only requests addressed to it by a loopback name.**
  Every request to the Local server (API routes and pages) must carry a `Host` of
  `127.0.0.1`, `localhost` or `[::1]` on the server's own port; anything else, or no `Host`,
  gets 403 before a route runs. Before, a web page on another domain that resolved to
  127.0.0.1 could reach the API, which has no sign-in. The check runs in one place
  (`web-ui/src/proxy.ts`), so new routes are covered, and it has no mode check of its own, so
  it applies wherever the API routes are served; the cloud build leaves it out with the API
  routes. The agent selection and model `PUT`s now also refuse cross-site requests and
  non-JSON bodies, and listing the models is a `GET` that never starts kiro-cli. Open the
  Web UI as `http://localhost:<port>` or `http://127.0.0.1:<port>`; another host name
  pointing at the machine is refused.
- **Cloud agent: `web_fetch` reaches public internet addresses only.** The agent's
  `web_fetch` tool now fetches through the same URL fetcher as the MCP attachment tools
  (`sdpm.tools.attachment.fetcher`). It rejects schemes other than http(s), ports other than
  80 and 443, and hosts that are, or resolve to, private, loopback, link-local or reserved
  addresses, including the instance metadata endpoints (`169.254.169.254`,
  `fd00:ec2::254`) and the AgentCore platform server on localhost. Every redirect hop is
  checked again, an HTTPS page cannot redirect to HTTP, and the connection goes to the
  address that passed the check, so a second DNS answer cannot redirect it. The agent gets
  a short error naming the URL and the reason. Public pages, PDFs and images are fetched
  as before. (AgentCore review F4) / Nothing.

## [0.12.0] - 2026-11-05

The Cloud Web UI now lets you send a message while the agent works, stop it for good,
come back to a running session, and keep chatting while composers write in the
background. It also adds comments on the preview, faster first replies and tighter
defaults for the AWS stack.

### Upgrading from 0.11

**AWS stack.** This release changes SdpmAuth, SdpmData, SdpmRuntime, SdpmAgent and
SdpmWebUi. Update them in one run: `git pull && ./scripts/deploy.sh`, or
`npx cdk deploy --all` in `infra/`. The new Web UI needs the new agent, and CDK updates
SdpmAgent before SdpmWebUi. Each item below is "what changes / what to do".

- **Self sign-up is off by default.** The SdpmAuth deploy switches an existing user pool
  to administrator-created users and removes sign-up from the sign-in page; existing users
  keep their accounts. / To keep self sign-up, set `auth.selfSignUp: true` in
  `infra/config.yaml` before you deploy, and optionally list `auth.allowedEmailDomains`.
  Otherwise create users as in the
  [Deploy guide](docs/en/deploy-cloudshell.md#creating-a-cognito-user-layer-4).
- **The runtimes carry resource policies.** The agent and MCP runtimes and their endpoints
  allow `InvokeAgentRuntime` and `StopRuntimeSession` (plus
  `InvokeAgentRuntimeWithWebSocketStream` on the agent runtime, for the Web UI's `/ws`) and
  deny `InvokeAgentRuntimeCommand`; the policies arrive with the SdpmRuntime and SdpmAgent
  deploys. / Nothing for the Web UI, the agent or MCP clients. A caller that used
  `InvokeAgentRuntimeCommand` gets 403.
- **Session ids carry their owner.** New session ids start with a prefix derived from the
  user's `sub`, and the agent and MCP runtimes admit such an id only for that user. Ids of
  the earlier format keep working when AgentCore Memory holds that user's history for them,
  so existing decks keep their chat. / Reload a chat tab that asks for it (once). A program
  that calls the agent's `/invocations` itself (a Slack or Teams bot) must start new session
  ids with the owner prefix and send the same id in the
  `X-Amzn-Bedrock-AgentCore-Runtime-Session-Id` header; see
  [Teams & Slack](docs/en/teams-slack-integration.md#request-body). MCP clients need no
  change.
- **The MCP runtime runs on AgentCore platform V2.** `platformVersion: "V2"` is now
  declared in `infra/lib/runtime-stack.ts`, so the SdpmRuntime deploy moves the MCP runtime
  to V2, and a deploy that changes neither the image nor the configuration no longer creates
  a runtime version. / Nothing. To stay on V1, see
  [Security](docs/en/security.md#agentcore-runtime-platform-versions).
- **Runtime log groups expire.** The deploy gives the AgentCore runtime log groups,
  existing ones included, the retention in `observability.logRetentionDays` (default 30
  days), so CloudWatch Logs removes older log data after the deploy. Model request and
  response bodies are no longer written to `otel-rt-logs`. / To keep logs longer, set
  `observability.logRetentionDays` before you deploy; export anything older that you need
  first.
- **The agent's AWS knowledge tools are documentation tools only.** The agent connects to
  the public AWS Knowledge MCP Server and offers five documentation tools; the agent role
  no longer has `aws-mcp:*`. / Nothing, unless your agent relied on other AWS MCP Server
  tools.
- **Narrower execution roles.** The agent runtime no longer has the decks table, the PPTX
  bucket or the `DECKS_TABLE` / `PPTX_BUCKET` variables. / Only forks whose agent code
  reads them need a change.
- **REST API.** Deck sharing is gone (`GET /decks/shared` and the `collaborator` role);
  deck lists no longer return `createdBy`; `GET /decks/{id}` returns `chatSessionId` to the
  owner only and ignores `include=slideJson`; upload handles are `uploads/{uuid}/{name}`
  (the earlier `uploads/{userId}/…` form is still accepted for the caller's own uploads
  during a transition). / Only clients that call the API directly need to adapt. To show a
  deck to others, make it public or send the PPTX / HTML.
- **Python dependencies (forks).** One uv workspace and one root `uv.lock` replace the
  per-package locks and the `requirements*.txt` / `constraints.txt` files; the Agent image
  builds from the repository root. / To change a dependency, edit the member's
  `pyproject.toml` and run `make lock`.

**MCP clients and CLI.** No tool was added, removed or renamed (still 20), no tool argument
changed, and the CLI commands are unchanged. These results changed:

- `run_python` on PPTX decks returns the same result locally and in the cloud. Read build
  warnings from `warnings["build"]` (`warnings` is now an object with `outline`,
  `layoutBias` and `build`), lint results from `errors.lintDiagnostics` (the top-level
  `lint_diagnostics` is gone), and parse `measure` as JSON (`{"error": …}`) when it does not
  start with `📐`.
- Cloud `run_style_python` returns `saved` as `{filename, name}`, without the S3 key.
- Cloud `read_attachment` / `import_attachment` take and return upload handles
  `uploads/{uuid}/{name}`.
- Local installs: `sdpm update` works as before. The MCP server's environment moves from
  `~/.sdpm/checkout/servers/local/.venv` to `~/.sdpm/checkout/.venv`; you can delete the
  old `servers/local/.venv` and `sdpm/.venv`.

### Added

- **Cloud chat: send any time, stop, reconnect and compose in the background.** In the
  Cloud Web UI (#502, #506, #510, #512, #513):
  - The send button stays enabled while the agent works. A message sent then is a steer: it
    reaches the running turn at its next step and shows in the chat, and in Memory, where
    the agent accepted it. A steer that a stop discarded is marked as not delivered.
  - The stop button stops the session's work, composers included. After a stop the agent
    starts no new tool call, MCP call or Memory event; a Presentation Maker call already
    running on the MCP runtime finishes there (a few seconds), as in Local mode. Without an
    acknowledgement in 3 seconds the Web UI falls back to StopRuntimeSession, and the agent
    process exits within 3 seconds of SIGTERM. Closing the tab never stops a turn; a
    60-minute watchdog bounds the work.
  - Opening the deck again, reloading the page or waking the computer while the session
    works reconnects and replays what was missed. When the session's process is gone, the
    chat shows the Memory history.
  - `compose_slides` runs in the background. The orchestrator says what is being composed
    and ends its turn, and you can keep chatting. The compose card stays live across turns
    and reloads and closes when the report arrives; the orchestrator then reviews the
    slides in a turn of its own. While composers run, the orchestrator can correct one with
    `message_composer`, and a composer can answer or raise a decision with
    `report_to_orchestrator`; both show in the chat as composer notes.

  The Web UI talks to the agent over a `/ws` WebSocket, and a session keeps its MCP
  clients, Agent and Memory session manager across turns. `/invocations` (Local and
  external clients) runs on the same session runtime: a turn that dispatched a compose
  streams until the session is idle and gets the report as the compose's `toolResult`, and
  a prompt that arrives while WebSocket-started work runs becomes a steer. Local mode is
  unchanged.
- **Comments on the preview.** Turn on the **Comment** tool (preview header, `C`, or the
  button on a hovered slide), draw or click frames on the slides, name them in comments
  with `@A`, and send them with **Request changes** (「修正を依頼」) as one change request.
  Unsent frames survive a reload. The server writes `reviews/<id>.json` in the deck and
  returns the chat message; the orchestrator dispatches one composer per slide, and the
  chat shows the request as a card. HTML decks show static slide previews while the tool is
  on. New API route `POST /decks/{id}/reviews`, with a matching local route; `get_deck` now
  returns `slideSize` for PPTX decks too. Desktop only, Local and AWS. (#473)
- **`agent-spectrum` style.** A bundled concept style for slides that are watched rather
  than presented (screen recordings, README stills): near-black ground, light type, the Web
  UI's five builder colours and a five-segment stripe on every slide. (#489)

### Changed

- **Faster first reply on the AWS stack.** The agent connects its MCP clients, loads the
  Memory session and fetches `start_presentation` at the same time, and fetches the role
  documents and the user's style and template lists once per agent process. The optional
  AWS Knowledge and AWS Pricing clients connect once per process; a turn does not wait for
  one that is still connecting (the chat shows it as not connected in time). The new deck
  screen builds the session before the first prompt. The MCP server warms LibreOffice once
  per process after the client has been quiet for 3 seconds, instead of on health checks,
  and loads its static data into the V2 snapshot. A style or template added during a
  session reaches the system prompt in the next agent session; `list_styles` /
  `list_templates` always return the current lists. (#503, #504, #510)
- **Self sign-up is off by default in the AWS stack.** The default Cognito user pool
  accepts only users created by an administrator. `auth.selfSignUp: true` turns sign-up on,
  and `auth.allowedEmailDomains` limits it to the listed domains (exact, case-insensitive,
  checked by a Pre sign-up Lambda trigger; administrator-created users are not checked).
  One-Click Deploy still creates the first user. See
  [Developer guide](docs/en/developer-guide.md#default-amazon-cognito-user-pool). (#498)
- **`run_python` returns the same result for PPTX decks locally and in the cloud.** The
  post-processing after a PPTX edit (build, render of the changed slides, measurement,
  compose, previews) lives in `sdpm.api.refresh_pptx`. In the cloud the rebuilt PPTX now
  goes through the same build as `generate_pptx`, and previews are rendered from the
  changed slides only. See Upgrading for the result fields. (#494)
- **README and documentation.** The README opens with an animation of the Web UI building a
  deck, the install commands and a gallery of seven styles, and shows the three ways to use
  SDPM. `docs/en/getting-started.md` is the user guide; setup and CDK deployment moved to
  `docs/en/developer-guide.md`, security notes to `docs/en/security.md`, migration guides to
  `docs/en/migration/`. Diagrams are redrawn from the current code; new Japanese pages for
  custom templates and uninstall. (#484, #489)
- **One Python lock.** The repository root is a uv workspace (`sdpm`, `servers/local`,
  `servers/remote`, `agent`, `api`) with one `uv.lock`; the runtime images and the API
  Lambda bundle install exactly the locked versions, hash-checked. (#475)
- **CI and Dependabot.** CI builds and starts both runtime images and imports the API Lambda
  bundle in the Lambda runtime image. Dependabot minor and patch updates for uv and GitHub
  Actions merge on their own once the required checks pass. (#474, #476)
- **Upload conversion moved into the core.** PDF / DOCX / XLSX / PPTX conversion lives in
  `sdpm.tools.attachment.ingest`, so `sdpm-skill` now depends on `pypdf>=6.15.0`,
  `pdfplumber`, `python-docx` and `openpyxl`. Results are unchanged. (#477)
- **One style per name in the AWS style lists.** A user style saved under a bundled style's
  name is listed once, as the user's, in the Web UI gallery and in `list_styles` /
  `start_style`, as Local already did. (#491)
- **One set of attachment rules for every client.** How the orchestrator reads and cites
  attachments lives only in `orchestrator.md` and the `attachments` guide; the AWS agent
  prompt keeps only the `[Attached:…]` marker format, so Cloud briefs follow the Local
  rules and every attached file is imported. (#492)

### Removed

- **Deck sharing with specific users and the `collaborator` role (breaking).** The Share
  dialog, the **Shared** tab and `GET /decks/shared` are gone. The feature never worked:
  nothing wrote the sharing records. Deck roles are owner / viewer / none. To show a deck to
  others, make it public (**Internal**) or send the PPTX / HTML. (#479)
- **Unused code.** Unused Web UI components and dependencies, the `include=slideJson`
  option of `GET /decks/{id}` (now ignored), the local `/api/agent/config` route and the API
  Lambda's direct document-parser dependencies. (#478)
- **The compose card's own stop button and the composers' time budget.** The compose card's
  **Cancel** button and its "Stopping…" state are gone; the main stop button next to the
  chat input stops compose too. Composers no longer get a per-slide deadline or the "Time
  budget reached" notice, and the card no longer shows "rushed". A composer is still
  stopped after 5 consecutive tool errors or a tool-call loop. (#500)

### Fixed

- **Decks with speaker notes built on a template without a notes master now open in
  Keynote and Quick Look.** The builder declares the notes master in `presentation.xml`.
  Regenerate existing decks to pick up the fix. (#508, thanks @takke1986)
- **Deploying `SdpmAuth` no longer removes the `sdpm-mcp/invoke` scope from the Web UI's
  Cognito app client**, which made the agent's calls to the MCP runtime fail with 401. The
  client is updated in place. (#509)
- **A slide's live preview is no longer taken from another slide's compose file** (slug
  `intro` took `intro_2`'s), and writing one slide's compose on the AWS stack no longer
  deletes another's. (#494)
- **The API Lambda no longer leaves template copies in `/tmp`.** (#491)
- **Local Web UI no longer opens the deck folder as a deck** when a new chat starts, and no
  longer sends a `PATCH` the local server does not have. (#480)
- **Local Web UI reopens a deck without "Sorry, something went wrong".** A reopened deck
  reuses its live agent process; a second prompt to a busy chat or a session held by
  another kiro-cli gets a translated message. (#487)
- **Local Web UI frees a deck's agent process when its turn ends**, so the limit of three
  processes stops the oldest idle one. (#490)
- **Cloud `read_attachment` works again** (it failed on every call since 2026-10-08), and
  Cloud `import_attachment` reports the actual conversion error. (#483, #495)
- **Live previews keep cut-outs in icons and shapes.** Local and remote share one compose
  module (`sdpm.engine.preview.compose`). (#485)
- **Previews no longer add a shadow to shapes and lines on light templates.** An element
  has a shadow only when its JSON asks for one. (#486)
- **Untranslated Web UI strings** (deck page slide count, Folder button, deck list load
  error) are translated. (#488, #496)

### Security

- **The AgentCore runtimes allow only the operations the app uses.** A resource-based policy
  on the agent and MCP runtimes and their endpoints allows `InvokeAgentRuntime` and
  `StopRuntimeSession`, plus `InvokeAgentRuntimeWithWebSocketStream` on the agent runtime,
  and denies `InvokeAgentRuntimeCommand`. (#501, #510)
- **Agent and MCP runtime sessions are bound to their owner.** New session ids carry a
  prefix derived from the signed-in user (`shared/session_owner.py`), the agent and the MCP
  server admit such an id only for that user, and each runtime process serves one user. On
  `/ws` the agent checks the owner on every message. Earlier ids are admitted when Memory
  holds the user's history for them. Local mode is unchanged. (#506, #510)
- **Narrower execution roles.** The agent role loses deck storage access, is limited to its
  own Memory and image repository, and denies user-id delegation and calls through
  AWS-managed MCP servers. Both runtime roles trust AgentCore only for the deploying
  account and Region; the MCP role drops unused permissions; the API Lambda's `ListEvents`
  is limited to the agent's Memory. (#499)
- **The agent's AWS knowledge tools are limited to documentation tools**
  (`aws___search_documentation`, `aws___read_documentation`, `aws___retrieve_skill`,
  `aws___list_regions`, `aws___get_regional_availability`) on the public AWS Knowledge MCP
  Server. The `mcp-proxy-for-aws` dependency is removed. (#499)
- **The agent accepts `prompt` as text only**; anything else gets a `bad_input` error.
  (#499)
- **User ids stay out of agent context and other users' responses.** Cloud upload handles
  are `uploads/{uuid}/{name}`, and the MCP server builds the S3 key from the signed-in
  caller. The earlier form is accepted for the caller's own uploads until the first minor
  release 90 days after this one. Deck lists no longer return `createdBy`, `GET /decks/{id}`
  returns `chatSessionId` to the owner only, and `run_style_python` no longer returns the
  S3 key. (#495)
- **Composers see only their deck tools**, as the orchestrator already did. (#495)
- **Local Web UI refuses cross-site POSTs.** Every POST route of the local server answers
  403 when the browser's `Origin` is another site; requests without `Origin` (scripts,
  curl) are unaffected. (#473)
- **Model request and response bodies are no longer written to the runtime logs, and the
  runtime log groups expire.** Both runtimes set
  `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=false`; token counts and the
  [usage measurement](docs/en/usage-measurement.md) events are unchanged. The runtime log
  groups get the retention in `observability.logRetentionDays` (default 30 days). The
  Strands tracer still records conversation text in the agent runtime log group. (#507)

## [0.11.0] - 2026-10-31

### Added

- **HTML output mode.** A deck can be a browser presentation instead of a PPTX, locally and
  on the AWS stack. Ask for an HTML / browser deck, write `@format:html`, or use the
  **Build as HTML** pill (「HTML で作成」) on the first chat screen (also in the `/` picker's
  **Format** section; PPTX stays the default). The deck gets `deck.json`
  `outputFormat: "html"` (`init_deck_workspace(name, output_format="html")`, which also
  returns `format_notes`, the `html-deck` guide), and composers are dispatched with
  `start_composing(deck_id, assigned_slugs, mode="html")`, which returns the HTML composer
  document, the template's converted layouts and the deck's shared `deck.css`. HTML decks
  choose a template and style as PPTX decks do (`apply_style(deck_id, style, template)`);
  template decorations are converted to SVG when LibreOffice and poppler are installed.
  Each slide is an HTML fragment under `slides/`; `run_python` assembles them into one
  offline `output.html` on reveal.js 6 with speaker notes (`S` opens the speaker view), and
  every image is embedded. Slides may run inline scripts, with Apache ECharts 6.1.0 and D3
  7.9.0 embedded only in decks that declare them (`<section data-libs="echarts d3">`); all
  three libraries are vendored under `sdpm/vendor/` with their licenses and a checksum
  manifest checked in CI. `output.html` carries a Content-Security-Policy that allows only
  the engine's scripts and each slide's inline scripts by sha256 hash, plus `data:` images,
  fonts and media (`connect-src 'none'`, no-referrer), and every external link opens in a new
  tab. Static checks cover structure, layouts and placeholders, fonts, `deck.css`, embedded
  sizes, CSP-blocked constructs and scripts that reach outside the deck (`script-external`:
  navigation, new tabs, external URLs, WebRTC). After each build that changes slides, the
  browser check opens those slides in a browser (locally headless Chrome or Edge, in the
  cloud AWS AgentCore Browser) with network requests blocked and WebRTC disabled before slide
  code runs, reports layout findings (`overlap`, `overflow`, `outside-region`,
  `decoration-overlap`) and JS errors as warnings (`browser_check` in the result;
  `SDPM_BROWSER=none` turns it off), and leaves a PNG per slide (`preview_files` locally,
  `get_preview` in the cloud). A skipped, stopped or unfinished check is reported as such,
  never as clean. In the Web UI an HTML deck plays in a sandboxed in-app player with
  **Present** (new tab, link valid for 4 hours), **PDF** (print view, template backgrounds
  included) and **HTML** (download `output.html`); slides whose scripts reach outside the
  deck are listed in a warning next to Present / Download, on shared decks too. Thumbnails
  are static per-slide HTML in `sandbox=""` iframes; the local Web UI has one **Open**
  button. Sharing and public decks work as for PPTX; HTML files live under `html/` in the
  deck bucket and are served only through presigned URLs. The CLI gains `generate_html
  <deck>`. Translation, PPTX import, hand-edit sync, `code_to_slide` and the local
  `generate_pptx` refuse HTML decks with a message, and an invalid `deck.json`
  `outputFormat` stops every build. New dependency: `websockets`. The local Web UI dev
  servers (`npm run dev`, `npm run dev:local`) now listen on 127.0.0.1 only. PPTX behaviour
  is unchanged and the MCP tool count stays at 20. Deploy: SdpmData, SdpmRuntime,
  SdpmAgent, SdpmWebUi and the Web UI.
- **Claude Haiku 5.5** is a selectable model (`global.anthropic.claude-haiku-5-5`) for
  both Chat and Create. It uses the extended-thinking profile (no `temperature`; Bedrock
  rejects 0.1 with "temperature is deprecated"), with prompt caching enabled, and is
  listed in the example config's Recommended group. Unlike Haiku 4.5 it is not
  excluded from the Create picker.

### Changed

- **AgentCore runtime role.** The MCP runtime role gains
  `bedrock-agentcore:StartBrowserSession`, `StopBrowserSession` and
  `ConnectBrowserAutomationStream` on `arn:aws:bedrock-agentcore:<region>:aws:browser/aws.browser.v1`
  only.

### Removed

- **Python 3.10 is no longer supported (breaking).** `requires-python` is now `>=3.11`
  for `sdpm`, `servers/local`, `servers/remote` and the repository root, and the Claude
  Desktop bundle (`scripts/mcpb/manifest.json`) requires `>=3.11`. Python 3.10 reached
  end of life in October 2026, and Pillow 13 (which fixes the open Pillow advisories) no
  longer supports it, so 3.10 installs were stuck on a vulnerable Pillow 12.3.0.
  **Migration:** usually nothing to do. Every entry point runs through `uv`, which
  downloads a matching Python when the one on the machine is too old. Only setups that
  disable uv's Python downloads (`UV_PYTHON_DOWNLOADS=never`, offline machines) need a
  Python 3.11+ on the machine.

### Security

- Pillow 12.3.0 → 13.0.0 and pypdf 6.19.0 → 6.21.4 in every lock and in the
  `servers/remote` image constraints (Dependabot critical / high advisories).

## [0.10.4] - 2026-10-02

### Fixed

- **Web UI previews no longer go stale when a slide is edited without being measured.**
  `run_python` used to regenerate the live-preview data (`compose/`) and preview images only
  for the `measure_slides` slugs, so a slide written in the same call but not listed — or a
  slide the layout pass wrote but did not sample — kept its old (or no) preview. Rendering now
  follows the change: every slide the written files can alter (the slide itself, slides
  referencing a changed `includes/` file, `override` children, or every slide when `deck.json`
  / `specs/outline.md` changed) is re-rendered, plus the `measure_slides` slugs. Measurement
  (overflow, layout bias, invalid layouts) still covers only `measure_slides`. Applies to both
  the local and the AWS server. A layout pass now renders every slide it writes, so that call
  takes longer.

## [0.10.3] - 2026-09-30

### Added

- **GPT-6.1 Sol** is a selectable model (`global.openai.gpt-6.1-sol`) and replaces
  GPT-6 Sol in the example config's Recommended group. It uses the same profile as the
  other GPT models (no `temperature`, no Bedrock `cachePoint` — both are rejected on
  Converse; model-native implicit prompt caching still applies).

### Fixed

- **Local Web UI: "Continue from a kiro session" picker loads in well under a second.**
  It used to read every session log under `~/.kiro/sessions/cli` in full on each open
  (measured ~100 s on a 3.7 GB store); the list is now built from session metadata, and
  a log is read only up to its first prompt when a session has no stored title. The
  per-session message count is no longer shown. The "Show all" list also scrolls now
  instead of being clipped.

## [0.10.2] - 2026-09-29

### Added

- **Claude Sonnet 5.5** is a selectable model (`global.anthropic.claude-sonnet-5-5`) and
  replaces Sonnet 5 in the example config's Recommended group. It uses the
  extended-thinking profile (no `temperature`; Bedrock rejects 0.1 with "temperature is
  deprecated"), with prompt caching enabled.

## [0.10.1] - 2026-09-28

### Fixed

- **Continuing a kiro-cli session no longer starts without the sdpm tools (Web UI
  Local mode)** — after forking a session the Web UI switches the agent with
  `session/set_mode`, which replies before the orchestrator's `sdpm` MCP server is up.
  The continuation greeting could then run without `start_presentation` and fall back
  to reading role documents from the checkout. The fork now waits for
  `_kiro.dev/mcp/server_initialized` (`sdpm`) before the first prompt, up to the
  server's 120 s timeout.

## [0.10.0] - 2026-09-28

### Added

- **MCP prompts `sdpm-vibe`, `sdpm-spec`, `sdpm-style`, `sdpm-translate`** — user-invoked entry
  points every MCP client can surface (Claude Desktop's "+" menu, Claude Code
  `/mcp__sdpm__sdpm-vibe`, VS Code `/mcp.sdpm.sdpm-vibe`, Kiro CLI `/sdpm-vibe`). `sdpm-vibe` and
  `sdpm-spec` carry the `Interaction mode: fast` / `dialogue` token the orchestrator
  already understands, so the Web UI's Spec / Vibe choice is available from any
  client; each prompt is one line naming the role's entry tool — the role text
  itself is still fetched, never copied. Defined once in `sdpm.tools.prompts`,
  bound by the local, ACP and remote servers.

- **Role entry tools — `start_presentation`, `start_composing`, `start_style`,
  `start_translation`.** Each returns the role document *and* what that role
  always reads first, in one call: the orchestrator gets the style and template
  catalogues and the output directory; a composer gets the slide JSON spec, the
  deck's `brief` / `outline` / `art_direction`, `deck.json`, the template's
  layout analysis, which slides exist, and the JSON of its assigned slides (plus
  any override-group head they inherit from, marked read-only) — after the specs
  have been validated, so a composer never starts from broken specs; the style
  role gets the catalogue and one bundled style's HTML to imitate; translate gets
  the source deck's shape and the sibling path. The payload is split into a
  deck-independent `static` part (cacheable) and a per-call part. Register the
  MCP server and ask for slides: with no skills, no agent definition and server
  instructions disabled, the first tool the model calls is `start_presentation`
  in 9/9 trials on Kiro CLI and 9/9 on Claude Code (previously 7/9
  `read_workflows`, 1/9 straight to `init_presentation`, 1/9 no tool at all).
  The CLI has a matching `start <role>` subcommand.
- **`apply_style` returns `style_toc`** — a line-numbered map of the style file
  (one entry per `<style>` block and per `.slide`: line, classes, preceding
  comments, first visible text) so the orchestrator reads the rules and outline
  guidance it needs with one `run_python` `read_text` + line slice. Structural
  only: no dependence on the Part convention a user-authored style may skip.
- `SDPM_DISABLE_INSTRUCTIONS=1` serves no MCP server instructions — nothing
  depends on them any more; the entry tools' own descriptions carry the routing.

- **One installer, one launcher.** `install.sh` / `install.ps1` install SDPM into
  `~/.sdpm` once — dependencies, checkout, MCP server environment, icon catalogs — and
  create the `sdpm` launcher. The installer asks two questions: whether to add the browser
  Web UI (`--full` / `--mcp-only`; MCP-only needs no Node.js) and which detected MCP
  clients to connect — a checklist of the detected clients, ending in a ✓ / – / ✗ result table
  (`--register` / `--no-register`). `sdpm webui` starts the Web UI,
  `sdpm mcp` runs the server on stdio, `sdpm register` / `unregister` / `mcp-config`
  connect clients through their own CLIs — Claude Code, VS Code, Codex — or open Cursor's
  deep link built with the real paths; other clients get the JSON and the file it belongs
  in. Kiro CLI gets a dedicated `sdpm` agent (`~/.kiro/agents/sdpm.json`: the MCP server,
  trusted `@sdpm` / `use_subagent`, sub-agents restricted to itself, no prompt text) instead
  of an entry in the global `mcp.json` — nothing is added to other sessions, and composers
  need no approval per `run_python`. `sdpm register kiro-cli` also detects the old
  installer's `sdpm-composer` agent, skill links and global `mcp.json` entry and offers to
  remove them; a user-authored agent of the same name is left alone. `sdpm` alone shows status; `sdpm update
  [--with-webui]` upgrades both surfaces; `sdpm uninstall` removes everything. Client
  detection, configuration and registration live once in
  `servers/local/client_config.py`; both launchers delegate to it. Every client
  configuration points at the absolute `uv` and checkout paths (GUI apps do not inherit
  `PATH`). Same command set on macOS, Linux and Windows (Windows verified in CI only).
- **Previews report what is missing, once, where it matters.** When LibreOffice or
  poppler is absent, the build result carries `preview: {"status": "unavailable",
  "missing": [...], "install": "<one command for this OS>"}` and the deck still builds;
  nothing else nags. Icon catalogs missing for any reason are fetched in the background on
  the server's first start (`SDPM_AUTO_INSTALL_ASSETS=0` opts out), and `search_assets`
  reports a missing or in-progress catalog instead of exiting the process.

- **Bundled styles re-organised into two tiers** — an *orthodox* tier for when
  looks do not matter (`report`, `briefing`, `aws-light`, `aws-dark`) and a
  *concept* tier chosen by look (added in phases, listed below). The previous
  purpose-based lineup (`consulting`, `keynote`, `facilitation`, `engineering`,
  `lecture`) is removed: purpose belongs to the outline, not the style, and
  those five differed from each other only by accent hue. Each style is a
  rulebook, reference and gallery sample in one file: a design decision with
  DO / DON'T rules derived from it, a Message & Outline part (per-slide
  density, title grammar, chapter shape), palette and type ramp with
  usage rules, the repeated frame, and 8–12 annotated pattern slides showing how
  *that* style builds numbers, comparisons, processes, tables, charts and more.
  All styles define `--color-text` (read by `apply_style`) and `--fs-*` sizes (read
  by the build-time font-size lint). Lineup and intent: `docs/en/custom-template.md`.
  - `report` — white, serif findings, one deep-green accent, tables and small
    multiples, greyscale-safe.
  - `briefing` — dark technical-briefing style (noun-phrase titles with a
    topic sentence, header bands and rules instead of cards, one teal accent).
  - `aws-dark` / `aws-light` — Squid Ink or white ground, the official
    service-category colours as `--cat-*` tokens with per-background tints,
    official icons, one Smile Orange emphasis per slide; the two files differ
    only in `:root` and the palette specimens.
  - Concept tier, chosen by look. Each states numeric limits for how far the
    look may be pushed (border and shadow sizes, colours per slide, words per
    title, rotation) so composers cannot drift: `neo-brutalist` (cream, 6px
    black borders, hard 12px shadows, flat primary fills), `typographic`
    (white, 384px display type bleeding off the left edge, black-and-grey
    focus stacks, one red word, no shapes at all),
    `signal` (near-black, one safety-yellow panel, upright ultra-bold
    headlines, hazard stripe), `racing` (near-black, italic condensed
    headlines, blue-violet-red stripe, speed lines), `bento` (soft grey, white
    rounded tiles on a fixed grid, one dark and at most one accent tile),
    `newspaper` (aged paper, serif headlines, hairlines, 2–3 justified
    columns, drop cap, one red), `swiss-poster` (white, one red geometric
    shape that may bleed, grid lines, vertical label), `duotone` (near-black
    and orange split by one hard edge, orange type as the accent on the dark
    field, shape bar charts with one white bar).
  - `prism-dark` / `prism-light` — the first bundled styles whose identity is a
    gradient. The rule is a role, not a quota: one violet-to-pink gradient is a
    *pointer* that marks the thing the slide title is talking about (gradient
    text on the key figure, a 4px outline plus one filled pill on the chosen
    card, or one gradient bar); everything else is flat, and a 40px gradient bar
    down the left edge is the only constant. Crisp edges only — no blur, glow,
    radial ramps or gradient panels. Note: LibreOffice previews render
    `textGradient` / `lineGradient` as the first stop colour (solid violet);
    PowerPoint and Keynote render the gradient. Shape fills preview correctly.
  - `aws-console` — the deck looks like the AWS Management Console. Two dark
    header bands (wordmark, a search box that shows the deck title and slide
    index, a notification badge counting open actions, date and presenter in the
    region / account positions, a favourites row of numbered section chips, the current one lit) over a
    white toolbar; a page title with an Info link and an outline + orange button
    pair; white 2px-bordered containers with drag handle, Info link, kebab and
    resize handle; blue links and blue metrics; three fixed status colours;
    dense 56px rows instead of prose. Orange appears only as the one action
    button. Final concept-tier lineup is eleven styles (the planned `memphis`,
    `chalkboard`, `art-deco` and `zine` were dropped).
- **Style contract test** (`tests/test_builtin_styles_contract.py`) and a
  style-verification sample deck (`tests/fixtures/style-sample-deck/`).
- **Styles now set the deck ground.** `apply_style` copies the style's
  `--color-bg` into `deck.json` as `defaultBackground`, and the builder fills
  every slide that has no `background` of its own with it (table auto-colours
  and the icon theme follow). Until now only `--color-text` was applied, so a
  cream or near-black style rendered on the template's white or navy unless
  each slide set `background` by hand.
- **Bulk delete in the deck list** — hover a card in My Decks and tick its
  checkbox (or press "Select" in the header) to enter selection mode; click
  toggles, shift-click selects a range, ⌘/Ctrl+A selects everything shown,
  Escape leaves. A floating bar shows the count with Select all / Delete /
  Cancel; one confirmation deletes the whole selection (five requests in
  flight at a time, progress in the bar, failures reported and left in the
  list). Owner tab only; the local build shows the checkbox permanently on
  touch-sized screens.
- **Claude Opus 5.5, GPT-6 Sol and GPT-6 Luna** are selectable models
  (`global.anthropic.claude-opus-5-5`, `global.openai.gpt-6-sol`,
  `global.openai.gpt-6-luna`). Opus 5.5 uses the extended-thinking profile
  (no `temperature`, prompt cache on); Sol and Luna use the same Converse
  profile as Astra (no `temperature`, no Bedrock `cachePoint` — implicit
  caching only). All three are compose-capable. Add the IDs to
  `model.allowedModelIds` in `infra/config.yaml` and redeploy to enable them.
- **Recommended / Other models grouping in the model picker** — operators can
  list a few models under `model.recommendedModelIds` in `infra/config.yaml`;
  the Settings Chat / Create pickers then show them first under a "Recommended"
  heading and the remaining allowed models under "Other models" (order within
  each group follows `allowedModelIds`). Without the key the list stays flat.
  Both defaults must be in the recommended list — `cdk synth` fails otherwise.
  The badge on the default model now reads "Default" instead of "Recommended".
- **`/` picker for template and style in the chat input** — typing `/` at the
  start of a line or after whitespace opens an inline popup to pick a
  template or style without leaving the compose flow; Enter/Tab/click inserts
  an `@template:<name>` or `@style:<name>` token (quoted when the name has
  spaces) at the cursor. The existing Art Direction pane pickers (template
  cards, style cards) now insert the same tokens instead of a fixed English
  sentence. Sent messages highlight the tokens like existing `@Page N`
  mentions. The orchestrator treats these tokens as explicit choices — it
  uses them as given, in fast mode too, and asks rather than substituting if
  the named template or style does not exist.

- **Continue a deck from a kiro-cli session (Web UI Local mode)** — any chat
  you had in `kiro-cli` on the machine can be the starting point of a deck.
  The empty chat offers the last 24 hours of sessions as cards; the **+** menu
  opens the full picker grouped by project (subagent children and SDPM's own
  sessions are hidden by default). Picking one forks the session into a new ID
  — the files under `~/.kiro/sessions/cli/` are never written — loads it over
  ACP `session/load`, switches the agent to `sdpm-orchestrator` with
  `session/set_mode`, and the agent replies at once with what the work was
  about plus one question (audience and talk length). A chip above the chat
  shows the source session. The orchestrator workflow gained a `Continued
  from:` paragraph defining that first reply.

### Removed

- **The plugin layer, skills and the Kiro installer.** `plugin.json` + `mcp.json` (Agent
  Plugins / Kiro Power), `.claude-plugin/`, `.codex-plugin/` + `.mcp.json`, `skills/`, the
  `sdpm-composer` Claude Code agent, `clients/kiro/install.py` and `make install-kiro`.
  Since the `start_*` entry tools (#394) and the `sdpm-*` prompts (#395) nothing has to be
  placed on the agent side; these only wrapped one MCP server line in vendor manifests
  and carried three extra copies of the version. The `uvx --from git+https://…` path and
  its generated snippets are removed with them: PyPI is unavailable to this repository,
  the git URL followed `main` yet was frozen by uv's cache, and it gave a user who also
  installed the Web UI a second copy of the server. Migration: run the installer once and
  see `docs/en/migration-onboarding.md`. The Claude Desktop `.mcpb` bundle stays
  (now built from `scripts/mcpb/`).

### Fixed

- `code_block` rendered code one character per line: the element margins were written
  as EMU (`50000` / `30000`) but the builder reads them as px, so the text area collapsed.
  Margins are now px (8 / 5), the code body uses a monospace font on every surface, and
  the remote server's `code_block` shares `sdpm.api.code_block` instead of a second
  element builder. (Reported in
  [a fork-update writeup](https://qiita.com/yama3133/items/1b1dc9c26f47ab726ec5).)

- `grid` accepts `rows` / `columns` given as an int (`"rows": 1`) or a token list;
  the int form crashed the tool in a real composer run.

- **A typed element carrying `_comment` is built, not dropped.** The builder,
  diff and lint treated *any* element with a `_comment` key as a comment-only
  entry and skipped it, although `slide-json-spec` says the key may be used
  inside elements as an ignored annotation. A layout pass that annotated its
  frame elements (`{"type": "textbox", "_comment": "frame: slide title", …}`)
  therefore shipped a deck with no titles, edge bars or rules — and nothing
  warned. Only entries without a `type` (section markers, `region:` layout
  regions) are comment-only now (`sdpm.engine.schema.is_comment_element`).
- **`list_styles` no longer makes hidden styles look non-existent.** With pins
  set, the default listing drops every style that is neither pinned nor
  user-created, and the orchestrator is told not to substitute a style it cannot
  find — so asking for an unpinned bundled style was answered with "that style
  does not exist". The payload now carries `other_styles` (the hidden names) and
  a `hint` whenever the pin filter dropped something, so the agent can use the
  name directly with `apply_style` (which never depended on pins) or fetch
  descriptions with `include_all=True`. Both keys are absent when nothing was
  hidden. Local and remote servers share the new `build_styles_listing()`.
- **Shapes and connectors no longer inherit the template theme's shadow.**
  python-pptx gives every autoshape a default `<p:style effectRef>` that
  resolves to the theme's effect style — an outer shadow in the Office default
  theme and in the bundled blank templates — so any filled shape or line built
  from JSON without a `shadow` key grew a shadow nobody asked for. The builder
  now always writes an explicit effect list (empty when no effect is requested),
  and `"shadow": "none"` (also glow / softEdge / reflection / bevel) is an
  explicit off instead of falling back to the `md` preset. Decks that relied on
  the accidental theme shadow will render flat; set `"shadow": "sm"` where a
  shadow is wanted.
- **Local ACP prompt errors no longer hang the stream** — an RPC error from
  `session/prompt` now surfaces on the SSE stream as an error event instead of
  an unhandled rejection with the chat stuck in "thinking".
- **Local MCP server starts on native Windows** (#385). The attachment stage
  cache imported the POSIX-only `fcntl` module at load time and fsynced
  directories by opening them, both of which fail on Windows. The cache and the
  import bundle committer now share one lock-free `publish_directory`
  primitive (`sdpm.tools.attachment.atomic`): stage in a writer-unique
  directory, fsync, then a single rename; if another writer lands first, verify
  and reuse its result. This also drops a lock file whose unlink-on-release
  could let two writers hold the lock at once, and aligns the cache's fsync
  coverage with the bundle committer's. Directory fsync is skipped on Windows.

### Changed

- **A style is now a short deck about itself, built in itself.** The bundled styles drop their
  specimen parts — palette and type-ramp sheets, the finished-pattern Part 7, per-slide frame
  copies — and become Cover → Rules → Message & Outline → Patterns → Closing, every slide a real
  slide of the style at the style's **own density** (a `<!-- Density: N -->` marker the
  contract test enforces on every slide). What the gallery shows is what a deck in that style
  looks like, and composers no longer copy cramped reference slides. Palette and size usage
  live in comments beside the `:root` tokens; frames, components and patterns are commented
  where they first appear. Components are named by **role** from one vocabulary in the style
  workflow (`container`, `selected`, `takeaway`, `numbered`, `metric`, `step`, `connector`,
  `tag`, `table`, `chart`, `icon` required; `phase`, `hub`, `axis`, … optional); each pattern slide
  (`comparison`, `columns`, `process`, `metric`, `table`, `chart`, `diagram` required) is built as the
  pattern it explains and names its regions for the layout pass. Non-rectangular parts use
  `.shape-<json shape name>` classes drawn with `clip-path`. The 15 files total 594k characters
  instead of 829k. Tokens and `<title>` descriptions are unchanged, so decks already built and
  user styles in the old skeleton keep working.

- **Slides draw their structure instead of writing it.** Decks built since the component
  vocabulary was dropped carried no icons and almost no diagrams. The slide JSON spec gains
  **Visual forms** — when to draw, how to use icons (`search_assets`, label, size, colour), and
  build recipes for flow, cycle, hub, hierarchy, matrix, spectrum, timeline, stack, funnel,
  brace, progress, isotype, before-after and icon + label rows. The outline names the form a
  slide's content calls for; the composer treats a style's patterns as how it draws, not as the
  limit of what a slide may show. Every bundled style defines its `icon` treatment, states how
  much it illustrates, and carries a `diagram` pattern; icons are inline SVG symbols named after
  their `search_assets` asset, so the gallery shows them too.

- **Styles carry no stock decoration.** The decoration roles (orb, ring, glow, gradient
  field, watermark, accent bar, hero graphic, icon frame) are gone from the style workflow,
  the slide JSON spec and all 15 bundled styles; a named list of ornament became a menu every
  style picked from. Decoration is now defined like any other component, and its comment says
  what it does in that style's decision (Signal's hazard rail, Racing's cover speed lines).
  The restored component catalog guide (`components.md`) is removed again: A/B decks with and
  without it were equally rich, and the guide cost every composer ~40k characters.

- **`start_presentation` / `start_style` return every style, `pinned` flagged.**
  The pin filter is a gallery concern; the role picking a style sees the whole
  catalogue with the user's favourites marked. `list_styles` keeps its
  pinned-by-default behaviour.
- **Bundled styles no longer prescribe a slide count.** 13 of 15 stated a range
  (often with a "20-minute talk" assumption). Length follows the brief and the
  material; a style states per-slide density and chapter shape. The ranges are
  rephrased as density statements in each style's voice; the style workflow's
  Part 3 contract and the orchestrator say the same.
- **`init_presentation` → `init_deck_workspace`.** The old name read like the
  place to start and competed with the entry tool; the tool only creates
  `deck.json`, `slides/` and `specs/`. Same signature and result.
- **`slide-json-spec` is a guide** (`read_guides(["slide-json-spec"])`) — it
  arrives with `start_composing` / `start_translation`, so re-reading it is the
  only remaining direct use.
- **Role documents no longer ask for what the entry tool already returned**
  (no `list_styles()` / `list_templates()` step; the composer reads its inputs
  from the `start_composing` payload rather than from files). The orchestrator's
  composer spawn prompt is `start_composing(deck_id, assigned_slugs)` and works
  with any sub-agent that has the sdpm tools — a dedicated composer agent or a
  skill is no longer required, and the `sdpm-*` skills are now one-line calls to
  the entry tools.
- **Tool descriptions say when to call a tool; what each argument means is on the
  argument (schema property description); formats, examples and internal structures
  live in guides.** `grid`, `arch_diagram` and `diff_pptx` point at their guides
  instead of inlining the spec; a new `attachments` guide takes what
  `read_attachment` / `import_attachment` carried. The local server's tool
  surface (description + schema, sent to the model on every turn) shrinks from
  18.4K to 13.6K characters. With the rewritten descriptions the first tool the
  model calls, MCP only, was the matching entry tool in 30/30 trials on each of
  Kiro CLI and Claude Code (create / edit / outline / translate / style prompts).
- **Cloud agent (L4)** loads roles through the same entry tools: the role
  document goes to the system prompt (`Source.mcp(..., pick="static.workflow")`),
  the composer's slide spec joins the cached system prefix, and each composer
  opens with a replayed `start_composing` call instead of the agent hand-rolling
  a `run_python` prefetch of the specs. `compose_slides` lost its
  `_prefetch_deck_specs` and template pre-analysis.
- **The `style` workflow now defines what a style is** — the Part 0–7 skeleton,
  the `:root` token contract, HTML constraints and writing principles (state the
  design decision, derive the rules; describe by design, not by brand). Demo type
  is rendered at true slide scale (`calc(var(--fs-*) * 1.5)`: the 1920 px canvas is
  960 slide-pt, CSS draws 1pt as 1.333 px), so box heights copied from a style no
  longer overflow when built.
- **Orchestrator writes the style before the outline** (brief → style → outline):
  a style's Message & Outline part fixes deck length, density, title grammar and
  chapter shape, so an outline written first had to be rewritten.
- **Onboarding now starts with two equal entry points** — the README and Getting Started
  ask whether to use the full browser experience or the AI agent already installed, then
  provide a one-action path. Layer terminology moved out of setup instructions and remains
  in the architecture reference. The Web UI Local mode is no longer labeled experimental.
- **`sdpm-skill` now builds with hatchling** — source distributions and wheels include the
  runtime knowledge, templates, and shared support code required by checkout-free `uvx`
  execution.
- **Off-screen slides are always drawn in their final state** — the
  agent-cursor animation now plays only for a live update on the slide you are
  looking at. A change that lands on a slide out of view is drawn immediately
  and completely, with nothing held back and no replay when you scroll to it.
  This walks back the "kept undrawn and replayed within 60 s" behaviour
  introduced with the large-deck animation work below: on review it meant
  waiting through a re-enactment on every slide, two at a time, and whether a
  slide replayed or simply appeared depended on how fast you scrolled. The
  load-reducing parts (two concurrent animations, one typewriter frame loop,
  hoisted defs, `content-visibility: auto`, follow-scroll) are unchanged.
- **Slide list moves instead of jumping** — slides that appear, disappear or
  move in the Slides tab slide into place (both grid and full view); a
  regenerated preview crossfades over the old image instead of flashing a
  skeleton, and its glow starts when the new image is actually on screen.
  Clicking a thumbnail in grid view opens the full view at that slide (the card
  grows into place). Reveal stagger is capped so the last slide of a long deck
  no longer waits. All motion honours the OS reduced-motion setting.
- **Chat input height is always right** — the message box now grows with its
  content via `react-textarea-autosize` (1–5 rows) instead of a hand-rolled
  height calculation that could misjudge IME composition and pasted text.
- **Compose animation is cheap again on large decks** — only slides in view
  are drawn by the agent cursors (at most two at a time); changes that land on
  a slide you are not looking at are kept undrawn and replayed with the same
  cursor animation when you reach it (within 60 s; older changes just appear).
  One shared frame loop drives every typewriter, defs are mounted once per
  deck, off-screen slides skip layout and paint, and the per-slide polling is
  gone. Main-thread work during a compose burst drops by about half and a
  finished deck scrolls at full frame rate. The full view now follows the
  slide being composed until you scroll yourself.

### Removed

- **`list_guides`.** `read_guides`' description lists the guide catalogue.
- **`diff_pptx` as an MCP tool.** Hand-edit sync stays a CLI operation
  (`pptx_builder.py diff_pptx`), as the `hand-edit-sync` guide now says; it was
  never bound on the remote server and was marked for removal.
- **`read_workflows` / `list_workflows`.** Role documents are delivered by the
  `start_*` entry tools (and the CLI `start` subcommand); the spec is a guide.
  A client that still calls `read_workflows(["orchestrator"])` should call
  `start_presentation()` instead.
- **`sdpm/references/examples/components.pptx` — the "component vocabulary"
  (`read_examples(["components/all"])`, ~40 KB of text read by every
  composer).** An A/B run on the same material with two bundled styles
  (`prism-dark`, `report`) showed no quality difference without it: the
  composer never used the catalog's shape vocabulary (chevron, brace,
  progress ring …) even when given it — the style HTML decides the design —
  while session text shrank 12–28 % and turns 13–41 %. The three engine facts
  that lived only in the catalog moved into `slide-json-spec`
  (`marginTop: 0` for exact alignment, base orientation of `triangle` /
  `arrow_right` under `rotation`, lines carry no `text`). Same reasoning as
  the `patterns.pptx` removal in 0.9.0.
- **The `read_examples` tool and CLI subcommand.** With the component
  vocabulary gone it only served `styles/<name>`, which no workflow calls —
  styles are reached through `list_styles` / `apply_style`. The CLI gains a
  `list_styles` subcommand (`--all`, `--no-browse`) so the L1 path keeps the
  style listing and browser gallery under the contract name.
- **Bundled styles `border`, `corporate-executive`, `cute-playful`,
  `elegant-dark`, `elegant-light`, `flat-shadow`, `lumina`, `tech-cyber`.** They
  were early swatch-and-type-ramp demos with no composition rules and used
  `--size-*` tokens the lint does not read. No migration path: pick one of the six
  new styles (or copy an old file from git history into `~/.config/sdpm/styles/`
  to keep using it). Decks already built keep their `specs/art-direction.html`.
  Pinned names in `state.json` that no longer exist are ignored; re-pin.
- **"Parallel agents" toggle in the chat Options** — it did not do what it
  said. On the cloud stack it switched to a `single` agent mode that dropped
  `compose_slides` entirely (the orchestrator wrote every slide itself, slowly
  and without the compose board); in local mode it reached nothing at all. It
  also hid the Spec / Vibe selector when off. Composers always run now. The
  `single` and `separated` wire values are gone — the agent accepts `spec`,
  `vibe`, `composer`, `style_creator`; a payload without `mode` defaults to
  `spec` (was `single`).

## [0.9.0] - 2026-09-22

### Added

- **Outline view as a slide storyboard** — the Web UI's outline tab shows
  each slide as a 16:9 card: the claim as headline, the body in full, visual
  and evidence small at the bottom; chapters (`##`) divide the deck. Grid by
  default with a persisted column alternative. Text never drops below the
  11px floor.
- **Edit the outline in the storyboard and send the changes** — every card
  field, chapter heading and the deck name are editable in place; add
  (ghost card), duplicate, delete with undo, reorder by drag (across
  chapters, keyboard too) or ⌥↑/↓, ⌘Z/⇧⌘Z history, a markdown drawer with
  changed lines highlighted. "Send changes" (⌘S) writes `specs/outline.md`
  and posts a user message to the chat carrying the unified diff (with a
  note that new `slide-N` slugs are placeholders, and — toggle, on by
  default — a request to polish the wording), so the agent picks the edit
  up in the same conversation. No agent-side changes: the file is written
  unconditionally and the diff is how the agent learns what happened. New
  API `PUT /decks/{id}/specs/outline` (cloud) and matching local route.
  Web UI now depends on `@dnd-kit/react`, `motion` and
  `react-textarea-autosize`.
- **`sdpm-composer` skill entry point** — a fourth thin dispatcher
  (`skills/sdpm-composer`) for the role a spawned composer sub-agent plays;
  it calls `read_workflows(["composer"])` and stops. Dedicated composer
  agent definitions (Kiro, Claude Code) now point at this skill instead of
  a `personas/composer.md` file reference.
- **`docs/en/migration-role-workflows.md`** — breaking-change table and per-environment
  migration steps for the workflow consolidation below.

### Changed

- **Compose is two passes: layout, then content** — the scaffold pass becomes the
  **layout pass** (`task_instruction: "Layout pass."`): one composer sees every slide and
  decides each slide's template layout, frame elements and named content regions
  (`_comment` elements with x/y/w/h, invisible in output), derived from one grid, written
  in one batched `run_python` call. Content composers realize their slides inside those
  regions. The consistency-review and fixes passes are gone: layout consistency is now
  by construction, and the orchestrator looks at previews and re-dispatches a composer
  per slide that needs a change.
- **`run_python` requires `deck_id`** — the sandbox always runs inside a deck
  workspace. The workspace-less "calculation" mode is gone: on the cloud it accepted
  file writes and discarded them silently (a composer lost a whole scaffold pass this
  way), on the local server it could not write at all. Create the deck with
  `init_presentation` first, then compute. Also new: `check_specs` validates
  deck.json and outline.md before composing (`compose_slides` runs it first).
- **Web UI Spec / Vibe and "Parallel agents" keep their behaviour without personas** —
  the orchestrator workflow defines two tokens, `Interaction mode: dialogue` (the user
  wants to shape the deck in conversation) and `Interaction mode: fast` (build from material);
  the cloud agent passes the token as a one-line system part and the local ACP route
  prepends it to a session's first prompt. `single` (parallel agents off) is the same
  workflow with no composer sub-agents, composing slides itself.
- **Outline sub-items are now `body` / `visual` / `evidence`** — these three keys replace
  `what_to_say` / `what_to_show` / `evidence` / `notes`. This is breaking for existing
  enriched outlines: old-key lines are shown as prose rather than parsed as slide sub-items.
- **Mode behavior consolidated into role documents, served via
  `read_workflows`** — `start_presentation(mode=...)` and `personas/*.md`
  are removed. Each role (orchestrator, composer, style, translate) now has
  exactly one document, `sdpm/references/workflows/<role>.md`, containing
  both the role definition and its procedure; entry points (skills, agent
  definitions, `SKILL.md`, server instructions) only ever name a role for
  `read_workflows` to fetch, never restate its behavior. This removes the
  persona/workflow duplication that v0.5's persona layer had reintroduced.
- **`vibe` and `spec` modes merged into a single `sdpm-create` skill** —
  the dialogue-depth distinction is gone; how much back-and-forth happens
  is driven by the user's own wording, not a mode argument. `skills/sdpm-vibe`
  and `skills/sdpm-spec` are replaced by `skills/sdpm-create`.
  `skills/sdpm-style` and `skills/sdpm-translate` are unchanged in purpose,
  now dispatching to `read_workflows(["style"])` / `read_workflows(["translate"])`.
- **CLI subcommands renamed to match MCP tool (contract) names** — e.g.
  `generate` → `generate_pptx`, `examples` → `read_examples`,
  `workflows` → `read_workflows`, `guides` → `read_guides`,
  `analyze-template` → `analyze_template`, `search-assets` → `search_assets`,
  `list-templates` → `list_templates`, `init` → `init_presentation`,
  `code-block` → `code_to_slide`, `layout` → `arch_diagram`,
  `diff` → `diff_pptx`. Workflow/guide text now reads identically whether
  called as an MCP tool or a CLI subcommand. No aliases for the old names.
  See [Migration: role workflows](docs/en/migration/role-workflows.md) for the full table.
- **`slide-json-spec` moved to `sdpm/references/spec/`** — it is a fact
  document, not a role document; still resolved by `read_workflows` for
  backward compatibility. **`hand-edit-sync` moved to
  `sdpm/references/guides/`** — it is an occasional-need procedure, not a
  role.

### Removed

- **`sdpm/references/examples/patterns.pptx` and the `search-patterns`
  CLI/tool** — an audit of all 18 cataloged patterns found their techniques
  either duplicated in `components/all` or not measurably improving output
  versus letting the model reason from the style HTML and component
  vocabulary directly. No migration path; if a specific technique is
  needed again, express it directly in slide JSON per
  `read_workflows(["slide-json-spec"])`.

> **Migrating from v0.5?** See [Migration: role workflows](docs/en/migration/role-workflows.md)
> for the full breaking-change list and upgrade steps per environment.

## [0.8.2] - 2026-09-21

### Fixed

- **WebP previews and deck thumbnails were not generated after v0.8.1.**
  `schedule_webp_background` relied on an asyncio event loop; tools now run on
  worker threads, so the task silently never started and `generate_pptx`
  produced no slide previews and no thumbnail. It runs on a daemon thread now.
- **`get_preview` right after `run_python` could see a missing or stale image.**
  v0.8.1 moved preview generation into a background task; `get_preview` now
  waits for that task (per deck, up to 90s), and the task renders the
  measured slugs' WebP before the live-preview JSON.
- **Code Interpreter session start could stall for minutes on AgentCore V2.**
  Every AWS client now uses a 5s connect timeout. Prompt APIs (S3, DynamoDB,
  SSM, session start/stop, embeddings) get read 30s / 3 attempts; the user-code
  `invoke_code_interpreter` gets read 600s and a single attempt so a stall can
  never execute the code twice.

## [0.8.1] - 2026-09-20

### Fixed

- **Remote MCP server no longer stalls or dies during long tool calls.**
  FastMCP ran synchronous tools on the event loop, so a minute in
  LibreOffice blocked AgentCore's `/ping` and the session was terminated
  mid-run. Every remote tool now runs in a worker thread (`offloaded_tool`);
  the WebP background task does too.
- **AgentCore Runtime platform V2: first S3 call after restore no longer
  hangs.** boto3 clients built at import carried connection state into the
  V2 snapshot; the first call on a restored microVM could block for minutes
  (observed: `list_templates` unanswered after 9 min). Clients are now built
  on first use, with bounded botocore timeouts (connect 5s / read 30s /
  3 attempts / TCP keepalive).
- **AgentCore Runtime platform V2: LibreOffice's first run per microVM
  (~60s) is warmed in the background.** The restored root filesystem is
  lazily fetched, so the first `soffice` run paid ~60s of first-touch disk
  reads (3s thereafter). The server now converts a blank template in the
  background when an MCP session starts, before the composer reaches its
  first `run_python`. Measured: layout-pass `run_python` 85s → 14s.

### Changed

- **`run_python` returns as soon as measure is done.** The live-preview
  JSON (compose) and the measured slugs' WebP finish in a background thread;
  `previewHint` now says the images are being generated. Previews render
  only the measured pages, the LibreOffice SVG is parsed once, and per-slug
  compose runs in a thread pool. Phase timings (`prepare_s3`, `build`,
  `measure`, `artifact_s3`, background compose) are logged at INFO.

## [0.8.0] - 2026-09-20

### Added

- **Scaffold pass in the compose workflow** — before the parallel content
  composers fan out, the orchestrator now dispatches one composer with
  `task_instruction: "Scaffold pass."` (a new composer mode alongside
  `"Consistency review."`). It batch-writes the style- and role-derived
  elements every slide shares — decoration from the art direction (accent
  bars, footer, title band) and role elements with per-slide parameters
  (titles/subtitles drafted from the outline, section labels) — into every
  `slides/*.json` via a single programmatic `run_python` for-loop (no
  individual slide edits in this mode). Elements that require imagining a
  slide's content stay with the content composers. Page numbers are
  explicitly forbidden as elements — they come from the template's native
  slide-number placeholder. Content composers then read the existing JSON
  and build on the frame instead of rewriting whole files. Cross-slide
  decoration consistency moves from post-hoc review fixes to
  by-construction, and near-identical JSON is no longer re-emitted per
  slide (token savings). Persona-only change (`personas/composer.md`,
  `vibe.md`, `spec.md`).
- **Per-user usage measurement** (#326) — Bedrock usage logs (`bedrock_usage`)
  now carry `user_id` / `session_id` / `deck_id` (composer invocations
  included), and new structured events count slides per user:
  `slides_composed` (per compose_slides call) and `slides_built` (per
  successful PPTX build). A new opt-in flag `features.enableTransactionSearch`
  (or `deploy.sh --enable-transaction-search`) enables CloudWatch Transaction
  Search for span-level per-user token queries and the GenAI Observability
  dashboard. See [Measuring Usage](docs/en/usage-measurement.md).
- **`sendToBack` element key — z-order control over placeholders** — elements
  normally render in front of template placeholders (the builder fills
  placeholders first), so a full-bleed decorative image always covered the
  title with no recourse. `"sendToBack": true` moves an element behind the
  placeholders; multiple marked elements keep their relative order. The
  PPTX importer now emits it automatically for shapes that preceded the
  first used placeholder in the source slide, so imported decks keep their
  original stacking. (#316)
- **`pptx_builder.py preview -o/--output-dir`** — the CLI preview can now
  write PNGs to a chosen directory (e.g. `{deck_dir}/preview`) instead of
  always using a temporary `_work/` folder; `--no-grid` already existed.
  `sdpm.api.preview` gains the matching `output_dir` parameter. (#316)
- **`repr` and `__name__` in the `run_python` sandbox** — agent code using
  `repr()` or the `__main__` idiom no longer needs rewriting. (#316)
- **`translate` mode with a `/sdpm-translate` entry point** — deck translation
  is now a first-class mode: `start_presentation(mode="translate")` serves
  `personas/translate.md`, and a fourth thin skill entry point
  (`skills/sdpm-translate`) exposes it as a slash command in every client
  that maps skills, alongside vibe/spec/style. The persona drives the
  existing `translate-pptx` workflow (extract → dictionary → apply → build)
  and makes the agent itself fill the translation dictionary.

- **`make install-kiro` generates a dedicated composer agent again** —
  `<KIRO_HOME>/agents/sdpm-composer.json` gives parallel compose workers the
  sdpm MCP server only, with pre-approved tools and a generous startup
  timeout. Without it, workers fall back to a general-purpose agent that
  cold-starts every MCP server in the profile per worker; on MCP-heavy
  profiles this made some parallel composers miss the sdpm server
  nondeterministically (observed with 30+ registered servers). The generated
  config is a thin pointer — its prompt is a `file://` reference into
  `personas/composer.md`, never inline behavior — and it is lifecycle-managed
  by the same ownership audit as the rest of the wiring (own/stale are
  regenerated, foreign/unknown are never touched; power mode still removes
  it). v0.5.3 dropped generation because the old installer could not manage
  the file safely across checkouts; the ownership audit removed that reason.

- **Mode entry points are back, as thin dispatchers** — `skills/sdpm-vibe`,
  `skills/sdpm-spec` and `skills/sdpm-style` let users pick a mode explicitly
  (`/sdpm-vibe` and friends in clients that expose skills as slash commands).
  v0.5.0 removed `skills/` because each file had grown a full copy of the mode
  behavior that then drifted; these are ~20 lines each and contain no behavior
  text. They call `start_presentation(mode=...)` and stop, so `personas/*.md`
  remains the only definition. A test fails if any substantial persona line
  reappears in an entry point.
- **The repository root is an Agent Plugins 1.0.0 package** — `plugin.json` and
  `mcp.json` make it loadable by Kiro (as a Power), Cursor, GitHub Copilot and
  VS Code without a client-specific installer. `mcp.json` points `uv` at
  `${PLUGIN_ROOT}/servers/local` and puts the virtualenv under
  `${PLUGIN_DATA}`, because clients copy the plugin into an install cache that
  may be read-only and is replaced on update.
- **Codex support** — `.codex-plugin/plugin.json`, a bundled MCP server
  definition in `.mcp.json`, and a repo marketplace at
  `.agents/plugins/marketplace.json`, so `codex plugin marketplace add ./` is
  enough to install the checkout locally. Codex was previously limited to the
  Layer 1 CLI path.
- **Claude Code exposes the same entry points** — `.claude-plugin/plugin.json`
  gained `skills` (bumped to 0.3.0). Its `agents` and `mcpServers` blocks are
  unchanged.
- `clients/kiro/install.py` gained `--mode {auto,legacy,power}`, `--kiro-home`
  and `--replace-existing`.
- **GPT-6 Astra** (`global.openai.gpt-6-astra`) is selectable for chat and
  create. Throughput is roughly a third of GPT-5.6 Terra (~25 vs ~90 output
  tokens/s measured in `ap-northeast-1`), so expect longer waits on
  compose-heavy runs.
- **Kimi K3** (`global.moonshotai.kimi-k3`) is selectable for chat and create.
  Its Converse constraints are identical to the GPT models' — it rejects
  `temperature`, `topP` and Bedrock's `cachePoint`, while its own implicit
  prompt caching is on by default — so it reuses the same invocation profile
  and needed no new agent code. Throughput is competitive with GPT-5.6 Terra
  (~80–175 output tokens/s measured in `ap-northeast-1`). Note it always emits
  reasoning content, and those tokens count against the output budget: a
  one-word answer costs ~50 output tokens where Claude spends ~5, so short
  interactions are disproportionately expensive.

### Changed

- **MCP servers connect concurrently instead of one after another** — Strands
  connects them serially: `ToolRegistry.process_tools()` iterates the tools list
  and blocks on `await provider.load_tools()` for each ToolProvider in turn. With
  three servers — the Presentation Maker one on AgentCore plus two AWS servers
  pinned to `us-east-1` — that put their handshakes on the critical path back to
  back, and a profile attributed roughly 2.6s to the two AWS ones alone. They are
  now connected up front in a thread pool; `load_tools()` caches its result, so
  Strands' own call is a cache hit. Measured on the dev stack: agent setup went
  from 7.72s to **5.14s**. As a side effect the `required` flag in `MCP_DEFS` now
  does what it always claimed — it was only guarding client construction, which is
  lazy and cannot fail, so an unreachable optional server used to surface as a hard
  failure inside Strands (`MCPClient` defaults to `continue_on_error=False`).
  An optional server that cannot be reached is now dropped with a status entry.
- **`diff_pptx` is no longer offered on the cloud path** — `servers/remote` does not
  bind it, so listing it in the agent's tool allowlist produced a "not found on MCP
  server" warning on every request. The hand-edit sync workflow stays a local/CLI
  capability and the workflow document says so; the tool is slated for removal.

- **OpenAI GPT models are served through the Converse API** instead of
  `bedrock-mantle`. They are now registered under their global inference
  profile ids (`global.openai.gpt-5.6-terra`, `global.openai.gpt-6-astra`) and
  go through the same `BedrockModel` path as every other model. This removes
  `agent/mantle_client.py`, the `MANTLE_MODELS` / `MANTLE_RESPONSES_MODELS`
  tables and their region-resolution helper, the OpenAI SDK dependency
  (`strands-agents[openai]`), and the `bedrock-mantle:CreateInference` /
  `bedrock-mantle:CallWithBearerToken` IAM grants on the agent role.
  Prompt caching still applies: these models do not accept Bedrock's
  `cachePoint` block, but their own implicit prompt caching is on by default.

### Removed

- **GPT-5.5 and GPT-5.4** — not available as Bedrock foundation models, so they
  cannot be reached over the Converse API. They were only ever callable through
  the removed `bedrock-mantle` path.
- **Nova 2 Lite** — it was registered as `us.amazon.nova-2-lite-v1:0`, a
  US-only cross-region inference profile that does not exist in the deployment
  region, so selecting it always failed with `ValidationException: The provided
  model identifier is invalid`.

### Fixed

- **The Claude Code plugin manifest tracks the engine version again** —
  `.claude-plugin/plugin.json` sat at `0.3.0` while the engine reached `0.7.1`.
  `plugin.json` and `.codex-plugin/plugin.json` each had a test asserting they
  follow `sdpm.__version__`; this manifest had none, so the drift went unnoticed
  across several releases. It now carries the same guard.


- **The knowledge base id is resolved per request instead of at import** — the
  remote MCP server read `KB_SSM_PARAM` from SSM at module import and built its
  `KBSync` from the result. SSM exists so that value can change without a
  redeploy, so caching it at startup pinned the runtime to whatever the id was
  when the process began. It is now resolved on first use and refreshed every
  300s. This also matters on AgentCore Runtime `platformVersion` V2, which
  snapshots the process after initialization and shares that memory state with
  every restored instance: a value read at import is frozen for the life of the
  snapshot, where V1's periodic container recycling used to re-read it. Tool
  registration for `search_slides` now depends on configuration rather than on a
  successful read, so a transient SSM failure no longer removes the tool for the
  life of the process.
- **MCP requests no longer start a new microVM on every agent turn** — the agent
  connected to the Presentation Maker MCP server on AgentCore Runtime without
  sending `Mcp-Session-Id`. AgentCore routes MCP requests to a microVM by that
  header and mints a fresh session id for any request arriving without one, so
  each agent turn — plus each composer slide group, which builds its own client —
  paid a new-session start on a 630 MiB image. The caller's session id is now
  forwarded, and composer groups use `{session_id}-g{n}` so they keep the
  per-group isolation they were written for while still reusing their own microVM
  across composes. Measured in `ap-northeast-1`: 0.18-0.20s with a consistent id,
  0.59s without one when warm capacity happened to be available, and 17.6-19.7s
  without one when it was not. Replaying an id after the 900s idle timeout returns
  HTTP 200 and re-establishes the session, so no re-initialize path is needed
  (verified for the stateless MCP server this project runs).
- **Importing an attachment from a URL works again** — `fetch_url` sends
  `Connection: close`, which makes `http.client` set `response.will_close`, and
  `getresponse()` then hands the connection to the response by calling
  `HTTPConnection.close()` — setting `conn.sock` to `None` before a single byte of
  the body is read. The body loop re-armed its idle read timeout on that socket
  every iteration, so every URL fetch died with `AttributeError: 'NoneType'
  object has no attribute 'settimeout'` and the agent reported the failure as a
  sandbox networking problem. The loop now re-arms the timeout on a socket
  reference captured before `getresponse()`, and stops once the body is closed
  (the fd is really gone by then). The idle read timeout is preserved rather than
  dropped: it is still bounded by both `IDLE_READ_TIMEOUT_S` and the remaining
  total budget on every read.
- **Tool results carrying images work on GPT models** — OpenAI GPT models on
  Bedrock Converse reject an `image` block nested inside a `toolResult`
  (`ValidationException: This model doesn't support the image field for user
  messages`), which broke slide-preview review in compose and `web_fetch` on
  image URLs. A `BeforeModelCallEvent` hook (`agent/message_hooks.py`) now
  moves such images up to sit beside the `toolResult` in the same user message
  — a shape both GPT and Claude accept, so it is applied to every model rather
  than gated per model. The image still reaches the model, so vision is
  preserved. It runs before every model call (not on message-added), so it also
  normalizes pre-seeded composer history and restored sessions.
- **GPT models no longer send `temperature`** — both GPT-6 Astra and GPT-5.6
  Terra reject the field on Converse (`This model doesn't support the
  temperature field`). The removed `bedrock-mantle` path had accepted it, so
  the profile carried `temperature=0.7` until the migration.

- **Bedrock invocation-logging custom resource is now idempotent** — it
  previously overwrote an existing account-level logging configuration on
  deploy; it now checks first and skips if logging is already configured to a
  different destination (matching the documented "skipped if already
  configured" behavior). (#326)
- **The deck-translation workflow is reachable again** — `translate-pptx`
  existed as a workflow document but nothing routed to it: the MCP server
  instructions menu stopped at D and no persona mentioned it, so an agent
  asked to translate a deck could only find it by spontaneously calling
  `list_workflows`. It is now Workflow E in the server instructions
  (pointing at the new translate mode), with routing lines in the vibe and
  single personas. The translate scripts also
  moved from the repo-root `scripts/` (deploy helpers, not shipped with the
  skill) to `sdpm/scripts/` next to `pptx_builder.py`, so the workflow's
  `scripts/translate_extract.py` commands resolve relative to the skill root
  like every other workflow — and Layer 1 skill installs actually get them.

- **`make install-kiro` no longer hijacks another checkout's Kiro setup** —
  the MCP registration was re-registered with `--force` whenever the existing
  `sdpm` entry pointed elsewhere, and the composer-agent cleanup deliberately
  deleted configs generated for any checkout. Running the installer from a
  second clone therefore repointed a working install. Every artifact the
  installer can write (MCP registration, skill symlinks, legacy composer agent)
  is now classified as own / stale / foreign / unknown against the current
  checkout; only own, stale and absent are written, foreign requires
  `--replace-existing`, and unknown is never touched. Conflicts exit non-zero
  with a report instead of succeeding quietly.
  Behavior change: a leftover pointing at a checkout that still exists is now
  left alone. One pointing at a *moved* checkout is still repaired, which was
  the staleness that cleanup existed for.
- **`clients/kiro/install.py` honours `KIRO_HOME`** — it hardcoded `~/.kiro`,
  so installs into a non-default Kiro profile silently wrote to the wrong one.
  `KIRO_HOME` is now also exported to the `kiro-cli` child process, since
  `mcp add --scope global` resolves "global" itself. Powers are global-scope
  only, so a separate profile is the only way to keep a Kiro CLI install and a
  Power install from colliding.

- **Importer: white text baked onto light cards (white-on-white)** — the
  converter adopted the shape style's `fontRef` color even when the shape's
  own `lstStyle` carried an explicit text color, which outranks `fontRef`
  in OOXML. Decks whose light-fill cards define dark text via `lstStyle`
  came back with `fontColor: #FFFFFF`. (#316)
- **Importer/builder: arrowheads lost their size** — `tailEnd`/`headEnd`
  `w`/`len` attributes are now round-tripped (`arrowEndWidth`,
  `arrowEndLength`, `arrowStartWidth`, `arrowStartLength`), so a large
  arrowhead no longer comes back as the small default.
- **Importer/builder: gradient direction distorted on non-square shapes** —
  the `scaled` attribute of linear gradients was dropped on import and
  forced to `1` on build. A `scaled="0"` gradient (true geometric angle) on
  a wide bar now renders at its original angle.
- **Importer/builder: partially-rounded rectangles on pictures** — image
  masks were limited to a 9-name allowlist and dropped their adjustment
  values. Any OOXML preset now passes through (`round1Rect`,
  `round2SameRect`, …) with its `avLst` preserved, so e.g. a picture panel
  with one rounded corner survives the round trip.
- **measure: white-on-white false positives over gradient shapes** — the
  contrast judge only recognized gradients written as `style="fill:url(…)"`;
  LibreOffice sometimes emits `fill="url(…)"` as an attribute, making the
  background "unknown" and falling back to the white slide background. Both
  forms are now treated as unknowable background (contrast check skipped).
  (#316)
- **lint: `shape-unknown-name` noise on imported decks** — camelCase raw
  OOXML presets (which the builder renders verbatim) are no longer flagged;
  pure-lowercase typos still are. (#316)

## [0.7.1] - 2026-08-05

### Fixed

- **Nested styled-text notation no longer leaks raw tags onto slides** —
  agents sometimes emit `{{bold:{{#FF0000:X}}}}` instead of the canonical
  `{{bold,#FF0000:X}}`; the parser could not see through nesting and rendered
  the inner tag as literal text. A flatten pre-pass now normalizes nesting
  (any depth, partial nesting included) to the comma form, with inner
  attributes taking priority. Non-nested input is untouched. (#123)
- **Builtin template download works from the Web UI** — downloading blank-dark /
  blank-light did nothing: the download used a `fetch()`+blob path that requires
  CORS, and the builtin resource bucket has no CORS configuration (user templates
  live in a different bucket that has one). Downloads now use the same direct-link
  navigation as deck PPTX downloads (no CORS involved), the presigned URL carries
  `Content-Disposition: attachment`, and failures show an error toast instead of
  silently doing nothing. (#281)
- **`grid` tool returns actionable errors and supports `%` / `repeat()`** —
  unsupported CSS track syntax (`auto`, `minmax()`, previously also `%` and
  `repeat()`) crashed with an uncaught `ValueError` instead of an error message
  the agent can react to. `%` and `repeat(n, X)` are now supported, unsupported
  syntax returns `{"error": ...}` naming the offending token, and the supported
  subset is documented in the tool docstring and grid guide. (#282)
- **Live preview: icons relying on even-odd fill no longer render as solid
  boxes** — LibreOffice's SVG export declares `fill-rule="evenodd"` only on the
  root `<svg>`, which the per-component fragment split dropped, so multi-subpath
  line-art icons (many AWS resource icons) lost their cutouts and appeared as
  filled rectangles in the live preview (final PNGs were unaffected). Root
  inheritable attributes are now propagated onto each fragment. (#288)

- **Architecture diagram box auto-height now works on non-16:9 templates and
  with CJK text** — the engine used a fixed 16:9 pt-to-px ratio for text
  measurement, causing boxes to undersize on 4:3 and other aspect ratios, and
  did not account for fullwidth (CJK) character width. `analyze_template` now
  reports `ptPerPx` in `slide_size`, the agent records it in `deck.json`
  `slideSize`, and `arch_diagram` accepts a `pt_per_px` parameter for accurate
  calibration. (#285)
- **Remote MCP: `analyze_template` now includes `slide_size` in cached
  results** — the cached template analysis omitted the `slide_size` field, so
  subsequent calls returned an incomplete response and the agent could not
  populate `deck.json` `slideSize`. (#285)

- **Custom templates with non-16:9 slide sizes (4:3 etc.) now lay out correctly** —
  the engine's px coordinate system followed the template width but assumed a
  fixed height of 1080, so 4:3 decks left the bottom quarter of every slide
  empty, reported false out-of-bounds warnings, mismatched placeholder
  coordinates, mis-measured text overflow, and rendered cropped previews in the
  Web UI. The canvas is now derived from the template's real dimensions
  (1920 px wide, height following the aspect ratio — 4:3 becomes 1920×1440),
  and `analyze_template` / `deck.json` carry the canvas size so slide
  composition uses the full slide. Behaviour for 16:9 templates is unchanged.
  Known limitation: architecture diagram boxes with an omitted `box.height`
  can still under-estimate text height on non-16:9 templates — specify
  `box.height` explicitly. (#208)
- **Live slide preview: the first few slides now animate** — animation was
  suppressed for 3 seconds after the slides tab appeared, and because a new
  deck switches to that tab as soon as slides arrive, the first slides were
  always shown instantly. Suppression is now based on whether the slides
  already existed when the view mounted, instead of a timer.
- **Live slide preview: the PNG fallback now actually appears** — the error
  state was reset on every 1-second poll, so the fallback was unmounted before
  it could be seen; a failure to find the render container also marked the
  slide as permanently processed, leaving an empty black box. Slides with
  nothing to draw now fall back to the rendered PNG, and the fallback image
  retries expired signed URLs.

- **AWS: uploaded custom templates now apply to PPTX generation** — the remote
  server's template resolution only searched builtin templates, so a deck
  referencing an uploaded user template silently fell back to
  `blank-dark.pptx`. Generation now resolves user templates first (same order
  as `analyze_template`), and an unresolvable template name raises an explicit
  error listing available templates instead of silently using the wrong
  design. (#206)

## [0.7.0] - 2026-08-03

### Added

- **Web UI: live design studio** — full visual redesign. Light/Dark/System
  themes (default dark), 90–125% text scaling, studio color tokens (5 agent
  work colors, ink for deliverables, red reserved for errors), and a
  two-voice typography system (Bricolage Grotesque for UI chrome, Fraunces
  for document surfaces).
- **Web UI: artifact-first review surfaces** — chat tool activity as a
  compact agent work ledger; brief as a reviewable contract document with
  approval state; outline as single-column narrative slides (number rail,
  slim skeleton cards, enriched slide faces with an evidence/visual/notes
  spec sheet); art direction as per-slide style cards sharing the same rail
  grammar, with template and style sections on one alignment axis.
- Outline workflow now asks for `##` section headings when a deck has
  distinct parts, so review surfaces can render the story arc as chapters.

### Changed

- Style cover extraction is unified client-side: both `/styles` APIs
  (cloud and local) now serve raw style HTML (`html` field replaces
  `coverHtml`), and the style gallery opens previews with zero additional
  round-trips.
- Style previews and thumbnails keep the style author's own canvas
  background instead of forcing transparency.

### Fixed

- Style thumbnails rendered the first slide at 70% (standalone-viewing
  `body zoom` was not reset in the cloud cover path), leaving gutters
  around the cover; slides now fill thumbnails edge-to-edge.
- Unpainted regions of style slides (rounded corners, frame decorations)
  showed as opaque white inside the dark UI.
- One deck slide always fits the viewport in the full-size carousel view.
- Prose art direction (`art-direction.md`, no style selected) rendered as
  raw markdown inside an iframe; it is now typeset as a document.

## [0.6.0] - 2026-08-02

### Breaking

- **Stateless attachment pipeline** — `upload_file`, `read_uploaded_file`, and
  public MCP `pptx_to_json` tools are removed. Use `read_attachment(source)`
  and `import_attachment(source, deck_id)` instead. The new tools are stateless
  (no session storage, no uploadId) and accept local paths, S3 keys, or URLs
  directly.
- **`measure_slides` standalone tool removed** — measurement is now triggered
  exclusively via `run_python(measure_slides=[...])`.
- **`list_asset_sources` tool removed** — call `search_assets(query="")` for
  the same discovery listing (sources with counts).
- **`run_python` / `run_style_python` `save` parameter removed** — writes
  always persist; the deprecated flag is no longer accepted.
- **`run_python` `files` parameter removed** — use `read_attachment` to access
  uploaded file content, then reference by path in code.
- **Session restart required** — after `git pull`, restart all Local Web UI /
  ACP sessions. The next spawn will pick up the updated agent definitions
  (`agents-sync.ts` re-derives from `acp-agents/`). `make install-kiro` is
  only needed for global MCP config cleanup, not for allowlist updates.

### Changed

- `search_assets` now supports discovery mode: calling with an empty query
  (`query=""`) returns all asset sources with counts, replacing the removed
  `list_asset_sources` tool.
- `diff_pptx` now accepts committed import bundle directories as input,
  enabling the hand-edit sync workflow without the public `pptx_to_json` tool.
- Cloud file attachments use `POST /attachments/presign` + direct S3 PUT;
  Local Web UI uses `POST /api/attachments`. The `[Attached:...]` marker
  format is now `[Attached:{"v":1,"name":"...","source":"..."}]`.

### Fixed

- Cloud and local ACP deck agents now expose `arch_diagram`, as required by the
  composition workflow, so architecture, system, and flow diagrams use automatic
  routing and crossing minimization instead of silently falling back to manual
  placement.
- Attachment presigned PUTs now use Signature Version 4 — S3 rejects the
  conditional write (`If-None-Match`) with legacy SigV2 URLs, which broke all
  browser uploads in some regions (e.g. ap-northeast-1).
- The Web UI no longer sends a message when an attachment upload fails: input
  and attachments are kept for retry and the actual error (e.g. quota
  exceeded) is shown instead of a generic failure.
- Per-user raw attachment caps recalibrated for internal/team deployments
  (1000 objects / 50GB, overridable via `ATTACHMENT_MAX_OBJECTS` /
  `ATTACHMENT_MAX_BYTES`), and S3 lifecycle rules are prefix-only so
  attachment objects from pre-0.6 releases (which carry no `sdpm-class` tag)
  also expire. Deployments upgrading from the old upload pipeline should
  purge leftover `uploads/` objects — they otherwise count toward the quota.
- `servers/remote/constraints.txt` regenerated via `make lock`;
  `cachetools` / `protobuf` are pinned by `aws-opentelemetry-distro` and are
  now excluded from Dependabot bumps until the distro itself is upgraded.

## [0.5.3] - 2026-08-01

### Changed

- **Kiro CLI: composer sub-agents are now self-spawned** — `make install-kiro`
  no longer generates `~/.kiro/agents/sdpm-composer.json`; the orchestrating
  agent spawns composer workers itself and pulls the composer behavior through
  `start_presentation(mode="composer")`. Upgrading from v0.5.2 or earlier,
  re-run `make install-kiro` once: it removes the legacy generated agent file
  (only if unmodified; a customized file is left in place with a warning).
- `start_presentation` now accepts `mode="single"` (one agent handles dialogue
  and composition end-to-end), making every persona reachable through the port.

## [0.5.2] - 2026-08-01

### Changed

- **`run_python` persistence semantics unified**: file writes now always
  persist — the `save` flag is deprecated and ignored (silent data loss when
  omitting `save=True` on Cloud is no longer possible). The deck's PPTX
  artifact refreshes automatically whenever the deck changes;
  `measure_slides` remains the trigger for the expensive verification pass
  (render, text overflow measurement, previews). Cloud sandbox write-back is
  now diff-based (changed/new files only), preventing a stale sandbox copy
  from overwriting newer S3 writes

### Fixed

- Cloud: superseded PPTX artifacts are now deleted after each refresh — the
  automatic artifact refresh no longer accumulates orphaned objects in S3
  (`update_deck` returns previous values via `UPDATED_OLD`)

## [0.5.1] - 2026-07-31

### Added

- `make doctor` — diagnoses local setup (uv / LibreOffice / poppler, checkout
  path anchors) with a moved-checkout hint
- `make smoke` — boots the local MCP server over real stdio and verifies
  template/persona resolution (also runs in CI)
- GitHub Releases are now created automatically on tag push (notes extracted
  from this changelog)

### Fixed

- **Cloud agent output-token limit**: model profiles now set an explicit
  `max_tokens` (Claude 32768, others 8192) — Bedrock's small default truncated
  long single-call outputs (e.g. writing `specs/brief.md` from a long article)
  and killed the turn with a generic error. `MaxTokensReachedException` is also
  classified now (`max_output`) so the Web UI shows an actionable message
  instead of "something went wrong".

### Changed

- **L4 agent personas unified**: the cloud agent (Strands) now fetches mode
  behavior from `personas/*.md` through the same `start_presentation(mode=...)`
  port as every other client, instead of carrying its own copies in
  `agent/prompts/role/`. Duplicated role/workflow prompt files were removed;
  only transport-specific wiring (attachment wire format, `compose_slides`
  report format) remains in `agent/prompts/`. Prompt changes now touch only
  `personas/` for all layers.
- **Internal API move**: `sdpm.engine.diff.diff_report` / `load_slides_json_or_pptx`
  moved to `sdpm.api` (dependency-rule fix; `engine.diff` now exposes the pure
  `diff_slides(base, edit)`). These were internal APIs — update imports if you
  consumed them directly.

## [0.5.0] - 2026-07-31

Breaking architecture cleanup. No changes to the slide JSON schema — existing
decks and cloud data keep working. See the
[migration guide](docs/en/migration/v0.5.md) for upgrade steps.

### Changed (breaking)

- **Directory layout**: `skill/` → `sdpm/`, `mcp-local/` → `servers/local/`,
  `mcp-server/` → `servers/remote/`, `agents/` → `clients/claude-code/agents/`
- **Engine split**: the `sdpm` package is now organised as two peer subpackages —
  `sdpm.engine` (json ↔ pptx) and `sdpm.knowledge` (references / assets)
- **Skill files removed**: mode behavior now lives in `personas/*.md` and is
  served to any MCP client via the new `start_presentation(mode=...)` tool.
  Claude Code plugin no longer installs skills; Kiro installer no longer
  symlinks skill directories
- **Single tool contract**: every MCP tool is defined once in `sdpm.tools`;
  both servers bind the same functions (local: 24 tools, remote: 22 tools)
- **Docs**: English docs are canonical; Japanese docs reduced to README and
  getting-started

### Added

- `start_presentation(mode=...)` MCP tool — serves vibe / spec / style /
  composer / single personas to any MCP client
- `SDPM_SKILL_ROOT` environment override for path anchors (used by the remote
  Docker image, gateway integrations)
- Migration guide: `docs/en/migration-v0.5.md`

### Fixed

- Pinned `mcp>=1.28.1,<2` across local server, remote server, and agent —
  mcp 2.0.0 removed `mcp.server.fastmcp` and crashed fresh container builds

## [0.4.0] - 2026-07-30

- Kiro CLI support: installer, composer agent, skill dispatch (#207)
- PPTX import: bring existing decks into the agent + edit flow, hand-edit sync
  via `diff_pptx` (#149, #215, #220)
- Template notes (built-in and local), template picker in Art Direction pane
  (#203, #204)
- User-local styles, assets, config, and template directories with
  cross-platform paths (#96, #99)
- Per-user model switching via Settings (#100)

## [0.3.x] - 2026-05-12 .. 2026-06-02

- 0.3.0: composer web fetch, image aspect-ratio fit, SVG color fixes (#139, #146)
- 0.3.1–0.3.8: stability fixes (template upload in local mode, template
  analysis via `uv run`), workshop content, one-click deploy buttons
  (#167, #168, #170, #171)

## [0.2.x] - 2026-05-01 .. 2026-05-11

- 0.2.0: agent separation, parallel slide generation, model config refactor (#71)
- 0.2.1: fontSize token discipline check, Python 3.14 compatibility fixes
  (#133, #136)

## [0.1.0] - 2026-05-01

- Initial release: spec-driven slide generation (Engine json ↔ pptx, CLI,
  local/remote MCP servers, Strands Agent, React Web UI, CDK stacks)

[Unreleased]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.21.1...HEAD
[0.21.1]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.21.0...v0.21.1
[0.21.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.20.0...v0.21.0
[0.20.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.19.0...v0.20.0
[0.19.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.18.0...v0.19.0
[0.18.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.17.0...v0.18.0
[0.17.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.10.4...v0.11.0
[0.10.4]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.10.3...v0.10.4
[0.10.3]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.10.2...v0.10.3
[0.10.2]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.10.1...v0.10.2
[0.10.1]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.8.2...v0.9.0
[0.8.2]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.8.1...v0.8.2
[0.8.1]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.7.1...v0.8.0
[0.7.1]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.5.3...v0.6.0
[0.5.3]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.3.8...v0.4.0
[0.3.x]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.2.1...v0.3.8
[0.2.x]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/compare/v0.1.0...v0.2.1
[0.1.0]: https://github.com/aws-samples/sample-spec-driven-presentation-maker/releases/tag/v0.1.0
