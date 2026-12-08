# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = ['can.interfaces.gs_usb', 'can.interfaces.slcan']
hiddenimports += collect_submodules('gs_usb')


a = Analysis(
    ['02_EOL_files\\flash_config\\FlashConfig.py'],
    pathex=['02_EOL_files'],
    binaries=[],
    datas=[('C:\\Users\\DaniilYegarmin\\AppData\\Local\\Programs\\Python\\Python313\\Scripts\\eol-mobotic-case\\02_EOL_files\\resources', 'resources')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ConfigLoader',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['C:\\Users\\DaniilYegarmin\\AppData\\Local\\Programs\\Python\\Python313\\Scripts\\eol-mobotic-case\\02_EOL_files\\icons\\ConfigLoader.ico'],
)
