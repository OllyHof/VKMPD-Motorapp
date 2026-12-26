$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    throw 'Python is niet gevonden. Installeer Python 3.10 of hoger en probeer opnieuw.'
}

& python -c "import PyInstaller, serial" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Buildhulpmiddelen installeren...'
    & python -m pip install --upgrade pyinstaller -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Installatie van de buildhulpmiddelen is mislukt.' }
}

& python -m PyInstaller --clean --noconfirm motor_app.spec
if ($LASTEXITCODE -ne 0) { throw 'De PyInstaller-build is mislukt.' }

Write-Host ''
Write-Host 'Build klaar: dist\VKMPD\Modbus-DriverApp.exe'
Write-Host 'Deel de volledige map dist\VKMPD, niet alleen de .exe.'
