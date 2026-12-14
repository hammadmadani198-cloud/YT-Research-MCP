# YT Research — YouTube Research MCP

A Python MCP server for evidence-grounded public YouTube research.
**23 registered general research tools**, including Native Ego browser research,
video metadata, comments, transcript panel, playback checks and rendered PNG frames.

## Capabilities
- Search public videos and retrieve public video/channel metadata.
- Native Ego browser discovery and channel batches (up to 12 channels,
  100 requested cards each, 3 workers); optional API metadata verification.
- Auto, hybrid, ego, browser and headless modes; browser/headless are Native
  Ego aliases. Edge and Playwright are disabled.
- Seven native watch-page tools for metadata, comments, transcript panel,
  video state, playback, rendered frames and health. Results may be partial.
- Paginate up to 300 uploads; identify provisional 2x/5x/10x
  current-view age-cohort outliers and recent 30/90-day publishing windows.
- Plan four video-inspection stages and review evidence-labelled Watch jobs.
- Save public view snapshots for future actual historical view checkpoints.
- Export evidence as local JSON/CSV. Local data is not shared.
- Both transcript tools use Native Ego exclusively, reading the public
  transcript panel. JSON/text and approximate SRT are supported by
  youtube_get_transcript; language and full coverage are unverified.
  No Transcript API, yt-dlp or Go caption fallback.

## Portable Windows setup (Python 3.12+)
Clone or extract the source into any Windows directory. Run:
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup-yt-research.ps1

The installer creates a local virtual environment, installs the MCP
and yt-dlp for metadata research, and verifies all 23 tool registrations.
No Playwright or Chromium download is needed. Install and onboard Ego Lite
separately; its invisible background service must be available.
The optional shared lifecycle manager is separate and not bundled.
No paid API is needed for core setup.

Connect the local host using docs/mcp-config.yt-research.example.json
and replace its checkout path placeholder. The stdio launcher is
scripts/run-yt-research.ps1. Supply your own YOUTUBE_API_KEY through the
host environment for official API metadata. Optional Watch paths
must refer to separately installed local components. Re-run setup after
updating the source; recreate the virtual environment if relocating it.

Full instructions: docs/yt-research-portable-setup.md.
Browser behavior: docs/browser-research.md.
Unified collection V1 is a proposed roadmap, not an implemented upgrade.

## Important limitations
- Ratios use current lifetime views, NOT actual historical Day-7/30 views.
- Historical milestones exist only if actual past snapshots were saved.
- WatchMCP is optional and separate; its source, media and model credentials
  are NOT bundled with this repository. Video reliability needs live validation.
- Old niche/F1-F23 implementation remains for rollback but is disabled with
  YT_RESEARCH_GENERAL=1. NexLev is disabled in the active profile.
- No private analytics, local databases, model keys or user media are included.
- Transcripts are returned only on demand; they are not stored in this repo.
  Third-party captions can be unavailable, blocked, or subject to reuse rules.
- See docs/yt-research-outlier-inspection-v1-2026-11-05.md for methodology.

## Sharing and future updates
GitHub repository starts private. Share by inviting collaborators.
For public sharing, first review privacy, copyrights and dependencies.
To sync future committed changes, authorize GitHub CLI and install
the source post-commit hook using:
  python scripts/sync-github-share.py --install-hook
Each push uses a temporary GitHub checkout under the source data directory
and removes it afterward. No permanent duplicate checkout is required.

No open-source license has been selected. Public visibility by itself
does not grant third-party reuse rights.
