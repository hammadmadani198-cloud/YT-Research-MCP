"""Public YouTube browser research without any desktop window."""

from __future__ import annotations

import asyncio
import importlib.util
import os
import threading
import time
from pathlib import Path

from youtube_niche_mcp import ego_research as common

WORKERS = 3
BROWSERS = Path(__file__).resolve().parents[2] / "data" / "playwright-browsers"
_LOCK = threading.Lock()
SELECTOR = "ytd-video-renderer,ytd-rich-item-renderer,ytd-grid-video-renderer,yt-lockup-view-model"


def _edge_available() -> bool:
    return any(
        (Path(os.environ[key]) / "Microsoft" / "Edge" / "Application" / "msedge.exe").is_file()
        for key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")
        if os.getenv(key)
    )


def available() -> bool:
    return importlib.util.find_spec("playwright") is not None and (
        _edge_available() or BROWSERS.is_dir()
    )


async def _scrape(page, job: dict) -> dict:
    seen = {}
    warning = None
    try:
        await page.goto(job["url"], wait_until="domcontentloaded", timeout=35000)
        await page.locator(SELECTOR).first.wait_for(state="attached", timeout=15000)
        stagnant = 0
        for _ in range(16):
            data = await page.evaluate(common.EXTRACT_CARDS)
            if data["blocked"]:
                warning = "Unexpected page; stopped."
                break
            identity = data.get("identity")
            if common.CHANNEL.fullmatch(job["key"]) and not common.verified_page(
                identity, job["key"]
            ):
                warning = "Channel page identity mismatch or unavailable."
                seen.clear()
                break
            before = len(seen)
            for row in data["rows"]:
                item = common.normalize(row, job["key"], identity)
                if item:
                    item["source"] = "playwright_headless"
                    seen.setdefault(item["id"], item)
            stagnant = stagnant + 1 if len(seen) == before else 0
            if len(seen) >= job["limit"] or stagnant >= 2:
                break
            await page.evaluate("window.scrollTo(0,document.documentElement.scrollHeight)")
            await page.wait_for_timeout(1400)
        if len(seen) < job["limit"] and not warning:
            warning = "Fewer video cards available than requested."
    except Exception as exc:
        warning = f"Page unavailable or timed out ({type(exc).__name__}); no bypass attempted."
    return {"key": job["key"], "items": list(seen.values())[: job["limit"]], "warning": warning}


async def _collect(jobs: list[dict]) -> list[dict]:
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = (
            await p.chromium.launch(headless=True, channel="msedge")
            if _edge_available()
            else await p.chromium.launch(headless=True)
        )
        try:
            context = await browser.new_context()
            queue = asyncio.Queue()
            for i, job in enumerate(jobs):
                queue.put_nowait((i, job))
            results = [
                {"key": job["key"], "items": [], "warning": "Batch time budget exhausted"}
                for job in jobs
            ]
            deadline = time.monotonic() + 150

            async def worker():
                page = await context.new_page()
                try:
                    while not queue.empty() and time.monotonic() < deadline:
                        i, job = queue.get_nowait()
                        try:
                            results[i] = await asyncio.wait_for(
                                _scrape(page, job),
                                timeout=min(60, max(0.1, deadline - time.monotonic())),
                            )
                        except TimeoutError:
                            results[i]["warning"] = "Per-channel timeout; no results claimed"
                finally:
                    await page.close()

            await asyncio.gather(
                *(worker() for _ in range(min(WORKERS, len(jobs)))), return_exceptions=True
            )
            return results
        finally:
            await browser.close()


def _run(jobs: list[dict]) -> list[dict]:
    if not available():
        raise RuntimeError("Playwright headless is not installed")
    if not _LOCK.acquire(timeout=5):
        raise RuntimeError("Headless research busy; retry after the active batch completes")
    try:
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(BROWSERS)
        try:
            return asyncio.run(asyncio.wait_for(_collect(jobs), timeout=175))
        except Exception as exc:
            raise RuntimeError(f"Headless browser unavailable ({type(exc).__name__})") from exc
    finally:
        _LOCK.release()


async def collect(jobs: list[dict]) -> list[dict]:
    if not 1 <= len(jobs) <= 12:
        raise ValueError("1-12 browser jobs per request")
    return await asyncio.to_thread(_run, jobs)
