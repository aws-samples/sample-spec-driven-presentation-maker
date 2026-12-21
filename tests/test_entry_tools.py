# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Role entry tools: one call returns the role document plus what the role reads first."""

import json
import re
from pathlib import Path

import pytest

from sdpm import tools
from sdpm.knowledge.reference import GUIDE_RESULT_BUDGET


#: REQ-2.2 lives in one place: the declaration line of each role's workflow document, whose
#: contract is asserted in test_bundled_guides_contract.py. These tests read it from there
#: rather than keeping a copy that could drift from the documents while staying green.
def mandatory(role: str) -> list[str]:
    from test_bundled_guides_contract import WORKFLOWS_DIR, _declared

    names = _declared(WORKFLOWS_DIR / f"{role}.md")
    assert names is not None, role
    return sorted(names)


_OUTLINE = """# Deck

## Intro
- [intro] Why this matters
  - body: One paragraph of context
  - visual: A single statement
  - evidence: brief Sources 1
- [demo-1] The product, step one
  - body: First step
  - visual: Screenshot left, caption right
  - evidence: brief Sources 1
- [demo-2] The product, step two
  - body: Second step
  - visual: Same as demo-1
  - evidence: brief Sources 1
- [closing] What to do next
  - body: Call to action
  - visual: Three bullets
  - evidence: brief Sources 1
"""


@pytest.fixture
def deck(tmp_path: Path) -> Path:
    r = tools.init_deck_workspace("deck")
    deck_dir = Path(r["output_dir"])
    tools.apply_style(str(deck_dir), style="typographic", template="blank-dark")
    specs = deck_dir / "specs"
    (specs / "brief.md").write_text("# Brief\n\nAudience: engineers.\n\n## Sources\n1. pasted notes\n", encoding="utf-8")
    (specs / "outline.md").write_text(_OUTLINE, encoding="utf-8")
    slides = deck_dir / "slides"
    slides.mkdir(exist_ok=True)
    for slug in ("intro", "demo-1", "demo-2"):
        (slides / f"{slug}.json").write_text(json.dumps({"id": slug, "elements": []}), encoding="utf-8")
    return deck_dir


_SLIDE_HTML = '<section data-layout="Title Only"><h1 data-ph="title">{slug}</h1></section>\n'


@pytest.fixture
def html_deck(tmp_path: Path) -> Path:
    r = tools.init_deck_workspace("html-deck", output_format="html")
    deck_dir = Path(r["output_dir"])
    tools.apply_style(str(deck_dir), style="typographic", template="blank-dark")
    specs = deck_dir / "specs"
    (specs / "brief.md").write_text("# Brief\n\nAudience: engineers.\n\n## Sources\n1. pasted notes\n", encoding="utf-8")
    (specs / "outline.md").write_text(_OUTLINE, encoding="utf-8")
    slides = deck_dir / "slides"
    slides.mkdir(exist_ok=True)
    for slug in ("intro", "demo-1", "demo-2"):
        (slides / f"{slug}.html").write_text(_SLIDE_HTML.format(slug=slug), encoding="utf-8")
    return deck_dir


class TestStartPresentation:
    def test_returns_workflow_and_environment(self):
        r = tools.start_presentation()
        assert "# Orchestrator" in r["static"]["workflow"]
        assert "styles" not in r  # list_styles serves them
        assert r["templates"]
        assert r["output_dir"]

    def test_workflow_does_not_ask_for_what_it_already_returned(self):
        wf = tools.start_presentation()["static"]["workflow"]
        assert "list_templates()" not in wf
        assert "read_workflows" not in wf
        assert "init_presentation" not in wf

    def test_workflow_is_format_neutral_and_points_to_format_notes(self):
        wf = tools.start_presentation()["static"]["workflow"]
        assert "format_notes" in wf and 'output_format="html"' in wf
        for html_only in ("ECharts", "D3", "deck.css", "fragment", "preview/png", "slider"):
            assert html_only not in wf, html_only

    def test_the_deck_json_spec_is_handed_over_as_a_guide(self):
        from sdpm.config import REFERENCES_DIR
        from sdpm.knowledge.reference import read_docs

        r = tools.start_presentation()
        assert set(r["static"]) == {"workflow"}
        assert "deck-json-spec" in mandatory("orchestrator")
        spec = read_docs(REFERENCES_DIR / "guides", ["deck-json-spec"])[0]["content"]
        assert spec.strip() in tools.read_guides(mandatory("orchestrator"))["guides_text"]
        for field in ("template", "fonts", "defaultTextColor", "defaultBackground", "slideSize",
                      "outputFormat", "title", "language", "speakerNotes", "autoSpacing"):
            assert f"`{field}`" in spec, field

    def test_the_role_document_names_the_mandatory_guides(self):
        r = tools.start_presentation()
        for name in mandatory("orchestrator"):
            assert name in r["static"]["workflow"], name
        assert "must_read" not in r
        assert set(r["listing"]) == {"user_guides", "bundled_guides", "invalid"}
        assert r["listing"]["invalid"] == []

    def test_slide_specs_point_to_the_deck_json_spec(self):
        pptx_spec = tools.read_guides(mandatory("composer"))["guides_text"]
        html_spec = tools.read_guides(mandatory("composer-html"))["guides_text"]
        assert "deck-json-spec" in pptx_spec and "deck-json-spec" in html_spec
        assert "speakerNotes" not in pptx_spec and '`"defaultBackground"`' not in pptx_spec
        assert "speakerNotes" not in html_spec


class TestInitDeckWorkspace:
    def test_html_deck_returns_format_notes(self, tmp_path: Path):
        from sdpm.knowledge.reference import read_docs
        from sdpm.config import REFERENCES_DIR

        r = tools.init_deck_workspace("h", output_format="html")
        notes = read_docs(REFERENCES_DIR / "guides", ["html-deck"])[0]["content"]
        assert r["format_notes"] == notes
        assert "`visual`" in notes and "ECharts" in notes and "constraints" in notes

    def test_pptx_deck_returns_no_format_notes(self, tmp_path: Path):
        r = tools.init_deck_workspace("p")
        assert "format_notes" not in r
        assert set(r) == {"output_dir", "deck_json", "workspace"}


class TestStartComposing:
    def test_role_document_and_listing_without_deck(self):
        r = tools.start_composing()
        assert set(r) == {"static", "listing"}
        assert set(r["static"]) == {"workflow"}
        assert "# Composer" in r["static"]["workflow"]
        # The role document, not the payload, names what this role must read.
        assert 'read_guides(["slide-json-spec", "verify"])' in r["static"]["workflow"]
        assert "deck.json" in tools.read_guides(mandatory("composer"))["guides_text"]

    @pytest.mark.parametrize("mode", ["pptx", "html"])
    def test_static_depends_only_on_mode(self, mode: str, request: pytest.FixtureRequest):
        deck_dir = request.getfixturevalue("deck" if mode == "pptx" else "html_deck")
        with_deck = tools.start_composing(str(deck_dir), ["intro"], mode=mode)
        assert with_deck["deck"]["specs_ok"] is True
        assert tools.start_composing(mode=mode)["static"] == with_deck["static"]

    def test_the_mode_decides_the_role_document_and_the_guides(self):
        pptx = tools.start_composing()
        html = tools.start_composing(mode="html")
        assert pptx["static"] == tools.start_composing(mode="pptx")["static"]
        assert pptx["static"] != html["static"]
        assert "# Composer" in html["static"]["workflow"] and "html" in html["static"]["workflow"].lower()
        assert 'read_guides(["slide-json-spec", "verify"])' in pptx["static"]["workflow"]
        assert 'read_guides(["slide-html-spec", "verify"])' in html["static"]["workflow"]

    def test_invalid_mode_is_rejected(self, deck: Path):
        for args in ((), (str(deck), ["intro"])):
            r = tools.start_composing(*args, mode="svg")
            assert r["specs_ok"] is False and r["errors"]
            assert "static" not in r

    def test_mode_mismatch_names_the_deck_format(self, deck: Path, html_deck: Path):
        r = tools.start_composing(str(deck), ["intro"], mode="html")
        assert r["specs_ok"] is False and r["mode"] == "pptx"
        assert 'mode="pptx"' in r["errors"][0]
        assert "static" not in r and "deck" not in r
        r = tools.start_composing(str(html_deck), ["intro"])
        assert r["specs_ok"] is False and r["mode"] == "html"
        assert 'mode="html"' in r["errors"][0]

    def test_html_deck_payload(self, html_deck: Path):
        d = tools.start_composing(str(html_deck), ["demo-2", "closing"], mode="html")["deck"]
        assert d["specs_ok"] is True
        assert "template_analysis" not in d
        assert d["slides_present"] == ["demo-1", "demo-2", "intro"]
        assert set(d["existing_slides"]) == {"demo-1", "demo-2"}
        assert "<section" in d["existing_slides"]["demo-2"]["html"]
        assert d["existing_slides"]["demo-1"]["readonly"] is True
        assert "readonly" not in d["existing_slides"]["demo-2"]
        assert "Audience: engineers" in d["brief"] and "[demo-2]" in d["outline"]
        th = d["template_html"]
        assert th["slideSize"]["width"] and th["ptScale"] and th["themeColors"]
        assert th["layouts"] and all(layout["curated"] for layout in th["layouts"])
        assert any(layout["placeholders"] for layout in th["layouts"])
        assert "decorations_status" in th

    def test_html_deck_css(self, html_deck: Path):
        assert tools.start_composing(str(html_deck), ["intro"], mode="html")["deck"]["deck_css"] is None
        (html_deck / "deck.css").write_text(".card { padding: 8px; }\n", encoding="utf-8")
        d = tools.start_composing(str(html_deck), ["intro"], mode="html")["deck"]
        assert d["deck_css"] == ".card { padding: 8px; }\n"

    def test_template_html_view_matches_the_payload(self, html_deck: Path, tmp_path: Path):
        from sdpm.config import TEMPLATES_DIR
        from sdpm.engine.html.template import cache_key
        from sdpm.entry import template_html_view

        template = TEMPLATES_DIR / "blank-dark.pptx"
        cache = tmp_path / "view-cache"
        view = template_html_view(template, cache_root=cache)
        assert (cache / cache_key(template) / "template.json").is_file()
        payload = tools.start_composing(str(html_deck), ["intro"], mode="html")["deck"]["template_html"]
        assert view == payload
        assert template_html_view(tmp_path / "missing.pptx") is None

    def test_template_html_view_plain_template_needs_no_libreoffice(self, tmp_path: Path, monkeypatch):
        from sdpm.config import TEMPLATES_DIR
        from sdpm.engine.html import decorations
        from sdpm.entry import template_html_view

        monkeypatch.setattr(decorations, "soffice_path", lambda: None)
        view = template_html_view(TEMPLATES_DIR / "blank-light.pptx", cache_root=tmp_path / "c")
        assert view is not None and view["decorations_status"] is None

    def test_template_html_view_complete_mixed_cache(self, decorated_template: Path, tmp_path: Path, monkeypatch):
        """Layouts without decorations have no SVG; a cache holding every needed SVG is complete."""
        from sdpm.engine.html import decorations
        from sdpm.engine.html.template import load_template_html
        from sdpm.entry import template_html_view

        def fake_render(template_path, layouts, out_dir, *, work_dir):
            out_dir.mkdir(parents=True, exist_ok=True)
            for entry in layouts:
                (out_dir / f"{entry['file']}.svg").write_text("<svg/>", encoding="utf-8")
                if entry["baked"]:
                    (out_dir / f"{entry['file']}.ground.svg").write_text("<svg/>", encoding="utf-8")
            return {"svgs": {}, "ground_svgs": {}, "status": None}

        cache = tmp_path / "c"
        monkeypatch.setattr(decorations, "decoration_tools_status", lambda: None)
        monkeypatch.setattr(decorations, "render_decoration_svgs", fake_render)
        converted = load_template_html(decorated_template, cache_root=cache)
        assert len(converted.svg_paths) < len(converted.info["layouts"])  # Blank needs no render
        monkeypatch.undo()
        monkeypatch.setattr(decorations, "soffice_path", lambda: None)
        assert template_html_view(decorated_template, cache_root=cache)["decorations_status"] is None

    def test_supplied_template_html_is_used(self, html_deck: Path, monkeypatch: pytest.MonkeyPatch):
        from sdpm import entry

        monkeypatch.setattr(entry, "_template_html", lambda *a, **k: pytest.fail("computed locally"))
        supplied = {"slideSize": {"width": 1, "height": 1}, "layouts": []}
        d = entry.start_composing(str(html_deck), ["intro"], mode="html", template_html=supplied)["deck"]
        assert d["template_html"] is supplied

    def test_template_html_does_not_touch_pptx_payload(self, deck: Path):
        from sdpm import entry

        plain = entry.start_composing(str(deck), ["intro"])
        with_html = entry.start_composing(str(deck), ["intro"], template_html={"x": 1})
        assert with_html == plain and "template_html" not in plain["deck"]

    def test_deck_payload_for_assigned_slugs(self, deck: Path):
        r = tools.start_composing(str(deck), ["intro", "closing"])
        d = r["deck"]
        assert d["specs_ok"] is True
        assert d["deck"]["template"]
        assert "Audience: engineers" in d["brief"]
        assert "[demo-2]" in d["outline"]  # whole outline, not just assigned rows
        toc = d["art_direction_toc"]
        assert toc["path"] == "specs/art-direction.html" and "art_direction" not in d
        assert toc["lines"] == len((deck / toc["path"]).read_text(encoding="utf-8").splitlines())
        assert toc["toc"] and all(re.match(r"\d+-\d+: \S", line) for line in toc["toc"])
        assert any("Frame:" in line for line in toc["toc"])
        assert d["template_analysis"] and d["template_analysis"]["layouts"]
        for layout in d["template_analysis"]["layouts"]:  # positions come with it, no further call
            assert layout["placeholders"], layout["name"]
            assert all({"idx", "x", "y", "width", "height"} <= ph.keys() for ph in layout["placeholders"])
        assert d["assigned_slugs"] == ["intro", "closing"]
        assert d["slides_present"] == ["demo-1", "demo-2", "intro"]
        # only assigned slides' JSON, and only those that exist
        assert set(d["existing_slides"]) == {"intro"}
        assert "readonly" not in d["existing_slides"]["intro"]

    def test_override_group_head_is_included_readonly(self, deck: Path):
        r = tools.start_composing(str(deck), ["demo-2"])
        existing = r["deck"]["existing_slides"]
        assert set(existing) == {"demo-1", "demo-2"}
        assert existing["demo-1"]["readonly"] is True
        assert "readonly" not in existing["demo-2"]

    def test_head_not_marked_readonly_when_assigned(self, deck: Path):
        existing = tools.start_composing(str(deck), ["demo-1", "demo-2"])["deck"]["existing_slides"]
        assert set(existing) == {"demo-1", "demo-2"}
        assert all("readonly" not in e for e in existing.values())

    def test_layout_pass_gets_every_existing_slide(self, deck: Path):
        slugs = ["intro", "demo-1", "demo-2", "closing"]
        existing = tools.start_composing(str(deck), slugs)["deck"]["existing_slides"]
        assert set(existing) == {"intro", "demo-1", "demo-2"}

    def test_broken_specs_return_errors_and_no_workflow(self, deck: Path):
        (deck / "specs" / "outline.md").unlink()
        r = tools.start_composing(str(deck), ["intro"])
        assert r["specs_ok"] is False
        assert r["errors"]
        assert "static" not in r and "deck" not in r

    def test_unknown_assigned_slug_is_rejected(self, deck: Path):
        r = tools.start_composing(str(deck), ["nope"])
        assert r["specs_ok"] is False


class TestStartStyle:
    def test_default_base(self):
        r = tools.start_style()
        assert "# Style" in r["static"]["workflow"]
        assert r["styles"]
        assert r["base"]["name"] == "typographic"
        assert "<title>" in r["base"]["html"]

    def test_named_base(self):
        assert tools.start_style("report")["base"]["name"] == "report"

    def test_unknown_base_raises(self):
        with pytest.raises(FileNotFoundError):
            tools.start_style("no-such-style")


class TestTranslationIsAnEdit:
    def test_there_is_no_translate_entry(self):
        # #829: translating is an edit the orchestrator makes, through the `translate` guide.
        assert not hasattr(tools, "start_translation")
        from sdpm import entry

        assert not hasattr(entry, "start_translation")

    def test_the_orchestrator_is_sent_to_the_translate_guide(self):
        workflow = tools.start_presentation()["static"]["workflow"]
        assert 'read_guides(["translate"])' in workflow
        assert "start_translation" not in workflow


class TestHtmlDeckGuards:
    def test_generate_pptx_builds_nothing(self, html_deck: Path):
        r = tools.generate_pptx(str(html_deck))
        assert r["output_format"] == "html" and "output.html" in r["message"]
        assert not (html_deck / "output.pptx").exists()

    def test_code_to_slide_is_refused(self, html_deck: Path):
        r = tools.code_to_slide(str(html_deck), "print(1)", "snippet")
        assert "<pre><code>" in r["error"]
        assert not (html_deck / "includes").exists()

    def test_diff_refuses_html_decks(self, html_deck: Path):
        from sdpm.api import diff_report

        with pytest.raises(ValueError, match="PPTX decks only"):
            diff_report(html_deck, html_deck)

    def test_generate_pptx_refuses_an_invalid_output_format(self, deck: Path):
        deck_json = json.loads((deck / "deck.json").read_text(encoding="utf-8"))
        deck_json["outputFormat"] = "htlm"
        (deck / "deck.json").write_text(json.dumps(deck_json), encoding="utf-8")
        with pytest.raises(ValueError, match="outputFormat"):
            tools.generate_pptx(str(deck))
        assert not (deck / "output.pptx").exists()

    @pytest.mark.parametrize("payload", [[], "deck", 3])
    def test_non_object_deck_json_is_not_html(self, deck: Path, payload):
        (deck / "deck.json").write_text(json.dumps(payload), encoding="utf-8")
        assert tools._is_html_deck(str(deck)) is False


def test_local_server_binds_entry_tools_and_not_workflow_readers():
    src = (Path(__file__).resolve().parents[1] / "servers" / "local" / "server.py").read_text(encoding="utf-8")
    for name in ("start_presentation", "start_composing", "start_style"):
        assert f"mcp.tool()(tools.{name})" in src
    assert "start_translation" not in src
    # The contract function, wrapped only to add the local `sdpm open` hint to its result.
    assert "mcp.tool()(_with_open_hint(tools.init_deck_workspace))" in src
    assert "read_workflows" not in src
    assert "init_presentation" not in src


def test_instructions_can_be_disabled(monkeypatch):
    from sdpm.tools import instructions as mod

    monkeypatch.delenv("SDPM_DISABLE_INSTRUCTIONS", raising=False)
    assert mod.instructions() and "start_presentation" in mod.instructions()
    monkeypatch.setenv("SDPM_DISABLE_INSTRUCTIONS", "1")
    assert mod.instructions() is None


class TestOverrideGroups:
    def test_numeric_order_not_lexicographic(self, deck: Path):
        slides = deck / "slides"
        for slug in ("demo-10", "demo-3"):
            (slides / f"{slug}.json").write_text(json.dumps({"id": slug, "elements": []}), encoding="utf-8")
        # outline must list them for check_specs; append rows
        outline = deck / "specs" / "outline.md"
        outline.write_text(outline.read_text() + "".join(
            f"- [{s}] X\n  - body: b\n  - visual: v\n  - evidence: e\n" for s in ("demo-3", "demo-10")
        ), encoding="utf-8")
        existing = tools.start_composing(str(deck), ["demo-10"])["deck"]["existing_slides"]
        assert set(existing) == {"demo-1", "demo-10"}  # head is demo-1, not demo-10
        assert existing["demo-1"]["readonly"] is True

    def test_unsuffixed_slug_is_not_a_group_head(self, deck: Path):
        slides = deck / "slides"
        (slides / "demo.json").write_text(json.dumps({"id": "demo", "elements": []}), encoding="utf-8")
        outline = deck / "specs" / "outline.md"
        outline.write_text(outline.read_text() + "- [demo] X\n  - body: b\n  - visual: v\n  - evidence: e\n", encoding="utf-8")
        existing = tools.start_composing(str(deck), ["demo-2"])["deck"]["existing_slides"]
        assert set(existing) == {"demo-1", "demo-2"}


def test_grid_accepts_int_and_list_tracks():
    """A composer passed rows=1 (int) and the tool crashed; ints and token lists must work."""
    import json

    a = tools.grid("t", json.dumps({"area": {"x": 120, "y": 372, "w": 1680, "h": 185}, "columns": "90px 1fr 330px", "rows": 1, "gap": 30}))
    b = tools.grid("t", json.dumps({"area": {"x": 120, "y": 372, "w": 1680, "h": 185}, "columns": ["90px", "1fr", "330px"], "rows": "1", "gap": "30"}))
    assert "error" not in a and a == b
    assert a["r0c1"]["x"] == 240 and a["r0c1"]["w"] == 1200 and a["r0c2"]["x"] == 1470


def _hiding(monkeypatch, styles=(), templates=()):
    from sdpm import config

    hidden = {"styles": list(styles), "templates": list(templates)}
    monkeypatch.setattr(config, "get_state", lambda: {"hidden_builtins": hidden, "template_metadata": {}})


def test_start_style_lists_every_style_but_the_hidden(monkeypatch):
    _hiding(monkeypatch, styles=["report"])
    names = {s["name"] for s in tools.start_style()["styles"]}
    assert {"typographic", "briefing"} <= names
    assert "report" not in names


def test_orchestrator_picks_the_style_through_list_styles():
    wf = tools.start_presentation()["static"]["workflow"]
    assert "`list_styles()`" in wf and "include_all" not in wf and "pinned" not in wf


def test_list_styles_with_nothing_hidden_describes_every_style(monkeypatch):
    """What the orchestrator chooses from when the user has hidden and made nothing."""
    monkeypatch.delenv("SDPM_STYLES_DIR", raising=False)
    _hiding(monkeypatch)
    listing = tools.list_styles()
    assert set(listing) == {"styles"}
    names = {s["name"] for s in listing["styles"]}
    assert names == {p.stem for p in _STYLES_DIR.glob("*.html")}
    assert all(s["description"] for s in listing["styles"])


def test_list_styles_leaves_out_hidden_builtins_entirely(monkeypatch):
    monkeypatch.delenv("SDPM_STYLES_DIR", raising=False)
    _hiding(monkeypatch, styles=["report"])
    listing = tools.list_styles()
    assert "report" not in {s["name"] for s in listing["styles"]}
    assert "report" not in json.dumps(listing)


def test_hidden_templates_are_left_out_of_list_templates_and_start_presentation(monkeypatch):
    _hiding(monkeypatch, templates=["blank-dark"])
    assert "blank-dark" not in {t["name"] for t in tools.list_templates()["templates"]}
    assert "blank-dark" not in {t["name"] for t in tools.start_presentation()["templates"]}
    assert "blank-light" in {t["name"] for t in tools.list_templates()["templates"]}


_ORG_POLICY = ("format: 1\nhide:\n  styles: [racing]\n  templates: [blank-dark]\n"
               "defaultStyle: acme-standard\ndefaultTemplate: acme-16x9\n")


@pytest.fixture
def org_pack(tmp_path: Path, monkeypatch) -> None:
    """An organisation pack installed on this machine, checked against the real bundled names.

    Its policy hides the built-in style racing and template blank-dark and names acme-standard
    and acme-16x9 the defaults; its blank-light template replaces the built-in one.
    """
    from sdpm.knowledge.orgpack import local
    from test_orgpack_build import _zip
    from test_orgpack_check import _TEMPLATES, _pack

    monkeypatch.setattr(local, "_cache", None)
    monkeypatch.setattr(local, "_warned", None)
    src = _pack(tmp_path / "org-src", {
        "policy.yaml": _ORG_POLICY, "templates/blank-light.pptx": (_TEMPLATES / "blank-light.pptx").read_bytes(),
    })
    local.install(_zip(src, tmp_path / "org.zip"))


def _names_and_kinds(rows: list[dict]) -> dict[str, str]:
    return {r["name"]: r["kind"] for r in rows}


class TestOrganisationPack:
    def test_styles_list_the_pack_with_its_default_first(self, org_pack, monkeypatch):
        monkeypatch.delenv("SDPM_STYLES_DIR", raising=False)
        _hiding(monkeypatch)
        for styles in (tools.list_styles()["styles"], tools.start_style()["styles"]):
            assert styles[0] == {"name": "acme-standard", "description": "Acme standard", "kind": "org",
                                 "default": True}
            names = _names_and_kinds(styles)
            assert "racing" not in names and names["typographic"] == "builtin"
            assert not any("shadows" in s for s in styles)

    def test_templates_list_the_pack_with_its_default_first(self, org_pack, monkeypatch):
        monkeypatch.delenv("SDPM_TEMPLATES_DIR", raising=False)
        _hiding(monkeypatch)
        for templates in (tools.list_templates()["templates"], tools.start_presentation()["templates"]):
            first = templates[0]
            assert (first["name"], first["kind"], first["default"]) == ("acme-16x9", "org", True)
            assert first["description"] == "The Acme 16:9 deck."
            names = _names_and_kinds(templates)
            assert "blank-dark" not in names and names["blank-light"] == "org"
            assert not any("shadows" in t for t in templates)
            assert sum(1 for t in templates if t.get("default")) == 1

    def test_list_styles_uses_a_pack_another_process_installed(self, org_pack, tmp_path, monkeypatch):
        """No invalidate call: the next list_styles after the recheck window reads the new pack."""
        import subprocess
        import sys

        from sdpm.knowledge.orgpack import local
        from test_orgpack_build import _zip
        from test_orgpack_check import _pack, _page

        monkeypatch.setattr(local, "RECHECK_SECONDS", 0)

        def description() -> str:
            return next(s["description"] for s in tools.list_styles()["styles"] if s["name"] == "acme-standard")

        assert description() == "Acme standard"
        src = _pack(tmp_path / "v2-src", {
            "pack.yaml": 'format: 1\nname: Acme\nversion: "2026.12.2"\n', "policy.yaml": _ORG_POLICY,
            "styles/acme-standard.html": _page().replace("<title>t</title>", "<title>Acme v2</title>"),
        })
        done = subprocess.run([sys.executable, "-m", "sdpm.knowledge.orgpack", "install", str(_zip(src, tmp_path / "v2.zip"))],
                              capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
        assert description() == "Acme v2"

    def test_a_user_hidden_organisation_item_is_left_out(self, org_pack, monkeypatch):
        _hiding(monkeypatch, styles=["acme-standard"], templates=["acme-16x9"])
        assert "acme-standard" not in _names_and_kinds(tools.list_styles()["styles"])
        assert "acme-16x9" not in _names_and_kinds(tools.list_templates()["templates"])

    def test_a_deck_uses_the_pack_and_one_naming_a_hidden_built_in_still_builds(self, org_pack, deck: Path):
        assert json.loads((deck / "deck.json").read_text(encoding="utf-8"))["template"] == "blank-dark"
        for slug in ("intro", "demo-1", "demo-2"):
            (deck / "slides" / f"{slug}.json").write_text(
                json.dumps({"id": slug, "layout": "Blank", "elements": []}), encoding="utf-8")
        tools.generate_pptx(str(deck))
        assert (deck / "output.pptx").exists()

        new = Path(tools.init_deck_workspace("org-deck")["output_dir"])
        tools.apply_style(str(new), style="acme-standard", template="acme-16x9")
        assert json.loads((new / "deck.json").read_text(encoding="utf-8"))["template"] == "acme-16x9"
        (new / "slides").mkdir(exist_ok=True)
        (new / "slides" / "intro.json").write_text(
            json.dumps({"id": "intro", "layout": "Blank", "elements": []}), encoding="utf-8")
        tools.generate_pptx(str(new))
        assert (new / "output.pptx").exists()


@pytest.fixture
def refused_org_dir(tmp_path: Path, monkeypatch) -> Path:
    """An org_dir pack whose racing style and blank-light template (built-in names) and rogue
    style fail the checks, so folder mode leaves them out."""
    from sdpm import config
    from sdpm.knowledge.orgpack import local
    from test_orgpack_check import _modified, _pack, _page

    monkeypatch.setattr(local, "_cache", None)
    monkeypatch.setattr(local, "_warned", None)
    monkeypatch.delenv("SDPM_STYLES_DIR", raising=False)
    monkeypatch.delenv("SDPM_TEMPLATES_DIR", raising=False)
    refused = _page("<script>alert(1)</script>")
    root = _pack(tmp_path / "org-folder", {
        "styles/racing.html": refused, "styles/rogue.html": refused,
        "templates/blank-light.pptx": _modified(tmp_path, add={"ppt/vbaProject.bin": b"\0" * 16}).read_bytes(),
    })
    home = config.get_user_config_dir()
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.json").write_text(json.dumps({"org_dir": str(root)}), encoding="utf-8")
    config.invalidate_cache()
    state = local.local_state()
    assert state.mode == "folder" and set(state.layer.styles) == {"acme-standard"}
    assert set(state.layer.templates) == {"acme-16x9"}
    yield root
    config.invalidate_cache()


class TestRefusedOrgDirItems:
    """A style or template the org_dir checks left out is neither listed nor used by name."""

    def test_a_refused_style_is_not_used_by_name(self, refused_org_dir, tmp_path):
        from sdpm.api import _find_style_in_dirs, get_styles_dirs
        from sdpm.knowledge.reference import BUNDLED_STYLES_DIR

        rows = {s["name"]: s["kind"] for s in tools.list_styles()["styles"]}
        assert (rows["racing"], rows["acme-standard"]) == ("builtin", "org") and "rogue" not in rows
        assert _find_style_in_dirs("racing", get_styles_dirs()) == BUNDLED_STYLES_DIR / "racing.html"
        assert _find_style_in_dirs("rogue", get_styles_dirs()) is None
        assert _find_style_in_dirs("acme-standard", get_styles_dirs()) == refused_org_dir / "styles" / "acme-standard.html"

        new = Path(tools.init_deck_workspace("refused")["output_dir"])
        tools.apply_style(str(new), style="racing")
        assert (new / "specs" / "art-direction.html").read_bytes() == (BUNDLED_STYLES_DIR / "racing.html").read_bytes()
        error = tools.apply_style(str(new), style="rogue")["error"]
        assert error.startswith("Style not found: rogue.") and "'rogue'" not in error
        with pytest.raises(FileNotFoundError):
            tools.start_style(base="rogue")

    def test_a_refused_template_is_not_used_by_name(self, refused_org_dir):
        from sdpm.api import _find_template_in_dirs, get_templates_dirs
        from sdpm.config import TEMPLATES_DIR

        rows = {t["name"]: t["kind"] for t in tools.list_templates()["templates"]}
        assert (rows["blank-light"], rows["acme-16x9"]) == ("builtin", "org")
        assert _find_template_in_dirs("blank-light", get_templates_dirs()) == TEMPLATES_DIR / "blank-light.pptx"
        assert tools.analyze_template("blank-light")["layouts"]


def test_apply_style_returns_a_line_numbered_toc(tmp_path: Path):
    """The orchestrator reads the style right after apply_style; the TOC lets one run_python
    slice the lines it needs. Structural only: .slide blocks, not the Part convention."""
    from sdpm.api import style_toc

    deck_dir = tools.init_deck_workspace("deck")["output_dir"]
    toc = tools.apply_style(deck_dir, style="newspaper", template="blank-light")["style_toc"]
    slides = [e for e in toc if e["kind"] == "slide"]
    assert toc[0]["kind"] == "style" and len(slides) == 1
    assert all(e["line"] > 0 and "slide" in e["classes"].split() for e in slides)
    assert any("Rules" in (e["comment"] or "") or "Rules" in e["text"] for e in slides)
    # line numbers point at the slide openings
    lines = (Path(deck_dir) / "specs" / "art-direction.html").read_text(encoding="utf-8").splitlines()
    assert all("slide" in lines[e["line"] - 1] for e in slides)
    # a nested element whose class merely contains "slide-" is not a slide
    assert not any("slide-title" in e["classes"] for e in slides)
    # the ranges tile the file from the <style> block on, and each slide's range holds the
    # comments that describe it (the ones above its opening and the ones inside it)
    assert all(a["end"] + 1 == b["start"] for a, b in zip(toc, toc[1:]))
    assert toc[-1]["end"] == len(lines)
    assert all(e["start"] <= e["line"] <= e["end"] for e in toc)
    for number, line in enumerate(lines, 1):
        m = re.match(r"\s*<!--\s*((?:Frame|Component|Pattern):.{0,20})", line)
        if m:
            (block,) = [e for e in toc if e["start"] <= number <= e["end"]]
            assert m.group(1) in (block.get("comment") or ""), (number, m.group(1))
    # every bundled style maps; a file without .slide blocks maps to nothing
    styles_dir = Path(__file__).resolve().parents[1] / "sdpm" / "references" / "examples" / "styles"
    for path in styles_dir.glob("*.html"):
        assert len([e for e in style_toc(path.read_text(encoding="utf-8")) if e["kind"] == "slide"]) == 1, path.name
    assert style_toc("<html><body><p>plain</p></body></html>") == []


def test_an_old_format_style_still_applies_and_maps(tmp_path: Path, monkeypatch):
    """A user style written before the minimal format still goes through apply_style and
    style_toc. The fixture is typographic.html as bundled at 087ec6f1: 27 slides,
    `Component:` / `Pattern:` comments inside slides, `Part:` markers. This pins today's
    behaviour; nothing in the code exists for the old format."""
    fixture = Path(__file__).parent / "fixtures" / "old-format-style" / "typographic.html"
    old = fixture.read_text(encoding="utf-8")
    styles = tmp_path / "styles"
    styles.mkdir()
    (styles / "old-typographic.html").write_text(old, encoding="utf-8")
    monkeypatch.setenv("SDPM_STYLES_DIR", str(styles))

    deck_dir = tools.init_deck_workspace("deck")["output_dir"]
    result = tools.apply_style(deck_dir, style="old-typographic", template="blank-light")
    assert result["status"] == "ok"
    assert (Path(deck_dir) / "specs" / "art-direction.html").read_text(encoding="utf-8") == old
    text_color = re.search(r"--color-text:\s*(#[0-9A-Fa-f]{6})", old).group(1)
    assert result["files"]["deck.json"]["content"]["defaultTextColor"] == text_color
    assert result["sources"]["defaultTextColor"] == "style --color-text"

    toc = result["style_toc"]
    lines = old.splitlines()
    slides = [e for e in toc if e["kind"] == "slide"]
    assert len(slides) == len(re.findall(r'<div class="slide[\s"]', old)) == 27
    assert all(a["end"] + 1 == b["start"] for a, b in zip(toc, toc[1:]))
    assert toc[-1]["end"] == len(lines)
    # every Part / Frame / Component / Pattern comment lands in the block it sits in
    markers = 0
    for number, line in enumerate(lines, 1):
        m = re.match(r"\s*<!--\s*((?:Part|Frame|Component|Pattern):(?:(?!-->).){0,20})", line)
        if m:
            markers += 1
            (block,) = [e for e in toc if e["start"] <= number <= e["end"]]
            assert m.group(1) in (block.get("comment") or ""), (number, m.group(1))
    assert markers > 30


# ---------------------------------------------------------------------------
# Size budget: the start_composing result reaches the composer inline
# ---------------------------------------------------------------------------

_RESULT_BUDGET = GUIDE_RESULT_BUDGET

_BUDGET_OUTLINE = """# Deck

## Why
- [intro] Why this matters now
  - body: One paragraph of context on the change the audience faces
  - visual: A single statement with one supporting figure
  - evidence: brief Sources 1
- [problem] Three things slow teams down today
  - body: Three pain points, each with its cost
  - visual: Three cards with an icon each
  - evidence: brief Sources 1
- [closing] What to do next
  - body: Call to action with owners and dates
  - visual: A three-step flow
  - evidence: brief Sources 1
"""
_BUDGET_SLUGS = ["intro", "problem", "closing"]
_STYLES_DIR = Path(__file__).resolve().parents[1] / "sdpm" / "references" / "examples" / "styles"


def _layout_pass_slide(slug: str, mode: str) -> str:
    """What a recurring elements pass leaves for the content pass: the recurring elements (and, in an older deck, named regions)."""
    if mode == "html":
        return (
            f'<section data-layout="Title Only">\n  <h1 data-ph="title">The claim of the {slug} slide</h1>\n'
            '  <div class="section-label" style="position:absolute;left:120px;top:96px;width:800px;height:40px">Section</div>\n'
            '  <div data-region="body" style="left:120px;top:300px;width:1680px;height:520px"></div>\n'
            '  <div data-region="takeaway" style="left:120px;top:860px;width:1680px;height:110px"></div>\n'
            '  <aside class="notes"></aside>\n</section>\n'
        )
    return json.dumps({
        "layout": "Title Only",
        "placeholders": {"0": f"The claim of the {slug} slide"},
        "notes": "",
        "elements": [
            {"_comment": "region: body", "x": 120, "y": 300, "w": 1680, "h": 520},
            {"_comment": "region: takeaway", "x": 120, "y": 860, "w": 1680, "h": 110},
            {"type": "textbox", "x": 120, "y": 96, "width": 800, "height": 40, "text": "Section",
             "fontSize": 14, "fontColor": "#111111", "marginTop": 0},
            {"type": "line", "x1": 120, "y1": 260, "x2": 1800, "y2": 260, "color": "#111111", "lineWidth": 2},
        ],
    }, ensure_ascii=False, indent=2)


@pytest.mark.parametrize("mode", ["pptx", "html"])
def test_start_composing_fits_the_tool_result_budget(mode: str, tmp_path: Path):
    """Recurring elements pass and content pass of a 3-slide deck, for every built-in style."""
    deck_dir = Path(tools.init_deck_workspace("deck", output_format=mode)["output_dir"])
    specs = deck_dir / "specs"
    slides = deck_dir / "slides"
    sizes: dict[str, int] = {}
    for style in sorted(p.stem for p in _STYLES_DIR.glob("*.html")):
        tools.apply_style(str(deck_dir), style=style, template="blank-dark")
        (specs / "brief.md").write_text("# Brief\n\nAudience: engineers.\n\n## Sources\n1. pasted notes\n", encoding="utf-8")
        (specs / "outline.md").write_text(_BUDGET_OUTLINE, encoding="utf-8")
        for path in slides.glob("*"):
            path.unlink()
        for pass_name in ("layout", "content"):
            if pass_name == "content":
                for slug in _BUDGET_SLUGS:
                    suffix = "html" if mode == "html" else "json"
                    (slides / f"{slug}.{suffix}").write_text(_layout_pass_slide(slug, mode), encoding="utf-8")
            result = tools.start_composing(str(deck_dir), _BUDGET_SLUGS, mode=mode)
            assert result["deck"]["specs_ok"] is True
            assert len(result["deck"]["existing_slides"]) == (3 if pass_name == "content" else 0)
            sizes[f"{style}/{pass_name}"] = len(json.dumps(result, ensure_ascii=False))
    over = {key: size for key, size in sizes.items() if size > _RESULT_BUDGET}
    assert not over, over


def test_every_slide_format_guide_fits_the_tool_result_budget():
    """The parts of the format a composer reads on demand come back inline too."""
    names = ["slide-json-spec", "slide-json-elements", "slide-json-media", "slide-json-effects",
             "visual-forms", "slide-html-spec", "slide-html-scripts", "slide-json-chart"]
    for name in names:
        result = tools.read_guides([name])
        assert result["guides_text"], name
        assert len(json.dumps(result, ensure_ascii=False)) <= _RESULT_BUDGET, name
    spec = tools.read_guides(mandatory("composer"))["guides_text"]
    assert all(name in spec for name in names[1:5])


def test_start_presentation_fits_the_tool_result_budget():
    """The orchestrator's entry comes back inline too; the styles are list_styles' part."""
    assert len(json.dumps(tools.start_presentation(), ensure_ascii=False)) <= _RESULT_BUDGET


# ---------------------------------------------------------------------------
# The outline opens with why that structure was chosen (REQ-8)
# ---------------------------------------------------------------------------

_RATIONALE = """# Deck

Conclusion-first: the audience approves budgets and has the context already, so the
recommendation leads and the evidence follows. A narrative arc was the alternative; it
would have spent three slides before the ask.

## Intro
- [intro] Why this matters
  - body: One paragraph of context
  - visual: A single statement
  - evidence: brief Sources 1
"""


class TestOutlineRationale:
    def test_the_orchestrator_is_told_to_open_the_outline_with_it(self):
        from sdpm.config import REFERENCES_DIR

        text = (REFERENCES_DIR / "workflows" / "orchestrator.md").read_text(encoding="utf-8")
        assert "Open the file with why this structure" in text
        assert "before the first `- [slug]` line" in text
        assert "storytelling-vocabulary" in text

    def test_it_is_told_to_put_it_above_the_first_chapter_as_prose(self):
        """A `##` here is a chapter with no slides, and it renumbers every chapter after it.

        The Web UI groups outline entries by section and numbers each group that has one
        (the deck surface's outline, ``web-ui/src/deck-surface/outline/chapters.ts``), so the
        rationale under a heading of its own draws an empty chapter 01. Prose above the first
        chapter renders as a paragraph.
        """
        from sdpm.config import REFERENCES_DIR

        text = (REFERENCES_DIR / "workflows" / "orchestrator.md").read_text(encoding="utf-8")
        assert "between the deck title and the first `##` heading" in text
        assert "Never under a `##` heading of its own" in text

    def test_it_is_told_to_leave_out_what_editing_the_outline_invalidates(self):
        """The slide count and a chapter summary go stale the moment the user reorders."""
        from sdpm.config import REFERENCES_DIR

        text = (REFERENCES_DIR / "workflows" / "orchestrator.md").read_text(encoding="utf-8")
        assert "Leave out the slide count, the running time and any summary of the chapters" in text

    def test_it_is_told_not_to_write_it_as_a_sub_item(self):
        from sdpm.config import REFERENCES_DIR

        text = (REFERENCES_DIR / "workflows" / "orchestrator.md").read_text(encoding="utf-8")
        # _SUB_ITEM_RE would read an indented `- key: value` line as a slide's sub-item.
        assert "never as an indented `- key: value` line" in text

    def test_such_an_outline_still_passes_check_specs(self, deck: Path):
        (deck / "specs" / "outline.md").write_text(_RATIONALE, encoding="utf-8")
        result = tools.check_specs(str(deck), ["intro"])
        assert result["ok"] is True, result

    def test_the_slug_list_is_unchanged_by_the_prose(self, deck: Path):
        before = tools.check_specs(str(deck))["slugs"]
        (deck / "specs" / "outline.md").write_text(_RATIONALE, encoding="utf-8")
        after = tools.check_specs(str(deck))["slugs"]
        assert after == ["intro"]
        assert before[0] == "intro"

    def test_a_composer_reads_the_outline_whole(self, deck: Path):
        (deck / "specs" / "outline.md").write_text(_RATIONALE, encoding="utf-8")
        payload = tools.start_composing(str(deck), ["intro"])
        assert payload["deck"]["specs_ok"] is True
        # The rationale is prose above the first chapter, so nothing marks it off as a
        # section: a composer gets it only because the whole file is handed over.
        assert "A narrative arc was the alternative" in payload["deck"]["outline"]


def _listed(payload: dict) -> set[str]:
    """Every guide name the caller of a ``start_*`` can see."""
    listing = payload["listing"]
    return {e["name"] for block in ("user_guides", "bundled_guides") for e in listing[block]}


class TestNothingIsCreatedBeforeTheGuideIsRead:
    """`format_notes` resolves a guide, and a failure there must not leave a deck behind.

    It used to be called after the deck record, `deck.json` and the spec files were written,
    so a failure left a complete empty deck on disk and a retry duplicated it. Measured then
    with a user `html-deck` whose body ends in a byte that is not UTF-8:
    `decks/<stamp>-left-behind/` stayed and the error was still reported. The remote surface
    was reordered first; the local tool and the CLI were not, which is what this holds.

    That particular cause no longer reaches here — a file the reader cannot decode now lands
    in the collection's `invalid` list, and the bundled guide of that name wins, which
    `test_guides_collection.py` holds. What remains fallible is the resolution itself: with no
    fallback to the bundled file, a collection missing the name raises. So the failure is
    injected rather than staged, which is also what keeps this test about the ordering instead
    of about one way of breaking a guide.
    """

    @pytest.fixture
    def out_dir(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        # SDPM_DECK_ROOT, not SDPM_OUTPUT_DIR: `_get_output_base_dir` reads the first of the
        # two, and conftest's autouse `_isolated_deck_root` has already set it. An earlier
        # version of this fixture set only SDPM_OUTPUT_DIR, so decks went to conftest's root
        # and every assertion about this directory looked at an empty one.
        out = tmp_path / "out"
        out.mkdir()
        monkeypatch.setenv("SDPM_DECK_ROOT", str(out))
        return out

    def test_the_tool_leaves_no_deck_behind(self, out_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        def raising(_format: str, collection=None) -> str:
            raise KeyError("html-deck")

        monkeypatch.setattr("sdpm.entry.format_notes", raising)
        with pytest.raises(KeyError):
            tools.init_deck_workspace("left-behind", output_format="html")
        # `init` writes straight into the deck root — SDPM_DECK_ROOT here, which is what the
        # fixture sets — as `<stamp>-<name>/`. An earlier version of this test looked for a
        # `decks/` subdirectory, which is the remote surface's S3 layout and never exists
        # here, so the condition was `… if False else True` and the test passed with the
        # ordering reverted. Assert the directory is still empty.
        assert list(out_dir.iterdir()) == []

    def test_a_format_with_no_notes_never_resolves_a_guide(self, out_dir: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
        # PPTX has no notes, so the collection is never built: a resolution that would raise
        # must not be reached at all, and the deck is created normally.
        def raising(_format: str, collection=None) -> str:
            raise KeyError("html-deck")

        monkeypatch.setattr("sdpm.entry.format_notes", lambda f, collection=None: raising(f) if f == "html" else None)
        result = tools.init_deck_workspace("pptx-is-fine")
        assert "format_notes" not in result
        assert (Path(result["output_dir"]) / "deck.json").is_file()

    def test_the_cli_leaves_no_deck_behind_and_exits_1(self, tmp_path: Path,
                                                       monkeypatch: pytest.MonkeyPatch,
                                                       capsys: pytest.CaptureFixture) -> None:
        """The CLI is the second call site, and it had the same order.

        `cmd_init` resolves the notes itself rather than going through the tool, so the tool's
        fix did not reach it. It reports to stderr and exits 1 instead of raising, because a
        traceback out of a CLI is not a diagnosis.
        """
        import argparse
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "pptx_builder_under_test", Path(__file__).resolve().parents[1] / "sdpm" / "scripts" / "pptx_builder.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)

        def raising(_format: str, collection=None) -> str:
            raise KeyError("html-deck")

        monkeypatch.setattr("sdpm.entry.format_notes", raising)
        deck = tmp_path / "d"
        with pytest.raises(SystemExit) as exit_info:
            cli.cmd_init(argparse.Namespace(name="left-behind", output=str(deck), output_format="html"))
        assert exit_info.value.code == 1
        assert not deck.exists()
        assert "format notes" in capsys.readouterr().err

    def test_an_undecodable_user_guide_of_that_name_no_longer_reaches_it(
            self, out_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """What item 1 of the maintainer's review changed, stated as behaviour.

        Before: this raised `UnicodeDecodeError` out of `init_deck_workspace`. Now the bad
        file is reported invalid, the bundled `html-deck` wins, and the deck is created with
        the bundled notes.
        """
        guides = tmp_path / "guides"
        guides.mkdir()
        (guides / "html-deck.md").write_bytes(
            b"---\ndescription: Mine.\ntags: [orchestrator]\n---\n\nbody \xff\n")
        monkeypatch.setenv("SDPM_GUIDES_DIR", str(guides))

        result = tools.init_deck_workspace("decodes-fine", output_format="html")
        assert "HTML deck" in result["format_notes"]
        assert (Path(result["output_dir"]) / "deck.json").is_file()


class TestThePreloadReadsNoGuideBody:
    """`preload_references()` warmed `html-deck` through the generic document reader.

    That reader skips the frontmatter contract, the size cap, the source label, the reservation
    and the user's own guides, so the warmed body was one no guide surface would return — and
    once `format_notes` stopped falling back to the bundled file, nothing read it. Third such
    bypass found in three review rounds, so this asserts the shape rather than the instance.
    """

    def test_it_warms_entries_and_never_a_body(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from sdpm import entry

        seen: list[tuple[str, str]] = []
        original = entry._read_reference

        def record(directory, name):
            seen.append((directory.name, name))
            return original(directory, name)

        monkeypatch.setattr(entry, "_read_reference", record)
        monkeypatch.setattr(entry, "_reference_cache", None)
        monkeypatch.setattr(entry, "_guide_cache", None)
        entry.preload_references()
        assert seen, "the preload reads at least the workflow documents"
        assert [name for directory, name in seen if directory == "guides"] == []
        assert {name for directory, name in seen if directory == "workflows"} == {
            "orchestrator", "composer", "composer-html", "style"}

    def test_the_module_keeps_no_guides_directory(self) -> None:
        # A path here is what invites a second reader beside the collection.
        from sdpm import entry

        assert not hasattr(entry, "_GUIDES_DIR")


class TestEachEntryPointAsksForItsOwnRole:
    """The role key at the call site, checked at the call site.

    `test_bundled_guides_contract.py` asserts that the tag map, the selector and the mandatory
    declarations agree. None of it reaches the four `guide_payload(collection, _ROLE_TAGS[...])`
    expressions in `sdpm/sdpm/entry.py`, so a stale or copied key there hands a role somebody
    else's listing with every other test green. Demonstrated: making the translate entry (since
    removed) pass `_ROLE_TAGS["style"]` left the whole Python suite passing.
    """

    #: Each single-role entry function and the key it must use. Asserted against the source
    #: because the literal at the call site is the thing that goes wrong.
    EXPECTED = {
        "start_presentation": '_ROLE_TAGS["orchestrator"]',
        "start_style": '_ROLE_TAGS["style"]',
    }

    @staticmethod
    def _entry_source(name: str) -> str:
        from sdpm import entry

        source = Path(entry.__file__).read_text(encoding="utf-8")
        return source.split(f"def {name}(")[1].split("\ndef ")[0]

    @pytest.mark.parametrize("func,key", sorted(EXPECTED.items()))
    def test_the_call_site_names_its_own_role(self, func: str, key: str) -> None:
        used = re.findall(r"_ROLE_TAGS\[[^\]]+\]", self._entry_source(func))
        assert used == [key], f"{func} passes {used}, expected [{key}]"

    def test_the_composer_entry_keys_off_the_mode(self) -> None:
        # Both composer modes share one function, so its key is built from the argument.
        used = re.findall(r"_ROLE_TAGS\[[^\]]+\]", self._entry_source("start_composing"))
        assert set(used) == {'_ROLE_TAGS[f"composer-{mode}"]'}, used

    def test_the_orchestrator_is_handed_what_its_document_declares(self) -> None:
        assert set(mandatory("orchestrator")) <= _listed(tools.start_presentation())

    def test_the_pptx_composer_is_handed_its_own_format_and_not_the_other(self, deck: Path) -> None:
        listed = _listed(tools.start_composing(str(deck), ["intro"]))
        assert set(mandatory("composer")) <= listed
        assert "slide-html-spec" not in listed

    def test_the_html_composer_is_handed_its_own_format_and_not_the_other(self, html_deck: Path) -> None:
        # The shape the mutation produced: a listing that belongs to a different role.
        listed = _listed(tools.start_composing(str(html_deck), ["intro"], mode="html"))
        assert set(mandatory("composer-html")) <= listed
        assert "slide-json-spec" not in listed


def _probe(name: str, tags: str) -> dict:
    return {"name": name, "location": f"/probe/{name}.md",
            "text": f"---\ndescription: {name}.\ntags: [{tags}]\n---\n\n{name} body.\n"}


#: One guide per tag in the vocabulary, so a listing names exactly which tags selected it.
PROBE_TAGS = ("orchestrator", "composer", "composer-pptx", "composer-html", "style",
              "translate", "management")


@pytest.fixture
def probes() -> dict:
    from sdpm.knowledge.reference import build_collection

    return build_collection([("builtin", [_probe(f"probe-{t}", t) for t in PROBE_TAGS])])


class TestEveryEntryPointIsHandedItsOwnRolesGuides:
    """The real `start_*` results, against a collection whose names say which tag selected them.

    The source-regex check above proves a token appears at the call site; it cannot prove what
    that token maps to, nor that the call adds a tag on the way. Both of those survived the
    whole suite as one-line mutations: `_ROLE_TAGS["style"] = {"translate"}`, and `start_style`
    passing `_ROLE_TAGS["style"] | {"management"}`. Asserted here as the exact set of names a
    real entry point returns, which is the only thing that distinguishes them.

    `management` is in no role's set, so `probe-management` must appear in no listing at all.
    Nor is `translate` since #829: its guides are found through `list_guides("translate")`.
    """

    def test_the_orchestrator(self, probes) -> None:
        from sdpm.entry import start_presentation

        assert _listed(start_presentation(collection=probes)) == {"probe-orchestrator"}

    @pytest.mark.parametrize("mode,own", [("pptx", "probe-composer-pptx"),
                                          ("html", "probe-composer-html")])
    def test_each_composer_mode(self, probes, mode, own, deck: Path, html_deck: Path) -> None:
        from sdpm.entry import start_composing

        payload = start_composing(deck_dir=str(deck if mode == "pptx" else html_deck),
                                  assigned_slugs=["intro"], mode=mode, collection=probes)
        assert _listed(payload) == {"probe-composer", own}

    def test_the_style_author(self, probes) -> None:
        from sdpm.entry import start_style

        assert _listed(start_style(collection=probes)) == {"probe-style"}

    def test_no_entry_point_hands_out_a_management_guide(self, probes, deck: Path) -> None:
        from sdpm.entry import start_composing, start_presentation, start_style

        payloads = [
            start_presentation(collection=probes),
            start_composing(deck_dir=str(deck), assigned_slugs=["intro"], collection=probes),
            start_style(collection=probes),
        ]
        for payload in payloads:
            assert "probe-management" not in _listed(payload)
            assert "probe-translate" not in _listed(payload)
