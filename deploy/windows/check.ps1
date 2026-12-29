param([string]$PublicHost)
$ErrorActionPreference = 'Stop'
$health = Invoke-RestMethod 'http://127.0.0.1:8000/health' -TimeoutSec 10
if ($health.status -ne 'ready') { throw 'Backend is not ready' }
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Push-Location $root
try {
    $json = & ".\.venv\Scripts\python.exe" -c "from cloudswift_api import request_json; import json; print(json.dumps(request_json('GET','/sync/health',api_url='http://127.0.0.1:8000')))"
    if ($LASTEXITCODE -ne 0) { throw 'Authenticated sync health failed' }
    $sync = $json | ConvertFrom-Json
} finally { Pop-Location }
if (!$sync.running -or $sync.status -ne 'ready' -or @($sync.errors.PSObject.Properties.Name | Where-Object { $_ }).Count -gt 0) { throw 'Sync not ready. Check internal logs.' }
foreach ($port in 8000,8501) {
    foreach ($item in (Get-NetTCPConnection -LocalPort $port -State Listen)) {
        if ($item.LocalAddress -notin @('127.0.0.1','::1')) { throw "Port $port is exposed outside loopback" }
    }
}
function Test-CrmFrontend([string]$BaseUrl) {
    $reply = Invoke-RestMethod "$BaseUrl/_stcore/health" -TimeoutSec 15
    if ("$reply".Trim() -ne 'ok') { throw "Unexpected frontend response from $BaseUrl" }
}
Test-CrmFrontend 'http://127.0.0.1:8501'
Write-Output "Local services ready. Sync version $($sync.latest_version). Indexed chunks $($sync.indexed_chunks)."
if ($PublicHost) {
    if ($PublicHost -notmatch '^[a-zA-Z0-9.-]+$') { throw 'Enter just the DNS hostname' }
    Test-CrmFrontend "https://$PublicHost"
    Write-Output 'HTTPS health responded. Test the interactive app from a separate network next.'
}
