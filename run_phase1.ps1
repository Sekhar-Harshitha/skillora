$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$BackendDir = Join-Path $Root "backend"

function Find-Python {
    $candidates = @(
        @{ cmd = "python"; args = @() },
        @{ cmd = "py"; args = @("-3.12") },
        @{ cmd = "py"; args = @("-3.11") },
        @{ cmd = "py"; args = @("-3") }
    )
    foreach ($c in $candidates) {
        try {
            $exe = (Get-Command $c.cmd -ErrorAction Stop).Source
            if ($exe -like "*WindowsApps\python.exe") {
                & $c.cmd @($c.args + @("--version")) *> $null
                if ($LASTEXITCODE -ne 0) { continue }
            }
            $ver = & $c.cmd @($c.args + @("-c", "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")) 2>$null
            if ($LASTEXITCODE -eq 0 -and $ver) {
                return @{ cmd = $c.cmd; args = $c.args; version = $ver.Trim() }
            }
        } catch { continue }
    }
    return $null
}

try {
    Write-Host "=== Team Nexora - Skillora 2.0 (Phase 1 Verification & API Server) ===" -ForegroundColor Cyan

    $pyInfo = Find-Python
    if (-not $pyInfo) {
        throw "Python 3.11+ was not found on PATH."
    }
    Write-Host "[OK] Found Python $($pyInfo.version) via '$($pyInfo.cmd)'" -ForegroundColor Green

    $EnvFile = Join-Path $Root ".env"
    $EnvExample = Join-Path $Root ".env.example"
    if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
        Copy-Item $EnvExample $EnvFile
    }

    $VenvDir = Join-Path $BackendDir ".venv"
    $VenvPython = Join-Path $VenvDir "Scripts\python.exe"
    if (-not (Test-Path $VenvPython)) {
        Write-Host "[1/4] Creating virtual environment in backend\.venv..." -ForegroundColor Yellow
        & $pyInfo.cmd @($pyInfo.args + @("-m", "venv", $VenvDir))
        if ($LASTEXITCODE -ne 0) { throw "Failed to create venv." }
    }

    Write-Host "[2/4] Installing Phase 1 dependencies..." -ForegroundColor Yellow
    & $VenvPython -m pip install --upgrade pip --quiet
    & $VenvPython -m pip install -r (Join-Path $BackendDir "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "pip install failed." }

    Write-Host "[3/4] Seeding database (python -m app.db.seed) & running Phase 1 tests..." -ForegroundColor Yellow
    Push-Location $BackendDir
    & $VenvPython -m app.db.seed
    if ($LASTEXITCODE -ne 0) { Pop-Location; throw "Seed script failed." }

    & $VenvPython -m pytest -v tests/test_phase1.py
    $testExit = $LASTEXITCODE
    Pop-Location
    if ($testExit -ne 0) { throw "Phase 1 pytest verification failed." }

    Write-Host "[4/4] Starting FastAPI on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
    $cmd = ".\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000"
    $enc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($cmd))
    Start-Process powershell -WorkingDirectory $BackendDir -ArgumentList "-NoExit", "-EncodedCommand", $enc

    Start-Sleep -Seconds 2
    Start-Process "http://127.0.0.1:8000/docs"
    Write-Host "Phase 1 verified & running! Swagger Docs: http://127.0.0.1:8000/docs" -ForegroundColor Green
}
catch {
    Write-Host "[ERROR] $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
