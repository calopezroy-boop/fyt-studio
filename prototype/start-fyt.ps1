$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPython = Join-Path $ProjectDir ".kokoro-venv\Scripts\python.exe"
$BundledPython = "C:\Users\ADMIN\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

if (Test-Path -LiteralPath $VenvPython) { $PythonExe = $VenvPython }
elseif (Test-Path -LiteralPath $BundledPython) { $PythonExe = $BundledPython }
else { $PythonExe = "python" }

Set-Location -LiteralPath $ProjectDir
Start-Process "http://localhost:4173"
& $PythonExe server.py
