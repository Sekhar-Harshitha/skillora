$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"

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
    Write-Host "=== Team Nexora - Skillora 2.0 (Full-Stack Phase 1-4 Launcher) ===" -ForegroundColor Cyan

    $pyInfo = Find-Python
    if (-not $pyInfo) { throw "Python 3.11+ was not found on PATH." }
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        throw "Node.js / npm was not found on PATH."
    }

    $EnvFile = Join-Path $Root ".env"
    $EnvExample = Join-Path $Root ".env.example"
    if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
        Copy-Item $EnvExample $EnvFile
    }

    # Backend Setup & Verification
    $VenvDir = Join-Path $BackendDir ".venv"
    $VenvPython = Join-Path $VenvDir "Scripts\python.exe"
    if (-not (Test-Path $VenvPython)) {
        Write-Host "[1/6] Creating Python venv in backend\.venv..." -ForegroundColor Yellow
        & $pyInfo.cmd @($pyInfo.args + @("-m", "venv", $VenvDir))
        if ($LASTEXITCODE -ne 0) { throw "Failed to create venv." }
    }

    Write-Host "[2/6] Installing backend dependencies..." -ForegroundColor Yellow
    & $VenvPython -m pip install --upgrade pip --quiet
    $corePkgs = @(
        "fastapi>=0.115.0",
        "uvicorn[standard]>=0.30.0",
        "pydantic>=2.9.0",
        "pydantic-settings>=2.5.0",
        "sqlalchemy>=2.0.35",
        "cryptography>=43.0.0",
        "httpx>=0.27.2",
        "langgraph>=0.2.35",
        "langchain-core>=0.3.10",
        "langchain-groq>=0.2.0",
        "docker>=7.1.0",
        "pytest>=8.3.0",
        "python-dotenv>=1.0.1"
    )
    & $VenvPython -m pip install @corePkgs
    if ($LASTEXITCODE -ne 0) { throw "Backend pip install failed." }

    $ErrorActionPreference = "Continue"
    & $VenvPython -m pip install "psycopg[binary]>=3.2.0" "langchain-huggingface>=0.1.0" "sentence-transformers>=3.1.0"
    $ErrorActionPreference = "Stop"

    Write-Host "[3/6] Seeding DB & running Phase 1-4 automated pytest suite..." -ForegroundColor Yellow
    Push-Location $BackendDir
    & $VenvPython -m app.db.seed
    if ($LASTEXITCODE -ne 0) { Pop-Location; throw "Database seeding failed." }
    & $VenvPython scripts/validate_cartridges.py
    if ($LASTEXITCODE -ne 0) { Pop-Location; throw "Cartridge validation failed." }
    & $VenvPython -m pytest -v tests/test_phase1.py tests/test_phase2.py tests/test_phase3.py tests/test_phase4_endpoints.py
    $pyTestExit = $LASTEXITCODE
    Pop-Location
    if ($pyTestExit -ne 0) { throw "Pytest failed." }

    # Frontend Setup & Typecheck
    Write-Host "[4/6] Installing frontend dependencies & verifying TypeScript build..." -ForegroundColor Yellow
    Push-Location $FrontendDir
    if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
        npm install
        if ($LASTEXITCODE -ne 0) { Pop-Location; throw "npm install failed." }
    }
    npm run build
    $feBuildExit = $LASTEXITCODE
    Pop-Location
    if ($feBuildExit -ne 0) { throw "Frontend TypeScript/Vite build failed." }

    # Launch Servers
    Write-Host "[5/6] Launching FastAPI (127.0.0.1:8000) & Vite React (:5173)..." -ForegroundColor Cyan
    $beCmd = ".\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"
    $beEnc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($beCmd))
    Start-Process powershell -WorkingDirectory $BackendDir -ArgumentList "-NoExit", "-EncodedCommand", $beEnc

    # Wait for FastAPI to respond 200 OK on /api/v1/accounts and /api/v1/admin/marks
    $ready = $false
    for ($i = 0; $i -lt 15; $i++) {
        Start-Sleep -Seconds 1
        try {
            $accStatus = (Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/v1/accounts" -UseBasicParsing -TimeoutSec 2).StatusCode
            $admStatus = (Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/v1/admin/marks" -Headers @{ "X-User-Role" = "admin" } -UseBasicParsing -TimeoutSec 2).StatusCode
            if ($accStatus -eq 200 -and $admStatus -eq 200) {
                Write-Host "[OK] Backend verified: /api/v1/accounts (200) & /api/v1/admin/marks (200)" -ForegroundColor Green
                $ready = $true
                break
            }
        } catch {
            continue
        }
    }
    if (-not $ready) {
        Write-Host "[WARN] Backend did not respond within 15s; check the FastAPI terminal window for tracebacks." -ForegroundColor Yellow
    }

    $feCmd = "npm run dev"
    $feEnc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($feCmd))
    Start-Process powershell -WorkingDirectory $FrontendDir -ArgumentList "-NoExit", "-EncodedCommand", $feEnc

    Start-Sleep -Seconds 3
    Start-Process "http://localhost:5173"
    Write-Host "[6/6] Ready! Portal: http://localhost:5173 (proxied /api -> http://127.0.0.1:8000)" -ForegroundColor Green
}
catch {
    Write-Host "[ERROR] $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
