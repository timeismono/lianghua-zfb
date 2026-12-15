[CmdletBinding()]
param(
    [switch]$UseExistingKey
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $repoRoot

function Invoke-DockerChecked {
    param([string[]]$Arguments, [string]$FailureMessage)
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) { throw $FailureMessage }
}

$secureOne = $null
$secureTwo = $null
$plainOne = $null
$plainTwo = $null
$pointer = [IntPtr]::Zero

try {
    if ($env:OS -ne "Windows_NT") {
        throw "This initializer is for Windows 11 PowerShell and uses NTFS access controls."
    }
    if (-not (Test-Path ".env")) {
        throw "Missing .env. Complete the P01 local setup before initializing backups."
    }
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker CLI not found. Install and start Docker Desktop first."
    }

    $secretPath = Join-Path $repoRoot ".secrets/restic-password"
    $existingKey = Test-Path $secretPath
    $repositoryExists = Test-Path "backups/restic/config"

    if ($existingKey -and -not $UseExistingKey) {
        throw "The backup password file already exists. Re-run with -UseExistingKey to retry without replacing it."
    }
    if (-not $existingKey -and $UseExistingKey) {
        throw "-UseExistingKey was specified but .secrets/restic-password does not exist."
    }
    if ($repositoryExists -and -not $existingKey) {
        throw "An encrypted repository exists but its password file is missing. Recover the original passphrase; do not create a new key."
    }

    if (Get-Command git -ErrorAction SilentlyContinue) {
        & git check-ignore -q ".secrets/restic-password"
        if ($LASTEXITCODE -ne 0) { throw ".secrets/restic-password is not Git-ignored. Stop before creating a secret." }
        & git check-ignore -q "backups/restic"
        if ($LASTEXITCODE -ne 0) { throw "backups/restic is not Git-ignored. Stop before creating a repository." }
    }

    New-Item -ItemType Directory -Force -Path ".secrets", "backups/restic" | Out-Null
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

    $directoryAcl = New-Object System.Security.AccessControl.DirectorySecurity
    $directoryAcl.SetAccessRuleProtection($true, $false)
    $directoryAcl.SetOwner([System.Security.Principal.NTAccount]::new($identity))
    $directoryAcl.AddAccessRule([System.Security.AccessControl.FileSystemAccessRule]::new(
        $identity, "FullControl", "ContainerInherit,ObjectInherit", "None", "Allow"))
    $directoryAcl.AddAccessRule([System.Security.AccessControl.FileSystemAccessRule]::new(
        "NT AUTHORITY\SYSTEM", "FullControl", "ContainerInherit,ObjectInherit", "None", "Allow"))
    if ($PSVersionTable.PSEdition -eq 'Desktop') {
        (Get-Item ".secrets").SetAccessControl($directoryAcl)
    } else {
        [System.IO.FileSystemAclExtensions]::SetAccessControl((Get-Item ".secrets"), $directoryAcl)
    }

    if (-not $existingKey) {
        Write-Host "Create a strong restic encryption passphrase (minimum 32 characters)."
        Write-Host "Keep a separate offline recovery copy. Losing this passphrase makes backups unrecoverable."
        $secureOne = Read-Host "New backup passphrase" -AsSecureString
        $secureTwo = Read-Host "Confirm backup passphrase" -AsSecureString

        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureOne)
        $plainOne = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
        $pointer = [IntPtr]::Zero

        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureTwo)
        $plainTwo = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
        $pointer = [IntPtr]::Zero

        if ($plainOne.Length -lt 32) { throw "Passphrase must be at least 32 characters." }
        if ($plainOne -ne $plainTwo) { throw "Passphrases do not match." }

        [System.IO.File]::WriteAllText($secretPath, $plainOne, [System.Text.UTF8Encoding]::new($false))
        $plainOne = $null
        $plainTwo = $null
        $secureOne.Dispose()
        $secureTwo.Dispose()
        $secureOne = $null
        $secureTwo = $null
    }
    else {
        Write-Host "Using the existing backup key. It will not be read into PowerShell or overwritten."
    }

    $fileAcl = New-Object System.Security.AccessControl.FileSecurity
    $fileAcl.SetAccessRuleProtection($true, $false)
    $fileAcl.SetOwner([System.Security.Principal.NTAccount]::new($identity))
    $fileAcl.AddAccessRule([System.Security.AccessControl.FileSystemAccessRule]::new($identity, "FullControl", "Allow"))
    $fileAcl.AddAccessRule([System.Security.AccessControl.FileSystemAccessRule]::new("NT AUTHORITY\SYSTEM", "FullControl", "Allow"))
    if ($PSVersionTable.PSEdition -eq 'Desktop') {
        (Get-Item $secretPath).SetAccessControl($fileAcl)
    } else {
        [System.IO.FileSystemAclExtensions]::SetAccessControl((Get-Item $secretPath), $fileAcl)
    }

    Write-Host "Building the isolated backup utility..."
    Invoke-DockerChecked -Arguments @("compose", "--profile", "backup", "build", "backup") -FailureMessage "Backup utility image build failed."
    Write-Host "Initializing or checking the encrypted local repository..."
    Invoke-DockerChecked -Arguments @("compose", "--profile", "backup", "run", "--rm", "--no-deps", "backup", "init") -FailureMessage "Restic repository initialization/check failed."

    Write-Host ""
    Write-Host "P01 encrypted backup repository is ready."
    Write-Host "Password file: .secrets/restic-password (plaintext key file, NTFS ACL restricted to current user and SYSTEM)"
    Write-Host "Repository:    backups/restic (encrypted restic repository)"
    Write-Host "Keep a separate offline recovery copy of the passphrase and enable BitLocker."
}
catch {
    Write-Host "P01 backup initialization: FAILED" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    throw
}
finally {
    if ($pointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
    if ($secureOne) { $secureOne.Dispose() }
    if ($secureTwo) { $secureTwo.Dispose() }
    $plainOne = $null
    $plainTwo = $null
    Pop-Location
}
