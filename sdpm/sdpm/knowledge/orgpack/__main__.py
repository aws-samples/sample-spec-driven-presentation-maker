# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""``python -m sdpm.knowledge.orgpack``: check, build, install, remove or show an organisation pack.

``check <dir|zip> [--clean]`` checks a pack as installing it would, and writes nothing
unless ``--clean`` is given. Problems and notices are printed on separate lines. With
``--clean`` (a folder only), each SVG that sanitising changes is first rewritten in place.
Exit 0 when the pack passes; 1 when it has a problem or the zip is not safe to unpack; 2 on
a wrong command line, a missing path, or ``--clean`` with a zip.

``build <src> <out>`` checks the pack folder or zip ``src`` and writes it to the folder
``out``, which must not exist or be empty. Exit 0 when it is written; 1 when the pack has a
problem (nothing is written); 2 on a wrong command line, a missing ``src``, or an ``out``
that is not empty.

``install <zip>`` checks the zip and makes it this machine's organisation pack. Exit 0 when
it is installed or already was; 1 when it is refused (every reason is printed; the pack
that was installed stays); 2 on a wrong command line or a missing zip.

``remove`` removes the installed pack. Exit 0 when it is removed or none was installed; 1
when another install or removal is running or the folder cannot be renamed.

``status [--json]`` shows this machine's pack, where it is read from, its problems and its
notices. Exit 0, also when the pack has problems.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from . import local
from .archive import ArchiveRefused, extract_safe
from .builder import PackRefused, build, clean
from .files import FolderPackFiles
from .pack import builtin_names, read_pack
from .view import local_view

_CLEANED = "; read through org_dir this SVG is left out, and --clean rewrites it"


def _label(name: str, version: str, path: Path) -> str:
    return f"{name} v{version}" if name else path.name


def _check(path: Path, do_clean: bool) -> int:
    if path.is_file() and do_clean:
        print(f"{path}: --clean rewrites a pack folder, not a zip", file=sys.stderr)
        return 2
    builtin = builtin_names()
    with tempfile.TemporaryDirectory() as tmp:
        if path.is_file():
            try:
                root = extract_safe(path, Path(tmp))
            except ArchiveRefused as refused:
                for reason in refused.reasons:
                    print(f"problem: {reason}")
                print(f"{path.name}: the zip was not unpacked")
                return 1
        else:
            root = path
            if do_clean:
                for cleaned in clean(root, builtin):
                    print(f"cleaned: {cleaned}")
        layer = read_pack(FolderPackFiles(root), builtin, "build")
    result = layer.result
    for problem in result.problems:
        print(f"problem: {problem}")
    for notice in result.notices:
        changed = notice.split(": ", 1)[0] in layer.cleaned
        print(f"notice: {notice}{_CLEANED if changed else ''}")
    label = _label(layer.name, layer.version, path)
    count = len(result.problems)
    if count:
        print(f"{label}: {count} problem{'s' if count != 1 else ''}")
        return 1
    print(f"{label}: passes")
    return 0


def _build(src: Path, out: Path) -> int:
    try:
        result = build(src, out)
    except PackRefused as refused:
        for problem in refused.result.problems:
            print(f"problem: {problem}", file=sys.stderr)
        print(f"{src.name}: not built ({len(refused.result.problems)} problems)", file=sys.stderr)
        return 1
    except ArchiveRefused as refused:
        for reason in refused.reasons:
            print(f"problem: {reason}", file=sys.stderr)
        print(f"{src.name}: the zip was not unpacked", file=sys.stderr)
        return 1
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    for notice in result.notices:
        print(f"notice: {notice}", file=sys.stderr)
    version = json.loads((out / "version.json").read_text(encoding="utf-8"))
    counts = (len(list((out / "styles").glob("*.html"))), len(list((out / "templates").glob("*.pptx"))),
              len(list((out / "themes").glob("*.json"))),
              len([p for p in (out / "assets").glob("*") if p.is_dir()]))
    print(f"{version['name']} v{version['version']}: {counts[0]} styles, {counts[1]} templates, "
          f"{counts[2]} themes, {counts[3]} asset sources")
    return 0


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'s' if count != 1 else ''}"


def _refused(refused: local.InstallRefused) -> int:
    for reason in refused.reasons:
        print(f"problem: {reason}", file=sys.stderr)
    print(f"{refused.code}: {refused.message}", file=sys.stderr)
    return 1


def _install(path: Path) -> int:
    try:
        result = local.install(path)
    except local.InstallRefused as refused:
        return _refused(refused)
    if result.same:
        print(f"{result.name} v{result.version} is already installed")
    else:
        counts = result.counts
        print(f"Installed {result.name} v{result.version} ({_plural(counts['styles'], 'style')}, "
              f"{_plural(counts['templates'], 'template')}, {_plural(counts['themes'], 'theme')}, "
              f"{_plural(counts['sources'], 'asset source')})")
    for notice in result.notices:
        print(f"notice: {notice}")
    return 0


def _remove() -> int:
    try:
        local.remove()
    except local.InstallRefused as refused:
        if refused.code == "not_installed":
            print("No organisation pack is installed.")
            return 0
        return _refused(refused)
    print("Removed the organisation pack.")
    return 0


def _status(as_json: bool) -> int:
    state = local.local_state(warn=False)
    layer = state.layer
    if as_json:
        pack = {"name": layer.name, "version": layer.version, "description": layer.description} if layer else None
        print(json.dumps({**local_view(state), "pack": pack}, ensure_ascii=False, indent=2))
        return 0
    if layer is None:
        print("No organisation pack.")
    else:
        installed_at = (state.installed or {}).get("installedAt")
        when = f" (installed {installed_at[:10]})" if isinstance(installed_at, str) and installed_at else ""
        print(f"{layer.name} v{layer.version}{when}")
    print(f"  location {state.location}")
    print(f"  mode {state.mode}")
    for problem in state.problems:
        print(f"problem: {problem}")
    for notice in state.notices:
        print(f"notice: {notice}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sdpm.knowledge.orgpack", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("check", help="check a pack folder or zip as installing it would")
    one.add_argument("path", type=Path)
    one.add_argument("--clean", action="store_true", help="first rewrite each SVG sanitising changes (folder only)")
    two = commands.add_parser("build", help="check a pack folder or zip and write the built pack")
    two.add_argument("src", type=Path)
    two.add_argument("out", type=Path)
    three = commands.add_parser("install", help="check a pack zip and make it this machine's organisation pack")
    three.add_argument("zip", type=Path)
    commands.add_parser("remove", help="remove this machine's installed organisation pack")
    four = commands.add_parser("status", help="show this machine's organisation pack")
    four.add_argument("--json", action="store_true", help="print the state as JSON")
    args = parser.parse_args(argv)

    if args.command == "remove":
        return _remove()
    if args.command == "status":
        return _status(args.json)
    path = {"check": "path", "build": "src", "install": "zip"}[args.command]
    path = getattr(args, path)
    if not path.exists():
        print(f"{path}: no such file or folder", file=sys.stderr)
        return 2
    if args.command == "check":
        return _check(args.path, args.clean)
    if args.command == "install":
        return _install(args.zip)
    return _build(args.src, args.out)


if __name__ == "__main__":
    sys.exit(main())
