# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Record the README key visual: replay a deck's builds in the Local Web UI.

The Local server writes compose/<slug>_<epoch>.json after every build of a slide, and the
Web UI animates the components marked `changed` when a slide's newest compose file changes.
This script makes those files from the committed slide JSON, runs the Local Web UI on a
scratch deck folder (`npm run dev:local`, bound to 127.0.0.1), places the files there one
step at a time and records the browser with Playwright (record.cjs). Nothing in the product
is changed or mocked; the only difference from a live run is that the builds happen before
the recording instead of while a composer works.

The deck opens on the Brief tab (no slide is built yet) and the recorder chooses the Slides tab
(1000x728 viewport, the chat panel closed): one slide on the stage and the thumbnails of all
seven under it. The deck's slides are listed from the start (slides/<slug>.json is there),
none of them built yet. The GIF has two parts (the actions in build_plan), the same for every
language:

1. The cover, played FIRST_SPEED times faster: the layout pass lands for every slide and the
   stage draws the cover's frame (the other thumbnails fill in), then every slide's final
   build lands and the agents fill the cover. The cover is pinned (chosen again while the
   files land) so the stage does not move to the last slide that changed.
2. Real time: the thumbnails of slides 2-5 (STEPS) are chosen in turn, and the stage draws
   each one's final build over its layout pass, as it does for a slide it has not shown since
   it changed. Each is shown for SHOW_MS, the rest of its drawing is cut; the last one then
   holds for END_HOLD_MS.

Payloads: each deck has two states of every slide, layout/<slug>.json (the layout pass:
the regions plus the top bar, label and title) and slides/<slug>.json (the final slide).
compose_states() writes them into a scratch copy of the deck through the Local server's
run_python, the layout pass first and then the final slides, the way a layout-pass composer
and the content composers do. The server builds each time and writes the compose payloads
with sdpm.engine.preview.compose, including the `changed` flags of the final payloads
against the layout pass, and preview/<slug>.png. Those files are what the recording places. The deck's art direction is the bundled style named in
style.txt (render.copy_deck). deck-ja holds no slides of its own: translate_deck makes both
states from deck-en's with its translation.json and patch.json, in a temporary directory.

record.cjs cuts the idle time between placing a file (or choosing a thumbnail) and the drawing
starting; the GIF opens OPEN_AT_S into the first drawing. The stage marks a drawing with
data-agent-drawing (web-ui/src/deck-surface/slides/agentAnimation.ts), which record.cjs waits on. ffmpeg turns the frames
into a GIF (palettegen / paletteuse), gifsicle optimises it.

The stills are the deck itself: generate_pptx, LibreOffice to PDF, pdftoppm at 1920 px, then
the cover large on top and the other slides in rows of three below it.

Usage (from the repository root; needs web-ui/node_modules, Google Chrome, ffmpeg, gifsicle,
LibreOffice and poppler). The printed length is the GIF's own (the sum of its frame delays);
SHOW_MS and END_HOLD_MS keep it within the 12-15 s target (14.7 s for both languages):
    uv run python docs/assets/src/hero/replay.py               # en and ja, GIFs and stills
    uv run python docs/assets/src/hero/replay.py ja --no-stills
    uv run python docs/assets/src/hero/replay.py --keep /tmp/hero-replay   # keep frames
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess  # nosec B404
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageSequence

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
WEBUI = REPO / "web-ui"
ASSETS = REPO / "docs" / "assets"

sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(REPO / "sdpm"))

from render import BUILDER, WIDTH, copy_deck, isolated_config, run  # noqa: E402

# With the chat panel closed the stage (742 x 418 px) and the strip of seven thumbnails
# under it are both in view.
VIEWPORT = (1000, 728)
# Captured at 2x and scaled to GIF_WIDTH (README width is ~880 px), so it stays sharp on
# high-density screens.
SCALE = 2
GIF_WIDTH = 1200
FPS = 20
FIRST_SPEED = 2.2
# Each slide of part 2 is shown for this long, from the moment its drawing starts.
SHOW_MS = 2200
# Cut from the end of each cover drawing: the overlays fade out, nothing else moves.
TAIL_CUT_MS = 600
END_HOLD_MS = 2000
HOLD_START_MS = 1000
# Of each idle stretch (file placed -> animation on screen) keep this much on each side.
KEEP_BEFORE_S, KEEP_AFTER_S = 0.25, 0.15
# Recording time into the first animation at which the GIF opens: the cover's first layout
# region is drawn; the frames before it are a near-empty slide.
OPEN_AT_S = 0.9

STORIES = {
    "en": {
        "deck": "deck-en",
        "locale": "en-US",
        "ui_locale": "en",
        "thumbnail": "Slide {n}:",
        "close_chat": "Close chat panel",
        "slides_tab": "Slides",
        "name": "Spec-Driven Presentation Maker",
        "gif": "hero-en.gif",
        "still": "hero-slides-en.png",
    },
    "ja": {
        "deck": "deck-ja",
        "locale": "ja-JP",
        "ui_locale": "ja",
        "thumbnail": "スライド {n}:",
        "close_chat": "チャットパネルを閉じる",
        "slides_tab": "スライド",
        "name": "Spec-Driven Presentation Maker",
        "gif": "hero-ja.gif",
        "still": "hero-slides-ja.png",
    },
}

# The slides whose thumbnails part 2 chooses, in turn. The cover is part 1's; slides 6-7 are
# rebuilt too (their thumbnails show it) but not chosen, to keep the GIF short.
STEPS = ["blank-slide", "spec-first", "parallel-build", "two-outputs"]

# A translated deck (deck-ja) holds no slides: they are made from this deck's.
TRANSLATED_FROM = HERE / "deck-en"
# The files of a translated deck that are not part of the deck it makes.
TRANSLATION_FILES = ("translation.json", "patch.json", "README.md")


def translate_deck(src: Path, dest: Path) -> Path:
    """Make a translated deck in dest: src's own files plus TRANSLATED_FROM's slides, translated.

    Every string in TRANSLATED_FROM's slides/ and layout/ that is a key of src/translation.json
    becomes its value. src/patch.json then sets fields of single elements, for what is not
    text: {"<state>/<slug>": {"<element index>": {field: value}}}.
    """
    tmap = json.loads((src / "translation.json").read_text(encoding="utf-8"))
    patch = json.loads((src / "patch.json").read_text(encoding="utf-8"))
    used: set[str] = set()

    def translate(node):
        if isinstance(node, dict):
            return {k: translate(v) for k, v in node.items()}
        if isinstance(node, list):
            return [translate(v) for v in node]
        if isinstance(node, str) and node in tmap:
            used.add(node)
            return tmap[node]
        return node

    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns(*TRANSLATION_FILES, "slides", "layout"))
    for state in ("slides", "layout"):
        (dest / state).mkdir()
        for p in sorted((TRANSLATED_FROM / state).glob("*.json")):
            slide = translate(json.loads(p.read_text(encoding="utf-8")))
            for index, fields in patch.pop(f"{state}/{p.stem}", {}).items():
                element = slide["elements"][int(index)]
                for key, value in fields.items():
                    if key not in element:
                        raise SystemExit(f"{src.name}/patch.json: {state}/{p.stem} element {index} has no {key!r}")
                    element[key] = value
            (dest / state / p.name).write_text(json.dumps(slide, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if patch:
        raise SystemExit(f"{src.name}/patch.json: no such slides {sorted(patch)}")
    if unused := set(tmap) - used:
        raise SystemExit(f"{src.name}/translation.json: strings not in {TRANSLATED_FROM.name}: {sorted(unused)}")
    return dest


def source_deck(name: str, tmp: Path) -> Path:
    """The deck directory to build: deck-en as committed, a translated deck made into tmp."""
    src = HERE / name
    if (src / "translation.json").is_file():
        return translate_deck(src, tmp / name)
    return src


def outline_slugs(deck: Path) -> list[str]:
    slugs = []
    for line in (deck / "specs" / "outline.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("- [") and "]" in line:
            slugs.append(line[3 : line.index("]")])
    return slugs


def newest(compose: Path, slug: str) -> Path:
    """The slug's newest compose file (compose/<slug>_<epoch>.json)."""
    files = [p for p in compose.glob(f"{slug}_*.json") if p.stem[len(slug) + 1 :].isdigit()]
    if not files:
        raise SystemExit(f"no compose file for {slug}")
    return max(files, key=lambda p: int(p.stem.rsplit("_", 1)[1]))


def compose_states(src: Path, work: Path) -> Path:
    """Build the layout pass, then the final slides, through the Local server's run_python.

    Returns a directory with layout/<slug>.json and slides/<slug>.json (the compose payloads
    of each build), defs.json and preview/<slug>.png (from the final build).
    """
    # The server's modules, and the repository root for the `shared` package they import.
    sys.path[:0] = [str(REPO / "servers" / "local"), str(REPO)]
    from sandbox_tools import run_python

    deck = work / "build"
    states = work / "states"
    for d in (deck, states):
        shutil.rmtree(d, ignore_errors=True)
    copy_deck(src, deck, "slides")
    for state, purpose in (("layout", "Layout pass: frames and titles of every slide"), ("slides", "Final slides")):
        slides = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((src / state).glob("*.json"))}
        code = (
            f"slides = {slides!r}\nfor slug, slide in slides.items():\n    write_json(f'slides/{{slug}}.json', slide)\n"
        )
        res = json.loads(run_python(purpose, code, str(deck)))
        if res.get("compose") != f"{len(slides)} slides composed" or res.get("compose_error"):
            raise SystemExit(f"{src.name} {state}: {json.dumps(res, ensure_ascii=False)[:2000]}")
        (states / state).mkdir(parents=True)
        # Copied before the next build: two builds in the same second share a file name.
        for slug in slides:
            shutil.copy(newest(deck / "compose", slug), states / state / f"{slug}.json")
    (defs,) = deck.glob("compose/defs_*.json")
    shutil.copy(defs, states / "defs.json")
    shutil.copytree(deck / "preview", states / "preview")
    return states


def render_pages(src: Path, width: int, tmp: Path) -> list[Path]:
    """The deck's slides as PNGs `width` px wide, in order."""
    from sdpm.engine.preview import export_pdf

    deck = copy_deck(src, tmp / "deck")
    pptx = tmp / "out.pptx"
    run([sys.executable, str(BUILDER), "generate_pptx", str(deck), "-o", str(pptx)])
    pdf = tmp / "out.pdf"
    if not export_pdf(pptx, pdf, work_dir=tmp):
        raise SystemExit("PDF export failed: LibreOffice (soffice) is required")
    run(["pdftoppm", "-png", "-scale-to", str(width), str(pdf), str(tmp / "p")])
    return sorted(tmp.glob("p-*.png"))


def build_plan(lang: str, story: dict, work: Path, port: int) -> dict:
    """Build the compose payloads, stage the scratch deck; return the recorder's plan."""
    src = source_deck(story["deck"], work / "source")
    deck_id = "spec-driven-presentation-maker"
    root = work / "decks"
    deck = root / deck_id
    shutil.rmtree(root, ignore_errors=True)
    # With slides/<slug>.json the Web UI lists every slide (not built: no preview or compose
    # file yet), so the thumbnails are there to choose from the first frame.
    copy_deck(src, deck)
    meta = json.loads((src / "deck.json").read_text(encoding="utf-8"))
    meta["name"] = story["name"]
    (deck / "deck.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    slugs = outline_slugs(src)
    states = compose_states(src, work)
    epoch = int(time.time())

    def payload(slug: str, state: str, n: int) -> list[str]:
        path = states / state / f"{slug}.json"
        components = json.loads(path.read_text(encoding="utf-8"))["components"]
        changed = sum(c["changed"] for c in components)
        print(f"  {lang} {n}: {slug} <- {state} ({changed}/{len(components)} changed)")
        return [str(path), str(deck / "compose" / f"{slug}_{epoch + n}.json")]

    def thumbnail(slug: str) -> str:
        """The name regex of the slug's thumbnail button ("Slide n: title")."""
        return "^" + re.escape(story["thumbnail"].format(n=slugs.index(slug) + 1))

    # The layout pass lands with the previews and the defs; the cover is on the stage.
    first = [[str(states / "defs.json"), str(deck / "compose" / f"defs_{epoch}.json")]]
    first += [[str(states / "preview" / f"{s}.png"), str(deck / "preview" / f"{s}.png")] for s in slugs]
    first += [payload(s, "layout", 0) for s in slugs]
    cover = thumbnail(slugs[0])
    actions = [
        {"speed": FIRST_SPEED},
        {"place": first, "pin": cover, "tail_cut_ms": TAIL_CUT_MS},
        {"place": [payload(s, "slides", 1) for s in slugs], "pin": cover, "tail_cut_ms": TAIL_CUT_MS},
        {"speed": 1},
        *({"pick": thumbnail(s), "show_ms": SHOW_MS} for s in STEPS),
        {"sleep": END_HOLD_MS},
    ]
    return {
        "webui": str(WEBUI),
        "url": f"http://127.0.0.1:{port}/decks/#{deck_id}",
        "locale": story["locale"],
        "ui_locale": story["ui_locale"],
        "close_chat": story["close_chat"],
        "slides_tab": "^" + re.escape(story["slides_tab"]),
        "first_thumbnail": cover,
        "viewport": list(VIEWPORT),
        "scale": SCALE,
        "hold_start_ms": HOLD_START_MS,
        "frames_dir": str(work / "frames"),
        "deck_root": str(root),
        "actions": actions,
    }


class DevServer:
    """`npm run dev:local` on 127.0.0.1:<port> with a scratch deck root and config dir."""

    def __init__(self, deck_root: Path, config: Path, port: int, log: Path):
        self.args = (deck_root, config, port, log)
        self.proc: subprocess.Popen | None = None

    def __enter__(self) -> DevServer:
        deck_root, config, port, log = self.args
        env = {**os.environ, "SDPM_DECK_ROOT": str(deck_root), "XDG_CONFIG_HOME": str(config)}
        self.log = log.open("w")
        self.proc = subprocess.Popen(  # nosec B603 B607
            ["npm", "run", "dev:local", "--", "-p", str(port)],
            cwd=WEBUI,
            env=env,
            stdout=self.log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        deadline = time.time() + 120
        while time.time() < deadline:
            if "Ready" in log.read_text(errors="replace"):
                return self
            if self.proc.poll() is not None:
                raise SystemExit(f"dev server exited:\n{log.read_text(errors='replace')}")
            time.sleep(0.5)
        raise SystemExit("dev server did not become ready")

    def __exit__(self, *exc) -> None:
        if self.proc and self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGTERM)
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
        self.log.close()


def gif_clock(rec: dict):
    """Map recording time to GIF time: cuts removed, speed changes applied, 0 at the open."""
    cuts = []
    for a, b, kind in rec["cuts"]:
        if kind == "idle":
            a, b = a + KEEP_BEFORE_S, b - KEEP_AFTER_S
        if b > a:
            cuts.append((a, b))
    speeds = sorted(rec["speeds"])
    open_at = rec["first_animation"] + OPEN_AT_S
    marks = sorted({x for ab in cuts for x in ab} | {t for t, _ in speeds})

    def rate(t: float) -> float:
        if any(a < t < b for a, b in cuts):
            return 0.0
        factor = 1.0
        for at, f in speeds:
            if at <= t:
                factor = f
        return 1.0 / factor

    def clock(t: float) -> float:
        if t <= open_at:
            return 0.0
        points = [open_at, *(m for m in marks if open_at < m < t), t]
        return sum((q - p) * rate((p + q) / 2) for p, q in zip(points, points[1:], strict=False))

    return clock


def assemble_gif(frames_dir: Path, out: Path) -> tuple[float, int]:
    """Cut and retime the frames, write the GIF; return (its length in s, bytes)."""
    rec = json.loads((frames_dir / "frames.json").read_text())
    clock = gif_clock(rec)

    timeline: list[tuple[float, str]] = []
    for f in rec["frames"]:
        t = clock(f["t"])
        if timeline and t - timeline[-1][0] < 1e-3:
            timeline[-1] = (timeline[-1][0], f["file"])  # same instant after a cut: keep the newest
        else:
            timeline.append((t, f["file"]))
    end = clock(rec["end"])
    lines = []
    for i, (t, file) in enumerate(timeline):
        nxt = timeline[i + 1][0] if i + 1 < len(timeline) else end
        lines += [f"file '{file}'", f"duration {max(nxt - t, 0.001):.4f}"]
    # The concat demuxer shows its last file for as long as the gap before it, so the last
    # frame comes twice more, 1 ms apart: its own duration is then honoured and the GIF ends
    # at `end`.
    lines += [lines[-2], "duration 0.0010", lines[-2]]
    listing = frames_dir / "concat.txt"
    listing.write_text("\n".join(lines) + "\n")

    raw = frames_dir / "raw.gif"
    vf = (
        f"fps={FPS},scale={GIF_WIDTH}:-1:flags=lanczos,split[a][b];"
        "[a]palettegen=max_colors=256:stats_mode=full[p];"
        "[b][p]paletteuse=dither=none:diff_mode=rectangle"
    )
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-vf",
            vf,
            "-loop",
            "0",
            str(raw),
        ]
    )
    run(["gifsicle", "-O3", str(raw), "-o", str(out)])
    with Image.open(out) as gif:
        duration = sum(frame.info.get("duration", 0) for frame in ImageSequence.Iterator(gif)) / 1000
    return duration, out.stat().st_size


def record(lang: str, work: Path, port: int) -> None:
    story = STORIES[lang]
    work.mkdir(parents=True, exist_ok=True)
    plan = build_plan(lang, story, work, port)
    plan_path = work / "plan.json"
    plan_path.write_text(json.dumps(plan, indent=1, ensure_ascii=False))
    shutil.rmtree(plan["frames_dir"], ignore_errors=True)
    (work / "config").mkdir(exist_ok=True)
    with DevServer(Path(plan["deck_root"]), work / "config", port, work / "dev.log"):
        res = subprocess.run(["node", str(HERE / "record.cjs"), str(plan_path)], cwd=REPO)  # nosec B603 B607
    if res.returncode != 0:
        raise SystemExit(f"{lang}: recording failed")
    out = ASSETS / story["gif"]
    duration, size = assemble_gif(Path(plan["frames_dir"]), out)
    print(f"{lang}: {out.relative_to(REPO)} {duration:.1f} s, {size / 1e6:.2f} MB, {GIF_WIDTH} px wide, {FPS} fps")
    if not 12 <= duration <= 15 or size > 8e6:
        print("  warning: outside the 12-15 s / 8 MB target")


def stills(lang: str) -> None:
    """Cover large on top, the other slides in rows of three below."""
    story = STORIES[lang]
    with tempfile.TemporaryDirectory(prefix=f"sdpm-hero-{lang}-") as tmp:
        src = source_deck(story["deck"], Path(tmp) / "source")
        pages = [Image.open(p).convert("RGB") for p in render_pages(src, WIDTH, Path(tmp))]

    width, gap, cols = 1760, 24, 3
    inner = width - 2 * gap
    cover = pages[0].resize((inner, round(pages[0].height * inner / pages[0].width)), Image.Resampling.LANCZOS)
    tw = (inner - (cols - 1) * gap) // cols
    small = [p.resize((tw, round(p.height * tw / p.width)), Image.Resampling.LANCZOS) for p in pages[1:]]
    th = small[0].height
    rows = (len(small) + cols - 1) // cols
    sheet = Image.new("RGB", (width, gap + cover.height + rows * (gap + th) + gap), "#161A22")
    draw = ImageDraw.Draw(sheet)

    def paste(img: Image.Image, x: int, y: int) -> None:
        sheet.paste(img, (x, y))
        draw.rectangle((x - 1, y - 1, x + img.width, y + img.height), outline="#2C3240", width=1)

    paste(cover, gap, gap)
    for i, img in enumerate(small):
        r, c = divmod(i, cols)
        x0 = gap + (inner - (min(cols, len(small) - r * cols) * (tw + gap) - gap)) // 2
        paste(img, x0 + c * (tw + gap), gap + cover.height + gap + r * (th + gap))
    out = ASSETS / story["still"]
    sheet.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(out, optimize=True)
    print(f"{lang}: {out.relative_to(REPO)} ({sheet.width}x{sheet.height}, {out.stat().st_size // 1024} KB)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("langs", nargs="*", help=f"languages (default: all of {list(STORIES)})")
    parser.add_argument("--port", type=int, default=3917, help="dev server port on 127.0.0.1 (default 3917)")
    parser.add_argument("--keep", metavar="DIR", help="work in DIR and keep it (frames, plan, dev.log)")
    parser.add_argument("--no-gif", action="store_true", help="skip the recording")
    parser.add_argument("--no-stills", action="store_true", help="skip the stills")
    args = parser.parse_args()
    for lang in args.langs:
        if lang not in STORIES:
            raise SystemExit(f"unknown language: {lang} (have {list(STORIES)})")
    with isolated_config():
        for lang in args.langs or list(STORIES):
            if not args.no_gif:
                if args.keep:
                    record(lang, Path(args.keep) / lang, args.port)
                else:
                    with tempfile.TemporaryDirectory(prefix=f"sdpm-hero-{lang}-") as tmp:
                        record(lang, Path(tmp), args.port)
            if not args.no_stills:
                stills(lang)


if __name__ == "__main__":
    main()
