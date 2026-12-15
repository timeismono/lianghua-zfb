[CmdletBinding()]
param(
    [ValidateRange(30, 900)]
    [int]$TimeoutSeconds = 240
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $repoRoot

function Invoke-DockerChecked {
    param([string[]]$Arguments, [string]$FailureMessage)
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw $FailureMessage
    }
}

try {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker CLI not found. Install and start Docker Desktop, then reopen PowerShell."
    }

    Write-Host "[1/5] Validating all P01 PowerShell scripts..."
    $scriptFiles = Get-ChildItem -Path $PSScriptRoot -Filter "p01-*.ps1" -File
    foreach ($scriptFile in $scriptFiles) {
        $tokens = $null
        $parseErrors = $null
        [System.Management.Automation.Language.Parser]::ParseFile($scriptFile.FullName, [ref]$tokens, [ref]$parseErrors) | Out-Null
        if ($parseErrors.Count -gt 0) {
            $messages = ($parseErrors | ForEach-Object { $_.Message }) -join "; "
            throw "PowerShell syntax validation failed for $($scriptFile.Name): $messages"
        }
    }
    if (-not (Test-Path ".env")) {
        throw "Missing .env. Run: Copy-Item .env.example .env, then set a strong POSTGRES_PASSWORD."
    }

    $passwordLine = Get-Content ".env" | Where-Object { $_ -match '^POSTGRES_PASSWORD=' } | Select-Object -First 1
    if (-not $passwordLine) {
        throw ".env does not contain POSTGRES_PASSWORD."
    }
    $dbPassword = $passwordLine.Substring("POSTGRES_PASSWORD=".Length)
    if ($dbPassword.Length -lt 32 -or $dbPassword -match 'replace-with|[^A-Za-z0-9_-]') {
        throw "POSTGRES_PASSWORD must be a non-placeholder, at least 32-character URL-safe random value. The value was not displayed."
    }

    if (Get-Command git -ErrorAction SilentlyContinue) {
        & git check-ignore -q ".env"
        if ($LASTEXITCODE -ne 0) {
            throw ".env is not ignored by Git. Stop and check .gitignore before proceeding."
        }
    }

    $serverVersion = & docker info --format '{{.ServerVersion}}' 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $serverVersion) {
        throw "Docker daemon is unavailable. Start Docker Desktop and wait until it reports running."
    }
    & docker compose version --short | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose v2 is unavailable."
    }

    Write-Host "[2/5] Validating Docker Compose configuration..."
    Invoke-DockerChecked -Arguments @("compose", "config", "--quiet") -FailureMessage "docker compose config failed."

    Write-Host "[3/5] Building and starting local services..."
    Invoke-DockerChecked -Arguments @("compose", "up", "--build", "-d") -FailureMessage "docker compose up failed."

    Write-Host "[4/5] Waiting for API health, database readiness, and frontend HTTP..."
    $checks = @(
        @{ Name = "API health"; Url = "http://127.0.0.1:8000/health" },
        @{ Name = "Database readiness"; Url = "http://127.0.0.1:8000/ready" },
        @{ Name = "Frontend"; Url = "http://127.0.0.1:5173/" }
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $lastErrors = @{}
    $allReady = $false

    do {
        $allReady = $true
        foreach ($check in $checks) {
            try {
                $response = Invoke-WebRequest -Uri $check.Url -UseBasicParsing -TimeoutSec 5
                if ($response.StatusCode -lt 200 -or $response.StatusCode -ge 300) {
                    throw "HTTP $($response.StatusCode)"
                }
                $lastErrors.Remove($check.Name)
            }
            catch {
                $allReady = $false
                $lastErrors[$check.Name] = $_.Exception.Message
            }
        }

        if (-not $allReady) {
            Start-Sleep -Seconds 2
        }
    } while (-not $allReady -and (Get-Date) -lt $deadline)

    if (-not $allReady) {
        $details = ($lastErrors.GetEnumerator() | ForEach-Object { "$($_.Key): $($_.Value)" }) -join "; "
        throw "Services did not become ready within $TimeoutSeconds seconds. $details"
    }

    Write-Host "[5/5] Confirming all three services are running..."
    $runningServices = & docker compose ps --services --filter status=running
    if ($LASTEXITCODE -ne 0) {
        throw "Could not read Docker Compose service status."
    }
    foreach ($requiredService in @("db", "api", "frontend")) {
        if ($runningServices -notcontains $requiredService) {
            throw "Required service '$requiredService' is not running."
        }
    }

    Write-Host ""
    Write-Host "P01 local infrastructure smoke test: PASS" -ForegroundColor Green
    Write-Host "Frontend:  http://127.0.0.1:5173"
    Write-Host "API:       http://127.0.0.1:8000/health"
    Write-Host "Readiness: http://127.0.0.1:8000/ready"
    Write-Host ""
    Write-Host "Next: create the first account with:"
    Write-Host "  docker compose exec api python -m app.bootstrap_admin"
    Write-Host "This script does not print secrets, create users, or delete database volumes."
}
catch {
    Write-Host ""
    Write-Host "P01 local infrastructure smoke test: FAILED" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host ""
    Write-Host "Recent container status and logs (review before sharing):"
    & docker compose ps 2>$null
    & docker compose logs --tail 60 db api frontend 2>$null
    exit 1
}
finally {
    Pop-Location
}
