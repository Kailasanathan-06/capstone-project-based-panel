# PyInstaller spec for SecureDT Edge Agent (single-file Windows console executable).
# Build reproducibly from the project root:
#   python -m PyInstaller --clean --noconfirm mec_agent.spec

import os

from mec_agent.version import EXECUTABLE_NAME, INTERNAL_NAME, PRODUCT_NAME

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
    # NOTE: skimage/scipy are excluded on purpose. engine/image_processor.py
    # guards `from skimage import exposure` and falls back to PIL
    # ImageOps.equalize() when unavailable, so CLAHE tasks still run.
    # torch/sphinx/pygame/etc. were being pulled in transitively by hooks.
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