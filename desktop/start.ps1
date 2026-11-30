param([switch]$BuildOnly,[switch]$RegisterStartup,[switch]$GatewayOnly)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$out = Join-Path $root '.brain\desktop'
New-Item -ItemType Directory -Path $out -Force | Out-Null
$exe = Join-Path $out 'Ultron.exe'
$framework = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$refs = @('System.Speech','PresentationFramework','WindowsBase','PresentationCore') | ForEach-Object { "/reference:$framework\WPF\$_.dll" }
if (!(Test-Path $exe) -or (Get-ChildItem "$PSScriptRoot\*.cs" | Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1).LastWriteTimeUtc -gt (Get-Item $exe).LastWriteTimeUtc) {
    & "$framework\csc.exe" /nologo /target:winexe "/out:$exe" /reference:System.Web.Extensions.dll /reference:System.Xaml.dll /reference:System.Net.Http.dll /reference:System.Windows.Forms.dll /reference:System.Drawing.dll $refs "$PSScriptRoot\Overlay.cs" "$PSScriptRoot\Microphone.cs"
    if ($LASTEXITCODE) { throw 'Desktop compilation failed' }
}
if ($BuildOnly) { return }
if ($RegisterStartup) {
    $launchArgs = '-NoProfile -ExecutionPolicy RemoteSigned -WindowStyle Hidden -File "{0}"' -f $PSCommandPath
    try {
        $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $launchArgs -WorkingDirectory $root
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
        $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
        $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive
        Register-ScheduledTask -TaskName 'ULTRON desktop' -Action $action -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $user) -Principal $principal -Settings $settings -Force | Out-Null
    } catch {
        $startupFolder = [Environment]::GetFolderPath('Startup')
        $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $startupFolder 'ULTRON desktop.lnk'))
        $shortcut.TargetPath = (Get-Command powershell.exe).Source
        $shortcut.Arguments = $launchArgs
        $shortcut.WorkingDirectory = $root
        $shortcut.Save()
    }
}
if (!$env:ULTRON_GATEWAY) {
    if (Test-Path -LiteralPath (Join-Path $out 'pc-files.enabled')) { $env:ULTRON_PC_FILES = '1' }
    $eventState = Join-Path $root '.brain/n8n'
    if ((Test-Path "$eventState/events.sqlite") -and (Test-Path "$eventState/webhook.key")) {
        $eventsLauncher = Join-Path $root 'deploy/n8n/start.ps1'
        Start-Process powershell.exe -ArgumentList ('-NoProfile -ExecutionPolicy RemoteSigned -File "{0}"' -f $eventsLauncher) -WindowStyle Hidden
    }
    $googleGrant = Join-Path $root '.private/token.secret'
    if (!$env:ULTRON_GOOGLE_TOKEN -and (Test-Path -LiteralPath $googleGrant -PathType Leaf)) {
        $env:ULTRON_GOOGLE_TOKEN = $googleGrant
    }
    $statusFile = Join-Path $root '.private/repo-status.json'
    if (!$env:ULTRON_REPO_STATUS -and (Test-Path $statusFile)) {
        $env:ULTRON_REPO_STATUS = Get-Content -LiteralPath $statusFile -Raw
    }
    if (!$env:OLLAMA_URL -and (Test-Path (Join-Path $out 'cluster-inference.enabled'))) {
        $env:OLLAMA_URL = 'http://127.0.0.1:21434'
        $env:ULTRON_MODEL = 'qwen3.5:4b'
        $docker = Get-Command docker.exe -ErrorAction SilentlyContinue
        if ($docker -and !(Get-Process 'Docker Desktop' -ErrorAction SilentlyContinue)) {
            Start-Process -FilePath $docker.Source -ArgumentList 'desktop start --detach' -WindowStyle Hidden
        }
        $forward = Join-Path $PSScriptRoot 'forward-inference.ps1'
        Start-Process powershell.exe -ArgumentList ('-NoProfile -ExecutionPolicy RemoteSigned -File "{0}"' -f $forward) -WindowStyle Hidden
    }
    $secret = Join-Path $out 'token.dpapi'
    if (!(Test-Path $secret)) { ConvertTo-SecureString ([guid]::NewGuid().ToString('N')+[guid]::NewGuid().ToString('N')) -AsPlainText -Force | ConvertFrom-SecureString | Set-Content -LiteralPath $secret }
    $env:ULTRON_TOKEN = [Net.NetworkCredential]::new('', ((Get-Content $secret -Raw).Trim() | ConvertTo-SecureString)).Password
    $env:ULTRON_STATE = Join-Path $root '.brain'
    try { Invoke-RestMethod 'http://127.0.0.1:8642/v2/tools' -Headers @{Authorization="Bearer $env:ULTRON_TOKEN"} -TimeoutSec 1 | Out-Null }
    catch {
        $pythonExe = Join-Path $root '.venv\Scripts\python.exe'
        if (!(Test-Path $pythonExe)) { $pythonExe = (Get-Command python -ErrorAction Stop).Source }
        Start-Process $pythonExe -ArgumentList ('"{0}"' -f (Join-Path $root 'ultron.py')) -WorkingDirectory $root -WindowStyle Hidden
    }
} elseif (!$env:ULTRON_TOKEN) { throw 'Set the paired gateway token first.' }
if (!$GatewayOnly) { Start-Process -FilePath $exe }

