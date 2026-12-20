# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""What a pack's pptx template may hold.

A template from outside the organisation is copied into every deck built from it, so it
may hold no macros (``vbaProject.bin``, a macro-enabled content type), no ActiveX controls,
no embedded objects (``embeddings/*.bin``, an ``oleObject`` content type) and no external
relationship other than a hyperlink, which PowerPoint would otherwise fetch when the deck
is opened. A pptx is a zip, so its entries and the bytes they unpack to are limited as a
pack zip's are (:mod:`.limits`), counting the bytes actually read. Relationship parts are
parsed with :mod:`sdpm.utils.xml_safe`. The bundled templates pass these rules.
"""

from __future__ import annotations

import zipfile
import zlib
from pathlib import Path

from lxml import etree

from sdpm.utils import xml_safe

from . import limits

_CHUNK = 64 * 1024
_CONTENT_TYPES = "[Content_Types].xml"
_CONTENT_TOKENS = ((b"macroenabled", "macroEnabled"), (b"vbaproject", "vbaProject"), (b"oleobject", "oleObject"))


def _part_problem(name: str) -> str | None:
    segments = name.lower().split("/")
    if segments[-1] == "vbaproject.bin":
        return f"{name}: a VBA project (macros) is not accepted"
    if "activex" in segments:
        return f"{name}: ActiveX controls are not accepted"
    if "embeddings" in segments[:-1] and segments[-1].endswith(".bin"):
        return f"{name}: embedded objects are not accepted"
    return None


def _read(zf: zipfile.ZipFile, info: zipfile.ZipInfo, total: int, keep: bool) -> tuple[bytes, int, str | None]:
    """Stream one member: its bytes when ``keep``, the new running total, and a problem."""
    chunks, written = [], 0
    ceiling = limits.MAX_RATIO * max(info.compress_size, 1)
    with zf.open(info) as source:
        while chunk := source.read(_CHUNK):
            written += len(chunk)
            total += len(chunk)
            if total > limits.PPTX_MAX_UNPACKED_BYTES:
                return b"", total, f"unpacks to more than {limits.PPTX_MAX_UNPACKED_BYTES // limits.MiB} MiB"
            if written > limits.RATIO_FLOOR_BYTES and written > ceiling:
                return b"", total, f"{info.filename}: unpacks to more than {limits.MAX_RATIO} times its compressed size"
            if keep:
                chunks.append(chunk)
    return b"".join(chunks), total, None


def _rels_problems(name: str, data: bytes) -> list[str]:
    try:
        root = xml_safe.fromstring(data)
    except etree.XMLSyntaxError as error:
        return [f"{name}: could not be read as XML ({error})"]
    problems = []
    for element in root.iter():
        if not isinstance(element.tag, str) or etree.QName(element).localname != "Relationship":
            continue
        kind = element.get("Type", "")
        if element.get("TargetMode", "").strip().lower() == "external" and not kind.endswith("/hyperlink"):
            problems.append(f"{name}: an external link of type {kind} is not accepted")
    return problems


def pptx_problems(path: Path) -> list[str]:
    """Every reason the pptx at ``path`` is refused; empty when it is accepted."""
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        return ["not a pptx file"]
    with zf:
        infos = zf.infolist()
        if len(infos) > limits.PPTX_MAX_ENTRIES:
            return [f"holds more than {limits.PPTX_MAX_ENTRIES} entries"]
        problems: list[str] = []
        total = 0
        for info in infos:
            name = info.filename
            part = _part_problem(name)
            if part:
                problems.append(part)
            is_rels = name.lower().endswith(".rels")
            try:
                data, total, problem = _read(zf, info, total, keep=is_rels or name == _CONTENT_TYPES)
            except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError) as error:
                problems.append(f"{name}: could not be read ({error})")
                continue
            if problem:
                problems.append(problem)
                if total > limits.PPTX_MAX_UNPACKED_BYTES:
                    break
                continue
            if name == _CONTENT_TYPES:
                lowered = data.lower()
                problems += [f"{name}: {label} content is not accepted"
                             for token, label in _CONTENT_TOKENS if token in lowered]
            elif is_rels:
                problems += _rels_problems(name, data)
    return problems
