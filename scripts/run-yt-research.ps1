# Portable general YT Research MCP; stdout is reserved for MCP stdio.
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Py -PathType Leaf)) {
    throw 'Local environment missing; run scripts/setup-yt-research.ps1 first'
}
$env:YT_RESEARCH_GENERAL = '1'
$env:YTNMCP_RESEARCH_ONLY = '1'
Remove-Item Env:NEXLEV_API_KEY -ErrorAction SilentlyContinue
$env:PATH = (Join-Path $Root '.venv\Scripts') + [IO.Path]::PathSeparator + $env:PATH
if (-not $env:YTNMCP_DB_PATH) {
    $env:YTNMCP_DB_PATH = Join-Path $Root 'data\research.sqlite3'
}
$TempRoot = Join-Path $Root 'data\runtime-tmp'
New-Item -ItemType Directory -Path $TempRoot -Force | Out-Null
$env:TEMP = $TempRoot
$env:TMP = $TempRoot
$env:TMPDIR = $TempRoot
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $Root 'data\playwright-browsers'
if (-not $env:YT_RESEARCH_GO_TRANSCRIPT_BIN) {
    $GoBin = Join-Path $Root 'data\vendor-go-transcript\yt-transcript.exe'
    if (Test-Path -LiteralPath $GoBin -PathType Leaf) {
        $env:YT_RESEARCH_GO_TRANSCRIPT_BIN = $GoBin
    }
}
# Watch is optional; never accidentally depend on the original author's D: path.
if (-not $env:YT_RESEARCH_WATCH_ROOT) {
    $env:YT_RESEARCH_WATCH_ROOT = Join-Path $Root 'data\watch-engine'
}
# Visible Ego is opt-in via explicit host environment, never the default.
if ($env:YT_RESEARCH_ALLOW_VISIBLE_BROWSER -ne '1') {
    $env:YT_RESEARCH_ALLOW_VISIBLE_BROWSER = '0'
}
Push-Location $Root
try {
    & $Py -m youtube_niche_mcp.server
    $code = $LASTEXITCODE
} finally { Pop-Location }
exit $code
