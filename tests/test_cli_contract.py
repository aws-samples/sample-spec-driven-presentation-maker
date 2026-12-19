# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""CLI subcommands mirror public contract names without legacy aliases."""

import re
import subprocess
import sys
from pathlib import Path

import pytest


def test_cli_subcommands_match_contract_vocabulary() -> None:
    root = Path(__file__).resolve().parents[1]
    cli = root / "sdpm" / "scripts" / "pptx_builder.py"
    result = subprocess.run(
        [sys.executable, str(cli), "--help"],
        capture_output=True,
        check=True,
        text=True,
    )
    choices_match = re.search(r"\{([^}]+)\}", result.stdout)
    assert choices_match is not None
    choices = set(choices_match.group(1).split(","))

    contract_commands = {
        "generate_pptx", "list_styles", "start", "read_guides",
        "analyze_template", "search_assets", "list_templates",
        "init_deck_workspace", "code_to_slide", "grid", "diff_pptx",
        "arch_diagram",
    }
    unchanged_cli_only = {"preview", "measure", "image-size", "list-asset-sources", "generate_html"}
    old_commands = {
        "generate", "examples", "workflows", "guides", "analyze-template",
        "search-assets", "list-templates", "init", "code-block", "diff",
        "layout", "search-patterns", "read_examples", "read_workflows",
        "list_workflows", "init_presentation",
    }
    assert contract_commands | unchanged_cli_only <= choices
    assert choices.isdisjoint(old_commands)


def _cli_init(tmp_path: Path, *extra: str) -> str:
    root = Path(__file__).resolve().parents[1]
    cli = root / "sdpm" / "scripts" / "pptx_builder.py"
    result = subprocess.run(
        [sys.executable, str(cli), "init_deck_workspace", "d", "-o", str(tmp_path / "d"), *extra],
        capture_output=True,
        check=True,
        text=True,
    )
    return result.stdout


def test_cli_init_prints_html_format_notes(tmp_path: Path) -> None:
    """L1 agents get the same format_notes the init_deck_workspace tool returns."""
    from sdpm.entry import format_notes

    out = _cli_init(tmp_path, "--output-format", "html")
    notes = format_notes("html")
    assert notes and "format_notes:" in out and notes.strip() in out


def test_cli_init_pptx_prints_no_format_notes(tmp_path: Path) -> None:
    out = _cli_init(tmp_path)
    assert "format_notes" not in out
    assert out.startswith("output_dir:")


def test_cli_generate_stops_on_invalid_output_format(tmp_path: Path) -> None:
    """An explicit invalid outputFormat exits 1 instead of falling through to a PPTX build."""
    import json

    _cli_init(tmp_path)
    deck = tmp_path / "d"
    deck_json = json.loads((deck / "deck.json").read_text(encoding="utf-8"))
    deck_json["outputFormat"] = "htlm"
    (deck / "deck.json").write_text(json.dumps(deck_json), encoding="utf-8")
    cli = Path(__file__).resolve().parents[1] / "sdpm" / "scripts" / "pptx_builder.py"
    result = subprocess.run(
        [sys.executable, str(cli), "generate_pptx", str(deck), "-o", str(deck / "output.pptx")],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "outputFormat" in result.stderr
    assert not (deck / "output.pptx").exists()


def test_cli_list_styles_prints_text_only(tmp_path: Path) -> None:
    """list_styles prints the listing; there is no browser gallery and no --no-browse."""
    import os

    import sdpm.knowledge.reference as reference

    cli = Path(__file__).resolve().parents[1] / "sdpm" / "scripts" / "pptx_builder.py"
    env = {**os.environ, "XDG_CONFIG_HOME": str(tmp_path / "cfg"), "APPDATA": str(tmp_path / "cfg")}
    env.pop("SDPM_STYLES_DIR", None)
    result = subprocess.run(
        [sys.executable, str(cli), "list_styles"], capture_output=True, text=True, env=env,
    )
    assert result.returncode == 0, result.stderr
    for style in reference.BUNDLED_STYLES_DIR.glob("*.html"):
        assert f"  {style.stem} " in result.stdout
    refused = subprocess.run(
        [sys.executable, str(cli), "list_styles", "--no-browse"], capture_output=True, text=True, env=env,
    )
    assert refused.returncode == 2
    assert not hasattr(reference, "open_styles_gallery")
    assert not hasattr(reference, "generate_styles_index")


def _cli_module():
    import importlib.util

    path = Path(__file__).resolve().parents[1] / "sdpm" / "scripts" / "pptx_builder.py"
    spec = importlib.util.spec_from_file_location("pptx_builder_search_cli", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _search_cli(monkeypatch, argv, answer=None, error=None):
    """Run ``pptx_builder.py search_assets <argv>``; returns (search_assets kwargs, what was printed)."""
    module = _cli_module()
    calls, printed = [], []

    def fake_search(**kwargs):
        calls.append(kwargs)
        if error:
            raise ValueError(error)
        return answer or {"sources": []}

    monkeypatch.setattr(module, "search_assets", fake_search)
    monkeypatch.setattr(module, "print_search_results", lambda response, limit: printed.append((response, limit)))
    monkeypatch.setattr(sys, "argv", ["pptx_builder.py", "search_assets", *argv])
    module.main()
    return calls[0], printed


def test_cli_search_assets_takes_repeated_filters_and_tags(monkeypatch) -> None:
    kwargs, printed = _search_cli(monkeypatch, [
        "vpc", "s3 bucket", "-s", "aws", "--source", "material", "-k", "icon", "-k", "logo",
        "--theme", "dark", "--tag", "Compute", "--tag", "Storage", "-n", "5"],
        answer={"results": []})
    assert kwargs == {"queries": ["vpc", "s3 bucket"], "limit": 5, "source_filter": ["aws", "material"],
                      "kind_filter": ["icon", "logo"], "theme_filter": ["dark"], "tag_filter": ["Compute", "Storage"]}
    assert printed == [({"results": []}, 5)]


def test_cli_search_assets_without_queries_lists(monkeypatch) -> None:
    kwargs, _ = _search_cli(monkeypatch, ["--tag", "Compute"])
    assert kwargs == {"queries": [], "limit": 20, "source_filter": None, "kind_filter": None, "theme_filter": None,
                      "tag_filter": ["Compute"]}
    kwargs, _ = _search_cli(monkeypatch, [])
    assert kwargs["queries"] == [] and kwargs["tag_filter"] is None


def test_cli_search_assets_error_exits_2(monkeypatch, capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        _search_cli(monkeypatch, ["--tag", "nope"], error="tag_filter 'nope' is not a tag of any enabled source.")
    assert exc.value.code == 2
    assert "Error: tag_filter 'nope'" in capsys.readouterr().err
