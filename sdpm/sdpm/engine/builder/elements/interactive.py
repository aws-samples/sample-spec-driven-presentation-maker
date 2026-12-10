# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Interactive block — a part of the slide the presenter operates (``sdpm.engine.interactive``)."""

from pathlib import Path

from sdpm.utils.image import resolve_deck_path, resolve_image_path

# A poster the element names goes into the deck as it is; these are what PowerPoint shows.
_POSTER_TYPES = (".png", ".jpg", ".jpeg")
# Past this the build says so: nothing larger than about 1 MB was tried in PowerPoint.
_LARGE_DOCUMENT_BYTES = 5 * 1024 * 1024


class InteractiveMixin:
    """Mixin providing the ``interactive`` element."""

    def _style_root(self) -> str:
        """The deck style's own ``:root{…}`` block (``specs/art-direction.html``), read once."""
        cached = getattr(self, "_style_root_css", None)
        if cached is None:
            from sdpm.engine.html.assemble import style_root_css

            try:
                cached = style_root_css((Path(self._base_dir) / "specs" / "art-direction.html")
                                        .read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                cached = ""
            self._style_root_css = cached
        return cached

    def _add_interactive(self, slide, elem, slide_def=None):
        """Add an interactive block; what goes wrong is said in ``self.build_warnings``."""
        from sdpm.engine.interactive.document import BlockSourceError, build_document
        from sdpm.engine.interactive.package import add_block
        from sdpm.engine.interactive.poster import take_poster

        src = elem.get("src", "")
        slug = (slide_def or {}).get("id", "")
        page = f"page{len(self.prs.slides._sldIdLst):02d}"
        where = f"{page}({slug}) {src or 'interactive'}" if slug else f"{page} {src or 'interactive'}"
        missing = " — the block is MISSING from the slide"
        if not src:
            self.build_warnings.append(f"{where}: interactive element has no `src`{missing}")
            return
        try:
            path = resolve_deck_path(src, self._base_dir, kind="Interactive block")
            text = path.read_text(encoding="utf-8")
        except (ValueError, OSError) as e:
            self.build_warnings.append(f"{where}: {e}{missing}")
            return

        slide_w = round(int(self.prs.slide_width) / self.EMU_PER_PX)
        slide_h = round(int(self.prs.slide_height) / self.EMU_PER_PX)
        try:
            x, y = float(elem.get("x") or 0), float(elem.get("y") or 0)
            width = int(float(elem.get("width") or slide_w - x))
            height = int(float(elem.get("height") or slide_h - y))
        except (TypeError, ValueError):
            self.build_warnings.append(f"{where}: x, y, width and height must be numbers of px{missing}")
            return
        if width <= 0 or height <= 0:
            self.build_warnings.append(f"{where}: the block's box is empty ({width} x {height} px){missing}")
            return
        try:
            built = build_document(text, deck_dir=Path(self._base_dir), where=where, width=width, height=height,
                                   theme=self.theme_colors, fonts=self.fonts, style_root=self._style_root(),
                                   dark=self.is_dark)
        except BlockSourceError as e:
            self.build_warnings.append(f"{where}: {e}{missing}")
            return
        self.build_warnings.extend(built.warnings)
        size = len(built.html.encode("utf-8"))
        if size > _LARGE_DOCUMENT_BYTES:
            self.build_warnings.append(
                f"{where}: the block is {size / 1048576:.1f} MB; nothing over about 1 MB was tried in "
                "PowerPoint, so open the deck there before relying on it")

        png = None
        poster = elem.get("poster")
        if poster:
            try:
                poster_path = resolve_image_path(poster, base_dir=self._base_dir)
                if Path(poster_path).suffix.lower() not in _POSTER_TYPES:
                    raise ValueError(f"poster must be a PNG or JPEG: {poster}")
                png = Path(poster_path).read_bytes()
            except (ValueError, OSError) as e:
                self.build_warnings.append(f"{where}: {e}; the picture is taken from the block instead")
        if png is None:
            taken = take_poster(built.html, width=width, height=height, where=where,
                                background=self.theme_colors.get("background"))
            self.build_warnings.extend(taken.warnings)
            png = taken.png

        box = (self._px_to_emu(x), self._px_to_emu(y), self._px_to_emu(width), self._px_to_emu(height))
        alt = elem.get("alt")
        add_block(self.prs, slide, built.html, png, box=box, alt=alt if isinstance(alt, str) else None)
