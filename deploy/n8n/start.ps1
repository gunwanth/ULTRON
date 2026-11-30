param([switch]$Configure)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot/../..").Path
$state = Join-Path $root '.brain/n8n'
$cli = Join-Path $state 'runtime/node_modules/n8n/bin/n8n'
if (!(Test-Path -LiteralPath $cli)) { throw 'Install n8n@2.23.4 in .brain/n8n/runtime first.' }
$node = (Get-Command node.exe).Source
$env:N8N_USER_FOLDER = $state
$env:DB_TYPE = 'sqlite'
$env:DB_SQLITE_DATABASE = Join-Path $state 'events.sqlite'
$env:N8N_LISTEN_ADDRESS = '127.0.0.1'
$env:N8N_HOST = '127.0.0.1'
$env:N8N_PORT = '15678'
$env:N8N_RUNNERS_BROKER_PORT = '15679'
$env:N8N_METRICS = 'false'
$env:N8N_DIAGNOSTICS_ENABLED = 'false'
$env:N8N_VERSION_NOTIFICATIONS_ENABLED = 'false'
$env:N8N_TEMPLATES_ENABLED = 'false'
$env:N8N_DISABLE_UI = 'true'
$env:N8N_PUBLIC_API_DISABLED = 'true'
$env:EXECUTIONS_DATA_SAVE_ON_SUCCESS = 'none'
$env:EXECUTIONS_DATA_SAVE_ON_ERROR = 'none'
$keyFile = Join-Path $state 'webhook.key'
if ($Configure) {
    if (Get-NetTCPConnection -LocalPort 15678 -State Listen -ErrorAction SilentlyContinue) {
        throw 'Stop the dedicated events instance before configuring it.'
    }
    if (!(Test-Path $keyFile)) {
        $bytes = New-Object byte[] 32
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
        [IO.File]::WriteAllText($keyFile,[Convert]::ToBase64String($bytes))
    }
    $binding = @{id='ultronEventsHeader';name='ULTRON event requests'}
    $credential = @{id=$binding.id;name=$binding.name;type='httpHeaderAuth';data=@{
        name='X-Ultron-Events';value=[IO.File]::ReadAllText($keyFile).Trim()
    }}
    $workflow = Get-Content "$PSScriptRoot/validated-events.json" -Raw | ConvertFrom-Json
    $hook = $workflow.nodes | Where-Object name -eq 'ULTRON events'
    $hook | Add-Member -MemberType NoteProperty -Name credentials -Value @{httpHeaderAuth=$binding}
    $privateImport = Join-Path $state ("import-" + [guid]::NewGuid().ToString('N') + ".json")
    try {
        [IO.File]::WriteAllText($privateImport,(ConvertTo-Json -InputObject @($credential) -Depth 8))
        & $node $cli import:credentials "--input=$privateImport"
        if ($LASTEXITCODE) { throw 'Credential import failed.' }
        [IO.File]::WriteAllText($privateImport,($workflow | ConvertTo-Json -Depth 40))
        & $node $cli import:workflow "--input=$privateImport"
        if ($LASTEXITCODE) { throw 'Workflow import failed.' }
        & $node $cli publish:workflow "--id=$($workflow.id)"
        if ($LASTEXITCODE) { throw 'Workflow publication failed.' }
    } finally {
        if (Test-Path -LiteralPath $privateImport) { Remove-Item -LiteralPath $privateImport }
    }
}
if (!(Test-Path -LiteralPath $keyFile)) { throw 'Run the setup once with -Configure.' }
if (!(Get-NetTCPConnection -LocalPort 15678 -State Listen -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $node -ArgumentList ('"{0}" start' -f $cli) -WorkingDirectory $state -WindowStyle Hidden -RedirectStandardOutput "$state/service.log" -RedirectStandardError "$state/service-error.log"
}
