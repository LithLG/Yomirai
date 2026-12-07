from __future__ import annotations

import argparse
import importlib.metadata
import re
import shutil
import sys
import sysconfig
from pathlib import Path, PurePosixPath


BUILD_ONLY_DISTRIBUTIONS = {
    "altgraph",
    "pip",
    "pefile",
    "pyinstaller",
    "pyinstaller-hooks-contrib",
    "pywin32-ctypes",
}
LICENSE_FILENAME = re.compile(
    r"^(license|licence|copying|notice|authors|patents|copyright)([-_.].*)?$",
    re.IGNORECASE,
)


def is_license_path(path: PurePosixPath) -> bool:
    return bool(LICENSE_FILENAME.match(path.name)) or path.name.casefold() == "model_licenses.md"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Copy license and notice files from installed runtime distributions."
    )
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()

    destination = args.destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    site_packages = Path(sysconfig.get_paths()["purelib"]).resolve()
    records: list[tuple[str, str, str, list[str]]] = []
    copied_files: set[Path] = set()

    distributions = sorted(
        importlib.metadata.distributions(),
        key=lambda dist: (dist.metadata.get("Name") or "").casefold(),
    )
    for dist in distributions:
        name = dist.metadata.get("Name") or "unknown distribution"
        normalized_name = re.sub(r"[-_.]+", "-", name).casefold()
        if normalized_name in BUILD_ONLY_DISTRIBUTIONS:
            continue

        license_files: list[str] = []
        for entry in dist.files or ():
            relative = PurePosixPath(str(entry).replace("\\", "/"))
            if not is_license_path(relative):
                continue

            source = Path(dist.locate_file(entry)).resolve()
            try:
                source.relative_to(site_packages)
            except ValueError:
                continue
            if not source.is_file():
                continue

            target = destination.joinpath(*relative.parts)
            try:
                target.resolve().relative_to(destination)
            except ValueError:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            copied_files.add(target)
            license_files.append(relative.as_posix())

        expression = dist.metadata.get("License-Expression") or ""
        license_text = dist.metadata.get("License") or ""
        license_summary = expression or " ".join(license_text.split()) or "not declared in wheel metadata"
        records.append((name, dist.version, license_summary, sorted(set(license_files))))

    manifest = [
        "Yomirai runtime license inventory",
        "Generated from the installed Python distributions used for this build.",
        "Build-only packages (pip, PyInstaller, and their listed helpers) are omitted.",
        "",
    ]
    for name, version, license_summary, paths in records:
        manifest.append(f"{name} {version} | {license_summary}")
        if paths:
            manifest.extend(f"  - {path}" for path in paths)
        else:
            manifest.append("  - No standalone license file was provided in the installed distribution metadata.")

    manifest_path = destination / "MANIFEST.txt"
    manifest_path.write_text("\n".join(manifest) + "\n", encoding="utf-8")
    total_bytes = sum(path.stat().st_size for path in copied_files)
    print(
        f"License inventory: {len(records)} distributions, "
        f"{len(copied_files)} files, {total_bytes} bytes -> {destination}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
