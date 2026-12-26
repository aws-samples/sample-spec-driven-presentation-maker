[English](getting-started.md) | [日本語](../ja/getting-started.md)

# Getting Started

There are three ways to use SDPM:

- from **your own AI agent** (Claude Code, Kiro CLI, Cursor, VS Code, Codex, Claude Desktop) through MCP
- in **your browser**, with the Web UI running on your computer
- on **a team server on AWS**

This guide covers the first two. Both run on your computer and need no AWS account. For the
AWS server, see the [Deploy guide](deploy-cloudshell.md). To work on the code itself, see the
[Developer guide](developer-guide.md).

## Install

One command installs the latest SDPM release into `~/.sdpm`. It sets up a git checkout, the
MCP server environment, the icon catalogs and the `sdpm` launcher. The same checkout serves
your AI agent and, if you want it, the browser Web UI. There is one thing to update and one
thing to remove.

```bash
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/aws-samples/sample-spec-driven-presentation-maker/main/scripts/install/dist/install.sh | bash
```

```powershell
# Windows (PowerShell 5.1 or 7; verified in CI only)
irm https://raw.githubusercontent.com/aws-samples/sample-spec-driven-presentation-maker/main/scripts/install/dist/install.ps1 | iex
```

What happens:

1. The installer checks for `git` and `uv` and offers to install what is missing. It also
   offers LibreOffice and poppler, which slide previews need. Previews are optional: a deck
   builds without them.
2. **What to install** is a checklist with two rows: the MCP server (always on) and the
   browser Web UI (ticked by default; press space to untick). With the Web UI, the installer
   also installs Node.js 20+ and Kiro CLI (the Web UI's agent backend) and builds the UI.
   Without it, nothing needs Node.js.
3. The checkout is cloned to `~/.sdpm/checkout` and set to the latest release (the newest
   `vX.Y.Z` tag; `--channel main` takes the tip of `main` instead). The server environment
   is synced and the AWS, Material and Lucide icon catalogs are downloaded.
4. **Connect SDPM to your MCP clients** is a checklist of the clients found on the machine,
   all ticked. Untick what you do not want (space) and confirm (enter). A result table
   follows: ✓ registered, – skipped (with the `sdpm register <client>` command to do it
   later), ✗ failed. Nothing is written for an unticked client.

Running the installer again repairs an existing installation. It never creates a second one.
It keeps that installation's profile, Kiro agent name and channel (unless you pass `--full`,
`--mcp-only`, `--agent-name` or `--channel`), updates it as `sdpm update` does, and instead
of the client checklist it registers SDPM again with the clients that already have it;
`--register` also adds the detected clients that do not.

Each install and update downloads one small manifest from the release that matches your OS
and the kind of run; GitHub counts these downloads, and nothing else is sent.

### Installer options

| Option | Effect |
|---|---|
| `--full` / `--mcp-only` | Skip the profile question |
| `--register` / `--no-register` | Register with every detected client / only print the configuration |
| `--agent-name NAME` | Name of the Kiro CLI agent (default `sdpm`; remembered for `sdpm register` / status) |
| `--channel release\|main` | Follow the latest release (default) or every change merged to `main`; remembered for `sdpm update` |
| `--non-interactive` | Accept all prompts (profile defaults to full). Without a terminal the installer behaves this way by itself |
| `--skip-libreoffice`, `--skip-shortcut` | Leave those out |
| `--deps-only` | Install `git`, `uv`, LibreOffice and poppler only (for a developer checkout) |

Environment equivalents: `SDPM_PROFILE=full|mcp`, `SDPM_REGISTER=yes|no`,
`SDPM_CHANNEL=release|main`, `SDPM_AGENT_NAME`, `SDPM_NON_INTERACTIVE=1`, `SDPM_HOME`
(install root, default `~/.sdpm`),
`SDPM_LAUNCHER_DIR` (default `~/.local/bin`; `%USERPROFILE%\bin` on Windows).
`bash -s -- --mcp-only` passes options through `curl … | bash`.

### Non-interactive install (scripts and AI agents)

Many people hand this repository's URL to a coding agent and ask it to install SDPM. The
form without questions is:

```bash
curl -fsSL https://raw.githubusercontent.com/aws-samples/sample-spec-driven-presentation-maker/main/scripts/install/dist/install.sh | bash -s -- --mcp-only --non-interactive --register
```

- `--mcp-only` skips the browser Web UI. Drop it, or use `--full`, to include the Web UI
  (needs Node.js 20+).
- `--register` connects every MCP client found on the machine without asking.
  `--no-register` prints the configuration instead.
- Nothing waits for input when there is no terminal: without one the installer runs as with
  `--non-interactive`. When sudo needs a password there (apt on Linux, Homebrew on macOS),
  it prints the commands a person has to run and exits 1 instead of waiting.

Then check the result. `sdpm` prints the status, and
`python3 ~/.sdpm/checkout/scripts/install/mcp_smoke.py ~/.local/bin/sdpm mcp` prints
a line that starts with `OK:` when the MCP server answers.

## The `sdpm` launcher

```
sdpm                    status: version, channel, profile, surfaces, which clients are connected
sdpm webui              start the browser Web UI and open it
sdpm open DECK          open a deck (its folder or name) in the browser Web UI, starting it if needed
sdpm mcp                run the MCP server on stdio (to check it from a terminal)
sdpm register [CLIENT]  connect MCP clients (checklist of detected clients; --yes, --dry-run)
sdpm unregister         disconnect them again
sdpm mcp-config [CLIENT]  print the client configuration with this machine's paths (--json, --all)
sdpm update [--with-webui] [--channel release|main]
                        move to the latest release (or main), sync, rebuild what is installed
                        (or add the Web UI), refresh this command and the registered clients
                        (see Update and uninstall)
sdpm org install ZIP    check an organisation pack zip and install it on this machine
sdpm org remove         remove the installed organisation pack (--yes without a terminal)
sdpm org status         show the organisation pack, where it is read from, its problems (--json)
sdpm org check DIR|ZIP  check a pack without installing it (--clean rewrites a folder's SVGs)
sdpm doctor             environment checks
sdpm uninstall          remove ~/.sdpm, the launcher, shortcuts; offers to unregister
```

The launcher is the same on every OS. It lives in `~/.local/bin` on macOS and Linux. If
that directory is not on your `PATH`, the installer says so at the end: add it to your
shell's `PATH` and open a new terminal. On Windows the launcher goes into
`%USERPROFILE%\bin`, which the installer adds to your user `PATH`; open a new terminal to
pick it up. `sdpm mcp` is for checking the server by hand. The configuration that clients
receive points at `uv` and the checkout directly (next section), so clients do not need the
launcher on `PATH`.

## Your AI agent (MCP)

MCP (Model Context Protocol) is the protocol AI agents use to call tools. SDPM is an MCP
server, so any agent that supports MCP can make slides with it.

`sdpm register` connects the server through each client's own CLI. For Kiro CLI, it creates
an agent file that SDPM owns. You do not edit any existing configuration file by hand.

| Client | What `sdpm register` does |
|---|---|
| Kiro CLI | Writes a dedicated agent `~/.kiro/agents/sdpm.json` (MCP server, tools, trusted `@sdpm` and `use_subagent` for parallel composers, no prompt text). Both Kiro CLI engines (V2 and V3) load the file as-is. Start it with `kiro-cli chat --agent sdpm` or `/agent sdpm`; in V3, another agent that delegates to `sdpm` asks you to approve each sdpm tool. Nothing is added to other sessions. `--agent-name` picks another name. An agent file you wrote yourself is never touched, and in the file SDPM writes, what other tools added (other MCP servers, their tools and settings) is kept |
| Claude Code | `claude mcp add --scope user sdpm -- …`. Composers run as Claude Code sub-agents, which inherit the server. Approve the sdpm tools once ("don't ask again"), or launch with `claude --allowedTools "mcp__sdpm__*"`. If the old plugin `sdpm@sdpm` is still installed, `sdpm register` offers `claude plugin uninstall`; otherwise every tool appears twice |
| Visual Studio Code | `code --add-mcp …` |
| Codex (CLI, IDE extension, ChatGPT desktop app) | `codex mcp add sdpm -- …` |
| Cursor | Opens the `cursor://…/mcp/install` deep link built with your real paths: one click. Clients without sub-agents compose the slides in one agent, one group at a time |
| Kiro IDE, other clients | Prints the JSON and the file it belongs in (`~/.kiro/settings/mcp.json` for Kiro IDE) |
| Claude Desktop | Use the [`sdpm.mcpb`](https://github.com/aws-samples/sample-spec-driven-presentation-maker/releases/latest/download/sdpm.mcpb) release bundle instead (double-click it) |

Every configuration is the same entry, with absolute paths:

```json
{
  "mcpServers": {
    "sdpm": {
      "command": "/Users/you/.local/bin/uv",
      "args": ["run", "--directory", "/Users/you/.sdpm/checkout/servers/local", "--frozen", "python", "server.py"]
    }
  }
}
```

Absolute paths matter because GUI clients started from the Dock or the Start Menu do not
inherit your shell `PATH`. For Kiro CLI, the same block sits inside the agent file.
`sdpm mcp-config` prints this block with your paths filled in, so a client that is not
listed above can take it as is.

If you used SDPM before the installer existed, see the [migration guides](migration/README.md).

### Your first request

Ask your agent for slides, for example "Make a 6-slide introduction to event-driven
architecture for new developers". You can attach files or paste URLs as the source material.
The agent first writes the spec (brief, style, outline), then builds the slides. Nothing
else needs setting up.

To choose how the agent works, use the server's prompts where your client shows them:

| Prompt | What it does |
|---|---|
| `sdpm-vibe` | **Fast path**: builds the deck from your material without asking questions |
| `sdpm-spec` | **Review path**: shapes the deck with you in conversation first |
| `sdpm-style` | Creates a reusable style (colours, fonts, how slides look) |
| `sdpm-translate` | Translates a deck, keeping the original, or a PPTX file, into another language |

How each client shows them: Claude Desktop in the "+" menu, Claude Code as
`/mcp__sdpm__sdpm-vibe`, VS Code as `/mcp.sdpm.sdpm-vibe`, Kiro CLI as `/sdpm-vibe`.

In a client that shows MCP Apps, asking for the styles shows them as cards in the chat, each
with its slides; choosing one tells the agent to use it.

In such a client the outline check and the finished deck also show in the chat, with the
same Brief, Art direction, Outline and Slides tabs as the Web UI. Comments you draw on a slide,
edits to the outline (saved to `specs/outline.md` first) and a style you choose go back to the
agent as your message. Left open, it follows the deck: slides appear as the agent makes them.

Slide previews need LibreOffice and poppler. Without them the deck still builds. The build
result then carries `preview: {"status": "unavailable", "install": "…"}` with the install
command for your OS, and the agent tells you. If the icon catalogs are missing for any
reason, the server downloads them in the background on its first start.

A preview is laid out with the fonts this machine has. When the deck names a font that is
not found here, the build and the text measurement say which, because text set in a
substitute wraps and overflows differently than it will in PowerPoint. The check asks
fontconfig (`fc-match`) and says so when it could not run. `SDPM_FONT_CHECK=none` turns it
off.

## Your browser (Web UI)

`sdpm webui` starts the Web UI in Local mode and opens it. Local mode is a Next.js app on
`http://localhost:3000` that talks to Kiro CLI over ACP (Agent Client Protocol, which lets an
app drive an AI agent). Run `kiro-cli login` once before the first use. It signs you in to
Kiro with GitHub, Google, an AWS Builder ID or your organization's IAM Identity Center; no
AWS account is needed, and Kiro has a free plan ([Kiro pricing](https://kiro.dev/pricing/)).
The installer also
creates a desktop shortcut. If you installed only the MCP server, add the Web UI later with
`sdpm update --with-webui`. Details: [Web UI Local mode](../../web-ui/README.md#local-mode).

`sdpm open DECK` opens one deck (its folder, or its name in the deck folder) in the Web UI
and starts the Web UI first if it is not running. A deck you talked about in the Web UI
continues that chat; a deck an AI agent made opens as a new chat on that deck. When your AI
agent creates or builds a deck, it gives you this command, unless your client shows decks
itself (MCP Apps).

### What you can do in the Web UI

- **Choose how to work.** On the first chat screen, pick **Fast path** (a first draft from
  your material, no questions) or **Review path** (agree on the story with the agent before
  any slide is built).
- **Give it material.** Attach up to 5 files at a time from the **+** menu (PDF, DOCX, XLSX,
  PPTX, text files and images), or paste URLs into the message.
- **Pick a template, style or format.** Type `/` in the message to choose a template, a
  style, or the HTML format.
- **Follow the spec.** The deck page has a tab for each part of the spec: **Brief**,
  **Outline**, **Art Direction** (the style), and **Slides**.
- **Comment on the slides.** See [Comments on the slides](#comments-on-the-slides) below.
- **Manage styles.** The **Styles** page shows your own styles and the **Standard** ones: your
  [organisation pack](org-pack.md)'s, when there is one, and the built-in ones. You can
  create or edit a style with AI (**Create with AI**, **Edit with AI**), copy a built-in
  style to your styles, and import or export style files.
- **Manage templates.** The **Templates** page lists the **Standard** templates (the
  organisation pack's and the built-in ones) and lets you upload your own `.pptx`, with an
  optional note on when to use it.
- **Save prompts.** The **Prompts** page saves instructions you give often, each with a name.
  Type `/` in the message and choose one under **Prompt** to put its text into the message, where
  you can edit it before sending. A prompt's body has the same `/` picker, so one prompt can start
  from a copy of another.
- **Continue from a Kiro CLI session.** Start a deck from an earlier `kiro-cli` chat on this
  computer ([details](../../web-ui/README.md#continue-from-a-kiro-cli-session)).
- **Choose the colours.** **Settings** → **Appearance** has **Brightness** (light, dark or
  the system's) and **Colour theme**: Navy + Orange (the default), Violet, Monochrome (the look
  before colour themes) and Gruvbox-inspired (the Gruvbox palette with a red of its own). Each
  theme has a light and a dark form. An organisation pack's themes are listed first, and its
  default theme is used until you choose one. The choice is kept in this browser.
- **Install an organisation pack.** **Settings** → **Organization pack** takes the pack's zip
  in Local mode, and shows the deployed pack on the AWS stack
  ([Organisation pack](org-pack.md)).

Local mode keeps decks in `~/Documents/SDPM-Presentations`. To use another folder, set
`output_dir` in `~/.config/sdpm/config.json` ([User config](custom-template.md#user-config));
the MCP server and the Web UI both read it (restart the Web UI after changing it).
`SDPM_DECK_ROOT`, then `SDPM_OUTPUT_DIR`, take precedence over it.

### Comments on the slides

You can mark what to change directly on the slides and send it as one change request.

1. Open a deck and turn on the **Comment** tool above the slide (or press `C`).
2. Drag to outline an area, or click to place a frame. Each comment gets a letter (A, B, …).
3. Write what should change. Type `@A` to refer to another comment.
4. The comments collect in the tray beside the slide (below it in a narrow preview; the
   chat input says how many are unsent). Add a note for the whole request if you like and
   press **Request changes** in the tray.

The agent sends one composer per slide to make the changes and replies to each comment.
The Comment tool is available on desktop only, in Local mode and on the AWS stack.
The same tool works on your own styles from the Styles page (there the comments collect
above the chat input), and the style agent changes only the slides you commented on.

![Comment frames on a slide in the Web UI, with the change request in the tray beside the slide](../assets/screenshots/webui-comments.png)

## HTML decks

Ask for an HTML, browser or reveal.js deck (or put `@format:html` in the message), and the
agent builds a browser presentation instead of a PPTX. It uses the same templates and
styles. The result is `<deck>/output.html`, a single file that works offline. In the
browser, press `S` for the speaker view with notes, `F` for full screen and `Esc` for the
slide overview. To get a PDF, open `output.html?print-pdf` and print from the browser.

- A template is converted for HTML on first use and cached. Carrying over its decorations
  (logos, bands, background art) needs LibreOffice and poppler. Without them the layouts
  and placeholders still convert. Templates without decorations, such as the bundled ones,
  need neither.
- If Chrome or Edge is installed, each `run_python` that changes slides opens them in a
  headless browser. Layout problems (overlap, overflow, content over template decorations or
  past the slide edge) and JavaScript errors come back as warnings, and each checked slide
  gets a PNG preview (`<deck>/preview/png/<slug>.png`, returned as `preview_files`).
  Without a browser, the check is skipped with a one-line warning. `SDPM_BROWSER` picks the
  browser executable (`none` turns the check off). The local server also writes a static
  thumbnail per slide (`<deck>/preview/<slug>.html`) next to `output.html`.
- PPTX-only features (translation, PPTX import, hand-edit sync) refuse HTML decks.
- Slides can run JavaScript. Apache ECharts and D3 are bundled and embedded only in decks
  that use them.

### PPTX speaker notes in the Web UI

In the **Slides** tab, choose **Speaker notes** or press `S` to show or hide the current
slide's notes. They appear beside the slide on wide screens and below it on smaller screens.
Notes start hidden. If the deck API returns no notes for a slide, the pane shows
**No speaker notes**. On the AWS stack, only the deck owner receives notes.

### HTML decks in the Web UI

On the first chat screen, turn on **Build as HTML** (under **Fast path** / **Review path**)
before sending, or type `/` and pick **HTML** under **Format**. Both put `@format:html` in
the message, shown as an "HTML" chip you can remove. Without it the deck is a PPTX.

The deck page of an HTML deck shows an "HTML" badge and plays the deck in the page. The
Slides tab's thumbnails show a static image of each slide. In the local Web UI, the header has one
**Open** button, which opens `output.html` in your default browser.

Under the in-page player, **Speaker view** (or `S`, when the keys are not in the slide or a
text box) opens a window with the current slide, the next one, the slide's notes as text and
a timer, locally and on the AWS stack. `S` inside the slide does nothing. The arrow keys and buttons there move the deck in the
page, and the window follows the deck when you move it in the page. The browser must allow
pop-ups for the Web UI.

On the AWS stack, the header has three buttons:

- **Present** opens the Present page in a new tab: the deck fills the window and takes the
  keys at once. The bar under it has **Speaker view** (the window above) and **Full screen**.
  Present is for you, signed in: the page needs the same sign-in as the rest of the Web UI,
  and it has no link to share. To present, share your screen; to give the deck to others,
  download the PDF or the HTML.
- **PDF** opens the print view in a new tab. Print it from the browser to save a PDF.
- **HTML** (download icon) saves the single `output.html`, which works offline.

Public decks work as PPTX decks do: anyone signed in who can view the deck can present and
download it.

## HTML blocks on PPTX slides (experimental)

A PPTX slide can carry a block of HTML that runs in PowerPoint (the `htmlBlock` element): a
figure that answers values changed in front of the audience, or one that shows a mechanism
in motion. sdpm writes it the way PowerPoint's *Create interactive slide* feature does, a
form Microsoft has not published, so a block may one day show only its picture.

- **Where it runs.** Tried in PowerPoint for the web (2026-12-10) and PowerPoint for Mac
  (2026-12-11 to 2026-12-15). PowerPoint for Windows and iPad, and decks built on the AWS
  stack, were not tried. PowerPoint for Windows or Mac older than the latest Current Channel
  or Monthly Enterprise Channel release may show only the picture.
- **Where the picture shows instead.** iPhone and Android, a PDF, a print, and sdpm's
  previews. The picture is the block's first state; once someone operates the block in
  PowerPoint and saves, PowerPoint retakes it.
- **Presenting.** On Mac you operate a block in the slide show; presenter view shows it
  without taking input. In PowerPoint Live in Teams each attendee operates their own copy.
  On Mac and iPad a block is drawn above everything else on its slide.

## Update and uninstall

- `sdpm update` moves the install to the latest release and rebuilds what is installed.
  `sdpm update --with-webui` also adds the Web UI to an MCP-only install.
  - **It never moves backwards.** An install that is ahead of the latest release (it
    followed `main`) stays where it is, with one line (`Staying on …: no release contains
    it yet`), until a release contains its commit.
  - **Channels.** `sdpm update --channel main` follows every change merged to `main`
    instead; `sdpm update --channel release` goes back (the install stays until a release
    contains it). The choice is kept in `~/.sdpm/state.json`, with the installed version,
    the profile, the Kiro agent name and the registered clients.
  - **Local changes.** Changes to tracked files in `~/.sdpm/checkout` (tools of earlier
    versions rewrote some) are moved to a git stash before the checkout moves, never
    discarded: the update lists the files and prints the `git stash apply` command that
    brings them back.
  - **A failed update changes nothing.** When the new version's Python environment or Web
    UI cannot be prepared, the update goes back to the commit it was on and re-syncs that
    environment (`Back on …, as before`). The Web UI is rebuilt only when the commit
    changed.
  - **Exit codes** (for scripts and agents; `sdpm update` never prompts): 0 updated, up to
    date or stayed; 1 failed (the last lines say where the install is); 2 a usage error;
    130 interrupted.

  It then brings the rest of the install up to date:
  - replaces the `sdpm` command with the new version
  - registers SDPM again with the clients that already have it (the Kiro CLI agent under
    the name chosen at install, Claude Code, Codex). It adds no client: clients it finds
    without SDPM are named, and `sdpm register` adds them. VS Code and Cursor cannot report
    whether they have SDPM, so they are left as they are, and so is a Claude Code or Codex
    `sdpm` server that runs another checkout (`make register-dev`)
  - removes what earlier versions left and nothing uses (`servers/local/.venv`,
    `sdpm/.venv`, the old Kiro installer's files)
  - prints what to do after this update, from the CHANGELOG's Upgrading notes for local
    installs, when there is anything

  An install made before 0.13.0 has a `sdpm` command that follows `main`. Its first
  `sdpm update` still pulls `main` with the old command, then hands over to the new code,
  which moves the install to the latest release that contains the commit you had and
  installs the new `sdpm` command. Before the first release with this behaviour exists,
  that update stays on the `main` it pulled. If you installed with `SDPM_LAUNCHER_DIR` and
  that directory is not on `PATH`, set it again for that update.
- `sdpm uninstall` removes `~/.sdpm`, the launcher and the shortcuts, and offers to
  disconnect your MCP clients.

To remove a deployment from your AWS account, see [Uninstall (AWS)](uninstall.md).

## Troubleshooting

### `sdpm update` stops

An install whose `sdpm` command comes from before 0.13.0 can stop at the pull:

```
error: Your local changes to the following files would be overwritten by merge:
        sdpm/uv.lock
Please commit your changes or stash them before you merge.
Aborting
SDPM update failed while Fast-forwarding main (exit 1).
```

The files are ones that version's tools rewrote (`sdpm/uv.lock` by uv,
`web-ui/next-env.d.ts` by the Web UI build). The pull stops before any new code runs, so
that update cannot get past it by itself. Run the installer again: it moves the changes to a
git stash, updates, and keeps your profile, agent name and registered clients.

```bash
curl -fsSL https://raw.githubusercontent.com/aws-samples/sample-spec-driven-presentation-maker/main/scripts/install/dist/install.sh | bash
```

```powershell
irm https://raw.githubusercontent.com/aws-samples/sample-spec-driven-presentation-maker/main/scripts/install/dist/install.ps1 | iex
```

Or move the changes aside yourself and update again (the `-c` options give the stash an
author on a machine where git has none):

```bash
git -C ~/.sdpm/checkout -c user.name=sdpm -c user.email=sdpm@localhost stash && sdpm update
```

```powershell
git -C $HOME\.sdpm\checkout -c user.name=sdpm -c user.email=sdpm@localhost stash; sdpm update
```

Nothing is discarded either way; `git -C ~/.sdpm/checkout stash list` shows what was set
aside. From 0.13.0 on, `sdpm update` sets such changes aside by itself. If it still stops
("could not check out"), an untracked file is where the new version has one; git's message
above names it, and nothing was discarded.

Other messages from 0.13.0 on:

- **`Could not prepare v… (see above). Back on v…, as before.`** The new version's
  environment could not be prepared (a network error, or on Windows an MCP client or
  `sdpm webui` holding files). The install is as it was; close what holds the files and
  run `sdpm update` again. If the line says the way back stopped, run the installer again.
- **`… has commits origin/main does not have and cannot update itself`.** The checkout has
  commits of its own and predates this update logic. Run the installer again.
- **`v… needs <tool> <version>+`.** The release asks for a newer tool; install it and run
  `sdpm update` again. Nothing was changed.
- **`! [rejected] … (would clobber existing tag)` at "Fetching main".** The `sdpm` command
  of an install from 0.12 fetches tags without replacing them, so a release tag that was
  moved stops it (published tags are never moved, so this should not happen). Run the
  installer again.
- **The first update from a 0.12 `sdpm` command failed in its own sync or build.** That
  command has no way back. Run `sdpm update` again: it retries at the same version.

## Next steps

- [Custom templates, styles and assets](custom-template.md): use your own `.pptx`, styles and icons
- [Organisation pack](org-pack.md): give everyone in your organisation the same templates, styles, themes and assets
- [Deploy guide](deploy-cloudshell.md): run SDPM on AWS for a team (One-Click Deploy, no local CDK or Docker)
- [Developer guide](developer-guide.md): work from a checkout, deploy with CDK
- [Architecture](architecture.md): how the parts fit together
- [Programmatic Access](programmatic-access.md): create decks as yourself from scripts, Lambda or Step Functions (Cloud)
