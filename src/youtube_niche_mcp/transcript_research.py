"""Timestamped public transcript panels, exclusively through Native Ego."""

from __future__ import annotations

import re
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from youtube_niche_mcp import native_video_research as native
from youtube_niche_mcp.general_research import GeneralResult

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
LANGUAGE = re.compile(r"^[a-zA-Z]{2,3}(?:[-_][a-zA-Z0-9]{2,8}){0,2}$")


class TranscriptRequest(BaseModel):
    video_id: str = Field(
        default="", max_length=2048, description="11-character ID or HTTPS YouTube URL"
    )
    languages: list[str] = Field(default_factory=lambda: ["en"], min_length=1, max_length=4)
    offset: int = Field(default=0, ge=0, le=100000)
    limit: int = Field(default=150, ge=1, le=300)
    output_format: Literal["json", "text", "srt"] = "json"


class _PanelRequest(native.NativeTranscriptRequest):
    # One page plus a lookahead cue in the same owned browser space.
    offset: int = Field(default=0, ge=0, le=100000)
    limit: int = Field(default=151, ge=1, le=301)


def _resolve_id(value: str) -> str | None:
    if VIDEO_ID.fullmatch(value):
        return value
    try:
        parts = urlsplit(value)
        if parts.scheme != "https" or parts.username or parts.password or parts.port:
            return None
        if parts.hostname in {"www.youtube.com", "youtube.com", "m.youtube.com"}:
            if parts.path == "/watch":
                candidate = parse_qs(parts.query).get("v", [""])[0]
            elif parts.path.startswith(("/shorts/", "/live/")):
                candidate = parts.path.split("/", 2)[2]
            else:
                return None
        elif parts.hostname == "youtu.be":
            candidate = parts.path.lstrip("/")
        else:
            return None
    except ValueError:
        return None
    return candidate if VIDEO_ID.fullmatch(candidate) else None


def _valid_languages(languages: list[str]) -> bool:
    return all(isinstance(s, str) and LANGUAGE.fullmatch(s) for s in languages)


def _seconds(value: object) -> int | None:
    if not isinstance(value, str) or not re.fullmatch(r"\d{1,6}(?::\d{2}){1,2}", value):
        return None
    fields = [int(x) for x in value.split(":")]
    if any(x >= 60 for x in fields[1:]):
        return None
    return sum(x * 60**i for i, x in enumerate(reversed(fields)))


def _clock(seconds: float) -> str:
    n = round(max(0, seconds) * 1000)
    h, rem = divmod(n, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


async def get_transcript(req: TranscriptRequest) -> GeneralResult:
    vid = _resolve_id(req.video_id)
    if vid is None or not _valid_languages(req.languages):
        return GeneralResult(state="invalid_input", summary="Invalid YouTube ID/URL or language")
    try:
        observed = await native.observe(
            "transcript", _PanelRequest(video_id=vid, offset=req.offset, limit=req.limit + 1)
        )
    except (RuntimeError, OSError, ValueError, TimeoutError) as exc:
        return GeneralResult(
            state="unavailable",
            source="ego_lite",
            summary="Native transcript unavailable",
            metadata={"provider_policy": "native_ego_only", "go_fallback_configured": False},
            warnings=[type(exc).__name__, "No alternative provider called."],
        )
    meta = {
        **observed.metadata,
        "video_id": vid,
        "language": None,
        "language_verified": False,
        "requested_languages": req.languages,
        "caption_type": "unknown",
        "provider_diagnostics": [],
        "go_fallback_configured": False,
        "provider_policy": "native_ego_only",
        "total_segments": observed.metadata.get("observed_segments"),
        "offset": req.offset,
        "next_offset": None,
        "output_format": req.output_format,
        "content": "",
        "video_url": f"https://www.youtube.com/watch?v={vid}",
        "complete": False,
    }
    warnings = list(observed.warnings)
    warnings.append("Native Ego only; language selection and full speech coverage are unverified.")
    if observed.state == "unavailable" or not observed.items:
        return GeneralResult(
            state="unavailable",
            source="ego_lite",
            summary=observed.summary,
            metadata=meta,
            warnings=warnings,
        )
    raw = observed.items[: req.limit + 1]
    page = raw[: req.limit]
    rows = []
    omitted = 0
    for i, row in enumerate(page):
        start = _seconds(row.get("timestamp"))
        content = row.get("text")
        if start is None or not isinstance(content, str) or not content.strip():
            omitted += 1
            continue
        next_start = _seconds(raw[i + 1].get("timestamp")) if i + 1 < len(raw) else None
        rows.append(
            {
                "start": float(start),
                "duration": None,
                "text": content,
                "timestamp": row["timestamp"],
                "text_truncated": bool(row.get("text_truncated")),
                "estimated_end": next_start
                if next_start is not None and next_start > start
                else None,
                "cue_index": req.offset + i + 1,
            }
        )
    total = meta["total_segments"]
    if len(raw) > req.limit or (isinstance(total, int) and req.offset + len(page) < total):
        meta["next_offset"] = req.offset + len(page)
    if omitted:
        warnings.append(f"{omitted} malformed visible cues omitted.")
    if req.output_format == "text":
        meta["content"] = "\n".join(f"[{r['timestamp']}] {r['text']}" for r in rows)
    elif req.output_format == "srt":
        usable = [r for r in rows if r["estimated_end"] is not None]
        meta["content"] = "\n\n".join(
            f"{r['cue_index']}\n{_clock(r['start'])} --> {_clock(r['estimated_end'])}\n{r['text']}"
            for r in usable
        )
        meta["srt_approximate"] = True
        meta["srt_omitted_cues"] = len(rows) - len(usable)
        warnings.append(
            "SRT ends estimated from next visible cue; cues without an end estimate omitted."
        )
    return GeneralResult(
        state="partial" if rows else "unavailable",
        summary=f"{len(rows)} observed native transcript cues",
        source="ego_lite",
        items=rows if req.output_format == "json" else [],
        metadata=meta,
        warnings=warnings,
    )


def register(server) -> None:
    @server.tool(
        name="youtube_get_transcript",
        description=(
            "Read public transcript panels via Native Ego only. No other caption provider. "
            "JSON/text and approximate SRT; language and full coverage unverified."
        ),
        structured_output=True,
        annotations=ToolAnnotations(
            read_only_hint=True, destructive_hint=False, open_world_hint=True
        ),
    )
    async def do_transcript(request: TranscriptRequest) -> GeneralResult:
        return await get_transcript(request)
