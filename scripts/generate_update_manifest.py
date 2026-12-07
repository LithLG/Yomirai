"""Create the public metadata file used by Yomirai's update button."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path


OWNER = "LithLG"
REPOSITORY = "Yomirai"
INSTALLER_ASSET_NAME = "Yomirai-Setup-windows-x64.exe"
MAX_INSTALLER_BYTES = 1024 * 1024 * 1024
VERSION_PATTERN = re.compile(
    r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$",
    re.ASCII,
)


def _validate_version(version: str) -> None:
    match = VERSION_PATTERN.fullmatch(version)
    if match is None:
        raise ValueError("Use uma versão SemVer, por exemplo 0.2.0 ou 0.2.0-beta.1.")
    prerelease = match.group(4)
    if prerelease is not None and any(
        part.isdigit() and len(part) > 1 and part.startswith("0")
        for part in prerelease.split(".")
    ):
        raise ValueError("A versão não pode ter zeros à esquerda em identificadores beta numéricos.")


def build_manifest(version: str, installer_path: Path) -> dict[str, object]:
    _validate_version(version)
    installer_path = Path(installer_path)
    if installer_path.name != INSTALLER_ASSET_NAME or not installer_path.is_file():
        raise ValueError(f"Informe o instalador existente chamado {INSTALLER_ASSET_NAME}.")

    size = installer_path.stat().st_size
    if size <= 0 or size > MAX_INSTALLER_BYTES:
        raise ValueError("O tamanho do instalador está vazio ou excede o limite de 1 GiB.")

    digest = hashlib.sha256()
    with installer_path.open("rb") as installer:
        for chunk in iter(lambda: installer.read(1024 * 1024), b""):
            digest.update(chunk)

    tag = f"v{version}"
    return {
        "schema_version": 1,
        "version": version,
        "tag": tag,
        "installer_url": (
            f"https://github.com/{OWNER}/{REPOSITORY}/releases/download/{tag}/"
            f"{INSTALLER_ASSET_NAME}"
        ),
        "size": size,
        "sha256": digest.hexdigest(),
    }


def write_manifest(version: str, installer_path: Path, output_path: Path) -> dict[str, object]:
    manifest = build_manifest(version, installer_path)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=output_path.parent,
            prefix=f".{output_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            json.dump(manifest, temporary_file, indent=2, ensure_ascii=False)
            temporary_file.write("\n")
        os.replace(temporary_path, output_path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return manifest


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="Versão publicada, sem o prefixo v.")
    parser.add_argument(
        "--installer",
        type=Path,
        default=repo_root / "dist" / INSTALLER_ASSET_NAME,
        help="Caminho para o instalador gerado (padrão: dist do projeto).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=repo_root / "updates" / "latest.json",
        help="Arquivo de saída (padrão: updates/latest.json).",
    )
    args = parser.parse_args()
    try:
        manifest = write_manifest(args.version, args.installer, args.output)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Manifesto atualizado: {args.output}")
    print(f"Versão: {manifest['version']}")
    print(f"Tamanho: {manifest['size']} bytes")
    print(f"SHA-256: {manifest['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
