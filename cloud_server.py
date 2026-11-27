"""Cloud entry point for managed, authenticated FastMCP hosting."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
os.environ["YT_RESEARCH_GENERAL"] = "1"
os.environ["YTNMCP_RESEARCH_ONLY"] = "1"
os.environ.setdefault(
    "YTNMCP_DB_PATH",
    str(Path(tempfile.gettempdir()) / "yt-research" / "research.sqlite3"),
)
Path(os.environ["YTNMCP_DB_PATH"]).parent.mkdir(parents=True, exist_ok=True)

from fastmcp.server import create_proxy
from youtube_niche_mcp.server import create_server

mcp = create_proxy(create_server(), name="YT Research")
