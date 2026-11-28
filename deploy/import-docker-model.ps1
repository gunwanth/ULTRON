param([string]$ModelName = 'ultron/qwen2.5-coder:7b')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$archive = Join-Path $root '.brain/qwen2.5-coder-2b049651.tar'
$stage = Join-Path $root '.brain/docker-model-import'
$weights = '60e05f2100071479f596b964f89f510f057ce397ea22f2833a0cfe029bfc2463'
$license = '832dd9e00a68dd83b3c3fb9f5588dad7dcf337a0db50f7d9483f310cd292e92e'
New-Item -ItemType Directory -Force $stage | Out-Null
$gguf = Join-Path $stage 'qwen2.5-coder.gguf'
$licensePath = Join-Path $stage "models/blobs/sha256-$license"
if (!(Test-Path $gguf) -or !(Test-Path $licensePath)) {
    tar -xf $archive -C $stage "models/blobs/sha256-$weights" "models/blobs/sha256-$license"
    if ($LASTEXITCODE) { throw 'Model extraction failed' }
    Move-Item -Force (Join-Path $stage "models/blobs/sha256-$weights") $gguf
}
if ((Get-FileHash $gguf).Hash -ne $weights -or (Get-FileHash $licensePath).Hash -ne $license) {
    throw 'Model weight or license checksum mismatch'
}
$env:TEMP = $stage
$env:TMP = $stage
docker model package --gguf $gguf --license $licensePath --context-size 4096 $ModelName
if ($LASTEXITCODE) { throw 'Model package import failed' }
docker model show $ModelName
if ($LASTEXITCODE) { throw 'Model package verification failed' }
