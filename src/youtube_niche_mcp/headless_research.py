"""Compatibility alias: old headless engine requests now use Native Ego. No Edge/Playwright launch."""

from youtube_niche_mcp import ego_research


def available() -> bool:
    return ego_research.executable() is not None


async def collect(jobs: list[dict]) -> list[dict]:
    return await ego_research.collect(jobs)
