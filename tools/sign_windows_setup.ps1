# Run as the Windows user who controls the existing stable publishing key.
param(
    [Parameter(Mandatory=$true)][string]$OutputDirectory,
    [Parameter(Mandatory=$true)][string]$PlayerDirectory,
    [Parameter(Mandatory=$true)][string]$Notes,
    [string]$Python = "python",
    [string]$KeyFile = "$env:LOCALAPPDATA\WorldseedPublishing\stable.ed25519.dpapi"
)
$ErrorActionPreference = "Stop"
$identity = Get-Content -Raw -LiteralPath (Join-Path $PlayerDirectory "GPU_BUILD.json") | ConvertFrom-Json
if ($identity.build_kind -ne "windows" -or $identity.commit -notmatch '^[0-9a-f]{40}$' -or
    $identity.display_version -notmatch '^\d+\.\d+\.\d+$') { throw "Unexpected player build" }
$setup = Join-Path $OutputDirectory "WORLDSEED-Setup-$($identity.display_version).exe"
if (-not (Test-Path -LiteralPath $setup -PathType Leaf)) { throw "Missing setup executable" }
$key = ConvertTo-SecureString (Get-Content -Raw -LiteralPath $KeyFile).Trim()
try {
    [System.Net.NetworkCredential]::new("", $key).Password |
        & $Python "$PSScriptRoot\player_release.py" sign $setup --commit $identity.commit --notes $Notes
    if ($LASTEXITCODE -ne 0) { throw "Signing or verification failed" }
} finally {
    $key.Dispose()
}
