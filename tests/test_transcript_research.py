"""Native-only public transcript routing and output compatibility."""

import pytest

from youtube_niche_mcp import transcript_research as t
from youtube_niche_mcp.general_research import GeneralResult


def test_video_url_allowlist():
    for value in (
        "abcdefghijk",
        "https://youtu.be/abcdefghijk",
        "https://www.youtube.com/watch?v=abcdefghijk&t=12",
        "https://www.youtube.com/shorts/abcdefghijk",
    ):
        assert t._resolve_id(value) == "abcdefghijk"
    for value in (
        "http://youtu.be/abcdefghijk",
        "https://youtube.com.evil.test/watch?v=abcdefghijk",
        "https://youtube.com:bad/watch?v=abcdefghijk",
    ):
        assert t._resolve_id(value) is None


def test_timestamps():
    assert t._seconds("1:02:03") == 3723
    assert t._seconds("62:03") == 3723
    assert t._seconds("0:70") is None
    assert t._clock(62.25) == "00:01:02,250"


@pytest.mark.anyio
@pytest.mark.parametrize("fmt", ["json", "text", "srt"])
async def test_native_only_pagination(monkeypatch, fmt):
    calls = []

    async def observe(op, req):
        calls.append((op, req.video_id, req.offset, req.limit))
        return GeneralResult(
            state="partial",
            source="ego_lite",
            summary="observed",
            items=[{"timestamp": "0:01", "text": "Hello"}, {"timestamp": "0:04", "text": "World"}],
            metadata={"observed_segments": 2, "cleanup": "complete"},
        )

    monkeypatch.setattr(t.native, "observe", observe)
    r = await t.get_transcript(
        t.TranscriptRequest(video_id="https://youtu.be/abcdefghijk", limit=1, output_format=fmt)
    )
    assert calls == [("transcript", "abcdefghijk", 0, 2)]
    assert r.state == "partial" and r.source == "ego_lite"
    assert r.metadata["next_offset"] == 1
    assert r.metadata["provider_policy"] == "native_ego_only"
    assert not r.metadata["go_fallback_configured"]
    assert not r.metadata["language_verified"]
    if fmt == "json":
        assert r.items[0]["duration"] is None
        assert r.items[0]["text"] == "Hello"
    elif fmt == "text":
        assert r.metadata["content"] == "[0:01] Hello"
    else:
        assert "00:00:01,000 --> 00:00:04,000" in r.metadata["content"]
        assert r.metadata["srt_approximate"]


@pytest.mark.anyio
async def test_failure_no_other_provider(monkeypatch):
    calls = []

    async def observe(op, req):
        calls.append(op)
        return GeneralResult(state="unavailable", source="ego_lite", summary="Unavailable")

    monkeypatch.setattr(t.native, "observe", observe)
    monkeypatch.setenv("YT_RESEARCH_GO_TRANSCRIPT_BIN", "unused.exe")
    result = await t.get_transcript(t.TranscriptRequest(video_id="abcdefghijk"))
    assert calls == ["transcript"]
    assert result.state == "unavailable" and not result.items
    assert result.metadata["provider_policy"] == "native_ego_only"


@pytest.mark.anyio
async def test_srt_last_end_not_invented(monkeypatch):
    async def observe(op, req):
        return GeneralResult(
            state="partial",
            source="ego_lite",
            summary="observed",
            items=[{"timestamp": "0:01", "text": "Final"}],
            metadata={"observed_segments": 1},
        )

    monkeypatch.setattr(t.native, "observe", observe)
    r = await t.get_transcript(t.TranscriptRequest(video_id="abcdefghijk", output_format="srt"))
    assert r.metadata["content"] == ""
    assert r.metadata["srt_omitted_cues"] == 1


@pytest.mark.anyio
async def test_invalid_url_never_calls_browser(monkeypatch):
    async def observe(*args):
        pytest.fail("Unexpected browser request")

    monkeypatch.setattr(t.native, "observe", observe)
    r = await t.get_transcript(
        t.TranscriptRequest(video_id="https://bad.example/watch?v=abcdefghijk")
    )
    assert r.state == "invalid_input"
