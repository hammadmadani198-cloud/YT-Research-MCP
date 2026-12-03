# Unified Smart Data Collection Engine V1

Status: proposed development roadmap, not implemented.
Baseline: source commit 7a4a081 (2026-12-02); roadmap recorded 2026-12-03.
Scope: existing general YT Research MCP tools; no new public tools required.

## Objectives

Improve coverage, correctness and efficiency of free public YouTube research.
Use existing providers according to task and data quality, not merely the first
nonempty response. Preserve existing contracts, evidence and partial results.
No paid APIs, proxies, credential sharing, access-control bypass, or artificial
quota expansion. Respect provider permissions, quotas and retention requirements.

## Current baseline

- General search and channel uploads: API and yt-dlp, with headless fallback
  for empty primary results. Browser and hybrid modes are supported.
- Video details: API then yt-dlp; improve preservation of partial API fields.
- Deep uploads and outliers: paginated Data API (up to 300 uploads) and yt-dlp.
  Headless is not yet integrated into deep collection.
- Browser batch: up to 12 channels, 100 cards per channel, 3 workers;
  optional API verification in groups of 50.
- Captions: youtube-transcript-api, yt-dlp, optional local Go executable.
- Headless is the default browser backend; legacy browser alias stays invisible.
  Explicit Ego is opt-in. Resolve connected-tool schema compatibility separately.

## Proposed provider routing

| Task | Preferred collection | Controlled supplementation |
| --- | --- | --- |
| Keyword discovery | Headless for broad relevance discovery; API for exact filters | API verification and deduplicated candidates |
| Video metadata | Data API | Fill missing compatible fields from yt-dlp |
| Channel uploads | API uploads playlist and batched details | Headless listing evidence; yt-dlp where permitted |
| Deep uploads/outliers | Verified API cohort | Additional verified candidates only, with coverage and cohort labels |
| Bulk research | Bounded headless or API batches | Verify metadata and ownership in groups of 50 |
| Captions | Existing caption providers | Coalesce duplicate calls, permitted temporary cache, respect rate limits |

## Implementation phases

1. Add a common internal collector contract and per-field evidence model.
   Keep existing tools, default inputs and response fields backward compatible.
   Distinguish discovery, metadata verification, and analysis.
2. Improve partial recovery: retain successful records and exact API fields;
   recover only missing fields or eligible candidates within request budgets.
   Deduplicate by video ID. Never silently replace missing values with zero,
   rounded browser counts, relative dates, or inferred ownership.
3. Add safe pagination and explicit coverage reporting for search and uploads.
   Separate requested, discovered, unique, verified, eligible, excluded,
   missing and returned records. Record stop reason and continuation status.
   Support larger uploads requests only after compatibility tests.
4. Integrate headless discovery into deep uploads and outliers without
   changing the existing scoring formula. Browser-only evidence must not
   enter exact-view/date/duration cohorts until the required fields are verified.
   Preserve upload-versus-listing distinctions and broadcast classifications.
5. Add bounded queues, cancellation, structured provider diagnostics, per-call
   and overall deadlines, and partial recovery after worker failure.
   Respect rate-limit responses and Retry-After; do not cycle providers to
   evade access restrictions. Avoid relaunching an unavailable browser.
6. Introduce bounded, freshness-aware cache and in-flight deduplication for
   eligible public metadata and captions, subject to provider terms and rights.
   Keep cache outside GitHub; no credentials, private profile data or raw
   research datasets in repository exports. Separate mutable stats from
   stable metadata; expose observed_at, source and cache age.
7. Add optional collection profiles only when needed: fast, deep, bulk,
   verified, and browser-only. Browser-only must not silently use Data API.
   Preserve existing engine parameters and default headless behavior.
8. Update documentation, schema descriptions and connected tool visibility.

## Evidence and safeguards

- Prefer authoritative exact fields; keep raw browser evidence separately.
- Validate IDs, requested filters, channel ownership and source provenance.
- Preserve missingness and avoid mixing unverified results into rankings.
- If an exact filter cannot be verified, label results as unverified or
  omit them from filtered datasets; never present them as exact matches.
- Watch Video engine and existing HOLD remain unchanged.
- Keep third-party Go source/binary local unless redistribution rights are clear.

## Acceptance criteria (not yet measured)

- Unit tests cover partial API response, conflicting fields, missing IDs,
  repeated page tokens, mixed ownership, filtered search and duplicate work.
- Tests cover rate-limit stop, bounded retry for transient eligible failures,
  queue saturation, timeout, cancellation, cache expiry and partial recovery.
- Compare current versus proposed collection on the same public queries and
  channels using completeness, exact-field coverage, ownership conflicts,
  elapsed time and request counts; do not claim speedup without measurements.
- Controlled batch tests: 1, 3 and up to 12 channels, smaller limits first;
  stop when restricted, and report partial results honestly.
- Full offline regression, lint, dependency check and live smoke tests.
- Verify actual connected MCP schema and default invisible browser mode.
- Commit only verified source/docs/tests; use existing credential-safe mirror
  and confirm GitHub sync. No automatic deployment or restart from this plan.

## Non-goals

No new niche approval logic, paid services, unlimited access promises,
unverified scores, changes to Watch Video, or bundled third-party binaries.
This document records the proposed work; it does not claim implementation.
