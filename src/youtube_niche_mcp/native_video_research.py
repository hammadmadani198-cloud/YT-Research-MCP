"""Native public YouTube watch-page observation; bounded, no login or hidden endpoints."""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import json
import re
import struct
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from mcp.types import ImageContent, TextContent, ToolAnnotations
from pydantic import BaseModel, Field

from youtube_niche_mcp import ego_research as ego
from youtube_niche_mcp.general_research import GeneralResult


class NativeVideoRequest(BaseModel):
    video_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")


class NativeCommentsRequest(NativeVideoRequest):
    limit: int = Field(default=30, ge=1, le=80)
    rounds: int = Field(default=4, ge=0, le=6)


class NativeTranscriptRequest(NativeVideoRequest):
    offset: int = Field(default=0, ge=0, le=10000)
    limit: int = Field(default=60, ge=1, le=100)


class NativePlaybackRequest(NativeVideoRequest):
    seek_seconds: float | None = Field(default=None, ge=0, le=43200, allow_inf_nan=False)


class NativeFramesRequest(NativeVideoRequest):
    timestamps: list[float] = Field(min_length=1, max_length=3)
    width: int = Field(default=480, ge=160, le=640)


class NativeHealthRequest(BaseModel):
    pass


# One owned live TaskSpace per request, separate native module invocations.
PREFIX = "YT_NATIVE_STAGE:"
CREATE = r"""
const t=await taskSpace(I.space);
if(t.name!==I.space||t.ownership!=="agent")throw Error("Wrong ownership");
emit({id:t.spaceId});
const page=t.page("p1");
await page.goto("https://www.youtube.com/watch?v="+I.video_id,{timeout:25000});
const snap=await page.snapshot();
emit({id:t.spaceId,snapshot_chars:String(snap).length});
"""
ATTACH = r"""
const entry=(await listTaskSpaces()).find(s=>s.id===I.id&&s.name===I.space&&s.ownership==="agent");
if(!entry)throw Error("Owned research space unavailable");
const t=await taskSpace(entry.id);
if(t.name!==I.space||t.ownership!=="agent")throw Error("Wrong ownership");
const page=t.page("p1");
const check=async()=>{
 const u=new URL(await page.url());
 if(u.origin!=="https://www.youtube.com"||u.pathname!=="/watch"||u.searchParams.get("v")!==I.video_id)throw Error("Unexpected page");
 const blocked=await page.evaluate(()=>/captcha|unusual traffic|verify (that )?you are human|access denied|sign in to confirm (you.?re not a bot|your age)|video unavailable|this video is private|not available in your country/i.test((document.body?.innerText||"").slice(0,2500)));
 if(blocked)throw Error("Public access unavailable");
};
await check();
"""
OBSERVE = r"""
await page.snapshot({scope:"full_page"});
emit(await page.evaluate(()=>({description_control:[...document.querySelectorAll("#description-inline-expander #expand")].filter(e=>e.getClientRects().length).length,expanded:!!document.querySelector("#description-inline-expander #collapse")?.getClientRects().length,comments_visible:[...document.querySelectorAll("ytd-comments")].some(e=>e.getClientRects().length),body_chars:document.body.innerText.length})));
"""
EXPAND = r"""
const count=await page.evaluate(()=>{const a=[...document.querySelectorAll("#description-inline-expander #expand")].filter(e=>e.getClientRects().length);if(a.length===1)a[0].scrollIntoView({block:"center"});return a.length});
if(count===1)await page.click("#description-inline-expander #expand",{label:"Expand public video description"});
await check();
emit(await page.evaluate(()=>({expanded:!!document.querySelector("#description-inline-expander #collapse")?.getClientRects().length,description_chars:document.querySelector("#description-inline-expander")?.innerText.length||0,transcript_buttons:[...document.querySelectorAll("button")].filter(e=>e.innerText.trim()==="Show transcript"&&e.getClientRects().length).length})));
"""
OPEN_TRANSCRIPT = r"""
const found=await page.evaluate(()=>{const a=[...document.querySelectorAll("button")].filter(e=>e.innerText.trim()==="Show transcript"&&e.getClientRects().length);if(a.length!==1)return false;a[0].scrollIntoView({block:"center"});return true});
const already=await page.evaluate(()=>[...document.querySelectorAll("transcript-segment-view-model,ytd-transcript-segment-renderer")].some(e=>e.getClientRects().length));
if(!already&&found){await page.snapshot({scope:"full_page"});await page.click('loc=role:button[name="Show transcript"]',{label:"Open public video transcript"});try{await page.waitForSelector("transcript-segment-view-model, ytd-transcript-segment-renderer",{timeout:10000})}catch{}}
await check();
emit({button_visible:found,already_rendered:already});
"""
FINISH = r"""
const entry=(await listTaskSpaces()).find(s=>s.name===I.space&&(I.id===null||s.id===I.id));
if(!entry){emit({cleanup:"complete"});}
else if(entry.ownership!=="agent"){emit({cleanup:"retained_not_agent_owned"});}
else{
 const t=await taskSpace(entry.id);
 if(t.name!==I.space||t.ownership!=="agent")throw Error("Wrong ownership");
 const id=t.spaceId;
 await t.finish({keep:[]});
 const row=(await listTaskSpaces()).find(s=>s.id===id);
 emit({cleanup:!row?"complete":row.ownership==="user"?"finished_space_retained":"unverified"});
}
"""
VERIFY_FINISH = r"""
const all=await listTaskSpaces();
const row=all.find(s=>s.id===I.id&&s.name===I.space);
emit({cleanup:!row?"complete":row.ownership==="agent"?"agent_space_retained":"retained_not_agent_owned",space_present:!!row});
"""
PLAYER = r"""
const state=()=>page.evaluate(()=>{const v=document.querySelector("#movie_player video.html5-main-video");const player=document.querySelector("#movie_player");return {present:!!v,time:v?.currentTime??null,paused:v?.paused??null,width:v?.videoWidth??0,height:v?.videoHeight??0,ready:v?.readyState??0,network:v?.networkState??null,media_error:v?.error?.code??null,duration:v&&Number.isFinite(v.duration)?v.duration:null,ad:!!player?.classList.contains("ad-showing"),encrypted:!!v?.mediaKeys,seeking:!!v?.seeking};});
const eligible=s=>s.present&&!s.ad&&!s.encrypted&&!s.media_error&&!s.seeking&&s.ready>=2&&s.width>0&&s.height>0&&s.duration!==null&&s.duration>1;
const classify=s=>s.encrypted?"protected_media":s.media_error?"media_error_"+s.media_error:s.ad?"advertisement_active":!s.present?"player_missing":s.seeking?"seeking":s.ready<2?"buffering_or_initializing":!s.width||!s.height?"dimensions_unavailable":s.duration===null||s.duration<=1?"unsupported_duration":"ready";
const waitReady=async()=>{
 const start=Date.now();
 for(let attempt=1;attempt<=3;attempt++){
  const end=Date.now()+5000;
  let last=null, samples=0;
  do{
   await check();
   last=await state();samples++;
   const reason=classify(last);
   if(eligible(last)||last.encrypted||last.media_error){
    readiness.push({attempt,reason,samples,elapsed_ms:Date.now()-start,state:last});
    if(!eligible(last))throw Error(reason);
    return last;
   }
   if(Date.now()<end)await page.waitForTimeout(400);
  }while(Date.now()<end);
  readiness.push({attempt,reason:classify(last),samples,elapsed_ms:Date.now()-start,state:last});
 }
 throw Error("player_readiness_timeout");
};
const initial=await waitReady();
const pause=async()=>{const s=await waitReady();if(!s.paused)await page.click(".ytp-play-button",{label:"Pause public video"});await page.waitForFunction(()=>document.querySelector("#movie_player video.html5-main-video")?.paused===true,undefined,{timeout:5000});await check();};
const seek=async(seconds)=>{
 const s=await state();if(!eligible(s)||!s.paused||!Number.isFinite(seconds)||seconds<0||seconds>=s.duration)throw Error("Seek outside content duration");
 const evidence=await page.evaluate(async t=>{
  const v=document.querySelector("#movie_player video.html5-main-video");
  if(!v||!v.paused||v.mediaKeys||v.error||document.querySelector("#movie_player.ad-showing"))return {status:"unavailable"};
  if(Math.abs(v.currentTime-t)<0.05&&!v.seeking&&v.readyState>=2)return {status:"already_at_timestamp"};
  return await new Promise(resolve=>{
   let done=false,callback=null,timer=null;
   const finish=value=>{if(done)return;done=true;clearTimeout(timer);if(callback!==null&&v.cancelVideoFrameCallback)v.cancelVideoFrameCallback(callback);v.removeEventListener("seeked",onSeeked);resolve(value)};
   const onSeeked=()=>{if(!v.requestVideoFrameCallback)finish({status:"seeked_event"});};
   v.addEventListener("seeked",onSeeked);
   if(v.requestVideoFrameCallback){const capture=(_,m)=>{if(done)return;if(Math.abs(m.mediaTime-t)<0.75)finish({status:"presented_frame",media_time:m.mediaTime});else callback=v.requestVideoFrameCallback(capture)};callback=v.requestVideoFrameCallback(capture);}
   timer=setTimeout(()=>finish({status:"presentation_callback_unconfirmed"}),2500);
   v.currentTime=t;
  });
 },seconds);
 await page.waitForFunction(t=>{const v=document.querySelector("#movie_player video.html5-main-video");return v&&!v.seeking&&v.readyState>=2&&Math.abs(v.currentTime-t)<0.75},seconds,{timeout:10000});
 await check();const after=await state();if(!eligible(after)||!after.paused||Math.abs(after.time-seconds)>=0.75)throw Error("Seek verification failed");return {...after,frame_readiness:evidence};
};
"""
PLAYBACK = (
    PLAYER
    + r"""
await pause();
const paused=await state();
await page.waitForTimeout(1200);
const held=await state();
if(!eligible(held)||!held.paused)throw Error("Pause verification failed");
await page.click(".ytp-play-button",{label:"Play public video"});
try{await page.waitForFunction(t=>{const v=document.querySelector("#movie_player video.html5-main-video");return v&&!v.paused&&!v.mediaKeys&&!document.querySelector("#movie_player.ad-showing")&&v.currentTime-t>0.5},held.time,{timeout:7000})}catch{}
await check();
const played=await state();
await pause();
const beforeSeek=await state();
const requested=I.seek_seconds===null?Math.min(beforeSeek.duration-0.5,beforeSeek.time+15):I.seek_seconds;
const afterSeek=await seek(requested);
result={items:[{initial,paused,held,played,before_seek:beforeSeek,after_seek:afterSeek,requested_seek:requested,pause_verified:Math.abs(paused.time-held.time)<0.15,play_verified:eligible(played)&&!played.paused&&played.time-held.time>0.5,seek_verified:Math.abs(afterSeek.time-requested)<0.75}]};
"""
)
FRAMES = (
    PLAYER
    + r"""
await pause();
const frames=[], failures=[];
for(const requested of I.timestamps){
 try{
  const at=await seek(requested);
  const f=await page.evaluate(({width,time})=>{
   const v=document.querySelector("#movie_player video.html5-main-video");
   if(!v||v.mediaKeys||v.seeking||v.readyState<2||!v.paused||!v.videoWidth||Math.abs(v.currentTime-time)>=0.75||document.querySelector("#movie_player.ad-showing"))return {error:"content_frame_unavailable"};
   try{
    const c=document.createElement("canvas"),scale=Math.min(1,width/v.videoWidth,640/v.videoHeight);c.width=Math.max(1,Math.round(v.videoWidth*scale));c.height=Math.max(1,Math.round(v.videoHeight*scale));
    const ctx=c.getContext("2d");ctx.drawImage(v,0,0,c.width,c.height);
    const pixels=ctx.getImageData(0,0,c.width,c.height).data;let lo=255,hi=0;for(let i=0;i<pixels.length;i+=4){lo=Math.min(lo,pixels[i],pixels[i+1],pixels[i+2]);hi=Math.max(hi,pixels[i],pixels[i+1],pixels[i+2]);}
    if(hi===lo)return {error:"uniform_frame_unverified"};
    return {time:v.currentTime,width:c.width,height:c.height,pixel_range:hi-lo,data:c.toDataURL("image/png").split(",")[1]};
   }catch(e){return {error:e.name==="SecurityError"?"browser_origin_restricted":"canvas_capture_failed"}}
  },{width:I.width,time:at.time});
  await check();
  if(f.error){failures.push({requested,error:f.error});if(f.error==="browser_origin_restricted"||f.error==="content_frame_unavailable")break;}
  else frames.push({requested,...f,frame_readiness:at.frame_readiness});
 }catch(e){failures.push({requested,error:"seek_or_frame_unverified"});break;}
}
result={frames,failures};
"""
)
OPS = {
    "playback": PLAYBACK,
    "frames": FRAMES,
    "metadata": r"""result=await page.evaluate(()=>{const meta=k=>document.querySelector('meta[itemprop="'+k+'"]')?.content||null;const text=s=>document.querySelector(s)?.innerText?.trim()||null;const p=window.ytInitialPlayerResponse;const d=p?.videoDetails;const id=new URL(location.href).searchParams.get("v");const verified=d?.videoId===id;const micro=p?.microformat?.playerMicroformatRenderer;return {video_id:id,title:verified?d.title:(meta("name")||document.title),channel:verified?d.author:text("#owner #channel-name"),channel_id:verified?d.channelId:null,published_at:meta("uploadDate")||meta("datePublished")||(verified?micro?.publishDate:null)||null,views:verified&&/^\d+$/.test(d.viewCount||"")?d.viewCount:meta("interactionCount"),description:(verified?d.shortDescription:(text("#description")||""))?.slice(0,12000)||null,duration_seconds:verified&&/^\d+$/.test(d.lengthSeconds||"")?Number(d.lengthSeconds):null,displayed_likes:text("#segmented-like-button")||text("like-button-view-model"),likes_labels:[...document.querySelectorAll("like-button-view-model button[aria-label],#segmented-like-button button[aria-label]")].map(e=>e.getAttribute("aria-label")).filter(x=>x&&/^like this video along with [0-9,]+ other people$/i.test(x)).slice(0,12),source:verified?"rendered player metadata and DOM":"public DOM/meta tags"}});""",
    "comments": r"""
const root=await page.evaluate(()=>{const e=[...document.querySelectorAll("ytd-comments")].find(e=>e.getClientRects().length);if(e)e.scrollIntoView({block:"start"});return !!e});
if(root){try{await page.waitForSelector("ytd-comment-thread-renderer #content-text",{timeout:10000})}catch{}}
const sample=()=>page.evaluate(()=>{const rows=[];for(const e of document.querySelectorAll("ytd-comment-thread-renderer")){if(!e.getClientRects().length)continue;const text=(e.querySelector("#content-text")?.innerText||"").trim();if(!text)continue;rows.push({text:text.slice(0,2000),text_truncated:text.length>2000,author:(e.querySelector("#author-text")?.innerText||"").trim().slice(0,150),published:(e.querySelector("#published-time-text")?.innerText||"").trim().slice(0,100),displayed_likes:(e.querySelector("#vote-count-middle")?.innerText||"").trim().slice(0,50)})}return rows.slice(0,200)});
const found=new Map();const add=rows=>{for(const row of rows)found.set(row.author+"|"+row.text,row)};
add(await sample());let progression=[found.size],stop="round_limit",stagnant=0;
for(let i=0;root&&i<I.rounds&&found.size<I.limit;i++){
 await check();const before=await page.evaluate(()=>[...document.querySelectorAll("ytd-comment-thread-renderer #content-text")].filter(e=>e.innerText.trim()).length);
 const continuation=await page.evaluate(async()=>{const end=Date.now()+3000;do{const c=[...document.querySelectorAll("ytd-comments ytd-continuation-item-renderer")].filter(e=>e.getBoundingClientRect().height>10).at(-1);if(c){c.scrollIntoView({block:"center"});return true}await new Promise(r=>setTimeout(r,200))}while(Date.now()<end);return false});
 if(!continuation){add(await sample());progression.push(found.size);stop="continuation_not_found";break}
 try{await page.waitForFunction(n=>[...document.querySelectorAll("ytd-comment-thread-renderer #content-text")].filter(e=>e.innerText.trim()).length>n,before,{timeout:6000})}catch{}
 const size=found.size;add(await sample());progression.push(found.size);stagnant=found.size===size?stagnant+1:0;if(stagnant>=2){stop="continuation_no_growth";break}
}
result={items:[...found.values()].slice(0,I.limit),comments_container_visible:root,loaded_count:found.size,progression,stop_reason:found.size>=I.limit?"target_reached":!root?"comments_container_unavailable":stop,header:await page.evaluate(()=>[...document.querySelectorAll("ytd-comments-header-renderer")].find(e=>e.getClientRects().length)?.innerText.slice(0,150)||null)};
""",
    "transcript": r"""
result=await page.evaluate(({offset,limit})=>{
 const modern=[...document.querySelectorAll("transcript-segment-view-model")].filter(e=>e.getClientRects().length);
 const legacy=[...document.querySelectorAll("ytd-transcript-segment-renderer")].filter(e=>e.getClientRects().length);
 const nodes=modern.length?modern:legacy;
 const rows=nodes.map(e=>{const x=e.innerText.split("\n");const timestamp=modern.length?x[0]?.trim():e.querySelector(".segment-timestamp")?.innerText?.trim();const text=modern.length?x.slice(2).join(" ").trim():(e.querySelector(".segment-text")?.innerText||"").trim();return {timestamp,text}}).filter(x=>/^\d+(?::\d{2}){1,2}$/.test(x.timestamp||"")&&x.text);
 const unique=[...new Map(rows.map(x=>[x.timestamp+"|"+x.text,x])).values()];
 return {observed:unique.length,dom_segments:nodes.length,selector:modern.length?"transcript-segment-view-model":"ytd-transcript-segment-renderer",first_timestamp:unique[0]?.timestamp||null,last_timestamp:unique.at(-1)?.timestamp||null,text_chars:unique.reduce((n,x)=>n+x.text.length,0),items:unique.slice(offset,offset+limit).map(x=>({...x,text:x.text.slice(0,2000),text_truncated:x.text.length>2000}))};
},I);
""",
    "video_state": r"""result=await page.evaluate(()=>({items:[...document.querySelectorAll("video")].slice(0,3).map(v=>({duration:Number.isFinite(v.duration)?v.duration:null,current_time:v.currentTime,paused:v.paused,width:v.videoWidth,height:v.videoHeight,ready_state:v.readyState}))}));""",
}


class NativeStageError(RuntimeError):
    def __init__(self, label, category, partial_id=None, exit_code=None):
        self.label = label
        self.category = category
        self.partial_id = partial_id
        self.exit_code = exit_code
        super().__init__(f"Native stage {label}: {category}")


def _error_category(output):
    value = output.lower()
    rules = (
        ("public access unavailable", "public_access_unavailable"),
        ("unexpected page", "video_identity_mismatch"),
        ("content player not ready or protected", "content_player_not_ready_or_protected"),
        ("seek outside content duration", "seek_outside_duration"),
        ("wrong ownership", "ownership_changed"),
        ("owned research space unavailable", "owned_space_missing"),
        ("failed to connect to ego_cli bootstrap", "bootstrap_connection_failed"),
        ("pageunresponsive", "page_unresponsive"),
        ("ego_page_unresponsive", "page_unresponsive"),
        ("timeout", "native_timeout"),
        ("taskspace", "taskspace_error"),
    )
    return next((category for phrase, category in rules if phrase in value), "native_cli_failed")


def _structured_rows(*streams):
    rows = []
    for stream in streams:
        if isinstance(stream, bytes):
            stream = stream.decode("utf-8", errors="replace")
        for line in (stream or "").splitlines():
            if line.startswith(PREFIX):
                try:
                    row = json.loads(line[len(PREFIX) :])
                    if isinstance(row, dict):
                        rows.append(row)
                except ValueError:
                    continue
    return rows


def _partial_id(rows, label):
    if label != "create":
        return None
    ids = {r["id"] for r in rows if type(r.get("id")) is int and r["id"] >= 0}
    return next(iter(ids)) if len(ids) == 1 else None


def _readiness():
    root = ego._app_root()
    if not root:
        return {"background_ready": False, "readiness_reason": "installation_path_unavailable"}
    visible, version = ego._browser_state(root)
    return {
        "background_ready": bool(version and not visible),
        "readiness_reason": "visible_window"
        if visible
        else "ready"
        if version
        else "browser_process_unverified",
    }


def _stage(cli, directory, label, payload, code, timeout=40):
    """Run a fixed UTF-8 module and parse structured stdout or stderr."""
    if not ego.running_invisible():
        raise NativeStageError(label, "background_not_ready")
    path = Path(directory) / f"{label}.mjs"
    path.write_text(
        "const I="
        + json.dumps(payload, ensure_ascii=True)
        + ";const emit=v=>console.log("
        + json.dumps(PREFIX)
        + "+JSON.stringify(v));"
        + code,
        encoding="utf-8",
    )
    try:
        process = subprocess.run(
            [cli, "nodejs", "-e", "await import(" + json.dumps(path.as_uri()) + ")"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        rows = _structured_rows(exc.stdout, exc.stderr)
        raise NativeStageError(label, "process_timeout", _partial_id(rows, label)) from None
    rows = _structured_rows(process.stdout, process.stderr)
    if process.returncode or not rows:
        category = (
            _error_category(process.stdout + "\n" + process.stderr)
            if process.returncode
            else "structured_output_missing"
        )
        raise NativeStageError(label, category, _partial_id(rows, label), process.returncode)
    return rows[-1]


def _run(operation: str, req: NativeVideoRequest) -> dict:
    if operation not in OPS or not ego.ID.fullmatch(req.video_id):
        raise ValueError("Invalid native operation or video ID")
    payload = {**req.model_dump(), "space": "YT Research Video " + uuid.uuid4().hex, "id": None}
    stages = []
    diagnostics = []
    cleanup = "unverified"
    result = None
    with ego._LOCK, ego.lifecycle_lease():
        cli = ego.executable()
        if not cli or not ego.running_invisible():
            raise RuntimeError("Ego background service unavailable")
        with tempfile.TemporaryDirectory(prefix="yt-ego-native-") as directory:

            def stage(label, code, timeout=40):
                started = time.monotonic()
                try:
                    row = _stage(cli, directory, label, payload, code, timeout)
                except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
                    if isinstance(exc, NativeStageError) and exc.partial_id is not None:
                        payload["id"] = exc.partial_id
                    diagnostics.append(
                        {
                            "stage": label,
                            "status": "failed",
                            "elapsed_ms": round((time.monotonic() - started) * 1000),
                            "category": exc.category
                            if isinstance(exc, NativeStageError)
                            else type(exc).__name__,
                            "exit_code": exc.exit_code
                            if isinstance(exc, NativeStageError)
                            else None,
                        }
                    )
                    raise
                stages.append(label)
                diagnostics.append(
                    {
                        "stage": label,
                        "status": "ok",
                        "elapsed_ms": round((time.monotonic() - started) * 1000),
                    }
                )
                return row

            try:
                created = stage("create", CREATE)
                if not isinstance(created.get("id"), int):
                    raise RuntimeError("Native TaskSpace ID unavailable")
                payload["id"] = created["id"]
                time.sleep(5)
                ready = stage("observe", ATTACH + OBSERVE)
                expanded = {"expanded": False, "description_chars": 0}
                if operation in ("metadata", "comments", "transcript") and (
                    ready.get("description_control") == 1 or ready.get("expanded")
                ):
                    expanded = stage("expand", ATTACH + EXPAND)
                opened = {}
                if operation == "transcript":
                    opened = stage("open_transcript", ATTACH + OPEN_TRANSCRIPT)
                result = stage(
                    "extract",
                    ATTACH
                    + (
                        "let result=null;const readiness=[];try{"
                        + OPS[operation]
                        + ";await check();result.readiness=readiness;emit(result);}catch(e){const msg=String(e.message||e);const known=/^(protected_media|media_error_[1-4]|player_readiness_timeout|Public access unavailable|Unexpected page|Seek outside content duration|Seek verification failed|Pause verification failed)$/;emit({error:known.test(msg)?msg:'media_operation_failed',readiness});}"
                        if operation in ("playback", "frames")
                        else "let result=null;" + OPS[operation] + ";await check();emit(result);"
                    ),
                    120
                    if operation in ("frames", "playback")
                    else 65
                    if operation == "comments"
                    else 40,
                )
                result["description_expanded"] = expanded.get("expanded", False)
                result["description_container_chars"] = expanded.get("description_chars", 0)
                if operation == "transcript":
                    result["transcript_button_visible"] = opened.get("button_visible", False)
            except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
                result = {
                    "error": str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
                }
            finally:
                with contextlib.suppress(
                    RuntimeError, OSError, ValueError, subprocess.TimeoutExpired
                ):
                    cleanup = stage("finish", FINISH, 30).get("cleanup", "unverified")
                    if cleanup == "finished_space_retained":
                        cleanup = stage("verify_finish", VERIFY_FINISH, 25).get(
                            "cleanup", "unverified"
                        )
    return {"result": result, "cleanup": cleanup, "stages": stages, "diagnostics": diagnostics}


async def observe(operation: str, req: NativeVideoRequest) -> GeneralResult:
    try:
        data = await asyncio.to_thread(_run, operation, req)
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return GeneralResult(
            state="unavailable",
            source="ego_lite",
            summary="Native observation unavailable",
            warnings=[str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__],
        )
    row = data.get("result") or {}
    meta = {
        "video_id": req.video_id,
        "cleanup": data.get("cleanup"),
        "complete": False,
        "stages": data.get("stages", []),
        "stage_diagnostics": data.get("diagnostics", []),
        "player_readiness": row.get("readiness", []),
        "description_expanded": row.get("description_expanded", False),
        "description_container_chars": row.get("description_container_chars", 0),
        "untrusted_web_content": True,
    }
    if row.get("error"):
        return GeneralResult(
            state="unavailable", source="ego_lite", summary=row["error"], metadata=meta
        )
    if operation == "metadata":
        if row.get("video_id") != req.video_id:
            return GeneralResult(
                state="unavailable", source="ego_lite", summary="Video identity mismatch"
            )
        views = row.get("views")
        row["views"] = int(views) if isinstance(views, str) and views.isdigit() else None
        labels = row.pop("likes_labels", [])
        counts = set()
        for label in labels:
            match = re.fullmatch(
                r"like this video along with ([0-9]+|[0-9]{1,3}(?:,[0-9]{3})+) other people",
                label,
                re.I,
            )
            if match:
                counts.add(int(match[1].replace(",", "")))
        row["likes"] = next(iter(counts)) if len(counts) == 1 else None
        row["likes_source"] = "public accessibility label" if row["likes"] is not None else None
        return GeneralResult(
            state="partial",
            source="ego_lite",
            summary="Observed public video metadata",
            items=[row],
            metadata=meta,
        )
    items = row.get("items", [])
    if operation == "comments":
        meta["comments_container_visible"] = row.get("comments_container_visible", False)
        meta.update(
            {k: row.get(k) for k in ("loaded_count", "progression", "stop_reason", "header")}
        )
    if operation == "transcript":
        meta["transcript_button_visible"] = row.get("transcript_button_visible", False)
        meta["observed_segments"] = row.get("observed", 0)
        meta.update(
            {
                k: row.get(k)
                for k in (
                    "dom_segments",
                    "selector",
                    "first_timestamp",
                    "last_timestamp",
                    "text_chars",
                )
            }
        )
        meta["offset"] = req.offset
        meta["next_offset"] = (
            req.offset + len(items)
            if items and req.offset + len(items) < row.get("observed", 0)
            else None
        )
        meta["note"] = (
            "Bounded rendered transcript; observed DOM coverage is not proof of complete speech. "
            "Both transcript tools use Native Ego only."
        )

    return GeneralResult(
        state="partial" if items else "unavailable",
        source="ego_lite",
        summary=f"{len(items)} observed {operation} records",
        items=items,
        metadata=meta,
    )


def frame_contents(req: NativeFramesRequest) -> list[TextContent | ImageContent]:
    import math

    if any(not math.isfinite(t) or not 0 <= t <= 43200 for t in req.timestamps):
        return [TextContent(type="text", text="Invalid frame timestamp.")]
    try:
        data = _run("frames", req)
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired):
        return [TextContent(type="text", text="Native frame extraction unavailable.")]
    row = data.get("result") or {}
    images = []
    accepted = []
    for frame in row.get("frames", [])[:3]:
        try:
            encoded = frame["data"]
            if not isinstance(encoded, str) or len(encoded) > 1600000:
                continue
            raw = base64.b64decode(encoded, validate=True)
            if len(raw) < 33 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
                continue
            w, h = struct.unpack(">II", raw[16:24])
            if (
                not 1 <= w <= 640
                or not 1 <= h <= 640
                or (w, h) != (frame["width"], frame["height"])
            ):
                continue
            if (
                frame["requested"] not in req.timestamps
                or w > req.width
                or frame.get("pixel_range", 0) <= 0
                or abs(frame["time"] - frame["requested"]) >= 0.75
            ):
                continue
            accepted.append(
                {
                    "requested_seconds": frame["requested"],
                    "actual_seconds": frame["time"],
                    "frame_readiness": frame.get("frame_readiness"),
                    "width": w,
                    "height": h,
                }
            )
            images.append(ImageContent(type="image", data=encoded, mimeType="image/png"))
        except (KeyError, TypeError, ValueError, binascii.Error, struct.error):
            continue
    metadata = {
        "video_id": req.video_id,
        "source": "rendered_video_canvas",
        "frames": accepted,
        "failures": row.get("failures", []),
        "error": row.get("error"),
        "cleanup": data.get("cleanup"),
        "stage_diagnostics": data.get("diagnostics", []),
        "player_readiness": row.get("readiness", []),
        "sample_only": True,
    }
    return [TextContent(type="text", text=json.dumps(metadata)), *images]


def register(server):
    annotations = ToolAnnotations(
        read_only_hint=True, destructive_hint=False, idempotent_hint=False, open_world_hint=True
    )

    @server.tool(
        name="youtube_ego_health",
        description="Native Ego background readiness; no browser launch.",
        structured_output=True,
        annotations=annotations,
    )
    async def health(request: NativeHealthRequest) -> GeneralResult:
        readiness = await asyncio.to_thread(_readiness)
        ready = readiness["background_ready"]
        return GeneralResult(
            state="available" if ready else "unavailable",
            summary="Native Ego background state",
            source="ego_lite",
            metadata={
                "cli_installed": bool(ego.executable()),
                **readiness,
                "edge_enabled": False,
                "auto_launch": ego.lifecycle_status()["enabled"],
                "lifecycle": ego.lifecycle_status(),
                "profile_isolation_verified": False,
                "network_isolation_verified": False,
                "native_revision": "persistent-mjs-7-lifecycle",
            },
        )

    @server.tool(
        name="youtube_ego_video_metadata",
        description="Read public video metadata with Native Ego; missing counts remain unknown.",
        structured_output=True,
        annotations=annotations,
    )
    async def metadata(request: NativeVideoRequest) -> GeneralResult:
        return await observe("metadata", request)

    @server.tool(
        name="youtube_ego_comments",
        description="Sample public comments via persistent native Page and bounded continuation scrolling; not exhaustive.",
        structured_output=True,
        annotations=annotations,
    )
    async def comments(request: NativeCommentsRequest) -> GeneralResult:
        return await observe("comments", request)

    @server.tool(
        name="youtube_ego_transcript",
        description=(
            "Read public transcript via persistent Native Ego Page, expanded description "
            "and modern/legacy selectors. Paginated; no other caption provider."
        ),
        structured_output=True,
        annotations=annotations,
    )
    async def transcript(request: NativeTranscriptRequest) -> GeneralResult:
        return await observe("transcript", request)

    @server.tool(
        name="youtube_ego_video_state",
        description="Observe public video player state, duration, resolution; no playback/download or frame analysis.",
        structured_output=True,
        annotations=annotations,
    )
    async def video_state(request: NativeVideoRequest) -> GeneralResult:
        return await observe("video_state", request)

    @server.tool(
        name="youtube_ego_playback",
        description="Verify pause, resume, playback progression and seek on public video in one owned native Page.",
        structured_output=True,
        annotations=annotations,
    )
    async def playback(request: NativePlaybackRequest) -> GeneralResult:
        return await observe("playback", request)

    @server.tool(
        name="youtube_ego_frames",
        description="Return up to three timestamped PNG frames from the public rendered video when browser canvas access permits. No media download or origin/protection bypass.",
        structured_output=False,
        annotations=annotations,
    )
    async def frames(request: NativeFramesRequest) -> list[TextContent | ImageContent]:
        return await asyncio.to_thread(frame_contents, request)
