"""Sandbox for run_python: AST inspection + runner template generation."""

from __future__ import annotations

import ast


# --- Layer 1: AST inspection ---

_BLOCKED_NAMES = frozenset({
    "exec", "eval", "compile", "open", "getattr", "setattr", "delattr",
    "globals", "locals", "vars", "dir", "breakpoint", "__import__",
})


def check_code(code: str) -> list[str]:
    """Parse *code* and return a list of violations (empty = OK)."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f"Line {e.lineno}: SyntaxError: {e.msg}"]

    violations: list[str] = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", "?")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            violations.append(f"Line {line}: import statement is not allowed")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                violations.append(
                    f"Line {line}: dunder access '{node.attr}' is not allowed"
                )
        elif isinstance(node, ast.Name) and node.id in _BLOCKED_NAMES:
            violations.append(
                f"Line {line}: '{node.id}' is not allowed in sandbox"
            )
    return violations


# --- Layer 2+3: Runner template ---

_RUNNER_WITH_DECK = '''\
import json, os, sys, time
from pathlib import Path

deck_dir = Path(sys.argv[1]).resolve()

def _write_atomic(p, text):
    # Copy of sdpm.utils.io.write_text_atomic: a sibling build or the Web UI reading this
    # file sees the old or the new content, never half of it. Not imported: the runner's
    # cwd is the deck folder, which comes first on sys.path.
    tmp = p.with_name("." + p.name + "." + os.urandom(8).hex() + ".tmp")
    try:
        with open(tmp, "x", encoding="utf-8") as f:
            f.write(text)
        for attempt in range(5):
            try:
                os.replace(tmp, p)
                break
            except PermissionError:
                if os.name != "nt" or attempt == 4:
                    raise
                time.sleep(0.05)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise

def _resolve(rel_path, for_write=False):
    resolved = (deck_dir / rel_path).resolve()
    prefix = str(deck_dir) + os.sep
    if not (str(resolved).startswith(prefix) or resolved == deck_dir):
        raise PermissionError(f"Access denied: {rel_path}")
    relative = resolved.relative_to(deck_dir)
    if for_write and len(relative.parts) >= 2 and relative.parts[:2] == ("attachments", "imports"):
        raise PermissionError(f"Committed import bundles are read-only: {rel_path}")
    return resolved

def read_json(path):
    p = _resolve(path)
    return json.loads(p.read_text(encoding="utf-8"))

def write_json(path, data):
    p = _resolve(path, for_write=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    _write_atomic(p, json.dumps(data, ensure_ascii=False, indent=2) + "\\n")

def read_text(path):
    return _resolve(path).read_text(encoding="utf-8")

def write_text(path, text):
    p = _resolve(path, for_write=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    _write_atomic(p, text)

def list_files(subdir="."):
    d = _resolve(subdir)
    if not d.is_dir():
        raise FileNotFoundError(f"Not a directory: {subdir}")
    # Folders end with "/" (slides/), so an empty listing never hides them.
    return sorted(f.name + "/" if f.is_dir() else f.name for f in d.iterdir() if f.is_dir() or f.is_file())

# The translate role's two steps, run by the same scripts the CLI runs (sdpm/scripts/).
scripts_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else None
# The deck folder (the cwd) leaves the import path: user code can write a .py file there,
# and an import made by a helper would otherwise run it outside the sandbox.
sys.path[:] = [p for p in sys.path if p not in ("", ".") and Path(p).resolve() != deck_dir]

def _translate_script(name):
    import importlib.util
    if scripts_dir is None:
        raise RuntimeError("the translate scripts are not available in this run_python")
    spec = importlib.util.spec_from_file_location(name, scripts_dir / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def _check_helper_paths():
    # The scripts open these paths directly; a symlink among them must not lead out of the deck.
    paths = ["deck.json", "slides", "translate", "translate/translation_map.json", "translate/texts.tsv"]
    slides = deck_dir / "slides"
    if slides.is_dir():
        paths += ["slides/" + p.name for p in slides.glob("*.json")]
    for rel in paths:
        if (deck_dir / rel).exists() or (deck_dir / rel).is_symlink():
            _resolve(rel, for_write=True)

def translate_extract():
    # Writes translate/ in this deck (the one run_python runs in) and nothing else.
    _check_helper_paths()
    if (deck_dir / "translate").exists() or (deck_dir / "translate").is_symlink():
        raise FileExistsError("translate/ already exists in this deck: fill translate/translation_map.json")
    count = _translate_script("translate_extract").write_dictionary(deck_dir)
    print(f"translate/translation_map.json: {count} entries")
    return count

def translate_apply(dry_run=False):
    # Rewrites this deck's slides/*.json and deck.json title from its translate/ dictionary.
    _check_helper_paths()
    if _translate_script("translate_apply").apply_deck(deck_dir, dry_run=bool(dry_run)):
        raise RuntimeError("translate_apply failed: the message above says why")

_safe_builtins = {
    "print": print, "len": len, "range": range, "enumerate": enumerate,
    "sorted": sorted, "isinstance": isinstance, "type": type,
    "str": str, "int": int, "float": float, "bool": bool,
    "list": list, "dict": dict, "tuple": tuple, "set": set,
    "min": min, "max": max, "sum": sum, "abs": abs, "round": round,
    "any": any, "all": all, "zip": zip, "map": map, "filter": filter,
    "reversed": reversed, "repr": repr,
    "True": True, "False": False, "None": None,
}

code = sys.stdin.read()
exec(code, {"__builtins__": _safe_builtins, "__name__": "__main__",
     "read_json": read_json, "write_json": write_json,
     "read_text": read_text, "write_text": write_text,
     "list_files": list_files,
     "translate_extract": translate_extract, "translate_apply": translate_apply})
'''



def make_runner(deck_id: str) -> str:
    """Return the runner script. Static template — code comes via stdin."""
    del deck_id  # one runner: code always runs inside a deck workspace
    return _RUNNER_WITH_DECK


# --- Style runner ---

_RUNNER_STYLE = '''\
import json, os, sys, re
from pathlib import Path

user_styles_dir = Path(sys.argv[1]).resolve()
styles_dirs = json.loads(sys.argv[2])
org_names = set(json.loads(sys.argv[3])) if len(sys.argv) > 3 else set()
reserved = {n.casefold() for n in org_names}
org_dir = sys.argv[4] if len(sys.argv) > 4 else ""

def _usable(d, stem):
    """False for a style in the organisation's folder that its checks left out."""
    return not org_dir or d != org_dir or stem in org_names

def _validate_name(name):
    if not name or "/" in name or "\\\\" in name or ".." in name:
        raise PermissionError(f"Invalid style name: {name}")
    return name

def read_style(name):
    """Read an existing style HTML by name (searches all style dirs)."""
    name = _validate_name(name)
    filename = name + ".html" if not name.endswith(".html") else name
    for d in styles_dirs:
        p = Path(d) / filename
        if p.exists() and _usable(d, p.stem):
            return p.read_text(encoding="utf-8")
    available = []
    for d in styles_dirs:
        dp = Path(d)
        if dp.is_dir():
            available.extend(f.stem for f in dp.iterdir() if f.suffix == ".html" and _usable(d, f.stem))
    raise FileNotFoundError(f"Style not found: {name}. Available: {sorted(set(available))}")

def write_style(name, html):
    """Save style HTML to user styles directory. name = file stem (no .html extension)."""
    name = _validate_name(name)
    filename = name + ".html" if not name.endswith(".html") else name
    stem = filename[:-len(".html")]
    if stem.casefold() in reserved:
        raise PermissionError(f"{stem} is used by your organisation; save under another name")
    user_styles_dir.mkdir(parents=True, exist_ok=True)
    dest = user_styles_dir / filename
    dest.write_text(html, encoding="utf-8")
    title_m = re.search(r"<title>(.+?)</title>", html, re.IGNORECASE)
    title = title_m.group(1).strip() if title_m else name
    # Signal save result to parent process via stderr JSON
    sys.stderr.write("__STYLE_SAVED__" + json.dumps({"title": title, "filename": filename, "path": str(dest)}) + "\\n")

_safe_builtins = {
    "print": print, "len": len, "range": range, "enumerate": enumerate,
    "sorted": sorted, "isinstance": isinstance, "type": type,
    "str": str, "int": int, "float": float, "bool": bool,
    "list": list, "dict": dict, "tuple": tuple, "set": set,
    "min": min, "max": max, "sum": sum, "abs": abs, "round": round,
    "any": any, "all": all, "zip": zip, "map": map, "filter": filter,
    "reversed": reversed, "repr": repr,
    "True": True, "False": False, "None": None,
    "ValueError": ValueError, "PermissionError": PermissionError,
    "FileNotFoundError": FileNotFoundError, "Exception": Exception,
}

code = sys.stdin.read()
exec(code, {"__builtins__": _safe_builtins, "__name__": "__main__",
     "read_style": read_style, "write_style": write_style})
'''


def make_style_runner() -> str:
    """Return the style runner script.

    Expects sys.argv[1]=user_styles_dir, sys.argv[2]=styles_dirs JSON and, optionally,
    sys.argv[3]=the organisation's style names JSON (write_style refuses them in any case)
    and sys.argv[4]=the organisation's styles folder, one of styles_dirs (read_style finds
    only those names there).
    """
    return _RUNNER_STYLE
