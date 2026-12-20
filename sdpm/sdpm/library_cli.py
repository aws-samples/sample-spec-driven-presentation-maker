# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""JSON entry point the Local Web UI spawns for styles, templates and the organisation pack.

Reads one JSON object ``{"op": ..., ...}`` from stdin and writes one JSON value to
stdout. Exit 0 when an answer was written: a refused operation answers
``{"error": {"code", "message", "reasons"?}}``. Anything unexpected prints a traceback on
stderr and exits 1. The same protocol as ``sdpm.knowledge.assets.local_cli``; this one
lives outside ``sdpm.knowledge`` because it uses ``sdpm.api``.

Ops (``type`` is ``"style"`` or ``"template"``):

- ``styles``: every style with the organisation's policy applied, each with ``html``,
  ``kind``, ``hidden`` (the user's hidden names) and ``default`` / ``shadows`` when set.
- ``templates``: every template likewise, and ``metadata_updates``: the analysis cache
  entries (state.json ``template_metadata``) this call analysed, for the caller to store.
  This op writes nothing; the rows carry no file paths.
- ``locate {type, name}``: ``{"kind", "path"}`` of the file a name resolves to (user, then
  organisation, then built-in), or null.
- ``hide {type, name, hidden}``: ``{"hidden": names}``, the user's hidden names after the
  change, for the caller to store; refused with ``hide_refused``.
- ``reserved {type}``: ``{"names"}``, the organisation's names a user item cannot take.
- ``org_view``: the organisation pack (``sdpm.knowledge.orgpack.view.org_view``) and
  ``local``, where this machine reads it from.
- ``org_install {path}``: install the pack zip at ``path``; ``org_remove``: remove it.
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path
from typing import Any, Callable, Optional

#: The most refusal reasons an answer lists; the rest are counted in one more line.
MAX_REASONS = 50

_TYPES = {"style": ("styles", ".html"), "template": ("templates", ".pptx")}


class Refused(Exception):
    """A request this entry point answers with ``{"error": ...}``."""

    def __init__(self, code: str, message: str, reasons: Optional[list[str]] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.reasons = list(reasons or [])


def _type(request: dict) -> str:
    kind = request.get("type")
    if kind not in _TYPES:
        raise Refused("invalid_request", "type must be style or template")
    return kind


def _name(request: dict) -> str:
    name = request.get("name")
    if not isinstance(name, str) or not name:
        raise Refused("invalid_request", "name must be a non-empty string")
    return name


def _org_names(kind: str) -> set[str]:
    from sdpm.api import local_org

    _policy, layer = local_org()
    if layer is None:
        return set()
    return set(layer.styles if kind == "style" else layer.templates)


def _layers(kind: str) -> list[tuple[str, Path]]:
    from sdpm.api import get_style_layers, get_template_layers

    return get_style_layers() if kind == "style" else get_template_layers()


def _find(kind: str, name: str, layers: list[tuple[str, Path]], org_names: set[str]) -> Optional[tuple[str, Path]]:
    """``(layer kind, path)`` of the first layer holding ``name``; organisation files only for its names."""
    from sdpm.knowledge.reference import is_style_name

    suffix = _TYPES[kind][1]
    filename = name if name.endswith(suffix) else name + suffix
    if not is_style_name(filename):
        return None
    stem = filename[: -len(suffix)]
    for layer_kind, directory in layers:
        if layer_kind == "org" and stem not in org_names:
            continue
        path = directory / filename
        if path.is_file():
            return layer_kind, path
    return None


def _locate(request: dict) -> Optional[dict]:
    kind = _type(request)
    found = _find(kind, _name(request), _layers(kind), _org_names(kind))
    return None if found is None else {"kind": found[0], "path": str(found[1])}


def _styles(_request: dict) -> dict:
    from sdpm.api import library_styles
    from sdpm.config import get_hidden_builtins
    from sdpm.knowledge.hidden import mark_hidden

    layers, org_names = _layers("style"), _org_names("style")
    rows = mark_hidden(library_styles(), get_hidden_builtins("styles"))
    styles = []
    for row in rows:
        found = _find("style", row["name"], layers, org_names)
        html = found[1].read_text(encoding="utf-8") if found is not None else ""
        styles.append({**row, "html": html})
    return {"styles": styles}


def _cache_key(row: dict) -> str:
    return {"builtin": f"builtin:{row['name']}", "org": f"org:{row['name']}"}.get(row["kind"], row["name"])


def _stamp(path: Path) -> str:
    info = path.stat()
    return f"{info.st_mtime_ns}:{info.st_size}"


def _templates(_request: dict) -> dict:
    """The template rows, analysing each one whose cache entry is missing or (organisation) stale."""
    from sdpm.api import library_templates
    from sdpm.config import get_builtin_template_notes, get_hidden_builtins, get_state
    from sdpm.engine.analyzer import analyze_template
    from sdpm.knowledge.hidden import mark_hidden

    # Before get_state(): the notes' legacy migration rewrites template_metadata.
    notes = get_builtin_template_notes()
    metadata = get_state().get("template_metadata") or {}
    layers, org_names = _layers("template"), _org_names("template")
    rows = mark_hidden(library_templates(metadata, notes), get_hidden_builtins("templates"))
    updates: dict[str, dict] = {}
    for row in rows:
        found = _find("template", row["name"], layers, org_names)
        if found is None:
            continue
        key = _cache_key(row)
        entry = metadata.get(key) if isinstance(metadata.get(key), dict) else {}
        stamp = _stamp(found[1]) if row["kind"] == "org" else None
        if entry.get("theme_colors") is not None and (stamp is None or entry.get("stamp") == stamp):
            continue
        try:
            result = analyze_template(found[1])
        except Exception:  # noqa: BLE001 - an unreadable template lists with empty fields
            row.update(theme_colors={}, fonts={}, layout_count=0)
            continue
        analysed = {"theme_colors": result.get("theme_colors", {}), "fonts": result.get("fonts", {}),
                    "layout_count": len(result.get("layouts", []))}
        row.update(analysed)
        updates[key] = {**entry, **analysed, **({"stamp": stamp} if stamp is not None else {})}
    return {"templates": rows, "metadata_updates": updates}


def _hide(request: dict) -> dict:
    from sdpm.api import library_styles, library_templates
    from sdpm.config import get_hidden_builtins
    from sdpm.knowledge.hidden import hide_error, updated_hidden

    kind = _type(request)
    name = _name(request)
    hidden = request.get("hidden")
    if not isinstance(hidden, bool):
        raise Refused("invalid_request", "hidden must be true or false")
    current = get_hidden_builtins(_TYPES[kind][0])
    if hidden:
        rows = library_styles() if kind == "style" else library_templates({})
        error = hide_error(rows, current, name)
        if error:
            raise Refused("hide_refused", error)
    return {"hidden": updated_hidden(current, name, hidden)}


def _reserved(request: dict) -> dict:
    return {"names": sorted(_org_names(_type(request)))}


def _org_view(_request: dict) -> dict:
    from sdpm.knowledge.orgpack import local
    from sdpm.knowledge.orgpack.view import local_view, org_view

    state = local.local_state()
    return {**org_view(state.layer), "local": local_view(state)}


def _capped(reasons: list[str]) -> list[str]:
    if len(reasons) <= MAX_REASONS:
        return reasons
    return [*reasons[:MAX_REASONS], f"and {len(reasons) - MAX_REASONS} more"]


def _org_install(request: dict) -> dict:
    from sdpm.knowledge.orgpack import local

    path = request.get("path")
    if not isinstance(path, str) or not path or not Path(path).is_file():
        raise Refused("invalid_request", "path must name a zip file")
    try:
        result = local.install(Path(path))
    except local.InstallRefused as refused:
        raise Refused(refused.code, refused.message, _capped(refused.reasons)) from None
    return {"pack": {"name": result.name, "version": result.version}, "same": result.same,
            "counts": result.counts, "notices": result.notices}


def _org_remove(_request: dict) -> dict:
    from sdpm.knowledge.orgpack import local

    try:
        local.remove()
    except local.InstallRefused as refused:
        raise Refused(refused.code, refused.message, refused.reasons) from None
    return {"removed": True}


_OPS: dict[str, Callable[[dict], Any]] = {
    "styles": _styles,
    "templates": _templates,
    "locate": _locate,
    "hide": _hide,
    "reserved": _reserved,
    "org_view": _org_view,
    "org_install": _org_install,
    "org_remove": _org_remove,
}


def handle(request: Any) -> Any:
    """The answer to one request; raises Refused for a refused one."""
    if not isinstance(request, dict) or request.get("op") not in _OPS:
        raise Refused("invalid_request", f"op must be one of {', '.join(sorted(_OPS))}")
    return _OPS[request["op"]](request)


def main() -> None:
    try:
        try:
            request = json.loads(sys.stdin.read())
        except json.JSONDecodeError as error:
            raise Refused("invalid_request", f"The request is not JSON: {error}") from None
        answer = handle(request)
    except Refused as refused:
        error = {"code": refused.code, "message": refused.message}
        if refused.reasons:
            error["reasons"] = refused.reasons
        answer = {"error": error}
    except Exception:  # noqa: BLE001 - the caller reports any other failure as a 500
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)
    sys.stdout.write(json.dumps(answer))
    sys.stdout.flush()
    sys.exit(0)


if __name__ == "__main__":
    main()
