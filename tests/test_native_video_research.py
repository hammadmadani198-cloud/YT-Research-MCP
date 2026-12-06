import pytest

from youtube_niche_mcp import native_video_research as n


@pytest.mark.anyio
async def test_missing_browser_returns_unavailable(monkeypatch):
    monkeypatch.setattr(n.ego, "executable", lambda: None)
    r = await n.observe("metadata", n.NativeVideoRequest(video_id="abcdefghijk"))
    assert r.state == "unavailable" and not r.items


@pytest.mark.anyio
async def test_identity_mismatch_rejected(monkeypatch):
    monkeypatch.setattr(
        n, "_run", lambda *a: {"result": {"video_id": "lmnopqrstuv"}, "cleanup": "complete"}
    )
    r = await n.observe("metadata", n.NativeVideoRequest(video_id="abcdefghijk"))
    assert r.state == "unavailable"


@pytest.mark.anyio
async def test_metadata_exact_counts_and_cleanup(monkeypatch):
    monkeypatch.setattr(
        n,
        "_run",
        lambda *a: {"result": {"video_id": "abcdefghijk", "views": "1234"}, "cleanup": "complete"},
    )
    r = await n.observe("metadata", n.NativeVideoRequest(video_id="abcdefghijk"))
    assert r.items[0]["views"] == 1234 and r.metadata["cleanup"] == "complete"


@pytest.mark.anyio
async def test_missing_transcript_not_inferred(monkeypatch):
    monkeypatch.setattr(
        n, "_run", lambda *a: {"result": {"observed": 0, "items": []}, "cleanup": "complete"}
    )
    r = await n.observe("transcript", n.NativeTranscriptRequest(video_id="abcdefghijk"))
    assert r.state == "unavailable" and not r.items


@pytest.mark.anyio
async def test_exact_likes_only_when_labels_agree(monkeypatch):
    def result(*args):
        return {
            "result": {
                "video_id": "abcdefghijk",
                "views": "1234",
                "likes_labels": [
                    "like this video along with 20,123 other people",
                    "like this video along with 20,123 other people",
                ],
            },
            "cleanup": "finished_space_retained",
        }

    monkeypatch.setattr(n, "_run", result)
    r = await n.observe("metadata", n.NativeVideoRequest(video_id="abcdefghijk"))
    assert r.items[0]["likes"] == 20123
    assert r.items[0]["likes_source"] == "public accessibility label"
    assert r.metadata["cleanup"] == "finished_space_retained"


@pytest.mark.anyio
async def test_conflicting_likes_not_inferred(monkeypatch):
    monkeypatch.setattr(
        n,
        "_run",
        lambda *a: {
            "result": {
                "video_id": "abcdefghijk",
                "likes_labels": [
                    "like this video along with 100 other people",
                    "like this video along with 102 other people",
                ],
            },
            "cleanup": "complete",
        },
    )
    r = await n.observe("metadata", n.NativeVideoRequest(video_id="abcdefghijk"))
    assert r.items[0]["likes"] is None


def test_persistent_workflow_reattaches_and_finishes(monkeypatch):
    calls = []
    monkeypatch.setattr(n.ego, "executable", lambda: "fake.exe")
    monkeypatch.setattr(n.ego, "running_invisible", lambda: True)
    monkeypatch.setattr(n.time, "sleep", lambda _: None)

    def stage(cli, directory, label, payload, code, timeout):
        calls.append((label, payload["id"], payload["space"], code))
        return {
            "create": {"id": 73},
            "observe": {"description_control": 1},
            "expand": {"expanded": True, "description_chars": 1748},
            "open_transcript": {"button_visible": True},
            "extract": {"observed": 410, "items": [{"timestamp": "0:00", "text": "sample"}]},
            "finish": {"cleanup": "complete"},
        }[label]

    monkeypatch.setattr(n, "_stage", stage)
    r = n._run("transcript", n.NativeTranscriptRequest(video_id="abcdefghijk"))
    assert [x[0] for x in calls] == [
        "create",
        "observe",
        "expand",
        "open_transcript",
        "extract",
        "finish",
    ]
    assert calls[0][1] is None and all(x[1] == 73 for x in calls[1:])
    assert len({x[2] for x in calls}) == 1
    assert "transcript-segment-view-model" in calls[4][3]
    assert r["result"]["observed"] == 410 and r["cleanup"] == "complete"


def test_failed_stage_still_attempts_exact_cleanup(monkeypatch):
    calls = []
    monkeypatch.setattr(n.ego, "executable", lambda: "fake.exe")
    monkeypatch.setattr(n.ego, "running_invisible", lambda: True)
    monkeypatch.setattr(n.time, "sleep", lambda _: None)

    def stage(cli, directory, label, payload, code, timeout):
        calls.append((label, payload["id"]))
        if label == "create":
            return {"id": 73}
        if label == "finish":
            return {"cleanup": "complete"}
        raise RuntimeError("Test failure")

    monkeypatch.setattr(n, "_stage", stage)
    r = n._run("comments", n.NativeCommentsRequest(video_id="abcdefghijk"))
    assert calls == [("create", None), ("observe", 73), ("finish", 73)]
    assert r["result"]["error"] == "Test failure"
    assert r["cleanup"] == "complete"


def test_stage_parses_stderr_and_removes_temp_files(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.setattr(n.ego, "running_invisible", lambda: True)

    def run(args, **kwargs):
        assert args[:3] == ["fake.exe", "nodejs", "-e"]
        assert "await import(" in args[3]
        assert (tmp_path / "test.mjs").is_file()
        return subprocess.CompletedProcess(args, 0, "", n.PREFIX + '{"id":42}')

    monkeypatch.setattr(n.subprocess, "run", run)
    assert n._stage("fake.exe", tmp_path, "test", {}, "emit({id:42});")["id"] == 42


@pytest.mark.anyio
async def test_transcript_pagination_metadata(monkeypatch):
    monkeypatch.setattr(
        n,
        "_run",
        lambda *a: {
            "result": {
                "observed": 410,
                "items": [{"timestamp": "50:00", "text": "sample"}],
                "selector": "transcript-segment-view-model",
                "description_expanded": True,
            },
            "cleanup": "complete",
        },
    )
    r = await n.observe(
        "transcript", n.NativeTranscriptRequest(video_id="abcdefghijk", offset=400, limit=10)
    )
    assert r.metadata["next_offset"] == 401
    assert r.metadata["observed_segments"] == 410
    assert r.metadata["description_expanded"] is True


def test_stage_failed_create_preserves_owned_id(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.setattr(n.ego, "running_invisible", lambda: True)
    monkeypatch.setattr(
        n.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(
            a, 1, n.PREFIX + '{"id":73}', "PageUnresponsiveError"
        ),
    )
    with pytest.raises(n.NativeStageError) as exc:
        n._stage("fake.exe", tmp_path, "create", {}, "")
    assert exc.value.category == "page_unresponsive"
    assert exc.value.partial_id == 73


def test_stage_timeout_preserves_partial_id(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.setattr(n.ego, "running_invisible", lambda: True)

    def run(*a, **k):
        raise subprocess.TimeoutExpired("fake", 10, output=(n.PREFIX + '{"id":73}').encode())

    monkeypatch.setattr(n.subprocess, "run", run)
    with pytest.raises(n.NativeStageError) as exc:
        n._stage("fake.exe", tmp_path, "create", {}, "")
    assert exc.value.category == "process_timeout"
    assert exc.value.partial_id == 73


def test_failed_create_cleanup_uses_partial_id(monkeypatch):
    monkeypatch.setattr(n.ego, "executable", lambda: "fake.exe")
    monkeypatch.setattr(n.ego, "running_invisible", lambda: True)
    calls = []

    def stage(cli, directory, label, payload, code, timeout):
        calls.append((label, payload["id"]))
        if label == "create":
            raise n.NativeStageError(label, "page_unresponsive", 73, 1)
        return {"cleanup": "complete"}

    monkeypatch.setattr(n, "_stage", stage)
    r = n._run("comments", n.NativeCommentsRequest(video_id="abcdefghijk"))
    assert calls == [("create", None), ("finish", 73)]
    assert r["diagnostics"][0]["category"] == "page_unresponsive"
    assert r["diagnostics"][1]["status"] == "ok"


def test_readiness_explains_visible_window(monkeypatch):
    monkeypatch.setattr(n.ego, "_app_root", lambda: "fake")
    monkeypatch.setattr(n.ego, "_browser_state", lambda root: (True, "0.6.4.28"))
    assert n._readiness() == {"background_ready": False, "readiness_reason": "visible_window"}


def test_structured_output_ignores_malformed_lines():
    assert n._structured_rows(n.PREFIX + "broken\n" + n.PREFIX + '{"id":73}') == [{"id": 73}]


def test_frame_content_returns_actual_png(monkeypatch):
    import base64
    import json
    import struct
    import zlib

    from mcp.types import ImageContent

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    raw = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\xff\xff\xff"))
        + chunk(b"IEND", b"")
    )
    f = {
        "requested": 30,
        "time": 30.01,
        "width": 2,
        "height": 1,
        "pixel_range": 255,
        "data": base64.b64encode(raw).decode(),
    }
    monkeypatch.setattr(n, "_run", lambda *a: {"result": {"frames": [f]}, "cleanup": "complete"})
    result = n.frame_contents(n.NativeFramesRequest(video_id="abcdefghijk", timestamps=[30]))
    assert len(result) == 2 and isinstance(result[1], ImageContent)
    assert base64.b64decode(result[1].data) == raw
    assert json.loads(result[0].text)["frames"][0]["actual_seconds"] == 30.01


def test_frame_rejects_invalid_payload(monkeypatch):
    monkeypatch.setattr(
        n,
        "_run",
        lambda *a: {
            "result": {
                "frames": [
                    {
                        "data": "invalid",
                        "requested": 30,
                        "time": 30,
                        "width": 2,
                        "height": 1,
                        "pixel_range": 255,
                    }
                ]
            },
            "cleanup": "complete",
        },
    )
    assert (
        len(n.frame_contents(n.NativeFramesRequest(video_id="abcdefghijk", timestamps=[30]))) == 1
    )


def test_retained_finish_checked_in_separate_round(monkeypatch):
    monkeypatch.setattr(n.ego, "executable", lambda: "fake.exe")
    monkeypatch.setattr(n.ego, "running_invisible", lambda: True)
    monkeypatch.setattr(n.time, "sleep", lambda _: None)
    calls = []

    def stage(cli, directory, label, payload, code, timeout):
        calls.append(label)
        return {
            "create": {"id": 73},
            "observe": {},
            "extract": {"items": []},
            "finish": {"cleanup": "finished_space_retained"},
            "verify_finish": {"cleanup": "complete"},
        }[label]

    monkeypatch.setattr(n, "_stage", stage)
    result = n._run("video_state", n.NativeVideoRequest(video_id="abcdefghijk"))
    assert calls[-2:] == ["finish", "verify_finish"]
    assert result["cleanup"] == "complete"


def test_playback_and_canvas_do_not_bypass_protection():
    assert "v.mediaKeys" in n.PLAYER and "v.mediaKeys" in n.FRAMES
    assert "SecurityError" in n.FRAMES
    assert "page.screenshot" not in n.FRAMES
    assert "drawImage(v" in n.FRAMES
    assert "toDataURL" in n.FRAMES


def test_adaptive_readiness_javascript():
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    script = (
        """
const source="""
        + json.dumps(n.PLAYER)
        + """;
const ready={present:true,time:3,paused:false,width:1280,height:720,ready:4,network:2,media_error:null,duration:120,ad:false,encrypted:false,seeking:false};
const buffering={...ready,ready:1,width:0,height:0};
const ad={...ready,ad:true};
const protectedState={...ready,encrypted:true};
async function run(sequence,expected,shouldFail=false){
 let clock=0,index=0; const original=Date.now;Date.now=()=>clock;
 const page={evaluate:async()=>sequence[Math.min(index++,sequence.length-1)],waitForTimeout:async(ms)=>{clock+=ms}};
 const readiness=[];const check=async()=>{};
 try{
  const out=await new Function("page","check","readiness","return (async()=>{"+source+";return initial;})()")(page,check,readiness);
  if(shouldFail||out.ready!==4||out.ad||out.encrypted)throw Error("Unexpected success");
 }catch(e){if(!shouldFail||e.message!==expected)throw e;}
 finally{Date.now=original;}
 if(readiness.at(-1)?.reason!==expected)throw Error("Unexpected reason");
 if(readiness.length>3)throw Error("Retry bound exceeded");
 if(expected==="protected_media"&&index!==1)throw Error("Retried protected media");
 if(expected==="buffering_or_initializing"&&readiness.length!==3)throw Error("Wait bound not reached");
}
(async()=>{await run([buffering,ad,ready],"ready");await run([protectedState],"protected_media",true);
let clock=0;const original=Date.now;Date.now=()=>clock;
const readiness=[];try{await new Function("page","check","readiness","return (async()=>{"+source+";return initial;})()")({evaluate:async()=>buffering,waitForTimeout:async(ms)=>{clock+=ms}},async()=>{},readiness);throw Error("Expected timeout");}catch(e){if(e.message!=="player_readiness_timeout"||readiness.length!==3||clock>16000)throw e;}finally{Date.now=original;}
console.log("ADAPTIVE_JS_PASS");})().catch(e=>{console.error(e);process.exitCode=1});
"""
    )
    r = subprocess.run(
        [node, "-e", script], capture_output=True, text=True, timeout=10, check=False
    )
    assert r.returncode == 0, r.stderr
    assert "ADAPTIVE_JS_PASS" in r.stdout


@pytest.mark.anyio
async def test_readiness_diagnostics_returned_on_failure(monkeypatch):
    monkeypatch.setattr(
        n,
        "_run",
        lambda *a: {
            "result": {
                "error": "player_readiness_timeout",
                "readiness": [{"attempt": 3, "reason": "advertisement_active"}],
            },
            "cleanup": "complete",
        },
    )
    r = await n.observe("playback", n.NativePlaybackRequest(video_id="abcdefghijk"))
    assert r.state == "unavailable"
    assert r.metadata["player_readiness"][0]["reason"] == "advertisement_active"


def test_seek_checks_frame_presentation():
    assert "requestVideoFrameCallback" in n.PLAYER
    assert "presentation_callback_unconfirmed" in n.PLAYER
    assert "frame_readiness:at.frame_readiness" in n.FRAMES
