"""Offline readiness check for a clean general-profile installation."""

import asyncio
import importlib.metadata
import os
import shutil
import sys
from pathlib import Path

from mcp import Client

from youtube_niche_mcp import ego_research, headless_research
from youtube_niche_mcp.config import Settings
from youtube_niche_mcp.server import create_server


async def check() -> None:
    os.environ["YT_RESEARCH_GENERAL"] = "1"
    os.environ["YTNMCP_RESEARCH_ONLY"] = "1"
    os.environ["YT_RESEARCH_ALLOW_VISIBLE_BROWSER"] = "0"
    os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")
    for name in ("mcp", "playwright", "youtube-transcript-api", "yt-dlp"):
        print(f"{name}: {importlib.metadata.version(name)}")
    if not shutil.which("yt-dlp"):
        raise RuntimeError("yt-dlp executable not found in local environment")
    server = create_server(Settings())
    async with Client(server) as client:
        names = {item.name for item in (await client.list_tools()).tools}
        if names != server.general_tool_names or len(names) != 16:
            raise RuntimeError("General tool registration mismatch")
        print(f"General profile: {len(names)} tools registered")
    print(f"Headless browser detected: {headless_research.available()}")
    print(f"Optional Ego Lite CLI detected: {ego_research.executable() is not None}")
    print("Offline readiness check PASS; provider network access not tested.")


if __name__ == "__main__":
    asyncio.run(check())
