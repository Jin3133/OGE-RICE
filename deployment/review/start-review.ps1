param([switch]$NoOpen)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Docker-Checked {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker failed: $args" }
}
Docker-Checked info --format '{{.OSType}}'
function Get-ImageId([string]$reference) {
    $ErrorActionPreference = 'Continue'
    $value = & docker image inspect $reference --format '{{.Id}}' 2>$null
    if ($LASTEXITCODE -eq 0) { return $value }
    return $null
}
$release = Get-Content release-info.json -Raw | ConvertFrom-Json
foreach ($image in @($release.app, $release.db)) {
    $archive = Join-Path $PSScriptRoot $image.archive
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLower() -ne $image.sha256) {
        throw "Archive checksum mismatch: $archive. Download the package again."
    }
    $localId = Get-ImageId $image.reference
    if ($localId -ne $image.id) {
        Docker-Checked load -i $archive
        $loadedId = Get-ImageId $image.reference
        if ($loadedId -ne $image.id) { throw 'Loaded image does not match release metadata' }
    }
}
if (!(Test-Path -LiteralPath .env.review)) {
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $bytes = New-Object byte[] 24; $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $secret = ([BitConverter]::ToString($bytes)).Replace('-', '').ToLower()
    "OGE_REVIEW_DB_PASSWORD=$secret`nOGE_REVIEW_PORT=8080" | Set-Content .env.review -Encoding ASCII
}
$env:OGE_REVIEW_IMAGE = $release.app.reference
Docker-Checked compose --env-file .env.review -p oge-rice-review-current -f compose.review.yml -f compose.bundle.yml up -d --no-build --pull never --wait --wait-timeout 180
$port = 8080
foreach ($line in Get-Content .env.review) { if ($line -match '^OGE_REVIEW_PORT=(\d+)$') { $port = [int]$Matches[1] } }
if ($env:OGE_REVIEW_PORT) { $port = [int]$env:OGE_REVIEW_PORT }
$url = "http://127.0.0.1:$port"
$ready = Invoke-RestMethod "$url/readyz" -TimeoutSec 15
Write-Host "Ready: $url"
if (!$NoOpen) { Start-Process $url }
