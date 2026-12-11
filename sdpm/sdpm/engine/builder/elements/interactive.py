# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Interactive block — a part of the slide the presenter operates (``sdpm.engine.interactive``)."""

from pathlib import Path

from sdpm.utils.image import resolve_deck_path, resolve_image_path

# A poster the element names goes into the deck as it is; these are what PowerPoint shows.
_POSTER_TYPES = (".png", ".jpg", ".jpeg")
# Past this the build says so: nothing larger than about 1 MB was tried in PowerPoint.
_LARGE_DOCUMENT_BYTES = 5 * 1024 * 1024
# Where import_attachment keeps what it took out of a deck, relative to the deck.
_IMPORT_BUNDLES = ("attachments", "imports")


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

    def _block_where(self, src) -> str:
        """How a warning names a block: the slide being built and the block's file."""
        slug = getattr(self, "_slide_slug", "")
        page = f"page{len(self.prs.slides._sldIdLst):02d}"
        name = src if isinstance(src, str) and src else "interactive"
        return f"{page}({slug}) {name}" if slug else f"{page} {name}"

    def _add_interactive(self, slide, elem, reserved=frozenset()):
        """Add an interactive block; what goes wrong is said in ``self.build_warnings``.

        ``reserved`` is the slide's set of shape ids that raw XML appended later will bring
        with it; the block stays off them (``add_block``).
        """
        from sdpm.engine.interactive.document import BlockSourceError, build_document
        from sdpm.engine.interactive.package import add_block
        from sdpm.engine.interactive.poster import take_poster

        src = elem.get("src", "")
        where = self._block_where(src)
        missing = " — the block is MISSING from the slide"
        if not src:
            self.build_warnings.append(f"{where}: interactive element has no `src`{missing}")
            return
        try:
            path = resolve_deck_path(src, self._base_dir, kind="Interactive block")
            # Always inside the deck, in a local build too, where other elements may name a
            # file anywhere: this one's file is HTML that runs when the deck is opened.
            # (resolve_deck_path followed links, so a link out of the deck is refused here.)
            deck_root = Path(self._base_dir).resolve()
            if not path.is_relative_to(deck_root):
                raise ValueError(f"Interactive block must be a file inside the deck (includes/…): {src}")
            text = path.read_text(encoding="utf-8")
        except (ValueError, OSError) as e:
            self.build_warnings.append(f"{where}: {e}{missing}")
            return
        # A bundle an import made is read-only to run_python, here and on the AWS stack.
        imported = path.relative_to(deck_root).parts[:2] == _IMPORT_BUNDLES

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
                                   dark=self.is_dark, imported=imported)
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
            self.build_warnings.extend(w for w in taken.warnings if w not in self.build_warnings)
            png = taken.png

        box = (self._px_to_emu(x), self._px_to_emu(y), self._px_to_emu(width), self._px_to_emu(height))
        alt = elem.get("alt")
        add_block(self.prs, slide, built.html, png, box=box, alt=alt if isinstance(alt, str) else None,
                  avoid_ids=reserved)
        if not hasattr(self, "_blocks"):
            self._blocks = []
        self._blocks.append((slide, where, box))  # for check_blocks, once every slide is whole

    def check_blocks(self) -> None:
        """Say which shapes of a slide lie over or under one of its blocks (once per build).

        Called when every slide is whole, because a shape added after the block counts too.
        A block is one object PowerPoint draws by itself: later shapes in the slide's order
        are drawn over it where PowerPoint keeps that order, and Microsoft describes the
        block as drawn above everything else on its slide on Mac and iPad. Either way one of
        the two hides the other, and nothing else reports it: the text is still measured,
        and the preview shows the block's picture where the text should be.

        Only shapes that carry something are named: text, a picture, a table, a chart or a
        group. A plain shape with no text under a block is a ground, and is left alone.
        """
        blocks, self._blocks = getattr(self, "_blocks", []), []
        for slide, where, (bx, by, bw, bh) in blocks:
            hidden = []
            for shape in slide.shapes:
                if None in (shape.left, shape.top, shape.width, shape.height) or not shape.width or not shape.height:
                    continue
                text = shape.text_frame.text.strip() if shape.has_text_frame else ""
                if not text and not shape._element.tag.endswith(("}pic", "}graphicFrame", "}grpSp")):
                    continue
                w = min(shape.left + shape.width, bx + bw) - max(shape.left, bx)
                h = min(shape.top + shape.height, by + bh) - max(shape.top, by)
                # More than a sliver: a twentieth of the shape, so boxes that only touch pass.
                if w > 0 and h > 0 and w * h * 20 >= shape.width * shape.height:
                    label = " ".join(text.split())
                    hidden.append(f'"{label[:24]}{"…" if len(label) > 24 else ""}"' if label else shape.name)
            if hidden:
                names = ", ".join(hidden[:4]) + (f" and {len(hidden) - 4} more" if len(hidden) > 4 else "")
                self.build_warnings.append(
                    f"{where}: {len(hidden)} shape(s) share the block's place ({names}); a block and what "
                    "overlaps it hide one another (on Mac and iPad the block is drawn above everything on "
                    "its slide), so move them off the block's box or give the block a smaller one")
