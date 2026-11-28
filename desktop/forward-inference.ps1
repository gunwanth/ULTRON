$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$config = Join-Path $root '.brain/k3d-ultron.yaml'
$enabled = Join-Path $root '.brain/desktop/cluster-inference.enabled'
$log = Join-Path $root '.brain/model-forward-error.log'
$mutex = [Threading.Mutex]::new($false, 'Local\ULTRON-InferenceForward')
try {
    try { $owner = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $owner = $true }
    if (!$owner) { return }
    while (Test-Path -LiteralPath $enabled) {
        # Windows PowerShell can treat native stderr as a terminating error.
        $ErrorActionPreference = 'Continue'
        & kubectl.exe --kubeconfig $config -n ultron-inference port-forward --address 127.0.0.1 service/ollama 21434:11434 2> $log
        $ErrorActionPreference = 'Stop'
        Start-Sleep -Seconds 5
    }
} finally {
    if ($owner) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
