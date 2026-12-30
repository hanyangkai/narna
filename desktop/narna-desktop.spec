# -*- mode: python ; coding: utf-8 -*-
# Build: pyinstaller desktop/narna-desktop.spec
# Output (Windows): dist/NARNA-Desktop/NARNA.exe   — windowed, no console
# Output (macOS):   dist/NARNA.app                  — double-click app bundle

import sys

from PyInstaller.utils.hooks import collect_data_files

block_cipher = None
IS_MAC = sys.platform == 'darwin'
ICON = '../apps/store-assets/icon-1024.png'
VERSION = '0.6.0'

a = Analysis(
    ['run_desktop.py'],
    pathex=['..', '../src'],
    binaries=[],
    datas=[
        ('../src/uap/desktop_static', 'uap/desktop_static'),
        ('../src/uap/_packages', 'uap/_packages'),
        ('../specs/examples/packages', 'specs/examples/packages'),
        ('../apps/store-assets/icon-1024.png', 'store-assets'),
        # Blank documents that the Word and PowerPoint libraries start from.
        *collect_data_files('docx'),
        *collect_data_files('pptx'),
    ],
    hiddenimports=[
        'uvicorn.logging',
        'uvicorn.loops',
        'uvicorn.loops.auto',
        'uvicorn.protocols',
        'uvicorn.protocols.http',
        'uvicorn.protocols.http.auto',
        'uvicorn.protocols.websockets',
        'uvicorn.protocols.websockets.auto',
        'uvicorn.lifespan',
        'uvicorn.lifespan.on',
        'fastapi',
        'pydantic',
        'uap',
        'uap.desktop_app',
        'uap.desktop_server',
        'uap.windows_motw',
        'uap.desktop_tray',
        'uap.narna_agent',
        'uap.model_router',
        'uap.adqa',
        'uap.agent_tools',
        'uap.computer_access',
        'uap.computer_apps',
        'uap.app_control',
        'uap.local_tools',
        'uap.desktop_apps',
        *(['ApplicationServices', 'HIServices', 'Quartz', 'AppKit'] if IS_MAC else ['comtypes', 'comtypes.client', 'comtypes.stream', 'comtypes.persist', 'comtypes.shelllink']),
        'openpyxl',
        'docx',
        'pptx',
        'pypdf',
        'yaml',
        'jsonschema',
        'webview',
        'pystray',
        'pystray._base',
        'PIL',
        'PIL.Image',
        'PIL.ImageDraw',
        'PIL.ImageFont',
        'PIL.IcoImagePlugin',
        'PIL.IcnsImagePlugin',
    ],
    hookspath=[],
    hooksconfig={},
    # Clear Mark of the Web on Windows before pythonnet loads Python.Runtime.dll.
    runtime_hooks=['rthook_unblock_motw.py'] if sys.platform.startswith('win') else [],
    excludes=['tkinter', 'matplotlib', 'numpy', 'pandas', 'torch'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='NARNA',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=not IS_MAC,
    console=False,
    icon=ICON,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=not IS_MAC,
    upx_exclude=[],
    name='NARNA-Desktop',
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name='NARNA.app',
        icon=ICON,
        bundle_identifier='org.narna.desktop',
        version=VERSION,
        info_plist={
            'CFBundleDisplayName': 'NARNA',
            'CFBundleShortVersionString': VERSION,
            'NSHighResolutionCapable': True,
            'LSMinimumSystemVersion': '11.0',
            'NSDesktopFolderUsageDescription': 'NARNA chỉ đọc và sắp xếp file trong thư mục anh/chị đã chọn.',
            'NSDocumentsFolderUsageDescription': 'NARNA chỉ đọc và sắp xếp file trong thư mục anh/chị đã chọn.',
            'NSDownloadsFolderUsageDescription': 'NARNA chỉ đọc và sắp xếp file trong thư mục anh/chị đã chọn.',
            'NSRemovableVolumesUsageDescription': 'NARNA chỉ đọc và sắp xếp file trong thư mục anh/chị đã chọn.',
            'NSCameraUsageDescription': 'App được chia sẻ mà anh/chị mở có thể xin dùng camera.',
            'NSMicrophoneUsageDescription': 'App được chia sẻ mà anh/chị mở có thể xin dùng micro.',
            'NSNetworkVolumesUsageDescription': 'NARNA chỉ đọc và sắp xếp file trong thư mục anh/chị đã chọn.',
        },
    )
