[CmdletBinding()]
param([string]$WranglerJs)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$codePath = Join-Path $env:LOCALAPPDATA 'PFM-Access/device-code.txt'
$code = [IO.File]::ReadAllText($codePath).Trim()
if ($code -cnotmatch '^[0-9a-f]{32}$') { throw 'Missing or invalid local device key' }
function Get-DeviceDigest([string]$value) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($value))).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
}
$digest = Get-DeviceDigest (Get-DeviceDigest ('device:' + $code))
Push-Location "$root/frontend"
try {
    npm run build
    if ($LASTEXITCODE) { throw 'Frontend build failed' }
    Set-Location "$root/cloudflare"
    $params = @('deploy','--var',"DEVICE_DIGEST:$digest")
    if ($WranglerJs) { node $WranglerJs @params }
    else { npx --yes wrangler@4.173.1 @params }
    if ($LASTEXITCODE) { throw 'Cloudflare deployment failed' }
} finally { Pop-Location }
