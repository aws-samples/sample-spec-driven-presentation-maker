# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The Web UI's e2e tests (web-ui/e2e/speaker-view.spec.ts, narration.spec.ts) build their HTML
decks from the vendored reveal.js and copies of the engine's ``Reveal.initialize`` script and
narration player, since the e2e job has no Python. This keeps the copies the engine's own."""

from pathlib import Path

from sdpm.engine.html.assemble import _config_script
from sdpm.engine.html.narration import NARRATION_CSS, NARRATION_JS

FIXTURES = Path(__file__).resolve().parents[1] / "web-ui" / "e2e" / "fixtures"
FIXTURE = FIXTURES / "reveal-config.js"


def test_the_e2e_deck_starts_reveal_as_the_engine_does() -> None:
    assert FIXTURE.read_text(encoding="utf-8") == _config_script(1920, 1080) + "\n", (
        "regenerate web-ui/e2e/fixtures/reveal-config.js from sdpm.engine.html.assemble._config_script(1920, 1080)")


def test_the_e2e_narration_player_is_the_engines() -> None:
    assert (FIXTURES / "narration.js").read_text(encoding="utf-8") == NARRATION_JS + "\n", (
        "regenerate web-ui/e2e/fixtures/narration.js from sdpm.engine.html.narration.NARRATION_JS")
    assert (FIXTURES / "narration.css").read_text(encoding="utf-8") == NARRATION_CSS + "\n", (
        "regenerate web-ui/e2e/fixtures/narration.css from sdpm.engine.html.narration.NARRATION_CSS")
