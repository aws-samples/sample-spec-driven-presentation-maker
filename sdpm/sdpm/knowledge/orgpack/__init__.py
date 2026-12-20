# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Organisation packs: an organisation's styles, templates, themes and asset sources.

A pack is a folder (or a zip of one) with ``pack.yaml`` at its top, an optional
``policy.yaml`` that hides built-in or pack items and names defaults, and the items
themselves under ``assets/``, ``styles/``, ``templates/`` and ``themes/``. A pack can come
from outside the organisation and is installed by end users, so every file is read as
untrusted data.

A pack is checked in three modes: when it is installed, when it is read at start-up, and
when it is built for a cloud deployment. The rules live in this package, one module per
input: :mod:`.limits` (every size, count and name pattern), :mod:`.yaml_reader` (YAML
without anchors, aliases, tags or duplicate keys), :mod:`.meta` (the shape of
``pack.yaml`` and ``policy.yaml``), :mod:`.archive` (zip extraction), :mod:`.files` (the
files of a pack folder), :mod:`.styles` (style HTML) and :mod:`.templates` (pptx files).
"""
