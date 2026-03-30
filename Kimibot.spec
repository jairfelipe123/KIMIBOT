# -*- mode: python ; coding: utf-8 -*-
#
# Kimibot.spec — PyInstaller build descriptor
# Generated for Kimibot v2.0.0 / Python 3.11 / Windows x64
#
# Build with:  pyinstaller --clean --noconfirm Kimibot.spec
# Or simply:   build.bat
#
# ── What this file controls ────────────────────────────────────────────────
#  • Hidden imports for every runtime dependency that PyInstaller's static
#    analysis may miss (cv2 sub-modules, ctypes platform DLLs, mss backends,
#    pydirectinput internals, keyboard hook machinery)
#  • UPX compression — enabled when UPX is on PATH, silent no-op otherwise
#  • Admin-privilege manifest — the bot must write raw input via pydirectinput
#    and use the keyboard hook, both of which require elevated rights
#  • Version metadata block — shown in Explorer › Properties › Details
#  • Single-file output (onefile=True) so the target machine needs nothing else
# ──────────────────────────────────────────────────────────────────────────

import sys
import os
from PyInstaller.utils.win32 import versioninfo

# --------------------------------------------------------------------------
# Version metadata (shown in Explorer > Properties > Details)
# --------------------------------------------------------------------------
version_info = versioninfo.VSVersionInfo(
    ffi=versioninfo.FixedFileInfo(
        filevers=(2, 0, 0, 0),
        prodvers=(2, 0, 0, 0),
        mask=0x3F,
        flags=0x0,
        OS=0x40004,          # VOS_NT_WINDOWS32
        fileType=0x1,        # VFT_APP
        subtype=0x0,
        date=(0, 0),
    ),
    kids=[
        versioninfo.StringFileInfo([
            versioninfo.StringTable(
                "040904B0",   # English (US) / Unicode
                [
                    versioninfo.StringStruct("CompanyName",      "KIMIBOT"),
                    versioninfo.StringStruct("FileDescription",  "Color Detection Game Assistant"),
                    versioninfo.StringStruct("FileVersion",      "2.0.0.0"),
                    versioninfo.StringStruct("InternalName",     "Kimibot"),
                    versioninfo.StringStruct("LegalCopyright",   ""),
                    versioninfo.StringStruct("OriginalFilename", "Kimibot.exe"),
                    versioninfo.StringStruct("ProductName",      "KIMIBOT"),
                    versioninfo.StringStruct("ProductVersion",   "2.0.0.0"),
                ]
            )
        ]),
        versioninfo.VarFileInfo([
            versioninfo.VarStruct("Translation", [0x0409, 1200])
        ]),
    ]
)

# --------------------------------------------------------------------------
# Analysis — collect sources, data files, hidden imports, and binaries
# --------------------------------------------------------------------------
# Bundle the models/ folder when it exists next to the spec file.
# yolov8n.onnx is optional — the app runs without it (AI validation disabled).
# SPECPATH is a PyInstaller built-in: the directory containing this .spec file.
_models_src = os.path.join(SPECPATH, "models")
_datas = [(_models_src, "models")] if os.path.isdir(_models_src) else []

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=_datas,
    # Hidden imports: modules PyInstaller's static tracer misses because they
    # are loaded at runtime via strings, C-extensions, or conditional imports.
    hiddenimports=[
        # ── OpenCV ────────────────────────────────────────────────────────
        # cv2 is a C extension; its Python-side helpers live in cv2.cv2 and
        # the data/ sub-package — pull them all in explicitly.
        "cv2",
        "cv2.cv2",
        "cv2.data",

        # ── numpy internals ───────────────────────────────────────────────
        # PyInstaller usually finds these, but listing them prevents regressions
        # when numpy's internal structure changes across minor versions.
        "numpy",
        "numpy.core",
        "numpy.core._multiarray_umath",
        "numpy.core._multiarray_tests",
        "numpy.lib.stride_tricks",

        # ── mss ───────────────────────────────────────────────────────────
        # mss selects its backend at runtime based on platform; include
        # the Windows-specific screengrab implementation explicitly.
        "mss",
        "mss.windows",
        "mss.base",
        "mss.exception",
        "mss.screenshot",
        "mss.tools",

        # ── pydirectinput ─────────────────────────────────────────────────
        # Thin wrapper around ctypes + win32; its __init__ imports the
        # platform module at runtime, so declare both.
        "pydirectinput",
        "pydirectinput_rgx",   # optional extended variant — safe to include

        # ── keyboard ──────────────────────────────────────────────────────
        # The keyboard module loads its Windows backend lazily. Including
        # these prevents an ImportError when the hook fires at runtime.
        "keyboard",
        "keyboard._winkeyboard",
        "keyboard._canonical_names",
        "keyboard._keyboard_event",
        "keyboard._nixkeyboard",   # imported defensively; unused on Windows

        # ── ctypes (Windows platform DLLs) ───────────────────────────────
        # ctypes itself is always present, but the windll/wintypes helpers
        # come from ctypes.wintypes which can be missed by the tracer.
        "ctypes",
        "ctypes.wintypes",
        "ctypes.util",

        # ── cv2.dnn (ONNX inference backend) ─────────────────────────────
        # cv2.dnn is part of opencv-python but its sub-modules are loaded
        # via C-extension dlopen calls that the tracer cannot follow.
        # The ONNX runtime support specifically lives in the dnn sub-package.
        "cv2.dnn",

        # ── Standard library items sometimes missed by the tracer ─────────
        "threading",
        "tkinter",
        "tkinter.ttk",
        "tkinter.colorchooser",
        # urllib.request is used for the in-app ONNX model download helper
        "urllib.request",
        "urllib.error",
        "urllib.parse",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Trim modules that are definitely unused to keep exe size down
        "matplotlib",
        "scipy",
        "pandas",
        "PIL",
        "pytest",
        "setuptools",
        "distutils",
        "email",
        "html",
        "http",
        # "urllib" intentionally NOT excluded — urllib.request/error/parse are
        # required by the in-app model download helper (listed in hiddenimports).
        "xmlrpc",
        "pydoc",
        "doctest",
        "unittest",
    ],
    noarchive=False,
    optimize=1,   # Strip docstrings (level 1) — safe, no effect on behaviour
)

# --------------------------------------------------------------------------
# PYZ — compressed bytecode archive bundled inside the exe
# --------------------------------------------------------------------------
pyz = PYZ(a.pure)

# --------------------------------------------------------------------------
# EXE — final single-file executable
#
# UPX: enabled by default. PyInstaller falls back silently if UPX is not
# found on PATH, so this flag is safe to leave True on machines without UPX.
#
# Manifest: requestedExecutionLevel=requireAdministrator ensures Windows
# shows the UAC prompt on first launch. pydirectinput and the keyboard hook
# both require elevated privileges to inject input across process boundaries.
# --------------------------------------------------------------------------
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="Kimibot",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,        # strip=True can break OpenCV on Windows — leave False
    upx=True,           # UPX compresses ~30%; PyInstaller ignores this if UPX absent
    upx_exclude=[
        # These DLLs are sensitive to binary patching — exclude from UPX
        "vcruntime140.dll",
        "python3*.dll",
        "cv2*.pyd",
    ],
    runtime_tmpdir=None,
    console=False,      # No console window — GUI-only app
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,   # Inherits host arch (x64 on a 64-bit build machine)
    codesign_identity=None,
    entitlements_file=None,
    onefile=True,       # Everything packed into a single .exe — no installer needed
    # Embed admin-privilege manifest so UAC prompts automatically
    uac_admin=True,
    version=version_info,
)
