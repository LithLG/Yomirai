from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import pytest


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "generate_update_manifest.py"
SPEC = importlib.util.spec_from_file_location("generate_update_manifest", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
manifest_script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(manifest_script)


def test_build_manifest_uses_installer_size_hash_and_official_release_url(tmp_path: Path) -> None:
    installer = tmp_path / manifest_script.INSTALLER_ASSET_NAME
    content = b"installer bytes"
    installer.write_bytes(content)

    manifest = manifest_script.build_manifest("0.2.0-beta.1", installer)

    assert manifest["version"] == "0.2.0-beta.1"
    assert manifest["tag"] == "v0.2.0-beta.1"
    assert manifest["size"] == len(content)
    assert manifest["sha256"] == hashlib.sha256(content).hexdigest()
    assert manifest["installer_url"] == (
        "https://github.com/LithLG/Yomirai/releases/download/v0.2.0-beta.1/"
        "Yomirai-Setup-windows-x64.exe"
    )


def test_write_manifest_replaces_output_with_valid_json(tmp_path: Path) -> None:
    installer = tmp_path / manifest_script.INSTALLER_ASSET_NAME
    installer.write_bytes(b"installer")
    output = tmp_path / "updates" / "latest.json"

    manifest_script.write_manifest("0.2.0", installer, output)

    assert output.exists()
    assert '"version": "0.2.0"' in output.read_text(encoding="utf-8")
    assert list(output.parent.iterdir()) == [output]


@pytest.mark.parametrize("version", ["latest", "1.0", "1.0.0-beta.01"])
def test_build_manifest_rejects_invalid_versions(version: str, tmp_path: Path) -> None:
    installer = tmp_path / manifest_script.INSTALLER_ASSET_NAME
    installer.write_bytes(b"installer")

    with pytest.raises(ValueError, match="versão"):
        manifest_script.build_manifest(version, installer)


def test_build_manifest_requires_the_expected_installer_name(tmp_path: Path) -> None:
    installer = tmp_path / "other-setup.exe"
    installer.write_bytes(b"installer")

    with pytest.raises(ValueError, match="Yomirai-Setup-windows-x64.exe"):
        manifest_script.build_manifest("0.2.0", installer)
