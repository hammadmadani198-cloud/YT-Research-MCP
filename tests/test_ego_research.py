import json
import subprocess

import pytest

from youtube_niche_mcp import ego_research as e
from youtube_niche_mcp import general_research as g
from youtube_niche_mcp.config import Settings


def test_browser_normalize_preserves_uncertainty():
    row = {
        "href": "/watch?v=abcdefghijk",
        "title": "Example",
        "metadata": ["1.2M views", "3 days ago"],
    }
    item = e.normalize(row, "test")
    assert item["views"] is None and item["published_at"] is None
    assert item["views_text"] == "1.2M views"
    assert e.normalize(dict(row, href="https://evil.test/watch?v=abcdefghijk"), "test") is None
    assert e.normalize(dict(row, metadata=["1,234 views"]), "test")["views"] == 1234


def test_browser_cli_contract_and_cache(monkeypatch):
    e._CACHE.clear()
    monkeypatch.setattr(e, "_app_root", lambda: None)
    monkeypatch.setattr(e, "executable", lambda: "fake.exe")
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        assert kwargs["input"].startswith("const INPUT=")
        assert "Promise.all" in kwargs["input"]
        data = [
            {
                "key": "test",
                "rows": [{"href": "/watch?v=abcdefghijk", "title": "Test", "metadata": []}],
                "warning": None,
            }
        ]
        return subprocess.CompletedProcess(args, 0, "YT_EGO_RESULT:" + json.dumps(data), "")

    monkeypatch.setattr(e.subprocess, "run", run)
    jobs = [e.search_job("test", 10)]
    assert e._run(jobs)[0]["items"][0]["id"] == "abcdefghijk"
    assert e._run(jobs)[0]["items"][0]["id"] == "abcdefghijk"
    assert len(calls) == 1
    e._CACHE.clear()


@pytest.mark.anyio
async def test_browser_modes_and_batch(monkeypatch):
    async def collect(jobs):
        return [
            {
                "key": j["key"],
                "items": [{"id": "abcdefghijk", "title": "Browser", "source": "ego_lite"}],
                "warning": None,
            }
            for j in jobs
        ]

    async def legacy(*args):
        return g.GeneralResult(
            state="available",
            summary="API",
            source="youtube_data_api",
            items=[{"id": "abcdefghijk", "title": "API", "views": 123}],
        )

    monkeypatch.setenv("YT_RESEARCH_ALLOW_VISIBLE_BROWSER", "1")
    monkeypatch.setattr(e, "collect", collect)
    monkeypatch.setattr(g.headless_research, "collect", collect)
    monkeypatch.setattr(g, "_legacy_search", legacy)
    a = await g.search(Settings(), g.SearchRequest(query="test", engine="ego", order="date"))
    assert a.source == "ego_lite" and a.state == "partial"
    assert "date/order" in " ".join(a.warnings)
    b = await g.search(Settings(), g.SearchRequest(query="test", engine="hybrid"))
    assert (
        b.source == "hybrid"
        and b.items[0]["views"] == 123
        and b.items[0]["browser_evidence"]["title"] == "Browser"
    )
    c = await g.search(Settings(), g.SearchRequest(query="test"))
    assert c.source == "youtube_data_api"
    batch = await g.browser_batch(
        g.BrowserBatchRequest(channel_ids=["UC" + "A" * 22, "UC" + "B" * 22], engine="ego")
    )
    assert batch.metadata["parallel_workers"] == 2 and len(batch.items) == 2
    bad = await g.browser_batch(g.BrowserBatchRequest(channel_ids=["https://example.com"]))
    assert bad.state == "invalid_input"


@pytest.mark.anyio
async def test_browser_missing_is_not_success(monkeypatch):
    monkeypatch.setenv("YT_RESEARCH_ALLOW_VISIBLE_BROWSER", "1")
    monkeypatch.setattr(e, "executable", lambda: None)
    result = await g.search(Settings(), g.SearchRequest(query="test", engine="ego"))
    assert result.state == "unavailable" and not result.items


@pytest.mark.parametrize("visible,fail_first", [(False, False), (True, True), (True, False)])
def test_normal_launch_and_bootstrap_recovery(monkeypatch, tmp_path, visible, fail_first):
    e._CACHE.clear()
    (tmp_path / "ego.exe").touch()
    monkeypatch.setattr(e, "_app_root", lambda: tmp_path)
    monkeypatch.setattr(e, "_browser_state", lambda root: (visible, "0.6.4.23"))
    launches = []
    calls = []
    monkeypatch.setattr(e, "_launch_browser", lambda root: launches.append(root))
    monkeypatch.setattr(e, "executable", lambda: "new.exe" if launches else "old.exe")

    def invoke(cli, script):
        calls.append(cli)
        if fail_first and len(calls) == 1:
            return subprocess.CompletedProcess([], 5, "", "Failed to connect to ego_cli bootstrap")
        data = [
            {
                "key": "recovery",
                "rows": [{"href": "/watch?v=abcdefghijk", "title": "Recovered"}],
                "warning": None,
            }
        ]
        return subprocess.CompletedProcess([], 0, "", "YT_EGO_RESULT:" + json.dumps(data))

    monkeypatch.setattr(e, "_invoke", invoke)
    result = e._run([e.search_job("recovery", 1)])
    assert result[0]["items"][0]["title"] == "Recovered"
    assert len(launches) == int(not visible or fail_first)
    assert calls[-1] == ("new.exe" if launches else "old.exe")
    assert len(calls) == (2 if fail_first else 1)
    e._CACHE.clear()


def test_bootstrap_recovery_is_bounded(monkeypatch, tmp_path):
    e._CACHE.clear()
    (tmp_path / "ego.exe").touch()
    monkeypatch.setattr(e, "_app_root", lambda: tmp_path)
    monkeypatch.setattr(e, "_browser_state", lambda root: (True, "0.6.4.23"))
    monkeypatch.setattr(e, "executable", lambda: "fake.exe")
    launches = []
    calls = []
    monkeypatch.setattr(e, "_launch_browser", lambda root: launches.append(root))

    def invoke(cli, script):
        calls.append(cli)
        return subprocess.CompletedProcess([], 5, "", "Failed to connect to ego_cli bootstrap")

    monkeypatch.setattr(e, "_invoke", invoke)
    with pytest.raises(RuntimeError, match="after normal launch/retry"):
        e._run([e.search_job("failure", 1)])
    assert len(launches) == 1 and len(calls) == 2


def test_non_bootstrap_error_does_not_relaunch(monkeypatch, tmp_path):
    e._CACHE.clear()
    (tmp_path / "ego.exe").touch()
    monkeypatch.setattr(e, "_app_root", lambda: tmp_path)
    monkeypatch.setattr(e, "_browser_state", lambda root: (True, "0.6.4.23"))
    monkeypatch.setattr(e, "executable", lambda: "fake.exe")
    monkeypatch.setattr(e, "_launch_browser", lambda root: pytest.fail("unexpected launch"))
    monkeypatch.setattr(
        e, "_invoke", lambda *args: subprocess.CompletedProcess([], 1, "", "Other error")
    )
    with pytest.raises(RuntimeError, match="CLI failed"):
        e._run([e.search_job("other", 1)])


@pytest.mark.anyio
async def test_headless_default_and_explicit_ego(monkeypatch):
    calls = []

    async def headless(jobs):
        calls.append("headless")
        return [{"key": j["key"], "items": [], "warning": None} for j in jobs]

    async def ego(jobs):
        calls.append("ego")
        return [{"key": j["key"], "items": [], "warning": None} for j in jobs]

    monkeypatch.setattr(g.headless_research, "collect", headless)
    monkeypatch.setenv("YT_RESEARCH_ALLOW_VISIBLE_BROWSER", "1")
    monkeypatch.setattr(e, "collect", ego)
    ids = ["UC" + "A" * 22]
    assert (
        await g.browser_batch(g.BrowserBatchRequest(channel_ids=ids))
    ).source == "playwright_headless"
    assert (
        await g.browser_batch(g.BrowserBatchRequest(channel_ids=ids, engine="ego"))
    ).source == "ego_lite"
    assert calls == ["headless", "ego"]


def test_channel_listing_identity_and_owner_separation():
    key = "UC" + "A" * 22
    other = "UC" + "B" * 22
    identity = {
        "id": key,
        "title": "Channel A",
        "path": f"/channel/{key}/videos",
        "canonical": f"https://www.youtube.com/channel/{key}",
    }
    row = {"href": "/watch?v=abcdefghijk", "title": "Video"}
    item = e.normalize(row, key, identity)
    assert item["channel"] == "Channel A" and item["channel_id"] is None
    assert item["listed_on_channel_id"] == key
    assert item["ownership_status"] == "not_individually_verified"
    assert e.normalize(row, key, dict(identity, id=other)) is None
    assert e.normalize(row, key, dict(identity, path=f"/channel/{other}/videos")) is None
    assert (
        e.normalize(row, key, dict(identity, canonical=f"https://www.youtube.com/channel/{other}"))
        is None
    )
    assert e.normalize(dict(row, channel_href=f"/channel/{other}"), key, identity) is None
    assert (
        e.normalize(dict(row, channel_href=f"/channel/{key}"), key, identity)["channel_id"] == key
    )


@pytest.mark.anyio
async def test_api_enrichment_conflicting_ownership(monkeypatch):
    key = "UC" + "A" * 22
    other = "UC" + "B" * 22
    records = [
        {
            "id": "abcdefghijk",
            "listed_on_channel_id": key,
            "research_target": key,
            "source": "playwright_headless",
            "views_text": "1K",
        },
        {
            "id": "lmnopqrstuv",
            "listed_on_channel_id": key,
            "research_target": key,
            "source": "playwright_headless",
        },
    ]

    async def api(settings, ids):
        return [
            {
                "id": ids[0],
                "channel_id": key,
                "views": 1234,
                "published_at": "2026-01-01T00:00:00Z",
            },
            {"id": ids[1], "channel_id": other},
        ]

    monkeypatch.setattr(g, "api_videos", api)
    settings = Settings(youtube_api_key="test-key")
    result = await g._verify_browser_items(
        settings,
        g.GeneralResult(
            state="partial",
            summary="test",
            source="playwright_headless",
            items=records,
            metadata={"per_target_counts": {key: 2}},
        ),
    )
    assert len(result.items) == 1
    assert result.items[0]["ownership_status"] == "api_verified"
    assert result.items[0]["views"] == 1234
    assert result.items[0]["browser_evidence"]["views_text"] == "1K"
    assert result.metadata["ownership_conflicts_excluded"] == 1
    assert result.metadata["per_target_counts"][key] == 1


@pytest.mark.anyio
async def test_ego_failed_wave_preserves_completed_wave(monkeypatch):
    calls = []

    def run(jobs):
        calls.append(jobs)
        if len(calls) > 1:
            raise subprocess.TimeoutExpired("fake.exe", 75)
        return [{"key": j["key"], "items": [{"id": "abcdefghijk"}], "warning": None} for j in jobs]

    monkeypatch.setattr(e, "_run", run)
    rows = await e.collect([e.search_job(f"test {i}", 1) for i in range(10)])
    assert len(rows) == 10 and len(calls) == 2
    assert sum(bool(r["items"]) for r in rows) == 3
    assert all(r["warning"] for r in rows[3:])


@pytest.mark.anyio
async def test_legacy_browser_never_launches_visible(monkeypatch):
    monkeypatch.delenv("YT_RESEARCH_ALLOW_VISIBLE_BROWSER", raising=False)

    async def headless(jobs):
        return [{"key": j["key"], "items": [], "warning": None} for j in jobs]

    async def forbidden(jobs):
        pytest.fail("Visible browser must not launch")

    monkeypatch.setattr(g.headless_research, "collect", headless)
    monkeypatch.setattr(e, "collect", forbidden)
    key = "UC" + "A" * 22
    assert (
        await g.browser_batch(g.BrowserBatchRequest(channel_ids=[key], engine="browser"))
    ).source == "playwright_headless"
    assert (
        await g.search(Settings(), g.SearchRequest(query="test", engine="browser"))
    ).source == "playwright_headless"
    assert (
        await g.channel(Settings(), g.ChannelRequest(channel_id=key, engine="browser"))
    ).source == "playwright_headless"
    assert (
        await g.browser_batch(g.BrowserBatchRequest(channel_ids=[key], engine="ego"))
    ).state == "unavailable"
