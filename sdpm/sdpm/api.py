# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""High-level API for sdpm — single entry points for generate, measure, preview, init, code_block.

These functions encapsulate the full workflow that the CLI (pptx_builder.py) performs.
mcp-local and other consumers should call these instead of assembling low-level APIs.
"""

import logging
import os
import tempfile
from collections.abc import Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

_log = logging.getLogger("sdpm.api")


def get_templates_dirs() -> list[Path]:
    """Return ordered list of directories to search for bundled/user-local templates.

    Search order (first match wins):
      1. $SDPM_TEMPLATES_DIR — os.pathsep-separated list (same semantics as PATH)
      2. get_user_config_dir()/templates/ — user-local templates
      3. Package-bundled templates/ directory (sdpm/templates/)
    """
    from sdpm.config import TEMPLATES_DIR, _get_resource_dirs

    bundled = TEMPLATES_DIR
    return _get_resource_dirs("SDPM_TEMPLATES_DIR", "templates", bundled)


def get_styles_dirs() -> list[Path]:
    """Return ordered list of directories to search for style HTMLs.

    Search order (first match wins):
      1. $SDPM_STYLES_DIR — os.pathsep-separated list (same semantics as PATH)
      2. get_user_config_dir()/styles/ — user-local styles
      3. Package-bundled references/examples/styles/ directory
    """
    from sdpm.config import _get_resource_dirs
    from sdpm.knowledge.reference import BUNDLED_STYLES_DIR

    return _get_resource_dirs("SDPM_STYLES_DIR", "styles", BUNDLED_STYLES_DIR)


def get_guides_dirs() -> list[Path]:
    """Return ordered list of directories to search for guides.

    Search order (first match wins):
      1. $SDPM_GUIDES_DIR — os.pathsep-separated list (same semantics as PATH)
      2. get_user_config_dir()/guides/ — the user's own guides
      3. Package-bundled references/guides/ directory
    """
    from sdpm.config import _get_resource_dirs
    from sdpm.knowledge.reference import BUNDLED_GUIDES_DIR

    return _get_resource_dirs("SDPM_GUIDES_DIR", "guides", BUNDLED_GUIDES_DIR)


def _list_styles_tagged(styles_dirs: list[Path]) -> list[dict]:
    """Merge styles across dirs and tag each with source ("user" | "builtin")."""
    from sdpm.config import get_user_config_dir
    from sdpm.knowledge.reference import list_styles_merged

    user_dir = get_user_config_dir() / "styles"
    raw = list_styles_merged(styles_dirs)
    for s in raw:
        s["source"] = "user" if (user_dir / f"{s['name']}.html").exists() else "builtin"
    return raw


def list_styles_filtered(
    styles_dirs: list[Path],
    pinned_names: list[str],
    include_all: bool = False,
) -> list[dict]:
    """List styles with pin/source metadata, optionally filtered.

    Filesystem-based entry point for MCP Local / CLI.
    Determines source ("user" vs "builtin") by checking whether each style
    lives in the user-local directory.

    Args:
        styles_dirs: Ordered directories from get_styles_dirs().
        pinned_names: Pinned style names from state.json.
        include_all: Pass through to filter_styles().

    Returns:
        Filtered list with pinned/source metadata.
    """
    from sdpm.knowledge.reference import filter_styles

    return filter_styles(_list_styles_tagged(styles_dirs), pinned_names, include_all)


def list_styles_listing(
    styles_dirs: list[Path],
    pinned_names: list[str],
    include_all: bool = False,
) -> dict:
    """Build the ``list_styles`` tool payload from the filesystem.

    Same as :func:`list_styles_filtered` but returns the full tool payload
    (see :func:`sdpm.knowledge.reference.build_styles_listing`), including the
    names of styles hidden by the pin filter.
    """
    from sdpm.knowledge.reference import build_styles_listing

    return build_styles_listing(_list_styles_tagged(styles_dirs), pinned_names, include_all)


def list_templates_with_metadata(
    templates_dirs: list[Path],
    metadata: dict[str, dict],
    builtin_notes: dict[str, str] | None = None,
) -> list[dict]:
    """List templates with source and metadata.

    Pure function — no I/O beyond filesystem glob.

    Builtin notes are a separate input, as in the cloud path (servers/remote
    reads its BUILTIN_NOTE#<name> items and merges them at the tool layer):
    the caller loads them (locally: sdpm.config.get_builtin_template_notes) and
    passes them in, so a builtin's description never comes from the cache.

    Args:
        templates_dirs: From get_templates_dirs(). Last entry is bundled.
        metadata: {name: {description, theme_colors, fonts, layout_count}} from state.json.
            Builtin analysis caches are looked up under "builtin:<name>" first (the
            key local Web UI uses for them), falling back to "<name>".
        builtin_notes: {builtin template name: user note}.

    Returns:
        Sorted list of template dicts with name, source, description, theme_colors, fonts, layout_count.
    """
    bundled_dir = templates_dirs[-1] if templates_dirs else None
    seen: dict[str, dict] = {}
    for d in templates_dirs:
        if not d.exists():
            continue
        for t in sorted(d.glob("*.pptx")):
            name = t.stem
            if name in seen:
                continue
            source = "builtin" if d == bundled_dir else "user"
            meta = metadata.get(name, {})
            description = meta.get("description", "")
            if source == "builtin":
                # builtin: prefix keeps the builtin analysis cache from colliding
                # with a same-named user template entry.
                meta = metadata.get(f"builtin:{name}") or meta
                description = (builtin_notes or {}).get(name, "")
            seen[name] = {
                "name": name,
                "source": source,
                "description": description,
                "theme_colors": meta.get("theme_colors", {}),
                "fonts": meta.get("fonts", {}),
                "layout_count": meta.get("layout_count", 0),
            }
    return sorted(seen.values(), key=lambda x: (x["source"] != "user", x["name"]))


def analyze_and_store_template(template_path: Path, description: str = "") -> dict:
    """Analyze a template and return metadata for storage.

    Calls the existing analyze_template() and reshapes the result.
    Persistence is the caller's responsibility (state.json or DDB).

    Args:
        template_path: Path to .pptx file.
        description: User-provided description.

    Returns:
        Dict with name, description, theme_colors, fonts, layout_count, layouts.
    """
    from sdpm.engine.analyzer import analyze_template as _analyze

    result = _analyze(template_path)
    return {
        "name": template_path.stem,
        "description": description,
        "theme_colors": result.get("theme_colors", {}),
        "fonts": result.get("fonts", {}),
        "layout_count": len(result.get("layouts", [])),
        "layouts": result.get("layouts", []),
        "slide_size": result.get("slide_size", {}),
    }


def merge_style_metadata(
    html_text: str,
    template_analysis: dict[str, Any] | None,
    deck_json: dict[str, Any],
) -> dict[str, Any]:
    """Merge style and template facts into deck metadata without mutating inputs.

    The style's ``--color-text`` always becomes ``defaultTextColor`` and its
    ``--color-bg`` becomes ``defaultBackground`` (the ground every slide gets unless
    it sets its own ``background``); without ``--color-text`` the template theme's
    text colour fills an empty ``defaultTextColor``. Template analysis fills only
    empty font and slide-size fields.
    """
    import re

    from sdpm.engine.schema import complete_deck_skeleton

    merged = complete_deck_skeleton(deck_json)
    sources: dict[str, str] = {}
    merged["_sources"] = sources  # popped by style_field_sources()
    root_match = re.search(r":root\s*\{(?P<body>.*?)\}", html_text, re.DOTALL | re.IGNORECASE)
    if root_match:
        color_match = re.search(
            r"--color-text\s*:\s*(?P<value>[^;}]+)",
            root_match.group("body"),
            re.IGNORECASE,
        )
        if color_match:
            merged["defaultTextColor"] = color_match.group("value").strip()
            sources["defaultTextColor"] = "style --color-text"
        bg_match = re.search(
            r"--color-bg\s*:\s*(?P<value>[^;}]+)",
            root_match.group("body"),
            re.IGNORECASE,
        )
        if bg_match:
            merged["defaultBackground"] = bg_match.group("value").strip()
            sources["defaultBackground"] = "style --color-bg"

    if not template_analysis:
        return merged

    if not merged.get("defaultTextColor"):
        theme_text = (template_analysis.get("theme_colors") or {}).get("text")
        if theme_text:
            merged["defaultTextColor"] = theme_text
            sources["defaultTextColor"] = "template theme text colour (style has no --color-text)"

    analyzed_fonts = template_analysis.get("fonts") or {}
    if analyzed_fonts:
        fonts = merged.get("fonts")
        if not isinstance(fonts, dict):
            fonts = {}
        else:
            fonts = dict(fonts)
        for key, value in analyzed_fonts.items():
            if value and not fonts.get(key):
                fonts[key] = value
                sources["fonts"] = "template"
        merged["fonts"] = fonts

    analyzed_size = template_analysis.get("slide_size") or template_analysis.get("slideSize") or {}
    if analyzed_size:
        slide_size = merged.get("slideSize")
        if not isinstance(slide_size, dict):
            slide_size = {}
        else:
            slide_size = dict(slide_size)
        for key, value in analyzed_size.items():
            if value is not None and not slide_size.get(key):
                slide_size[key] = value
                sources["slideSize"] = "template"
        merged["slideSize"] = slide_size

    return merged


def style_field_sources(merged: dict[str, Any]) -> dict[str, str]:
    """Pop and return where merge_style_metadata took each filled field from."""
    return merged.pop("_sources", {})


def missing_deck_fields(deck_json: dict[str, Any]) -> list[str]:
    """Return the still-empty fields defined by the deck.json skeleton."""
    from sdpm.engine.schema import DECK_JSON_SKELETON

    missing: list[str] = []
    for key in DECK_JSON_SKELETON:
        if key in ("template", "defaultTextColor") and not deck_json.get(key):
            missing.append(key)
        elif key == "fonts":
            fonts = deck_json.get(key)
            if not isinstance(fonts, dict) or not any(
                isinstance(value, str) and value.strip() for value in fonts.values()
            ):
                missing.append(key)
        elif key == "slideSize":
            size = deck_json.get(key)
            if not isinstance(size, dict) or not size.get("width") or not size.get("height"):
                missing.append(key)
    return missing


def _changed_style_fields(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Return style-managed metadata fields whose values changed."""
    return {
        key: after[key]
        for key in ("template", "defaultTextColor", "defaultBackground", "fonts", "slideSize")
        if after.get(key) != before.get(key) and key in after
    }


def apply_style(
    deck_dir: str | Path,
    style: str,
    template: str = "",
) -> dict[str, Any]:
    """Apply a named style and optional template to a deck.

    Writes specs/art-direction.html and completes deck.json (template, defaultTextColor, fonts, slideSize).

    Args:
        deck_dir: Deck output directory path.
        style: Style name (e.g. "report").
        template: Optional template name, with or without the .pptx extension.

    Returns:
        Dict with status, style, files (paths written; deck.json with its content),
        updated (changed deck.json fields), sources (where each filled field came from)
        and missing (fields neither the style nor the template could fill).
    """
    import shutil

    from sdpm.utils.io import read_json, write_json

    styles_dirs = get_styles_dirs()
    src = _find_style_in_dirs(style, styles_dirs)
    if src is None:
        available = [p.stem for d in styles_dirs if d.is_dir() for p in d.glob("*.html")]
        return {"error": f"Style not found: {style}. Available: {sorted(set(available))}"}
    deck_path = Path(deck_dir)
    if not deck_path.is_dir():
        return {"error": f"Deck directory not found: {deck_dir}"}
    deck_json_path = deck_path / "deck.json"
    if not deck_json_path.exists():
        return {"error": f"deck.json not found in {deck_dir}"}
    deck_data = read_json(deck_json_path)

    completed = deepcopy(deck_data)
    if template:
        completed["template"] = template

    template_analysis = None
    if completed.get("template"):
        from sdpm.engine.analyzer import analyze_template as _analyze

        template_path, _ = _resolve_template(completed, deck_path, get_templates_dirs())
        template_analysis = _analyze(template_path)

    merged = merge_style_metadata(
        src.read_text(encoding="utf-8"),
        template_analysis,
        completed,
    )
    sources = style_field_sources(merged)
    if template:
        sources["template"] = "argument"
    updated = _changed_style_fields(deck_data, merged)

    dest = deck_path / "specs" / "art-direction.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    if updated:
        write_json(deck_json_path, merged, suffix="\n")
    return {
        "status": "ok",
        "style": style,
        "files": {
            "specs/art-direction.html": {"path": str(dest), "bytes": dest.stat().st_size},
            "deck.json": {"path": str(deck_json_path), "content": merged},
        },
        "updated": updated,
        "sources": sources,
        "missing": missing_deck_fields(merged),
        # A map of the style file, so the orchestrator can read the parts it needs
        # (frames, rules) with one run_python read_text + line slice.
        "style_toc": style_toc(src.read_text(encoding="utf-8")),
    }


def style_toc(html: str, snippet: int = 40) -> list[dict[str, Any]]:
    """Table of contents of a style HTML: one entry per ``<style>`` block and per
    ``.slide`` element, with its 1-based opening ``line``, the ``start``–``end`` line
    range that holds it (a slide's range begins at the comments right above it), its
    class list, the HTML comments inside that range (first line of each), and the
    first visible text inside it.

    Structural only — no assumption about how the style is organised beyond
    ``.slide`` blocks (which the gallery already relies on). A style without them
    yields an empty list, meaning: read the whole file.
    """
    import html as _html
    import re

    lines = html.splitlines()
    open_re = re.compile(r'<(?:div|section|article)\b[^>]*\bclass="([^"]*)"', re.I)
    tag_re = re.compile(r"<[^>]+>")

    def slide_open(text: str):
        m = open_re.search(text)
        return m if m and "slide" in m.group(1).split() else None

    def first_text(start: int) -> str:
        for j in range(start, min(start + 80, len(lines))):
            if j > start and slide_open(lines[j]):
                break
            text = _html.unescape(tag_re.sub(" ", lines[j])).strip()
            text = re.sub(r"\s+", " ", text)
            if text and not text.startswith("<!--"):
                return text[:snippet]
        return ""

    # 0-based: (line, first line of the comment), every line a comment covers, block openings
    comments: list[tuple[int, str]] = []
    comment_lines: set[int] = set()
    opens: list[tuple[int, str, str]] = []
    in_comment = False
    for i, line in enumerate(lines):
        stripped = line.strip()
        if in_comment:
            comment_lines.add(i)
            if "-->" in stripped:
                in_comment = False
            continue
        if stripped.startswith("<!--"):
            comment_lines.add(i)
            comments.append((i, stripped[4:].split("-->")[0].strip()[:60]))
            in_comment = "-->" not in stripped
            continue
        if stripped.startswith("<style"):
            opens.append((i, "style", ""))
            continue
        m = slide_open(line)
        if m:
            opens.append((i, "slide", m.group(1).strip()))
    if not any(kind == "slide" for _, kind, _ in opens):
        return []

    # A slide's block starts at the comment run (blank lines between included) above it.
    starts: list[int] = []
    for n, (i, kind, _) in enumerate(opens):
        start = i
        if kind == "slide":
            floor = opens[n - 1][0] + 1 if n else 0
            j = i - 1
            while j >= floor and (j in comment_lines or not lines[j].strip()):
                j -= 1
            start = j + 1
            while start < i and not lines[start].strip():
                start += 1
        starts.append(start)

    entries: list[dict[str, Any]] = []
    for n, (i, kind, classes) in enumerate(opens):
        start, end = starts[n], (starts[n + 1] - 1 if n + 1 < len(opens) else len(lines) - 1)
        if kind == "style":
            entries.append({"line": i + 1, "start": start + 1, "end": end + 1, "kind": "style",
                            "text": ":root tokens + CSS"})
            continue
        inside = [text for at, text in comments if start <= at <= end]
        entries.append({
            "line": i + 1,
            "start": start + 1,
            "end": end + 1,
            "kind": "slide",
            "classes": classes,
            "comment": " | ".join(inside) or None,
            "text": first_text(i + 1),
        })
    return entries


def _find_style_in_dirs(name: str, styles_dirs: list[Path]) -> Path | None:
    """Search for a style HTML by name across the given directories.

    Returns the first existing path, or None if not found.
    """
    filename = name if name.endswith(".html") else name + ".html"
    for d in styles_dirs:
        candidate = d / filename
        if candidate.exists():
            return candidate
    return None


def read_style_htmls(names: Iterable[str], styles_dirs: list[Path] | None = None) -> dict[str, str]:
    """Read style documents by name: name → HTML, first directory wins.

    ``styles_dirs`` defaults to :func:`get_styles_dirs` (user styles shadow bundled ones).
    Any name the local store can save is read (see :func:`is_style_name`); names that would
    leave a styles directory and names found in no directory are left out.
    """
    from sdpm.knowledge.reference import is_style_name

    dirs = get_styles_dirs() if styles_dirs is None else styles_dirs
    found: dict[str, str] = {}
    for name in names:
        if not is_style_name(name) or name in found:
            continue
        path = _find_style_in_dirs(name, dirs)
        if path is not None:
            found[name] = path.read_text(encoding="utf-8")
    return found


def _find_template_in_dirs(name: str, templates_dirs: list[Path]) -> Path | None:
    """Search for a template by name across the given directories.

    Returns the first existing path, or None if not found.
    """
    filename = name if name.endswith(".pptx") else name + ".pptx"
    for d in templates_dirs:
        candidate = d / filename
        if candidate.exists():
            return candidate
    return None


def _resolve_template(
    data: dict,
    input_path: str | Path | None,
    templates_dirs: list[Path],
) -> tuple[Path, bool]:
    """Resolve template path from presentation data.

    Returns (template_path, custom_template) or raises FileNotFoundError.
    """
    if data.get("template"):
        if input_path:
            p = Path(input_path)
            base_dir = p if p.is_dir() else p.parent
        else:
            base_dir = Path(".")
        template = base_dir / data["template"]
        if template.exists():
            return template, True
        found = _find_template_in_dirs(data["template"], templates_dirs)
        if found is not None:
            return found, True
    raise FileNotFoundError('No template specified. Set "template" in presentation JSON.')


def _get_output_base_dir() -> Path:
    """Deck root shared by every local surface (CLI, both local MCP servers, Local Web UI).

    Order: $SDPM_DECK_ROOT → $SDPM_OUTPUT_DIR → ``output_dir`` in config.json (``~``
    expanded; missing or empty means ~/Documents/SDPM-Presentations). If config.json cannot
    be read, ~/Documents/SDPM-Presentations is used, except on WSL, where the Windows
    Documents folder is used. web-ui/src/lib/local/deck-paths.ts ``resolveDeckRoot`` follows
    the same order without the WSL case (the Web UI uses ~/Documents/SDPM-Presentations there),
    and servers/local/sdpm_command.py ``deck_root`` (``sdpm open``) follows the Web UI's.
    """
    for name in ("SDPM_DECK_ROOT", "SDPM_OUTPUT_DIR"):
        env_dir = os.environ.get(name)
        if env_dir:
            return Path(env_dir)
    try:
        from sdpm.config import get_output_dir

        return get_output_dir()
    except Exception:
        pass
    from sdpm.engine.preview.backend import _is_wsl

    if _is_wsl():
        import subprocess

        try:
            result = subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
                [
                    "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe",
                    "-Command",
                    "[Environment]::GetFolderPath('MyDocuments')",
                ],
                capture_output=True,
                timeout=10,
            )
            win_path = result.stdout.decode("cp932", errors="replace").strip()
            if win_path:
                wsl = subprocess.run(["wslpath", win_path], capture_output=True, text=True)  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
                if wsl.returncode == 0:
                    return Path(wsl.stdout.strip()) / "SDPM-Presentations"
        except Exception:
            pass
    return Path.home() / "Documents" / "SDPM-Presentations"


def init(
    name: str,
    output_dir: str | Path | None = None,
    output_format: str = "pptx",
) -> dict[str, Any]:
    """Initialize a presentation workspace.

    Creates output directory with deck.json, slides/, and specs/.

    Args:
        name: Presentation name (used in directory name).
        output_dir: Explicit output directory. Auto-generated if None.
        output_format: "pptx" (default) or "html". deck.json gets
            ``"outputFormat": "html"`` only for HTML decks.

    Returns:
        Dict with output_dir, deck_json, workspace.

    Raises:
        ValueError: output_format is neither "pptx" nor "html", or ``name`` contains a path
            separator while ``output_dir`` is None (nothing is created). The deck folder is
            ``<deck root>/<timestamp>-<name>``, one level under the deck root.
    """
    from sdpm.engine.schema import new_deck_json
    from sdpm.utils.io import write_json

    deck_data: dict[str, Any] = new_deck_json(output_format)

    if output_dir:
        out_dir = Path(output_dir).expanduser()
    else:
        if "/" in name or "\\" in name:
            raise ValueError(
                f"name is the deck's folder name, without a path: {name!r}. "
                f"The deck is created as <timestamp>-<name> in {_get_output_base_dir()}."
            )
        ts = datetime.now().strftime("%Y%m%d-%H%M")
        dir_name = f"{ts}-{name}" if name else ts
        out_dir = _get_output_base_dir() / dir_name
    out_dir.mkdir(parents=True, exist_ok=True)

    deck_json = out_dir / "deck.json"
    write_json(deck_json, deck_data, suffix="\n")

    (out_dir / "slides").mkdir(exist_ok=True)
    specs_dir = out_dir / "specs"
    specs_dir.mkdir(exist_ok=True)
    spec_files = ("brief.md", "outline.md")
    for spec_name in spec_files:
        (specs_dir / spec_name).touch()

    return {
        "output_dir": str(out_dir),
        "deck_json": str(deck_json),
        "workspace": ["deck.json", "slides/"] + [f"specs/{s}" for s in spec_files],
    }


@dataclass
class BuildConfig:
    """Resolved configuration for PPTX build."""

    template_path: Path
    custom_template: bool
    fonts: dict
    default_text_color: str
    slides: list[dict] = field(default_factory=list)  # override解決済み
    base_dir: Path = field(default_factory=lambda: Path("."))
    warnings: list[str] = field(default_factory=list)
    lint_diagnostics: list = field(default_factory=list)
    auto_spacing: bool = True  # deck.json "autoSpacing"; False for imported decks
    default_background: str | None = None  # deck.json "defaultBackground"; None keeps template ground
    animations_enabled: bool = False
    transitions_enabled: bool = False
    title: str | None = None  # deck.json "title" -> dc:title; None falls back to the first slide's title
    language: str | None = None  # deck.json "language" -> dc:language (BCP 47, e.g. "en-US")
    speaker_notes: str = "pptx"  # deck.json "speakerNotes": pptx | markdown (sdpm.engine.schema.SPEAKER_NOTES)


def _assemble_slides_from_dir(
    deck_dir: Path,
    only_slugs: set[str] | None = None,
    slide_texts: Mapping[str, str] | None = None,
) -> tuple[dict, list[dict]]:
    """Assemble presentation dict from deck.json + outline.md + slides/*.json.

    Args:
        deck_dir: Directory containing deck.json, specs/outline.md, slides/*.
        only_slugs: When set, include only the specified slugs (preserving
            outline order). None means include all.
        slide_texts: ``_read_slide_texts`` of the deck, read once by the caller: the
            slides come from it instead of outline.md and slides/.

    Returns:
        (deck_meta, slides) where deck_meta has template/fonts/defaultTextColor
        and slides is the ordered list from outline.md.
    """
    import json

    from sdpm.utils.io import read_json

    deck_json = deck_dir / "deck.json"
    if not deck_json.exists():
        raise FileNotFoundError(f"deck.json not found in {deck_dir}")
    deck_meta = read_json(deck_json)

    texts = _read_slide_texts(deck_dir) if slide_texts is None else slide_texts
    slides: list[dict] = []
    for slug, text in texts.items():
        if only_slugs is not None and slug not in only_slugs:
            continue
        slide = json.loads(text)
        slide.setdefault("id", slug)
        slides.append(slide)

    return deck_meta, slides


def _read_slide_texts(deck_dir: Path) -> dict[str, str]:
    """``slides/<slug>.json`` text by slug, in outline order; slides without a file are
    skipped. One read of the deck's slides that several builds can share."""
    texts: dict[str, str] = {}
    for slug in parse_outline_slugs(deck_dir / "specs" / "outline.md"):
        try:
            texts[slug] = (deck_dir / "slides" / f"{slug}.json").read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
    return texts


def check_specs(
    deck_dir: str | Path,
    assigned_slugs: list[str] | None = None,
) -> dict:
    """Validate a deck workspace's deck.json and specs/outline.md."""
    import json

    from sdpm.engine.schema import validate_specs

    deck_path = Path(deck_dir)
    deck_json_path = deck_path / "deck.json"
    outline_path = deck_path / "specs" / "outline.md"
    errors: list[str] = []

    if not deck_json_path.is_file():
        errors.append("deck.json is missing")
    if not outline_path.is_file():
        errors.append("specs/outline.md is missing")
    if errors:
        return {"ok": False, "errors": errors, "warnings": [], "slugs": []}

    try:
        deck_json = json.loads(deck_json_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {
            "ok": False,
            "errors": ["deck.json is invalid JSON"],
            "warnings": [],
            "slugs": [],
        }
    if not isinstance(deck_json, dict):
        return {
            "ok": False,
            "errors": ["deck.json must contain an object"],
            "warnings": [],
            "slugs": [],
        }

    try:
        outline_text = outline_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return {
            "ok": False,
            "errors": ["specs/outline.md is not valid UTF-8"],
            "warnings": [],
            "slugs": [],
        }
    return validate_specs(deck_json, outline_text, assigned_slugs)


def parse_outline_slugs(outline_path: Path) -> list[str]:
    """Parse outline.md and return ordered list of slugs.

    Format: ``- [slug] Message text``

    Args:
        outline_path: Path to outline.md.

    Returns:
        List of slug strings in document order.
    """
    from sdpm.engine.schema import parse_outline_text

    if not outline_path.exists():
        return []
    return parse_outline_text(outline_path.read_text(encoding="utf-8"))


def _resolve_config(
    json_path: str | Path,
    only_slugs: set[str] | None = None,
    animation_mode: str = "inherit",
    transition_mode: str = "inherit",
    slide_texts: Mapping[str, str] | None = None,
) -> BuildConfig:
    """Resolve template, fonts, icons, overrides from JSON or directory.

    Accepts either a presentation.json file path (legacy) or a directory
    containing deck.json + specs/outline.md + slides/*.json (new format).

    Args:
        json_path: Path to presentation.json or deck directory.
        only_slugs: When set, include only the specified slugs in the build.
        animation_mode: inherit, on, or off; overrides deck.json animations.enabled.
        transition_mode: inherit, on, or off; overrides deck.json transitions.enabled.
        slide_texts: A directory's slides as already read (``_assemble_slides_from_dir``).

    Raises FileNotFoundError, ValueError on missing template/icons.
    """
    from sdpm.engine.builder import expand_includes, resolve_override, validate_icons_in_json
    from sdpm.engine.timing import normalize_mode
    from sdpm.utils.io import read_json

    # Both overrides are validated before anything is read or built, so an
    # invalid mode names its argument instead of surfacing later as a
    # template or lint error (design: Error Handling).
    animation_mode = normalize_mode(animation_mode, "animation_mode")
    transition_mode = normalize_mode(transition_mode, "transition_mode")

    input_path = Path(json_path)
    if not input_path.exists():
        raise FileNotFoundError(f"Not found: {json_path}")

    # Directory input: deck.json + slides/*.json
    if input_path.is_dir():
        deck_meta, slides = _assemble_slides_from_dir(input_path, only_slugs=only_slugs,
                                                     slide_texts=slide_texts)
        data = {**deck_meta, "slides": slides}
        base_dir = input_path
    else:
        data = read_json(input_path)
        base_dir = input_path.parent

    templates_dirs = get_templates_dirs()
    warnings: list[str] = []

    template_file, custom = _resolve_template(data, str(input_path), templates_dirs)

    # Where the speaker notes go; an invalid value stops the build (no silent default)
    from sdpm.engine.schema import deck_speaker_notes

    speaker_notes = deck_speaker_notes(data)

    # Auto-fill fonts
    from sdpm.engine.analyzer import extract_fonts as _extract_fonts
    from sdpm.engine.analyzer import _extract_theme_colors_raw

    fonts = data.get("fonts")
    if not fonts or not fonts.get("fullwidth"):
        fonts = _extract_fonts(template_file)
        warnings.append("fonts auto-detected from template")

    # Auto-fill defaultTextColor
    dtc = data.get("defaultTextColor")
    if not dtc:
        _, is_dark = _extract_theme_colors_raw(template_file)
        dtc = "#FFFFFF" if is_dark else "#333333"
        warnings.append(f"defaultTextColor auto-set to {dtc}")

    # slideSize validation — compare deck.json cache with template reality
    from pptx import Presentation as _Prs
    from sdpm.engine import slide_size_px as _slide_size_px

    _prs = _Prs(str(template_file))
    actual_size = _slide_size_px(int(_prs.slide_width), int(_prs.slide_height))

    deck_slide_size = data.get("slideSize")
    if deck_slide_size:
        cached = (deck_slide_size.get("width"), deck_slide_size.get("height"))
        if cached != actual_size:
            warnings.append(
                f"slideSize mismatch: deck.json has {dict(deck_slide_size)}, "
                f'template actual is {{"width": {actual_size[0]}, "height": {actual_size[1]}}}. '
                f"Please update deck.json slideSize."
            )

    # Height boundary warning (moved from lint — requires template reality)
    actual_height = actual_size[1]
    for si, slide in enumerate(data.get("slides", []), 1):
        for ei, elem in enumerate(slide.get("elements", []), 1):
            ey = elem.get("y")
            eh = elem.get("height")
            if isinstance(ey, (int, float)) and isinstance(eh, (int, float)):
                if ey + eh > actual_height:
                    warnings.append(
                        f"slide {si} element {ei}: y({ey}) + height({eh}) = {ey + eh} "
                        f"exceeds slide height {actual_height}."
                    )

    # Lint
    from sdpm.engine.schema.lint import lint as lint_slides

    # Motion is validated after the overrides are resolved, below: an effect may
    # target an element its slide inherits rather than declares, and on the
    # unresolved form that reads as unknown-animation-target.
    lint_diagnostics = lint_slides(data, include_motion=False)

    # Validate icons
    missing = validate_icons_in_json(data)
    if missing:
        raise ValueError(f"Missing assets ({len(missing)}): {', '.join(sorted(missing)[:10])}")

    # Token discipline: fontSize must come from --fs-* tokens in active style
    from sdpm.engine.checks import (
        check_font_size_tokens,
        check_includes,
        check_inline_color_tokens,
        check_morph_pairing,
        check_overlay_textbox,
        check_text_build,
    )

    fs_warnings = check_font_size_tokens(data, input_path)
    warnings.extend(fs_warnings)

    # Inline colours ({{#RRGGBB:...}}) must come from the style's colour tokens
    color_warnings = check_inline_color_tokens(data, input_path)
    warnings.extend(color_warnings)

    # Overlay textbox: textbox stacked on a shape with the same bounding box
    overlay_warnings = check_overlay_textbox(data)
    warnings.extend(overlay_warnings)

    # Include references: a missing/empty include silently drops its content.
    include_warnings = check_includes(data, base_dir)
    warnings.extend(include_warnings)

    # Resolved before the two motion checks below, because both describe what
    # the build will write and neither writes anything when its switch is off.
    # They used to run unconditionally, so a deck built as a still was told
    # about text builds and unpaired morph identities it was not going to get.
    from sdpm.engine.timing import resolve_enabled

    animations_enabled = resolve_enabled(data, "animations", animation_mode)
    transitions_enabled = resolve_enabled(data, "transitions", transition_mode)

    # Text builds whose sequence/level pair cannot survive a round-trip. Unlike
    # the morph check this is slide-local, so it runs for a partial build too:
    # a composer verifying its own slides can see its own text build, and
    # nothing about the answer depends on a neighbouring slide.
    if animations_enabled:
        warnings.extend(check_text_build(data))

    # Morph identities that pair with nothing on the adjacent slide. The only
    # morph rule that has to be deck-level: every other one is checked within a
    # slide, and the half that parallel composition breaks lives in the next
    # file. Returns immediately for a deck that names no morph identity, which
    # is the ordinary case.
    #
    # Skipped for a partial build, and that is not a weakening — it is the same
    # rule applied honestly. `only_slugs` means the neighbouring slide is not in
    # `data` at all, so every morphId would read as unpaired and a composer
    # verifying its own slides would be told its correct deck is broken. The
    # check belongs to the assembly that can see both halves.
    #
    # Morph is a transition, so it is also skipped when transitions are off.
    if only_slugs is None and transitions_enabled:
        warnings.extend(check_morph_pairing(data))

    # Resolve overrides
    slides = data.get("slides", [])
    id_map = {}
    for s in slides:
        if "id" in s:
            id_map[s["id"]] = s
    resolved_slides = [resolve_override(s, id_map) for s in slides]
    # Each resolved slide's index in `data["slides"]`, which is what `lint`
    # numbers diagnostics by. The filter below can drop slides, and renumbering
    # the survivors from zero put two numberings in one diagnostics list.
    slide_numbers = list(range(len(resolved_slides)))

    # Filter by only_slugs for legacy JSON path (directory path already filtered)
    if only_slugs is not None and not input_path.is_dir():
        kept = [
            (number, slide)
            for number, slide in zip(slide_numbers, resolved_slides)
            if slide.get("id") in only_slugs
        ]
        slide_numbers = [number for number, _ in kept]
        resolved_slides = [slide for _, slide in kept]

    # Now that an inherited element is actually present on the slide that uses
    # it, an effect targeting one is no longer an unknown target. Includes are
    # expanded here too: the suppression inside `validate_slide_motion` exists
    # for the standalone linter, which cannot read an include, and leaving it in
    # force on the build path meant a misspelled target on a slide with any
    # include got no diagnostic at all.
    from sdpm.engine.schema.lint import lint_motion

    lint_slides_resolved = []
    for slide in resolved_slides:
        expanded = dict(slide)
        expanded["elements"] = expand_includes(slide.get("elements"), base_dir)
        expanded.pop("override", None)
        lint_slides_resolved.append(expanded)
    # Same reasoning as the two checks above, applied per key. The group-child
    # finding says "no effect can target it", and each identity key is reachable
    # by exactly one kind of effect — `id` by an animation, `morphId` by a morph
    # transition — so each is gated on its own switch rather than on both being
    # off. A deck built with animations off was still being told about a nested
    # `id` that no animation would have targeted anyway. The invalid-JSON rules
    # still report either way: a malformed timeline is wrong whether or not this
    # build writes it.
    motion_diagnostics = lint_motion(
        lint_slides_resolved,
        numbers=slide_numbers,
        identity_keys=[
            key for key, reachable in (
                ("id", animations_enabled), ("morphId", transitions_enabled),
            ) if reachable
        ],
    )
    lint_diagnostics = lint_diagnostics + motion_diagnostics

    return BuildConfig(
        template_path=template_file,
        custom_template=custom,
        fonts=fonts,
        default_text_color=dtc,
        slides=resolved_slides,
        base_dir=base_dir,
        warnings=warnings,
        lint_diagnostics=lint_diagnostics,
        auto_spacing=data.get("autoSpacing", True),
        default_background=data.get("defaultBackground") or None,
        animations_enabled=animations_enabled,
        transitions_enabled=transitions_enabled,
        title=data.get("title") or None,
        language=data.get("language") or None,
        speaker_notes=speaker_notes,
    )


def _build(config: BuildConfig, output_path: Path) -> tuple[Path, list, list[str]]:
    """Build PPTX from resolved config. Returns (output path, invalid_layouts, the font
    families the built deck names: ``preview.fonts.named_fonts``)."""
    from sdpm.engine.builder import PPTXBuilder
    from sdpm.engine.preview.fonts import named_fonts

    builder = PPTXBuilder(
        config.template_path,
        custom_template=config.custom_template,
        fonts=config.fonts,
        base_dir=config.base_dir,
        default_text_color=config.default_text_color,
        auto_spacing=config.auto_spacing,
        default_background=config.default_background,
        animations_enabled=config.animations_enabled,
        transitions_enabled=config.transitions_enabled,
        write_notes=config.speaker_notes == "pptx",
    )
    for s in config.slides:
        builder.add_slide(s)
    builder.save(output_path, title=config.title, language=config.language)
    # What an element could not do as written goes out with the build's other warnings.
    builder.check_blocks()
    config.warnings.extend(w for w in builder.build_warnings if w not in config.warnings)
    return output_path, builder.invalid_layouts, named_fonts(builder.prs)


def _notes_markdown_path(output_path: Path) -> Path:
    """Where ``speakerNotes: "markdown"`` writes the speaker notes: ``<output stem>.notes.md``
    next to the .pptx (``output.pptx`` -> ``output.notes.md``)."""
    return output_path.with_name(f"{output_path.stem}.notes.md")


def generate(
    json_path: str | Path,
    output_path: str | Path | None = None,
    only_slugs: set[str] | None = None,
    animation_mode: str = "inherit",
    transition_mode: str = "inherit",
    *,
    include_checks: bool = False,
    slide_texts: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Generate PPTX from JSON.

    Includes: template resolution, icon validation, build, check_layout_imbalance, and
    whether this machine has the fonts the deck names (``preview.fonts``).

    Args:
        json_path: Path to the slides JSON file.
        output_path: Output .pptx path. Auto-generated if None.
        only_slugs: When set, build only the specified slugs (for iso.pptx).
        animation_mode: inherit, on, or off; overrides deck.json animations.enabled.
        transition_mode: inherit, on, or off; overrides deck.json transitions.enabled.
            Each mode is independent of the other; a caller value overrides the
            deck switch and never rewrites deck.json.
        include_checks: Also return the layout checks as data, ``checks``:
            ``{"layout_bias": [{slide, layout, bbox, offset, direction}],
            "invalid_layouts": [{slug, attempted, used, available}],
            "fonts": [the font families the deck names]}``; the layout bias and font
            lines are then left out of ``warnings``, and the machine is not asked which
            of the fonts it has: the caller does that (``preview.fonts.check_fonts``)
            when it has somewhere to report the answer. A partial build
            (``only_slugs``) has no ``fonts``: it names a part of what the full build
            names.
        slide_texts: For a deck directory, its slide JSON text by slug in outline
            order, as the caller read it once; outline.md and slides/ are not read.

    Returns:
        Dict with output_path, slide_count, slides summary, warnings. With deck.json
        ``"speakerNotes": "markdown"`` and a full build (``only_slugs`` None), also
        ``notes_path``: the Markdown file holding the speaker notes that were left
        out of the .pptx (``<output stem>.notes.md`` next to it).

    Raises:
        ValueError: If animation_mode or transition_mode is not inherit, on, or
            off — raised before any build work happens.
    """
    from sdpm.engine.preview import check_layout_imbalance_data
    from sdpm.engine.timing import normalize_mode

    animation_mode = normalize_mode(animation_mode, "animation_mode")
    transition_mode = normalize_mode(transition_mode, "transition_mode")

    config = _resolve_config(
        json_path,
        only_slugs=only_slugs,
        animation_mode=animation_mode,
        transition_mode=transition_mode,
        slide_texts=slide_texts,
    )

    # Output path
    input_path = Path(json_path)
    if not output_path:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        p = input_path.with_suffix(".pptx")
        out = p.with_stem(f"{p.stem}_{ts}")
    else:
        out = Path(output_path)

    _, invalid_layouts, named = _build(config, out)

    if only_slugs is None and not include_checks:
        from sdpm.engine.preview.fonts import check_fonts, font_warnings

        config.warnings.extend(font_warnings(check_fonts(named)))

    # "markdown": the notes stay out of the .pptx and go to a Markdown file beside it.
    # A partial build (only_slugs, e.g. iso.pptx) does not write one: it would hold
    # only the rebuilt slides and overwrite nothing useful.
    notes_path: Path | None = None
    if only_slugs is None:
        if config.speaker_notes == "markdown":
            from sdpm.engine.notes import speaker_notes_markdown

            notes_path = _notes_markdown_path(out)
            notes_path.write_text(speaker_notes_markdown(config.slides, title=config.title), encoding="utf-8")
        else:
            # A notes file from an earlier "markdown" build must not outlive the
            # switch back to "pptx": the notes now live in the .pptx itself.
            stale = _notes_markdown_path(out)
            if stale.is_file():
                stale.unlink()

    imbalance = check_layout_imbalance_data(out, config.slides)
    if imbalance and not include_checks:
        for a in imbalance:
            config.warnings.append(f"page{a['slide']:02d} ({a['layout']}) offset: {a['offset']} ({a['direction']})")

    # Summary
    from sdpm.utils.deck_summary import extract_slide_title

    summary = []
    for i, s in enumerate(config.slides, 1):
        # A title set through ``placeholders`` is still a title: the guides build
        # slides that way, and the .pptx carries it.
        summary.append(f"page{i:02d} - {extract_slide_title(s) or '(no title)'}")

    # Slides whose motion actually reached the package. The ordinary preview
    # draws every element where it is authored, so it cannot show build order:
    # an element revealed too early, never revealed, or hidden at the end of its
    # own build all look correct in it. The caller is told to look at the
    # storyboard instead, and told here rather than in a guide because this is
    # the output an author already reads.
    # Counted as "what the storyboard can show", which is object animation and
    # nothing else. A transition is between slides and has no build order, so a
    # transition-only deck used to be pointed at a storyboard that could not
    # show it; and a slide whose timing was preserved raw carries build order
    # just as much as a semantic one, but was not counted at all.
    animated_slides = sum(
        1 for s in config.slides
        if config.animations_enabled and (s.get("animations") or s.get("_rawTiming"))
    )

    result: dict[str, Any] = {
        "output_path": str(out),
        "slide_count": len(config.slides),
        "slides": summary,
        "warnings": config.warnings,
        "animated_slides": animated_slides,
    }
    if notes_path is not None:
        result["notes_path"] = str(notes_path)
    if invalid_layouts:
        result["invalid_layouts"] = [
            {"slug": e["slug"], "attempted": e["attempted"], "used": e["used"]} for e in invalid_layouts
        ]
    if config.lint_diagnostics:
        result["errors"] = {"lintDiagnostics": config.lint_diagnostics}
    if include_checks:
        result["checks"] = {"layout_bias": imbalance, "invalid_layouts": [dict(e) for e in invalid_layouts]}
        if only_slugs is None:
            result["checks"]["fonts"] = named
    return result


# ── HTML decks ───────────────────────────────────────────────────────────


def _chrome_placeholder_keys(template_path: Path, info: dict) -> set[str]:
    """idx keys of the template's date / footer / slide-number placeholders.

    Keys that some layout uses for a content placeholder are left out, so a
    content ``data-ph`` is never mistaken for chrome.
    """
    from pptx import Presentation

    from sdpm.engine.html.textstyle import placeholder_type

    prs = Presentation(str(template_path))
    keys = {
        str(ph.placeholder_format.idx)
        for layout in prs.slide_masters[0].slide_layouts
        for ph in layout.placeholders
        if placeholder_type(ph._element) in ("dt", "ftr", "sldNum")
    }
    content = {ph["key"] for layout in info.get("layouts", []) for ph in layout.get("placeholders", [])}
    return keys - content


def _outline_title(outline_path: Path) -> str | None:
    if not outline_path.is_file():
        return None
    for line in outline_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:].strip() or None
    return None


def _html_lang(value: Any) -> str | None:
    """``deck.json``'s ``language`` as ``<html lang>`` takes it, or None.

    Nothing validates ``deck.json`` on the way in — an agent or a person writes it — and the
    assembler hands this straight to ``html.escape``, which calls ``.replace`` on it. So
    ``"language": 5`` raised ``AttributeError: 'int' object has no attribute 'replace'`` out
    of ``generate_html``, naming neither the file nor the key.

    A value that is not a non-empty string leaves the attribute off, which is what a deck
    with no language already does. Refusing the build instead would belong in the deck-JSON
    check, not here, where the only question is what to write into the tag.
    """
    return value if isinstance(value, str) and value else None


def _generate_html(
    deck_dir: Path,
    output_path: Path,
    template_cache: str | Path | None = None,
    check_slides: list[str] | None = None,
    previews_root: Path | None = None,
) -> tuple[dict[str, Any], list[tuple[str | None, str]]]:
    """generate_html body; also returns ``(slug or None, warning)`` pairs for filtering.

    ``previews_root`` (default ``deck_dir``) is where ``preview/`` is written."""
    from sdpm.engine.html import browser_check
    from sdpm.engine.html.assemble import assemble_deck, parse_slide
    from sdpm.engine.html.check import (
        DECK_CSS_SLUG,
        check_deck_css,
        check_html_font_sizes,
        check_slide_html,
    )
    from sdpm.engine.html.template import load_template_html
    from sdpm.engine.schema import deck_output_format
    from sdpm.utils.io import read_json

    deck_json = deck_dir / "deck.json"
    if not deck_json.is_file():
        raise FileNotFoundError(f"deck.json not found in {deck_dir}")
    deck_meta = read_json(deck_json)
    if deck_output_format(deck_meta) != "html":
        raise ValueError(
            f"{deck_dir} is a PPTX deck (deck.json has no \"outputFormat\": \"html\"); "
            "build it with generate_pptx")

    template_path, _ = _resolve_template(deck_meta, deck_dir, get_templates_dirs())
    template = load_template_html(template_path, cache_root=template_cache)
    layouts = {layout["name"] for layout in template.info.get("layouts", [])}
    placeholders = {
        layout["name"]: {key for ph in layout.get("placeholders", []) for key in (ph["key"], *ph.get("aliases", []))}
        for layout in template.info.get("layouts", [])
    }
    chrome_keys = _chrome_placeholder_keys(template_path, template.info)

    outline_path = deck_dir / "specs" / "outline.md"
    slugs = parse_outline_slugs(outline_path)
    tagged: list[tuple[str | None, str]] = []
    texts: dict[str, str] = {}
    for slug in slugs:
        path = deck_dir / "slides" / f"{slug}.html"
        if not path.is_file():
            tagged.append((slug, f"slides/{slug}.html missing — skipped"))
            continue
        texts[slug] = path.read_text(encoding="utf-8")

    art_path = deck_dir / "specs" / "art-direction.html"
    art_html = art_path.read_text(encoding="utf-8") if art_path.is_file() else ""
    deck_css_path = deck_dir / "deck.css"
    deck_css = deck_css_path.read_text(encoding="utf-8") if deck_css_path.is_file() else None

    diagnostics: list[dict] = []
    for slug, text in texts.items():
        diagnostics.extend(check_slide_html(slug, text, layouts=layouts, chrome_keys=chrome_keys,
                                            placeholders=placeholders))
    diagnostics.extend(check_html_font_sizes(texts, art_path))
    if deck_css is not None:
        diagnostics.extend(check_deck_css(deck_css, art_path))
    order = {slug: i for i, slug in enumerate(slugs)}
    diagnostics.sort(key=lambda d: order.get(d["slug"], -1))  # deck.css first, then deck order

    assembled = assemble_deck(
        slides=list(texts.items()),
        template=template,
        art_direction_html=art_html,
        default_background=deck_meta.get("defaultBackground") or None,
        default_text_color=deck_meta.get("defaultTextColor") or None,
        title=_outline_title(outline_path) or deck_dir.name,
        deck_dir=deck_dir,
        deck_css=deck_css,
        auto_spacing=deck_meta.get("autoSpacing", True),
        # The browser's line breaking keys off <html lang>, the way PowerPoint's keys off a
        # run's language (engine/builder/formatting.py). deck.json's `language` is the deck's
        # own answer, so the HTML build takes it rather than leaving the attribute off.
        # Guarded because nothing validates deck.json on the way in: `"language": 5` reached
        # `html.escape` and raised `AttributeError: 'int' object has no attribute 'replace'`,
        # which names neither the file nor the key. A value that is not a string leaves the
        # attribute off, the same as no language at all. The PPTX path does not need this —
        # python-pptx stores a non-string as its repr.
        lang=_html_lang(deck_meta.get("language")),
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(assembled.html, encoding="utf-8", newline="\n")
    previews = _write_html_previews(previews_root or deck_dir, assembled.previews)

    built = assembled.slugs
    wanted = set(check_slides or [])
    check_set = [slug for slug in built if slug in wanted]
    png_dir = (previews_root or deck_dir) / "preview" / "png"
    _remove_stale_pngs(png_dir, set(check_set), set(built))
    browser = None
    if check_set:
        slide_size = template.info.get("slideSize") or {}
        slide_layouts = {}
        for slug in check_set:
            section = parse_slide(texts[slug]).section
            slide_layouts[slug] = (section.get("data-layout") if section is not None else None) or ""
        browser = browser_check.check_deck(
            output_path, check_set,
            slide_size=(slide_size.get("width", 1920), slide_size.get("height", 1080)),
            line_map=assembled.line_map,
            layouts=slide_layouts,
            decorations={layout["name"]: layout.get("decorations") or []
                         for layout in template.info.get("layouts", [])},
            png_dir=png_dir,
        )
        for slug in check_set:
            diagnostics.extend(browser["findings"].get(slug, []))
        diagnostics.extend({key: e[key] for key in ("slug", "rule", "message")}
                           for e in browser["errors"] if e["slug"] is not None)
        diagnostics.sort(key=lambda d: order.get(d["slug"], -1))

    for d in diagnostics:
        label = "deck.css" if d["slug"] == DECK_CSS_SLUG else d["slug"]
        tagged.append((None if d["slug"] == DECK_CSS_SLUG else d["slug"], f"{label}: {d['message']}"))
    for warning in assembled.warnings:
        head = warning.split(":", 1)[0]
        tagged.append((head if head in texts else None, warning))
    for err in (browser or {}).get("errors", []):
        if err["slug"] is None:
            message = err["message"]
            if err.get("line") is not None:
                message = message.replace("JS error:", f"JS error (line {err['line']}):", 1)
            tagged.append((None, f"output.html: {message}"))
    if browser is not None and browser.get("note"):
        # A check that was skipped or did not finish says so with the other warnings,
        # so an agent never reads its absence as "no layout issues / no JS errors".
        tagged.append((None, f"output.html: {browser['note']}"))

    result: dict[str, Any] = {
        "output_path": str(output_path),
        "bytes": assembled.bytes,
        "slide_count": len(built),
        "slides": [f"page{i:02d} - {slug}" for i, slug in enumerate(built, 1)],
        "layouts_used": assembled.layouts_used,
        "warnings": [text for _, text in tagged],
        "diagnostics": diagnostics,
        "previews": previews,
        "libraries": assembled.libraries,
        "script_external": [{"slug": d["slug"], "kinds": d["kinds"]}
                            for d in diagnostics if d["rule"] == "script-external"],
    }
    if template.decorations_status is not None:
        result["decorations"] = template.decorations_status
    if browser is not None:
        result["browser_check"] = {key: browser[key] for key in
                                   ("status", "browser", "seconds", "slides", "note", "timings", "network_blocked",
                                    "blocked_requests")
                                   if key in browser}
        result["preview_files"] = [browser["pngs"][slug] for slug in built if slug in browser["pngs"]]
    return result, tagged


def _remove_stale_pngs(png_dir: Path, checked: set[str], built: set[str]) -> None:
    """Delete ``preview/png/<slug>.png`` of the slides about to be checked and of slides
    no longer built, so a failed check never leaves an old PNG behind."""
    if not png_dir.is_dir():
        return
    for png in png_dir.glob("*.png"):
        if png.stem in checked or png.stem not in built:
            png.unlink(missing_ok=True)


def _write_html_previews(deck_dir: Path, previews: dict[str, str]) -> dict[str, str]:
    """Write ``preview/<slug>.html`` per slide; remove the ones of slides no longer built.

    PNG previews of the PPTX path are left alone. Returns ``{slug: "preview/<slug>.html"}``.
    """
    preview_dir = deck_dir / "preview"
    preview_dir.mkdir(exist_ok=True)
    for stale in preview_dir.glob("*.html"):
        if stale.stem not in previews:
            stale.unlink(missing_ok=True)
    written: dict[str, str] = {}
    for slug, text in previews.items():
        (preview_dir / f"{slug}.html").write_text(text, encoding="utf-8", newline="\n")
        written[slug] = f"preview/{slug}.html"
    return written


def generate_html(
    deck_dir: str | Path,
    output_path: str | Path | None = None,
    *,
    template_cache: str | Path | None = None,
    check_slides: list[str] | None = None,
) -> dict[str, Any]:
    """Assemble an HTML deck (deck.json ``"outputFormat": "html"``) into one offline file.

    Reads slides/<slug>.html in outline order, runs the static checks, and writes
    ``output_path`` (default ``<deck>/output.html``) plus one static document per
    built slide, ``<deck>/preview/<slug>.html`` (stale ones are removed).
    ``template_cache`` overrides the template-conversion cache directory.
    ``check_slides`` (default none) are checked in a browser
    (``sdpm.engine.html.browser_check``: layout, JS errors, PNG
    ``<deck>/preview/png/<slug>.png``); an empty set starts no browser.

    Returns:
        Dict with output_path, bytes, slide_count, slides (``pageNN - slug``),
        layouts_used, warnings (``"<slug>: …"`` / ``"deck.css: …"``), diagnostics
        (``{slug, rule, message}``), previews (``{slug: "preview/<slug>.html"}``),
        libraries (the vendored libraries embedded because a slide declares them in
        ``data-libs``, e.g. ``["echarts"]``; ``[]`` for most decks), script_external
        (``[{slug, kinds}]`` in deck order, one per slide whose script can reach outside the
        deck: the ``script-external`` diagnostics; ``[]`` for most decks) and,
        when template decorations are missing, decorations
        (``preview_unavailable``-shaped status). With check_slides, also
        browser_check (``{status, browser?, seconds?, slides?, note?, timings?, network_blocked?}``;
        status ``ok`` / ``issues`` / ``skipped`` (``SDPM_BROWSER=none`` or no Chrome or
        Edge) / ``navigated`` / ``timeout`` / ``failed``) and preview_files (PNG paths,
        deck order). Layout findings (``overlap`` / ``overflow`` / ``outside-region`` /
        ``decoration-overlap``) and JS errors (``js-error``) join diagnostics and
        warnings (``"<slug>: …"``; ``"output.html: JS error (line N): …"`` when no slide
        owns the line); a note (every status but ok / issues) is added to warnings as
        ``"output.html: <note>"``.

    Raises:
        ValueError: the deck is not an HTML deck.
        FileNotFoundError: deck.json or the template is missing.
    """
    deck_path = Path(deck_dir)
    out = Path(output_path) if output_path else deck_path / "output.html"
    result, _ = _generate_html(deck_path, out, template_cache, check_slides)
    return result


def refresh_html(
    deck_dir: str | Path,
    changed_paths: list[str] | None = None,
    measure_slides: list[str] | None = None,
    *,
    template_cache: str | Path | None = None,
    build_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Rebuild ``<deck>/output.html`` after an edit (the run_python post-processing for HTML decks).

    ``build_dir`` (default the deck) receives output.html, ``preview/<slug>.html`` and
    ``preview/png/<slug>.png`` instead, and the browser check reads that output.html;
    the deck's own outputs are left alone (the caller publishes them).

    The slides the change can alter plus measure_slides are checked in a browser (see
    generate_html), in deck order — the set PPTX decks render previews for.
    Never raises: a failure comes back as ``{"html_error": "…"}``.

    Returns:
        Dict with html (path), html_bytes, warnings (only the measure_slides' and
        deck-wide ones when measure_slides is given), affected (slugs the changed
        paths can alter), previews (``{slug: "preview/<slug>.html"}``), script_external
        (as in generate_html, for the whole deck), browser_check
        and preview_files (PNG paths) when slides were checked, and, with
        measure_slides, measure (check report) and decorations (when template
        decorations are missing). When the browser check did not run or finish
        (status other than ok / issues), measure_slides also get preview
        ``{"status": "unavailable", "reason": "browser-<status>", "note"}``.
    """
    from sdpm.engine.html.check import format_check_report, not_in_deck_message
    from sdpm.engine.schema import affected_slugs

    deck_path = Path(deck_dir)
    root = Path(build_dir) if build_dir is not None else None
    output = (root or deck_path) / "output.html"
    try:
        slugs = parse_outline_slugs(deck_path / "specs" / "outline.md")
        present = {s: {} for s in slugs if (deck_path / "slides" / f"{s}.html").is_file()}
        affected = affected_slugs(changed_paths or [], present, html=True)
        check = [s for s in present if s in set(affected) | set(measure_slides or [])]
        built, tagged = _generate_html(deck_path, output, template_cache, check, previews_root=root)
    except Exception as exc:  # reported to the agent, never raised
        return {"html_error": f"{type(exc).__name__}: {exc}"}

    result: dict[str, Any] = {
        "html": built["output_path"],
        "html_bytes": built["bytes"],
        "warnings": built["warnings"],
        "affected": affected,
        "previews": built["previews"],
        "script_external": built["script_external"],
    }
    browser = built.get("browser_check")
    if browser is not None:
        result["browser_check"] = browser
        result["preview_files"] = built["preview_files"]
    if measure_slides:
        wanted = set(measure_slides)
        missing = [s for s in dict.fromkeys(measure_slides) if s not in present]
        result["warnings"] = [text for slug, text in tagged if slug is None or slug in wanted]
        result["warnings"].extend(not_in_deck_message(s) for s in missing)
        diags = [d for d in built["diagnostics"] if d["slug"] in wanted or d["slug"] not in present]
        result["measure"] = format_check_report(diags, measure_slides, browser=browser, not_in_deck=missing)
        if browser is not None and browser["status"] not in ("ok", "issues"):
            result["preview"] = {"status": "unavailable", "reason": f"browser-{browser['status']}",
                                 "note": browser.get("note", "")}
        if built.get("decorations") is not None:
            result["decorations"] = built["decorations"]
    return result


# ── PPTX decks: run_python post-processing ───────────────────────────────


def pptx_refresh_plan(changed_paths: list[str] | None, measure_slides: list[str] | None) -> dict[str, bool]:
    """What run_python's post-processing does for a PPTX deck.

    - build:    the python-pptx build, needed by both of the others
    - artifact: the deck's PPTX follows the change (``changed_paths`` holds a
                PPTX build input, see ``is_pptx_build_input``)
    - verify:   measurement, layout bias, invalid layouts — measure_slides and
                only measure_slides. Compose and previews follow the change: every
                slide it can alter, plus measure_slides.

    Contract matrix (pinned by tests/test_run_python_semantics.py):
        no build input changed, measure=None → nothing
        build input changed,    measure=None → build + artifact
        no build input changed, measure=[..] → build + verify
        build input changed,    measure=[..] → build + artifact + verify
    """
    from sdpm.engine.schema import is_pptx_build_input

    deck_changed = any(is_pptx_build_input(p) for p in changed_paths or [])
    return {"build": deck_changed or bool(measure_slides), "artifact": deck_changed, "verify": bool(measure_slides)}


@dataclass
class PptxCompose:
    """Live-preview compose payloads of a refresh (``PptxRefresh.compose``).

    ``defs`` is None when there was nothing to compose (no SVG or no slugs); ``slides``
    maps slug → payload (``split_slide_components`` + ``sourceHash``,
    components marked ``changed`` against the previous payload); ``shortfall`` says
    LibreOffice exported fewer slides than were rendered.
    """

    defs: dict | None = None
    slides: dict[str, dict] = field(default_factory=dict)
    error: str | None = None
    shortfall: str | None = None


@dataclass
class PptxPreviews:
    """PNG previews of a refresh (``PptxRefresh.previews``).

    ``rendered`` is True when the PDF was exported and rasterised; ``files`` maps
    slug → PNG path (inside the refresh's temp dir, gone after ``close()``);
    ``missing`` lists slugs without a PNG, ``produced`` the PNG names that exist.
    """

    rendered: bool = False
    files: dict[str, Path] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    produced: list[str] = field(default_factory=list)
    error: str | None = None


class PptxRefresh:
    """What ``refresh_pptx`` built: the agent-facing result, and the render of the
    affected slides that ``compose()`` and ``previews()`` read.

    The render (a partial build of the affected slides, exported to SVG by
    LibreOffice) is made in ``refresh_pptx`` when there are measure_slides, and
    otherwise on the first ``compose()`` / ``previews()`` / ``compose_slugs``, so a
    caller can move its cost off the tool call (the remote server's background
    task). It lives in ``<deck>/_work/measure-*``; use the object as a context
    manager or call ``close()`` (idempotent) to remove it.

    Attributes:
        plan: ``pptx_refresh_plan`` of the call.
        result: what to merge into the run_python result (``merge_into``):
            ``measure`` (``format_measure_report`` text, judge findings and the fonts
            this machine does not have included, or
            ``json.dumps({"error": …})``), ``warnings`` (``{"layoutBias": [...],
            "build": [...]}``), ``errors`` (``{<slug>: {"invalidLayout", "available"}}``)
            and ``preview`` (``preview_unavailable``) — all only with measure_slides,
            for the measured slugs — and ``pptx_error`` when the full build failed.
        pptx_path: ``<deck>/output.pptx``; None when the full build failed.
        notes_path: the Markdown speaker notes the full build wrote next to it
            (deck.json ``speakerNotes`` ``"markdown"``); None otherwise.
        render_slugs: slides that get fresh compose and previews, in deck order.
        compose_slugs: render_slugs plus ``compose_also``, without slides whose layout
            fell back (an invalid layout name), in deck order. Reading it makes the render.
        render_error: why the render (partial build or SVG export) failed, if it did;
            known once the render ran.
    """

    def __init__(self, deck_dir: Path, plan: dict[str, bool]):
        self.deck_dir = deck_dir
        self.plan = plan
        self.result: dict[str, Any] = {}
        self.pptx_path: Path | None = None
        self.notes_path: Path | None = None
        self.render_slugs: list[str] = []
        self.render_error: str | None = None
        self._compose_slugs: list[str] = []
        self._slides: dict[str, dict] = {}
        self._pages: list[str] = []  # slugs of the partial build, in page order
        self._deck_input = ""  # what generate() reads: the deck dir or its presentation.json
        self._slide_texts: dict[str, str] | None = None  # the one read of slides/ both builds use
        self._targets: set[str] = set()  # render_slugs + compose_also
        self._invalid: list[dict] = []  # invalid layouts (full build, or the render without one)
        self._full_build_failed = False
        self._rendered = False
        self._closed = False
        self._work: Path | None = None
        self._pptx: Path | None = None
        self._svg: Path | None = None

    def __enter__(self) -> "PptxRefresh":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Remove the render's temp dir; no render is made after this."""
        import shutil

        self._closed = True
        if self._work is not None:
            shutil.rmtree(self._work, ignore_errors=True)
            self._work = None

    @property
    def compose_slugs(self) -> list[str]:
        self._ensure_render()
        return self._compose_slugs

    def _ensure_render(self) -> None:
        """Make the render once: partial build of ``_pages`` and its SVG export.
        A failure goes to ``render_error``; never raises."""
        import tempfile

        if self._rendered or self._closed:
            return
        self._rendered = True
        if self.render_slugs:
            from sdpm.engine.preview import get_work_dir
            from sdpm.engine.preview.backend import detect_backend

            self._work = Path(tempfile.mkdtemp(prefix="measure-", dir=get_work_dir(self.deck_dir)))
            try:
                iso = self._work / "iso.pptx"
                partial = generate(json_path=self._deck_input, output_path=str(iso),
                                   only_slugs=set(self._pages), include_checks=True,
                                   slide_texts=self._slide_texts)
                self._pptx = iso
                if self._full_build_failed:  # no full build: the render knows the invalid layouts
                    self._invalid = partial.get("checks", {}).get("invalid_layouts", [])
                backend = detect_backend()
                self._svg = backend.export_svg(iso, work_dir=self._work) if backend else None
            except Exception as exc:  # the re-render never fails the tool call
                self.render_error = str(exc)
        invalid_slugs = {e.get("slug") for e in self._invalid}
        self._compose_slugs = [s for s in self._pages if s in self._targets and s not in invalid_slugs]

    def merge_into(self, result: dict[str, Any]) -> None:
        """Add ``self.result`` to a run_python result: ``warnings`` / ``errors`` merge
        into the dicts already there (outline lint, write-time lint), the rest is set."""
        for key, value in self.result.items():
            if key in ("warnings", "errors"):
                result.setdefault(key, {}).update(value)
            else:
                result[key] = value

    def compose(self, previous: Mapping[str, dict] | None = None) -> PptxCompose:
        """Compose payloads of ``compose_slugs``; ``previous`` maps slug → the slug's
        last payload, for ``changed``. Never raises."""
        out = PptxCompose()
        self._ensure_render()
        if self._svg is None or not self.compose_slugs:
            return out
        try:
            from sdpm.engine.preview.compose import (
                count_slides,
                extract_optimized_defs,
                load_svg,
                mark_changed,
                source_hash,
                split_slide_components,
            )

            tree = load_svg(self._svg)
            n = count_slides(tree)  # + the dummy slide LibreOffice puts first
            out.defs = extract_optimized_defs(tree)
            pages = {slug: i + 1 for i, slug in enumerate(self._pages)}
            for slug in self.compose_slugs:
                if pages[slug] >= n:
                    continue
                try:
                    payload = split_slide_components(tree, pages[slug])
                    slide = self._slides.get(slug, {})
                    payload["sourceHash"] = source_hash({**slide, "id": slide.get("id", slug)})
                    prev = (previous or {}).get(slug)
                    if prev is None:
                        mark_changed(payload["components"], None)
                    else:
                        mark_changed(payload["components"], prev.get("components"),
                                     payload["sourceHash"], prev.get("sourceHash"))
                    out.slides[slug] = payload
                except Exception:  # one slide's compose never blocks the others
                    _log.warning("compose failed for slug %s", slug, exc_info=True)
            if n - 1 < len(self._pages) and len(self._pages) > 1:
                out.shortfall = (
                    f"LibreOffice exported only {n - 1} slide(s) to SVG but {len(self._pages)} "
                    f"were rendered. Upgrade LibreOffice to 25.8.6+ (macOS multi-slide SVG fix)."
                )
        except Exception as exc:
            out.error = str(exc)
        return out

    def previews(self, *, scale_to: int | None = 1280, dpi: int | None = None) -> PptxPreviews:
        """PNG of each of ``render_slugs`` (``pdftoppm -scale-to`` px wide, or ``-r dpi``).

        Nothing is rendered when LibreOffice or poppler is missing (the result's
        ``preview`` says so to measure_slides). Never raises.
        """
        import subprocess

        out = PptxPreviews()
        self._ensure_render()
        if self._pptx is None or not self._pptx.is_file() or not self.render_slugs:
            return out
        from sdpm.engine.preview.environment import preview_unavailable

        if preview_unavailable() is not None:
            return out
        try:
            from sdpm.engine.preview import export_pdf

            pdf = self._work / "slides.pdf"
            if not export_pdf(self._pptx, pdf, work_dir=self._work):
                return out
            png_dir = self._work / "pngs"
            png_dir.mkdir(exist_ok=True)
            size = ["-scale-to", str(scale_to)] if scale_to else ["-r", str(dpi or 150)]
            pages = {slug: i + 1 for i, slug in enumerate(self._pages)}
            for slug in self.render_slugs:
                page = str(pages[slug])
                stem = png_dir / f"page-{page}"
                subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
                    ["pdftoppm", "-png", *size, "-f", page, "-l", page, "-singlefile", str(pdf), str(stem)],
                    capture_output=True, text=True, timeout=120, check=False, stdin=subprocess.DEVNULL,
                )
                png = png_dir / f"page-{page}.png"
                if png.is_file():
                    out.files[slug] = png
                else:
                    out.missing.append(slug)
            out.rendered = True
            out.produced = sorted(p.name for p in png_dir.glob("*.png"))
        except Exception as exc:
            out.error = str(exc)
        return out


def _deck_slide_files(texts: Mapping[str, str]) -> dict[str, dict]:
    """Slide JSON by slug from ``_read_slide_texts``; an unreadable slide is ``{}``."""
    import json

    slides: dict[str, dict] = {}
    for slug, text in texts.items():
        try:
            data = json.loads(text)
        except ValueError:
            data = {}
        slides[slug] = data if isinstance(data, dict) else {}
    return slides


def refresh_pptx(
    deck_dir: str | Path,
    changed_paths: list[str] | None = None,
    measure_slides: list[str] | None = None,
    *,
    compose_also: Iterable[str] = (),
    output_path: str | Path | None = None,
) -> PptxRefresh:
    """Rebuild a PPTX deck after an edit (the run_python post-processing for PPTX decks).

    Per ``pptx_refresh_plan``: builds ``<deck>/output.pptx``; renders the slides the
    change can alter plus measure_slides (a partial build with their override bases,
    exported to SVG by LibreOffice); measures measure_slides on that render and
    reports their layout bias, build warnings and invalid layouts. Without
    measure_slides the render waits for the first ``compose()`` / ``previews()``.
    ``compose_also`` adds slugs to the compose set when something is rendered (the
    remote server's slides that have no compose yet). A legacy ``presentation.json``
    deck has no per-slide files and gets output.pptx only. ``output_path`` builds the
    deck there instead of ``<deck>/output.pptx`` (the Local server's private build).
    Both builds use one read of the slides, so a render and its compose payloads
    describe the same slide version. Never raises; see ``PptxRefresh``.
    """
    import json

    from sdpm.engine.schema import affected_slugs, with_override_bases

    deck = Path(deck_dir)
    refresh = PptxRefresh(deck, pptx_refresh_plan(changed_paths, measure_slides))
    if not refresh.plan["build"]:
        return refresh
    result = refresh.result
    measure = list(dict.fromkeys(measure_slides or []))
    legacy = (deck / "presentation.json").is_file()
    deck_input = str(deck / "presentation.json") if legacy else str(deck)
    out = Path(output_path) if output_path is not None else deck / "output.pptx"
    texts: dict[str, str] | None = None
    if not legacy:
        try:
            texts = _read_slide_texts(deck)
        except OSError:  # each build reads (and reports) the deck itself
            texts = None
    refresh._slide_texts = texts

    build_warnings: list[str] = []
    checks: dict[str, list] = {}
    try:
        built = generate(json_path=deck_input, output_path=str(out), include_checks=True, slide_texts=texts)
        refresh.pptx_path = Path(built.get("output_path", out))
        refresh.notes_path = Path(built["notes_path"]) if built.get("notes_path") else None
        build_warnings = built.get("warnings", [])
        checks = built.get("checks", {})
    except Exception as exc:
        result["pptx_error"] = str(exc)

    slides = {} if legacy else _deck_slide_files(texts if texts is not None else {})
    refresh._slides = slides
    wanted = set(measure) | set(affected_slugs(changed_paths or [], slides))
    render = [s for s in slides if s in wanted]
    targets = set(render)
    if render:
        targets |= {s for s in compose_also if s in slides}
    build_set = set(with_override_bases([s for s in slides if s in targets], slides))
    refresh._pages = [s for s in slides if s in build_set]
    refresh.render_slugs = [s for s in refresh._pages if s in set(render)]
    refresh._deck_input = deck_input
    refresh._targets = targets
    refresh._invalid = checks.get("invalid_layouts", [])
    refresh._full_build_failed = "pptx_error" in result

    if not measure:
        return refresh
    refresh._ensure_render()
    invalid = refresh._invalid
    measured = [s for s in refresh._pages if s in set(measure)]
    if not measured:
        result["measure"] = json.dumps({"error": "No matching slides found for given slugs"})
    elif refresh._svg is None:
        result["measure"] = json.dumps({"error": refresh.render_error or "LibreOffice SVG export failed"})
    else:
        try:
            from sdpm.engine.preview.measure import format_measure_report, measure_from_svg

            pages = {slug: i + 1 for i, slug in enumerate(refresh._pages)}
            indices = [pages[s] for s in measured]
            try:
                from sdpm.engine.preview.judge import judge_from_svg

                judgments = judge_from_svg(refresh._svg, indices)
            except Exception:  # best effort: never break measure
                judgments = None
            from sdpm.engine.preview.fonts import check_fonts, missing_fonts

            result["measure"] = format_measure_report(
                measure_from_svg(refresh._svg, indices),
                page_to_slug={pages[s]: s for s in measured},
                judgments=judgments,
                # Asked here, where there is a report to put the answer in: a rebuild
                # that measures nothing does not start fontconfig once per font.
                fonts=missing_fonts(check_fonts(checks["fonts"])) if checks.get("fonts") else None,
            )
        except Exception as exc:
            result["measure"] = json.dumps({"error": str(exc)})

    # Bias and warning lines carry full-deck page numbers.
    deck_pages = {f"page{i:02d}": slug for i, slug in enumerate(slides, 1)}
    measured_pages = {page for page, slug in deck_pages.items() if slug in set(measure)}
    warnings: dict[str, list] = {}
    bias = [b for b in checks.get("layout_bias", []) if f"page{b.get('slide', 0):02d}" in measured_pages]
    if bias:
        warnings["layoutBias"] = bias
    lines = [w for w in build_warnings if any(page in w for page in measured_pages)]
    if lines:
        warnings["build"] = lines
    if warnings:
        result["warnings"] = warnings
    errors = {
        e["slug"]: {"invalidLayout": e.get("attempted"), "available": e.get("available", [])}
        for e in invalid if e.get("slug") in set(measure)
    }
    if errors:
        result["errors"] = errors
    if refresh.render_slugs:
        from sdpm.engine.preview.environment import preview_unavailable

        unavailable = preview_unavailable()
        if unavailable is not None:
            result["preview"] = unavailable
    return refresh


def _outline_slide_texts(deck_dir: Path) -> list[tuple[str, str]]:
    """``(slug, slides/<slug>.html text)`` in outline order; missing files are skipped."""
    out = []
    for slug in parse_outline_slugs(deck_dir / "specs" / "outline.md"):
        path = deck_dir / "slides" / f"{slug}.html"
        if path.is_file():
            out.append((slug, path.read_text(encoding="utf-8")))
    return out


def html_slide_texts(deck_dir: str | Path) -> list[dict[str, Any]]:
    """Per-slide text of an HTML deck, in outline order (search indexing).

    Returns:
        ``[{slug, layout, title, notes, text}]`` (``sdpm.engine.html.text.slide_text_summary``);
        slides whose file is missing are skipped.
    """
    from sdpm.engine.html.text import slide_text_summary

    return [{"slug": slug, **slide_text_summary(text)} for slug, text in _outline_slide_texts(Path(deck_dir))]


def html_deck_refs(deck_dir: str | Path) -> dict[str, set[str]]:
    """Files an HTML deck build embeds: ``{"relative": deck paths, "assets": assets: refs}``.

    Scans slides/*.html of the outline and deck.css the way the assembler does, so a
    server can fetch only these files before building.
    """
    from sdpm.engine.html.assemble import collect_refs

    deck_path = Path(deck_dir)
    css_path = deck_path / "deck.css"
    deck_css = css_path.read_text(encoding="utf-8") if css_path.is_file() else None
    return collect_refs((text for _, text in _outline_slide_texts(deck_path)), deck_css)


def measure(
    json_path: str | Path,
    slides: list[int] | list[str] | None = None,
) -> str:
    """Build PPTX from JSON, convert to SVG, extract text bboxes.

    Args:
        json_path: Path to the slides JSON file or directory.
        slides: Slide numbers (1-based int) or slugs (str) to measure. None for all.

    Returns:
        Text report of bbox measurements.
    """
    import tempfile

    from sdpm.engine.preview.backend import LibreOfficeBackend, get_work_dir
    from sdpm.engine.preview.measure import format_measure_report, measure_from_svg

    config = _resolve_config(json_path)

    # Resolve slugs to page numbers and build reverse mapping
    page_to_slug: dict[int, str] | None = None
    slide_indices: list[int] | None = None

    if slides and isinstance(slides[0], str):
        slug_to_page = {}
        for i, s in enumerate(config.slides):
            sid = s.get("id", "")
            if sid:
                slug_to_page[sid] = i + 1
        slide_indices = [slug_to_page[slug] for slug in slides if slug in slug_to_page]
        page_to_slug = {v: k for k, v in slug_to_page.items()}
    else:
        slide_indices = slides

    input_path = Path(json_path)
    work_dir = get_work_dir(input_path.parent if input_path.is_dir() else input_path.resolve().parent)

    with tempfile.TemporaryDirectory(dir=work_dir) as tmp_dir:
        tmp_pptx = Path(tmp_dir) / "measure.pptx"
        *_, named = _build(config, tmp_pptx)

        backend = LibreOfficeBackend()
        svg_path = backend.export_svg(tmp_pptx, work_dir=work_dir)
        if svg_path is None:
            raise RuntimeError("SVG export failed. Is LibreOffice (soffice) installed?")

        try:
            from sdpm.engine.preview.fonts import check_fonts, missing_fonts

            results = measure_from_svg(svg_path, slide_indices)
            return format_measure_report(
                results, page_to_slug=page_to_slug, fonts=missing_fonts(check_fonts(named)),
            )
        finally:
            import shutil

            if svg_path:
                shutil.rmtree(svg_path.parent, ignore_errors=True)


def storyboard(
    deck_dir: str | Path,
    output_dir: str | Path | None = None,
    only_slugs: set[str] | None = None,
) -> dict[str, Any]:
    """Render one still frame per click step, so animations can be inspected.

    The ordinary preview draws every element where it is authored, so it cannot
    show build order: an element revealed too early, never revealed, or hidden
    at the end of its own build all look correct in it. This derives the state
    after each click from the catalog and renders that, which is the only route
    available without driving PowerPoint.

    Args:
        deck_dir: Deck directory (deck.json + slides/).
        output_dir: Where the PNGs go. Defaults to ``<deck_dir>/storyboard``.
        only_slugs: Restrict to these slides.

    Returns:
        Dict with ``manifest`` (one entry per frame, with its notes),
        ``files``, ``frames_json`` and ``preview_dir``.
    """
    from sdpm.engine.storyboard import storyboard as build_storyboard
    from sdpm.engine.timing.writer import load_capability_index
    from sdpm.utils.io import write_json

    deck_path = Path(deck_dir)
    if not deck_path.is_dir():
        raise FileNotFoundError(f"Not a deck directory: {deck_dir}")

    from sdpm.engine.builder import expand_includes, resolve_override

    # Resolved the way the build resolves it, because the frames are an
    # inventory of what the build will draw. On the source form an effect
    # targeting an inherited or included element read as an unknown target, and
    # that element was missing from the on/off-screen lists.
    deck_meta, source_slides = _assemble_slides_from_dir(deck_path)
    id_map = {s["id"]: s for s in source_slides if "id" in s}
    slides = []
    for slide in source_slides:
        if only_slugs is not None and slide.get("id") not in only_slugs:
            continue
        resolved = dict(resolve_override(slide, id_map))
        resolved["elements"] = expand_includes(resolved.get("elements"), deck_path)
        slides.append(resolved)

    derived_deck, frame_slides, manifest = build_storyboard(
        deck_meta, slides, load_capability_index()
    )

    # The frames file lives in the deck directory so that specs/ — which the
    # token-discipline check reads — stays reachable from its parent.
    frames_json = deck_path / "storyboard-frames.json"
    write_json(frames_json, {**derived_deck, "slides": frame_slides}, suffix="\n")

    result = preview(
        frames_json,
        grid=False,
        output_dir=str(output_dir or (deck_path / "storyboard")),
    )
    for entry, path in zip(manifest, result["files"]):
        entry["file"] = path
    write_json(Path(result["preview_dir"]) / "manifest.json", manifest, suffix="\n")
    return {
        "manifest": manifest,
        "files": result["files"],
        "frames_json": str(frames_json),
        "preview_dir": result["preview_dir"],
    }


def preview(
    json_path: str | Path,
    output_path: str | Path | None = None,
    pages: list[int] | None = None,
    grid: bool = False,
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Build PPTX from JSON and export slides as PNG images.

    Args:
        json_path: Path to the slides JSON file.
        output_path: Output .pptx path. Auto-generated if None.
        pages: Page numbers to export. None for all.
        grid: Add grid overlay to PNGs.
        output_dir: Directory for the PNG files. Defaults to a fresh
            temporary directory under the project-local ``_work/``.

    Returns:
        Dict with preview_dir, files list, output_path, and warnings: the fonts the deck
        names that this machine does not have (``preview.fonts``).
    """
    import glob
    import re
    import subprocess

    from pptx import Presentation

    from sdpm.engine.preview import export_pdf

    config = _resolve_config(json_path)

    # Output path
    input_path = Path(json_path)
    if not output_path:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        p = input_path.with_suffix(".pptx")
        out = p.with_stem(f"{p.stem}_{ts}")
    else:
        out = Path(output_path)

    *_, named = _build(config, out)

    # Preview dir — user-chosen, or project-local _work/ to avoid macOS
    # EDR/DLP blocking system temp
    from sdpm.engine.preview import get_work_dir

    work_dir = get_work_dir(input_path.parent if input_path.is_dir() else input_path.resolve().parent)
    if output_dir:
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
    else:
        out_dir = Path(tempfile.mkdtemp(dir=work_dir))

    pages_set = set(pages) if pages else None

    # PDF + pdftoppm pipeline
    pdf = out_dir / "slides.pdf"
    if not export_pdf(out, pdf, work_dir=work_dir):
        from sdpm.engine.preview.environment import preview_environment

        env = preview_environment()
        hint = f" Install: {env['install']}" if env["missing"] else ""
        raise RuntimeError(f"PDF export failed. Is LibreOffice (soffice) installed?{hint}")

    cmd = ["pdftoppm", "-png", "-scale-to", "1280", str(pdf), str(out_dir / "page")]
    result = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
    if result.returncode != 0:
        raise RuntimeError(f"PNG conversion failed. Is poppler (pdftoppm) installed? {result.stderr}")

    # Rename with slide titles
    prs = Presentation(str(out))
    titles = _extract_slide_titles(prs)

    generated = []
    for png in sorted(glob.glob(str(out_dir / "page-*.png"))):
        match = re.match(r"page-(\d+)\.png", Path(png).name)
        if match:
            num = int(match.group(1))
            if pages_set and num not in pages_set:
                Path(png).unlink()
                continue
            new_name = f"page{num:02d}-{titles.get(num, 'notitle')}.png"
            new_path = out_dir / new_name
            Path(png).rename(new_path)
            generated.append(str(new_path))

    pdf.unlink(missing_ok=True)

    if grid:
        _apply_grid_overlay(generated)

    from sdpm.engine.preview.fonts import check_fonts, font_warnings

    return {"preview_dir": str(out_dir), "files": generated, "output_path": str(out),
            "warnings": font_warnings(check_fonts(named))}


def _extract_slide_titles(prs) -> dict[int, str]:
    """Extract sanitized slide titles from a Presentation object."""
    import re

    titles = {}
    for i, slide in enumerate(prs.slides, 1):
        title = ""
        if slide.shapes.title:
            title = slide.shapes.title.text.strip().replace("\n", " ")[:30]
        # Sanitise for filenames: drop reserved chars, collapse whitespace, trim.
        title = re.sub(r'[\\/:*?"<>|]', "", title)
        title = re.sub(r"\s+", "_", title).strip("_")
        titles[i] = title or "notitle"
    return titles


def _apply_grid_overlay(png_paths: list[str]) -> None:
    """Add coordinate grid overlay to PNG files."""
    from PIL import Image, ImageDraw, ImageFont

    color = (255, 0, 0, 128)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 24)
    except Exception:
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 24)
        except Exception:
            font = ImageFont.load_default()

    for png_path in png_paths:
        img = Image.open(png_path).convert("RGBA")
        w, h = img.size
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        for pct in range(5, 100, 5):
            x, y = int(w * pct / 100), int(h * pct / 100)
            px_x = int(1920 * pct / 100)
            # Derive px_y from image aspect ratio (no Presentation needed)
            px_y = round(1920 * h / w * pct / 100)
            draw.line([(x, 0), (x, h)], fill=color, width=1)
            draw.line([(0, y), (w, y)], fill=color, width=1)
            if pct % 10 == 0:
                draw.text((x + 4, 4), f"{px_x}px ({pct}%)", fill=color, font=font)
                draw.text((4, y + 4), f"{px_y}px ({pct}%)", fill=color, font=font)
        Image.alpha_composite(img, overlay).convert("RGB").save(png_path)


def code_block(
    code: str,
    language: str = "python",
    theme: str = "dark",
    x: int = 0,
    y: int = 0,
    width: int = 800,
    height: int = 300,
    font_size: int = 12,
    show_label: bool = True,
) -> list[dict[str, Any]]:
    """Generate slide elements for a syntax-highlighted code block.

    Args:
        code: Source code text.
        language: Programming language for highlighting.
        theme: Color theme ("dark" or "light").
        x, y, width, height: Position and size in pixels.
        font_size: Code font size in pt.
        show_label: Show language label bar.

    Returns:
        List of element dicts for slide JSON.
    """
    from sdpm.engine.builder.constants import CODE_COLORS
    from sdpm.utils.text import highlight_code

    colors = CODE_COLORS.get(theme, CODE_COLORS["dark"])
    bg = colors["background"]
    inverse_theme = "light" if theme == "dark" else "dark"
    inverse_bg = CODE_COLORS[inverse_theme]["background"]
    label_fg = "000000" if theme == "dark" else "FFFFFF"
    label_height = 22

    label_map = {"typescript": "TypeScript", "javascript": "JavaScript", "csharp": "C#", "cpp": "C++"}
    label_text = label_map.get(language, language.capitalize())

    elements: list[dict[str, Any]] = []
    if show_label:
        elements.append(
            {
                "type": "textbox",
                "x": x,
                "y": y,
                "width": width,
                "height": label_height,
                "fontSize": 8,
                "align": "left",
                "fill": inverse_bg,
                "text": f"{{{{#{label_fg}:{label_text}}}}}",
                # Margins are px (the builder converts px -> EMU), not EMU.
                "marginLeft": 8,
                "marginTop": 0,
                "marginRight": 0,
                "marginBottom": 0,
                "autoWidth": True,
            }
        )
        code_y = y + label_height
        code_height = height - label_height
    else:
        code_y = y
        code_height = height

    spans = highlight_code(code, language, theme)
    elements.append(
        {
            "type": "textbox",
            "x": x,
            "y": code_y,
            "width": width,
            "height": code_height,
            "fontSize": font_size,
            "fontFamily": "Courier New",
            "align": "left",
            "fill": bg,
            "text": spans,
            "marginLeft": 8,
            "marginTop": 5,
            "marginRight": 8,
            "marginBottom": 5,
        }
    )

    return elements


# ---------------------------------------------------------------------------
# Diff — load/build both sides, then delegate to the pure engine comparison
# ---------------------------------------------------------------------------


def _with_import_warnings(data: dict, stdout: str | None) -> dict:
    """Attach the converter's left-out lines to a loaded deck, when it printed any."""
    warnings = _converter_warnings(stdout)
    if warnings:
        data["_importWarnings"] = warnings
    return data


def _load_deck_as_roundtrip(deck_dir: Path) -> dict:
    """Load deck-structure output (deck.json + slides/*.json) as a single roundtrip dict.

    Restores the legacy {slides: [...], fonts, defaultTextColor} shape that the diff
    algorithms expect. Slides are ordered by filename (slide-01, slide-02, ...).
    """
    import json

    deck_json = deck_dir / "deck.json"
    slides_dir = deck_dir / "slides"
    data: dict = {}
    if deck_json.exists():
        with open(deck_json) as f:
            data = json.load(f)
    slides: list = []
    if slides_dir.is_dir():
        for slide_file in sorted(slides_dir.glob("slide-*.json")):
            with open(slide_file) as f:
                slides.append(json.load(f))
    data["slides"] = slides
    # Preserved-motion sidecars are referenced by digest from slide JSON; the
    # manifest is what names the targets each one animates. It is read here,
    # while the converted deck still exists, so the pure diff can summarize a
    # raw fallback without the XML and without touching the filesystem.
    manifest_path = deck_dir / "animations" / "manifest.json"
    if manifest_path.is_file():
        try:
            with open(manifest_path) as f:
                manifest = json.load(f)
        except (json.JSONDecodeError, OSError, UnicodeDecodeError):
            manifest = None
        if isinstance(manifest, dict):
            data["_rawManifest"] = manifest
    return data


#: How the converter prints, in its status output, a line of something it left
#: out. The diff runs the converter as a subprocess, so this prefix is the only
#: way that line gets back here.
_CONVERTER_WARNING = "  warning: "


def _converter_warnings(stdout: str | None) -> list[str]:
    """Return what a converter run said it left out."""
    return [
        line[len(_CONVERTER_WARNING):]
        for line in (stdout or "").splitlines()
        if line.startswith(_CONVERTER_WARNING)
    ]


def load_slides_json_or_pptx(path) -> dict:
    """Load roundtrip slides JSON from a deck directory, .json, or .pptx.

    Facade orchestration: may build a PPTX (via :func:`generate` or the
    builder) and roundtrip it through ``pptx_to_json.py`` so both sides of
    a diff compare in the same shape.

    When the converter left something out of a PPTX — motion on a shape it
    does not carry over — its lines come back under ``_importWarnings``, so a
    comparison can say what it could not see instead of showing nothing.
    """
    import json
    import subprocess
    import sys

    from sdpm.config import SCRIPTS_DIR

    converter_script = SCRIPTS_DIR / "pptx_to_json.py"
    converter_command = (
        [sys.executable, str(converter_script)]
        if converter_script.is_file()
        else [sys.executable, "-m", "sdpm.engine.converter"]
    )

    path_obj = Path(path)
    if path_obj.is_dir():
        from sdpm.engine.schema import read_deck_format

        try:
            is_html = read_deck_format(path_obj) == "html"
        except ValueError:  # invalid outputFormat: the build below reports it
            is_html = False
        if is_html:
            raise ValueError("diff_pptx / hand-edit sync support PPTX decks only; this deck has outputFormat html")
        # Deck-structure directory (deck.json + slides/*.json + specs/outline.md):
        # build via the canonical pipeline (outline.md ordering, includes,
        # overrides), then roundtrip the built PPTX so both sides of the diff
        # compare in roundtrip shape.
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_pptx = Path(tmpdir) / "baseline.pptx"
            generate(path_obj, output_path=tmp_pptx)
            rt_dir = Path(tmpdir) / "rt"
            converted = subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
                [*converter_command, str(tmp_pptx), "-o", str(rt_dir)],
                capture_output=True,
                text=True,
                check=True,
            )
            return _with_import_warnings(_load_deck_as_roundtrip(rt_dir), converted.stdout)
    if str(path).endswith(".pptx"):
        with tempfile.TemporaryDirectory() as tmpdir:
            converted = subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
                [*converter_command, path, "-o", tmpdir],
                capture_output=True,
                text=True,
                check=True,
            )
            # New deck-structure output: deck.json + slides/slide-NN.json
            return _with_import_warnings(_load_deck_as_roundtrip(Path(tmpdir)), converted.stdout)
    from sdpm.engine.schema import is_comment_element

    with open(path) as f:
        data = json.load(f)
    # Check if this is a source JSON (not already a roundtrip JSON) by looking
    # for builder-specific keys in any slide's elements
    is_source = any(
        any(k in el for k in ("text", "src", "chartData", "include"))
        for s in data.get("slides", [])
        for el in s.get("elements", [])
        if not is_comment_element(el) and not isinstance(el, str)
    )
    # Also treat as source if slides have layout/title but no elements (title, agenda, section, etc.)
    if not is_source:
        is_source = any(
            s.get("layout") in ("title", "agenda", "section", "subsection", "thankyou") and not s.get("elements")
            for s in data.get("slides", [])
        )
    if is_source:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_pptx = Path(tmpdir) / "tmp.pptx"
            from sdpm.engine.builder import PPTXBuilder, resolve_override

            tpl_name = data.get("template")
            if not tpl_name:
                raise ValueError('No "template" specified in JSON. Cannot build for diff.')
            template = Path(path).parent / tpl_name
            if not template.exists():
                named = _find_template_in_dirs(tpl_name, get_templates_dirs())
                if named is not None:
                    template = named
                else:
                    raise FileNotFoundError(
                        f"Template not found: '{tpl_name}'. Use list_templates to see available templates."
                    )
            builder = PPTXBuilder(
                template,
                fonts=data.get("fonts"),
                base_dir=Path(path).parent,
                default_text_color=data.get("defaultTextColor", "#FFFFFF"),
            )
            id_map = {s["id"]: s for s in data.get("slides", []) if "id" in s}
            for slide_def in data.get("slides", []):
                builder.add_slide(resolve_override(slide_def, id_map))
            builder.save(tmp_pptx)
            subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
                [*converter_command, str(tmp_pptx), "-o", tmpdir],
                capture_output=True,
                text=True,
                check=True,
            )
            return _load_deck_as_roundtrip(Path(tmpdir))
    return data


def diff_report(baseline, edited) -> dict:
    """Compare two decks/JSONs/PPTXs and return a hand-edit diff report.

    The canonical implementation behind ``pptx_builder.py diff_pptx`` and the
    MCP ``diff_pptx`` tool. Loads/builds both sides, then delegates the
    comparison to :func:`sdpm.engine.diff.diff_slides`.

    Args:
        baseline: Deck directory, slides JSON, or PPTX (the original).
        edited: Deck directory, slides JSON, or PPTX (the hand-edited one).

    Returns:
        Dict with ``has_diff`` (bool) and ``report`` (human-readable text,
        one section per changed/added/removed slide).
    """
    from sdpm.engine.diff import diff_slides

    base = load_slides_json_or_pptx(str(baseline))
    edit = load_slides_json_or_pptx(str(edited))
    result = diff_slides(base, edit)
    # What the converter left out of either side is not a difference the
    # comparison can find — it is not in the JSON on that side at all — so it
    # is said here, or a hand-added animation on a SmartArt would simply not
    # appear and the report would read as if nothing had been added.
    left_out = [
        f"{side}: {warning}"
        for side, loaded in (("baseline", base), ("edited", edit))
        for warning in loaded.get("_importWarnings") or ()
    ]
    if left_out:
        result["warnings"] = left_out
        result["report"] = "\n".join(
            [result.get("report") or "", "", "=== Not compared: left out when the PPTX was read ===",
             *(f"  {line}" for line in left_out)]
        ).lstrip("\n")
    return result
