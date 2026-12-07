# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)


ROOT = Path(SPECPATH).resolve()
OPTIONAL_RAPIDOCR_ENGINES = (
    "rapidocr.inference_engine.mnn",
    "rapidocr.inference_engine.openvino",
    "rapidocr.inference_engine.paddle",
    "rapidocr.inference_engine.pytorch",
    "rapidocr.inference_engine.tensorrt",
)


def is_runtime_module(module_name: str) -> bool:
    excluded_parts = {"test", "tests", "testing", "example", "examples"}
    if any(part.casefold() in excluded_parts for part in module_name.split(".")):
        return False
    return not any(
        module_name == engine or module_name.startswith(engine + ".")
        for engine in OPTIONAL_RAPIDOCR_ENGINES
    )


datas = [
    (str(ROOT / "assets" / "icons" / "chevron-down.svg"), "assets/icons"),
    (str(ROOT / "assets" / "icons" / "chevron-up.svg"), "assets/icons"),
    (str(ROOT / "Yomirai_Identity" / "Yomirai.ico"), "Yomirai_Identity"),
    (str(ROOT / "Yomirai_Identity" / "Yomirai_Icon_512.png"), "Yomirai_Identity"),
    (str(ROOT / "Yomirai_Identity" / "Yomirai_Logo_Black.png"), "Yomirai_Identity"),
    (str(ROOT / "Yomirai_Identity" / "Yomirai_Logo_White.png"), "Yomirai_Identity"),
]
binaries = []
hiddenimports = []

datas.extend(
    collect_data_files(
        "rapidocr",
        includes=["config.yaml", "default_models.yaml", "models/*.onnx"],
    )
)
datas.extend(
    collect_data_files(
        "argostranslate",
        excludes=["**/test/**", "**/tests/**", "**/example/**", "**/examples/**"],
    )
)

for package in ("rapidocr", "argostranslate"):
    binaries.extend(collect_dynamic_libs(package))
    hiddenimports.extend(collect_submodules(package, filter=is_runtime_module))

hiddenimports.extend(collect_submodules("onnxruntime.capi", filter=is_runtime_module))
binaries.extend(collect_dynamic_libs("onnxruntime"))

analysis = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "pip_audit",
        "tests",
        *OPTIONAL_RAPIDOCR_ENGINES,
    ],
    noarchive=False,
    optimize=0,
)

# Collection hooks for large runtime dependencies can include their own test
# fixtures as data. They are not needed to run Yomirai and should stay out of
# the portable package.
excluded_data_parts = {"test", "tests", "testing", "example", "examples", "docs"}
analysis.datas = [
    entry
    for entry in analysis.datas
    if not excluded_data_parts.intersection(
        Path(str(entry[0]).replace("\\", "/")).parts
    )
]

pyz = PYZ(analysis.pure)

exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="Yomirai",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "Yomirai_Identity" / "Yomirai.ico"),
    contents_directory="_internal",
)

coll = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Yomirai",
)
