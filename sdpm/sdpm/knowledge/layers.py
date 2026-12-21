# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Library layers: built-in, organisation and user items in one shape.

A style, template, theme or asset source comes from one of three layers: ``builtin``
(bundled with sdpm), ``org`` (the organisation's pack) and ``user`` (the user's own; an
asset source the user placed or configured by hand, kind ``external``, ranks with it).
When one name is present in two or more layers, the higher layer wins: user over org
over builtin. That precedence only resolves one name present in several layers; it never
orders search results.

The organisation's policy hides built-in or organisation items and names a default
style, template and theme. A user's own item is never hidden.

Pure functions: callers load the items (and the policy) and pass them in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping, Optional, Sequence

#: The layers, from low to high.
LAYERS = ("builtin", "org", "user")
#: Each layer's rank; a higher rank wins on a name present in several layers.
RANK = {"builtin": 0, "org": 1, "user": 2}
#: Kinds of library item the policy hides and names a default for.
ITEM_KINDS = ("styles", "templates", "themes")
#: The order a style listing groups its rows by kind: the user's first.
STYLE_ORDER = ("user", "org", "builtin")
#: The order a template listing groups its rows by kind: the built-ins first.
TEMPLATE_ORDER = ("builtin", "org", "user")

#: The policy field that names each item kind's default.
_DEFAULT_FIELD = {"styles": "default_style", "templates": "default_template", "themes": "default_theme"}
#: The keys of :attr:`Policy.hidden`.
_HIDDEN_KEYS = (*ITEM_KINDS, "assetSources", "assets")
#: Kinds the policy can hide.
_HIDEABLE = ("builtin", "org")


def rank(kind: str) -> int:
    """The rank of ``kind``; ``external`` (a source the user placed by hand) ranks as ``user``.

    Raises ValueError for any other kind.
    """
    if kind == "external":
        return RANK["user"]
    if kind not in RANK:
        raise ValueError(f"unknown layer kind: {kind!r}")
    return RANK[kind]


def _empty_hidden() -> Mapping[str, frozenset[str]]:
    return {key: frozenset() for key in _HIDDEN_KEYS}


@dataclass(frozen=True)
class Policy:
    """The organisation's policy: hidden names per item kind and the default of each.

    ``hidden`` has the keys ``styles``, ``templates``, ``themes`` (item names),
    ``assetSources`` (source names) and ``assets`` (``<source>/<key>``).
    """

    hidden: Mapping[str, frozenset[str]] = field(default_factory=_empty_hidden)
    default_style: Optional[str] = None
    default_template: Optional[str] = None
    default_theme: Optional[str] = None


#: No hidden names and no defaults.
EMPTY_POLICY = Policy()


def compose(items: Iterable[dict], order: Optional[Sequence[str]] = None) -> list[dict]:
    """One row per ``item["name"]``: the item of the highest-ranked ``kind``, sorted by name.

    With ``order`` (:data:`STYLE_ORDER`, :data:`TEMPLATE_ORDER`) the rows are grouped by
    kind in that order, each group by name. The winner is a copy; it carries ``shadows``
    (the kinds of the items it beat, from high to low) only when something lost. Items of
    the same rank keep the first. The input items are not changed.
    """
    groups: dict[str, list[dict]] = {}
    for item in items:
        groups.setdefault(item["name"], []).append(item)
    rows = []
    for name in sorted(groups):
        ranked = sorted(groups[name], key=lambda i: -rank(i["kind"]))
        winner = dict(ranked[0])
        if len(ranked) > 1:
            winner["shadows"] = [i["kind"] for i in ranked[1:]]
        rows.append(winner)
    if order is not None:
        rows.sort(key=lambda row: order.index(row["kind"]))
    return rows


def apply_policy(items: Iterable[dict], policy: Policy, item_kind: str) -> list[dict]:
    """``items`` of ``item_kind`` with ``policy`` applied.

    Rows of kind ``builtin`` or ``org`` whose name ``policy.hidden[item_kind]`` holds are
    dropped (a user row is never dropped). The row named by the item kind's default is a
    copy marked ``default: True`` and comes first; the order is otherwise kept.
    """
    if item_kind not in _DEFAULT_FIELD:
        raise ValueError(f"unknown item kind: {item_kind!r}")
    hidden = policy.hidden.get(item_kind, frozenset())
    default = getattr(policy, _DEFAULT_FIELD[item_kind])
    kept = [i for i in items if not (i["kind"] in _HIDEABLE and i["name"] in hidden)]
    first, rest = [], []
    for item in kept:
        if default is not None and item["name"] == default and not first:
            first.append({**item, "default": True})
        else:
            rest.append(item)
    return first + rest


def reserved_names(org_names: Iterable[str], item_kind: str) -> frozenset[str]:
    """The names of ``item_kind`` a user cannot give their own item: the organisation's."""
    return frozenset(org_names)


def name_refusal(name: str, item_kind: str, org_names: Iterable[str]) -> Optional[str]:
    """Why a user's ``item_kind`` cannot be named ``name``, or None when it can.

    Names are compared casefolded: on a case-insensitive filesystem a case variant would
    be the same file name and shadow the organisation's item.
    """
    if name.casefold() in {n.casefold() for n in reserved_names(org_names, item_kind)}:
        return f"{name} is used by your organisation"
    return None


def winning_sources(entries: Iterable[dict]) -> list[dict]:
    """The asset entries of the highest-ranked ``_kind`` within each ``_source``, order kept.

    ``user`` and ``external`` rank the same, so both stay.
    """
    entries = list(entries)
    best: dict[str, int] = {}
    for entry in entries:
        source = entry["_source"]
        best[source] = max(best.get(source, -1), rank(entry["_kind"]))
    return [e for e in entries if rank(e["_kind"]) == best[e["_source"]]]


def drop_hidden_assets(entries: Iterable[dict], policy: Policy) -> list[dict]:
    """The asset entries ``policy`` does not hide.

    An entry of ``_kind`` ``builtin`` or ``org`` is hidden when its ``_source`` is in
    ``hidden["assetSources"]`` or ``<_source>/<_key>`` is in ``hidden["assets"]``.
    """
    sources = policy.hidden.get("assetSources", frozenset())
    keys = policy.hidden.get("assets", frozenset())
    return [
        e for e in entries
        if not (e["_kind"] in _HIDEABLE and (e["_source"] in sources or f"{e['_source']}/{e['_key']}" in keys))
    ]


def template_description(note: Optional[str], pack_description: Optional[str]) -> str:
    """A template's description: its own note when it has one, else the pack's (or "")."""
    if note and note.strip():
        return note
    return pack_description or ""
