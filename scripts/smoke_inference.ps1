# PowerShell 5.1+. Uploads one original synthetic image to an isolated demo project.
param([string]$BaseUrl = 'http://127.0.0.1:8080')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$image = Join-Path $root 'tests/fixtures/examiner-board.png'
$freeze = Get-Content (Join-Path $root 'config/yolo11n-evaluation-freeze.json') -Raw | ConvertFrom-Json
$ready = Invoke-RestMethod "$BaseUrl/api/model/readiness"
if ($ready.status -ne 'ready' -or $ready.device -ne 'cpu' -or $ready.model_sha256 -ne $freeze.checkpoint_sha256) {
    throw 'Verified CPU model unavailable.'
}
$json = & curl.exe --fail --silent --show-error -F "image=@$image;type=image/png" "$BaseUrl/api/images"
if ($LASTEXITCODE -ne 0) { throw 'Smoke image upload failed.' }
$upload = $json | ConvertFrom-Json
if (-not $upload.id -or $upload.width -ne 640 -or $upload.height -ne 640) { throw 'Invalid upload response.' }
$result = Invoke-RestMethod -Method Post -Uri "$BaseUrl/api/images/$($upload.id)/predict"
if ($result.model_sha256 -ne $freeze.checkpoint_sha256 -or $null -eq $result.inference_ms -or
    -not ($result.inference_ms -gt 0) -or [double]::IsInfinity($result.inference_ms) -or
    $result.predictions -isnot [array] -or $result.predictions.Count -lt 1) {
    throw 'Expected a timed, nonempty response from the frozen model on the smoke image.'
}
foreach ($p in $result.predictions) {
    foreach ($field in 'class_id','confidence','x','y','width','height') {
        $value = $p.$field
        if ($null -eq $value -or [double]::IsNaN($value) -or [double]::IsInfinity($value)) {
            throw "Missing or nonfinite prediction field: $field"
        }
    }
    if ([guid]::Empty -eq [guid]::Parse($p.id) -or $p.class_id -notin (0..5) -or
        $p.confidence -lt 0.25 -or $p.confidence -gt 1 -or
        $p.x -lt 0 -or $p.y -lt 0 -or $p.width -lt 1 -or $p.height -lt 1 -or
        ($p.x + $p.width) -gt $upload.width -or ($p.y + $p.height) -gt $upload.height) {
        throw 'Prediction violates the six-class original-pixel API contract.'
    }
}
Write-Output "PASS: $($result.predictions.Count) real detections in $($result.inference_ms) ms; SHA-256 $($result.model_sha256)"
