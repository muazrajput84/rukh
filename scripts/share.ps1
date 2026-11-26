# Gives the running app a temporary public https address with a free Cloudflare quick tunnel.
# Start Rukh first (Start Rukh.bat or "uv run rukh run") in another window. The address changes every time the tunnel
# starts, and closing this window stops sharing.
param([int]$Port = 8080)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

$listening = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if (-not $listening) {
    Write-Host "Rukh is not running on port $Port. Start it with Start Rukh.bat first, then run this again."
    exit 1
}

# Explains what sharing means, replaces a published demo password and lists the administrators.
uv run rukh share-check
if ($LASTEXITCODE -ne 0) { exit 1 }

$answer = Read-Host 'Type SHARE to publish Rukh now, or press Enter to cancel'
if ($answer -cne 'SHARE') {
    Write-Host 'Rukh was not shared.'
    exit 0
}

if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
    Write-Host 'Installing cloudflared with winget...'
    winget install --id Cloudflare.cloudflared --accept-source-agreements --accept-package-agreements
    Write-Host 'Close and reopen this window, then run Share Rukh again.'
    exit 0
}
Write-Host 'Look for the https://....trycloudflare.com address below. Close this window to stop sharing.'
cloudflared tunnel --url "http://localhost:$Port"
