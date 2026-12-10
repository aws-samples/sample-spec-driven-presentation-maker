#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""PPTX Builder CLI - contract-aligned entry point.

All core logic lives in sdpm package.
This file provides the CLI interface only.
"""
import sys
from pathlib import Path

# Ensure sdpm package is importable
# Use .parent.parent without .resolve() to preserve symlink-based installations
# (e.g. chezmoi-managed skill directory) — .resolve() would follow the symlink
# and insert the upstream repo path, causing wrong templates/ directory lookup.
sys.path.insert(0, str(Path(__file__).parent.parent))

import argparse
import json

from sdpm.knowledge.assets import (  # noqa: F401
    ICON_DIR,
    ICON_LOCAL_DIR,
    check_asset_exists,
    check_icon_exists,
    print_search_results,
    resolve_asset_path,
    AssetsNotInstalledError,
    resolve_icon_path,
    search_assets,
)
from sdpm.engine.layout import (  # noqa: F401
    _group_member_ids,
    _layout_collect,
    _layout_route_connections,
    _layout_scale,
    _layout_translate,
    _seg_crosses_box,
    _segments_cross,
    box_to_elements,
    cancel_cross_axis_squash,
    measure_natural_child_sizes,
    optimize_order,
)
from sdpm.engine.layout.render import render_architecture
from sdpm.utils.effects import apply_effects  # noqa: F401
from sdpm.utils.image import apply_image_effects, resolve_image_path  # noqa: F401
from sdpm.utils.io import read_json, write_json
from sdpm.utils.svg import (  # noqa: F401
    _recolor_svg,
    add_svg_to_slide,
    generate_qr_svg,
    get_svg_dimensions,
)

# Re-export for backward compatibility (scripts that import from here)
from sdpm.utils.text import normalize_spacing, parse_styled_text  # noqa: F401


def _resolve_template(data, input_path):
    """Resolve template path: presentation.json "template" → templates/ lookup → error."""
    from sdpm.api import _find_template_in_dirs, get_templates_dirs

    if data.get("template"):
        base_dir = Path(input_path).parent if input_path and input_path != "-" else Path(".")
        template = base_dir / data["template"]
        if template.exists():
            return template, True
        found = _find_template_in_dirs(data["template"], get_templates_dirs())
        if found is not None:
            return found, True

    print("Error: No template specified. Set \"template\" in presentation JSON.", file=sys.stderr)
    sys.exit(1)


def _html_deck_dir(input_path):
    """The deck directory when ``input_path`` is an HTML deck (deck.json outputFormat html).

    An unreadable deck.json keeps the PPTX path; an explicit invalid outputFormat stops the
    command with exit code 1.
    """
    from sdpm.engine.schema import read_deck_format

    if not input_path or input_path == "-" or not Path(input_path).is_dir():
        return None
    try:
        output_format = read_deck_format(input_path)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    return Path(input_path) if output_format == "html" else None


def cmd_generate(args):
    """Generate PPTX from JSON."""
    from sdpm.api import generate

    if _html_deck_dir(args.input) is not None:
        print("This deck is an HTML deck: no PPTX is built. "
              f"Build output.html with: generate_html {args.input}", file=sys.stderr)
        sys.exit(1)

    try:
        result = generate(
            json_path=args.input if args.input and args.input != "-" else None,
            output_path=args.output,
            animation_mode=args.animation_mode,
            transition_mode=args.transition_mode,
        )
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        if "Missing assets" in str(e):
            print("", file=sys.stderr)
            print("Run the following command to download assets:", file=sys.stderr)
            print("  python3 scripts/download_aws_icons.py", file=sys.stderr)
            print("  python3 scripts/download_material_icons.py", file=sys.stderr)
        sys.exit(1)

    print(f"Generated: {Path(result['output_path']).resolve()}")
    for line in result["slides"]:
        print(line)

    if result["warnings"]:
        # Section-aware grouping: each multi-line check returns a header followed
        # by bullet lines (indented with two leading spaces). Walk the list and
        # collect each header with its bullets.
        layout_warnings: list[str] = []
        font_warnings: list[str] = []
        overlay_warnings: list[str] = []
        other_warnings: list[str] = []

        current_section: list[str] | None = None
        for w in result["warnings"]:
            if w.startswith("page") and "offset" in w:
                layout_warnings.append(w)
                current_section = None
            elif w.startswith("fontSize token discipline"):
                current_section = font_warnings
            elif w.startswith("overlay textbox detected"):
                current_section = overlay_warnings
            elif w.startswith("  ") and current_section is not None:
                current_section.append(w)
            else:
                other_warnings.append(w)
                current_section = None

        if layout_warnings:
            print(f"⚠️  Layout bias detected ({len(layout_warnings)} slides):")
            for w in layout_warnings:
                print(f"  {w}")
            print("  → MUST FIX unless the layout type is intentionally asymmetric.")

        if font_warnings:
            print("⚠️  Font size token discipline violations:")
            for w in font_warnings:
                print(w if w.startswith("  ") else f"  {w}")
            print("  → Add the missing --fs-* token to specs/art-direction.html, or change the slide to use an existing token.")

        if overlay_warnings:
            print("⚠️  Overlay textbox detected:")
            for w in overlay_warnings:
                print(w if w.startswith("  ") else f"  {w}")
            print("  → Move the label into the shape's `text` property and delete the overlaying textbox.")

        for w in other_warnings:
            print(f"  {w}")

    if result.get("animated_slides"):
        print(
            f"\n▶  {result['animated_slides']} slide(s) carry motion. The PNGs above show every "
            f"element where it is authored, so they cannot show build order."
        )
        print(f"  → storyboard {args.input} -o {{deck_dir}}/storyboard")
        print("  → then LOOK AT the frames: frame 0 should not show an element whose tile has "
              "not arrived, and the last frame should be the whole composition.")


def cmd_storyboard(args):
    """Export one still frame per click step and report what each frame shows."""
    from sdpm.api import storyboard as api_storyboard

    only = None
    if getattr(args, "slides", None):
        only = {s.strip() for s in args.slides.split(",") if s.strip()}

    try:
        result = api_storyboard(
            deck_dir=args.input,
            output_dir=args.output_dir,
            only_slugs=only,
        )
    except (FileNotFoundError, RuntimeError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    current = None
    for entry in result["manifest"]:
        if entry["slide"] != current:
            current = entry["slide"]
            print(f"\n{current}")
        print(
            f"  page{entry['page']:02d}  frame {entry['frame']}  {entry['label']}"
            f"  on screen: {len(entry['onScreen'])}"
        )
        if entry["offScreen"]:
            print(f"           off screen: {', '.join(entry['offScreen'])}")
        for note in entry["notes"]:
            print(f"           ! {note}")
    print(f"\nStoryboard: {result['preview_dir']}")
    print(f"Frames JSON: {result['frames_json']}")


def cmd_preview(args):
    """Export slides as PNG images from JSON."""
    from sdpm.api import preview as api_preview

    pages_list = None
    if args.pages:
        pages_list = [int(p.strip()) for p in args.pages.split(",")]

    html_deck = _html_deck_dir(args.input)
    if html_deck is not None:
        result = _refresh_html_pages(html_deck, pages_list)
        for path in result.get("preview_files", []):
            print(f"Generated: {path}")
        note = (result.get("browser_check") or {}).get("note")
        if note:
            print(note)
        return

    try:
        result = api_preview(
            json_path=args.input,
            pages=pages_list,
            grid=not args.no_grid,
            output_dir=args.output_dir,
        )
    except (FileNotFoundError, RuntimeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    for path in result["files"]:
        print(f"Generated: {path}")
    for line in result.get("warnings", []):
        print(f"  {line}")
    if result["files"]:
        print(f"Preview: {result['preview_dir']}")





def cmd_measure(args):
    """Measure text bounding boxes from slides JSON."""
    from sdpm.api import measure

    slides_list = None
    if args.pages:
        slides_list = [int(p.strip()) for p in args.pages.split(",")]

    html_deck = _html_deck_dir(args.input)
    if html_deck is not None:
        _measure_html(html_deck, slides_list)
        return

    try:
        result = measure(
            json_path=args.input,
            slides=slides_list,
        )
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    print(result)


def _refresh_html_pages(deck_dir, pages):
    """HTML deck: rebuild <deck>/output.html and check the given pages (default: all)
    in a browser (sdpm.api.refresh_html). Exits on a build error."""
    from sdpm.api import parse_outline_slugs, refresh_html

    present = [s for s in parse_outline_slugs(deck_dir / "specs" / "outline.md")
               if (deck_dir / "slides" / f"{s}.html").is_file()]
    slugs = [present[p - 1] for p in pages if 1 <= p <= len(present)] if pages else present
    result = refresh_html(deck_dir, measure_slides=slugs or None)
    if "html_error" in result:
        print(f"Error: {result['html_error']}", file=sys.stderr)
        sys.exit(1)
    return result


def _measure_html(deck_dir, pages):
    """HTML deck: rebuild <deck>/output.html, check the pages in a browser, print the report."""
    result = _refresh_html_pages(deck_dir, pages)
    print(result.get("measure", "Checks:\n  no slides"))


def cmd_generate_html(args):
    """Assemble an HTML deck into one offline output.html."""
    from sdpm.api import generate_html

    try:
        result = generate_html(args.input, args.output, check_slides=_html_slugs(args.input))
    except (FileNotFoundError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"Generated: {Path(result['output_path']).resolve()} ({result['bytes']} bytes)")
    for line in result["slides"]:
        print(line)
    for w in result["warnings"]:
        print(f"  {w}")
    decorations = result.get("decorations")
    if decorations:
        print(f"  {decorations['note']}")
    browser = result.get("browser_check")
    if browser and not browser.get("note"):  # a note is already among the warnings
        print(f"  Browser check: {browser['status']} ({browser.get('browser')}, {browser.get('seconds', 0)} s)")
    for path in result.get("preview_files", []):
        print(f"  PNG: {path}")


def _html_slugs(deck_dir):
    """Every slug of the outline (generate_html checks the ones it builds)."""
    from sdpm.api import parse_outline_slugs

    return parse_outline_slugs(Path(deck_dir) / "specs" / "outline.md")


def cmd_search_assets(args):
    """Search assets (icons, images, etc.) by keywords."""
    results = search_assets(
        query=args.query,
        limit=args.limit,
        source_filter=args.source,
        type_filter=args.type,
        theme_filter=args.theme,
    )
    print_search_results(results, limit=args.limit)


# Backward-compatible alias


def cmd_list_asset_sources(args):
    """List available asset sources."""
    from sdpm.knowledge.assets import list_sources
    sources = list_sources()
    if not sources:
        print("No asset sources found.", file=sys.stderr)
        return
    for s in sources:
        desc = f"  {s['description']}" if s["description"] else ""
        print(f"  {s['source']:<20} {s['count']:>6} assets{desc}")


def cmd_list_templates(args):
    """List available PPTX templates with source and description.

    Includes user-local templates (via $SDPM_TEMPLATES_DIR or ~/.config/sdpm/templates/)
    in addition to the package-bundled ones. User-local templates shadow bundled
    templates with the same stem. Descriptions come from state.json user notes —
    the art-direction workflow instructs agents to consider them when selecting
    a template.
    """
    from sdpm.api import get_templates_dirs, list_templates_with_metadata
    from sdpm.config import get_builtin_template_notes, get_state

    templates_dirs = get_templates_dirs()
    templates = list_templates_with_metadata(
        templates_dirs,
        get_state().get("template_metadata", {}),
        get_builtin_template_notes(),
    )
    if not templates:
        print("No templates found.", file=sys.stderr)
        return
    # Resolved path per stem (first match wins — same order as the engine).
    # Kept in the output because agents need it to locate user-local templates.
    paths: dict[str, Path] = {}
    for d in templates_dirs:
        if not d.exists():
            continue
        for t in sorted(d.glob("*.pptx")):
            paths.setdefault(t.stem, t)
    for t in templates:
        desc = f"  — {t['description']}" if t["description"] else ""
        print(f"  {t['name']:<24} [{t['source']}]  {paths[t['name']]}{desc}")


def cmd_list_styles(args):
    """List design styles (user-local + bundled) with their HTML paths.

    Mirrors the ``list_styles`` tool: pinned + user styles by default,
    ``--all`` for every bundled style. Text only. Apply a style by copying its HTML to
    ``specs/art-direction.html``.
    """
    from sdpm.api import _find_style_in_dirs, get_styles_dirs
    from sdpm import tools

    styles_dirs = get_styles_dirs()
    result = tools.list_styles(include_all=args.all)
    for st in result["styles"]:
        path = _find_style_in_dirs(st["name"], styles_dirs)
        pin = " *" if st.get("pinned") else ""
        print(f"  {st['name']:<24} [{st['source']}]{pin}  {path}  — {st['description']}")
    if result.get("other_styles"):
        print(f"# Hidden by pins (pass --all): {', '.join(result['other_styles'])}", file=sys.stderr)


def cmd_start(args):
    """Print a role's entry payload (start_presentation / start_composing / start_style / start_translation)."""
    import json

    from sdpm import tools

    role = args.role
    if role == "presentation":
        payload = tools.start_presentation()
    elif role == "composing":
        payload = tools.start_composing(args.deck or "", args.slugs or None, mode=args.mode)
    elif role == "style":
        payload = tools.start_style(args.base or "")
    elif role == "translation":
        if not args.deck or not args.language:
            print("# start translation needs --deck and --language", file=sys.stderr)
            return
        payload = tools.start_translation(args.deck, args.language)
    else:  # pragma: no cover - argparse restricts choices
        raise SystemExit(f"unknown role: {role}")
    if args.workflow_only:
        print(payload.get("static", {}).get("workflow", ""))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_list_guides(args):
    """Which guides exist, from the same collection the MCP tools read."""
    from sdpm.entry import guide_collection
    from sdpm.knowledge.reference import guides_listing
    listing = guides_listing(guide_collection(), getattr(args, "role", "") or "")
    if "error" in listing:
        print(f"# {listing['error']}", file=sys.stderr)
        return
    # REQ-3.7 defines the two heading lines; the role rides on the first.
    print("# Your guides" + (f" ({listing['role']})" if listing["role"] else ""))
    for item in listing["user_guides"]:
        print(f"  {item['name']:<36} [{','.join(item['tags'])}] {item['description']}")
    print("# Bundled guides")
    for item in listing["bundled_guides"]:
        print(f"  {item['name']:<36} [{','.join(item['tags'])}] {item['description']}")
    for bad in listing.get("invalid", []):
        print(f"# invalid ({bad['category']}): {bad['path']}", file=sys.stderr)


def cmd_guides(args):
    """Show guides by name, and describe catalog entries, as the MCP tool does.

    Goes through `tools.read_guides` rather than the guide collection directly.
    Reading the collection meant `read_guides effect:flyIn` reported a missing
    guide, while the tool of the same name answered it — and SKILL.md promises
    that workflow text calling a tool applies verbatim here.
    """
    from sdpm import tools
    if not args.names:
        cmd_list_guides(args)
        print('\n  effect:<name> / transition:<name> / category:<name> describe a catalog')
        print('  entry; a bare "effect:" lists which effects change what.')
        return
    try:
        result = tools.read_guides(args.names)
    except FileNotFoundError as e:
        print(f"# {e}", file=sys.stderr)
        return
    if result.get("guides_text"):
        print(result["guides_text"])
    for name, described in (result.get("described") or {}).items():
        print(f"# {name}")
        print(json.dumps(described, ensure_ascii=False, indent=2))
        print()
    if "not_included" in result:
        print(f"\n# {result['note']} Not included: {', '.join(result['not_included'])}", file=sys.stderr)
    for name, error in (result.get("errors") or {}).items():
        print(f"# {name}: {error}", file=sys.stderr)


def cmd_init(args):
    from sdpm.api import init
    from sdpm.entry import format_notes
    output_format = getattr(args, 'output_format', None) or "pptx"
    # Before init, for the reason the tool has: reading the notes is reading a guide, which a
    # guide of the user's own can break, and failing after init leaves a deck behind — here
    # with its paths already printed.
    try:
        notes = format_notes(output_format)
    except Exception as e:
        print(f"Error: cannot read the format notes: {e}", file=sys.stderr)
        sys.exit(1)
    try:
        result = init(
            name=args.name or "",
            output_dir=args.output if hasattr(args, 'output') and args.output else None,
            output_format=output_format,
        )
    except ValueError as e:
        print(f"Error: {e} To choose the folder, pass it with -o/--output.", file=sys.stderr)
        sys.exit(1)
    print(f"output_dir:  {result['output_dir']}")
    print(f"deck_json:   {result['deck_json']}")
    for f in result["workspace"]:
        if f.startswith("specs/"):
            print(f"specs:       {Path(result['output_dir']) / f}")
    # Same notes the init_deck_workspace tool returns as format_notes (HTML only), read
    # above so a guide that cannot be read is reported before a deck exists.
    if notes:
        print("\nformat_notes:\n")
        print(notes)


def cmd_code_block(args):
    """Generate elements JSON for a syntax-highlighted code block."""
    from sdpm.api import code_block

    if args.input == "-":
        import sys as _sys
        code = _sys.stdin.read()
    else:
        code = Path(args.input).read_text(encoding="utf-8")

    elements = code_block(
        code=code,
        language=args.language or "text",
        theme=args.theme or "dark",
        x=args.x or 0, y=args.y or 0,
        width=args.width or 800, height=args.height or 300,
        font_size=args.font_size or 12,
        show_label=not args.no_label,
    )

    output = {"elements": elements}
    out_str = json.dumps(output, ensure_ascii=False, indent=2)
    if args.output:
        write_json(Path(args.output), output)
        print(f"Written: {args.output}", file=__import__('sys').stderr)
    else:
        print(out_str)


def cmd_layout(args):
    """Layout engine: compute coordinates from logical structure JSON.

    Thin CLI wrapper around ``sdpm.engine.layout.render.render_architecture`` (the
    canonical pipeline). CLI output intentionally omits the ``metrics`` key so
    stdout stays byte-compatible with prior versions; use ``layout_qa.py`` for
    metrics.
    """
    if args.input == "-":
        import sys as _sys
        source = _sys.stdin.read()
    else:
        source = Path(args.input).read_text(encoding="utf-8")

    tree = json.loads(source)

    result = render_architecture(
        tree,
        x=args.x, y=args.y, width=args.width, height=args.height,
        theme=getattr(args, "theme", "dark"),
        include_metrics=False,
    )

    elements = result["elements"]
    bb = result["bbox"]
    warnings = result.get("warnings", [])

    output = {"elements": elements, "bbox": bb}
    if warnings:
        output["warnings"] = warnings

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(out_path, {"elements": elements})
        print(f"Generated: {out_path}")
        print(f"bbox: x={bb['x']} y={bb['y']} width={bb['width']} height={bb['height']}")
        for w in warnings:
            print(f"⚠️  {w}")
    else:
        print(json.dumps(output, indent=2, ensure_ascii=False))


def cmd_analyze_template(args):
    """Analyze a PPTX template: extract layouts, theme, and placeholder details."""
    from sdpm.engine.analyzer import analyze_template, get_layout_placeholders

    template_path = Path(args.input).resolve()
    if not template_path.exists():
        from sdpm.api import _find_template_in_dirs, get_templates_dirs

        found = _find_template_in_dirs(args.input, get_templates_dirs())
        if found is not None:
            template_path = found
        else:
            print(f"Error: File not found: {args.input}", file=sys.stderr)
            sys.exit(1)

    # --layout: show placeholder details for a specific layout
    if args.layout:
        detail = get_layout_placeholders(template_path, args.layout)
        if not detail:
            print(f"Layout not found: {args.layout}", file=sys.stderr)
            sys.exit(1)
        print(f"layout: {detail['name']}")
        if detail.get("notes"):
            print(f"notes: {detail['notes']}")
        print()
        print("placeholders:")
        for ph in detail["placeholders"]:
            idx = f'"{ph["idx"]}"'
            pos = f'({ph["x"]}, {ph["y"]})'
            size = f'{ph["width"]}x{ph["height"]}'
            fs = ph.get("fontSize")
            fs_str = f'{fs:g} pt ({fs * 2:g} px)' if fs else ""
            desc = ph.get("description", "")
            print(f"  {idx:<5} {pos:<14} {size:<10} {fs_str:<16} {desc}")
        return

    # Full analysis
    result = analyze_template(template_path)

    # Generate color usage and cache preview PNGs if not cached
    if not result["color_usage"]:
        import subprocess

        from sdpm.engine.analyzer import cache_color_usage, cache_preview_pngs, extract_color_usage_from_pngs
        from sdpm.engine.preview import export_pdf
        import tempfile as _tf
        preview_dir = Path(_tf.mkdtemp())
        try:
            pdf_path = preview_dir / "slides.pdf"
            if export_pdf(template_path, pdf_path):
                subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
                    ["pdftoppm", "-png", "-scale-to", "1280", str(pdf_path), str(preview_dir / "page")],
                    capture_output=True, text=True,
                )
                pdf_path.unlink(missing_ok=True)
        except Exception:
            pass
        usage = extract_color_usage_from_pngs(preview_dir)
        if usage:
            cache_color_usage(template_path, usage)
            result["color_usage"] = usage
        cache_preview_pngs(template_path, preview_dir)

    print(f"template: {template_path.name}")
    sz = result["slide_size"]
    print(f"slideSize: {sz['width']}x{sz['height']}")
    fonts = result.get("fonts", {})
    print("fonts:")
    print(f"  fullwidth: {fonts.get('fullwidth', 'N/A')}")
    print(f"  halfwidth: {fonts.get('halfwidth', 'N/A')}")

    print()
    print("themeColors:")
    for role, color in result["theme_colors"].items():
        print(f"  {role:<15} {color}")

    if result["color_usage"]:
        print()
        print("colorUsage:")
        top5 = result["color_usage"][:5]
        for c in top5:
            print(f"  {c['color']}  {c['percentage']:5.1f}%")
        rest = sum(c["percentage"] for c in result["color_usage"][5:])
        if rest > 0:
            print(f"  other    {rest:5.1f}%")

    print()
    print("layouts:")
    for layout in result["layouts"]:
        print(f'  "layout": "{layout["name"]}"')
        if layout.get("notes"):
            print(f"  {layout['notes']}")
        print()

    ts = result.get("table_styles", {})
    if ts.get("styles"):
        print("tableStyles:")
        for s in ts["styles"]:
            default_mark = " ★default" if s["name"] == ts.get("default") else ""
            print(f'  "{s["name"]}"{default_mark}')
            print(f'    {s["description"]}')
        print()


def cmd_image_size(args):
    """Show image dimensions and calculate size preserving aspect ratio."""
    from PIL import Image

    p = Path(args.input)
    if not p.is_file():
        print(f"Error: Not found: {p}", file=sys.stderr)
        sys.exit(1)

    try:
        img = Image.open(p)
        w, h = img.size
        ratio = w / h
        if args.width:
            calc_h = round(args.width / ratio)
            print(f"{w}x{h} → width={args.width}, height={calc_h}")
        elif args.height:
            calc_w = round(args.height * ratio)
            print(f"{w}x{h} → width={calc_w}, height={args.height}")
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


def cmd_grid(args):
    """Compute CSS Grid layout coordinates."""
    from sdpm.engine.layout.grid import compute_grid

    if args.input == "-":
        spec = json.loads(sys.stdin.read())
    else:
        spec = read_json(Path(args.input))
    result = compute_grid(spec)
    if args.output:
        write_json(Path(args.output), result)
    else:
        print(json.dumps(result, indent=2))


def cmd_diff(args):
    """Compare two slide JSONs (or PPTXs) and show manual edit changes."""
    from sdpm.api import diff_report
    result = diff_report(args.baseline, args.edited)
    print(result["report"])


def main():
    parser = argparse.ArgumentParser(description="PPTX Builder")
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_gen = subparsers.add_parser("generate_pptx", help="Generate PPTX from JSON")
    p_gen.add_argument("input", nargs="?", help="Input JSON file (or - for stdin)")
    p_gen.add_argument("-o", "--output", required=True, help="Output PPTX path")
    p_gen.add_argument("--keep-empty-placeholders", action="store_true", help="Keep empty placeholders visible")
    # Independent render-time overrides. The engine validates the value (one
    # definition of the accepted set) so every surface reports it identically.
    p_gen.add_argument("--animation-mode", default="inherit",
                       help="Object animations: inherit|on|off (overrides deck.json animations.enabled)")
    p_gen.add_argument("--transition-mode", default="inherit",
                       help="Slide transitions: inherit|on|off (overrides deck.json transitions.enabled)")

    p_html = subparsers.add_parser("generate_html", help="Build output.html for an HTML deck (deck.json outputFormat html)")
    p_html.add_argument("input", help="Deck directory")
    p_html.add_argument("-o", "--output", help="Output HTML path (default: <deck>/output.html)")

    p_prev = subparsers.add_parser("preview", help="Export slides as PNG images")
    p_prev.add_argument("input", help="Input JSON file")
    p_prev.add_argument("-p", "--pages", help="Pages to export (e.g. 1,3,5)")
    p_prev.add_argument("--no-grid", action="store_true", help="Disable 5%% grid overlay")
    p_prev.add_argument(
        "-o", "--output-dir",
        help="Directory for the PNG files (e.g. {deck_dir}/preview). "
             "Default: a fresh temporary directory under _work/",
    )

    p_story = subparsers.add_parser(
        "storyboard",
        help="Export one still frame per click step, to inspect animation build order",
    )
    p_story.add_argument("input", help="Deck directory (deck.json + slides/)")
    p_story.add_argument(
        "-o", "--output-dir",
        help="Directory for the PNG files. Default: {deck_dir}/storyboard",
    )
    p_story.add_argument(
        "--slides", help="Only these slugs (comma separated)",
    )

    p_meas = subparsers.add_parser("measure", help="Measure text bounding boxes from slides JSON")
    p_meas.add_argument("input", help="Input JSON file")
    p_meas.add_argument("-p", "--pages", help="Slide numbers to measure (e.g. 1,3,5)")

    p_search = subparsers.add_parser("search_assets", help="Search assets (icons, images, etc.)")
    p_search.add_argument("query", help="Search keywords (space-separated)")
    p_search.add_argument("-n", "--limit", type=int, default=20, help="Max results (default: 20)")
    p_search.add_argument("-s", "--source", help="Filter by source (e.g. aws, material)")
    p_search.add_argument("-t", "--type", help="Filter by type (e.g. service, resource)")
    p_search.add_argument("--theme", choices=["light", "dark"], help="Filter by theme (light/dark)")

    # Backward-compatible alias removed (icon-search was alias for search-assets)

    subparsers.add_parser("list-asset-sources", help="List available asset sources")
    subparsers.add_parser("list_templates", help="List available PPTX templates")

    p_ls = subparsers.add_parser("list_styles", help="List design styles (user-local + bundled)")
    p_ls.add_argument("--all", action="store_true", help="Include styles hidden by pins")

    p_start = subparsers.add_parser("start", help="Role entry payload: role document + what the role reads first")
    p_start.add_argument("role", choices=["presentation", "composing", "style", "translation"])
    p_start.add_argument("--deck", help="Deck directory (composing / translation)")
    p_start.add_argument("--slugs", nargs="*", help="Assigned slugs (composing)")
    p_start.add_argument("--base", help="Base style name (style)")
    p_start.add_argument("--language", help="Target language (translation)")
    p_start.add_argument("--mode", choices=["pptx", "html"], default="pptx",
                         help="Composer mode: pptx (slide JSON) or html (slide HTML) (composing)")
    p_start.add_argument("--workflow-only", action="store_true", help="Print only the role document")

    p_lg = subparsers.add_parser("list_guides", help="Which guides exist, what each decides, which are mandatory")
    p_lg.add_argument("role", nargs="?", default="", help="Role tag to filter by (empty: every guide)")

    p_gd = subparsers.add_parser("read_guides", help="Show guide documents by name")
    p_gd.add_argument("names", nargs="*", help="Guide names to show (multiple allowed)")

    p_init = subparsers.add_parser("init_deck_workspace", help="Create an empty deck workspace (deck.json, slides/, specs/)")
    p_init.add_argument("name", nargs="?", help="Presentation name (e.g. 'my-proposal')")
    p_init.add_argument("-o", "--output", help="Output directory (overrides default)")
    p_init.add_argument("--output-format", choices=["pptx", "html"], default="pptx",
                        help="Deck output format (html only when an HTML / browser deck is wanted)")

    p_layout = subparsers.add_parser("arch_diagram", help="Compute layout coordinates from logical structure JSON")

    p_code = subparsers.add_parser("code_to_slide", help="Generate elements JSON for syntax-highlighted code block")
    p_code.add_argument("input", help="Source code file (or - for stdin)")
    p_code.add_argument("-o", "--output", help="Output elements JSON file (default: stdout)")
    p_code.add_argument("--language", "-l", default="text", help="Language for highlighting (default: text)")
    p_code.add_argument("--x", type=int, default=0, help="X position (px)")
    p_code.add_argument("--y", type=int, default=0, help="Y position (px)")
    p_code.add_argument("--width", type=int, default=800, help="Width (px)")
    p_code.add_argument("--height", type=int, default=300, help="Height (px)")
    p_code.add_argument("--font-size", type=int, default=12, help="Font size (pt, default: 12)")
    p_code.add_argument("--font-family", default="Consolas", help="Font family (default: Consolas)")
    p_code.add_argument("--theme", choices=["dark", "light"], default="dark", help="Theme (default: dark)")
    p_code.add_argument("--no-label", action="store_true", help="Hide language label")
    p_layout.add_argument("input", help="Input JSON file (or - for stdin)")
    p_layout.add_argument("-o", "--output", help="Output elements JSON file (default: stdout)")
    p_layout.add_argument("--x", type=int, default=None, help="Target area X offset (px)")
    p_layout.add_argument("--y", type=int, default=None, help="Target area Y offset (px)")
    p_layout.add_argument("--width", type=int, default=None, help="Target area width (px)")
    p_layout.add_argument("--height", type=int, default=None, help="Target area height (px)")
    p_layout.add_argument("--theme", choices=["dark", "light"], default="dark", help="Theme for box text colors (default: dark)")

    p_diff = subparsers.add_parser("diff_pptx", help="Compare two decks/JSONs/PPTXs and show changes (for manual edit detection)")
    p_diff.add_argument("baseline", help="Baseline deck directory, slides JSON, or PPTX (original)")
    p_diff.add_argument("edited", help="Edited deck directory, slides JSON, or PPTX (manually edited)")

    p_analyze = subparsers.add_parser("analyze_template", help="Analyze PPTX template: extract layouts and theme")
    p_analyze.add_argument("input", help="Template PPTX file path")
    p_analyze.add_argument("--layout", help="Show placeholder details for a specific layout name")

    p_imgsize = subparsers.add_parser("image-size", help="Calculate image size preserving aspect ratio")
    p_imgsize.add_argument("input", help="Image file path")
    p_imgsize_group = p_imgsize.add_mutually_exclusive_group(required=True)
    p_imgsize_group.add_argument("--width", type=int, help="Target width → calculate height")
    p_imgsize_group.add_argument("--height", type=int, help="Target height → calculate width")

    p_grid = subparsers.add_parser("grid", help="Compute CSS Grid layout coordinates")
    p_grid.add_argument("input", help="Input JSON file (or - for stdin)")
    p_grid.add_argument("-o", "--output", help="Output JSON file (default: stdout)")

    args = parser.parse_args()

    if args.command == "generate_pptx":
        cmd_generate(args)
    elif args.command == "generate_html":
        cmd_generate_html(args)
    elif args.command == "preview":
        cmd_preview(args)
    elif args.command == "storyboard":
        cmd_storyboard(args)
    elif args.command == "measure":
        cmd_measure(args)
    elif args.command == "search_assets":
        cmd_search_assets(args)
    elif args.command == "list-asset-sources":
        cmd_list_asset_sources(args)
    elif args.command == "list_templates":
        cmd_list_templates(args)
    elif args.command == "list_styles":
        cmd_list_styles(args)
    elif args.command == "start":
        cmd_start(args)
    elif args.command == "list_guides":
        cmd_list_guides(args)
    elif args.command == "read_guides":
        cmd_guides(args)
    elif args.command == "init_deck_workspace":
        cmd_init(args)
    elif args.command == "arch_diagram":
        cmd_layout(args)
    elif args.command == "code_to_slide":
        cmd_code_block(args)
    elif args.command == "diff_pptx":
        cmd_diff(args)
    elif args.command == "analyze_template":
        cmd_analyze_template(args)
    elif args.command == "image-size":
        cmd_image_size(args)
    elif args.command == "grid":
        cmd_grid(args)

if __name__ == "__main__":
    try:
        main()
    except AssetsNotInstalledError as error:
        print("=" * 60, file=sys.stderr)
        print("CRITICAL: Assets not installed. Cannot continue.", file=sys.stderr)
        print("=" * 60, file=sys.stderr)
        print(f"  Run: {error.install_command}", file=sys.stderr)
        print("Stop current work and install the required assets.", file=sys.stderr)
        sys.exit(1)
