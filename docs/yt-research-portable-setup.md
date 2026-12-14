# YT Research: portable Windows setup

This is the current 23-tool general YT Research profile. Clone or extract it to any
Windows directory. It does not contain the author's credentials, virtual environment,
browser profile, tunnel, databases, Go executable, Watch engine or shared Ego lifecycle
runtime. Install local prerequisites on each machine.

## Install or update

Install Python 3.12 (verified baseline) and Git if cloning. From the checkout:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-yt-research.ps1
```

If necessary, supply an installed Python executable with -PythonExe.
The installer creates a checkout-local .venv, installs the MCP and yt-dlp for metadata,
checks package compatibility and verifies 23 tool registrations offline.
No Playwright, Edge or Chromium download is required. The old -SkipBrowserInstall
switch is retained for compatibility only. Re-run setup after updating source;
recreate .venv after moving the checkout.

## Connect an MCP host

Use docs/mcp-config.yt-research.example.json and replace the checkout path placeholder.
The launcher selects the general profile, disables NexLev, sets checkout-relative
runtime paths, and puts local yt-dlp on PATH. It does not publish a tunnel.
Provide your own YOUTUBE_API_KEY through protected host configuration for exact
official API data. Never commit actual keys.

## Native Ego browser

Install and onboard Ego Lite separately from https://lite.ego.app/. Its background
service must be available with no visible browser window. The native adapter detects
the installed CLI; YT_RESEARCH_EGO_CLI may specify its absolute path.
Browser, headless and ego engine values all use the native Ego adapter, not Playwright.
Use youtube_ego_health to inspect readiness. If the background service is not ready,
the default standalone configuration reports unavailable; no visible window or other
browser is launched.

The original laptop optionally uses a separately installed shared lifecycle manager.
It is not included in this source package. Leave EGO_SHARED_LIFECYCLE unset on a
standalone installation. Advanced operators with that trusted compatible manager can
set EGO_SHARED_LIFECYCLE=1 and YT_RESEARCH_EGO_LIFECYCLE_PATH to its absolute
ego_lifecycle.py file path. Without a path override, the historical local Windows
manager location is used. This optional manager has its own start/idle behavior.
Do not copy the author's runtime state or lock files.

## Current capabilities

- All 16 previous general tools remain registered; seven Native Ego tools add public
  video metadata, sampled comments, paginated transcript panel reading, player state,
  playback checks, up to three timestamped PNG frames and health reporting.
- Native browser discovery and batches: up to 12 channels, 100 requested cards each,
  three workers. Exact metadata and ownership may be verified by the Data API.
- Native watch-page evidence is bounded and may be unavailable or partial.
  Advertisements, buffering, protected media and site restrictions can prevent
  playback or frame collection. No protection bypass or forced access.
- Both transcript tools use the public Native Ego transcript panel exclusively.
  The general transcript tool keeps URL/ID input, pagination, JSON/text and approximate
  SRT. Exact cue durations and language selection are unverified. If Ego or captions
  are unavailable, no alternative provider is called. yt-dlp remains for metadata.
- Watch tools remain optional and require a separately installed local engine
  configured via YT_RESEARCH_WATCH_ROOT. Its existing limitations remain.
- No private analytics, browser data, API keys, or media are bundled.

## Verify

```powershell
.\.venv\Scripts\python.exe .\scripts\check-yt-research.py
```

Offline registration does not guarantee live browser readiness or provider access.
Check youtube_ego_health and use small public research requests. See browser-research.md.
Unified collection V1 remains proposed work, not a completed feature.
