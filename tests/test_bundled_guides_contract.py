# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""What the bundled guide collection is, asserted by equality rather than by sampling.

Tags decide which role is handed which guide, so a tag added or dropped by accident
changes a prompt silently. The map below is the contract: a guide may be added only by
adding its row here, which is the point at which somebody has to think about its tags.

The content assertions are structural — a section exists, a condition is stated. What a
guide actually says is judged by a person; HUMAN_REVIEW records who and against what.
"""

import json
import re
from pathlib import Path

import pytest

from sdpm.knowledge.reference import GUIDE_MAX_BYTES, TAGS, guide_meta, is_guide_name

GUIDES_DIR = Path(__file__).parents[1] / "sdpm" / "references" / "guides"
WORKFLOWS_DIR = Path(__file__).parents[1] / "sdpm" / "references" / "workflows"

#: REQ-2.4. The one form a mandatory declaration takes, with no optional part: the whole line, from
#: its start to its end. Neither a mention of the phrase in prose, nor prose continuing on the same
#: line, nor a list marker in front of it passes. The list is captured so the names are compared
#: rather than merely found.
_DECLARATION = re.compile(r'^\*\*Read first: `read_guides\(\[(.*?)\]\)`\.\*\*$', re.M)

#: REQ-2.2. Workflow document -> the guides that role cannot work without. ``None`` means the
#: document must carry no declaration at all, which is the contract for ``style``.
MANDATORY = {
    "composer": {"slide-json-spec", "verify"},
    "composer-html": {"slide-html-spec", "verify"},
    "orchestrator": {"deck-json-spec", "storytelling-vocabulary"},
    "style": None,
}


def _declared(path: Path) -> set[str] | None:
    """The names a workflow document declares mandatory, or ``None`` when it declares nothing.

    The captured list is parsed as JSON rather than split on commas: the declaration is a
    ``read_guides([...])`` call the model reads and copies, so an unquoted name
    (``read_guides([deck-json-spec])``) is not the same text at all. Splitting would accept it
    and compare the same set, leaving the suite green on a declaration no caller could use.
    """
    found = _DECLARATION.findall(path.read_text(encoding="utf-8"))
    if not found:
        return None
    names = json.loads(f"[{found[0]}]")
    assert all(isinstance(name, str) for name in names), (path.name, names)
    return set(names)

# REQ-7.8. name -> tags
BUNDLED = {
    "animated-figures": ["orchestrator", "composer-pptx"],
    "arch-elements": ["composer-pptx"],
    "arch-layout-engine": ["composer-pptx"],
    "attachments": ["orchestrator"],
    "aws-design": ["composer"],
    "chart-area": ["composer-pptx", "translate"],
    "chart-bar": ["composer-pptx", "translate"],
    "chart-choice": ["composer", "orchestrator", "style"],
    "chart-line": ["composer-pptx", "translate"],
    "chart-pie": ["composer-pptx", "translate"],
    "chart-radar": ["composer-pptx", "translate"],
    "chart-scatter": ["composer-pptx", "translate"],
    "deck-json-spec": ["orchestrator"],
    "design-review-guide": ["orchestrator"],
    "design-rules": ["composer", "style"],
    "design-vocabulary": ["orchestrator"],
    "drawing": ["composer-pptx"],
    "freeform": ["composer-pptx", "translate"],
    "grid": ["composer", "style"],
    "hand-edit-sync": ["orchestrator", "management"],
    "html-deck": ["orchestrator"],
    "interactive-figures": ["orchestrator", "composer-pptx"],
    "import-pptx": ["orchestrator", "translate", "management"],
    "slide-html-scripts": ["composer-html"],
    "slide-html-spec": ["composer-html"],
    "slide-json-chart": ["composer-pptx", "translate"],
    "slide-json-effects": ["composer-pptx", "translate"],
    "slide-json-elements": ["composer-pptx", "translate"],
    "slide-json-html-block": ["composer-pptx", "translate"],
    "slide-json-html-block-3d": ["composer-pptx"],
    "slide-json-media": ["composer-pptx", "translate"],
    "slide-json-spec": ["composer-pptx", "translate"],
    "speaker-notes": ["composer", "translate", "orchestrator"],
    "source-material-guide": ["orchestrator"],
    "storytelling-vocabulary": ["orchestrator"],
    "style-from-pptx": ["style", "orchestrator", "translate"],
    "table": ["composer-pptx", "translate"],
    "translate": ["orchestrator", "translate"],
    "verify": ["composer", "translate"],
    "visual-forms": ["composer", "style"],
    "writing-a-guide": ["management", "orchestrator"],
    "writing-ja": ["orchestrator", "composer", "translate"],
}

# REQ-9.6. The content of a rewritten or newly authored guide is read by a person; these
# rows say by whom, against what, and where the receipt goes. A row with a blank field is
# a row nobody can act on, so the test below rejects one.
HUMAN_REVIEW = {
    "verify": {
        "reviewer": "the maintainer, against a slide an sdpm composer already produced",
        "criterion": "walk the asserts table and the text rules over that slide",
        "passes_when": "every rule is decidable by looking at the slide, and at least one real "
                       "defect in the deck's history would have been caught",
        "receipt": "notes.md ## Code Review Ledger",
    },
    "writing-a-guide": {
        "reviewer": "someone who has not written an sdpm guide before",
        "criterion": "write a valid guide of their own from this document alone, without reading "
                     "the frontmatter parser or another guide's source",
        "passes_when": "the guide they produce is valid on the first attempt and its tags are the "
                       "ones a reviewer would have chosen",
        "receipt": "notes.md ## Code Review Ledger",
    },
    "source-material-guide": {
        "reviewer": "the maintainer, with a real PPTX to reuse material from",
        "criterion": "follow the document against the current deck workspace",
        "passes_when": "every path and tool it names exists and does what it says, and the reuse "
                       "decision reaches a composer",
        "receipt": "notes.md ## Code Review Ledger",
    },
    "writing-ja": {
        "reviewer": "a Japanese-speaking maintainer",
        "criterion": "read the description alone and decide whether a given deck needs this guide",
        "passes_when": "the decision is reached from the first clause, with no code consulted",
        "receipt": "notes.md ## Code Review Ledger",
    },
}


@pytest.fixture(scope="module")
def metas() -> dict[str, dict]:
    return {p.stem: guide_meta(p.stem, p.read_text(encoding="utf-8")) for p in sorted(GUIDES_DIR.glob("*.md"))}


def body(name: str) -> str:
    return (GUIDES_DIR / f"{name}.md").read_text(encoding="utf-8")


#: The guides holding slide-JSON chart examples.
_CHART_GUIDES = ("chart-area", "chart-bar", "chart-choice", "chart-line", "chart-pie", "chart-radar",
                 "chart-scatter", "slide-json-chart", "slide-json-media")

#: The six per-type chart guides.
_TYPE_GUIDES = ("chart-area", "chart-bar", "chart-line", "chart-pie", "chart-radar", "chart-scatter")

#: slide-json-chart's column headers of its two tables, in ``chart_model.KINDS`` order.
_KIND_HEADERS = {"Bar": "bar", "H-bar": "barHorizontal", "Stacked": "barStacked",
                 "Stacked H": "barStackedHorizontal", "Line": "line", "Area": "area", "Pie": "pie",
                 "Donut": "donut", "Radar": "radar", "Scatter": "scatter"}


def _table_rows(section: str) -> list[list[str]]:
    """The cells of the first Markdown table in ``section``, header row first, rule row dropped."""
    lines = [line for line in section.splitlines() if line.startswith("|")]
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]
    return [row for row in rows if not all(set(cell) <= set("-:") for cell in row)]


def _section(text: str, heading: str) -> str:
    return text.split(heading + "\n")[1].split("\n## ")[0]


def _chart_guide_blocks():
    """Every ```json block of the chart guides as ``(guide, index, parsed)``.

    A block is read whole or, failing that, wrapped in ``{}`` as a fragment of chart keys,
    which is returned as a chart dict (``"type": "chart"`` added). A block neither way reads
    fails the test, so a new example cannot slip past the checks.
    """
    for name in _CHART_GUIDES:
        for number, text in enumerate(re.findall(r"```json\n(.*?)```", body(name), re.S)):
            try:
                yield name, number, json.loads(text)
                continue
            except json.JSONDecodeError:
                pass
            try:
                fragment = json.loads("{" + text.strip().rstrip(",") + "}")
            except json.JSONDecodeError as error:
                pytest.fail(f"{name} json block {number} reads neither whole nor wrapped in {{}}: {error}")
            yield name, number, {"type": "chart", **fragment}


def _charts_in(obj):
    """The chart element dicts in a parsed block (element, slide, deck or list)."""
    if isinstance(obj, dict):
        if obj.get("type") == "chart":
            yield obj
        for value in obj.values():
            yield from _charts_in(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _charts_in(value)


def _renamed_keys(chart: dict):
    """The ``chart_model.RENAMED`` keys a chart holds at chart level, in ``style`` or in a series."""
    from sdpm.engine.schema.chart_model import RENAMED

    for key in chart:
        if key in RENAMED:
            yield key
    style = chart.get("style")
    for key in style if isinstance(style, dict) else ():
        if f"style.{key}" in RENAMED:
            yield f"style.{key}"
    series = chart.get("series")
    for index, one in enumerate(series if isinstance(series, list) else ()):
        for key in one if isinstance(one, dict) else ():
            if f"series.{key}" in RENAMED:
                yield f"series[{index}].{key}"


def metas_of(name: str) -> dict:
    """One guide's parsed frontmatter, for a test outside the ``metas`` fixture's class."""
    return guide_meta(name, body(name))


#: Sections of a guide that hand a decision to another guide, by heading.
_HANDOVER_SECTIONS = {
    "arch-elements": ("### Basic rules", "### Arrow labels", "## AWS Cloud Boundary",
                      "## Icons on Group Borders"),
}


def _handover_prose(name: str) -> dict[str, list[str]]:
    """Each handed-over section's prose, fenced code and tables dropped.

    Load-bearing text asserted by equality rather than by a denylist: the point of a hand-over
    is that this guide states no rule of its own, and a test that bans known phrasings cannot
    say that — three rounds of review each found the rule back in new words.
    """
    text = body(name)
    out: dict[str, list[str]] = {}
    for heading in _HANDOVER_SECTIONS[name]:
        chunk = text.split(heading, 1)[1].split("\n## ")[0].split("\n### ")[0]
        lines, in_fence = [], False
        for line in chunk.splitlines():
            if line.startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence or not line.strip() or line.lstrip().startswith("|"):
                continue
            if line.strip() == "---":  # the separator between sections
                continue
            lines.append(line.rstrip())
        out[heading] = lines
    return out


class TestTheCollection:
    def test_the_bundled_guides_are_exactly_these(self, metas) -> None:
        assert sorted(metas) == sorted(BUNDLED)

    def test_every_guide_is_valid(self, metas) -> None:
        assert {n: m["category"] for n, m in metas.items() if "category" in m} == {}

    def test_tags_are_exactly_the_contract(self, metas) -> None:
        assert {n: m["tags"] for n, m in metas.items()} == BUNDLED

    def test_no_guide_carries_an_always_key(self, metas) -> None:
        """REQ-1.1: what a role must read is declared in its workflow document, not here."""
        assert [n for n, m in metas.items() if "always" in m] == []
        assert [p.name for p in sorted(GUIDES_DIR.glob("*.md"))
                if any(ln == "always: true" or ln == "always: false"
                       for ln in p.read_text(encoding="utf-8").split("---")[1].splitlines())] == []

    def test_management_holds_exactly_three(self, metas) -> None:
        assert sorted(n for n, m in metas.items() if "management" in m["tags"]) == [
            "hand-edit-sync",
            "import-pptx",
            "writing-a-guide",
        ]

    def test_management_is_carried_beside_a_role_tag_never_alone(self, metas) -> None:
        """`management` adds no reach: no role's tag set contains it.

        So it says what kind of guide this is, beside the role tags of whoever acts on it.
        Carried alone it would make the guide absent from every role's listing — which is a
        choice, but not one any of these three wants: each names a job a role is sent to do.
        `writing-a-guide` says this, and a reviewer read its earlier wording as claiming its
        own `orchestrator` tag was a mistake.

        The premise is asserted first. Without it the test did not look at a role's tags at
        all, so `management` could start granting reach and this stayed green.
        """
        from sdpm.entry import _ROLE_TAGS, guide_collection, guide_payload

        assert [role for role, tags in _ROLE_TAGS.items() if "management" in tags] == []
        for name, meta in metas.items():
            if "management" in meta["tags"]:
                assert set(meta["tags"]) - {"management"}, name

        # Round 3: the two assertions above read only constants, so the selector could grant
        # `management` reach without either noticing. Demonstrated — adding `{"management"}` to
        # the tag set inside `guide_payload` left the whole suite green. Asserted against what
        # a role is actually handed, and with a guide that carries nothing else.
        collection = guide_collection()
        collection["valid"]["management-only-probe"] = {
            "name": "management-only-probe", "description": "Probe.", "tags": ["management"],
            "body": "Probe.\n", "source": "builtin",
        }
        for role, tags in _ROLE_TAGS.items():
            listed = {e["name"]
                      for block in ("user_guides", "bundled_guides")
                      for e in guide_payload(collection, tags)["listing"][block]}
            assert "management-only-probe" not in listed, role
            for listed_name in listed:
                assert set(collection["valid"][listed_name]["tags"]) & tags, (role, listed_name)

    def test_every_tag_is_in_the_vocabulary(self, metas) -> None:
        assert {tag for m in metas.values() for tag in m["tags"]} <= set(TAGS)

    def test_every_name_is_usable_as_a_name_and_a_payload_key(self, metas) -> None:
        assert [n for n in metas if not is_guide_name(n)] == []

    def test_the_dead_frontmatter_keys_are_gone(self) -> None:
        offenders = [
            p.stem
            for p in GUIDES_DIR.glob("*.md")
            for line in p.read_text(encoding="utf-8").splitlines()[:8]
            if line.startswith(("category:", "name:"))
        ]
        assert offenders == []

    def test_every_description_is_one_non_empty_line(self, metas) -> None:
        assert [n for n, m in metas.items() if not m["description"].strip()] == []

    def test_setup_is_gone(self, metas) -> None:
        assert "setup" not in metas

    def test_storytelling_vocabulary_is_kept(self, metas) -> None:
        """It is in `v0.19.0`, and renaming a published guide buys nothing on its own.

        An earlier revision of this PR renamed it `story-line` and reworked it. The rename
        was a breaking change to a released name for no functional gain, and the material
        added with it was written for a talk given live — slide counts from the running
        time, pacing in slides per minute, holding spare material for questions — while a
        deck is as often read as presented. Both are out; what survives the read case goes
        up separately, with its sources in the guide.
        """
        assert "storytelling-vocabulary" in metas
        assert "story-line" not in metas


class TestMandatoryDeclarations:
    """What each role must read is declared in its workflow document, not in a guide's frontmatter.

    REQ-2.2 holds the mapping; REQ-2.4 gives the declaration its one exact form so this test can
    tell it from the conditional pointers the same documents carry (`style.md` names
    `style-from-pptx` that way). Asserted by set equality in both directions: a document that named a
    sixth guide as mandatory would pass a check that only looked for the expected names.
    """

    def test_every_document_declares_exactly_the_mapping(self) -> None:
        assert {p.stem: _declared(p) for p in sorted(WORKFLOWS_DIR.glob("*.md"))} == MANDATORY

    def test_style_declares_nothing_while_still_pointing_at_a_guide(self) -> None:
        # The absent declaration is the contract; the conditional pointer beside it is why the
        # declaration needs its own form rather than being read off any read_guides call.
        assert _declared(WORKFLOWS_DIR / "style.md") is None
        assert 'read_guides(["style-from-pptx"])' in (WORKFLOWS_DIR / "style.md").read_text(encoding="utf-8")

    def test_no_document_carries_two_declarations(self) -> None:
        assert {p.stem: len(_DECLARATION.findall(p.read_text(encoding="utf-8"))) for p in sorted(WORKFLOWS_DIR.glob("*.md"))} == {
            "composer": 1, "composer-html": 1, "orchestrator": 1, "style": 0,
        }

    def test_an_unquoted_declaration_is_not_a_declaration(self, tmp_path: Path) -> None:
        """The line has to be a `read_guides` call a caller could copy, not just the right names."""
        doc = tmp_path / "composer.md"
        doc.write_text('**Read first: `read_guides([slide-json-spec, verify])`.**\n', encoding="utf-8")
        with pytest.raises(json.JSONDecodeError):
            _declared(doc)

    def test_every_declared_name_is_a_bundled_guide(self) -> None:
        declared = {n for names in MANDATORY.values() if names for n in names}
        assert declared <= set(BUNDLED)

    def test_a_role_can_reach_what_it_declares_mandatory(self) -> None:
        """A declaration names a guide; the listing decides whether that role is handed it.

        The two are written in different files, so a mandatory name absent from the role's
        listing reads as settled and is not. Measured: `translate.md` called `verify`'s checks
        non-overridable while `verify` was tagged `composer`, which no translate listing
        intersects. `read_guides` resolves by name and would still have returned it, but the
        role had no way to discover that it should, and `list_guides("translate")` denied it.

        Asserted against the real `guide_payload` listing rather than against the tag map.
        An earlier version intersected `BUNDLED` with `_ROLE_TAGS` and so proved only that two
        constants agree: a mutation excluding `verify` inside `_selected` itself passed the
        whole suite.
        """
        from sdpm.entry import _ROLE_TAGS, guide_collection, guide_payload

        collection = guide_collection()
        # Role document stem -> the entry point's key. Only the slide-JSON composer differs.
        missing = {}
        for doc, names in MANDATORY.items():
            if not names:
                continue
            role = "composer-pptx" if doc == "composer" else doc
            listed = {e["name"]
                      for block in ("user_guides", "bundled_guides")
                      for e in guide_payload(collection, _ROLE_TAGS[role])["listing"][block]}
            missing[doc] = sorted(names - listed)
        assert missing == {doc: [] for doc, names in MANDATORY.items() if names}

    def test_the_payload_no_longer_names_them(self) -> None:
        # REQ-2.1: the declaration replaced must_read rather than doubling it.
        assert not any("must_read" in p.read_text(encoding="utf-8") for p in WORKFLOWS_DIR.glob("*.md"))


class TestWhatAGuideTellsItsReaderToCall:
    """A `read_guides([…])` call written inside a guide is one its reader can discover.

    `read_guides` resolves by name, so the call itself works for whoever makes it. The step
    after does not: a role handed a guide that sends it to a name absent from its own listing
    never sees that guide's description, cannot rediscover it through `list_guides`, and has
    nothing to fall back on when the name in the prose goes stale. Measured: `import-pptx`
    reaches translate, and its Step 5 requires `read_guides(["style-from-pptx"])` while that
    guide was tagged `style, orchestrator` only.

    Call sites only, not every name a body mentions. A guide naming the other format's spec —
    `slide-json-spec` for slide JSON, `slide-html-spec` for HTML — is correct prose, and the
    reader in the other format is deliberately not handed it. Measured over the collection:
    the broad rule has 70 such pairs, and the call-site rule has none.
    """

    CALL = re.compile(r"read_guides\(\[([^\]]*)\]")

    @staticmethod
    def _listings() -> dict[str, set[str]]:
        """Each role's listing, and under ``translate`` what ``list_guides("translate")`` lists.

        Since #829 no role is handed the ``translate`` tag: the orchestrator translates, and the
        ``translate`` guide sends it to that listing, which it then reads from as a role's own.
        """
        from sdpm.entry import _ROLE_TAGS, guide_collection, guide_payload

        collection = guide_collection()
        roles = {**_ROLE_TAGS, "translate": {"translate"}}
        return {role: {e["name"]
                       for block in ("user_guides", "bundled_guides")
                       for e in guide_payload(collection, tags)["listing"][block]}
                for role, tags in roles.items()}

    def test_every_call_site_names_a_guide_its_readers_are_listed(self) -> None:
        listings = self._listings()
        known = set().union(*listings.values())

        gaps = []
        for path in sorted(GUIDES_DIR.glob("*.md")):
            name = path.stem
            cited = {target
                     for call in self.CALL.finditer(path.read_text(encoding="utf-8"))
                     for target in re.findall(r'"([^"]+)"', call.group(1))} & known
            for role, listed in listings.items():
                if name in listed:
                    # The `translate` guide's reader has the translate listing beside its own.
                    reach = listed | listings["translate"] if name == "translate" else listed
                    gaps += [(name, target, role) for target in sorted(cited - reach)]
        assert gaps == []

    def test_the_translate_guide_sends_its_reader_to_the_translate_listing(self) -> None:
        # What the exception above rests on.
        assert 'list_guides("translate")' in body("translate")
        assert "translate" in self._listings()["orchestrator"]

    def test_the_sweep_sees_the_call_sites(self) -> None:
        # Without this the test above passes on an empty sweep: a changed call spelling, or a
        # guides directory that moved, would read as closure.
        found = {p.stem for p in GUIDES_DIR.glob("*.md")
                 if self.CALL.search(p.read_text(encoding="utf-8"))}
        assert "import-pptx" in found
        assert len(found) >= 5, sorted(found)

    def test_the_translator_can_reach_the_field_guides_its_mandatory_spec_names(self) -> None:
        """`slide-json-spec` is mandatory for translate and points at the field references.

        Not a `read_guides` call, so the sweep above does not cover it: the spec says "Each
        element type's fields are in a guide that `read_guides` returns" and then lists them
        in prose. The translator is told, in the same breath, to write overflow fixes against
        those fields — so the names are a pointer, not an aside. They were all tagged
        `composer-pptx` only.
        """
        listed = self._listings()["translate"]
        after = body("slide-json-spec").split("Each element type's fields are in a guide")[1]
        # The bullet list and nothing after it: a line that is neither a bullet nor one of its
        # continuations ends the list. `visual-forms` sits in the prose below it on purpose —
        # a translation repairs these fields and chooses no visual treatment.
        bullets = []
        for line in after.splitlines()[2:]:
            if line.startswith("- ") or (line.startswith("  ") and bullets):
                bullets.append(line)
            elif line.strip():
                break
        named = {n for n in re.findall(r"`([a-z0-9-]+)`", "\n".join(bullets)) if n in BUNDLED}
        assert named, "the section stopped naming guides"
        assert sorted(named - listed) == []

    def test_the_style_author_can_reach_the_chart_and_table_owners(self) -> None:
        """A style must carry a `table` and a `chart` pattern, and `visual-forms` — which the
        style author is handed — names who owns each decision."""
        listed = self._listings()["style"]
        for owner in ("chart-choice", "design-rules"):
            assert owner in body("visual-forms"), owner
            assert owner in listed, owner


class TestThePrecedenceRule:
    """Which guide wins is stated in the layer a guide cannot shadow (REQ-2.3's layer).

    A bundled taste guide and a guide of the user's own are both read, so without this the
    model reconciles a direct conflict with nothing to go on. Measured: `writing-ja` says to
    use 「。」 and a user guide saying not to was read in the same call.
    """

    RULE = "Where a guide of the user's own disagrees with a bundled one"

    def test_every_role_document_states_it(self) -> None:
        assert {p.stem: self.RULE in p.read_text(encoding="utf-8")
                for p in sorted(WORKFLOWS_DIR.glob("*.md"))} == {
            "composer": True, "composer-html": True, "orchestrator": True,
            "style": True,
        }

    def test_it_exempts_the_format_and_the_checks(self) -> None:
        # Stating only "follow theirs" would read as a licence to override the slide format.
        for path in sorted(WORKFLOWS_DIR.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            section = text[text.index(self.RULE):][:600]
            assert "slide format" in section, path.stem
            assert "`verify`" in section, path.stem

    def test_it_is_worded_identically_everywhere(self) -> None:
        # Five copies of a sentence drift; a test is the only thing that stops it.
        blocks = []
        for path in sorted(WORKFLOWS_DIR.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            start = text.index(self.RULE)
            blocks.append(text[start:text.index("\n\n", start)])
        assert len(set(blocks)) == 1, blocks


class TestStorytellingVocabulary:
    """The guide the orchestrator reads first, unchanged from the release that ships it.

    `workflows/orchestrator.md` names it on the **Read first** line and says what it holds
    — the backbones a slide sequence can take and the audience condition that chooses
    between them. That is a claim about a file this role document cannot see, so the claim
    is checked here. Nothing else about the guide is this PR's business: it is `v0.19.0`'s
    file plus the `tags` line the collection needs.
    """

    # The condition each family is chosen by, as the guide states it. A family whose
    # condition is deleted or reworded away leaves the orchestrator choosing by name.
    CONDITIONS = {
        "### Conclusion-First": "already has context or is time-constrained",
        "### Persuasion Sequence": "doesn't yet feel the urgency",
        "### Contrast / Vision": "needs to see a future worth moving toward",
        "### Narrative Arc": "needs to feel the journey",
        "### Logical Grouping": "Content is broad or multi-faceted",
    }
    VOCABULARY = ["## Narrative Technique", "## Rhetorical Device", "## Slide Technique", "## Data Storytelling"]

    def test_the_five_families_are_there(self) -> None:
        text = body("storytelling-vocabulary")
        assert [f for f in self.CONDITIONS if f not in text] == []

    def test_each_family_states_the_condition_that_chooses_it(self) -> None:
        text = body("storytelling-vocabulary")
        for family, condition in self.CONDITIONS.items():
            section = text[text.index(family):]
            section = section[: section.find("###", len(family))]
            assert condition in section, family

    def test_it_says_to_take_one_of_them_as_the_backbone(self) -> None:
        # orchestrator.md sends the role here to pick one, not to read five options.
        assert "Pick one as the backbone" in body("storytelling-vocabulary")

    def test_the_families_come_before_the_vocabulary(self) -> None:
        text = body("storytelling-vocabulary")
        assert max(text.index(f) for f in self.CONDITIONS) < min(text.index(v) for v in self.VOCABULARY)

    def test_the_vocabulary_is_retained(self) -> None:
        text = body("storytelling-vocabulary")
        assert [v for v in self.VOCABULARY if v not in text] == []
        # A sample from each retained group, so a wholesale deletion cannot pass.
        for term in ("sparkline", "anaphora", "cold-open", "small-multiples"):
            assert term in text

    def test_the_tags_line_is_the_only_thing_this_pr_added_to_it(self) -> None:
        """`tags` is what the collection needs; the description stays as the release has it.

        It has the "read during outline phase" shape this PR rewrote in eleven other
        descriptions. It is left alone deliberately: the maintainer asked for this guide
        as it is on `main`, and a role reading it from a **Read first** line never sees
        its description anyway.
        """
        meta = metas_of("storytelling-vocabulary")
        assert meta["tags"] == ["orchestrator"], meta
        assert "read during outline phase" in meta["description"]
        assert "category" not in meta, meta


class TestVerify:
    """REQ-7.9: it says why these rules outlive the style that was applied."""

    def test_it_opens_with_the_replaceability_statement(self) -> None:
        opening = body("verify").split("##")[0]
        assert "can be replaced" in opening
        assert "cannot be replaced" in opening

    def test_it_covers_both_families(self) -> None:
        text = body("verify")
        assert "## What the drawing asserts" in text
        assert "## Whether the text is true" in text

    def test_the_form_rules_name_what_each_element_encodes(self) -> None:
        text = body("verify")
        for element in ("arrow", "axis", "Colour", "icon"):
            assert element in text
        assert "asserts" in text

    def test_every_form_rule_is_conditional_on_encoding_something(self) -> None:
        # The line this guide must not cross: a slide that encodes nothing with its shapes
        # breaks none of these, and how decorated a deck is belongs to the style.
        section = body("verify").split("## What the drawing asserts")[1].split("\n## ")[0]
        assert "only when the slide is using that element to encode" in section
        assert "the shape is free" in section

    def test_it_states_that_it_is_deliberately_short(self) -> None:
        opening = body("verify").split("##")[0]
        assert "short list on purpose" in opening
        assert "design-rules" in opening and "visual-forms" in opening

    def test_it_carries_no_rule_about_density_or_decoration(self) -> None:
        # Those are preferences; a style that wants more decoration is not wrong.
        text = body("verify")
        for preference in ("asserts nothing is noise", "worth adding", "Remove it."):
            assert preference not in text

    def test_the_claim_rule_does_not_assume_the_style_puts_it_in_the_headline(self) -> None:
        # writing-ja: a style may make the headline a topic and a lead line the claim.
        text = body("verify")
        assert "Whatever carries the slide's claim" in text
        assert "the style decides which" in text

    def test_the_text_rules_cover_numbers_quotes_and_gaps(self) -> None:
        text = body("verify")
        assert "Numbers come from the evidence" in text
        assert "verbatim" in text
        assert "[TBD]" in text


class TestWritingAGuide:
    """REQ-6.2: one named section per topic, and the Japanese case worked through."""

    SECTIONS = [
        "## Read the collection before you write",
        "## When one guide should become two",
        "## Which tags to set",
        "## How a guide of yours gets read",
        "## Naming a guide, and its one line",
        "## Bringing in a document you already have",
        "## Saying when to read it",
    ]

    def test_every_topic_has_its_own_section(self) -> None:
        text = body("writing-a-guide")
        assert [s for s in self.SECTIONS if s not in text] == []

    def test_the_frontmatter_grammar_is_documented(self) -> None:
        text = body("writing-a-guide")
        for key in ("description", "tags"):
            assert key in text
        # REQ-1.1: the key that is gone must not be documented as if it still existed.
        assert "always" not in text
        assert f"{GUIDE_MAX_BYTES:,} bytes" in text

    def test_the_cap_is_explained_by_the_one_read_it_has_to_fit(self) -> None:
        # The old reason ("its body goes into a system prompt") does not explain the
        # number: the composing surfaces have no result limit. The read does.
        text = body("writing-a-guide")
        assert "one\n`read_guides` result" in text or "one `read_guides` result" in text
        assert "system prompt" not in text.split("## When one guide should become two")[0]

    def test_length_sends_the_author_back_to_the_reader_test(self) -> None:
        # Cursor and Claude Code both answer length with "split"; both have a cheap first
        # read this does not. An author arriving from either needs the difference said.
        section = body("writing-a-guide").split("## When one guide should become two")[1]
        assert "read whole" in section
        assert "reason to **cut**, not to split" in section

    def test_every_tag_in_the_vocabulary_is_explained(self) -> None:
        text = body("writing-a-guide")
        assert [tag for tag in TAGS if f"`{tag}`" not in text] == []

    def test_it_sends_the_author_to_read_the_guides_first(self) -> None:
        """The listing's one line per guide is written to help a caller decide whether to read;
        it cannot tell an author whether the rule they are about to write already exists."""
        section = body("writing-a-guide").split("## Read the collection before you write")[1].split("\n## ")[0]
        assert "in full" in section
        assert "Not the listing" in section
        assert "already decides this" in section          # one of the three outcomes
        assert "restates what another one says" in section  # another
        for spec in ("slide-json-spec", "slide-html-spec"):
            assert spec in section, spec

    def test_it_covers_the_guide_that_applies_to_every_deck(self) -> None:
        """The case `always: true` used to serve. Without it the section only tells an author
        how to write a condition, and says to write one."""
        section = body("writing-a-guide").split("## Saying when to read it")[1].split("\n## ")[0]
        assert "every deck you make" in section
        assert "give no condition" in section
        assert "no flag that forces this" in section
        assert "workflow document" in section  # where the project's own statement lives

    def test_it_says_nothing_about_a_hand_over(self) -> None:
        # The mechanism is gone; the guide that teaches the frontmatter must not imply it.
        text = body("writing-a-guide") + (GUIDES_DIR / "writing-a-guide.md").read_text(encoding="utf-8")
        for stale in ("handed over", "hand-over", "always: true", "must_read"):
            assert stale not in text, stale

    def test_it_sends_the_author_to_the_description(self) -> None:
        """REQ-4.1: the description is the only thing that makes a guide of yours reach a role."""
        section = body("writing-a-guide").split("## How a guide of yours gets read")[1].split("\n## ")[0]
        assert "`description`" in section
        assert "workflow document" in section  # where a role's mandatory list actually lives
        assert "their own block" in section

    def test_it_states_both_what_taking_a_bundled_name_costs_and_what_does_not_freeze(self) -> None:
        """REQ-4.3. Stating only the cost would read as "replacing leaves you behind"."""
        section = body("writing-a-guide").split("## How a guide of yours gets read")[1].split("\n## ")[0]
        assert "stops reaching" in section and "Nothing reports it" in section
        assert "does **not** freeze" in section
        # Asserted as the fact, not the sentence: the earlier version pinned "recomputed from
        # both directories", which outlived the two-directory count it was describing and had
        # to be corrected in the guide and here together. There are three layers.
        assert "recomputed" in section
        for layer in ("SDPM_GUIDES_DIR", "config directory", "bundled"):
            assert layer in section, layer

    def test_it_says_how_to_turn_an_existing_document_into_guides(self) -> None:
        section = body("writing-a-guide").split("## Bringing in a document you already have")[1].split("\n## ")[0]
        assert "who would read it and when" in section  # the split test
        assert "every tag it could be called under" in section
        for dropped in ("Instructions about the other tool", "restate what sdpm already does", "own preamble"):
            assert dropped in section

    def test_the_japanese_deck_case_is_worked_through(self) -> None:
        section = body("writing-a-guide").split("## Saying when to read it")[1]
        assert "writing-ja" in section
        assert "Japanese" in section
        # Both rejected alternatives are named, which is what makes it worked through.
        assert "would be wrong" in section
        assert "in code is also wrong" in section


class TestSourceMaterialGuide:
    """REQ-7.3: the current deck workspace, and the subject kept."""

    def test_the_retired_locations_are_gone(self) -> None:
        text = body("source-material-guide")
        assert "/tmp/sdpm" not in text  # nosec B108 - asserts the path is absent, does not use it
        assert "Phase 1" not in text

    def test_it_names_the_import_bundle(self) -> None:
        text = body("source-material-guide")
        assert "import_attachment" in text
        assert "bundlePath" in text

    def test_it_keeps_its_subject(self) -> None:
        text = body("source-material-guide")
        assert "material for a new deck" in text
        assert "import-pptx" in text  # the other branch, named so the reader can tell them apart

    def test_colours_still_never_carry_over(self) -> None:
        text = body("source-material-guide")
        assert "fontColor" in text
        assert "design-rules" in text


class TestWritingJa:
    """REQ-7.7: the condition that selects it leads the description."""

    def test_the_condition_is_the_first_clause(self, metas) -> None:
        assert metas["writing-ja"]["description"].startswith("Read when the deck's language is Japanese")

    def test_it_is_not_handed_over_automatically(self, metas) -> None:
        # An English deck would otherwise carry Japanese typography rules in its prompt.
        assert "always" not in metas["writing-ja"]

    def test_line_breaks_are_one_of_the_topics_the_description_lists(self, metas) -> None:
        assert "where a line may break" in metas["writing-ja"]["description"]

    def test_it_has_a_section_on_where_a_line_may_break(self) -> None:
        assert "## 改行" in body("writing-ja")

    def test_the_breaking_section_holds_only_where_to_break(self) -> None:
        """How wrapping works belongs to the format guides; this one decides where to cut.

        Both facts used to sit here, in a guide whose whole purpose is to be replaceable: a
        reader who disagreed with 体言止め and took this name lost the engine's behaviour too.
        """
        section = body("writing-ja").split("## 改行")[1]
        assert "slide-json-spec" in section and "slide-html-spec" in section
        for engine_fact in ("禁則処理", "組み上げる側", "measure_slides", "ja-JP"):
            assert engine_fact not in section, engine_fact
        assert "文節の切れ目" in section

    def test_a_manual_break_goes_on_a_clause_boundary(self) -> None:
        section = body("writing-ja").split("## 改行")[1]
        assert "文節の切れ目" in section
        for inside in ("語の途中", "カタカナ語の途中", "数値と単位の間", "製品名の中"):
            assert inside in section

    def test_it_rules_out_a_one_or_two_character_last_line(self) -> None:
        section = body("writing-ja").split("## 改行")[1]
        assert "最後の行に 1〜2 字だけ残さない" in section



class TestWhereALineBreaks:
    """The wrapping facts live with the format that produces them, one section per surface.

    They are statements about the build (`formatting.py` sets a run's language; the HTML build
    writes `<html lang>`), so they move with the code. They were in `writing-ja`, which exists
    to be replaced — and taking that name to change 体言止め took these with it.
    """

    def test_the_pptx_spec_attributes_kinsoku_to_the_build(self) -> None:
        section = body("slide-json-spec").split("## Where a line breaks")[1].split("\n## ")[0]
        assert "ja-JP" in section and "kinsoku" in section
        assert "measure_slides" in section
        assert "autoWidth" in section  # the one way wrapping is turned off

    def test_the_html_spec_names_what_the_browser_decides_from(self) -> None:
        section = body("slide-html-spec").split("## Where a line breaks")[1].split("\n## ")[0]
        assert "<html lang>" in section
        assert "`language`" in section  # where the attribute comes from
        assert "measure_slides" in section

    def test_both_send_a_hand_written_break_to_be_measured(self) -> None:
        # A break is tied to the font size and box width it was written against.
        for name in ("slide-json-spec", "slide-html-spec"):
            section = body(name).split("## Where a line breaks")[1].split("\n## ")[0]
            assert "font size" in section and "box width" in section, name


class TestSpeakerNotes:
    """Writing advice for notes, out of the format spec it used to sit in."""

    def test_it_separates_the_script_from_the_slide(self) -> None:
        text = body("speaker-notes")
        assert "Meta-instruction" in text and "Presentation script" in text
        assert "read aloud" in text or "read the line out" in text

    def test_it_states_the_register_and_where_references_go(self) -> None:
        text = body("speaker-notes")
        assert "Conversational language" in text
        assert "Questions and calls to the audience" in text
        assert "---" in text.split("## References")[1]

    def test_it_leaves_the_field_itself_to_the_format_guides(self) -> None:
        text = body("speaker-notes")
        for spec in ("slide-json-spec", "slide-html-spec", "deck-json-spec"):
            assert spec in text, spec

    def test_the_format_guides_point_at_it(self) -> None:
        for name in ("slide-json-spec", "slide-html-spec"):
            assert 'read_guides(["speaker-notes"])' in body(name), name

    def test_the_pptx_spec_keeps_the_two_layers_and_drops_the_writing_advice(self) -> None:
        section = body("slide-json-spec").split("## notes and elements")[1].split("\n## ")[0]
        assert "`notes` is what the presenter says" in section
        for moved in ("Conversational", "conversational", "Meta-instruction"):
            assert moved not in section, moved

    def test_which_layer_to_settle_first_is_not_in_the_reserved_spec(self) -> None:
        """Key order has no meaning to the build and `notes` is optional, so this is a method.

        It sat in `slide-json-spec`, whose name is now reserved — exempt from the precedence
        rule and impossible to shadow, which made a way of working the one preference nobody
        could disagree with. The earlier version of this test asserted the sentence was there,
        so the test was holding the mistake in place.
        """
        section = body("slide-json-spec").split("## notes and elements")[1].split("\n## ")[0]
        assert "Write `notes` before `elements`" not in section
        assert "speaker-notes" in section
        assert "Settle the notes before the elements" in body("speaker-notes")
        # Round 3, from three reviewers at once: this checked one guide, and the method was in
        # two more. The reserved spec still endorsed an order ("usually the notes") and
        # `slide-json-elements` still gave it as an instruction, so replacing `speaker-notes`
        # left the PPTX composer ordered anyway. Checked across every slide-JSON guide.
        assert "usually the notes" not in section
        for name in ("slide-json-spec", "slide-json-elements", "slide-json-media",
                     "slide-json-chart", "slide-json-effects", "slide-html-spec"):
            text = body(name)
            for ordered in ("write them before `elements`", "before `elements`.",
                            "notes before the elements"):
                assert ordered not in text, (name, ordered)

    def test_the_handout_choice_reaches_the_role_that_can_act_on_it(self) -> None:
        """It writes `deck.json`, so the orchestrator decides it — and could not see the guide.

        Round 2 moved the preference into `speaker-notes` to make it replaceable, which it is,
        but that guide was tagged `composer, translate`: the one role that sets `speakerNotes`
        was the one role whose listing did not contain it.
        """
        from sdpm.entry import _ROLE_TAGS

        assert set(BUNDLED["speaker-notes"]) & _ROLE_TAGS["orchestrator"]
        assert "handed" in body("speaker-notes")
        # And the listing says so, since the description is all a caller sees first.
        assert "deliver" in metas_of("speaker-notes")["description"]

    def test_where_notes_are_delivered_is_decided_where_it_can_be_replaced(self) -> None:
        # `deck-json-spec` is reserved too, and which build a handout should use is the user's.
        notes_field = body("deck-json-spec").split("- `speakerNotes`")[1].split("\n- `")[0]
        assert "choose it for a deck handed to the audience" not in notes_field
        assert "speaker-notes" in notes_field
        assert "handed" in body("speaker-notes")


class TestAStyleFromAPptx:
    """Reading a style off somebody else's deck, out of the import workflow it sat in.

    `style.md` sent the style author to `import-pptx` for this, and `import-pptx` opens by
    refusing the reference-material case and telling them to stop. The lenses were reachable
    only by reading past that refusal, through 285 lines of an edit workflow, and the style
    contract restated beside them had drifted: 5-6 specimen slides with `Cover Title`
    placeholder copy, against this project's skeleton and its "Nothing is a specimen sheet".
    """

    def test_it_holds_the_three_lenses(self) -> None:
        text = body("style-from-pptx")
        for lens in ("Lens A", "Lens B", "Lens C"):
            assert lens in text, lens
        # One surface per lens, each of which exists. Lens C used to be a PIL recipe over a
        # `previews/` directory: local `run_python` forbids `import` and `open()`, and the
        # cloud sandbox is not given the preview files, so it had no runnable home anywhere.
        # `analyze_template` already returns the same thing as `color_usage`.
        assert "analyze_template" in text and "get_preview" in text
        assert "color_usage" in text
        for unrunnable in ("from PIL import", "import os", "os.listdir"):
            assert unrunnable not in text, unrunnable

    def test_it_states_the_return_schema_analyze_template_really_has(self) -> None:
        """The keys a reader looks up, against sdpm.engine.analyzer.

        It described a canonical theme (`lt1`, `dk1`, `hlink`) and `fonts.latin/eastAsian/complex`.
        The tool returns clrMap-resolved roles, two font keys, and each layout with its
        placeholders — and no longer takes `layout` or returns `layout_detail`.
        """
        from sdpm.engine.analyzer import analyze_template

        text = body("style-from-pptx")
        for real in ("theme_colors", "background", "accent1", "fonts.halfwidth",
                     "fonts.fullwidth", "layouts[].placeholders", "slide_size"):
            assert real in text, real
        for absent in ("`lt1`", "`dk1`", "hlink", "fonts.latin", "eastAsian",
                       "`fonts.complex`", "layout_detail", "layout="):
            assert absent not in text, absent
        template = Path(__file__).parents[1] / "sdpm" / "templates" / "blank-dark.pptx"
        layout = analyze_template(template)["layouts"][0]
        assert {"name", "placeholders"} <= layout.keys()
        assert {"idx", "x", "y", "width", "height", "description"} <= layout["placeholders"][0].keys()

    def test_lens_c_says_what_to_do_when_the_field_comes_back_empty(self) -> None:
        # The MCP tool reads the colour-usage cache and never fills it, so `color_usage` is
        # `[]` on a source nothing has analysed. Without this the reader has a token table
        # crediting a lens that silently produced nothing.
        lens_c = body("style-from-pptx").split("**Lens C —")[1].split("## Which lens")[0]
        assert "[]" in lens_c
        # Not "retry": the tool reads the cache and never fills it, so a second call returns
        # the same empty list. What the reader does instead is work from the other two.
        assert "Lens A" in lens_c and "unavailable" in lens_c

    def test_it_says_which_lens_a_token_may_come_from(self) -> None:
        section = body("style-from-pptx").split("## Which lens a token may come from")[1]
        for token in ("--color-bg", "--color-text", "--font-family", "--radius-*"):
            assert token in section, token

    def test_it_leaves_the_parts_and_the_density_to_the_role_document(self) -> None:
        """Hands them over by pointing, not by summarising.

        The earlier version of this test required the words "skeleton" and "specimen sheet" in
        that section, which is why a five-part summary of `style.md`'s skeleton survived there —
        already incomplete beside its seven required patterns, and a second thing to keep in
        step. Asserted as ownership now: the section names the role document's Parts (its
        section heading since the minimal format) and does not enumerate them.
        """
        section = body("style-from-pptx").split("## What this does not decide")[1]
        assert "## Parts\n" in (WORKFLOWS_DIR / "style.md").read_text(encoding="utf-8")
        assert "`style` workflow's Parts" in " ".join(section.split())
        assert "skeleton" not in section
        for enumerated in ("cover, rules, message grammar", "specimen sheet",
                           "the palette is seen on the slides"):
            assert enumerated not in section, enumerated

    def test_the_style_role_points_at_it_and_no_longer_at_the_edit_workflow(self) -> None:
        text = (WORKFLOWS_DIR / "style.md").read_text(encoding="utf-8")
        assert 'read_guides(["style-from-pptx"])' in text
        assert "import-pptx" not in text

    def test_the_import_workflow_defers_instead_of_restating(self) -> None:
        step = body("import-pptx").split("## Step 5")[1].split("\n## ")[0]
        assert 'read_guides(["style-from-pptx"])' in step
        assert "start_style()" in step
        # The three claims that contradicted style.md's skeleton, by their own words.
        for drifted in ("5-6 demonstration", "Cover Title", "Body sample", "component swatches"):
            assert drifted not in step, drifted

    def test_the_import_workflow_is_no_longer_the_style_authors_problem(self) -> None:
        # Its 22,375 bytes were 93% of the per-guide cap, and a style author paid all of
        # them to reach one section. Dropping `style` is what makes the extraction real.
        assert "style" not in BUNDLED["import-pptx"]
        assert len((GUIDES_DIR / "import-pptx.md").read_bytes()) < GUIDE_MAX_BYTES // 2


class TestTheTasteEngineLine:
    """A guide reaches the roles its format applies to, and taste reaches both modes.

    `composer` is both composer modes. Four guides carried it while describing a slide-JSON
    element or the `arch_diagram` tool's input, so the HTML composer was listed a contract for
    fields its slides do not have; the five chart guides carried `composer-pptx` while holding
    the legibility limits — six pie slices, two unstacked area series — that hold wherever the
    chart is drawn, and the HTML composer has ECharts and D3. The line is the format, not the
    subject: a table's treatment is taste, the `table` element is not.
    """

    PPTX_CONTRACTS = ("arch-elements", "arch-layout-engine", "table",
                      "chart-area", "chart-bar", "chart-line", "chart-pie", "chart-radar",
                      "chart-scatter")

    @pytest.mark.parametrize("name", PPTX_CONTRACTS)
    def test_a_slide_json_contract_is_not_listed_for_the_html_composer(self, metas, name) -> None:
        assert "composer" not in metas[name]["tags"], name
        assert "composer-pptx" in metas[name]["tags"], name

    def test_the_chart_choice_reaches_both_modes_and_the_role_that_picks_the_form(self, metas) -> None:
        # `composer` covers both formats; `orchestrator` picks the form in an outline's visual.
        # `style` is here because a style guide fixes the chart palette and the legend's place,
        # and those are decided per chart type.
        assert metas["chart-choice"]["tags"] == ["composer", "orchestrator", "style"]

    def test_it_holds_the_limits_the_type_guides_used_to_hide(self) -> None:
        text = body("chart-choice")
        for limit in ("6 categories", "2 to 5 series", "2 series", "3 to 8 categories"):
            assert limit in text, limit
        assert "One scale per chart" in text

    def test_no_type_guide_still_states_a_readable_limit(self) -> None:
        # Left in both places they would drift, and only one of the two readers sees each.
        for name in ("chart-area", "chart-bar", "chart-line", "chart-pie", "chart-radar",
                     "chart-scatter"):
            text = body(name)
            assert "chart-choice" in text, name
            for moved in ("6 or fewer", "2–5 series", "3–8 categories", "vastly different scales"):
                assert moved not in text, (name, moved)

    def test_the_shared_chart_style_fields_are_stated_once(self) -> None:
        # Verified against sdpm/sdpm/engine/builder/elements/chart.py: these eight are read
        # with no chart_type guard, so an omission in a per-type guide meant nothing. They
        # had already drifted — axisColor was in area and bar but not line or radar.
        from sdpm.engine.schema.chart_model import STYLE_KEYS

        section = _section(body("slide-json-chart"), "## The `style` object")
        for field in STYLE_KEYS:
            assert f"`{field}`" in section, field
        # The shared fields live in slide-json-chart alone; a type guide keeps what is its own.
        for name in _TYPE_GUIDES:
            for field in STYLE_KEYS:
                if field != "font":
                    assert field not in body(name), (name, field)
        assert "lineWidth" in body("slide-json-chart")
        assert "gapWidth" in body("chart-bar")

    def test_the_html_composer_is_pointed_at_the_chart_choice(self) -> None:
        assert 'read_guides(["chart-choice"])' in (WORKFLOWS_DIR / "composer-html.md").read_text(encoding="utf-8")
        assert "chart-choice" in (WORKFLOWS_DIR / "composer.md").read_text(encoding="utf-8")

    def test_the_format_spec_keeps_no_density_preference(self) -> None:
        # Its name is reserved, so a preference stated here is both exempt from the
        # precedence rule and impossible to replace.
        text = body("slide-json-spec")
        for moved in ("Recommended drawing area", "y + height ≥ 80%", "card width 400–600px"):
            assert moved not in text, moved
        assert "design-rules" in text

    def test_the_taste_guide_states_no_font_size_mechanism(self) -> None:
        # "pt is an absolute unit … No scaling needed" is the PPTX build's behaviour, and this
        # guide reaches the HTML composer, where a point token needs --sdpm-pt-scale.
        text = body("design-rules")
        assert "No scaling needed" not in text
        assert "slide-html-spec" in text and "slide-json-spec" in text

    def test_the_taste_guide_took_the_table_and_the_density(self) -> None:
        text = body("design-rules")
        assert "## Tables" in text
        assert "400–600px" in text
        assert "`table` for slide JSON" in text

    def test_the_effects_reference_recommends_no_uses(self) -> None:
        # design-rules decides which effect a slide wears; the reference had its own list of
        # what each is "for", which a changed recommendation would have left disagreeing.
        text = body("slide-json-effects")
        for moved in ("For card floating", "For neon effects", "For emboss", "For angled screenshots"):
            assert moved not in text, moved
        assert "`design-rules`" in text

    def test_the_four_diagram_rules_are_where_both_modes_can_see_them(self) -> None:
        text = body("visual-forms")
        for rule in ("Along a grid", "Symmetric where it branches", "One spacing value",
                     "Hierarchy drawn"):
            assert rule in text, rule
        assert "visual-forms" in body("arch-elements")
        assert "**Grid thinking**" not in body("arch-elements")

    def test_the_moved_rules_do_not_survive_in_the_old_home(self) -> None:
        """Asserted as ownership, because rejecting phrasings does not work.

        Round 2 rejected three literal sentences, and round 3 found the same three rules
        restated in `arch-elements` in new words — "Orthogonal only" for "no diagonal arrows",
        "Symmetric from the centre" for "symmetric from center". A test that bans wording bans
        only the wording. What is checkable instead: the old home states no rule and no number
        of its own, so every mention of these subjects there is a reference to the owner.
        """
        # Asserted as the complete prose of each handed-over section, because the two weaker
        # forms both failed. Round 2 banned three literal sentences and round 3 found the same
        # rules back in new words; round 3 banned more phrasings and required the owner's name,
        # and round 4 showed that appending "Prefer right-angle connector routes, as
        # `visual-forms` explains." to **Basic rules** passed all 111 tests — a denylist plus
        # the owner's name blesses the duplicate it was meant to catch. Only equality closes it.
        assert _handover_prose("arch-elements") == {
            "### Basic rules": [
                "Routing and endpoints follow `visual-forms`. In slide JSON they are `x1`/`y1` on the source",
                "icon's edge and `x2`/`y2` on the target's.",
            ],
            "### Arrow labels": [
                "Placement follows `visual-forms`. In slide JSON: a `textbox` below the connector by the",
                "clearance that guide gives, `align: \"center\"`, spanning the connector's x range.",
            ],
            "## AWS Cloud Boundary": [
                "What the boundary and its logo look like, and where the logo sits, is in `aws-design`. In slide",
                "JSON the boundary is one `shape` with `fill: \"none\"` and the weight and colour that guide",
                "names, sized to the slide's margins; the logo is an `image` offset from the boundary's corner",
                "by the border width.",
            ],
            "## Icons on Group Borders": [
                "Why a straddling icon needs a disc behind it, and how big, is in `aws-design`. The slide-JSON",
                "form of it:",
                "- Draw order is this format's: the oval must come earlier in the JSON than the image, because",
                "  earlier is drawn below",
            ],
        }

    def test_the_architecture_taste_is_where_the_html_composer_can_reach_it(self) -> None:
        """Retagging `arch-elements` to `composer-pptx` stranded rules that are not the format's.

        An HTML composer draws the same diagram in HTML and SVG. Scale by node count, orthogonal
        routing and label placement are about how it reads; the AWS boundary and a
        boundary-straddling icon are AWS conventions. None of them is a slide-JSON field.
        """
        forms = body("visual-forms")
        assert "Scale by how much is in the diagram" in forms
        assert "never diagonally" in forms
        assert "beside the line, not on it" in forms
        # Round 3: moving an architecture-only rule into the all-forms guide made it
        # contradict that guide's own cycle and hub recipes, whose arcs and radial spokes are
        # the form. The earlier version of this test required the unconditional phrase, so it
        # held the contradiction in place.
        routing = forms.split("route connectors horizontally and vertically")[0][-400:]
        assert "rows and columns" in routing, "the orthogonal rule states which forms it governs"
        assert "radial form is the opposite case" in forms
        aws = body("aws-design")
        assert "## The AWS Cloud boundary" in aws
        assert "straddles a boundary" in aws
        arch = body("arch-elements")
        assert "| Simple (3-5) |" not in arch
        assert "no diagonal arrows" not in arch

    def test_the_html_composer_is_told_the_forms_guide_exists(self, metas) -> None:
        # It is not mandatory, so it is found by description or by a pointer. The description
        # said "in slide JSON" and the HTML workflow never named it, so the one reader the
        # move was for could skip it.
        description = metas["visual-forms"]["description"]
        assert "slide JSON" not in description
        assert "either deck format" in description
        assert 'read_guides(["visual-forms"])' in (WORKFLOWS_DIR / "composer-html.md").read_text(encoding="utf-8")

    def test_no_type_guide_still_chooses_the_chart(self, metas) -> None:
        # Each opener still made the choice `chart-choice` owns, for a reader that has just
        # made it, and the per-type treatment decisions stayed behind where HTML cannot see.
        for name in ("chart-area", "chart-bar", "chart-line", "chart-pie", "chart-radar",
                     "chart-scatter"):
            text = body(name)
            assert metas[name]["body"].lstrip().startswith("Fields for `chartType:"), name
            for chose in ("for comparison data", "for time-series and trend data",
                          "for proportions and breakdowns", "for volume over time"):
                assert chose not in text, (name, chose)
        treatment = body("chart-choice").split("## Treating each type")[1]
        for moved in ("single series needs no legend", "tenth of the total", "flat baseline",
                      "scoring scale"):
            assert moved in treatment, moved
        # The destination holding it is half the contract; the old homes not holding it is the
        # other half, and round 3 found two places still holding it.
        assert "show a total is an effective technique" not in body("chart-pie")
        assert "the category axis already names the bars" not in body("chart-choice").split(
            "## Treating each type")[0]
        shared = body("slide-json-chart")
        assert "a chart wants a legend at all is in `chart-choice`" in shared
        # And the field guide no longer overstates the renderer: verified in chart.py, the
        # auto-hide is guarded to bar and an explicit `legend: true` overrides it.
        assert "single-series **bar**" in shared

    def test_the_shared_element_level_chart_fields_are_stated_once(self) -> None:
        # title, its font (style.titleFont) and dataLabels are read with no chart_type guard,
        # and had been copied into all five type guides.
        shared = body("slide-json-chart")
        assert "`titleFont`" in shared
        assert "default 14" in shared
        for name in _TYPE_GUIDES:
            assert "titleFont" not in body(name), name

    def test_no_guide_teaches_an_old_chart_field(self) -> None:
        # The builder no longer reads the pre-model names (lint's chart-renamed-field names the
        # replacement), so a guide teaching one writes a chart field that does nothing.
        old = re.compile(r"`markers`|\"markers\"|\b(valueAxis|categoryAxis|markerSize|pointColors|"
                         r"_pointXml|titleFontSize|titleFontColor)\b")
        references = Path(__file__).parents[1] / "sdpm" / "references"
        for path in [*sorted(references.glob("**/*.md")), references.parent / "SKILL.md"]:
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                assert not old.search(line), f"{path.relative_to(references.parent)}:{number}: {line}"
        # Keys the prose check cannot tell from a right use (numberFormat, colors) are caught in
        # the examples: no chart there, its style or a series holds a renamed key.
        for name, number, block in _chart_guide_blocks():
            for chart in _charts_in(block):
                found = sorted(_renamed_keys(chart))
                assert not found, (name, number, found)

    def test_every_chart_guide_example_lints_clean(self) -> None:
        from sdpm.engine.schema.lint import lint

        for name, number, block in _chart_guide_blocks():
            if not isinstance(block, dict) or not any("series" in chart for chart in _charts_in(block)):
                continue
            slides = block if "slides" in block else [{"elements": [block]}]
            rules = sorted({d["rule"] for d in lint(slides)
                            if d["rule"].startswith("chart-") or d["rule"] == "invalid-color"})
            assert not rules, (name, number, rules)

    def test_the_field_table_is_the_model_s_table(self) -> None:
        """slide-json-chart's "which field works on which type" table equals ``APPLIES``.

        Column 1 holds the ``APPLIES`` paths verbatim, one or more in backticks; the ten
        columns after it are ``KINDS``. A path missing, added, or ticked on a kind the model
        does not apply it to fails here, so the guide cannot drift from the builder and lint.
        """
        from sdpm.engine.schema.chart_model import APPLIES, KINDS

        rows = _table_rows(_section(body("slide-json-chart"), "## Which field works on which type"))
        header, rows = rows[0], rows[1:]
        assert [_KIND_HEADERS.get(cell) for cell in header[1:]] == list(KINDS), header
        table: dict[str, frozenset[str]] = {}
        for row in rows:
            assert len(row) == 1 + len(KINDS), row
            assert set(row[1:]) <= {"✓", "—"}, row
            kinds = frozenset(kind for kind, cell in zip(KINDS, row[1:]) if cell == "✓")
            paths = re.findall(r"`([^`]+)`", row[0])
            assert paths and re.sub(r"`[^`]+`", "", row[0]).strip() == "", row[0]
            for path in paths:
                assert path not in table, path
                table[path] = kinds
        assert sorted(table) == sorted(APPLIES)
        assert {path: sorted(kinds) for path, kinds in table.items()} == {
            path: sorted(kinds) for path, kinds in APPLIES.items()}

    def test_the_label_position_table_is_the_model_s_table(self) -> None:
        from sdpm.engine.schema.chart_model import KINDS, LABEL_POSITIONS

        rows = _table_rows(_section(body("slide-json-chart"), "## Label positions by type"))[1:]
        table: dict[str, tuple[str, ...]] = {}
        for row in rows:
            assert len(row) == 2, row
            positions = tuple(re.findall(r"`([^`]+)`", row[1]))
            assert positions or row[1] == "none", row
            for header in (cell.strip() for cell in row[0].split(",")):
                assert header in _KIND_HEADERS, header
                table[_KIND_HEADERS[header]] = positions
        assert sorted(table) == sorted(KINDS)
        assert table == dict(LABEL_POSITIONS)

    def test_each_type_guide_points_at_the_shared_chart_guide(self, metas) -> None:
        for name in _TYPE_GUIDES:
            assert "`slide-json-chart`" in body(name), name
            assert "slide-json-chart" in metas[name]["description"], name
            assert "slide-json-media" not in body(name), name
            # One example, showing the data shape.
            assert len(re.findall(r"```json\n", body(name))) == 1, name

    def test_no_type_guide_tells_the_composer_to_leave_titles_or_labels_off(self) -> None:
        # Axis titles and data labels work on scatter since stage 1b; these two sentences
        # steered a composer away from them.
        for path in sorted(GUIDES_DIR.glob("chart-*.md")):
            text = path.read_text(encoding="utf-8")
            for phrase in ("carry no titles", "carry no labels", "read for every type"):
                assert phrase not in text, (path.stem, phrase)

    def test_the_media_guide_keeps_no_chart_field(self, metas) -> None:
        from sdpm.engine.schema.chart_model import STYLE_KEYS

        media = body("slide-json-media")
        assert _section(media, "## chart").strip() == 'Native PPTX charts: `read_guides(["slide-json-chart"])`'
        assert "chart" not in metas["slide-json-media"]["description"].split("It locates")[0]
        for field in ("chartType", "dataLabels", "gapWidth", "holeSize", "series", *STYLE_KEYS):
            assert f"`{field}`" not in media and f'"{field}"' not in media, field


class TestHumanReviewChecklist:
    """The checklist is itself checked: a row with a missing field helps nobody."""

    def test_it_covers_every_rewritten_or_authored_guide(self) -> None:
        # storytelling-vocabulary is not in this list: this PR adds its `tags` line and
        # changes no word of its body, so there is nothing for a person to read against.
        assert sorted(HUMAN_REVIEW) == [
            "source-material-guide",
            "verify",
            "writing-a-guide",
            "writing-ja",
        ]

    @pytest.mark.parametrize("name", sorted(HUMAN_REVIEW))
    def test_each_row_names_a_reviewer_a_criterion_a_pass_condition_and_a_receipt(self, name) -> None:
        row = HUMAN_REVIEW[name]
        assert sorted(row) == ["criterion", "passes_when", "receipt", "reviewer"]
        assert [k for k, v in row.items() if not v.strip()] == []
        assert row["receipt"] == "notes.md ## Code Review Ledger"

    def test_every_reviewed_guide_is_a_bundled_guide(self) -> None:
        assert set(HUMAN_REVIEW) <= set(BUNDLED)


class TestTheCodeBlockRecipeUsesThePathTheToolReturns:
    """`slide-json-media` told the composer to write `"src": "code.json"`.

    `code_to_slide` writes `includes/<name>.json` and returns that as `include_path`, and
    upstream #715 then stated that an `include`'s `src` is relative to the deck folder — so the
    bare file name names nothing and the code block was simply absent from the built slide,
    with no error. The path is derived from the real call here rather than quoted, because a
    guide and a tool agreeing in two places is how they came apart in the first place.
    """

    def test_the_guide_shows_the_path_the_call_hands_back(self, tmp_path) -> None:
        from sdpm.tools import code_to_slide

        result = code_to_slide(deck_id=str(tmp_path), code="x = 1\n", name="code")
        assert "error" not in result, result
        section = body("slide-json-media").split("## code blocks")[1].split("\n## ")[0]
        assert f'"src": "{result["include_path"]}"' in section
        assert (tmp_path / result["include_path"]).is_file()

    def test_it_no_longer_spells_a_second_path(self) -> None:
        section = body("slide-json-media").split("## code blocks")[1].split("\n## ")[0]
        assert '"src": "code.json"' not in section
        assert "relative to the deck folder" in section

    def test_it_advertises_only_parameters_the_tool_takes(self) -> None:
        import inspect

        from sdpm.tools import code_to_slide

        section = body("slide-json-media").split("## code blocks")[1].split("\n## ")[0]
        taken = set(inspect.signature(code_to_slide).parameters)
        for named in re.findall(r"`([a-z_]+)`", section):
            if named in ("include_path", "include", "src", "dark", "light", "python",
                         "typescript", "go", "java", "yaml", "json"):
                continue
            assert named in taken, named
        # The CLI's own flags, which neither MCP surface exposes.
        for flag in ("--font-size", "--no-label", "--font-family", "-l"):
            assert flag not in section, flag


class TestTheFullSlideAreaRowIsTrueOnBothSurfaces:
    """`grid` once told every slide-JSON composer to pass a layout name to
    `analyze_template`, an argument only the local tool took, so a cloud composer had
    nowhere to get the top edge.

    Both tools now return every listed layout with its placeholders and take no `layout`,
    and `start_composing` hands the same analysis over as `template_analysis`.
    """

    def test_neither_tool_takes_layout(self) -> None:
        import inspect

        from sdpm.tools import analyze_template

        assert "layout" not in inspect.signature(analyze_template).parameters
        remote = (Path(__file__).parents[1] / "servers" / "remote" / "server.py").read_text(encoding="utf-8")
        signature = remote.split("def analyze_template(")[1].split(") -> ")[0]
        assert "template:" in signature and "deck_id:" in signature
        assert "layout" not in signature

    def test_the_row_points_at_the_placeholders_already_handed_over(self) -> None:
        row = [line for line in body("grid").splitlines()
               if line.startswith("| a slide-JSON composer |")]
        assert len(row) == 1, row
        text = row[0]
        assert "layout=" not in text
        for stated in ("template_analysis", "placeholders", "slide_size"):
            assert stated in text, stated
