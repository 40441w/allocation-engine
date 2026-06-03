# One-click launcher.
#   .\start.ps1            -> SQLite (no Docker), trains if needed, opens UI
#   .\start.ps1 -Mysql     -> docker compose up + MySQL backend
#   .\start.ps1 -Retrain   -> force retrain even if model exists
#   .\start.ps1 -SkipUi    -> stop after train, don't launch Streamlit

param(
    [switch]$Mysql,
    [switch]$Retrain,
    [switch]$SkipUi
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

# 1. venv ------------------------------------------------------------
if (-not (Test-Path ".venv")) {
    Step "Creating virtualenv (.venv)"
    python -m venv .venv
}
$activate = Join-Path $PSScriptRoot ".venv\Scripts\Activate.ps1"
. $activate

# 2. deps ------------------------------------------------------------
$stamp = ".venv\.deps_installed"
if (-not (Test-Path $stamp) -or ((Get-Item requirements.txt).LastWriteTime -gt (Get-Item $stamp).LastWriteTime)) {
    Step "Installing requirements"
    python -m pip install --upgrade pip | Out-Null
    pip install -r requirements.txt
    New-Item -ItemType File -Path $stamp -Force | Out-Null
} else {
    Step "Requirements already installed (use -Retrain or delete .venv\.deps_installed to refresh)"
}

# 3. DB --------------------------------------------------------------
if ($Mysql) {
    Step "Starting MySQL via docker compose"
    docker compose up -d
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose up failed (is Docker Desktop running? port 3307 free?)"
    }

    # First-time MySQL initialisation takes 30-60s. Poll healthcheck so we
    # don't kick off init_db while mysqld is still bootstrapping.
    Step "Waiting for MySQL healthcheck (up to 120s)"
    $deadline = (Get-Date).AddSeconds(120)
    $healthy = $false
    while ((Get-Date) -lt $deadline) {
        $status = (docker inspect --format='{{.State.Health.Status}}' inventory-mysql 2>$null)
        if ($status -eq "healthy") { $healthy = $true; Write-Host " healthy"; break }
        Write-Host -NoNewline "."
        Start-Sleep -Seconds 2
    }
    if (-not $healthy) {
        throw "MySQL did not become healthy in 120s. Check: docker compose logs mysql"
    }
    # config.py reads DB_URL from .env; clear any shell override so .env wins.
    Remove-Item Env:DB_URL -ErrorAction SilentlyContinue
} else {
    Step "Using SQLite backend (inventory.db)"
    $env:DB_URL = "sqlite:///inventory.db"
}

# 4. init data ------------------------------------------------------
$dbExists = $false
if (-not $Mysql) {
    $dbExists = Test-Path "inventory.db"
}
if ($Retrain -or -not $dbExists) {
    Step "Initialising database & synthetic data"
    python -m db.init_db
} else {
    Step "Database already exists, skipping init (use -Retrain to rebuild)"
}

# 5. train ----------------------------------------------------------
if ($Retrain -or -not (Test-Path "models\lgb_model.txt")) {
    Step "Training LightGBM (this takes ~30-60s)"
    python -m forecast.train
} else {
    Step "Model already trained, skipping (use -Retrain to refit)"
}

# 6. UI -------------------------------------------------------------
if ($SkipUi) {
    Step "Done. Skipping UI launch (-SkipUi)."
    exit 0
}

Step "Launching Streamlit at http://localhost:8501"
streamlit run app.py
