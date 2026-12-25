$ErrorActionPreference = 'Stop'
$paperclipVersion = '2026.1221.0'
$dataDirectory = Join-Path $PSScriptRoot '.paperclip-data'
$toolsDirectory = Join-Path $PSScriptRoot '.paperclip-tools'
$paperclip = Join-Path $toolsDirectory 'node_modules\.bin\paperclipai.cmd'
$env:PAPERCLIP_NO_BROWSER = '1'

if (-not (Get-Command node.exe -ErrorAction SilentlyContinue)) {
    throw 'Paperclip requires Node.js 24.11 or newer.'
}
$nodeVersion = [version]((node.exe --version).TrimStart('v'))
if ($nodeVersion -lt [version]'24.11.0') {
    throw 'Paperclip requires Node.js 24.11 or newer.'
}

if (-not (Test-Path $paperclip)) {
    New-Item -ItemType Directory -Force $toolsDirectory | Out-Null
    & npm.cmd install --prefix $toolsDirectory --no-save --legacy-peer-deps --no-audit --no-fund --prefer-offline "paperclipai@$paperclipVersion"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if (-not (Test-Path (Join-Path $dataDirectory 'instances\default\config.json'))) {
    & $paperclip onboard --yes --no-install-service --bind loopback --data-dir $dataDirectory
    exit $LASTEXITCODE
}
& $paperclip run --data-dir $dataDirectory
exit $LASTEXITCODE
