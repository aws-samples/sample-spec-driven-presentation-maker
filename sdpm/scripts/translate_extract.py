#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Extract translatable text from a deck and scaffold a derived deck.

Workflow::

    uv run python3 scripts/translate_extract.py {deck_dir} \\
        --target-lang ja \\
        [--skip-short N] \\
        [--output-dir <path>]

Creates a derived deck ``{deck_dir}-{lang}/`` (or the path given via
``--output-dir``) containing copies of the source deck plus a
``translate/`` sub-directory with an empty dictionary template
(``translation_map.json``) and a review-oriented TSV dump
(``texts.tsv``). The dictionary includes the deck.json ``title``, and the
derived deck's deck.json ``language`` is set to the target language.

The original deck is untouched.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from html import unescape
from pathlib import Path

# Copied verbatim to keep the script self-contained (no sdpm.* imports
# beyond the standard library). Keep in sync with translate_apply.py.
_TRANSLATABLE_KEYS = {
    "text",
    "subtitle",
    "title",
    "date",
    "label",
    "notes",
}
# Keys whose value is a whole DrawingML element kept as a string. The text
# inside them is the copy that gets rendered — the builder injects the string
# and never reads the child elements extracted beside it — so it has to reach
# the dictionary, and a string-level substitution is what puts the translation
# back without re-serialising the XML around it.
_RAW_XML_KEYS = {
    "_groupXml",
    "_shapeXml",
}
# Only a run's own text. An ``a:fld`` holds what PowerPoint last rendered for
# a date or a slide number and recomputes it on open, so its ``a:t`` is not
# text anyone wrote — the build leaves fields alone for the same reason.
_RUN_RE = re.compile(r"<a:r(?:\s[^>]*)?>.*?</a:r>", re.DOTALL)
_RUN_TEXT_RE = re.compile(r"(<a:t(?:\s[^>]*)?>)(.*?)(</a:t>)", re.DOTALL)
_PARAGRAPH_RE = re.compile(r"<a:p[>\s].*?</a:p>", re.DOTALL)
_SKIP_KEYS = {
    "layout",
    "type",
    "shape",
    "preset",
    "connectorType",
    "src",
    "masterIndex",
    "fontFamily",
    "fontColor",
    "fill",
    "color",
    "fontSize",
    "opacity",
    "align",
    "verticalAlign",
    "id",
    "x",
    "y",
    "width",
    "height",
    "defaultTextColor",
    "background",
    "template",
}
# Directories/files NOT copied to the derived deck.
_SKIP_COPY = {"output.pptx", "preview", "compose", "translate"}


def _is_translatable_string(value: str, skip_short: int) -> bool:
    """True when the string should be included in the dictionary template."""
    if not isinstance(value, str):
        return False
    stripped = value.strip()
    if not stripped:
        return False
    if len(stripped) <= skip_short:
        return False
    if stripped.startswith(("http://", "https://")):
        return False
    return True


def _run_texts(raw_xml: str) -> list[str]:
    """The text of every run (``a:r`` / ``a:t``) in a raw DrawingML string, unescaped."""
    return [unescape(t.group(2))
            for run in _RUN_RE.finditer(raw_xml)
            for t in _RUN_TEXT_RE.finditer(run.group(0))]


def _split_paragraphs(raw_xml: str) -> list[str]:
    """Joined text of each paragraph in ``raw_xml`` that spans more than one run.

    Each run is extracted as its own dictionary entry, which keeps every run's
    formatting but means a paragraph split across runs is offered to the
    translator in pieces. Measured on an imported 36-slide deck, 97 of 97
    paragraphs inside raw group XML held exactly one run, so this is rare —
    worth naming when it happens rather than guessing how to rejoin it.
    """
    split = []
    for para in _PARAGRAPH_RE.finditer(raw_xml):
        texts = [t for t in _run_texts(para.group(0)) if t.strip()]
        if len(texts) > 1:
            split.append("".join(texts))
    return split


def _raw_xml_split_paragraphs(node: object) -> list[str]:
    """Every multi-run raw-XML paragraph anywhere under ``node``."""
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key in _RAW_XML_KEYS and isinstance(value, str):
                found.extend(_split_paragraphs(value))
            elif isinstance(value, (dict, list)):
                found.extend(_raw_xml_split_paragraphs(value))
    elif isinstance(node, list):
        for child in node:
            found.extend(_raw_xml_split_paragraphs(child))
    return found


def _collect(node: object, out: dict[str, None], skip_short: int) -> None:
    """Walk a slide dict/list and collect translatable strings as keys."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in _SKIP_KEYS:
                continue
            if key == "_textGradientRuns":
                # Auto-synced by translate_apply when the whole paragraph
                # carries the gradient; not a primary extraction target.
                continue
            if isinstance(value, str):
                if key in _RAW_XML_KEYS:
                    for text in _run_texts(value):
                        if _is_translatable_string(text, skip_short):
                            out.setdefault(text, None)
                elif key in _TRANSLATABLE_KEYS and _is_translatable_string(value, skip_short):
                    out.setdefault(value, None)
            elif isinstance(value, list):
                if key == "items":
                    for item in value:
                        if isinstance(item, str) and _is_translatable_string(item, skip_short):
                            out.setdefault(item, None)
                        else:
                            _collect(item, out, skip_short)
                elif key == "headers":
                    for cell in value:
                        if isinstance(cell, str) and _is_translatable_string(cell, skip_short):
                            out.setdefault(cell, None)
                        elif isinstance(cell, dict):
                            _collect(cell, out, skip_short)
                elif key == "rows":
                    for row in value:
                        if isinstance(row, list):
                            for cell in row:
                                if isinstance(cell, str) and _is_translatable_string(cell, skip_short):
                                    out.setdefault(cell, None)
                                elif isinstance(cell, dict):
                                    _collect(cell, out, skip_short)
                else:
                    for child in value:
                        _collect(child, out, skip_short)
            elif isinstance(value, dict):
                _collect(value, out, skip_short)
    elif isinstance(node, list):
        for child in node:
            _collect(child, out, skip_short)


def _copy_deck(src: Path, dst: Path) -> None:
    """Copy the source deck to the derived location, skipping generated files."""
    dst.mkdir(parents=True)
    for entry in src.iterdir():
        if entry.name in _SKIP_COPY:
            continue
        target = dst / entry.name
        # Symlinks stay symlinks: copying what they point at would put a file from outside
        # the deck into the copy, where run_python could then read it.
        if entry.is_dir() and not entry.is_symlink():
            shutil.copytree(entry, target, symlinks=True)
        else:
            shutil.copy2(entry, target, follow_symlinks=False)


def create_sibling(src: Path, dst: Path, target_lang: str) -> None:
    """Copy the source deck to ``dst`` and set the copy's deck.json ``language``.

    The CLI's copy. Over MCP the copy is ``import_attachment`` with the source deck, and
    extraction runs in the deck ``run_python`` runs in.
    """
    _copy_deck(src, dst)
    deck_json_path = dst / "deck.json"
    if deck_json_path.is_symlink():
        print("Warning: deck.json is a symlink; its language was not set", file=sys.stderr)
        return
    try:
        deck_json = json.loads(deck_json_path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"Warning: failed to parse deck.json: {e}", file=sys.stderr)
        return
    if isinstance(deck_json, dict):
        deck_json["language"] = target_lang
        deck_json_path.write_text(
            json.dumps(deck_json, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


def write_dictionary(deck: Path, skip_short: int = 0) -> int:
    """Write ``deck/translate/translation_map.json`` (empty values) and ``texts.tsv``.

    Reads and writes inside ``deck`` only: run_python's ``translate_extract()`` helper
    calls it on the deck it runs in. Returns the number of entries; raises
    FileExistsError when ``translate/`` is already there (a filled dictionary is never
    overwritten).
    """
    collected: dict[str, None] = {}
    # The deck.json document title is translatable text.
    try:
        deck_json = json.loads((deck / "deck.json").read_text(encoding="utf-8"))
    except Exception as e:
        print(f"Warning: failed to parse deck.json: {e}", file=sys.stderr)
        deck_json = None
    if isinstance(deck_json, dict):
        title = deck_json.get("title")
        if _is_translatable_string(title, skip_short):
            collected.setdefault(title, None)

    slides_dir = deck / "slides"
    if slides_dir.is_dir():
        for slide_file in sorted(slides_dir.glob("*.json")):
            try:
                data = json.loads(slide_file.read_text(encoding="utf-8"))
            except Exception as e:
                print(f"Warning: failed to parse {slide_file.name}: {e}", file=sys.stderr)
                continue
            _collect(data, collected, skip_short)
            for joined in _raw_xml_split_paragraphs(data):
                print(
                    f"Warning: {slide_file.name}: a paragraph inside raw group XML is "
                    f"split across runs, so it is in the dictionary as separate pieces "
                    f"rather than one entry: {joined!r}",
                    file=sys.stderr,
                )

    translate_dir = deck / "translate"
    translate_dir.mkdir()
    dictionary = {text: "" for text in collected}
    (translate_dir / "translation_map.json").write_text(
        json.dumps(dictionary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    with (translate_dir / "texts.tsv").open("w", encoding="utf-8") as tsv:
        tsv.write("text\n")
        for text in collected:
            # TSV: single column, preserve tabs/newlines as literal escapes for review.
            tsv.write(
                text.replace("\t", "\\t").replace("\n", "\\n").replace("\x0b", "\\v") + "\n"
            )
    return len(dictionary)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Scaffold a derived translated deck by extracting translatable strings.",
    )
    parser.add_argument("deck_dir", help="Path to the source deck directory")
    parser.add_argument(
        "--target-lang",
        help="Target language code (BCP 47, e.g. ja); appended to the derived-deck name "
        "and written as its deck.json language",
    )
    parser.add_argument(
        "--dictionary-only",
        action="store_true",
        help="deck_dir is the derived deck already (`start translation` created it): only "
        "write its translate/ dictionary",
    )
    parser.add_argument(
        "--skip-short",
        type=int,
        default=0,
        help="Exclude text of this many characters or fewer (default: 0 = keep all)",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Override derived-deck path (default: {deck_dir}-{target-lang})",
    )
    args = parser.parse_args()

    src = Path(args.deck_dir).resolve()
    if not src.is_dir():
        print(f"Error: deck directory not found: {src}", file=sys.stderr)
        return 1
    if not (src / "deck.json").exists():
        print(f"Error: {src}/deck.json not found — is this a deck directory?", file=sys.stderr)
        return 1

    if args.dictionary_only:
        if (src / "translate").exists():
            print(f"Error: {src}/translate already exists — fill translation_map.json there.", file=sys.stderr)
            return 1
        count = write_dictionary(src, args.skip_short)
        print(f"translate/translation_map.json ({count} entries) written in {src}")
        return 0
    if not args.target_lang:
        parser.error("--target-lang is required unless --dictionary-only is given")

    if args.output_dir:
        dst = Path(args.output_dir).resolve()
    else:
        dst = src.parent / f"{src.name}-{args.target_lang}"

    if dst.exists():
        print(
            f"Error: derived deck already exists: {dst}\n"
            f"  Remove it or pick a different --output-dir / --target-lang.",
            file=sys.stderr,
        )
        return 1

    create_sibling(src, dst, args.target_lang)
    count = write_dictionary(dst, args.skip_short)

    print(f"Derived deck created: {dst}")
    print(f"  translate/translation_map.json ({count} entries)")
    print("  translate/texts.tsv (review copy)")
    print()
    print("Next steps:")
    print(f"  1. Fill values in {dst}/translate/translation_map.json")
    print(f"  2. uv run python3 scripts/translate_apply.py {dst} --dry-run")
    print(f"  3. uv run python3 scripts/translate_apply.py {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
