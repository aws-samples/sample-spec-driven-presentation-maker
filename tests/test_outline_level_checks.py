# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The sequence-level material in `storytelling-vocabulary`, and what it is not.

`verify` reads one slide at a time, so nothing checked the outline as a sequence. These
tests pin the two checks that fill that gap, the rule the opening owes, and the audience
assumption they rest on.

They also pin what was deliberately left out. The source is about giving a talk, and a deck
is as often read as presented: slide counts derived from a running time, pacing measured in
slides per minute and material held back for questions are all properties of a live
delivery, and `specs/brief.md` has no field saying which kind of deck this is, so a rule
conditioned on being presented would have nothing to read. A test for their absence is
worth more than a comment, because the next person with the same source will reach for them
again.
"""

from pathlib import Path

import pytest

GUIDE = Path(__file__).parents[1] / "sdpm" / "references" / "guides" / "storytelling-vocabulary.md"


@pytest.fixture(scope="module")
def text() -> str:
    return GUIDE.read_text(encoding="utf-8")


def section(text: str, heading: str) -> str:
    assert heading in text, heading
    return text.split(heading)[1].split("\n## ")[0]


def flat(text: str) -> str:
    """One line, so an assertion on a phrase does not depend on where the guide wraps."""
    return " ".join(text.split())


class TestTheSequenceIsChecked:
    def test_the_checks_come_after_the_backbones_and_before_the_slide_vocabulary(self, text: str) -> None:
        """They are read in the same sitting as the backbone, not as a guide of their own."""
        assert (
            text.index("## Presentation Structure")
            < text.index("## Check the outline against these, in this order")
            < text.index("## Narrative Technique")
        )

    def test_there_are_two_checks_and_the_brief_one_is_first(self, text: str) -> None:
        body = section(text, "## Check the outline against these, in this order")
        assert "1. **Is what the brief asked for in here?**" in body
        assert "2. **Does each slide follow from the one before it?**" in body
        assert "3. **" not in body, "a third check needs its own justification"

    def test_the_order_is_justified_rather_than_asserted(self, text: str) -> None:
        body = flat(section(text, "## Check the outline against these, in this order"))
        assert "a sequence that answers the wrong question is not improved by flowing well" in body

    def test_it_says_why_the_outline_is_where_this_is_cheap(self, text: str) -> None:
        body = section(text, "## Check the outline against these, in this order")
        assert "`verify` reads one slide at a time" in body

    def test_the_consistency_check_carries_the_rule_for_a_deliberate_reversal(self, text: str) -> None:
        body = section(text, "## Check the outline against these, in this order")
        assert "the immediately preceding slide alone" in body
        # The example is the point: the signal goes on the slide before the turn.
        assert "A is strong, but it has a problem → where A fails" in flat(body)

    def test_the_consistency_check_holds_for_a_reader_too(self, text: str) -> None:
        """Its reason differs by audience, and both are stated — the rule is the same."""
        body = section(text, "## Check the outline against these, in this order")
        body = flat(body)
        assert "already let go of" in body
        assert "could turn back but mostly will not" in body


class TestTheOpeningAndTheAudience:
    def test_the_opening_has_to_carry_the_point_on_its_own(self, text: str) -> None:
        body = flat(section(text, "## What the opening owes"))
        assert "carries the deck's point on its own" in body
        assert "circulated rather than presented" in body

    def test_the_audience_assumption_covers_both_listening_and_reading(self, text: str) -> None:
        body = section(text, "## Who you are writing for")
        assert "Someone listening" in body
        assert "Someone reading" in body
        assert "least attentive audience the brief admits" in body

    def test_the_assumption_says_what_the_cost_of_being_wrong_is(self, text: str) -> None:
        body = section(text, "## Who you are writing for")
        assert "at worst mildly" in body


class TestWhatIsDeliberatelyNotHere:
    @pytest.mark.parametrize(
        "absent",
        [
            "30 seconds",       # a per-slide floor measured in delivery time
            "1.5–3 min",        # slides derived from the running time
            "sawtooth",         # the difficulty curve of a talk
            "for questions",    # material held back for a Q&A that a read deck has not got
            "table of contents",
            "Thank you",
        ],
    )
    def test_no_rule_that_only_holds_for_a_live_delivery(self, text: str, absent: str) -> None:
        assert absent not in text, absent

    def test_it_does_not_trade_accuracy_for_concreteness(self, text: str) -> None:
        """The source prefers the specific and slightly imprecise. Not as a default here.

        A deck built from sdpm is as likely to carry a customer-facing number as a talk's
        illustration, and a guide every orchestrator may read cannot tell them apart.
        """
        assert "slightly imprecise" not in text

    def test_it_states_no_slide_count(self, text: str) -> None:
        # Deck length comes from the brief and the material; per-slide density comes from
        # the style. Neither is this guide's to fix.
        assert "How many slides" not in text


class TestTheSourceIsNamed:
    def test_the_guide_itself_names_where_this_came_from(self, text: str) -> None:
        """In the document, not only in the commit: its next reader has to be able to check it."""
        assert "Akimasa Morihata" in text
        assert "graco.c.u-tokyo.ac.jp" in text

    def test_the_citation_says_what_was_narrowed(self, text: str) -> None:
        assert "read as well as one that is presented" in flat(text)
