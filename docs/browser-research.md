# Native Ego browser research

## Modes
- auto: YouTube Data API, then yt-dlp; Native Ego if no primary items and the CLI is available.
- ego, browser, headless: the same Native Ego backend. Edge and Playwright are disabled.
- hybrid: combine primary and native browser evidence; retain verified metadata and filters.

Browser batch accepts up to 12 unique channel IDs, up to 100 cards per channel,
and three workers. Default engine is ego. Set enrich_metadata=false for browser-only
collection; otherwise API verification can fill exact fields in groups of 50.

## Installation and readiness

Follow yt-research-portable-setup.md. Install and onboard Ego Lite separately and
provide an available background service with no visible browser window. Use
youtube_ego_health to inspect readiness. Native research does not automatically open
a visible browser or launch Edge as a fallback. The optional shared lifecycle manager
is a separate local dependency and is disabled by default in the portable setup.
No account login, cookie import, proxy bypass or security-setting changes are required.

## Native watch-page tools

youtube_ego_video_metadata, youtube_ego_comments, youtube_ego_transcript,
youtube_ego_video_state, youtube_ego_playback, youtube_ego_frames and youtube_ego_health.
These tools use owned native TaskSpaces and bounded observations. Comments are samples,
transcript panel coverage is not proof of complete speech, and PNG frames are returned
only when ordinary rendered-video canvas access permits. Ads, buffering and protected
media may prevent an operation; missing data is not inferred. No ad skipping,
access-control bypass, or forced media download. Profile/network isolation is unverified.
Cleanup status is reported; retained or user-owned TaskSpaces are not taken over.

## Evidence and limits

Channel page identity and listing routes are checked. Listing membership is not
individual upload ownership; optional API verification supplies exact metadata and
excludes conflicting ownership. Relative dates and abbreviated counts remain raw.
Browser ordering and publication filters are not guaranteed. Partial results, per-target
counts and warnings identify limitations. Batches use bounded waves and preserve completed
waves. No repeated relaunch or provider cycling to evade restrictions.

## Troubleshooting

Check the native health tool, installation, background state and matching CLI version.
Retry smaller eligible requests after ordinary transient failures. Respect restrictions
and rate limits. Do not restart unrelated browsers or tunnels. Tests: python -m pytest;
dependency check: python -m pip check.
