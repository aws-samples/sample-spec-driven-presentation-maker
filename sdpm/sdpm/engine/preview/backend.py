# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Presentation backend — LibreOffice headless."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

_WORK_DIR_NAME = "_work"


def _is_wsl() -> bool:
    return Path("/proc/version").exists() and "microsoft" in Path("/proc/version").read_text().lower()


def get_work_dir(project_path: Path | None = None) -> Path:
    """Return a working directory for temp files.

    When *project_path* is given, creates ``<project_path>/_work/`` to keep
    temp files inside the project — avoids macOS EDR/DLP blocking system temp
    paths (``/private/var/folders/...``).

    When *project_path* is None, falls back to the system temp directory.
    """
    if project_path is not None:
        d = project_path / _WORK_DIR_NAME
    else:
        d = Path(tempfile.gettempdir())
    d.mkdir(parents=True, exist_ok=True)
    return d


class LibreOfficeBackend:
    """LibreOffice headless backend for PDF/SVG export."""

    name = "libreoffice"

    def __init__(self, soffice_path: str = "soffice"):
        self._soffice = soffice_path

    def _make_cmd(self, fmt: str, outdir: str, pptx_path: Path) -> tuple[list[str], dict[str, str]]:
        """Build command and env for LibreOffice conversion.

        The throwaway profile goes in ``-env:UserInstallation``, on every platform, and never
        in ``HOME``. fontconfig reads the user's own fonts from ``$HOME/.local/share/fonts``
        and its cache from ``$HOME/.cache/fontconfig``, so pointing ``HOME`` at an empty
        directory hid every font the user had installed: a deck asking for Meiryo was laid out
        in whatever Latin face fontconfig fell back to, which has no Japanese glyphs and about
        0.6 em of advance where a Japanese character has 1 em. LibreOffice then fitted 29
        characters on a line that holds 17, and still wrote ``font-family="Meiryo"`` into the
        export — so every viewer with the font drew the line 1.66x too wide, overflowing its
        text box. Measured on a translated deck of ours, against the same file exported with
        ``HOME`` left alone: 17 characters a line, matching PowerPoint.
        """
        env = os.environ.copy()
        profile = Path(outdir).resolve().as_uri()
        cmd = [self._soffice, "--headless", f"-env:UserInstallation={profile}",
               "--convert-to", fmt, "--outdir", outdir, str(pptx_path)]
        return cmd, env

    def export_pdf(self, pptx_path: Path, pdf_path: Path, work_dir: Path | None = None) -> bool:
        """Export PPTX to PDF. Returns True on success."""
        base = work_dir or get_work_dir()
        tmp_dir = tempfile.mkdtemp(dir=base)
        try:
            cmd, env = self._make_cmd("pdf", tmp_dir, pptx_path)
            subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
                cmd, env=env, capture_output=True, text=True, timeout=120, check=True, stdin=subprocess.DEVNULL,
            )
            tmp_pdf = Path(tmp_dir) / (pptx_path.stem + ".pdf")
            if tmp_pdf.exists():
                shutil.move(str(tmp_pdf), str(pdf_path))
                return True
            return False
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError):
            return False
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def export_svg(self, pptx_path: Path, work_dir: Path | None = None) -> Path | None:
        """Export PPTX to SVG. Returns temp SVG path or None on failure.

        Caller is responsible for cleaning up the parent directory.
        """
        base = work_dir or get_work_dir()
        tmp_dir = tempfile.mkdtemp(dir=base)
        try:
            cmd, env = self._make_cmd("svg", tmp_dir, pptx_path)
            subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
                cmd, env=env, capture_output=True, text=True, timeout=120, check=True, stdin=subprocess.DEVNULL,
            )
            tmp_svg = Path(tmp_dir) / (pptx_path.stem + ".svg")
            if tmp_svg.exists():
                return tmp_svg
            return None
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError):
            shutil.rmtree(tmp_dir, ignore_errors=True)
            return None


def detect_backend() -> LibreOfficeBackend | None:
    """Return LibreOffice backend if available (PATH, then the usual app locations)."""
    from .environment import soffice_path

    found = soffice_path()
    return LibreOfficeBackend(soffice_path=found) if found else None
