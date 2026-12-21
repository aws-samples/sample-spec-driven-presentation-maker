# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Hidden items: the built-in and organisation styles and templates a user chose not to see.

A user hides a built-in or organisation style or template they have no use for. A hidden
item is left out of every list the user or an agent chooses from; it can still be used by
name. Only built-in and organisation items can be hidden (a user's own item is deleted
instead), and the last item a user can still see cannot be hidden.

Pure functions: callers load the hidden names (locally from state.json, in the cloud
from DynamoDB) and pass them in.
"""

from __future__ import annotations

from typing import Iterable

#: Kinds of library item that can be hidden; also the keys of the stored record.
HIDDEN_KINDS = ("styles", "templates")
#: Layer kinds whose items a user can hide.
_HIDEABLE = ("builtin", "org")


def is_hidden(item: dict, hidden_names: Iterable[str]) -> bool:
    """Whether ``item`` is a built-in or organisation item whose name is in ``hidden_names``."""
    return item.get("kind", "builtin") in _HIDEABLE and item["name"] in set(hidden_names)


def mark_hidden(items: list[dict], hidden_names: Iterable[str]) -> list[dict]:
    """Every item, each with ``kind`` (default ``"builtin"``) and ``hidden: bool``.

    For the library pages, which show hidden items on request.
    """
    hidden = set(hidden_names)
    marked = []
    for item in items:
        tagged = {**item, "kind": item.get("kind", "builtin")}
        tagged["hidden"] = is_hidden(tagged, hidden)
        marked.append(tagged)
    return marked


def drop_hidden(items: list[dict], hidden_names: Iterable[str]) -> list[dict]:
    """The items that are not hidden, each with ``kind`` (default ``"builtin"``)."""
    hidden = set(hidden_names)
    return [
        {**item, "kind": item.get("kind", "builtin")}
        for item in items
        if not is_hidden(item, hidden)
    ]


def hide_error(items: list[dict], hidden_names: Iterable[str], name: str) -> str | None:
    """Why ``name`` cannot be hidden, or None when it can.

    ``items`` is every item of one kind (built-in, organisation and the user's own).
    """
    hidden = set(hidden_names)
    target = next((i for i in items if i["name"] == name), None)
    if target is None or target.get("kind", "builtin") not in _HIDEABLE:
        return "Only a built-in or organisation item can be hidden"
    if name in hidden:
        return None
    visible = [i for i in items if not is_hidden(i, hidden)]
    if [i["name"] for i in visible] == [name]:
        return "The last visible one cannot be hidden"
    return None


def updated_hidden(hidden_names: Iterable[str], name: str, hidden: bool) -> list[str]:
    """``hidden_names`` with ``name`` added (``hidden``) or removed, order kept."""
    names = [n for n in hidden_names if n != name]
    return [*names, name] if hidden else names
