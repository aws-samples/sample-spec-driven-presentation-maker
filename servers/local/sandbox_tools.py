# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Sandboxed Python execution tools — shared by server.py and server_acp.py.

These tools run user code in restricted subprocesses with optional
deck file I/O via sandbox functions. Not ACP-specific.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field


def _rejection_message(violations: list[str]) -> str:
    """Build an error message that helps the LLM rewrite rejected code."""
    lines = ["Code rejected by sandbox:"]
    lines.extend(f"  {v}" for v in violations)
    lines.append("")
    lines.append("Use sandbox functions instead:")
    lines.append("  read_json(path) → dict    write_json(path, data)")
    lines.append("  read_text(path) → str     write_text(path, text)")
    lines.append('  list_files(subdir=".") → list[str]  (folders end with "/")')
    return "\n".join(lines)


def _similar_decks(deck_id: str, limit: int = 5) -> list[str]:
    """Deck folders in the output directory named ``<name>`` or ``…-<name>`` (deck folders are
    ``YYYYMMDD-HHMM-<name>``), where ``<name>`` is the last part of *deck_id*; newest first."""
    name = Path(deck_id).name if deck_id else ""
    if not name:
        return []
    from sdpm.api import _get_output_base_dir

    try:
        root = _get_output_base_dir()
        found = [p for p in root.iterdir() if p.is_dir() and (p.name == name or p.name.endswith(f"-{name}"))]
    except OSError:
        return []
    return [str(p) for p in sorted(found, key=lambda p: p.name, reverse=True)[:limit]]


def _build_snapshot(deck_dir: Path, broken_links: list[str] | None = None) -> dict[str, tuple[int, int]]:
    """Snapshot (mtime_ns, size) of files that affect the built PPTX.

    Used to detect whether a run_python execution changed the deck, so the
    output.pptx artifact can be rebuilt automatically. specs/outline.md is
    included because slide order comes from the outline. HTML decks also
    watch slides/*.html, specs/art-direction.html and deck.css (output.html).

    A symlink whose target is missing is left out of the snapshot; its deck-relative
    path is appended to *broken_links* when that list is given, so the caller can
    report it.
    """
    from sdpm.engine.schema import read_deck_format

    snap: dict[str, tuple[int, int]] = {}
    try:
        html_deck = read_deck_format(deck_dir) == "html"
    except ValueError:
        html_deck = False
    rels = ["deck.json", "presentation.json", "specs/outline.md"]
    # includes/*.html: an htmlBlock element's HTML (sdpm.engine.interactive).
    globs = [("slides", "*.json"), ("includes", "*.json"), ("includes", "*.html")]
    if html_deck:
        rels += ["specs/art-direction.html", "deck.css"]
        globs.append(("slides", "*.html"))
    for rel in rels:
        p = deck_dir / rel
        if p.is_file():
            st = p.stat()
            snap[rel] = (st.st_mtime_ns, st.st_size)
    for sub, pattern in globs:
        d = deck_dir / sub
        if d.is_dir():
            for p in d.glob(pattern):
                try:
                    st = p.stat()
                except FileNotFoundError:
                    # glob() lists a symlink whose target is missing; stat() follows it.
                    if broken_links is not None:
                        broken_links.append(f"{sub}/{p.name}")
                    continue
                snap[f"{sub}/{p.name}"] = (st.st_mtime_ns, st.st_size)
    return snap


# Deck files the local server and its tools write, not the code: build outputs (this
# call's or a sibling composer's), build state.
_SYSTEM_PATHS = ("output.pptx", "output.notes.md", "output.html", "preview/", "compose/", "_work/")
_NOT_SAVED_LISTED = 20


def _unkept_snapshot(deck_dir: Path) -> dict[str, tuple[int, int]]:
    """Snapshot (mtime_ns, size) of the files outside the places a deck keeps.

    Hidden paths, __pycache__ and the files in _SYSTEM_PATHS are left out: the code
    did not write them. The diff of two snapshots taken around a run is what the run
    wrote that the cloud server would not save.
    """
    from sdpm.engine.schema import is_kept_deck_path

    def skipped(rel: str, name: str) -> bool:
        return name.startswith(".") or name == "__pycache__" or is_kept_deck_path(rel) or rel.startswith(_SYSTEM_PATHS)

    snap: dict[str, tuple[int, int]] = {}
    for root, dirs, files in os.walk(deck_dir):
        base = Path(root).relative_to(deck_dir).as_posix()
        prefix = "" if base == "." else base + "/"
        dirs[:] = [d for d in dirs if not skipped(prefix + d + "/", d)]
        for name in files:
            rel = prefix + name
            if skipped(rel, name):
                continue
            try:
                st = os.stat(os.path.join(root, name), follow_symlinks=False)
            except OSError:
                continue
            snap[rel] = (st.st_mtime_ns, st.st_size)
    return snap


def _not_saved_notice(paths: list[str]) -> str:
    """The run_python result line for files the cloud server would not save."""
    from sdpm.engine.schema import KEPT_DECK_PATHS, READ_ONLY_DECK_PATH

    listed = ", ".join(paths[:_NOT_SAVED_LISTED])
    if len(paths) > _NOT_SAVED_LISTED:
        listed += f" and {len(paths) - _NOT_SAVED_LISTED} more"
    return (
        f"Kept here, not saved on the cloud server: {listed}. A deck keeps only "
        f"{', '.join(KEPT_DECK_PATHS)}; write source data under attachments/ "
        f"({READ_ONLY_DECK_PATH} is read-only)."
    )


def _refresh_html_deck(
    deck_dir: Path,
    pre_snap: dict[str, tuple[int, int]],
    measure_slides: list[str] | None,
    result: dict[str, Any],
) -> None:
    """HTML-deck post-processing: rebuild output.html, static checks, and the browser
    check (layout, JS errors, PNG previews) of the affected and measured slides.

    Runs when a watched file changed or measure_slides was given, and merges the
    sdpm.api.refresh_html result into ``result`` (warnings extend, other keys set).
    """
    post_snap = _build_snapshot(deck_dir)
    changed_paths = sorted(k for k in pre_snap.keys() | post_snap.keys() if pre_snap.get(k) != post_snap.get(k))
    if not changed_paths and not measure_slides:
        return
    import shutil

    from sdpm.api import refresh_html
    from sdpm.engine.publish import build_dir, next_build_rev
    from sdpm.knowledge.assets import invalidate_manifest_cache

    invalidate_manifest_cache()
    # As for PPTX decks: the rev is taken after this call's writes and before the build
    # reads the deck; the build goes to a private directory and is published by rev.
    rev = next_build_rev(deck_dir)
    private = build_dir(deck_dir)
    try:
        measured = list(measure_slides) if measure_slides else None
        refreshed = refresh_html(deck_dir, changed_paths, measured, build_dir=private)
        if "html_error" not in refreshed:
            _publish_html(deck_dir, rev, private, refreshed, measured)
    finally:
        shutil.rmtree(private, ignore_errors=True)
    refreshed.pop("script_external", None)  # the warnings already name these; it feeds the remote record
    warnings = refreshed.pop("warnings", [])
    if warnings:
        existing = result.get("warnings")
        if isinstance(existing, dict):  # the outline lint's {"outline": …}
            existing["html"] = warnings
        else:
            result.setdefault("warnings", []).extend(warnings)
    result.update(refreshed)


def _publish_html(
    deck_dir: Path, rev: int, private: Path, refreshed: dict[str, Any], measured: list[str] | None,
) -> None:
    """Move a private HTML build into the deck by rev and point ``refreshed``'s paths at
    the deck. Each built slide's preview is published, and the previews of slides no
    longer built are removed, unless a newer build already published that slide; the
    PNG of a checked slide that drew none is removed the same way."""
    from sdpm.engine.publish import publish

    built = refreshed["previews"]
    checked = ({s for s in built if s in set(refreshed["affected"]) | set(measured or [])}
               if "browser_check" in refreshed else set())
    pngs = {Path(p).stem for p in refreshed.get("preview_files", [])}

    def present(sub: str, suffix: str) -> set[str]:
        folder = deck_dir / sub
        return {p.stem for p in folder.glob(f"*{suffix}")} if folder.is_dir() else set()

    groups: dict[str, dict[str, Path | None]] = {"html": {"output.html": private / "output.html"}}
    for slug in set(built) | present("preview", ".html"):
        dest = f"preview/{slug}.html"
        groups[f"preview/{slug}"] = {dest: private / dest if slug in built else None}
    for slug in checked | (present("preview/png", ".png") - set(built)):
        dest = f"preview/png/{slug}.png"
        groups[f"png/{slug}"] = {dest: private / dest if slug in pngs else None}
    try:
        publish(deck_dir, rev, groups)
    except OSError as exc:
        refreshed["html_error"] = f"output.html or a preview could not be replaced: {exc}"
        return
    refreshed["html"] = str(deck_dir / "output.html")
    if "preview_files" in refreshed:
        refreshed["preview_files"] = [str(deck_dir / "preview" / "png" / Path(p).name)
                                      for p in refreshed["preview_files"]]


def run_python(
    purpose: Annotated[str, Field(description='One line on what this code does (shown in the UI).')],
    code: Annotated[str, Field(description='Python code; no import statements.')],
    deck_id: Annotated[str, Field(description='Deck directory path.')],
    measure_slides: Annotated[list[str] | None, Field(description='Slugs you edited: checks text overflow and previews them.')] = None,
) -> str:
    """Run Python in the deck directory: the only way to read and write deck files. No
    import or open(); use read_json(path), write_json(path, data), read_text(path),
    write_text(path, text), list_files(subdir). A write to a build input rebuilds the deck
    and previews the changed slides; the result says what was rebuilt."""
    result: dict[str, Any] = {}
    if not deck_id or not Path(deck_id).is_dir():
        result["error"] = (
            f"deck directory not found: {deck_id!r}. run_python runs inside a deck "
            "workspace — pass the output_dir returned by init_deck_workspace."
        )
        similar = _similar_decks(deck_id)
        if similar:
            result["error"] += " Decks with that name: " + ", ".join(similar)
        return json.dumps(result, ensure_ascii=False)
    cwd = deck_id

    from sandbox import check_code, make_runner

    violations = check_code(code)
    if violations:
        result["output"] = _rejection_message(violations)
        return json.dumps(result, ensure_ascii=False)

    broken_links: list[str] = []
    pre_snap = _build_snapshot(Path(cwd), broken_links)
    unkept_before = _unkept_snapshot(Path(cwd))

    try:
        from sdpm.config import SCRIPTS_DIR

        runner = make_runner(deck_id)
        args = [sys.executable, "-c", runner, deck_id, str(SCRIPTS_DIR)]
        proc = subprocess.run(
            args, input=code,
            capture_output=True, text=True, timeout=120, cwd=cwd,
        )
        output = proc.stdout
        if proc.stderr:
            output += "\n" + proc.stderr
        result["output"] = output.strip()
    except subprocess.TimeoutExpired:
        result["output"] = "Error: execution timed out (120s)"
    except Exception as e:
        result["output"] = f"Error: {e}"

    if not cwd:
        return json.dumps(result, ensure_ascii=False)

    deck_dir = Path(cwd)

    unkept_after = _unkept_snapshot(deck_dir)
    not_saved = sorted(p for p, st in unkept_after.items() if unkept_before.get(p) != st)
    if not_saved:
        result["notSaved"] = _not_saved_notice(not_saved)

    if broken_links:
        result.setdefault("warnings", {})["brokenLinks"] = (
            f"Skipped symlinks whose target is missing: {', '.join(sorted(broken_links))}. "
            "They are not part of the build; remove them or restore their targets."
        )

    # Lint outline.md
    outline_path = deck_dir / "specs" / "outline.md"
    if outline_path.exists() and outline_path.read_text(encoding="utf-8").strip():
        from sdpm.engine.schema.lint_outline import lint_outline
        if lint_outline(outline_path.read_text(encoding="utf-8")):
            result.setdefault("warnings", {})["outline"] = (
                "outline.md format violation. "
                "Read workflow `orchestrator` for the outline format."
            )

    from sdpm.engine.schema import read_deck_format

    try:
        deck_format = read_deck_format(deck_dir)
    except ValueError as e:
        # An explicit invalid outputFormat stops the build: no PPTX is produced.
        result.setdefault("errors", {})["outputFormat"] = str(e)
        return json.dumps(result, ensure_ascii=False)
    if deck_format == "html":
        _refresh_html_deck(deck_dir, pre_snap, measure_slides, result)
        return json.dumps(result, ensure_ascii=False)

    # Lint and sanitize slide JSON
    from sdpm.engine.schema.lint import lint_and_sanitize
    from sdpm.utils.io import write_text_atomic

    slides_dir = deck_dir / "slides"
    if slides_dir.is_dir():
        lint_diagnostics: list[dict] = []
        for slide_file in sorted(slides_dir.glob("*.json")):
            try:
                slide_text = slide_file.read_text(encoding="utf-8")
                slide_data = json.loads(slide_text)
                cleaned, diags = lint_and_sanitize(slide_data)
                if diags:
                    slug = slide_file.stem
                    for d in diags:
                        d["slug"] = slug
                    lint_diagnostics.extend(diags)
                    # Rewrite only when sanitization changed the content —
                    # unconditional rewrites would bump mtime every call and
                    # falsely mark the deck as changed (auto-rebuild churn).
                    # A sibling composer may have rewritten the slide since the read:
                    # its newer content wins over this stale sanitized copy.
                    # shortcut: read-compare-replace leaves a sub-millisecond window; a per-deck lock closes it.
                    if cleaned != slide_data and slide_file.read_text(encoding="utf-8") == slide_text:
                        write_text_atomic(slide_file, json.dumps(cleaned, ensure_ascii=False, indent=2) + "\n")
            except (json.JSONDecodeError, TypeError, FileNotFoundError):
                pass
        if lint_diagnostics:
            errs = result.setdefault("errors", {})
            errs["lintDiagnostics"] = lint_diagnostics

    # Post-processing: output.pptx follows deck changes, and so do live-preview data
    # (compose/) and preview images. measure_slides is the only trigger for measurement.
    post_snap = _build_snapshot(deck_dir)
    changed_paths = sorted(k for k in pre_snap.keys() | post_snap.keys() if pre_snap.get(k) != post_snap.get(k))
    if changed_paths or measure_slides:
        _refresh_pptx_deck(deck_dir, changed_paths, measure_slides, result)

    return json.dumps(result, ensure_ascii=False)


def _refresh_pptx_deck(deck_dir: Path, changed_paths: list[str], measure_slides: list[str] | None,
                       result: dict[str, Any]) -> None:
    """PPTX post-processing after a write to a deck (``sdpm.api.refresh_pptx``): output.pptx
    follows the change, and so do live-preview data (compose/) and preview images — every
    slide the change can alter is rendered, measured or not. measure_slides adds its slugs
    to the render set and is the only trigger for measurement. Merges into ``result``."""
    import shutil

    from sdpm.api import refresh_pptx
    from sdpm.engine.publish import build_dir, next_build_rev
    from sdpm.knowledge.assets import invalidate_manifest_cache

    invalidate_manifest_cache()
    # After this call's own writes, before the build reads the deck: a build with a
    # higher rev read them, so publishing by rev keeps the newest slides. The build
    # goes to a private directory; output.pptx, previews and compose follow by rev.
    rev = next_build_rev(deck_dir)
    private = build_dir(deck_dir)
    try:
        with refresh_pptx(deck_dir, changed_paths, measure_slides,
                          output_path=private / "output.pptx") as refresh:
            refresh.merge_into(result)
            if refresh.pptx_path is not None:
                _publish_pptx(deck_dir, rev, refresh.pptx_path, refresh.notes_path, result)
            if refresh.render_slugs:
                _write_compose(deck_dir, refresh, result, rev)
                _write_previews(deck_dir, refresh, result, rev)
            if refresh.render_error:
                # The automatic re-render never fails the tool call: the writes
                # are persisted and output.pptx is already rebuilt.
                result["render_error"] = refresh.render_error
    finally:
        shutil.rmtree(private, ignore_errors=True)


def _publish_pptx(deck_dir: Path, rev: int, pptx: Path, notes: Path | None, result: dict[str, Any]) -> None:
    """Move a full build to output.pptx (and output.notes.md, or remove a stale one)
    unless a newer build was published; either way output.pptx holds this call's edits."""
    from sdpm.engine.publish import publish

    try:
        publish(deck_dir, rev, {"pptx": {"output.pptx": pptx, "output.notes.md": notes}})
    except OSError as exc:
        result["pptx_error"] = f"output.pptx could not be replaced (is it open in another app?): {exc}"
        return
    result["pptx"] = str(deck_dir / "output.pptx")


def _write_compose(deck_dir: Path, refresh: Any, result: dict[str, Any], rev: int) -> None:
    """Write the refresh's compose payloads to compose/<slug>_<rev>.json and
    compose/defs_<rev>.json, each slide's HTML blocks first to
    compose/block/<slug>_<rev>_<n>.html; older files of the written slugs and older defs go."""
    from shared.artifact_keys import (
        COMPOSE_DEFS,
        block_key,
        compose_key,
        latest_compose_keys,
        superseded_block_keys,
        superseded_compose_keys,
    )

    compose_dir = deck_dir / "compose"
    names = [f.name for f in compose_dir.iterdir()] if compose_dir.is_dir() else []
    latest = latest_compose_keys(names)
    previous: dict[str, dict] = {}
    for slug in refresh.compose_slugs:
        if slug in latest:
            try:
                previous[slug] = json.loads((compose_dir / latest[slug]).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
    composed = refresh.compose(previous)
    if composed.defs is not None:
        compose_dir.mkdir(exist_ok=True)
        block_dir = compose_dir / "block"
        block_names = [f.name for f in block_dir.iterdir()] if block_dir.is_dir() else []
        for slug, documents in composed.blocks.items():
            block_dir.mkdir(exist_ok=True)
            try:
                files = [block_key("", slug, rev, index) for index in range(len(documents))]
            except ValueError:  # a slug outside the artifact grammar keeps its posters
                continue
            for file, html in zip(files, documents):
                (block_dir / file).write_text(html, encoding="utf-8")
        for name in superseded_block_keys(block_names, "", composed.slides, rev):
            (block_dir / name).unlink(missing_ok=True)
        (compose_dir / compose_key("", COMPOSE_DEFS, rev)).write_text(
            json.dumps(composed.defs, ensure_ascii=False), encoding="utf-8")
        for slug, payload in composed.slides.items():
            (compose_dir / compose_key("", slug, rev)).write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        for name in superseded_compose_keys(names, "", (COMPOSE_DEFS, *composed.slides), rev):
            (compose_dir / name).unlink(missing_ok=True)
        result["compose"] = f"{len(composed.slides)} slides composed"
    if composed.error or composed.shortfall:
        result["compose_error"] = composed.error or composed.shortfall


def _write_previews(deck_dir: Path, refresh: Any, result: dict[str, Any], rev: int) -> None:
    """Move the refresh's PNGs to preview/<slug>.png (render_slugs, deck order), each
    unless a newer build already published that slug's preview."""
    from sdpm.engine.publish import publish

    shots = refresh.previews(scale_to=1280)
    if shots.error:
        result["preview_error"] = shots.error
    if not shots.rendered:
        return
    try:
        publish(deck_dir, rev, {f"preview/{slug}": {f"preview/{slug}.png": png} for slug, png in shots.files.items()})
    except OSError as exc:
        result["preview_error"] = f"preview images could not be replaced: {exc}"
        return
    result["preview_files"] = [str(deck_dir / "preview" / f"{slug}.png") for slug in shots.files]
    if shots.missing:
        # Surface the silent gap instead of returning [].
        result["preview_error"] = f"No PNG matched slugs {shots.missing}; pdftoppm produced {shots.produced}"


def run_style_python(
    purpose: Annotated[str, Field(description='One line on what this code does (shown in the UI).')],
    code: Annotated[str, Field(description='Python code; no import statements.')],
) -> str:
    """Run Python to write a style. read_style(name) returns a style's HTML;
    write_style(name, html) saves it to the user's styles (name without .html). No import
    or file access; print() shows output."""
    from sandbox import check_code, make_style_runner

    result: dict[str, Any] = {}

    violations = check_code(code)
    if violations:
        lines = ["Code rejected by sandbox:"]
        lines.extend(f"  {v}" for v in violations)
        lines.append("")
        lines.append("Use sandbox functions instead:")
        lines.append("  read_style(name) → str       (read existing style HTML)")
        lines.append("  write_style(name, html) → None  (save to user styles)")
        result["output"] = "\n".join(lines)
        return json.dumps(result, ensure_ascii=False)

    from sdpm.config import get_user_config_dir
    from sdpm.api import get_style_layers, local_org

    user_styles_dir = str(get_user_config_dir() / "styles")
    style_layers = get_style_layers()
    styles_dirs_json = json.dumps([str(d) for _kind, d in style_layers])
    org_styles_dir = next((str(d) for kind, d in style_layers if kind == "org"), "")
    _policy, org_layer = local_org()
    reserved_json = json.dumps(sorted(org_layer.styles) if org_layer is not None else [])

    try:
        runner = make_style_runner()
        proc = subprocess.run(
            [sys.executable, "-c", runner, user_styles_dir, styles_dirs_json, reserved_json, org_styles_dir],
            input=code, capture_output=True, text=True, timeout=120,
        )
        output = proc.stdout
        stderr = proc.stderr or ""

        save_lines = []
        other_stderr = []
        for line in stderr.splitlines():
            if line.startswith("__STYLE_SAVED__"):
                save_lines.append(line[len("__STYLE_SAVED__"):])
            else:
                other_stderr.append(line)

        if other_stderr:
            output += "\n" + "\n".join(other_stderr)
        result["output"] = output.strip()

        if save_lines:
            result["saved"] = json.loads(save_lines[-1])

    except subprocess.TimeoutExpired:
        result["output"] = "Error: execution timed out (120s)"
    except Exception as e:
        result["output"] = f"Error: {e}"

    return json.dumps(result, ensure_ascii=False)


def _rebuilding_after_write(fn):
    """``fn``, a contract tool that writes one PPTX build input and reports it as
    ``include_path``, followed by the post-processing a run_python write gets: the PPTX
    follows the file as it follows any edit. Same name, docstring and signature, so the
    tool's schema is the contract's."""
    import functools
    import inspect

    signature = inspect.signature(fn)

    @functools.wraps(fn)
    def bound(*args, **kwargs):
        result = fn(*args, **kwargs)
        if not isinstance(result, dict) or "error" in result or not result.get("include_path"):
            return result
        deck_dir = Path(signature.bind(*args, **kwargs).arguments["deck_id"])
        _refresh_pptx_deck(deck_dir, [result["include_path"]], None, result)
        return result

    return bound


# includes/<name>.json is a PPTX build input: a slide that already uses it is rebuilt.
from sdpm import tools as _contract  # noqa: E402

code_to_slide = _rebuilding_after_write(_contract.code_to_slide)
