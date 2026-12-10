# PyInstaller spec - SecureDT MEC Edge Agent (single-file Windows console EXE).
# Build from INSIDE this directory:
#   python -m PyInstaller --clean --noconfirm SecureDT_Edge_Agent.spec
# Output: ..\dist\SecureDT_Edge_Agent.exe
import os

from PyInstaller.utils.hooks import collect_submodules

SPEC_DIR = os.path.abspath(SPECPATH)
PROJECT_ROOT = os.path.dirname(SPEC_DIR)

icon_path = os.path.join(SPEC_DIR, "securedt_edge_agent.ico")
version_path = os.path.join(SPEC_DIR, "version_info.txt")

block_cipher = None

a = Analysis(
    [os.path.join(SPEC_DIR, "agent.py")],
    pathex=[SPEC_DIR, PROJECT_ROOT],
    binaries=[],
    datas=[
        (os.path.join(PROJECT_ROOT, "engine", "image_processor.py"), "engine"),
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
        "agent_modules.api_client",
        "agent_modules.connection",
        "agent_modules.heartbeat",
        "agent_modules.logging_config",
        "agent_modules.network_monitor",
        "agent_modules.pairing",
        "agent_modules.registration",
        "agent_modules.security",
        "agent_modules.storage",
        "agent_modules.task_client",
        "agent_modules.telemetry",
        "config",
        "version",
    ] + collect_submodules("PIL"),
    hookspath=[],
    runtime_hooks=[],
    # skimage/scipy are intentionally excluded: image_processor.py falls back
    # to PIL ImageOps.equalize() when skimage is unavailable.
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
    name="SecureDT_Edge_Agent",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    version=version_path if os.path.exists(version_path) else None,
    icon=icon_path if os.path.exists(icon_path) else None,
)
