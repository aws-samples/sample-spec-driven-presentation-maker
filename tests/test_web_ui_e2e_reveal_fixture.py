# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The Web UI's speaker-view e2e test (web-ui/e2e/speaker-view.spec.ts) builds its HTML deck
from the vendored reveal.js and a copy of the engine's ``Reveal.initialize`` script, since the
e2e job has no Python. This keeps the copy the engine's own."""

from pathlib import Path

from sdpm.engine.html.assemble import _config_script

FIXTURE = Path(__file__).resolve().parents[1] / "web-ui" / "e2e" / "fixtures" / "reveal-config.js"


def test_the_e2e_deck_starts_reveal_as_the_engine_does() -> None:
    assert FIXTURE.read_text(encoding="utf-8") == _config_script(1920, 1080) + "\n", (
        "regenerate web-ui/e2e/fixtures/reveal-config.js from sdpm.engine.html.assemble._config_script(1920, 1080)")
