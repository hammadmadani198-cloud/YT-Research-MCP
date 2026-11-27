# Cloud deployment (experimental)
 
This branch adapts the existing general YT Research MCP for managed FastMCP hosting.
Use cloud_server.py:mcp as the entry point, Python 3.12 or later, and enable
private, authenticated access in the hosting platform before exposing any tools.
Set YOUTUBE_API_KEY as a deployment secret. Never commit credentials.

The cloud entry point retains the 15 general research tool definitions and
mirrors structured responses into text for clients that only read text content.
Test tool discovery and a small search in the hosting inspector, then test
OAuth and the returned items in Gemini before retiring the working local setup.

The default SQLite database is temporary; historic snapshots are not durable.
WatchMCP is an optional separate local engine and is not deployed by this branch.
Gemini tool-call limits and YouTube API quota still apply.
No live cloud deployment or end-to-end test is claimed here.
