$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
python -B -m unittest discover -s checks
if ($LASTEXITCODE) { throw 'Unit suite failed' }
python -B -m checks.regression
if ($LASTEXITCODE) { throw 'Acceptance failed' }
python -B -m checks.portraits
if ($LASTEXITCODE) { throw 'Portrait verification failed' }
python -B -m checks.matrix
if ($LASTEXITCODE) { throw 'Matrix failed' }
python -O -m PyInstaller --noconfirm --clean --hidden-import websockets.sync.client --windowed --onedir --name TimesGateStudio --icon assets/studio.ico --add-data "setup.ps1;." --add-data "assets/familiars;assets/familiars" --hidden-import win32crypt --hidden-import win32timezone --hidden-import win32com.client --exclude-module PyQt6 --exclude-module PyQt5 --exclude-module numpy --exclude-module matplotlib --exclude-module tkinter --exclude-module pandas --exclude-module scipy --log-level ERROR studio_app.py
if ($LASTEXITCODE) { throw 'Packaging failed' }
$dest = Join-Path $PSScriptRoot 'dist\TimesGateStudio'
$browserDir = Join-Path $dest 'browser'
New-Item -ItemType Directory -Path $browserDir -Force | Out-Null
Copy-Item -LiteralPath 'browser/manifest.json','browser/activity.js','browser/bridge.js','browser/blender_events.py','browser/creation.py','browser/hooks.py' -Destination $browserDir -Force
Copy-Item -LiteralPath 'docs' -Destination $dest -Recurse -Force
Copy-Item -LiteralPath 'README.md' -Destination $dest -Force


Copy-Item -LiteralPath 'notices' -Destination $dest -Recurse -Force
