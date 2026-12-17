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
    Write-Host "=== Team Nexora - Skillora 2.0 (Phase 3 Verification & API Server) ===" -ForegroundColor Cyan

    $pyInfo = Find-Python
    if (-not $pyInfo) { throw "Python 3.11+ was not found on PATH." }
    Write-Host "[OK] Found Python $($pyInfo.version)" -ForegroundColor Green

    $EnvFile = Join-Path $Root ".env"
    $EnvExample = Join-Path $Root ".env.example"
    if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
        Copy-Item $EnvExample $EnvFile
    }

    $VenvDir = Join-Path $BackendDir ".venv"
    $VenvPython = Join-Path $VenvDir "Scripts\python.exe"
    if (-not (Test-Path $VenvPython)) {
        Write-Host "[1/5] Creating virtual environment in backend\.venv..." -ForegroundColor Yellow
        & $pyInfo.cmd @($pyInfo.args + @("-m", "venv", $VenvDir))
        if ($LASTEXITCODE -ne 0) { throw "Failed to create venv." }
    }

    Write-Host "[2/5] Installing core + LangGraph dependencies..." -ForegroundColor Yellow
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
    if ($LASTEXITCODE -ne 0) { throw "Core pip install failed." }

    Write-Host "[2b/5] Installing optional Postgres & local HuggingFace embeddings..." -ForegroundColor Yellow
    $ErrorActionPreference = "Continue"
    & $VenvPython -m pip install "psycopg[binary]>=3.2.0" "langchain-huggingface>=0.1.0" "sentence-transformers>=3.1.0"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[WARN] Optional HF/psycopg skipped; lexical cosine RAG & SQLite fallbacks active." -ForegroundColor DarkYellow
    }
    $ErrorActionPreference = "Stop"

    Push-Location $BackendDir
    Write-Host "[3/5] Running Cartridge Fail-to-Pass Gate..." -ForegroundColor Yellow
    & $VenvPython scripts/validate_cartridges.py
    if ($LASTEXITCODE -ne 0) { Pop-Location; throw "Cartridge validation gate failed." }

    Write-Host "[4/5] Running Phase 1 + Phase 2 + Phase 3 pytest suites..." -ForegroundColor Yellow
    & $VenvPython -m pytest -v tests/test_phase1.py tests/test_phase2.py tests/test_phase3.py
    $testExit = $LASTEXITCODE
    Pop-Location
    if ($testExit -ne 0) { throw "Pytest verification failed." }

    Write-Host "[5/5] Starting FastAPI on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
    $cmd = ".\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000"
    $enc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($cmd))
    Start-Process powershell -WorkingDirectory $BackendDir -ArgumentList "-NoExit", "-EncodedCommand", $enc

    Start-Sleep -Seconds 2
    Start-Process "http://127.0.0.1:8000/docs"
    Write-Host "Phase 3 verified & running! Swagger Docs: http://127.0.0.1:8000/docs" -ForegroundColor Green
}
catch {
    Write-Host "[ERROR] $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
