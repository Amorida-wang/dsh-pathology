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
    exit 1
}

Set-Location $root

# open the browser a few seconds after uvicorn starts
Start-Job -ScriptBlock {
    Start-Sleep -Seconds 5
    Start-Process "http://127.0.0.1:8000"
} | Out-Null

& $python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000