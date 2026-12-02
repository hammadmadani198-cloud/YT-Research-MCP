# Public browser research

## Modes
- `auto`: YouTube Data API, then yt-dlp, then headless when no primary items.
- `headless`: Playwright with installed Microsoft Edge or bundled Chromium; no visible browser window.
- `browser`: legacy alias for invisible headless mode.
- `ego`: optional visible Ego Lite mode, disabled unless the local operator sets `YT_RESEARCH_ALLOW_VISIBLE_BROWSER=1`.
- `hybrid`: combine primary and headless evidence; filtered primary results are not mixed with unfiltered browser cards.

For search and channel uploads, choose `engine`. For `youtube_browser_channel_batch`, pass 1-12 unique UC channel IDs and `max_results` 1-100 per channel. Default engine is headless. Set `enrich_metadata: false` for browser-only operation; otherwise the server may use the configured YouTube Data API to verify ownership and fill exact fields, in groups of 50 IDs. No AI provider is needed. Exact data is never inferred from abbreviations.

## Setup
Run from the project root in the existing virtual environment:
```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[headless]"
```
Installed Microsoft Edge is preferred; for systems without Edge:
```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path (Get-Location) 'data\playwright-browsers'
.\.venv\Scripts\python.exe -m playwright install --only-shell chromium
```
For Ego Lite, install from https://lite.ego.app/, complete onboarding, and verify `ego-browser nodejs -e "console.log('ready')"`. The adapter detects the running browser version and normally launches the browser if needed. One bootstrap retry is allowed. No account login, cookie import, proxy bypass, or security-setting changes are required.

## Evidence and limits
Channel page external ID and videos route are checked; conflicting canonical/channel paths are rejected. `listed_on_channel_id` is listing evidence, not individual upload ownership. `channel_name_source` identifies page-title versus card evidence. `ownership_status` distinguishes card links, unverified ownership and Data API verification. Conflicting API ownership is excluded; unavailable API records remain unverified. `browser_evidence` preserves raw values. Browser search ranking and publication date filters are not guaranteed; use API for those. Results can be partial even when a page loads. Browser pagination and site layout limit completeness, especially 100-video requests. The per-target counts and warnings expose shortages. Three workers; bounded headless queue, per-channel and overall budgets; Ego batches run in waves and retain completed waves. A blocked or unavailable page is not bypassed.

## Troubleshooting
Check MCP health and dependencies; use headless if a visible Ego window is undesirable. If Ego bootstrap fails, open it normally, finish onboarding, and ensure matching installed CLI version. If headless fails, verify Edge or Chromium availability and network access. Retry smaller batches if timeout or busy. Do not restart unrelated tunnels or processes. Tests: `python -m pytest -q -p no:cacheprovider`; lint: `python -m ruff check src tests`; dependency check: `python -m pip check`.
