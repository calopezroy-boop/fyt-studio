$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BundledPython = "C:\Users\ADMIN\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

if (Test-Path -LiteralPath $BundledPython) {
    $PythonExe = $BundledPython
} else {
    $PythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonCommand) {
        Write-Host "Python is not installed. Install Python 3.11 x64, enable Add Python to PATH, then rerun this file." -ForegroundColor Yellow
        Start-Process "https://www.python.org/downloads/windows/"
        exit 1
    }
    $PythonExe = $PythonCommand.Source
}

$VenvDir = Join-Path $ProjectDir ".kokoro-venv"
Write-Host "Creating FYT Kokoro environment..." -ForegroundColor Cyan
& $PythonExe -m venv $VenvDir
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install "kokoro>=0.9.4" soundfile "misaki[en]"

Write-Host "" 
Write-Host "Kokoro packages installed." -ForegroundColor Green
Write-Host "If eSpeak NG is not installed, download the latest Windows x64 MSI from:" -ForegroundColor Yellow
Write-Host "https://github.com/espeak-ng/espeak-ng/releases/latest"
Write-Host "After installing eSpeak NG, double-click start-fyt.ps1."
Read-Host "Press Enter to close"
