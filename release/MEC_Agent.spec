# PyInstaller spec for SecureDT Edge Agent (single-file Windows console exe).
# Canonical build: use the project-root mec_agent.spec:
#   python -m PyInstaller --clean --noconfirm mec_agent.spec
# This copy is kept identical in effect (no UPX packer, minimal bundled
# data, version info + icon) so building from release/ cannot silently
# produce a packed / over-bundled executable.

import os

from mec_agent.version import INTERNAL_NAME

block_cipher = None

a = Analysis(
    ["mec_agent/agent.py"],
    pathex=[os.path.abspath(".")],
    binaries=[],
    datas=[
        ("engine/image_processor.py", "engine"),
    ],
    hiddenimports=[
        "psutil",
        "requests",
        "urllib3",
        "PIL",
        "PIL.Image",
        "PIL.ImageOps",
        "numpy",
        "engine.image_processor",
        "mec_agent.version",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "django",
        "djangorestframework",
        "pandas",
        "sklearn",
        "skimage",
        "scipy",
        "torch",
        "matplotlib",
        "fpdf",
        "reportlab",
        "channels",
        "daphne",
        "pytest",
        "sphinx",
        "docutils",
        "jinja2",
        "pygments",
        "babel",
        "pygame",
        "IPython",
        "notebook",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name=INTERNAL_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    version=os.path.abspath("installer/file_version_info.txt"),
    icon=os.path.abspath("installer/securedt_edge_agent.ico") if os.path.exists("installer/securedt_edge_agent.ico") else None,
)
