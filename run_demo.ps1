<#
.SYNOPSIS
  One-command demo launcher: starts the FastAPI backend and the Next.js web app, then opens the browser.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\run_demo.ps1
  powershell -ExecutionPolicy Bypass -File .\run_demo.ps1 -AssetRoot "E:\AgriFM-assets" -Dev
#>
param(
  [string]$AssetRoot = "D:\AgriFM-assets",
  [int]$ApiPort = 8000,
  [int]$WebPort = 3000,
  [switch]$Dev,
  [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root

function Test-PortFree([int]$Port) {
  -not (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

function Wait-Url([string]$Url, [int]$Seconds) {
  $deadline = (Get-Date).AddSeconds($Seconds)
  while ((Get-Date) -lt $deadline) {
    try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 $Url | Out-Null; return $true } catch { Start-Sleep -Milliseconds 700 }
  }
  return $false
}

# 1. Python environment
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
  Write-Host "Creating .venv and installing requirements.txt ..."
  py -3.12 -m venv .venv
  if (-not $?) { python -m venv .venv }
  & $Python -m pip install -r requirements.txt
}

# 2. Node dependencies
if (-not (Test-Path (Join-Path $Root "node_modules\next"))) {
  Write-Host "Installing npm dependencies ..."
  npm ci
  if (-not $?) { npm install }
}

# 3. Ports
foreach ($port in @($ApiPort, $WebPort)) {
  if (-not (Test-PortFree $port)) {
    Write-Warning "Port $port is already in use. Stop the process using it (Get-NetTCPConnection -LocalPort $port) and rerun."
    exit 1
  }
}

# 4. Environment. Missing assets are allowed: the UI shows 'asset not found' states.
New-Item -ItemType Directory -Force (Join-Path $Root "logs") | Out-Null
if (Test-Path $AssetRoot) {
  $env:AGRIFM_ASSET_ROOT = (Resolve-Path $AssetRoot).Path
  Write-Host "Asset root: $env:AGRIFM_ASSET_ROOT"
} else {
  Write-Warning "Asset root '$AssetRoot' not found. Measured results will show as unavailable."
  $env:AGRIFM_ASSET_ROOT = $AssetRoot
}
$env:AGRIFM_DB_PATH = Join-Path $Root "logs\demo.sqlite"
$env:AGRIFM_API_ORIGIN = "http://127.0.0.1:$ApiPort"

# 5. Start API
$api = Start-Process -FilePath $Python -ArgumentList @("-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1", "--port", "$ApiPort") `
  -WorkingDirectory $Root -RedirectStandardOutput "logs\demo-api.log" -RedirectStandardError "logs\demo-api.err.log" -PassThru -WindowStyle Hidden
Write-Host "API starting (PID $($api.Id)) ..."
# First start-up SHA-256-checks the pinned checkpoints (~3.5 GB); with antivirus scanning this can take minutes.
Write-Host "Waiting for the API (first start verifies model checkpoints; this can take a few minutes) ..."
if (-not (Wait-Url "http://127.0.0.1:$ApiPort/api/health" 600)) {
  Write-Error "API did not become healthy. See logs\demo-api.err.log"
}

# 6. Start web (production build by default; -Dev for hot reload)
$npx = (Get-Command npx.cmd -ErrorAction SilentlyContinue).Source
if (-not $npx) { $npx = "npx" }
if ($Dev) {
  $webArgs = @("next", "dev", "apps/web", "--hostname", "127.0.0.1", "--port", "$WebPort")
} else {
  if (-not (Test-Path (Join-Path $Root "apps\web\.next-build\BUILD_ID"))) {
    Write-Host "Building the web app (first run only) ..."
    npm run build
  }
  $webArgs = @("next", "start", "apps/web", "--hostname", "127.0.0.1", "--port", "$WebPort")
}
$web = Start-Process -FilePath $npx -ArgumentList $webArgs -WorkingDirectory $Root `
  -RedirectStandardOutput "logs\demo-web.log" -RedirectStandardError "logs\demo-web.err.log" -PassThru -WindowStyle Hidden
Write-Host "Web starting (PID $($web.Id)) ..."
if (-not (Wait-Url "http://127.0.0.1:$WebPort" 180)) {
  Write-Error "Web app did not start. See logs\demo-web.err.log"
}

$url = "http://127.0.0.1:$WebPort"
Write-Host ""
Write-Host "AgriFM Compare is running:  $url   (API: http://127.0.0.1:$ApiPort/docs)"
Write-Host "Stop with:  taskkill /T /F /PID $($api.Id); taskkill /T /F /PID $($web.Id)"
Set-Content -Path (Join-Path $Root "logs\demo.pids") -Value "$($api.Id) $($web.Id)"
if (-not $NoBrowser) { Start-Process $url }
