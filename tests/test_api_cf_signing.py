# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""CloudFront URLs are signed in the API's own process, and a key keeps its URL for a while.

The deck list signs one thumbnail URL per deck. Each used to start ``openssl`` with the
private key written to a temp file (about 26 ms a URL, 13 s for 499 decks), and each call
made a different URL for the same thumbnail, so a browser never found one in its cache.
"""

from __future__ import annotations

import shutil
import subprocess  # nosec B404 - runs the openssl binary with fixed arguments, to compare signatures
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.hazmat.primitives import serialization

from test_api_html_routes import (  # noqa: F401  (index and cf are fixtures)
    CF_DOMAIN,
    _cf_b64decode,
    _Event,
    _verified_cf,
    cf,
    index,
)

_WINDOW = 900


def _policy_and_signature(url: str) -> tuple[bytes, bytes]:
    signing = url.split("Policy=", 1)[1]
    policy_b64, rest = signing.split("&Signature=")
    return _cf_b64decode(policy_b64), _cf_b64decode(rest.split("&Key-Pair-Id=")[0])


@pytest.mark.skipif(shutil.which("openssl") is None, reason="needs the openssl binary")
def test_the_signature_is_the_one_openssl_gave(monkeypatch, index, tmp_path):  # noqa: F811
    """RSA PKCS#1 v1.5 is deterministic, so the in-process signature has to be, byte for
    byte, what ``openssl dgst -sha1 -sign`` wrote for the same policy: the URLs did not change."""
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption(),
    )
    monkeypatch.setattr(index, "CF_DOMAIN", CF_DOMAIN)
    monkeypatch.setattr(index, "CF_KEY_PAIR_ID", "K2JCJMDEHXQW5F")
    monkeypatch.setattr(index, "CF_PRIVATE_KEY_PARAM", "/sdpm/cf-private-key")
    monkeypatch.setattr(index, "_get_cf_private_key", lambda: pem.decode())

    policy, signature = _policy_and_signature(index._cf_signed_url("previews/d1/cover_100.webp"))

    key_file = tmp_path / "key.pem"
    key_file.write_bytes(pem)
    expected = subprocess.check_output(  # nosec B603 B607 - fixed arguments
        ["openssl", "dgst", "-sha1", "-sign", str(key_file)], input=policy,
    )
    assert signature == expected


def test_signing_starts_no_process_and_writes_no_key_file(monkeypatch, index, cf):  # noqa: F811
    import tempfile

    def refused(*_args, **_kwargs):
        raise AssertionError("signing must stay in this process and keep the key off disk")

    monkeypatch.setattr(subprocess, "Popen", refused)
    monkeypatch.setattr(tempfile, "NamedTemporaryFile", refused)
    url = index._cf_signed_url("previews/d1/cover_100.webp")
    assert _verified_cf(url, cf) == ("/previews/d1/cover_100.webp", {})


def test_the_key_is_parsed_once_for_many_urls(monkeypatch, index, cf):  # noqa: F811
    loads = []
    real = serialization.load_pem_private_key

    def counting(*args, **kwargs):
        loads.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(serialization, "load_pem_private_key", counting)
    index._cf_signing_key.cache_clear()
    for n in range(50):
        index._cf_signed_url(f"previews/d{n}/cover_100.webp")
    assert len(loads) == 1


@pytest.mark.parametrize("now", [1_800_000_000, 1_800_000_000 + 1, 1_800_000_000 + _WINDOW - 1])
def test_an_expiry_is_one_to_two_windows_away(index, now):  # noqa: F811
    expiry = index._cf_expiry(_WINDOW, now)
    assert expiry % _WINDOW == 0
    assert _WINDOW < expiry - now <= 2 * _WINDOW


def test_one_key_keeps_its_url_within_a_window_and_changes_in_the_next(monkeypatch, index, cf):  # noqa: F811
    start = 1_800_000_000 - 1_800_000_000 % _WINDOW  # the first second of a window
    urls = []
    for now in (start, start + 1, start + _WINDOW - 1, start + _WINDOW):
        monkeypatch.setattr(index.time, "time", lambda now=now: float(now))
        urls.append(index._cf_signed_url("previews/d1/cover_100.webp"))
    assert urls[0] == urls[1] == urls[2]  # a reload finds the thumbnail in the browser's cache
    assert urls[3] != urls[0]
    assert all(_verified_cf(url, cf) == ("/previews/d1/cover_100.webp", {}) for url in urls)


def test_a_download_url_with_origin_parameters_is_as_stable(monkeypatch, index, cf):  # noqa: F811
    monkeypatch.setattr(index.time, "time", lambda: 1_800_000_123.0)
    first = index._pptx_download_url("pptx/d1/b1.pptx", "Deck")
    monkeypatch.setattr(index.time, "time", lambda: 1_800_000_124.0)
    assert index._pptx_download_url("pptx/d1/b1.pptx", "Deck") == first
    path, query = _verified_cf(first, cf)
    assert path == "/pptx/d1/b1.pptx" and "response-content-disposition" in query


class _PagedTable:
    """A table whose ``query`` answers one page at a time, as DynamoDB does past 1 MB."""

    def __init__(self, decks: list[dict], favorites: list[dict], page: int):
        self.decks, self.favorites, self.page = decks, favorites, page
        self.calls: list[dict] = []

    def query(self, **kwargs):
        self.calls.append(kwargs)
        rows = self.favorites if "ProjectionExpression" in kwargs else self.decks
        start = kwargs.get("ExclusiveStartKey", 0)
        out = {"Items": rows[start:start + self.page]}
        if start + self.page < len(rows):
            out["LastEvaluatedKey"] = start + self.page
        return out


def test_the_deck_list_reads_every_page(monkeypatch, index, cf):  # noqa: F811
    decks = [{"PK": "USER#u1", "SK": f"DECK#d{n:03d}", "name": f"Deck {n}", "updatedAt": f"2026-12-{n % 28 + 1:02d}",
              "thumbnailS3Key": f"previews/d{n:03d}/cover_1.webp"} for n in range(25)]
    favorites = [{"SK": f"FAV#d{n:03d}"} for n in range(7)]
    table = _PagedTable(decks, favorites, page=10)
    monkeypatch.setattr(index, "table", table)
    index.app.current_event = _Event("u1")

    listed = index.list_decks()

    assert sorted(d["deckId"] for d in listed["decks"]) == [f"d{n:03d}" for n in range(25)]
    assert listed["favoriteIds"] == [f"d{n:03d}" for n in range(7)]
    assert len(table.calls) == 3 + 1  # three pages of decks, one of favorites
    for deck in listed["decks"]:
        parts = urlsplit(deck["thumbnailUrl"])
        assert parts.netloc == CF_DOMAIN and parts.path == f"/previews/{deck['deckId']}/cover_1.webp"
        assert {"Policy", "Signature", "Key-Pair-Id"} <= set(parse_qs(parts.query))


def test_the_public_list_reads_every_page(monkeypatch, index):  # noqa: F811
    decks = [{"PK": "USER#u2", "SK": f"DECK#p{n}", "name": f"P{n}", "updatedAt": "2026-12-01"} for n in range(5)]
    table = _PagedTable(decks, [], page=2)
    monkeypatch.setattr(index, "table", table)
    index.app.current_event = _Event("u1")
    assert [d["deckId"] for d in index.list_public()["decks"]] == [f"p{n}" for n in range(5)]
    assert len(table.calls) == 3
