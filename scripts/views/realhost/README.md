# Real-host measurements of the deck viewer

These scripts open the deck viewer through a real host (Kiro CLI) and measure it in a
headless Chrome: start-up time, CSP violations, console errors, exceptions and memory
(design.md §10.4, §11.5, §11.6). CI never runs them. Run them by hand before a release.

Two variants are compared in the same series:

| Variant | What it opens | READY (the first slide's drawing is in the document) |
|---|---|---|
| `current` | the hand-written view the server served before the switch, from a checkout of the commit before it (below) | `#stage > iframe, #stage > img` ≥ 1 and `#stage` not busy |
| `surface` | the generated view, `sdpm/sdpm/tools/apps/views/built/deck-viewer.html`, from the checkout to measure | `[data-surface="stage"] svg, [data-surface="stage"] img` ≥ 1 (the DOM contract of §10.3) |

The time is `Page.navigate` → READY, polled every 50 ms.

## The scripts

| Script | What it does |
|---|---|
| `kirohost.py` | Shared pieces: one `kiro-cli chat` in a tmux session (agent `sdpm-realhost-<variant>`, started from `/tmp/sdpm-probe`), a fresh headless Chrome on the launch URL Kiro prints, the frame's console, exceptions, CSP issues and memory, and the calm-conditions wait |
| `ready_probe.py` | Opens one launch URL and times it. Writes `info.json` and `shot.png` |
| `ready_session.py` | One Kiro CLI chat of one variant: `n` turns, each one `show_deck` of the sample deck, each launch URL probed at once by `ready_probe.py` |
| `series.py` | One series: `current` 1–4, `surface` 1–4, `surface` 5–7, `current` 5–7 (7 runs of each, two session-first turns each) |
| `summary.py` | Collects the series and judges them by the §11.6 rule. Writes `summary.json`, `summary.txt` and each run's record |
| `flow_probe.py` | The comment and outline flows of the generated view on Kiro's real page (below) |

Runs go to `/tmp/sdpm-realhost-runs/<series>/`.

## Before a series

- `kiro-cli`, `tmux` and Chrome are installed, and Kiro CLI is signed in.
- The sample deck is at `/tmp/sdpm-shots/decks/route53-restore`.
- The checkout's views are current (`make views`; `cd web-ui && npm run build:views -- --check` exits 0).
- For `current`, a worktree of the commit before the switch: the parent of the commit that
  deleted the hand-written view
  (`git log -1 --format=%H --diff-filter=D -- sdpm/sdpm/tools/apps/views/deck-viewer.html`),
  e.g. `git worktree add /tmp/sdpm-realhost-current <that commit>^`.
- The two agents exist in `/tmp/sdpm-probe/.kiro/agents/`. Replace `<current-checkout>` with the
  absolute path of that worktree, `<checkout>` with the absolute path of the checkout to measure
  and `<uv>` with the absolute path of `uv` (`command -v uv`).

`/tmp/sdpm-probe/.kiro/agents/sdpm-realhost-current.json`:

```json
{
  "name": "sdpm-realhost-current",
  "description": "real-host measurement of the deck viewer: the view before the switch",
  "mcpServers": {
    "sdpm": {
      "command": "<uv>",
      "args": ["run", "--directory", "<current-checkout>/servers/local", "--frozen", "python", "server.py"],
      "timeout": 120000,
      "waitForReady": true,
      "env": {"SDPM_DECK_ROOT": "/tmp/sdpm-shots/decks"}
    }
  },
  "tools": ["@sdpm"],
  "allowedTools": ["@sdpm"],
  "resources": []
}
```

`/tmp/sdpm-probe/.kiro/agents/sdpm-realhost-surface.json`:

```json
{
  "name": "sdpm-realhost-surface",
  "description": "real-host measurement of the deck viewer: the generated view",
  "mcpServers": {
    "sdpm": {
      "command": "<uv>",
      "args": ["run", "--directory", "<checkout>/servers/local", "--frozen", "python", "server.py"],
      "timeout": 120000,
      "waitForReady": true,
      "env": {"SDPM_DECK_ROOT": "/tmp/sdpm-shots/decks"}
    }
  },
  "tools": ["@sdpm"],
  "allowedTools": ["@sdpm"],
  "resources": []
}
```

## Running

```bash
mkdir -p /tmp/sdpm-realhost-runs
uv run --frozen python scripts/views/realhost/series.py s1 > /tmp/sdpm-realhost-runs/series-s1.log 2>&1
# … s2 to s5 the same way, one at a time
uv run --frozen python scripts/views/realhost/summary.py <out dir> s1 s2 s3 s4 s5
```

**Calm rule.** Every run is opened only while the 1-minute load average
(`os.getloadavg()[0]`) is under 8.0, looked at every 10 s. When it does not come down within
10 minutes, the series is given up (`series.json` says so) and is taken again later. The
load at each opening is recorded. Take five calm series; when the whole takes more than 90
minutes, report what was taken.

**Decision (§11.6).** The main value is the median of all runs of the counted series
(`surface`) minus the same for `current`. The gate is met when the main value is at most
+100 ms and at least 4 of 5 counted series have a median difference of at most +100 ms.
Fewer than five counted series is "not settled": record the values and measure again. A
series counts when it has 7 runs of each variant, every one opened under the calm rule and
every one reached READY. `summary.py` also gives the difference without the session-first
turns, the view's own clock (the frame's navigation start → READY) and the host's part
(`Page.navigate` → the frame exists).

## The comment and outline flows

```bash
uv run --frozen python scripts/views/realhost/flow_probe.py   # -> /tmp/sdpm-realhost-runs/flow/result.json
```

With the agent `sdpm-realhost-surface`, against a fresh copy of the sample deck
(`/tmp/sdpm-shots/decks/realhost-flow-check`), at 1400 px: the comment tool on, a frame dragged on
the slide, its words, Enter, a note and "Request changes" — the new `reviews/<id>.json` and the
line in Kiro's input that names it; then one claim edited on its outline row and "Send changes" —
`specs/outline.md` changes and Kiro's input shows the line. Each message waiting in Kiro's input
is dropped with Backspace, so no agent turn starts. Selectors are §10.3's; keys sent are only
the ones the surface takes (Enter), text goes through `Input.insertText`. `result.json` also has
the console, CSP and DevTools issue counts after each flow. The exit code is 1 when a step failed.

## Cleaning up

Remove `/tmp/sdpm-realhost-runs/`, `/tmp/sdpm-shots/decks/realhost-flow-check`, the two
agent files and the `current` worktree (`git worktree remove`) when the measurement is recorded.
A tmux session left behind by an interrupted run is named `sdpm-realhost-ready-<variant>`
(`tmux kill-session -t …`).
