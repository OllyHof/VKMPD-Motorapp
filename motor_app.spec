# -*- mode: python ; coding: utf-8 -*-

# One-file build: everything is packed into a single .exe.
# licenses/ must stay in the .exe: the LGPL of Qt requires the notice and licence texts.
a = Analysis(
    ['motor_app.py'],
    pathex=[],
    binaries=[],
    datas=[('licenses', 'licenses')],
    hiddenimports=['serial.tools.list_ports_windows'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'tk_app'],
    noarchive=False,
    optimize=0,
)
# Parts of Qt that PyInstaller adds, but that this app never uses.
UNUSED = ('opengl32sw', 'Qt6Pdf', 'Qt6Svg', 'Qt6Network', 'Qt6Qml', 'Qt6Quick', 'Qt6VirtualKeyboard', 'Qt6OpenGL',
          'translations', 'plugins/tls', 'plugins/networkinformation', 'plugins/platforminputcontexts',
          'plugins/imageformats', 'plugins/iconengines', 'plugins/generic', 'QtNetwork')
for part in (a.binaries, a.datas):
    part[:] = [item for item in part
               if 'PySide6' not in item[0] or not any(name in item[0].replace('\\', '/') for name in UNUSED)]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Modbus-DriverApp',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
)
