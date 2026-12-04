# Start the MedNav AI backend (FastAPI, port 8000) and frontend (Next.js, port 3000).
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\start.ps1 [-Setup]
param([switch]$Setup)
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root "backend\.venv\Scripts\python.exe"

if ($Setup -or -not (Test-Path $py)) {
    Write-Host "Creating backend virtual environment..."
    python -m venv (Join-Path $root "backend\.venv")
    & $py -m pip install -r (Join-Path $root "backend\requirements.txt")
    Write-Host "Optional ML stack: $py -m pip install -r backend\requirements-ml.txt"
}
if ($Setup -or -not (Test-Path (Join-Path $root "frontend\node_modules"))) {
    Push-Location (Join-Path $root "frontend"); npm install; Pop-Location
}

Start-Process -FilePath $py -ArgumentList "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--port", "8000" -WorkingDirectory $root
Start-Process -FilePath "npm" -ArgumentList "--prefix", "frontend", "run", "dev" -WorkingDirectory $root
Write-Host "Backend  http://localhost:8000/docs"
Write-Host "Frontend http://localhost:3000"
