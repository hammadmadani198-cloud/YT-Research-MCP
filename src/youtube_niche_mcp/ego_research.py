from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

# Only fixed public YouTube routes; no arbitrary URLs, credentials or scripts.
ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
CHANNEL = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
_LOCK = threading.Lock()
_CACHE = {}
TTL = 120
WORKERS = 3

# Uses the documented Ego v2 TaskSpace/Page API. No AI model calls.
EXTRACT_CARDS = r"""() => {
            if (location.hostname !== "www.youtube.com" || /captcha|unusual traffic|verify (that )?you are human|access denied/i.test(document.title+" "+(document.body?.innerText||"").slice(0,1800))) return {blocked:true, rows:[]};
            const meta = window.ytInitialData?.metadata?.channelMetadataRenderer;
            const identity = {id:meta?.externalId||null, title:meta?.title||null,
              path:location.pathname,
              canonical:document.querySelector('link[rel=canonical]')?.href||null};
            const rows = [];
            for (const card of document.querySelectorAll(
              "ytd-video-renderer,ytd-rich-item-renderer," +
              "ytd-grid-video-renderer,yt-lockup-view-model")) {
              const a = card.querySelector("a#video-title,a#video-title-link") ||
                card.querySelector("a.ytLockupMetadataViewModelTitle") ||
                card.querySelector("a.yt-lockup-metadata-view-model__title");
              if (!a) continue;
              const href = a.getAttribute("href") || "";
              if (!href.startsWith("/watch?v=") || new URLSearchParams(
                href.split("?")[1]).has("list")) continue;
              const title = (a.getAttribute("title") || a.textContent || "").trim();
              if (!title) continue;
              const channel = card.querySelector(
                "ytd-channel-name a,#channel-name a,a[href^='/@']");
              const metadata = [...card.querySelectorAll(
                "#metadata-line span,.yt-content-metadata-view-model__metadata-text," +
                ".ytContentMetadataViewModelMetadataText"
              )].map(x=>x.textContent.trim()).filter(Boolean);
              const duration = card.querySelector(
                "ytd-thumbnail-overlay-time-status-renderer #text,.yt-badge-shape__text");
              rows.push({href,title,channel:channel?.textContent?.trim()||null,channel_href:channel?.getAttribute("href")||null,metadata,duration:duration?.textContent?.trim()||null});
            }
            return {blocked:false,rows,identity};
}
"""

_SCRIPT = (
    r"""
const task = await taskSpace(INPUT.space);
if(task.name!==INPUT.space||task.ownership!=="agent")throw Error("TaskSpace ownership mismatch");
const results = [];
try {
  const pages = [task.page("p1")];
  for (let i=1; i<Math.min(INPUT.workers, INPUT.jobs.length); i++) {
    pages.push(await task.newPage());
  }
  let next = 0;
  await Promise.all(pages.map(async page => {
    while (next < INPUT.jobs.length) {
      const job = INPUT.jobs[next++];
      const seen = new Map();
      let warning = null;
      let identity = null;
      try {
        await page.goto(job.url, {timeout: 35000});
        await page.waitForFunction(() => Boolean(document.querySelector(
          "ytd-video-renderer,ytd-rich-item-renderer,ytd-grid-video-renderer,yt-lockup-view-model"
        )), undefined, {timeout: 15000});
        let stagnant = 0;
        for (let round=0; round<8 && seen.size<job.limit && stagnant<2; round++) {
          const data = await page.evaluate("""
    + EXTRACT_CARDS
    + r""");
          if (data.blocked) { warning="Unexpected page; stopped."; break; }
          identity = data.identity;
          if (/^UC[A-Za-z0-9_-]{22}$/.test(job.key) &&
              (identity?.id !== job.key || !identity.path.endsWith("/videos"))) {
            warning="Channel page identity mismatch or unavailable."; seen.clear(); break;
          }
          const before=seen.size;
          for (const row of data.rows) seen.set(row.href.split("&")[0],row);
          stagnant = seen.size === before ? stagnant+1 : 0;
          if (seen.size>=job.limit || stagnant>=2) break;
          await page.evaluate(() => window.scrollTo(0,document.documentElement.scrollHeight));
          await page.waitForTimeout(1400);
        }
      } catch (_) { warning="Page unavailable, restricted, or timed out; no bypass attempted."; }
      results.push({key:job.key,rows:[...seen.values()].slice(0,job.limit),warning,identity});
    }
  }));
} finally {
  await task.finish({keep:[]});
}
console.log("YT_EGO_RESULT:"+JSON.stringify(results));
"""
)


def _app_root() -> Path | None:
    local = os.getenv("LOCALAPPDATA")
    return Path(local) / "Citro Labs" / "ego lite" / "Application" if local else None


def _browser_state(root: Path) -> tuple[bool, str | None]:
    """Inspect the main browser process even when its last window is closed."""
    if os.name != "nt" or not (root / "ego.exe").is_file():
        return False, None
    command = (
        "$p=Get-Process -Name ego -ErrorAction SilentlyContinue | "
        "Where-Object {$_.Path -eq (Join-Path $env:LOCALAPPDATA "
        r"'Citro Labs\ego lite\Application\ego.exe')} | "
        "ForEach-Object {$m=$_.Modules | Where-Object {$_.ModuleName -eq 'chrome.dll'} | "
        "Select-Object -First 1; if($m){[pscustomobject]@{"
        "version=$m.FileVersionInfo.FileVersion;visible=($_.MainWindowHandle -ne 0)}}};"
        "$p | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0 and proc.stdout.strip():
            rows = json.loads(proc.stdout)
            if isinstance(rows, dict):
                rows = [rows]
            rows = [
                r for r in rows if re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", str(r.get("version", "")))
            ]
            if rows:
                selected = next((r for r in rows if r.get("visible")), rows[0])
                return any(r.get("visible") for r in rows), selected["version"]
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return False, None


def _installed_cli(root: Path) -> Path | None:
    """Match the active browser build during a staged Windows update."""
    _, version = _browser_state(root)
    if version:
        path = root / version / "ego-browser.exe"
        if path.is_file():
            return path
    return None


def executable() -> str | None:
    configured = os.getenv("YT_RESEARCH_EGO_CLI")
    if configured:
        candidate = Path(configured)
    else:
        root = _app_root()
        matching = _installed_cli(root) if root else None
        candidate = matching or (root / "Current" / "ego-browser.exe" if root else None)
        if not candidate or not candidate.is_file():
            found = shutil.which("ego-browser.exe") or shutil.which("ego-browser")
            candidate = Path(found) if found else None
    if candidate and candidate.is_file() and candidate.suffix.lower() == ".exe":
        return str(candidate.resolve())
    return None


def search_job(query: str, limit: int) -> dict:
    return {
        "key": query,
        "url": "https://www.youtube.com/results?" + urlencode({"search_query": query}),
        "limit": limit,
    }


def channel_job(channel_id: str, limit: int) -> dict:
    if not CHANNEL.fullmatch(channel_id):
        raise ValueError("invalid channel id")
    return {
        "key": channel_id,
        "url": f"https://www.youtube.com/channel/{channel_id}/videos",
        "limit": limit,
    }


def verified_page(identity: dict | None, key: str) -> bool:
    if not identity or identity.get("id") != key:
        return False
    path = str(identity.get("path", ""))
    if not path.endswith("/videos"):
        return False
    if path.startswith("/channel/") and path != f"/channel/{key}/videos":
        return False
    canonical = urlsplit(str(identity.get("canonical") or ""))
    return not (
        canonical.path.startswith("/channel/") and canonical.path.rstrip("/") != f"/channel/{key}"
    )


def normalize(row: dict, key: str, identity: dict | None = None) -> dict | None:
    href = urlsplit(str(row.get("href", "")))
    if href.netloc or href.scheme or href.path != "/watch":
        return None
    vid = parse_qs(href.query).get("v", [""])[0]
    title = row.get("title")
    if not ID.fullmatch(vid) or not isinstance(title, str) or not title.strip():
        return None
    meta = [x[:150] for x in row.get("metadata", []) if isinstance(x, str)][:12]
    # Abbreviated counts and relative dates are evidence text, never exact values.
    views_text = next(
        (x for x in meta if "view" in x.lower() or re.fullmatch(r"[0-9][0-9,.]*[KMB]", x, re.I)),
        None,
    )
    exact = re.fullmatch(r"([0-9][0-9,]*) views?", views_text or "", re.I)
    is_channel = bool(CHANNEL.fullmatch(key))
    if is_channel and not verified_page(identity, key):
        return None
    channel_id = None
    channel_href = str(row.get("channel_href") or "")
    if (
        not channel_id
        and channel_href.startswith("/channel/")
        and CHANNEL.fullmatch(channel_href[9:])
    ):
        channel_id = channel_href[9:]
    if is_channel and channel_id and channel_id != key:
        return None
    return {
        "id": vid,
        "title": title[:500],
        "url": f"https://www.youtube.com/watch?v={vid}",
        "channel": str(
            row.get("channel") or (identity.get("title") if is_channel and identity else "") or ""
        )[:250]
        or None,
        "listed_on_channel_id": key if is_channel else None,
        "channel_name_source": "card"
        if row.get("channel")
        else ("verified_listing_page" if is_channel and identity else None),
        "ownership_status": "card_channel_link" if channel_id else "not_individually_verified",
        "channel_id": channel_id,
        "published_at": None,
        "views": int(exact[1].replace(",", "")) if exact else None,
        "duration": None,
        "duration_text": row.get("duration"),
        "views_text": views_text,
        "browser_metadata": meta,
        "source": "ego_lite",
        "observed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def lifecycle_module():
    if os.name != "nt" or os.getenv("EGO_SHARED_LIFECYCLE") != "1":
        return None
    import importlib.util
    import sys

    path = Path(
        os.getenv("YT_RESEARCH_EGO_LIFECYCLE_PATH")
        or r"D:\LocalMCPs\_Shared\EgoLifecycle\ego_lifecycle.py"
    )
    if not path.is_absolute():
        raise RuntimeError("Shared Ego lifecycle path must be absolute")
    if not path.is_file():
        raise RuntimeError("Shared Ego lifecycle module unavailable")
    name = "_local_ego_lifecycle"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise RuntimeError("Shared Ego lifecycle module unavailable")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules[name] = module
    return sys.modules[name]


def lifecycle_lease(*, start=True, allow_visible=False):
    import contextlib

    module = lifecycle_module()
    return (
        module.operation(start=start, allow_visible=allow_visible)
        if module
        else contextlib.nullcontext()
    )


def lifecycle_status():
    module = lifecycle_module()
    return (
        module.status()
        if module
        else {"enabled": False, "idle_seconds": 1800, "status": "disabled"}
    )


def running_invisible() -> bool:
    if os.name != "nt":
        return False
    root = _app_root()
    if not root:
        return False
    visible, version = _browser_state(root)
    return bool(version and not visible)


def _invoke(cli: str, script: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [cli, "nodejs"],
        input=script,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=75,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _bootstrap_error(result: subprocess.CompletedProcess) -> bool:
    return bool(
        result.returncode
        and "failed to connect to ego_cli bootstrap"
        in (result.stdout + "\n" + result.stderr).lower()
    )


def _run(jobs: list[dict]) -> list[dict]:
    payload = {"jobs": jobs, "workers": WORKERS, "space": "YT Research " + uuid.uuid4().hex[:12]}
    script = "const INPUT=" + json.dumps(payload, ensure_ascii=True) + ";" + _SCRIPT
    # Direct executable invocation; no shell interpolation.
    with _LOCK:
        key = json.dumps(jobs, sort_keys=True)
        now = time.monotonic()
        cached = _CACHE.get(key)
        if cached and now - cached[0] < TTL:
            return json.loads(cached[1])
        with lifecycle_lease():
            cli = executable()
            if not cli:
                raise RuntimeError("Ego Lite CLI not installed or onboarding incomplete")
            if not running_invisible():
                raise RuntimeError("Ego Lite background service unavailable or visible; no auto-launch fallback")
            result = _invoke(cli, script)
            if result.returncode:
                if _bootstrap_error(result):
                    raise RuntimeError("Ego Lite bootstrap unavailable; no relaunch or retry")
                raise RuntimeError("Ego Lite CLI failed; no browser fallback")
            lines = [
                x
                for x in (result.stdout + "\n" + result.stderr).splitlines()
                if x.startswith("YT_EGO_RESULT:")
            ]
            if not lines:
                raise RuntimeError("Ego Lite returned no structured output")
            batches = json.loads(lines[-1].split(":", 1)[1])
            output = []
            for batch in batches:
                seen = {}
                for row in batch.get("rows", []):
                    record = normalize(row, batch["key"], batch.get("identity"))
                    if record:
                        seen.setdefault(record["id"], record)
                output.append(
                    {
                        "key": batch["key"],
                        "items": list(seen.values()),
                        "warning": batch.get("warning"),
                    }
                )
            if any(b["items"] for b in output) and not any(b["warning"] for b in output):
                if len(_CACHE) >= 64:
                    _CACHE.pop(next(iter(_CACHE)))
                _CACHE[key] = (time.monotonic(), json.dumps(output))
            return output


async def collect(jobs: list[dict]) -> list[dict]:
    if not 1 <= len(jobs) <= 12:
        raise ValueError("1–12 browser jobs per request")
    # Bound each CLI invocation to at most one wave; preserve completed waves.
    output = []
    deadline = time.monotonic() + 150
    for start in range(0, len(jobs), WORKERS):
        if time.monotonic() >= deadline:
            output.extend(
                {"key": job["key"], "items": [], "warning": "Batch budget exhausted"}
                for job in jobs[start:]
            )
            break
        wave = jobs[start : start + WORKERS]
        try:
            output.extend(await asyncio.to_thread(_run, wave))
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            output.extend(
                {
                    "key": job["key"],
                    "items": [],
                    "warning": str(exc)
                    if isinstance(exc, RuntimeError)
                    else f"Ego wave unavailable ({type(exc).__name__})",
                }
                for job in wave
            )
            # Avoid repeatedly launching a broken or unavailable browser.
            output.extend(
                {"key": job["key"], "items": [], "warning": "Not attempted after browser failure"}
                for job in jobs[start + WORKERS :]
            )
            break
    return output
