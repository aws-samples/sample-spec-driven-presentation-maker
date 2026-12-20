# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""sdpm.knowledge — storage and retrieval of presentation knowledge.

Peer of :mod:`sdpm.engine`. Where the engine converts json <-> pptx,
knowledge answers "what should I know to build good slides":

- reference: guides, workflows, examples (markdown knowledge base)
- assets:    icon/image search across bundled and user-local sources
- themes:    colour themes as data: format, derivation, checks, generated stylesheets
- layers:    one shape for built-in, organisation and user items: precedence, policy, reserved names
- orgpack:   the organisation pack: format, checks and build
"""
