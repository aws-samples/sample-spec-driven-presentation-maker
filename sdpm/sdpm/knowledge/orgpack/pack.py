# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Read and check an organisation pack: one implementation for every mode.

:func:`read_pack` reads a pack through its :class:`.files.PackFiles` and builds the
organisation's layer from the items that pass. Every problem found is returned, one line
each, ``<where>: <what>``; the reading does not stop at the first one.

The mode says how deep the checks go:

- ``build`` (installing, ``sdpm org check``, the cloud deployment) runs every check; the
  caller refuses the pack on any problem.
- ``folder`` (a pack folder named by ``org_dir``) runs the content checks too, but leaves
  out only the item a problem is in and keeps the rest. An SVG that sanitising would
  change is a problem here, so the bytes this mode serves are always sanitised bytes.
- ``installed`` (a pack that was built) reads names, sizes, metadata, themes and
  manifests; file contents were checked when the pack was built. The ``version.json``
  :func:`.builder.build` writes is part of the pack in this mode only; in the other modes
  it is an unknown entry, since the build writes it.

``pack.yaml`` or ``policy.yaml`` with any problem gives a layer with no items. A pack item
with the name of a built-in one is used instead of it: that is a notice, never a problem.
"""

from __future__ import annotations

import dataclasses
import json
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Literal, Mapping, Optional

from sdpm import config
from sdpm.knowledge import layers, themes
from sdpm.knowledge.assets import rules
from sdpm.knowledge.assets.manifest import ParsedManifest, parse_manifest, problem_summary, unreadable_reason
from sdpm.knowledge.assets.validation import inspect_asset
from sdpm.knowledge.reference import BUNDLED_STYLES_DIR, html_title
from sdpm.knowledge.themes.format import MAX_BYTES as MAX_THEME_BYTES

from . import limits
from .files import FolderPackFiles, PackEntry, PackFiles
from .meta import HIDE_KEYS, PackMeta, PolicyDoc, read_pack_yaml, read_policy_yaml
from .styles import style_problems
from .templates import pptx_problems

CheckMode = Literal["build", "folder", "installed"]

_TOP_FILES = ("pack.yaml", "policy.yaml")
_VERSION_FILE = "version.json"
_TOP_FOLDERS = ("assets", "styles", "templates", "themes")
_IGNORED_PREFIXES = ("LICENSE", "NOTICE")
_LEGACY_SOURCE = "icons-legacy"
_KIND_WORD = {"styles": "style", "templates": "template", "themes": "theme", "assetSources": "asset source"}


@dataclass(frozen=True)
class CheckResult:
    """``problems``: why the pack is refused (``build``) or why an item was left out
    (``folder``, ``installed``). ``notices``: what to know; never a reason to refuse."""

    problems: list[str] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BuiltinNames:
    """The names of the bundled styles, templates, themes and asset sources.

    ``asset_keys`` holds each bundled source's keys when its catalog is installed here, and
    is ``None`` when no bundled catalog is (a cloud build has none).
    """

    styles: frozenset[str]
    templates: frozenset[str]
    themes: frozenset[str]
    sources: frozenset[str]
    asset_keys: Optional[Mapping[str, frozenset[str]]] = None


def builtin_names() -> BuiltinNames:
    """The bundled names of this checkout."""
    asset_keys: dict[str, frozenset[str]] = {}
    for source in rules.BUILTIN_SOURCES:
        path = Path(config.ASSETS_DIR) / source / "manifest.json"
        if not path.is_file():
            continue
        parsed = parse_manifest(json.loads(path.read_text(encoding="utf-8")), default_source=source)
        asset_keys[source] = frozenset(parsed.items) if parsed is not None else frozenset()
    return BuiltinNames(
        styles=frozenset(p.stem for p in BUNDLED_STYLES_DIR.glob("*.html")),
        templates=frozenset(p.stem for p in Path(config.TEMPLATES_DIR).glob("*.pptx")),
        themes=frozenset(themes.BUILTIN),
        sources=frozenset(rules.BUILTIN_SOURCES),
        asset_keys=asset_keys or None,
    )


@dataclass
class OrgLayer:
    """The organisation's layer: the items that passed, and the result of the checks.

    Paths are pack-relative POSIX paths. ``styles`` maps a name to ``(path, title)``,
    ``templates`` a name to ``(path, note)`` (the note is the normalised text of
    ``templates/<name>.md``, ``""`` without one), ``themes`` an id to its theme, and
    ``sources`` a source name to ``(folder, manifest)`` where the manifest holds only the
    items kept. ``cleaned`` holds the sanitised bytes of each SVG sanitising changes
    (``build`` only).
    """

    name: str
    version: str
    description: str
    policy: layers.Policy
    styles: dict[str, tuple[str, str]]
    templates: dict[str, tuple[str, str]]
    themes: dict[str, themes.Theme]
    sources: dict[str, tuple[str, ParsedManifest]]
    result: CheckResult
    files: PackFiles
    cleaned: dict[str, bytes] = field(default_factory=dict)


def check(root: Path, builtin: BuiltinNames, mode: CheckMode) -> CheckResult:
    """The result of reading the pack folder ``root`` in ``mode``."""
    return read_pack(FolderPackFiles(root), builtin, mode).result


def read_pack(files: PackFiles, builtin: BuiltinNames, mode: CheckMode) -> OrgLayer:
    """The organisation's layer read from ``files`` in ``mode``, with every problem and notice."""
    if mode not in ("build", "folder", "installed"):
        raise ValueError(f"unknown check mode: {mode!r}")
    return _Reader(files, builtin, mode).read()


class _Reader:
    def __init__(self, files: PackFiles, builtin: BuiltinNames, mode: CheckMode):
        self.files = files
        self.builtin = builtin
        self.mode = mode
        self.deep = mode in ("build", "folder")
        self.problems: list[str] = list(getattr(files, "problems", ()))
        self.notices: list[str] = []
        self.entries: dict[str, PackEntry] = {e.path: e for e in files.entries()}
        self.cleaned: dict[str, bytes] = {}
        #: Names a file of the pack gives, whether or not the item passed (step 7).
        self.declared: dict[str, set[str]] = {key: set() for key in _KIND_WORD}

    # --- the layer ------------------------------------------------------------------------

    def _layer(self, meta: Optional[PackMeta], policy: layers.Policy = layers.EMPTY_POLICY,
               styles=None, templates=None, theme_items=None, sources=None) -> OrgLayer:
        return OrgLayer(
            name=meta.name if meta else "", version=meta.version if meta else "",
            description=meta.description if meta else "", policy=policy,
            styles=styles or {}, templates=templates or {}, themes=theme_items or {}, sources=sources or {},
            result=CheckResult(self.problems, self.notices), files=self.files, cleaned=self.cleaned,
        )

    def read(self) -> OrgLayer:
        if not self._top_level():
            return self._layer(None)
        meta, policy_doc = self._metadata()
        if meta is None or policy_doc is None:
            return self._layer(meta)
        styles = self._styles()
        templates = self._templates()
        theme_items = self._themes()
        sources = self._sources()
        policy = self._policy(policy_doc, styles, templates, theme_items, sources)
        return self._layer(meta, policy, styles, templates, theme_items, sources)

    # --- step 1: the top level, counts and sizes ------------------------------------------

    def _top_level(self) -> bool:
        unknown: list[str] = []
        for path in self.entries:
            top, slash, _rest = path.partition("/")
            if slash:
                if top not in _TOP_FOLDERS:
                    unknown.append(top + "/")
            elif (top not in _TOP_FILES and top != "README.md" and not top.startswith(_IGNORED_PREFIXES)
                  and not (top == _VERSION_FILE and self.mode == "installed")):
                unknown.append(top)
        self.problems += [f"unknown entry '{name}'" for name in dict.fromkeys(unknown)]
        if len(self.entries) > limits.MAX_FILES:
            self.problems.append(f"the pack holds more than {limits.MAX_FILES} files")
            return False
        if sum(e.size for e in self.entries.values()) > limits.MAX_UNPACKED_BYTES:
            self.problems.append(f"the pack holds more than {limits.MAX_UNPACKED_BYTES // limits.MiB} MiB")
            return False
        return True

    def _under(self, folder: str) -> list[str]:
        return [path for path in self.entries if path.startswith(folder + "/")]

    def _too_large(self, path: str, max_bytes: int) -> bool:
        if self.entries[path].size > max_bytes:
            self.problems.append(f"{path}: larger than {_size(max_bytes)}")
            return True
        return False

    def _builtin_notice(self, path: str, name: str, kind: str) -> None:
        builtin = {"styles": self.builtin.styles, "templates": self.builtin.templates,
                   "themes": self.builtin.themes, "assetSources": self.builtin.sources}[kind]
        if name in builtin:
            self.notices.append(f"{path}: '{name}' is also a built-in {_KIND_WORD[kind]}; the organisation's one is used")

    def _capped(self, names: dict[str, str], cap: int, where: str, kind: str) -> dict[str, str]:
        """``names`` (name -> path) without the ones past ``cap`` in name order."""
        ordered = dict(sorted(names.items()))
        if len(ordered) <= cap:
            return ordered
        kept = dict(list(ordered.items())[:cap])
        left = list(ordered)[cap:]
        self.problems.append(f"{where}: more than {cap} {kind}; left out: {', '.join(left)}")
        return kept

    # --- step 2: pack.yaml and policy.yaml ------------------------------------------------

    def _metadata(self) -> tuple[Optional[PackMeta], Optional[PolicyDoc]]:
        meta = None
        if "pack.yaml" not in self.entries:
            self.problems.append("pack.yaml: missing")
        elif not self._too_large("pack.yaml", limits.MAX_PACK_YAML_BYTES):
            meta, problems = read_pack_yaml(self.files.read("pack.yaml"))
            self.problems += problems
        policy: Optional[PolicyDoc] = PolicyDoc(hide={key: () for key in HIDE_KEYS})
        if "policy.yaml" in self.entries:
            if self._too_large("policy.yaml", limits.MAX_POLICY_YAML_BYTES):
                policy = None
            else:
                policy, problems = read_policy_yaml(self.files.read("policy.yaml"))
                self.problems += problems
        return meta, policy

    # --- step 3: styles -------------------------------------------------------------------

    def _styles(self) -> dict[str, tuple[str, str]]:
        found: dict[str, str] = {}
        for path in self._under("styles"):
            rest = path[len("styles/"):]
            if "/" in rest or not rest.endswith(".html"):
                self.problems.append(f"{path}: is not a style file (styles/<name>.html)")
                continue
            name = rest[:-len(".html")]
            if not limits.STYLE_NAME_RE.fullmatch(name):
                self.problems.append(f"{path}: '{name}' is not a style name (1 to 64 of A-Z, a-z, 0-9, _ and -)")
                continue
            self.declared["styles"].add(name)
            found[name] = path
        styles: dict[str, tuple[str, str]] = {}
        for name, path in self._capped(found, limits.MAX_STYLES, "styles/", "styles").items():
            if self._too_large(path, limits.MAX_STYLE_BYTES):
                continue
            data = self.files.read(path)
            if self.deep:
                try:
                    html = data.decode("utf-8")
                except UnicodeDecodeError:
                    self.problems.append(f"{path}: is not UTF-8 text")
                    continue
                problems = style_problems(html)
                if problems:
                    self.problems += [f"{path}: {problem}" for problem in problems]
                    continue
            else:
                html = data.decode("utf-8", errors="replace")
            styles[name] = (path, html_title(html))
            self._builtin_notice(path, name, "styles")
        return styles

    # --- step 4: templates ----------------------------------------------------------------

    def _templates(self) -> dict[str, tuple[str, str]]:
        pptx: dict[str, str] = {}
        notes: dict[str, str] = {}
        for path in self._under("templates"):
            rest = path[len("templates/"):]
            stem, dot, ext = rest.rpartition(".")
            if "/" in rest or not dot or ext not in ("pptx", "md"):
                self.problems.append(f"{path}: is not a template file (templates/<name>.pptx or .md)")
                continue
            if not limits.TEMPLATE_NAME_RE.fullmatch(stem):
                self.problems.append(f"{path}: '{stem}' is not a template name (1 to 64 of A-Z, a-z, 0-9, "
                                     "_ . ( ) - and space, starting with a letter or digit, not ending in a space)")
                continue
            (pptx if ext == "pptx" else notes)[stem] = path
        for name, path in sorted(notes.items()):
            if name not in pptx:
                self.problems.append(f"{path}: there is no templates/{name}.pptx")
        self.declared["templates"].update(pptx)
        templates: dict[str, tuple[str, str]] = {}
        for name, path in self._capped(pptx, limits.MAX_TEMPLATES, "templates/", "templates").items():
            note = self._note(notes.get(name))
            if note is None:
                continue
            if self._too_large(path, limits.MAX_TEMPLATE_BYTES):
                continue
            if self.deep and not self._pptx_ok(path):
                continue
            templates[name] = (path, note)
            self._builtin_notice(path, name, "templates")
        return templates

    def _note(self, path: Optional[str]) -> Optional[str]:
        """The normalised text of the note at ``path`` (``""`` without one), or None on a problem."""
        if path is None:
            return ""
        if self._too_large(path, limits.MAX_TEMPLATE_NOTE_BYTES):
            return None
        try:
            return rules.normalize_description(self.files.read(path).decode("utf-8"))
        except UnicodeDecodeError:
            self.problems.append(f"{path}: is not UTF-8 text")
        except rules.AssetRejected as error:
            self.problems.append(f"{path}: {error.message}")
        return None

    def _pptx_ok(self, path: str) -> bool:
        with _local_file(self.files, path) as local:
            problems = [f"{path}: {problem}" for problem in pptx_problems(local)]
            if not problems and self.mode == "build":
                from sdpm.engine import analyzer
                try:
                    analyzer.analyze_template(local)
                except Exception as error:  # noqa: BLE001 - any failure of the analysis refuses the template
                    problems.append(f"{path}: could not be analysed: {error}")
        self.problems += problems
        return not problems

    # --- step 5: themes -------------------------------------------------------------------

    def _themes(self) -> dict[str, themes.Theme]:
        found: dict[str, str] = {}
        for path in self._under("themes"):
            rest = path[len("themes/"):]
            if "/" in rest or not rest.endswith(".json"):
                self.problems.append(f"{path}: is not a theme file (themes/<id>.json)")
                continue
            found[rest[:-len(".json")]] = path
        self.declared["themes"].update(found)
        items: dict[str, themes.Theme] = {}
        for stem, path in self._capped(found, limits.MAX_THEMES, "themes/", "themes").items():
            if self._too_large(path, MAX_THEME_BYTES):
                continue
            try:
                theme = themes.load(self.files.read(path), kind="org")
            except themes.ThemeRefused as refused:
                self.problems += [f"{path}: {reason}" for reason in refused.reasons]
                continue
            if theme.id != stem:
                self.problems.append(f"{path}: its id is '{theme.id}'; the file name must be {theme.id}.json")
                continue
            report = themes.check(theme)
            self.notices += [f"{path}: {notice}" for notice in report.notices]
            if report.failures:
                self.problems += [f"{path}: {failure}" for failure in report.failures]
                continue
            items[stem] = theme
            self._builtin_notice(path, stem, "themes")
        return items

    # --- step 6: asset sources ------------------------------------------------------------

    def _sources(self) -> dict[str, tuple[str, ParsedManifest]]:
        found: dict[str, list[str]] = {}
        for path in self._under("assets"):
            rest = path[len("assets/"):]
            source, slash, _file = rest.partition("/")
            if not slash:
                self.problems.append(f"{path}: is not in a source folder (assets/<source>/)")
                continue
            found.setdefault(source, []).append(path)
        named: dict[str, str] = {}
        for source in sorted(found):
            where = f"assets/{source}/"
            if not rules.SOURCE_NAME_RE.fullmatch(source):
                self.problems.append(f"{where}: '{source}' is not a source name "
                                     "(1 to 32 of a-z, 0-9 and -, starting and ending with a letter or digit)")
            elif source in rules.ROUTE_WORDS or source == _LEGACY_SOURCE:
                self.problems.append(f"{where}: '{source}' is a reserved word and cannot name a source")
            else:
                named[source] = where
        self.declared["assetSources"].update(named)
        sources: dict[str, tuple[str, ParsedManifest]] = {}
        for source in self._capped(named, limits.MAX_SOURCES, "assets/", "asset sources"):
            parsed = self._source(source, found[source])
            if parsed is not None:
                sources[source] = (f"assets/{source}", parsed)
                self._builtin_notice(f"assets/{source}/", source, "assetSources")
        return sources

    def _source(self, source: str, paths: list[str]) -> Optional[ParsedManifest]:
        """The source's manifest with the items whose files pass, or None on a manifest problem."""
        folder = f"assets/{source}/"
        manifest_path = folder + "manifest.json"
        if manifest_path not in self.entries:
            self.problems.append(f"{manifest_path}: missing")
            return None
        try:
            data = json.loads(self.files.read(manifest_path))
        except (ValueError, RecursionError):
            self.problems.append(f"{manifest_path}: is not JSON")
            return None
        parsed = parse_manifest(data, default_source=source)
        if parsed is None:
            self.problems.append(f"{manifest_path}: {unreadable_reason(data) or 'not a manifest'}")
            return None
        problems = []
        if parsed.problems:
            problems.append(f"{manifest_path}: {problem_summary(source, parsed)}")
        if parsed.source != source:
            problems.append(f"{manifest_path}: source is '{parsed.source}'; it must be the folder name '{source}'")
        if isinstance(data, dict) and "managedBy" in data:
            problems.append(f"{manifest_path}: managedBy: marks a source the Web UI manages; a pack's source has none")
        if problems:
            self.problems += problems
            return None

        named = {folder + item["file"] for item in parsed.items.values()}
        for path in paths:
            if path != manifest_path and path not in named:
                self.problems.append(f"{path}: is not named by the manifest")
        bad = {path for path in sorted(named) if not self._asset_file_ok(path)}
        items = {key: item for key, item in parsed.items.items() if folder + item["file"] not in bad}
        return dataclasses.replace(parsed, items=items)

    def _asset_file_ok(self, path: str) -> bool:
        if path not in self.entries:
            self.problems.append(f"{path}: missing (named by the manifest)")
            return False
        if self._too_large(path, rules.MAX_ASSET_BYTES):
            return False
        if not self.deep:
            return True
        data = self.files.read(path)
        try:
            inspected = inspect_asset(data, path.rsplit("/", 1)[-1])
        except rules.AssetRejected as error:
            self.problems.append(f"{path}: {error.message}")
            return False
        if inspected.format != "svg" or inspected.data == data:
            return True
        if self.mode == "build":
            removed = ", ".join(inspected.sanitized.get("removed", ())) or "changes"
            self.notices.append(f"{path}: sanitising changes the SVG (removes {removed}); the sanitised SVG is used")
            self.cleaned[path] = inspected.data
            return True
        self.problems.append(f"{path}: the SVG would be changed by sanitising; "
                             "run `sdpm org check --clean <dir>` and commit the cleaned file")
        return False

    # --- step 7: the policy ---------------------------------------------------------------

    def _unknown(self, where: str, message: str) -> None:
        if self.mode == "build":
            self.problems.append(f"{where}: {message}")
        else:
            self.notices.append(f"{where}: {message}; skipped")

    def _policy(self, doc: PolicyDoc, styles: dict, templates: dict, theme_items: dict,
                sources: dict) -> layers.Policy:
        where = "policy.yaml"
        builtin = {"styles": self.builtin.styles, "templates": self.builtin.templates,
                   "themes": self.builtin.themes, "assetSources": self.builtin.sources}
        # A build refuses on any problem, so a default or a hide list is measured against every
        # item the pack names; elsewhere against the items kept, since those are what is shown.
        if self.mode == "build":
            kept = {kind: self.declared[kind] for kind in layers.ITEM_KINDS}
        else:
            kept = {"styles": set(styles), "templates": set(templates), "themes": set(theme_items)}
        hidden: dict[str, set[str]] = {key: set() for key in HIDE_KEYS}
        for key in (*layers.ITEM_KINDS, "assetSources"):
            for name in doc.hide[key]:
                if name in builtin[key] or name in self.declared[key]:
                    hidden[key].add(name)
                else:
                    self._unknown(f"{where}: hide.{key}",
                                  f"'{name}' is neither a built-in {_KIND_WORD[key]} nor one of this pack's")
        for item in doc.hide["assets"]:
            if self._hidden_asset_known(item, sources):
                hidden["assets"].add(item)

        for kind in layers.ITEM_KINDS:
            visible = (builtin[kind] | kept[kind]) - hidden[kind]
            if not visible and hidden[kind]:
                hidden[kind] = set()
                self.problems.append(f"{where}: hide.{kind}: hides every {_KIND_WORD[kind]}; "
                                     f"at least one must stay visible" + ("" if self.mode == "build" else
                                                                         "; the list is not applied"))
        defaults: dict[str, Optional[str]] = {}
        for kind, key, value in (("styles", "defaultStyle", doc.default_style),
                                 ("templates", "defaultTemplate", doc.default_template),
                                 ("themes", "defaultTheme", doc.default_theme)):
            visible = (builtin[kind] | kept[kind]) - hidden[kind]
            if value is None or value in visible:
                defaults[kind] = value
                continue
            defaults[kind] = None
            self.problems.append(f"{where}: {key}: '{value}' is not a visible {_KIND_WORD[kind]}"
                                 + ("" if self.mode == "build" else "; it is not used"))
        return layers.Policy(
            hidden={key: frozenset(names) for key, names in hidden.items()},
            default_style=defaults["styles"], default_template=defaults["templates"],
            default_theme=defaults["themes"],
        )

    def _hidden_asset_known(self, item: str, sources: dict) -> bool:
        where = "policy.yaml: hide.assets"
        source, _slash, key = item.partition("/")
        if source in self.declared["assetSources"]:
            if source in sources and key in sources[source][1].items:
                return True
            self._unknown(where, f"'{item}': this pack's source {source} has no asset '{key}'")
            return False
        if source in self.builtin.sources:
            keys = (self.builtin.asset_keys or {}).get(source)
            if keys is not None and key not in keys:
                self.notices.append(f"{where}: '{item}': the bundled source {source} has no asset '{key}' here")
            return True
        self._unknown(where, f"'{item}': '{source}' is neither a built-in asset source nor one of this pack's")
        return False


def _size(max_bytes: int) -> str:
    if max_bytes % limits.MiB == 0:
        return f"{max_bytes // limits.MiB} MiB"
    return f"{max_bytes // limits.KiB} KiB"


@contextmanager
def _local_file(files: PackFiles, path: str) -> Iterator[Path]:
    """The listed file ``path`` on the local disk; a temporary copy when it is kept elsewhere."""
    local = files.local_path(path)
    if local is not None:
        yield local
        return
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / path.rsplit("/", 1)[-1]
        copy.write_bytes(files.read(path))
        yield copy
