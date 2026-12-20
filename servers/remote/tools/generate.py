# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""PPTX generation — builds PowerPoint from S3 deck workspace.

Slide content may originate from LLM-generated text. Review output before distribution.
Generated PPTX files are uploaded to S3 with server-side encryption.
Presigned URLs are used for time-limited access to output files.

# Security: AWS manages infrastructure security. You manage access control,
# data classification, and IAM policies. See SECURITY.md for details.

Reads deck.json + outline.md + slides/*.json + includes from S3,
resolves include references, and builds PPTX via sdpm.engine.builder.
"""

import json
import logging
import os
import re
import shutil
import subprocess
import time
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from shared.artifact_keys import no_notes_pptx_key
from storage import StaleBuildError, Storage

logger = logging.getLogger("sdpm.generate")


def generate_previews(pptx_path: Path, output_dir: Path) -> list[Path]:
    """Convert PPTX → PDF → per-page WebP via LibreOffice + pdftoppm + Pillow.

    Args:
        pptx_path: Path to the PPTX file.
        output_dir: Directory for intermediate and output files.

    Returns:
        Sorted list of WebP file paths.
    """
    from PIL import Image

    # The throwaway profile goes in -env:UserInstallation, not in HOME: fontconfig reads the
    # user's own fonts under $HOME and an empty HOME hides every one of them, which lays the
    # deck out in a fallback face and breaks its lines in the wrong places. See
    # sdpm.engine.preview.backend._make_cmd.
    env = os.environ.copy()
    profile = output_dir.resolve().as_uri()

    # PPTX → PDF
    t0 = time.monotonic()
    subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
        ["soffice", "--headless", f"-env:UserInstallation={profile}",
         "--convert-to", "pdf", "--outdir", str(output_dir), str(pptx_path)],
        env=env, capture_output=True, text=True, timeout=120, check=True,
    )
    logger.info("soffice pdf export took %.1fs (%s)", time.monotonic() - t0, pptx_path.name)
    pdf_path = output_dir / pptx_path.with_suffix(".pdf").name
    if not pdf_path.exists():
        raise FileNotFoundError("LibreOffice did not produce PDF")

    # PDF → per-page PNGs
    subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
        ["pdftoppm", "-png", "-r", "200", str(pdf_path), str(output_dir / "slide")],
        capture_output=True, text=True, timeout=120, check=True,
    )

    # PNG → WebP
    webp_files: list[Path] = []
    for png_path in sorted(output_dir.glob("slide-*.png")):
        webp_path = png_path.with_suffix(".webp")
        Image.open(png_path).save(webp_path, "WEBP", quality=85)
        webp_files.append(webp_path)
    return webp_files


def _assemble_slides(tmpdir: Path) -> list[dict]:
    """Assemble slide list from workspace directory.

    Reads outline.md for slug order, then loads slides/{slug}.json in order.
    Missing slides are skipped silently.

    Args:
        tmpdir: Workspace directory.

    Returns:
        Ordered list of slide dicts.
    """
    from sdpm.api import parse_outline_slugs
    slugs = parse_outline_slugs(tmpdir / "specs" / "outline.md")
    slides: list[dict] = []
    for slug in slugs:
        slide_path = tmpdir / "slides" / f"{slug}.json"
        if not slide_path.exists():
            continue
        slide = json.loads(slide_path.read_text(encoding="utf-8"))
        slide.setdefault("id", slug)
        slides.append(slide)
    if not slides:
        raise ValueError(f"No slides found in {tmpdir}")
    return slides


def _prepare_workspace(
    deck_id: str,
    user_id: str,
    storage: Storage,
) -> tuple[Path, list[dict], dict]:
    """Download S3 workspace to tmpdir and prepare for PPTX build.

    Returns:
        (tmpdir, slides, build_kwargs) where build_kwargs has keys:
        template_path, custom_template, fonts, base_dir, default_text_color
    """
    from sdpm.engine.analyzer import extract_fonts
    from sdpm.engine.builder import PPTXBuilder  # noqa: F401 — validate import

    deck = storage.get_deck(deck_id, user_id)
    if not deck:
        raise ValueError(f"Deck {deck_id} not found.")

    tmpdir = Path(tempfile.mkdtemp())

    # Download deck.json
    deck_meta = storage.get_deck_json(deck_id)
    (tmpdir / "deck.json").write_text(
        json.dumps(deck_meta, ensure_ascii=False), encoding="utf-8"
    )

    # Download outline.md
    outline_key = f"decks/{deck_id}/specs/outline.md"
    try:
        data = storage.download_file_from_pptx_bucket(outline_key)
        specs_dir = tmpdir / "specs"
        specs_dir.mkdir(parents=True, exist_ok=True)
        (specs_dir / "outline.md").write_bytes(data)
    except Exception:
        logger.warning("outline.md not found for deck %s", deck_id)

    # Download slides/*.json
    slide_keys = storage.list_files(
        prefix=f"decks/{deck_id}/slides/", bucket=storage.pptx_bucket
    )
    for key in slide_keys:
        rel = key.replace(f"decks/{deck_id}/", "")
        dest = tmpdir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(storage.download_file_from_pptx_bucket(key))

    presentation = {**deck_meta}

    # Assemble slides
    slides = _assemble_slides(tmpdir)
    if not slides:
        raise ValueError(f"Deck {deck_id} has no slides.")

    # Materialize only immutable bundle artifacts referenced by active slide JSON.
    def _collect_import_refs(value: object) -> set[str]:
        refs: set[str] = set()
        if isinstance(value, str) and value.startswith("attachments/imports/"):
            if ".." not in PurePosixPath(value).parts:
                refs.add(value)
        elif isinstance(value, dict):
            for child in value.values():
                refs.update(_collect_import_refs(child))
        elif isinstance(value, list):
            for child in value:
                refs.update(_collect_import_refs(child))
        return refs

    for relative in _collect_import_refs(slides):
        destination = tmpdir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(
            storage.download_file_from_pptx_bucket(f"decks/{deck_id}/{relative}")
        )

    # Download includes
    for key in storage.list_files(prefix=f"decks/{deck_id}/includes/", bucket=storage.pptx_bucket):
        rel = key.replace(f"decks/{deck_id}/", "")
        dest = tmpdir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(storage.download_file_from_pptx_bucket(key))

    # Download images
    for key in storage.list_files(prefix=f"decks/{deck_id}/images/", bucket=storage.pptx_bucket):
        rel = key.replace(f"decks/{deck_id}/", "")
        dest = tmpdir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(storage.download_file_from_pptx_bucket(key))

    # Download asset manifests + referenced icons
    slide_text = json.dumps(slides)
    refs = set(re.findall(r'(?:assets:|icons:)([^"]+)', slide_text))
    materialize_assets(refs, storage, tmpdir, user_id)

    # Resolve template
    template_path = materialize_template(deck_id, user_id, presentation, storage, tmpdir)

    # Fonts
    fonts = presentation.get("fonts") or deck.get("fonts")
    if not fonts or not fonts.get("fullwidth"):
        fonts = extract_fonts(template_path)

    return tmpdir, slides, {
        "template_path": template_path,
        "custom_template": True,
        "fonts": fonts,
        "base_dir": tmpdir,
        "default_text_color": presentation.get("defaultTextColor"),
    }


def pin_workspace_build_config(tmpdir: Path, build_kwargs: dict) -> None:
    """Rewrite the workspace deck.json so ``sdpm.api`` builds with exactly what
    ``_prepare_workspace`` materialized (template file, fonts, text color)."""
    deck_meta = json.loads((tmpdir / "deck.json").read_text(encoding="utf-8"))
    deck_meta["template"] = str(Path(build_kwargs["template_path"]).name)
    deck_meta["fonts"] = build_kwargs["fonts"]
    if build_kwargs.get("default_text_color"):
        deck_meta["defaultTextColor"] = build_kwargs["default_text_color"]
    (tmpdir / "deck.json").write_text(json.dumps(deck_meta, ensure_ascii=False), encoding="utf-8")


def build_scope(tmpdir: Path):
    """The asset scope of a build in ``tmpdir``: what :func:`materialize_assets` wrote there.

    The one place the remote server enters
    :func:`sdpm.knowledge.assets.assets_dir_scope`: built-in assets from ``tmpdir/assets``,
    the organisation's from ``tmpdir/org-assets``, the user's from ``tmpdir/user-assets``.
    """
    from sdpm.knowledge.assets import assets_dir_scope

    return assets_dir_scope(tmpdir / "assets", user_dir=tmpdir / "user-assets", org_dir=tmpdir / "org-assets")


def _org_layer_for_build(storage: Storage):
    """The organisation layer, or None (with a WARNING) when the pack could not be read."""
    from shared.org_pack import OrgPackUnavailable

    try:
        return storage.org_layer(strict=True)
    except OrgPackUnavailable:
        logger.warning("organisation assets not materialized: the organisation pack could not be read")
        return None


def materialize_assets(refs: set[str], storage: Storage, dest_dir: Path, user_id: str) -> None:
    """Download the assets ``refs`` name: built-in ones into ``dest_dir/assets``, the
    organisation's into ``dest_dir/org-assets``, the user's own into ``dest_dir/user-assets``.

    ``refs`` are asset references without the ``assets:`` / ``icons:`` prefix
    (``source/name``). The build that uses them runs inside ``build_scope(dest_dir)``.
    Every source of the organisation layer gets its manifest and the files ``refs`` name
    (the policy is not applied: a hidden asset still resolves); a source name present in
    both ``assets/`` and the pack is downloaded from both, and the scope's ranking picks.
    A failed organisation read is logged and skipped. Every ``source/name`` ref that fits
    the naming rules is looked up among ``user_id``'s assets (disabled sources too:
    disabling only affects search); a source the user owns wins over a built-in or
    organisation one of the same name, and a key it lacks is found in the lower one. A
    failed user-asset read is logged and skipped, and the build reports the asset as missing.
    """
    from sdpm.knowledge.assets.manifest import parse_manifest, problem_summary, strip_ext
    from shared import user_assets

    tmpdir = dest_dir
    asset_keys = storage.list_files(prefix="assets/")
    known = set(asset_keys)
    # (source or None for a bare ref, reference key) of every ref
    wanted_refs = set()
    for ref in refs:
        if "/" in ref:
            ref_source, ref_name = ref.split("/", 1)
            wanted_refs.add((ref_source, strip_ext(ref_name)))
        else:
            wanted_refs.add((None, strip_ext(ref)))

    def is_wanted(source: str, item_key: str, entry_file: str) -> bool:
        stem = Path(entry_file).stem
        return any(
            (ref_source is None or ref_source == source) and (item_key == name or stem == name)
            for ref_source, name in wanted_refs
        )

    for key in [k for k in asset_keys if k.endswith("manifest.json")]:
        parts = key.split("/")
        if len(parts) != 3:
            continue
        source = parts[1]
        try:
            raw = storage.download_file(key=key)
            manifest = json.loads(raw)
        except Exception:
            logger.warning("skipping asset manifest %s", key, exc_info=True)
            continue
        # The manifest goes into the build unchanged (v1 stays v1): the engine reads both.
        dest = tmpdir / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw if isinstance(raw, bytes) else raw.encode("utf-8"))
        parsed = parse_manifest(manifest, default_source=source)
        if parsed is None:
            continue
        summary = problem_summary(key, parsed)
        if summary is not None:
            logger.warning("%s", summary)
        for item_key, item in parsed.items.items():
            entry_file = item["file"]
            if not is_wanted(source, item_key, entry_file):
                continue
            s3_key = f"assets/{source}/{entry_file}"
            if s3_key in known:
                file_dest = tmpdir / s3_key
                file_dest.parent.mkdir(parents=True, exist_ok=True)
                file_dest.write_bytes(storage.download_file(key=s3_key))

    layer = _org_layer_for_build(storage)
    for source, (folder, parsed) in (layer.sources.items() if layer is not None else ()):
        org_dest = tmpdir / "org-assets" / source
        try:
            manifest_raw = layer.files.read(f"{folder}/manifest.json")
        except Exception:
            logger.warning("organisation asset source %s not materialized", source, exc_info=True)
            continue
        org_dest.mkdir(parents=True, exist_ok=True)
        (org_dest / "manifest.json").write_bytes(manifest_raw)
        for item_key, item in parsed.items.items():
            entry_file = item["file"]
            if not is_wanted(source, item_key, entry_file):
                continue
            try:
                data = storage.org_asset_bytes(source, entry_file)
            except Exception:
                logger.warning("organisation asset %s/%s not materialized", source, entry_file, exc_info=True)
                continue
            file_dest = org_dest / entry_file
            file_dest.parent.mkdir(parents=True, exist_ok=True)
            file_dest.write_bytes(data)

    wanted = user_assets.user_asset_refs(refs)
    if not wanted:
        return
    try:
        records = storage.get_user_asset_records(user_id, wanted)
    except Exception:
        logger.warning("user assets not materialized (user %s, %d refs, get_user_asset_records)",
                       user_id, len(wanted), exc_info=True)
        return
    user_assets.write_user_assets(records.values(), storage.download_file_from_pptx_bucket, tmpdir)


def materialize_template(
    deck_id: str,
    user_id: str,
    deck_meta: dict,
    storage: Storage,
    dest_dir: Path,
) -> Path:
    """Download the template deck.json names into ``dest_dir/template.pptx``.

    Resolution order: an imported bundle template, the historical deck-root
    template.pptx, a user template, an organisation template, a builtin template, and
    blank-dark when the deck names none. A named template that cannot be found raises
    ValueError (saying so when the organisation pack could not be read).
    """
    template_key = ""
    template_path = dest_dir / "template.pptx"
    tmpl_name = deck_meta.get("template", "")
    # New imports reference the immutable bundle template directly.
    if isinstance(tmpl_name, str) and tmpl_name.startswith("attachments/imports/"):
        if ".." in PurePosixPath(tmpl_name).parts or not tmpl_name.endswith("/deck/template.pptx"):
            raise ValueError(f"Invalid imported template path: {tmpl_name}")
        template_path.write_bytes(
            storage.download_file_from_pptx_bucket(f"decks/{deck_id}/{tmpl_name}")
        )
        tmpl_name = ""
    # Existing decks may still use their historical deck-root template.
    elif tmpl_name == "template.pptx":
        deck_template_key = f"decks/{deck_id}/template.pptx"
        try:
            template_path.write_bytes(
                storage.download_file_from_pptx_bucket(deck_template_key),
            )
        except Exception as e:
            # Do NOT fall back to a stock template: imported decks reference
            # layout names from the original PPTX, so building with a stock
            # template would fail later with an obscure layout mismatch.
            raise ValueError(
                f"Deck template not found: {deck_template_key}. "
                "This deck was imported from a PPTX and requires its own "
                "template.pptx. Re-import the PPTX to restore it."
            ) from e
        tmpl_name = ""  # signal: resolved
    if tmpl_name:
        from shared.org_pack import OrgPackUnavailable

        normalized = tmpl_name.removesuffix(".pptx")
        unreadable = "; the organisation pack could not be read; retry"
        layer = storage.org_layer()
        # User, then organisation, then builtin (same order as analyze_template).
        if storage.get_user_template_metadata(user_id, normalized):
            template_path.write_bytes(
                storage.download_user_template(user_id, normalized)
            )
        elif layer is not None and normalized in layer.templates:
            try:
                template_path.write_bytes(storage.org_template_bytes(normalized))
            except Exception as e:
                logger.warning("organisation template %s not read", normalized, exc_info=True)
                raise ValueError(f"Template '{tmpl_name}' not found{unreadable}") from e
        else:
            for t in storage.list_templates():
                if t.get("name") == normalized:
                    template_key = t.get("s3Key", "")
                    break
            if not template_key:
                # Do NOT silently fall back to a stock template: the deck
                # explicitly references a template, so building with a
                # different one would silently produce the wrong design.
                try:
                    storage.org_layer(strict=True)
                    reason = ""
                except OrgPackUnavailable:
                    reason = unreadable
                available = [t.get("name", "") for t in storage.list_templates()]
                available += sorted(layer.templates) if layer is not None else []
                available += [
                    t.get("name", "") for t in storage.list_user_templates(user_id)
                ]
                raise ValueError(
                    f"Template '{tmpl_name}' not found{reason}. "
                    f"Available: {', '.join(available)}"
                )
    if not template_path.exists():
        if not template_key:
            template_key = "templates/blank-dark.pptx"
        template_path.write_bytes(storage.download_file(key=template_key))
    return template_path


def generate_pptx(
    deck_id: str,
    user_id: str,
    storage: Storage,
    kb_sync: object | None = None,
) -> dict:
    """Generate a PowerPoint file from the deck's S3 workspace.

    Materializes the S3 workspace (deck.json, specs/, slides/, includes/,
    images/, referenced assets, template) into a tmpdir, then delegates the
    build to the engine facade ``sdpm.api.generate`` — the same code path as
    the local server. Remote-only orchestration (S3 upload, deck record
    update, WebP previews, KB sync) happens around it.

    Args:
        deck_id: Deck identifier.
        user_id: Owner's user ID.
        storage: Storage backend instance.
        kb_sync: Optional KBSync instance for vector synchronization.

    Returns:
        Dict with status, slideCount, slides summary, and optional warnings.

    Raises:
        ValueError: If deck not found or has no slides.
    """
    from sdpm.api import generate as api_generate

    _t0 = time.monotonic()
    # Before the snapshot: a build with a higher rev saw everything committed before it.
    rev = storage.next_build_rev(deck_id, user_id)
    tmpdir, slides, build_kwargs = _prepare_workspace(deck_id, user_id, storage)
    _t_prepare = time.monotonic() - _t0
    try:
        pin_workspace_build_config(tmpdir, build_kwargs)

        out = tmpdir / "output.pptx"
        with build_scope(tmpdir):
            gen_result = api_generate(json_path=tmpdir, output_path=out)

        # Upload PPTX to S3
        build_id = uuid.uuid4()
        pptx_key = f"pptx/{deck_id}/{build_id}.pptx"
        storage.upload_file(
            key=pptx_key, data=out.read_bytes(),
            content_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        )

        # deck.json "speakerNotes": "markdown" — the speaker notes left out of the .pptx
        # were written next to it; they go to S3 beside the deck (same build id) so
        # the remote user gets them too (the temp workspace is deleted below).
        notes_key: str | None = None
        if gen_result.get("notes_path"):
            notes_key = f"pptx/{deck_id}/{build_id}.notes.md"
            storage.upload_file(
                key=notes_key, data=Path(gen_result["notes_path"]).read_bytes(),
                content_type="text/markdown; charset=utf-8",
            )

        # Update deck record
        deck = storage.get_deck(deck_id, user_id)
        now = datetime.now(timezone.utc).isoformat()
        updates: dict = {"pptxS3Key": pptx_key, "updatedAt": now, "slideCount": len(slides)}
        # notesS3Key follows the build: set with "markdown", cleared with "pptx", so a
        # deck rebuilt with "pptx" does not keep pointing at old notes.
        updates["notesS3Key"] = notes_key
        try:
            old = storage.update_deck(
                deck_id=deck_id, user_id=user_id, updates=updates, rev_attr="pptxRev", rev=rev,
            )
            # Delete the superseded artifacts (best effort) — every refresh
            # uploads a new UUID key and only the newest is referenced. The copy without
            # speaker notes (made on the first such download) goes with its build.
            old_pptx = (old or {}).get("pptxS3Key")
            superseded = [
                (old_pptx, pptx_key),
                ((old or {}).get("notesS3Key"), notes_key),
                (no_notes_pptx_key(old_pptx), no_notes_pptx_key(pptx_key)),
            ]
        except StaleBuildError:
            # A build of a newer snapshot is recorded already; this one is not referenced.
            superseded = [(pptx_key, None), (notes_key, None)]
            notes_key = None
        for old_key, new_key in superseded:
            if old_key and old_key != new_key:
                try:
                    storage._s3.delete_object(Bucket=storage.pptx_bucket, Key=old_key)
                except Exception:
                    pass

        # Preview: epoch-keyed WebP (background)
        slugs = [s.get("id") or f"slide_{i + 1:02d}" for i, s in enumerate(slides)]
        logger.info(
            "generate_pptx timing for deck %s: prepare_s3=%.1fs build+upload=%.1fs",
            deck_id, _t_prepare, time.monotonic() - _t0 - _t_prepare,
        )
        from server_utils import schedule_webp_background
        schedule_webp_background(deck_id, out, tmpdir, storage, slugs, user_id=user_id, rev=rev)
    except Exception:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise

    # KB sync
    kb_error: str | None = None
    if kb_sync:
        try:
            kb_sync.sync_deck(
                deck_id=deck_id,
                user_id=user_id,
                deck_name=(deck or {}).get("name", ""),
                visibility=(deck or {}).get("visibility", "private"),
                slides=slides,
            )
        except Exception as e:
            kb_error = str(e)

    result: dict = {
        "status": "completed",
        "slideCount": gen_result["slide_count"],
        "slides": gen_result["slides"],
    }
    if notes_key:
        result["notesS3Key"] = notes_key
        try:
            result["notesUrl"] = storage.presign_url(notes_key)
        except Exception as e:  # the key is still in the result and the deck record
            logger.warning("presign of %s failed: %s", notes_key, e)
    # Structured usage event: source for per-user slide-build measurement
    # (Logs Insights: filter kind = "slides_built" | stats sum(slide_count) by user_id)
    logger.info(json.dumps({
        "kind": "slides_built",
        "user_id": user_id,
        "deck_id": deck_id,
        "slide_count": gen_result["slide_count"],
    }))
    warnings: dict = {}
    if kb_error:
        warnings["kbSyncFailed"] = kb_error
    if gen_result.get("invalid_layouts"):
        warnings["invalidLayouts"] = gen_result["invalid_layouts"]
    if gen_result.get("warnings"):
        warnings["build"] = gen_result["warnings"]
    if warnings:
        result["warnings"] = warnings
    return result
