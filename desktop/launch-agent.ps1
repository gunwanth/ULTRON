param(
    [Parameter(Mandatory)][ValidateSet('claude','openclaw','hermes-desktop')][string]$App,
    [string]$Model
)
$ErrorActionPreference = 'Stop'
if (!$Model) {
    $Model = if ($App -eq 'openclaw') { 'qwen3.5:4b' } else { 'qwen2.5-coder:latest' }
}
if ($App -eq 'openclaw') {
    $runtime = Join-Path $PSScriptRoot '../.brain/openclaw-runtime'
    $node = Join-Path $runtime 'node-v24.22.3-win-x64'
    if (Test-Path (Join-Path $node 'node.exe')) {
        $env:Path = "$node;$(Join-Path $runtime 'client');$env:Path"
    }
}
if ($App -eq 'hermes-desktop') {
    $env:Path = "$(Join-Path $env:LOCALAPPDATA 'hermes/bin');$env:Path"
}
& ollama launch $App --model $Model
exit $LASTEXITCODE
