# Start the pathology agent web app.
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$envFile = Join-Path $root ".env"

if (Test-Path $envFile) {
    Get-Content $envFile | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith("#")) { return }
        $idx = $line.IndexOf("=")
        if ($idx -lt 1) { return }
        $name = $line.Substring(0, $idx).Trim()
        $value = $line.Substring($idx + 1).Trim().Trim('"')
        [Environment]::SetEnvironmentVariable($name, $value, "Process")
    }
} else {
    Write-Host "no .env found - copy .env.example to .env first" -ForegroundColor Yellow
}

if (-not $env:DEEPSEEK_API_KEY) {
    Write-Host "DEEPSEEK_API_KEY missing: agent mode will fall back to the fast pipeline" -ForegroundColor Yellow
}

$python = Join-Path $root ".venv-stardist\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "missing .venv-stardist - see docs/dev-notes.md for setup" -ForegroundColor Red
    Read-Host "press Enter to close"
    exit 1
}

function Test-AppHealth([int]$port) {
    try {
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:$port/api/health" -TimeoutSec 2
        return ($r.status -eq "ok")
    } catch {
        return $false
    }
}

function Test-PortBusy([int]$port) {
    try {
        return (Test-NetConnection -ComputerName "127.0.0.1" -Port $port -InformationLevel Quiet -WarningAction SilentlyContinue)
    } catch {
        return $false
    }
}

# already running? just open the browser and exit
if (Test-AppHealth 8000) {
    Write-Host "server already running at http://127.0.0.1:8000"
    Start-Process "http://127.0.0.1:8000"
    exit 0
}

# pick the first free port from 8000 to 8009
$port = 8000
while ($port -lt 8010 -and (Test-PortBusy $port)) { $port++ }
if ($port -ge 8010) {
    Write-Host "ports 8000-8009 are all busy" -ForegroundColor Red
    Read-Host "press Enter to close"
    exit 1
}
if ($port -ne 8000) {
    Write-Host "port 8000 is busy, using $port instead" -ForegroundColor Yellow
}

$url = "http://127.0.0.1:$port"
Write-Host "starting at $url" -ForegroundColor Green

Start-Job -ScriptBlock {
    param($target)
    Start-Sleep -Seconds 5
    Start-Process $target
} -ArgumentList $url | Out-Null

Set-Location $root
& $python -m uvicorn backend.app:app --host 127.0.0.1 --port $port