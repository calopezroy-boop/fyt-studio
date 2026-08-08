$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPython = Join-Path $ProjectDir ".kokoro-venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $VenvPython)) {
    Write-Host "Kokoro is not installed. Run setup-kokoro.ps1 first." -ForegroundColor Yellow
    Read-Host "Press Enter to close"
    exit 1
}

Set-Location -LiteralPath $ProjectDir
& $VenvPython download-kokoro-model.py
if ($LASTEXITCODE -eq 0) {
    $TestFile = Get-ChildItem -LiteralPath $ProjectDir -Filter "kokoro-first-test-*.wav" | Select-Object -First 1
    if ($TestFile) { Start-Process -LiteralPath $TestFile.FullName }
}
Read-Host "Press Enter to close"
