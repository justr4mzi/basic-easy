$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Test-Path .venv\Scripts\python.exe)) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& .\.venv\Scripts\python.exe -m unittest test_core -v
if ($LASTEXITCODE) { exit $LASTEXITCODE }
if (Get-Command node -ErrorAction SilentlyContinue) {
  node --test test_app.mjs
  if ($LASTEXITCODE) { exit $LASTEXITCODE }
} else { Write-Host 'Node.js absent : tests de la page web ignores.' }
& .\.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name BasicEasy --workpath build-release --distpath release --icon app.ico --add-data "app.ico;." --add-data "icon-192.png;." --add-data "qr.js;." --add-data "desktop;desktop" --add-data "LICENSE-basicfit.txt;." --add-data "LICENSE-QR.txt;." --add-data "LICENSE-Archivo.txt;." --exclude-module tkinter --collect-all curl_cffi --log-level WARN BasicEasy.py
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$test = Start-Process .\release\BasicEasy.exe '--self-test' -Wait -PassThru
exit $test.ExitCode