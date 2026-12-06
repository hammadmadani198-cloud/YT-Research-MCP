# Fresh, relocatable Windows setup for the general YT Research profile.
param(
    [string]$PythonExe = '',
    [switch]$SkipBrowserInstall
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    $Py = Join-Path $Root '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $Py -PathType Leaf)) {
        if ($PythonExe) {
            $Base = $PythonExe
            $BaseArgs = @()
        } elseif (Get-Command py -ErrorAction SilentlyContinue) {
            $Base = 'py'
            $BaseArgs = @('-3.12')
        } else {
            $Base = 'python'
            $BaseArgs = @()
        }
        & $Base @BaseArgs -c "import sys; assert sys.version_info >= (3,12), 'Python 3.12+ required'"
        if ($LASTEXITCODE -ne 0) { throw 'Python 3.12+ unavailable. Supply -PythonExe with an installed Python executable.' }
        & $Base @BaseArgs -m venv (Join-Path $Root '.venv')
        if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' }
    }
    & $Py -c "import sys; assert sys.version_info >= (3,12), 'Python 3.12+ required'"
    if ($LASTEXITCODE -ne 0) { throw 'Invalid local Python environment; recreate .venv in this checkout' }
    # Keep installation scratch data inside this checkout, not a system-drive cache.
    $TempRoot = Join-Path $Root 'data\runtime-tmp'
    New-Item -ItemType Directory -Path $TempRoot -Force | Out-Null
    $env:TEMP = $TempRoot
    $env:TMP = $TempRoot
    $env:TMPDIR = $TempRoot
    # Install all working general-profile providers, without touching global Python.
    & $Py -m pip install --no-cache-dir --disable-pip-version-check -e '.[transcripts]'
    if ($LASTEXITCODE -ne 0) { throw 'General profile dependency installation failed' }
    & $Py -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Dependency verification failed' }

    # Native Ego is an independently installed app; no Edge or Chromium download.
    Write-Host 'Native Ego Lite must already be installed, onboarded and running in background.'
    & $Py (Join-Path $PSScriptRoot 'check-yt-research.py')
    if ($LASTEXITCODE -ne 0) { throw 'General MCP registration/dependency check failed' }
    Write-Host 'Setup complete. Launch scripts/run-yt-research.ps1 from your MCP host (stdio).'
} finally { Pop-Location }
