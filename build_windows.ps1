$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

# Prefer the py launcher: 'python' can be the Microsoft Store placeholder.
$python = Get-Command py, python -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $python) {
    throw 'Python is niet gevonden. Installeer Python 3.10 of hoger en probeer opnieuw.'
}

& $python -c "import sys, importlib.util as u; sys.exit(not all(map(u.find_spec, ('PyInstaller', 'serial', 'PySide6'))))"
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Buildhulpmiddelen installeren...'
    & $python -m pip install --upgrade pyinstaller -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Installatie van de buildhulpmiddelen is mislukt.' }
}

& $python -m PyInstaller --clean --noconfirm motor_app.spec
if ($LASTEXITCODE -ne 0) { throw 'De PyInstaller-build is mislukt.' }

Write-Host ''
Write-Host 'Build klaar: dist\Modbus-DriverApp.exe'
Write-Host 'Dit ene bestand is genoeg om de app te delen.'
