# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Colour themes as data (``sdpm.knowledge.themes``): the format, the derivation, the checks.

A theme file holds colour values and a name. These tests hold what a reader of one relies
on: a bundled theme can be used in both brightnesses, a theme that cannot is refused with a
reason that names the pair and both numbers, nothing that is not a colour gets in, and what
is written out is written from numbers.
"""

from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from sdpm.knowledge import themes
from sdpm.knowledge.themes import colour
from sdpm.knowledge.themes.__main__ import main
from sdpm.knowledge.themes.derive import HERE_TINT, MEANING, TRANSLUCENT, WORD_TINTS, shape_grounds, word_grounds

ROOT = Path(__file__).resolve().parents[1]
BUILTIN_DIR = ROOT / "sdpm" / "sdpm" / "knowledge" / "themes" / "builtin"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "themes"

# What a generated stylesheet may hold as a value.
WRITTEN = re.compile(r"#[0-9a-f]{6}([0-9a-f]{2})?|oklch\(\d(\.\d{1,4})? \d(\.\d{1,4})? \d{1,3}(\.\d{1,3})?( / \d{1,2}(\.\d{1,2})?%)?\)")


def _minimal() -> dict:
    return json.loads((FIXTURES / "minimal.json").read_text(encoding="utf-8"))


def _refusal(data: object) -> tuple[str, ...]:
    with pytest.raises(themes.ThemeRefused) as refused:
        themes.load(data, kind="user")
    return refused.value.reasons


# --- the bundled themes ---------------------------------------------------------------------


def test_the_bundled_themes_are_the_listed_ones() -> None:
    assert [theme.id for theme in themes.builtin()] == list(themes.BUILTIN)
    assert sorted(path.stem for path in BUILTIN_DIR.glob("*.json")) == sorted(themes.BUILTIN)
    assert themes.DEFAULT in themes.BUILTIN
    assert all(theme.kind == "builtin" and not theme.notices for theme in themes.builtin())


def test_the_package_carries_the_bundled_themes() -> None:
    project = tomllib.loads((ROOT / "sdpm" / "pyproject.toml").read_text(encoding="utf-8"))
    assert "builtin/*.json" in project["tool"]["setuptools"]["package-data"]["sdpm.knowledge.themes"]


@pytest.mark.parametrize("brightness", themes.BRIGHTNESSES)
@pytest.mark.parametrize("theme_id", themes.BUILTIN)
def test_a_bundled_theme_passes_every_check(theme_id: str, brightness: str) -> None:
    report = themes.check(themes.load(BUILTIN_DIR / f"{theme_id}.json"))
    rows = [row for row in report.rows if row.brightness == brightness]
    assert len(rows) == 257
    assert [row.sentence() for row in rows if not row.ok] == []


# --- a theme that cannot be used is refused, with the pair and both numbers ------------------


@pytest.mark.parametrize(("fixture", "reason"), [
    ("pale-supporting-text", "dark: foreground-muted on background is 3.73:1, needs 4.5:1"),
    ("here-is-agent-visual", "dark: here is too close to agent-visual: OKLab distance 0.000, needs 0.10"),
    ("error-on-here", "dark: here is too close to danger: OKLab distance 0.026, needs 0.10"),
    # Words whose colour only `overrides` can set apart from the main text.
    ("dim-overridden-words", "dark: card-foreground on card is 2.18:1, needs 4.5:1"),
    ("dim-overridden-words", "dark: popover-foreground on popover is 1.99:1, needs 4.5:1"),
    ("dim-overridden-words", "dark: accent-foreground on accent is 2.08:1, needs 4.5:1"),
    # An agent colour drawn as small words is measured as words, on the tint under them.
    ("agent-words-too-faint", "dark: agent-content-text on foreground 6% over card is 3.51:1, needs 4.5:1"),
    ("agent-words-too-faint", "dark: agent-data-text on agent-data 16% over hearing-option is 2.97:1, needs 4.5:1"),
    ("agent-words-too-faint",
     "dark: agent-data-text on agent-data 16% over a chosen hearing-option is 2.58:1, needs 4.5:1"),
    # "Here" drawn as the words of a soft button is measured on the strongest tint of "here" under them.
    ("here-words-too-faint", "dark: here-text on here 30% over card is 2.50:1, needs 4.5:1"),
    ("here-words-too-faint", "dark: here-text on here-soft over popover is 3.52:1, needs 4.5:1"),
    # A tint stated at full strength is the ground of what is drawn on it.
    ("strong-tints", "dark: foreground on neutral-soft over background is 1.00:1, needs 4.5:1"),
    ("strong-tints", "dark: foreground on here-soft over card is 1.06:1, needs 4.5:1"),
    ("strong-tints", "dark: nav-foreground on nav-hover over nav is 1.00:1, needs 4.5:1"),
    ("strong-tints", "dark: here on here-soft over background is 1.00:1, needs 3.0:1"),
    ("strong-tints", "dark: nav-here on nav-here-soft over nav is 1.00:1, needs 3.0:1"),
    ("strong-tints", "dark: here-text on here 30% over background is 2.80:1, needs 4.5:1"),
    # A raised surface is a ground words are read on.
    ("strong-tints", "dark: foreground on background-raised is 1.00:1, needs 4.5:1"),
    # A hairline the colour of the surface under it disappears.
    ("invisible-lines", "dark: border on background is 1.00:1, needs 1.1:1"),
    ("invisible-lines", "dark: slide-edge on card is 1.01:1, needs 1.1:1"),
])
def test_a_theme_short_of_a_check_is_refused_with_the_pair_and_both_numbers(fixture: str, reason: str) -> None:
    report = themes.check(themes.load(FIXTURES / f"{fixture}.json", kind="user"))
    assert not report.ok
    assert reason in report.failures
    # The light half of each fixture is sound: a reason names the brightness it is about.
    assert all(failure.startswith("dark: ") for failure in report.failures)


def test_a_value_just_under_the_bar_does_not_read_as_the_bar() -> None:
    row = themes.Row("light", "contrast", "here", "card", 4.4999, themes.TEXT)
    assert not row.ok
    assert row.sentence() == "light: here on card is 4.49:1, needs 4.5:1"


# --- only colours get in ---------------------------------------------------------------------


@pytest.mark.parametrize("value", [
    "var(--x)",
    "url(https://example.com/x)",
    "red; background: url(x)",
    "oklch(0.5 0.1 20)}",
    "oklch(0.5 0.1 20)\n",
    "oklch(0.5\n0.1 20)",
    "oklch(0.5 0.1 20 30)",
    "oklch(0.5 0.1 20 / 50%)",   # translucent: only `line` and `overrides` may be
    "#11223344",
    "#fff",
    "rgb(1 2 3)",
    "red",
    "oklch(1.2 0.1 20)",
    "oklch(0.5 0.9 20)",
    "oklch(0.5 0.1 400)",
    "oklch(5e-1 0.1 20)",
    "oklch(\u0660.\u0665 0.1 20)",   # digits that are not ASCII
    " oklch(0.5 0.1 20)",
    "",
    5,
    None,
    ["oklch(0.5 0.1 20)"],
])
def test_a_value_that_is_not_a_colour_is_refused(value: object) -> None:
    data = _minimal()
    data["dark"]["here"] = value
    reasons = _refusal(data)
    assert len(reasons) == 1 and reasons[0].startswith("dark.here: ")
    assert reasons[0].isprintable()


@pytest.mark.parametrize("where", ["overrides", "agents", "chapters"])
def test_a_value_that_is_not_a_colour_is_refused_wherever_it_is(where: str) -> None:
    data = _minimal()
    bad = "var(--x)"
    data["light"][where] = {"overrides": {"here": bad}, "agents": {"data": bad},
                            "chapters": ["#112233"] * 5 + [bad]}[where]
    reasons = _refusal(data)
    assert len(reasons) == 1 and reasons[0].startswith(f"light.{where}")


def test_translucent_colours_are_for_line_and_for_tints_and_hairlines() -> None:
    data = _minimal()
    data["dark"]["line"] = "oklch(1 0 0 / 50%)"
    data["dark"]["overrides"] = {"border": "#ffffff20", "ring": "oklch(0.65 0 0 / 40%)"}
    dark = themes.derive(themes.load(data, kind="user"), "dark")
    assert dark["overlay"].css() == "oklch(1 0 0 / 50%)"
    assert dark["border"].css() == "#ffffff20"
    assert dark["ring"].css() == "oklch(0.65 0 0 / 40%)"


@pytest.mark.parametrize("token", sorted(set(themes.TOKENS) - TRANSLUCENT))
def test_a_ground_a_word_and_an_icon_may_not_be_translucent(token: str) -> None:
    """A ground that lets the page through would be measured as a colour no screen shows."""
    data = _minimal()
    data["light"]["overrides"] = {token: "#ffffff00"}
    assert _refusal(data) == (f'light.overrides.{token}: "#ffffff00" may not be translucent',)
    data["light"]["overrides"] = {token: "oklch(0.2 0.02 255 / 90%)"}
    assert _refusal(data) == (f'light.overrides.{token}: "oklch(0.2 0.02 255 / 90%)" may not be translucent',)


def test_every_surface_the_checks_measure_on_is_opaque() -> None:
    rows = themes.check(themes.load(_minimal(), kind="user")).rows
    assert rows and not {row.against for row in rows} & TRANSLUCENT
    # A translucent token is measured only as a hairline, laid over the surface under it.
    assert {row.required for row in rows if row.token in TRANSLUCENT} == {themes.HAIRLINE}
    for theme in themes.builtin():
        for brightness in themes.BRIGHTNESSES:
            tokens = themes.derive(theme, brightness)
            assert {name for name, value in tokens.items() if value.alpha < 1} <= TRANSLUCENT


def _set(path: str, value: object):
    def change(data: dict) -> None:
        *parents, last = path.split(".")
        for key in parents:
            data = data[key]
        data[last] = value
    return change


def _drop(path: str):
    def change(data: dict) -> None:
        *parents, last = path.split(".")
        for key in parents:
            data = data[key]
        del data[last]
    return change


@pytest.mark.parametrize(("change", "reason"), [
    (_set("name", "x" * 41), "name: is longer than 40 characters or holds a control character"),
    (_set("name", "two\nlines"), "name: is longer than 40 characters or holds a control character"),
    (_set("name", "  "), "name: is missing"),
    (_drop("name"), "name: is missing"),
    (_set("id", "Ink"), "id: is not a lower-case letter followed by up to 31 of a-z, 0-9 and -"),
    (_set("id", "9lives"), "id: is not a lower-case letter followed by up to 31 of a-z, 0-9 and -"),
    (_set("id", "a" * 33), "id: is not a lower-case letter followed by up to 31 of a-z, 0-9 and -"),
    (_set("id", 'x"] { color: red'), "id: is not a lower-case letter followed by up to 31 of a-z, 0-9 and -"),
    (_set("dark.glow", "#112233"), "dark.glow: is not a role of format 1"),
    (_set("light.agents", {"robot": "#112233"}), "light.agents.robot: is not an agent (layout, content, visual, data, decorator)"),
    (_set("css", ":root{}"), "css: is not a key of format 1"),
    (_drop("dark.ground"), "dark.ground: is required"),
    (_drop("light"), "light: is missing or not an object"),
    (_set("dark", "oklch(0.2 0 0)"), "dark: is missing or not an object"),
    (_set("dark.chapters", ["#112233"] * 5), "dark.chapters: is not a list of 6 colours"),
    (_set("dark.chapters", "#112233"), "dark.chapters: is not a list of 6 colours"),
    (_set("dark.overrides", ["#112233"]), "dark.overrides: is not an object"),
    (_set("format", 2), "format: this version reads format 1 and earlier; the file is format 2"),
    (_set("format", "1"), "format: is not a whole number from 1"),
    (_set("format", True), "format: is not a whole number from 1"),
    (_set("format", 0), "format: is not a whole number from 1"),
    (_drop("format"), "format: is not a whole number from 1"),
])
def test_a_file_that_is_not_a_theme_is_refused_with_the_reason(change, reason: str) -> None:
    data = copy.deepcopy(_minimal())
    change(data)
    assert _refusal(data) == (reason,)


def test_every_reason_is_given_at_once() -> None:
    data = _minimal()
    data["id"] = "Not An Id"
    del data["dark"]["text"]
    data["light"]["here"] = "var(--x)"
    assert len(_refusal(data)) == 3


@pytest.mark.parametrize(("source", "reason"), [
    ("{", "the file is not JSON"),
    (b"\xff\xfe", "the file is not JSON"),
    ("[]", "the file is not a JSON object"),
    (json.dumps({**json.loads((FIXTURES / "minimal.json").read_text(encoding="utf-8")), "name": "x" * 33000}),
     "the file is larger than 32 KB"),
])
def test_text_that_is_not_a_theme_file_is_refused(source: str | bytes, reason: str) -> None:
    assert _refusal(source) == (reason,)


def test_a_file_that_is_too_large_or_missing_is_refused(tmp_path: Path) -> None:
    large = tmp_path / "large.json"
    large.write_text(" " * (32 * 1024) + json.dumps(_minimal()), encoding="utf-8")
    assert _refusal(large) == ("the file is larger than 32 KB",)
    assert _refusal(tmp_path / "none.json")[0].startswith("cannot read none.json")


# --- derivation ------------------------------------------------------------------------------


def test_there_are_75_tokens_each_once() -> None:
    assert len(themes.TOKENS) == 75 == len(set(themes.TOKENS))


@pytest.mark.parametrize("brightness", themes.BRIGHTNESSES)
def test_three_roles_give_every_token_and_a_theme_that_can_be_used(brightness: str) -> None:
    theme = themes.load(FIXTURES / "minimal.json", kind="user")
    assert set(theme.roles(brightness).colours) == {"ground", "text", "here"}
    tokens = themes.derive(theme, brightness)
    assert tuple(tokens) == themes.TOKENS
    for name, value in tokens.items():
        written = value.css()
        assert WRITTEN.fullmatch(written), f"{name}: {written}"
        # What is written is accepted back and says the same colour.
        assert colour.parse(written, alpha=True).css() == written
    assert themes.check(theme).ok


@pytest.mark.parametrize("brightness", themes.BRIGHTNESSES)
def test_agent_words_follow_what_a_theme_overrides(brightness: str) -> None:
    """A theme written before the ``agent-*-text`` tokens states none of them. Its words are
    made readable on the grounds and the agent colours it does state, overrides included."""
    data = _minimal()
    # Agent colours that pass as shapes (3:1) and are short as words, on rows of the theme's own.
    data["dark"]["overrides"] = {"agent-content": "oklch(0.6 0.13 170)", "agent-data": "oklch(0.6 0.14 75)",
                                 "hearing-option": "oklch(0.3 0.02 255)"}
    data["light"]["overrides"] = {"agent-content": "oklch(0.6 0.13 170)", "agent-data": "oklch(0.6 0.14 75)",
                                  "hearing-option": "oklch(0.9 0.01 255)"}
    theme = themes.load(data, kind="user")
    tokens = themes.derive(theme, brightness)
    for words, agent in (("agent-content-text", "agent-content"), ("agent-data-text", "agent-data")):
        assert tokens[words] != tokens[agent]
        assert tokens[words].h == pytest.approx(tokens[agent].h, abs=0.5)
        for ground in word_grounds(tokens, brightness)[words].values():
            assert colour.contrast(tokens[agent], ground) < themes.TEXT <= colour.contrast(tokens[words], ground)
    assert themes.check(theme).ok


@pytest.mark.parametrize("brightness", themes.BRIGHTNESSES)
def test_here_as_words_follows_what_a_theme_states(brightness: str) -> None:
    """A theme states no ``here-text``. With a "here" that has a hue, the words of a soft button
    are that hue at a lightness that reads from the bare ground to the strongest tint of "here";
    where "here" is the text colour (Monochrome) the words are "here" itself."""
    tokens = themes.derive(themes.load(BUILTIN_DIR / "ink.json"), brightness)
    grounds = word_grounds(tokens, brightness)["here-text"]
    strongest = tokens["here"].with_alpha(HERE_TINT).over(tokens["card"])
    assert grounds[f"here {HERE_TINT:.0%} over card"] == strongest
    assert colour.contrast(tokens["here"], strongest) < themes.TEXT
    assert tokens["here-text"] != tokens["here"]
    assert tokens["here-text"].h == pytest.approx(tokens["here"].h, abs=0.5)
    assert all(colour.contrast(tokens["here-text"], ground) >= themes.TEXT for ground in grounds.values())
    # A weaker tint is between the bare ground and the strongest one, and so is its contrast.
    for share in (0.06, 0.15, 0.20):
        weaker = tokens["here"].with_alpha(share).over(tokens["card"])
        assert colour.contrast(tokens["here-text"], weaker) >= colour.contrast(tokens["here-text"], strongest)

    mono = themes.derive(themes.load(BUILTIN_DIR / "mono.json"), brightness)
    assert mono["here-text"] == mono["here"] == mono["foreground"]


@pytest.mark.parametrize("brightness", themes.BRIGHTNESSES)
def test_here_as_words_follows_an_overridden_tint(brightness: str) -> None:
    """Derived after the overrides: a theme that states a stronger ``here-soft`` still gets words
    that read on it."""
    data = _minimal()
    data[brightness]["here"] = {"dark": "oklch(0.78 0.12 200)", "light": "oklch(0.5 0.1 200)"}[brightness]
    plain = themes.derive(themes.load(data, kind="user"), brightness)
    data[brightness]["overrides"] = {"here-soft": plain["here"].with_alpha(0.45).css()}
    tokens = themes.derive(themes.load(data, kind="user"), brightness)
    soft = [ground for label, ground in word_grounds(tokens, brightness)["here-text"].items() if "here-soft" in label]
    assert any(colour.contrast(plain["here-text"], ground) < themes.TEXT for ground in soft)
    assert all(colour.contrast(tokens["here-text"], ground) >= themes.TEXT for ground in soft)


STATUS_WORDS = ("danger-text", "warning-text", "success-text", "info-text")


@pytest.mark.parametrize("brightness", themes.BRIGHTNESSES)
@pytest.mark.parametrize("theme_id", themes.BUILTIN)
def test_status_words_read_on_the_strongest_tint_of_their_own_colour(theme_id: str, brightness: str) -> None:
    """An error toast, a destructive button under the pointer, a notice, a "public" badge: a
    status's words on a tint of its colour, from the bare surface to the strongest tint in use."""
    tokens = themes.derive(themes.load(BUILTIN_DIR / f"{theme_id}.json"), brightness)
    for words in STATUS_WORDS:
        grounds = word_grounds(tokens, brightness)[words]
        for tint, share in WORD_TINTS[words].items():
            for surface in ("background", "card", "background-panel", "popover"):
                laid = grounds[f"{tint} {share:.0%} over {surface}"]
                assert laid == tokens[tint].with_alpha(share).over(tokens[surface])
        assert all(colour.contrast(tokens[words], ground) >= themes.TEXT for ground in grounds.values())
    report = themes.check(themes.load(BUILTIN_DIR / f"{theme_id}.json"))
    measured = {(row.token, row.against) for row in report.rows if row.brightness == brightness}
    assert ("danger-text", "danger 25% over popover") in measured
    assert ("danger-text", "danger-text 10% over card") in measured
    assert ("info-text", "info 10% over background-panel") in measured


@pytest.mark.parametrize("brightness", themes.BRIGHTNESSES)
def test_stated_status_words_that_read_only_on_the_bare_surface_are_refused(brightness: str) -> None:
    """Monochrome's red before the status words were measured on their tints: readable on the
    surfaces, short on the tint of the error fill."""
    data = json.loads((BUILTIN_DIR / "mono.json").read_text(encoding="utf-8"))
    data[brightness]["overrides"]["danger-text"] = {"dark": "oklch(0.65 0.2 25)", "light": "oklch(0.55 0.2 25)"}[brightness]
    theme = themes.load(data, kind="user")
    short = [row for row in themes.check(theme).rows if not row.ok]
    assert short and all(row.brightness == brightness and row.token == "danger-text" for row in short)
    assert any(row.against == "danger 25% over popover" for row in short)
    tokens = themes.derive(theme, brightness)
    for surface in ("background", "card", "background-panel"):
        assert colour.contrast(tokens["danger-text"], tokens[surface]) >= themes.TEXT


@pytest.mark.parametrize("brightness", themes.BRIGHTNESSES)
def test_here_as_words_reads_on_the_rows_a_soft_button_can_sit_on(brightness: str) -> None:
    """``accent`` (a selected row of a menu) and ``background-hover`` are grounds too, bare,
    under the strongest tint of "here" and under ``here-soft``."""
    tokens = themes.derive(themes.load(BUILTIN_DIR / "violet.json"), brightness)
    grounds = word_grounds(tokens, brightness)["here-text"]
    for row in ("accent", "background-hover"):
        assert grounds[row] == tokens[row]
        assert grounds[f"here {HERE_TINT:.0%} over {row}"] == tokens["here"].with_alpha(HERE_TINT).over(tokens[row])
        assert grounds[f"here-soft over {row}"] == tokens["here-soft"].over(tokens[row])
    assert all(colour.contrast(tokens["here-text"], ground) >= themes.TEXT for ground in grounds.values())


@pytest.mark.parametrize("theme_id", themes.BUILTIN)
def test_here_as_words_is_apart_from_every_meaning(theme_id: str) -> None:
    theme = themes.load(BUILTIN_DIR / f"{theme_id}.json")
    for brightness in themes.BRIGHTNESSES:
        tokens = themes.derive(theme, brightness)
        assert min(colour.distance(tokens["here-text"], tokens[name]) for name in MEANING) >= themes.APART
    rows = [row for row in themes.check(theme).rows if row.kind == "apart" and row.token == "here-text"]
    assert len(rows) == 2 * len(MEANING)


def test_here_as_words_too_close_to_a_meaning_is_moved_or_refused() -> None:
    """Gruvbox-inspired's dark "here" made readable on its tint lands near the comment yellow;
    the derivation moves it on, lighter. Stated by the theme at that colour, it is refused."""
    data = json.loads((BUILTIN_DIR / "gruvbox.json").read_text(encoding="utf-8"))
    tokens = themes.derive(themes.load(data), "dark")
    assert tokens["here-text"].h == pytest.approx(tokens["here"].h, abs=0.5)
    assert colour.distance(tokens["here-text"], tokens["human"]) >= themes.APART
    data["dark"]["overrides"] = {"here-text": "#ffbf99"}
    reasons = themes.check(themes.load(data, kind="user")).failures
    assert "dark: here-text is too close to human: OKLab distance 0.097, needs 0.10" in reasons


def test_a_tint_is_measured_as_the_ground_it_makes() -> None:
    """Every ground a word or an icon is measured on over a tint is opaque: the tint laid over
    a surface, never the tint alone."""
    for theme in themes.builtin():
        for brightness in themes.BRIGHTNESSES:
            tokens = themes.derive(theme, brightness)
            laid = [*word_grounds(tokens, brightness).values(), *shape_grounds(tokens).values()]
            assert all(ground.alpha == 1 for grounds in laid for ground in grounds.values())
    drawn_on = {"here-soft", "neutral-soft", "nav-hover", "nav-here-soft"}
    against = {row.against for row in themes.check(themes.load(_minimal(), kind="user")).rows}
    assert all(any(label.startswith(f"{tint} over ") for label in against) for tint in drawn_on)


@pytest.mark.parametrize("theme_id", themes.BUILTIN)
def test_the_same_theme_always_gives_the_same_tokens(theme_id: str) -> None:
    path = BUILTIN_DIR / f"{theme_id}.json"
    first, second = themes.load(path), themes.load(path)
    for brightness in themes.BRIGHTNESSES:
        assert themes.derive(first, brightness) == themes.derive(second, brightness)


def test_an_override_this_version_does_not_know_is_skipped_with_a_notice() -> None:
    theme = themes.load(FIXTURES / "unknown-override.json", kind="user")
    assert theme.notices == ("dark.overrides.brand: is not a token this version draws with; skipped",)
    dark = themes.derive(theme, "dark")
    assert "brand" not in dark
    assert dark["nav-hover"].css() == "oklch(1 0 0 / 10%)"   # the one it knows is applied
    report = themes.check(theme)
    assert report.ok and report.notices == theme.notices


@pytest.mark.parametrize(("stated", "written"), [
    ("#FFAA00", "#ffaa00"),
    ("oklch(63.7% 0.237 25.331)", "oklch(0.637 0.237 25.331)"),
    ("oklch(0.50 0.20 330)", "oklch(0.5 0.2 330)"),
    ("oklch( 0.5  .1 20 )", "oklch(0.5 0.1 20)"),
    ("oklch(0.95 0 123)", "oklch(0.95 0 0)"),
])
def test_a_colour_is_written_from_its_numbers(stated: str, written: str) -> None:
    data = _minimal()
    data["dark"]["overrides"] = {"here": stated}
    assert themes.derive(themes.load(data, kind="user"), "dark")["here"].css() == written


# --- the maths -------------------------------------------------------------------------------


def test_contrast_is_wcag_2() -> None:
    black, white = colour.parse("#000000"), colour.parse("#ffffff")
    assert colour.contrast(white, black) == pytest.approx(21.0, abs=1e-6)
    assert colour.contrast(black, white) == pytest.approx(21.0, abs=1e-6)
    assert colour.contrast(colour.parse("#767676"), white) == pytest.approx(4.54, abs=0.01)
    # A translucent colour is measured as it shows on its ground.
    half = colour.parse("#00000080", alpha=True)
    assert colour.contrast(half, white) == pytest.approx(colour.contrast(half.over(white), white))
    assert half.over(white).hex() == "#7f7f7f"


@pytest.mark.parametrize("value", ["#000000", "#ffffff", "#fe8019", "#0c1521", "#7138cc"])
def test_a_hex_colour_comes_back_as_it_went_in(value: str) -> None:
    assert colour.parse(value).css() == value
    assert colour.parse(value).quantised().hex() == value


def test_lightness_alone_is_moved_to_reach_a_contrast() -> None:
    ground = colour.parse("oklch(0.2 0.02 255)")
    dim = colour.parse("oklch(0.4 0.1 30)")
    moved = colour.lightness_for(dim, [ground], 4.6)
    assert colour.contrast(moved, ground) == pytest.approx(4.6, abs=0.01)
    assert moved.h == pytest.approx(dim.h, abs=0.01) and moved.L > dim.L
    bright = colour.parse("oklch(0.9 0.1 30)")
    assert colour.lightness_for(bright, [ground], 4.6) is bright


# --- what is rendered ------------------------------------------------------------------------


def test_the_stylesheets_hold_every_token_twice_and_literal_values_only() -> None:
    bundled = themes.builtin()
    for css in (themes.tokens_css(bundled[0]), themes.themes_css(bundled[1:])):
        body = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        declared = re.findall(r"^  (--[\w-]+): (.+);$", body, flags=re.M)
        colours = [(name, value) for name, value in declared if name != "--font-ja"]
        assert all(WRITTEN.fullmatch(value) for _, value in colours)
        assert "var(" not in body and "color-mix(" not in body
        assert len(colours) % (2 * len(themes.TOKENS)) == 0
    assert themes.themes_css(bundled[1:]).count(":root[data-color-theme=") == len(bundled) - 1
    names = re.findall(r"^  --dark-([\w-]+):", themes.tokens_css(bundled[0]), flags=re.M)
    assert tuple(names) == themes.TOKENS


def test_the_list_of_themes_is_values_only() -> None:
    listed = themes.manifest(themes.builtin(), themes.DEFAULT)
    assert listed["format"] == themes.FORMAT and listed["default"] == themes.DEFAULT
    # The tint ceilings the Web UI's tests read (colour-themes.test.ts), in percent.
    assert listed["wordTints"] == {words: {tint: round(share * 100) for tint, share in under.items()}
                                   for words, under in WORD_TINTS.items()}
    assert listed["wordTints"]["here-text"] == {"here": round(HERE_TINT * 100)}
    assert listed["tokens"] == list(themes.TOKENS)
    for entry, theme in zip(listed["themes"], themes.builtin(), strict=True):
        assert entry == themes.manifest_entry(theme)
    assert [entry["id"] for entry in listed["themes"]] == list(themes.BUILTIN)
    for entry in listed["themes"]:
        assert set(entry) == {"id", "name", "kind", "chrome", "swatch"} and entry["kind"] == "builtin"
        for brightness in themes.BRIGHTNESSES:
            assert set(entry["swatch"][brightness]) == {"ground", "nav", "surface", "text", "here"}
            for value in (entry["chrome"][brightness], *entry["swatch"][brightness].values()):
                assert re.fullmatch(r"#[0-9a-f]{6}", value)
            assert entry["chrome"][brightness] == entry["swatch"][brightness]["nav"]


def _declared(block: str) -> dict[str, dict[str, str]]:
    table: dict[str, dict[str, str]] = {"dark": {}, "light": {}}
    for brightness, name, value in re.findall(r"^  --(dark|light)-([\w-]+): (.+);$", block, flags=re.M):
        table[brightness][name] = value
    return table


def test_the_token_table_is_what_the_stylesheets_declare() -> None:
    bundled = themes.builtin()
    tokens_css = (ROOT / "web-ui" / "src" / "app" / "tokens.css").read_text(encoding="utf-8")
    assert themes.token_table(bundled[0]) == _declared(tokens_css)
    themes_css = (ROOT / "web-ui" / "src" / "app" / "themes.css").read_text(encoding="utf-8")
    for theme in bundled[1:]:
        block = re.search(rf':root\[data-color-theme="{re.escape(theme.id)}"\] \{{(.*?)\n\}}', themes_css, flags=re.S)
        assert block is not None
        table = themes.token_table(theme)
        assert table == _declared(block.group(1))
        assert all(list(table[brightness]) == list(themes.TOKENS) for brightness in themes.BRIGHTNESSES)


HAIRLINES = ("border", "border-hover", "input", "ring", "slide-edge", "nav-border")


@pytest.mark.parametrize("theme_id", themes.BUILTIN)
def test_a_bundled_theme_draws_every_hairline_visibly(theme_id: str) -> None:
    report = themes.check(themes.load(BUILTIN_DIR / f"{theme_id}.json"))
    rows = [row for row in report.rows if row.token in HAIRLINES and row.required == themes.HAIRLINE]
    assert {row.token for row in rows} == set(HAIRLINES)
    assert [row.sentence() for row in rows if not row.ok] == []


# --- the check command -----------------------------------------------------------------------


def test_the_command_passes_a_bundled_theme(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", str(BUILTIN_DIR / "ink.json")]) == 0
    assert capsys.readouterr().out == "ink.json: theme ink passes 514 checks\n"


def test_the_command_says_which_pair_is_short_and_by_how_much(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", str(FIXTURES / "pale-supporting-text.json")]) == 1
    out = capsys.readouterr().out
    assert "theme pale-supporting-text cannot be used" in out
    assert "  dark: foreground-muted on background is 3.73:1, needs 4.5:1\n" in out


def test_the_command_refuses_a_file_that_is_not_a_theme(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data = _minimal()
    data["dark"]["here"] = "var(--x)"
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert main(["check", str(path)]) == 1
    assert 'dark.here: "var(--x)" is not #rrggbb or oklch(L C H)' in capsys.readouterr().out


def test_the_command_passes_a_theme_with_a_notice_and_says_it(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", str(FIXTURES / "unknown-override.json")]) == 0
    assert "note: dark.overrides.brand: is not a token this version draws with; skipped" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [[], ["check"], ["build", "x.json"]])
def test_a_wrong_command_line_is_exit_2(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(argv)
    assert stopped.value.code == 2


def test_the_module_runs_as_a_command() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "sdpm.knowledge.themes", "check", str(FIXTURES / "here-is-agent-visual.json")],
        capture_output=True, text=True, check=False)
    assert done.returncode == 1
    assert "dark: here is too close to agent-visual: OKLab distance 0.000, needs 0.10" in done.stdout
