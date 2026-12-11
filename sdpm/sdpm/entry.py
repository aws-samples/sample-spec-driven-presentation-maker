# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Role entry payloads — everything a role needs before its first real step.

Each ``start_*`` function returns the role document plus what that role always
reads at the start of its work, so a model gets its role and its inputs in one
call instead of six to eight. The payload is split in two:

- ``static`` — deck-independent and user-independent (the role document). Identical across
  calls and across users, so an outer agent may cache it per build (L4 places it in the
  system prompt).
- ``listing`` — every guide this role can see, by name and description. Outside ``static``
  because a user's own guides shadow the bundled ones, so it depends on who is calling. What
  a role must read is named in its workflow document; the bodies come from ``read_guides``.
- ``deck`` / role-specific keys — dynamic, per invocation.

Servers bind these through :mod:`sdpm.tools`; the remote server materialises
the deck from S3 into a temporary directory and calls the same functions.
Path-based on purpose: no transport or storage knowledge lives here.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sdpm.config import REFERENCES_DIR

_WORKFLOWS_DIR = REFERENCES_DIR / "workflows"
# No module-level guides directory on purpose: every guide body goes through the collection
# (`guide_collection` → `guides_by_name`), which is what applies the frontmatter contract, the
# size cap, the reservation and the user's own guides. A path here invites a second reader.

_DEFAULT_BASE_STYLE = "typographic"  # the bundled style a style author imitates when none is named

# ``demo-1`` / ``demo-2`` / … form one override group; later slides inherit from
# the first (lowest number). Slugs without a ``-<n>`` suffix belong to no group.
_GROUP_MEMBER = re.compile(r"^(.+)-(\d+)$")

# Role documents and specs read once, keyed by (directory, name). None (the default)
# reads the files on every call, so editing a checkout under a running local server
# takes effect at once; a server whose references cannot change while it runs (the
# cloud image) turns the cache on with preload_references().
_reference_cache: dict[tuple[Path, str], str] | None = None


def _read_reference(directory: Path, name: str) -> str:
    from sdpm.knowledge.reference import read_docs

    cache = _reference_cache
    if cache is not None and (directory, name) in cache:
        return cache[(directory, name)]
    content = read_docs(directory, [name])[0]["content"]
    if cache is not None:
        cache[(directory, name)] = content
    return content


# The bundled guides' raw text, keyed by directory. Separate from _reference_cache
# because that one holds frontmatter-stripped content: a guide's metadata has to survive
# the read. Same None-means-uncached rule, flipped by the same preload_references().
_guide_cache: dict[Path, list[dict[str, str]]] | None = None


def _guide_entries(directory: Path) -> list[dict[str, str]]:
    """Every guide in one directory, raw, as collection source entries.

    Raw rather than frontmatter-stripped: the one parse in ``guide_meta`` needs the
    metadata and produces the stripped body itself, so stripping here would mean parsing
    the file twice and risking two answers about what the text is.

    A directory that does not exist yields nothing, so a user with no guides of their own
    costs no error. Only the bundled directory is ever cached: a user's guides live in a
    store that changes under a running process.
    """
    from sdpm.knowledge.reference import BUNDLED_GUIDES_DIR

    cache = _guide_cache
    if cache is not None and directory in cache:
        return cache[directory]
    entries = (
        [
            {"name": path.stem, "location": str(path), "text": _guide_text(path)}
            for path in sorted(directory.glob("*.md"))
        ]
        if directory.is_dir()
        else []
    )
    if cache is not None and directory == BUNDLED_GUIDES_DIR:
        cache[directory] = entries
    return entries


def _guide_text(path: Path) -> str:
    """One guide file's text, reading no more of it than deciding its fate can need.

    The guides directory is the user's own, so a stray file of any size can sit in it and
    every ``start_*`` walks the directory. One character past the cap is enough for
    ``guide_meta`` to reject it on size, and the frontmatter it checks first is at the top
    either way, so the reported cause is the same as reading the whole file would give.

    A file this cannot read becomes ``""``, which ``guide_meta`` rejects, so the entry lands
    in the collection's ``invalid`` list beside the valid guides. Raising instead took down
    every caller: one stray byte that is not UTF-8 in one file made ``start_presentation``,
    ``start_style``, ``list_guides``, ``read_guides`` and ``init_deck_workspace`` all raise
    ``UnicodeDecodeError``, because each of them walks this directory. The directory belongs
    to the user, and anything can end up in it — a half-written file, a stray binary, a
    name ending ``.md`` that is really a directory.
    """
    from sdpm.knowledge.reference import GUIDE_MAX_BYTES

    try:
        with path.open(encoding="utf-8") as handle:
            return handle.read(GUIDE_MAX_BYTES + 1)
    except (UnicodeDecodeError, OSError):
        return ""


def bundled_guide_entries() -> list[dict[str, str]]:
    """The guides bundled in this installation, as collection source entries.

    The last source of any collection. A server whose user guides live in S3 merges its
    own group over this one and keeps the cache semantics of :func:`_guide_entries`.
    """
    from sdpm.knowledge.reference import BUNDLED_GUIDES_DIR

    return _guide_entries(BUNDLED_GUIDES_DIR)


def guide_collection() -> dict[str, Any]:
    """The local guide collection: the user's guides first, the bundled ones last.

    Built per call, so a guide added or edited in a checkout or in the user's directory
    takes effect on the next call. The remote builds the same object from S3 bodies and
    passes it in instead.
    """
    from sdpm.api import get_guides_dirs
    from sdpm.knowledge.reference import BUNDLED_GUIDES_DIR, build_collection

    return build_collection(
        [
            ("builtin" if directory == BUNDLED_GUIDES_DIR else "user", _guide_entries(directory))
            for directory in get_guides_dirs()
        ]
    )


def preload_references() -> None:
    """Read every role document and spec the entry payloads use, and serve them from memory from now on.

    For a server whose bundled references cannot change for the life of its process.
    """
    global _reference_cache, _guide_cache
    if _reference_cache is None:
        _reference_cache = {}
    if _guide_cache is None:
        _guide_cache = {}
    for role in ("orchestrator", "composer", "composer-html", "style", "translate"):
        _workflow(role)
    # Only the entries, never a guide body through ``_read_reference``. That generic reader
    # skips the frontmatter check, the size cap, the source label, the reservation and the
    # user's own guides, so warming one here put a body in the process that no guide surface
    # would have returned. Nothing read it once ``format_notes`` stopped falling back to the
    # bundled file, which made it a bypass holding dead bytes.
    from sdpm.knowledge.reference import BUNDLED_GUIDES_DIR

    _guide_entries(BUNDLED_GUIDES_DIR)


def _workflow(role: str) -> str:
    return _read_reference(_WORKFLOWS_DIR, role)


# The tag set each entry point calls with. A guide is listed for a role when its own tags
# intersect this set, so a guide tagged `composer` reaches both composer modes and one
# tagged `composer-pptx` reaches only the slide-JSON mode. No set contains `management`:
# those guides are about sdpm itself and are found by listing, not by starting a role.
_ROLE_TAGS = {
    "orchestrator": {"orchestrator"},
    "composer-pptx": {"composer", "composer-pptx"},
    "composer-html": {"composer", "composer-html"},
    "style": {"style"},
    "translate": {"translate"},
}


def guide_payload(collection: dict[str, Any], tags: set[str]) -> dict[str, Any]:
    """The guide part of a successful ``start_*`` return: a listing, no bodies.

    ``listing`` is everything the call can see, invalid entries included. What this role
    must read is named in its workflow document, which a user guide cannot shadow; the
    text comes from ``read_guides``, by name.

    The bodies are not here because this payload is a tool result, and a client files a
    result past 30,000 characters and shows the model only its ends. Carrying them made
    that limit depend on the collection's contents: about 4,000 characters per guide, on a
    payload whose deck part already takes 14,000. A name costs 15, so the entry payload
    stops growing as the collection does.

    Deliberately not under ``static``: ``agent.composition._process_cache_key`` shares any
    pick under ``static.`` across every user, and a user's own guide is in this listing.
    """
    from sdpm.knowledge.reference import select_guides

    listing: dict[str, Any] = {
        **select_guides(collection, tags),
        "invalid": collection["invalid"],
    }
    # A lossy shadow is only ever reported in a listing, and list_guides is the call a
    # role has no reason to make, so this listing has to carry it too.
    if collection.get("warnings"):
        listing["warnings"] = collection["warnings"]
    return {"listing": listing}


# Orchestrator notes per deck format: the guide init_deck_workspace returns as
# ``format_notes``. PPTX has none — orchestrator.md covers it.
_FORMAT_NOTES = {"html": "html-deck"}


def format_notes(output_format: str, collection: Callable[[], dict[str, Any]] | None = None) -> str | None:
    """What the orchestrator writes into the specs for this format; None when it needs nothing extra.

    Resolved through the collection, not read out of the bundled directory. The name is a
    guide's, so a guide of the user's own carrying it wins here exactly as it wins
    ``read_guides`` and the listing — otherwise this one payload hands the orchestrator a body
    that no other surface would give it, and nothing reports the disagreement. Measured: with
    a user ``html-deck`` installed, ``read_guides`` returned theirs and this returned the
    bundled one.

    ``collection`` builds the caller's; omitted, the local one is built. A server whose user
    guides live in S3 passes its own, because this body is then user-specific and must not be
    cached beside the bundled references. It is a callable so that it is not called at all for
    a format with no notes — on the remote, building one is an S3 listing.
    """
    name = _FORMAT_NOTES.get(output_format)
    if not name:
        return None
    from sdpm.knowledge.reference import guides_by_name

    resolved = collection() if collection is not None else guide_collection()
    # No fallback to the bundled file. There is no case for one: the bundled guide is always
    # in the collection, and a user guide that took its name and failed to parse never wins,
    # so a collection without this name is a broken invariant rather than a situation to
    # paper over. A fallback here was also the bypass this function was changed to close —
    # measured: an empty collection still returned the bundled body.
    return guides_by_name(resolved, [name])[name]


def _read_text(path: Path) -> str | None:
    return path.read_text(encoding="utf-8") if path.is_file() else None


_ART_DIRECTION = "specs/art-direction.html"


def _art_direction_toc(deck_path: Path) -> dict[str, Any] | None:
    """The composer's map of the deck's style; None when the deck has none.

    The style is the largest input a composer has, so it gets a table of contents
    instead of the file and reads the parts it needs. One line per ``style_toc``
    block (the ``<style>`` block, each ``.slide`` with the comments that describe
    it): ``"<start>-<end>: <comments>"``, 1-based and inclusive, the block's first
    text where it has no comments. An empty ``toc`` means the file has no such
    blocks; ``lines`` is its length either way.
    """
    html = _read_text(deck_path / _ART_DIRECTION)
    if html is None:
        return None
    from sdpm.api import style_toc

    toc = [f"{e['start']}-{e['end']}: {e.get('comment') or e['text']}" for e in style_toc(html)]
    return {"path": _ART_DIRECTION, "lines": len(html.splitlines()), "toc": toc}


def _styles() -> list[dict]:
    from sdpm.api import get_styles_dirs, list_styles_filtered
    from sdpm.config import get_state

    # Every style, with its pin flag: a style author draws on the whole catalogue.
    return list_styles_filtered(get_styles_dirs(), get_state().get("pinned_styles", []), include_all=True)


def _templates() -> list[dict]:
    from sdpm.api import get_templates_dirs, list_templates_with_metadata
    from sdpm.config import get_builtin_template_notes, get_state

    return list_templates_with_metadata(
        get_templates_dirs(), get_state().get("template_metadata", {}), get_builtin_template_notes()
    )


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


def start_presentation(
    *,
    templates: list[dict] | None = None,
    output_dir: str | None = None,
    collection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Orchestrator entry: role document (``static``), the guides tagged for the role,
    and the environment it always asks about first.

    The styles come from ``list_styles``, which the orchestrator calls when it picks
    one. Keyword overrides let a server whose templates or guides live elsewhere (S3)
    supply its own; the local filesystem is the default.
    """
    if templates is None:
        templates = _templates()
    if output_dir is None:
        from sdpm.api import _get_output_base_dir

        output_dir = str(_get_output_base_dir())
    if collection is None:
        collection = guide_collection()
    return {
        "static": {"workflow": _workflow("orchestrator")},
        **guide_payload(collection, _ROLE_TAGS["orchestrator"]),
        "templates": templates,
        "output_dir": output_dir,
    }


# ---------------------------------------------------------------------------
# Composer
# ---------------------------------------------------------------------------


def _group_of(slug: str) -> tuple[str, int] | None:
    m = _GROUP_MEMBER.match(slug)
    return (m.group(1), int(m.group(2))) if m else None


def _group_heads(present: list[str], assigned: set[str]) -> set[str]:
    """Group heads that an assigned slide inherits from but that are not assigned."""
    by_group: dict[str, list[tuple[int, str]]] = {}
    for slug in present:
        g = _group_of(slug)
        if g:
            by_group.setdefault(g[0], []).append((g[1], slug))
    heads: set[str] = set()
    for slug in assigned:
        g = _group_of(slug)
        if not g or len(by_group.get(g[0], [])) < 2:
            continue
        head = min(by_group[g[0]])[1]
        if head != slug and head not in assigned:
            heads.add(head)
    return heads


def _template_analysis(deck_json: dict) -> dict | None:
    template = deck_json.get("template") or ""
    if not template:
        return None
    from sdpm.api import _find_template_in_dirs, get_templates_dirs
    from sdpm.engine.analyzer import analyze_template

    path = Path(template)
    if not path.exists():
        found = _find_template_in_dirs(template, get_templates_dirs())
        if found is None:
            return None
        path = found
    try:
        return analyze_template(path)
    except Exception:  # analysis is an aid, never a blocker
        return None


_TEMPLATE_HTML_KEYS = ("slideSize", "ptScale", "fonts", "themeColors", "ground")


def _template_html(deck_json: dict, deck_path: Path) -> dict | None:
    """``template_html_view`` of the deck's template; None when it has none or it cannot be resolved."""
    if not deck_json.get("template"):
        return None
    from sdpm.api import _resolve_template, get_templates_dirs

    try:
        path, _ = _resolve_template(deck_json, deck_path, get_templates_dirs())
    except Exception:
        return None
    return template_html_view(path)


def template_html_view(template_path: str | Path, *, cache_root: str | Path | None = None) -> dict | None:
    """The HTML composer's view of a template: template.json, curated layouts only.

    All layouts when the template curates none. ``decorations_status`` reports, in
    the preview-unavailable shape, that the decoration artwork cannot be rendered
    (LibreOffice / poppler missing and no bundled or cached SVGs); None otherwise.
    ``cache_root`` overrides the template-conversion cache directory. An aid, never
    a blocker: any failure returns None.
    """
    from sdpm.engine.html.decorations import decoration_tools_status
    from sdpm.engine.html.template import decorations_complete, load_template_html

    try:
        converted = load_template_html(Path(template_path), decorations=False, cache_root=cache_root)
    except Exception:
        return None
    info = converted.info
    layouts = list(info.get("layouts", []))
    view: dict[str, Any] = {key: info.get(key) for key in _TEMPLATE_HTML_KEYS}
    view["layouts"] = [layout for layout in layouts if layout.get("curated")] or layouts
    rendered = decorations_complete(info, converted.dir / "layouts")
    view["decorations_status"] = None if rendered else decoration_tools_status()
    return view


_COMPOSER_MODES = ("pptx", "html")


def _composer_static(mode: str) -> dict[str, str]:
    # The slide format arrives as a guide: slide-json-spec is tagged composer-pptx and
    # slide-html-spec composer-html, both with always, so the mode's tag set picks it.
    return {"workflow": _workflow("composer-html" if mode == "html" else "composer")}


def _existing_slides(slides_dir: Path, present: list[str], assigned: list[str], suffix: str) -> dict[str, dict]:
    """Assigned slides' text keyed by slug, plus read-only override-group heads."""
    assigned_set = set(assigned)
    wanted = [s for s in present if s in assigned_set]
    heads = _group_heads(present, assigned_set)
    existing: dict[str, dict] = {}
    for slug in wanted + sorted(heads):
        entry: dict[str, Any] = {suffix: (slides_dir / f"{slug}.{suffix}").read_text(encoding="utf-8")}
        if slug in heads:
            entry["readonly"] = True
        existing[slug] = entry
    return existing


def start_composing(
    deck_dir: str | Path | None = None,
    assigned_slugs: list[str] | None = None,
    *,
    deck_id: str | None = None,
    template_analysis: dict | None = None,
    template_html: dict | None = None,
    mode: str = "pptx",
    collection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Composer entry.

    Without ``deck_dir`` returns the role document and the mode's guides, without a
    deck. With a deck, validates the specs first; when they fail, returns
    ``{"specs_ok": False, "errors": [...]}`` and nothing else — no role document and
    no guides, because a composer must not start from broken specs. Otherwise returns
    ``static`` and the guide payload plus ``deck``: the specs (the style as
    ``art_direction_toc``, a table of contents of specs/art-direction.html the composer
    reads parts of), deck.json, template analysis, and the assigned slides' JSON (with
    read-only override-group heads the assigned slides inherit from). The slide format
    arrives among ``guides``, which also name the rest.

    ``mode`` is the composer mode the spawner chose: ``"pptx"`` (slide JSON) or
    ``"html"`` (slide HTML). ``static`` depends only on the mode. A mode that does
    not match deck.json ``outputFormat`` returns ``specs_ok`` false with the deck's
    format as ``mode``. In html mode the deck part carries the slides' HTML, the
    deck-root ``deck.css`` (``deck_css``, None when absent) and ``template_html``
    instead of ``template_analysis``.

    ``deck_id`` labels the payload when ``deck_dir`` is a materialised copy of a deck
    that lives elsewhere; ``template_analysis`` likewise lets such a server supply the
    analysis of a template the local filesystem cannot see (``template_html`` is the
    html-mode counterpart, a ``template_html_view`` result), and ``collection`` the
    guides of a user whose guides live in S3.
    """
    if mode not in _COMPOSER_MODES:
        return {"specs_ok": False, "errors": ['mode must be "pptx" or "html"'], "warnings": []}
    static = _composer_static(mode)
    if collection is None:
        collection = guide_collection()
    if deck_dir is None or str(deck_dir) == "":
        return {"static": static, **guide_payload(collection, _ROLE_TAGS[f"composer-{mode}"])}

    from sdpm.api import check_specs
    from sdpm.engine.schema import deck_output_format

    assigned = list(assigned_slugs or [])
    deck_path = Path(deck_dir)
    verdict = check_specs(deck_path, assigned or None)
    if not verdict.get("ok"):
        return {"specs_ok": False, "errors": verdict.get("errors", []), "warnings": verdict.get("warnings", [])}

    deck_json = json.loads((deck_path / "deck.json").read_text(encoding="utf-8"))
    try:
        fmt = deck_output_format(deck_json)
    except ValueError as exc:
        return {"specs_ok": False, "errors": [str(exc)], "warnings": verdict.get("warnings", [])}
    if fmt != mode:
        return {
            "specs_ok": False,
            "errors": [f'deck outputFormat is {fmt}; call start_composing(deck_id, assigned_slugs, mode="{fmt}")'],
            "warnings": verdict.get("warnings", []),
            "mode": fmt,
        }

    # After the four failure branches: they return no guide payload, so it is built here.
    guides = guide_payload(collection, _ROLE_TAGS[f"composer-{mode}"])
    specs = deck_path / "specs"
    slides_dir = deck_path / "slides"
    suffix = "html" if mode == "html" else "json"
    present = sorted(p.stem for p in slides_dir.glob(f"*.{suffix}")) if slides_dir.is_dir() else []
    existing = _existing_slides(slides_dir, present, assigned, suffix)

    if mode == "html":
        return {
            "static": static,
            **guides,
            "deck": {
                "deck_id": deck_id or str(deck_path),
                "deck": deck_json,
                "brief": _read_text(specs / "brief.md"),
                "outline": _read_text(specs / "outline.md"),
                "art_direction_toc": _art_direction_toc(deck_path),
                "deck_css": _read_text(deck_path / "deck.css"),
                "template_html": template_html if template_html is not None else _template_html(deck_json, deck_path),
                "assigned_slugs": assigned,
                "slides_present": present,
                "existing_slides": existing,
                "specs_ok": True,
                "warnings": verdict.get("warnings", []),
            },
        }

    return {
        "static": static,
        **guides,
        "deck": {
            "deck_id": deck_id or str(deck_path),
            "deck": deck_json,
            "brief": _read_text(specs / "brief.md"),
            "outline": _read_text(specs / "outline.md"),
            "art_direction_toc": _art_direction_toc(deck_path),
            "template_analysis": template_analysis if template_analysis is not None else _template_analysis(deck_json),
            "assigned_slugs": assigned,
            "slides_present": present,
            "existing_slides": existing,
            "specs_ok": True,
            "warnings": verdict.get("warnings", []),
        },
    }


# ---------------------------------------------------------------------------
# Style
# ---------------------------------------------------------------------------


def start_style(
    base: str = "",
    *,
    styles: list[dict] | None = None,
    base_html: str | None = None,
    collection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Style entry: role document, the guides tagged ``style``, the style catalogue, and
    one bundled style to imitate.

    Keyword overrides serve a server whose styles or guides live elsewhere (S3).
    """
    name = base or _DEFAULT_BASE_STYLE
    if styles is None:
        styles = _styles()
    if base_html is None:
        from sdpm.api import _find_style_in_dirs, get_styles_dirs

        path = _find_style_in_dirs(name, get_styles_dirs())
        if path is None:
            raise FileNotFoundError(f"Style not found: {name}")
        base_html = path.read_text(encoding="utf-8")
    if collection is None:
        collection = guide_collection()
    return {
        "static": {"workflow": _workflow("style")},
        **guide_payload(collection, _ROLE_TAGS["style"]),
        "styles": styles,
        "base": {"name": name, "html": base_html},
    }


# ---------------------------------------------------------------------------
# Translate
# ---------------------------------------------------------------------------


def start_translation(
    deck_dir: str | Path,
    language: str,
    *,
    collection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Translate entry: role document, the guides tagged ``translate``, and the source
    deck's shape."""
    deck_path = Path(deck_dir)
    deck_json_path = deck_path / "deck.json"
    if not deck_json_path.is_file():
        raise FileNotFoundError(f"Not an sdpm deck (deck.json missing): {deck_path}")
    from sdpm.engine.schema import deck_output_format

    deck_json = json.loads(deck_json_path.read_text(encoding="utf-8"))
    if deck_output_format(deck_json) == "html":
        raise ValueError("start_translation supports PPTX decks only; this deck has outputFormat html")
    if not _LANGUAGE_TAG.fullmatch(language):
        # The tag becomes part of the sibling's folder name and its deck.json language.
        raise ValueError(f"language must be a BCP 47 tag such as ja or pt-BR: {language!r}")
    slides_dir = deck_path / "slides"
    present = sorted(p.stem for p in slides_dir.glob("*.json")) if slides_dir.is_dir() else []
    sibling = deck_path.with_name(f"{deck_path.name}-{language}")
    # The sibling is created here, the one step outside a deck folder, so that extraction
    # and application run inside it through run_python (translate_extract / translate_apply).
    sibling_exists = sibling.exists()
    if not sibling_exists:
        _translate_script("translate_extract").create_sibling(deck_path, sibling, language)
    if collection is None:
        collection = guide_collection()
    return {
        "static": {"workflow": _workflow("translate")},
        **guide_payload(collection, _ROLE_TAGS["translate"]),
        "deck": {
            "deck_id": str(deck_path),
            "deck": deck_json,
            "slides_present": present,
            "language": language,
            "sibling": str(sibling),
            "sibling_exists": sibling_exists,
        },
    }


# A BCP 47 tag (language, then subtags), e.g. ja, en-US, zh-Hant-TW.
_LANGUAGE_TAG = re.compile(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*")


def _translate_script(name: str):
    """One of the translate scripts in the skill's scripts/: the CLI and the MCP path run
    the same code."""
    import importlib.util

    from sdpm.config import SCRIPTS_DIR

    spec = importlib.util.spec_from_file_location(f"sdpm_{name}", SCRIPTS_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
