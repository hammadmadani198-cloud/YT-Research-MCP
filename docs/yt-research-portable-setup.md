# YT Research: portable Windows setup

This is the current general-profile installation, not the historical Phase 8 niche profile.
The source package can be cloned or extracted to any Windows directory. It does not
contain the author's virtual environment, database, API keys, tunnel, browser profile,
third-party Go binary or Watch engine. Install local prerequisites on each machine.

## Install or update

Install Python 3.12 (verified baseline), Git if cloning, and Microsoft Edge (or allow the
setup to download Playwright Chromium headless shell). From the checkout in PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-yt-research.ps1
```

If the Python launcher cannot find 3.12, supply the installed Python executable:

```powershell
.\scripts\setup-yt-research.ps1 -PythonExe 'C:\path\to\python.exe'
```

The script creates a checkout-local .venv, installs the current MCP, Playwright,
youtube-transcript-api and yt-dlp, checks dependencies and verifies all 16 registered
general tools without contacting YouTube. Edge is preferred; if absent, browser files
are downloaded to data/playwright-browsers. Use -SkipBrowserInstall only if the browser
will be installed separately. Re-run setup after pulling a new source version; recreate
.venv after moving the checkout to a different path or machine.

## Connect a local MCP host

Use docs/mcp-config.yt-research.example.json, replacing the placeholder checkout path
with your absolute path. The command launches scripts/run-yt-research.ps1 via stdio.
The launcher selects the general profile, disables NexLev, sets checkout-relative
runtime paths and exposes the local yt-dlp executable on PATH. It does not start a
tunnel, install a scheduled task, or expose a public server. Supply secrets via your
host's environment or protected secret configuration. Set your own YOUTUBE_API_KEY
for official API and exact metadata; without it, supported fallback paths remain
available with limited evidence. Do not commit real keys.

## Current capabilities and optional components

- 16 registered general tools: search, video details, channel uploads, browser batch,
  deep uploads, outliers, inspection, snapshots, exports, transcript and Watch tools.
- Headless/browser alias: invisible Playwright; batch up to 12 channels / 100 cards
  each / 3 workers. Hybrid combines API and browser evidence; exact filters and
  ownership require verification. See browser-research.md.
- Ego Lite: optional separate installation and onboarding. Set YT_RESEARCH_ALLOW_VISIBLE_BROWSER=1
  only when visible browser use is wanted; engine=ego requires a host with the current schema.
- Captions: transcript API and yt-dlp are installed. Optional Go fallback requires
  a locally obtained, trusted executable and permission to use it. Set
  YT_RESEARCH_GO_TRANSCRIPT_BIN to its absolute path, or place it at
  data/vendor-go-transcript/yt-transcript.exe. Source and binary are not bundled.
- Watch: four tools register, but the separate engine is not bundled. Configure
  YT_RESEARCH_WATCH_ROOT to the independently installed local Watch project if needed.
  Watch's deferred reliability limitation remains. No paid services are required
  for the core research setup; optional external services have their own terms.
- Data and snapshots are local to this checkout by default. Back them up separately.
  Do not copy personal credentials, runtime folders or database contents into GitHub.

## Verify

The setup performs an offline dependency and MCP registration check. To repeat:
```powershell
.\.venv\Scripts\python.exe .\scripts\check-yt-research.py
```
This is not a guarantee of external provider access or completeness. Test public
search, browser batch and captions through your own MCP host. For developer tests,
install the dev extra and use pytest. The unified smart collection V1 roadmap is
proposed work, not a shipped feature.
