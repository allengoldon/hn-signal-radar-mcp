"""Offline tests for SSRF-hardened SafeHttpFetcher."""

from __future__ import annotations

import io
import json
import unittest
import urllib.error
from email.message import Message

from src.fetcher import (
    FetchError,
    NotFoundError,
    SSRFBlockedError,
    SafeHttpFetcher,
    validate_public_https_url,
)


class _FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._buf = io.BytesIO(body)

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class _FakeOpener:
    def __init__(self, actions) -> None:
        self._actions = list(actions)
        self.calls = 0

    def open(self, req, timeout=20.0):
        self.calls += 1
        action = self._actions.pop(0)
        if isinstance(action, Exception):
            raise action
        return action


class TestFetcherSSRFAndRetries(unittest.TestCase):
    def test_blocks_non_https_and_unallowlisted_hosts(self) -> None:
        for bad_url in (
            "http://hn.algolia.com/api/v1/search",
            "https://evil.example.com/api/v1/search",
            "https://user:pass@hn.algolia.com/api/v1/search",
            "https://127.0.0.1/api/v1/search",
            "https://hn.algolia.com:8443/api/v1/search",
            "",
        ):
            with self.assertRaises(SSRFBlockedError):
                validate_public_https_url(bad_url, resolve_dns=False)

    def test_blocks_private_loopback_and_imds_dns_resolution(self) -> None:
        for bad_ip in ("127.0.0.1", "10.0.0.5", "172.16.1.2", "192.168.1.10", "169.254.169.254", "::1", "fe80::1"):
            with self.assertRaises(SSRFBlockedError):
                validate_public_https_url(
                    "https://hn.algolia.com/api/v1/search",
                    resolve_dns=True,
                    dns_resolver=lambda host, port, ip=bad_ip: [ip],
                )

    def test_allows_public_ip_and_retries_429(self) -> None:
        headers = Message()
        headers["Retry-After"] = "0"
        http_429 = urllib.error.HTTPError(
            "https://hn.algolia.com/api/v1/search",
            429,
            "Too Many Requests",
            headers,
            None,
        )
        opener = _FakeOpener(
            [
                http_429,
                _FakeResponse(json.dumps({"hits": [{"objectID": "1"}]}).encode("utf-8")),
            ]
        )
        sleeps = []
        fetcher = SafeHttpFetcher(
            max_retries=1,
            dns_resolver=lambda host, port: ["104.20.1.1"],
            sleep_fn=lambda s: sleeps.append(s),
            opener_factory=lambda: opener,
        )
        data = fetcher.get_json("https://hn.algolia.com/api/v1/search?tags=show_hn")
        self.assertEqual(data["hits"][0]["objectID"], "1")
        self.assertEqual(opener.calls, 2)
        self.assertEqual(len(sleeps), 1)

    def test_raises_not_found_and_oversize_errors(self) -> None:
        http_404 = urllib.error.HTTPError(
            "https://hn.algolia.com/api/v1/items/999",
            404,
            "Not Found",
            Message(),
            None,
        )
        fetcher_404 = SafeHttpFetcher(
            dns_resolver=lambda h, p: ["104.20.1.1"],
            opener_factory=lambda: _FakeOpener([http_404]),
        )
        with self.assertRaises(NotFoundError):
            fetcher_404.get_json("https://hn.algolia.com/api/v1/items/999")

        oversized = _FakeResponse(b"x" * 2048)
        fetcher_big = SafeHttpFetcher(
            max_response_bytes=1024,
            dns_resolver=lambda h, p: ["104.20.1.1"],
            opener_factory=lambda: _FakeOpener([oversized]),
        )
        with self.assertRaises(FetchError):
            fetcher_big.get_json("https://hn.algolia.com/api/v1/search")


if __name__ == "__main__":
    unittest.main()
