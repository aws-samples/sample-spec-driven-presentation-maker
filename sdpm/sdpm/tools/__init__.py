# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""sdpm.tools — MCP tool contract (single definition for all servers).

Security: AWS manages infrastructure security. You manage access control,
data classification, and IAM policies. See SECURITY.md for details.

Tool interface layer — defines names, signatures, docstrings, and delegates
to the engine (:mod:`sdpm.engine`) and knowledge (:mod:`sdpm.knowledge`)
layers. Each function is directly registrable via ``mcp.tool()(tools.xxx)``.

Filesystem-workspace based: ``deck_id`` is a local directory path. Servers
whose decks live elsewhere (e.g. S3) materialize a workspace first, or bind
their own infrastructure-specific variants.
"""

from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field



def start_presentation() -> dict[str, Any]:
    """Start here for any slide work: a new deck, editing or importing a PPTX, translating
    or restyling a deck. Call it before any other sdpm tool; it returns the workflow to
    follow. To create or edit a reusable style, call start_style instead."""
    from sdpm.entry import start_presentation as _start

    return _start()


def start_composing(
    deck_id: Annotated[str, Field(description='Deck directory path from your instruction.')] = "",
    assigned_slugs: Annotated[list[str] | None, Field(description='Slides you own; other composers write the rest in parallel.')] = None,
    mode: Annotated[Literal["pptx", "html"], Field(description='Mode from your instruction.')] = "pptx",
) -> dict[str, Any]:
    """Call this first when your instruction gives you a deck_id and assigned_slugs: you
    are a composer. Returns the composer workflow, the deck's specs and your slides.
    specs_ok=false: stop and report the errors."""
    from sdpm.entry import start_composing as _start

    return _start(deck_dir=deck_id or None, assigned_slugs=assigned_slugs, mode=mode)


def start_style(
    base: Annotated[str, Field(description='Style to start from; a bundled one when empty.')] = "",
) -> dict[str, Any]:
    """Call first to create or edit a reusable style. To restyle one deck, use
    start_presentation."""
    from sdpm.entry import start_style as _start

    return _start(base=base)


def init_deck_workspace(
    name: Annotated[str, Field(description='Short deck name, used in the folder name.')],
    output_format: Annotated[Literal["pptx", "html"], Field(description="html only when the user asks for an HTML deck; interactive or moving slides are pptx.")] = "pptx",
) -> dict[str, Any]:
    """Create an empty deck once the brief is agreed, before apply_style."""
    from sdpm.api import init
    from sdpm.entry import format_notes

    # Resolved before anything is created. The notes are a guide body, so reading them can
    # fail on a guide of the user's own, and a failure after `init` leaves a complete empty
    # deck behind that a retry would duplicate. Measured: a guide whose body ends in a byte
    # that is not UTF-8 left `decks/<stamp>-<name>/` on disk and still reported the error.
    notes = format_notes(output_format)
    result = init(name=name, output_format=output_format)
    if notes:
        result["format_notes"] = notes
    return result


def check_specs(
    deck_id: Annotated[str, Field(description='Deck directory path.')],
    assigned_slugs: Annotated[list[str] | None, Field(description='Slugs you will dispatch.')] = None,
) -> dict[str, Any]:
    """Validate deck.json and specs/outline.md. Dispatch composers only when ok is true."""
    from sdpm.api import check_specs as _check_specs

    return _check_specs(deck_dir=deck_id, assigned_slugs=assigned_slugs)


def analyze_template(
    template: Annotated[str, Field(description='Template name or .pptx path.')],
) -> dict[str, Any]:
    """Layouts with their placeholders, theme colors, fonts and slide size of a PPTX template."""
    from sdpm.engine.analyzer import analyze_template as _analyze
    from sdpm.api import _find_template_in_dirs, get_templates_dirs

    if not template:
        raise FileNotFoundError("template is required.")

    path = Path(template)
    if not path.exists():
        found = _find_template_in_dirs(template, get_templates_dirs())
        if found is None:
            raise FileNotFoundError(f"Template not found: {template}")
        path = found

    return _analyze(path)


def _is_html_deck(deck_id: str) -> bool:
    """True when deck.json says outputFormat html; unreadable or non-object deck.json → False.

    Raises ValueError when deck.json names an invalid outputFormat.
    """
    from sdpm.engine.schema import read_deck_format

    return read_deck_format(deck_id) == "html"


def generate_pptx(deck_id: Annotated[str, Field(description='Deck directory path.')]) -> dict[str, Any]:
    """Build output.pptx. run_python already rebuilds after each edit; call this only for
    an explicit full build."""
    deck = Path(deck_id)
    if not (deck / "deck.json").is_file():
        # Refused before anything is written, the way show_deck and run_python refuse: a
        # name alone is not looked up, the deck folders that carry it are listed.
        from sdpm.api import similar_decks

        message = f"No deck at {deck_id}: pass the output_dir returned by init_deck_workspace."
        similar = similar_decks(deck_id)
        if similar:
            message += " Decks with that name: " + ", ".join(similar)
        raise ValueError(message)
    if _is_html_deck(deck_id):
        return {
            "output_format": "html",
            "message": "This deck is an HTML deck: no PPTX is built. run_python rebuilds output.html after every change.",
        }
    import shutil

    from sdpm.api import generate
    from sdpm.engine.publish import build_dir, next_build_rev, publish
    from sdpm.knowledge.assets import invalidate_manifest_cache

    invalidate_manifest_cache()
    # Built privately and published by rev, as run_python does: a concurrent build or
    # a download never sees a half-written output.pptx, and an older build never wins.
    rev = next_build_rev(deck)
    private = build_dir(deck)
    try:
        built = generate(json_path=deck_id, output_path=str(private / "output.pptx"))
        notes = Path(built["notes_path"]) if built.get("notes_path") else None
        publish(deck, rev, {"pptx": {"output.pptx": Path(built["output_path"]), "output.notes.md": notes}})
    finally:
        shutil.rmtree(private, ignore_errors=True)
    built["output_path"] = str(deck / "output.pptx")
    if notes is not None:
        built["notes_path"] = str(deck / "output.notes.md")
    return built


def _one_or_many(value: Any) -> Any:
    """An array argument given as one string is one value; None is none."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return value


#: Argument types of ``search_assets``; the remote server's wrapper uses the same ones.
AssetQueries = Annotated[list[str], BeforeValidator(_one_or_many), Field(
    max_length=10,
    description='Searches to run, at most 10; each is space-separated words that must all match. '
                'Empty lists the assets the filters select, or every source with its kinds and tags.',
)]
AssetLimit = Annotated[int, Field(ge=1, le=100, description='Max matches per query, or assets listed.')]
AssetSourceFilter = Annotated[list[str], BeforeValidator(_one_or_many), Field(
    max_length=50,
    description='Sources, one or more (an asset in any of them); names from the source listing.',
)]
AssetKindFilter = Annotated[list[str], BeforeValidator(_one_or_many), Field(
    max_length=50,
    description='Kinds, one or more: icon, logo, photo, illustration, diagram; assets that do not say stay in.',
)]
AssetThemeFilter = Annotated[list[str], BeforeValidator(_one_or_many), Field(
    max_length=50,
    description='Backgrounds the asset is placed on, one or more: dark, light; assets made for both, '
                'and assets that do not say, stay in.',
)]
AssetTagFilter = Annotated[list[str], BeforeValidator(_one_or_many), Field(
    max_length=50,
    description='Tags, one or more (an asset with any of them), from the source listing; '
                'assets without tags are left out.',
)]


def search_assets(
    queries: AssetQueries = [],
    limit: AssetLimit = 20,
    source_filter: AssetSourceFilter = [],
    kind_filter: AssetKindFilter = [],
    theme_filter: AssetThemeFilter = [],
    tag_filter: AssetTagFilter = [],
) -> dict[str, Any]:
    """Search icons, logos and images, bundled and the user's own. Each query word must match
    a key, alias or description from a word's start, even across words; a non-ASCII word may
    also match inside them or contain one of 2+ characters; case, width and kana are ignored.
    Order: all words whole in a key or alias; the rest; description only; ties: exact key or
    alias, shorter names. Filters apply together, to every query. Bundled ones are in English;
    the user's own may be named and tagged in the user's language. type is each source's own
    classification."""
    from sdpm.knowledge.assets import (
        _load_manifests,
        assets_install_command,
        catalog_installed,
        get_disabled_asset_sources,
        invalidate_manifest_cache,
        search_response,
        searchable_entries,
        source_descriptions,
    )
    from sdpm.knowledge.assets.download import install_status

    invalidate_manifest_cache()
    entries = _load_manifests()
    if not entries:
        status = install_status()
        return {
            "results": [],
            "sources": [],
            "assets_installed": False,
            "install_status": status,
            "error": _catalog_hint(status, assets_install_command()),
        }
    response = search_response(
        searchable_entries(entries),
        source_descriptions(),
        _one_or_many(queries),
        limit=limit,
        source_filter=source_filter,
        kind_filter=kind_filter,
        theme_filter=theme_filter,
        tag_filter=tag_filter,
        disabled_sources=get_disabled_asset_sources(),
    )
    if not catalog_installed():
        response["warning"] = _catalog_hint(install_status(), assets_install_command())
    return response


def _catalog_hint(status: dict, install_command: str) -> str:
    """What to tell the agent when the icon catalogs are missing."""
    if status["state"] == "running":
        return "Icon catalogs are being installed in the background; retry in a moment."
    return f"Icon catalogs are not installed. Run: {install_command}"


def list_styles() -> dict[str, Any]:
    """List design styles to choose one for apply_style."""
    from sdpm.entry import visible_styles

    return {"styles": visible_styles()}


def apply_style(
    deck_id: Annotated[str, Field(description='Deck directory path.')],
    style: Annotated[str, Field(description='Style name from list_styles.')],
    template: Annotated[str, Field(description='Template name.')] = "",
) -> dict[str, Any]:
    """Apply a style, and optionally a template, to a deck: writes specs/art-direction.html
    and fills deck.json."""
    from sdpm.api import apply_style as _apply_style

    return _apply_style(deck_dir=deck_id, style=style, template=template)


def list_templates() -> dict[str, Any]:
    """List PPTX templates. start_presentation already returns this list."""
    from sdpm.entry import visible_templates

    return {"templates": visible_templates()}


def list_guides(
    role: Annotated[str, Field(description='Role tag to filter by: orchestrator, composer, composer-pptx, composer-html, style, translate, management. Empty lists every guide.')] = "",
) -> dict[str, Any]:
    """Which guides exist and what each one decides: yours first, then the bundled ones.

    Call it when you need a guide you were not given, or when asked about sdpm itself.
    Pass a name from here to read_guides.
    """
    from sdpm.entry import guide_collection
    from sdpm.knowledge.reference import guides_listing

    return guides_listing(guide_collection(), role)


def read_guides(
    names: Annotated[list[str], Field(description='Guide names, as list_guides or your role document gave them.')],
) -> dict[str, Any]:
    """Read guides by name, returned as one text with a heading per guide.

    The names come from your role document, which names what this role must read before
    its first step, or from list_guides.
    """
    from sdpm.entry import guide_collection
    from sdpm.knowledge.reference import guides_result

    return guides_result(guide_collection(), names)


def code_to_slide(
    deck_id: Annotated[str, Field(description='Deck directory path.')],
    code: Annotated[str, Field(description='Source code.')],
    name: Annotated[str, Field(description='File name without .json.')],
    language: Annotated[str, Field(description='Language for highlighting.')] = "python",
    theme: Annotated[str, Field(description='dark or light.')] = "dark",
    x: Annotated[int, Field(description='Left edge, px.')] = 0,
    y: Annotated[int, Field(description='Top edge, px.')] = 0,
    width: Annotated[int, Field(description='Width, px.')] = 800,
    height: Annotated[int, Field(description='Height, px.')] = 300,
) -> dict[str, Any]:
    """Save code as a syntax-highlighted block in includes/<name>.json. Put it on a slide
    as {"type": "include", "src": "includes/<name>.json"}."""
    if _is_html_deck(deck_id):
        return {"error": "code_to_slide emits PPTX elements; in HTML decks write <pre><code> instead."}
    from sdpm.api import code_block as _code_block

    elements = _code_block(code=code, language=language, theme=theme, x=x, y=y, width=width, height=height)
    includes_dir = Path(deck_id) / "includes"
    includes_dir.mkdir(parents=True, exist_ok=True)
    include_path = includes_dir / f"{name}.json"
    import json

    include_path.write_text(json.dumps(elements, ensure_ascii=False), encoding="utf-8")
    return {
        "include_path": f"includes/{name}.json",
        "absolute_path": str(include_path),
        "element_count": len(elements),
    }


def grid(
    purpose: Annotated[str, Field(description='One line on what the layout is for (shown in the UI).')],
    spec: Annotated[str, Field(description='JSON: area {x,y,w,h}, columns, rows, gap; optional areas, items.')],
) -> dict[str, Any]:
    """Compute exact x/y/w/h for rows and columns from a CSS-Grid-like spec, instead of
    placing boxes by hand. Syntax: read_guides(["grid"])."""
    import json
    from sdpm.engine.layout.grid import compute_grid

    try:
        grid_spec = json.loads(spec)
    except (json.JSONDecodeError, TypeError) as e:
        return {"error": f"Invalid grid spec JSON: {e}"}
    try:
        return compute_grid(grid_spec)
    except (ValueError, KeyError) as e:
        return {"error": str(e)}


def arch_diagram(
    spec: Annotated[str, Field(description='Diagram JSON: direction, iconSize, children, connections.')],
    x: Annotated[int, Field(description='Area left edge, px.')] = 100,
    y: Annotated[int, Field(description='Area top edge, px.')] = 180,
    width: Annotated[int, Field(description='Area width, px; the diagram scales to fit.')] = 1720,
    height: Annotated[int, Field(description='Area height, px.')] = 800,
    theme: Annotated[str, Field(description='Slide background, dark or light.')] = "dark",
    pt_per_px: Annotated[float, Field(description='deck.json slideSize.ptPerPx.')] = 0.5,
) -> dict[str, Any]:
    """Lay out an architecture or flow diagram from groups, nodes and connections; returns
    placed slide elements and layout warnings. Schema:
    read_guides(["arch-layout-engine", "arch-elements"])."""
    import json
    from sdpm.engine.layout.render import render_architecture

    try:
        tree = json.loads(spec)
    except (json.JSONDecodeError, TypeError) as e:
        return {"error": f"Invalid diagram spec JSON: {e}"}
    return render_architecture(
        tree,
        x=x,
        y=y,
        width=width,
        height=height,
        theme=theme,
        include_metrics=True,
        pt_per_px=pt_per_px,
    )


# The guide catalogue used to ride in read_guides' description, because nothing listed
# the guides. list_guides does now, and a user's own guides would have been missing from
# a description fixed at import time anyway.
