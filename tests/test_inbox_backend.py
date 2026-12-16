"""Tests for inbox.py unified storage (local SQLite + mocked Cloudflare D1 API)."""

from __future__ import annotations

import json
import os
from unittest.mock import patch

from saudi_laws.web import inbox


def test_local_sqlite_inbox_and_reviews(tmp_path):
    os.environ["SAUDI_LAWS_INBOX"] = str(tmp_path / "inbox")
    os.environ.pop("QARINA_D1_API_URL", None)
    os.environ.pop("QARINA_INTERNAL_TOKEN", None)

    item_id = inbox.save("report", {"type": "link", "law": "labor-law", "num": "77", "details": "رابط يحتاج تدقيق"})
    assert item_id >= 1
    assert inbox.counts()["new"] == 1
    assert inbox.set_status(item_id, "done") is True
    assert inbox.counts()["done"] == 1

    assert inbox.save_review("labor-law/77/1", "labor-law", "77", "verified", reviewer="sara") is True
    revs = inbox.list_reviews(unsynced_only=True)
    assert len(revs) == 1
    assert revs[0]["reviewer"] == "sara"
    assert inbox.mark_reviews_synced(["labor-law/77/1"]) == 1
    assert inbox.list_reviews(unsynced_only=True) == []


def test_d1_remote_backend_transport(monkeypatch):
    monkeypatch.setenv("QARINA_D1_API_URL", "https://laws.qarina.sa")
    monkeypatch.setenv("QARINA_INTERNAL_TOKEN", "secret-token")

    calls = []

    def fake_d1(method, path, payload=None):
        calls.append((method, path, payload))
        if path == "/internal/inbox/items" and method == "POST":
            return {"id": 42}
        if path == "/internal/inbox/counts":
            return {"new": 3, "done": 1, "all": 4, "misses": 2}
        if path == "/internal/reviews" and method == "POST":
            return {"ok": True}
        if path.startswith("/internal/reviews?"):
            return {"reviews": [{"delegation_id": "x/1/1", "law": "x", "num": "1", "decision": "verified", "synced": 0}]}
        return {"ok": True, "updated": 1}

    with patch.object(inbox, "_d1_request", side_effect=fake_d1):
        rid = inbox.save("report", {"details": "test"})
        assert rid == 42
        c = inbox.counts()
        assert c == {"new": 3, "done": 1, "all": 4, "misses": 2}
        assert inbox.save_review("x/1/1", "x", "1", "verified", reviewer="admin") is True
        revs = inbox.list_reviews(unsynced_only=True)
        assert len(revs) == 1
        assert inbox.mark_reviews_synced(["x/1/1"]) == 1

    assert any(m == "POST" and p == "/internal/inbox/items" for m, p, _ in calls)
    assert any(m == "POST" and p == "/internal/reviews" for m, p, _ in calls)
