# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['desktop_app.py'],
    pathex=[],
    binaries=[('dist/ffmpeg-bundle/ffmpeg', '.'), ('dist/ffmpeg-bundle/ffprobe', '.')],
    datas=[('history.json', '.'), ('/Users/pavan/Documents/AI Projects/Chunker/.venv/lib/python3.9/site-packages/PyQt6/Qt6/plugins/platforms', 'PyQt6/Qt6/plugins/platforms'), ('/Users/pavan/Documents/AI Projects/Chunker/.venv/lib/python3.9/site-packages/PyQt6/Qt6/plugins/multimedia', 'PyQt6/Qt6/plugins/multimedia'), ('/Users/pavan/Documents/AI Projects/Chunker/.venv/lib/python3.9/site-packages/PyQt6/Qt6/plugins/styles', 'PyQt6/Qt6/plugins/styles'), ('/Users/pavan/Documents/AI Projects/Chunker/.venv/lib/python3.9/site-packages/PyQt6/Qt6/plugins/iconengines', 'PyQt6/Qt6/plugins/iconengines')],
    hiddenimports=[],
    hookspath=['/Users/pavan/Documents/AI Projects/Chunker/hooks'],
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
    [],
    exclude_binaries=True,
    name='AudioChunker',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version='/var/folders/x0/5c_9ph9s67bd4vplgt29f_sh0000gn/T/tmp.lUR31SNusX',
    icon=['Spline.icns'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='AudioChunker',
)
app = BUNDLE(
    coll,
    name='AudioChunker.app',
    icon='Spline.icns',
    bundle_identifier='com.audiochunker.app',
)
