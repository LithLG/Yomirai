from __future__ import annotations

import hashlib
import threading
from pathlib import Path

import pytest
import requests

from core.update_manager import (
    INSTALLER_ASSET_NAME,
    RELEASES_PAGE_URL,
    UPDATE_MANIFEST_URL,
    UpdateError,
    UpdateCheckResult,
    UpdateInfo,
    UpdateManager,
    version_key,
)


class FakeResponse:
    def __init__(
        self,
        payload=None,
        *,
        content=b"",
        url="",
        headers=None,
        status_code=200,
    ) -> None:
        self.payload = payload
        self.content = content
        self.url = url
        self.headers = headers or {}
        self.status_code = status_code
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_exc_info) -> None:
        self.closed = True

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(
                f"HTTP {self.status_code}",
                response=self,
            )

    def json(self):
        return self.payload

    def iter_content(self, _chunk_size: int):
        yield self.content


class FakeSession:
    def __init__(self, responses) -> None:
        self.responses = list(responses)
        self.calls = []

    def get(self, url: str, **kwargs):
        self.calls.append((url, kwargs))
        return self.responses.pop(0)


def make_manifest(version: str, *, digest: str | None = None, size: int = 100) -> dict:
    tag = f"v{version}"
    return {
        "schema_version": 1,
        "version": version,
        "tag": tag,
        "installer_url": (
            f"https://github.com/LithLG/Yomirai/releases/download/{tag}/"
            f"{INSTALLER_ASSET_NAME}"
        ),
        "size": size,
        "sha256": digest or "a" * 64,
    }


def test_version_key_orders_stable_and_prerelease_versions() -> None:
    assert version_key("0.2.0-beta.2") < version_key("0.2.0-beta.10")
    assert version_key("0.2.0-beta") < version_key("0.2.0")
    assert version_key("1.0.0-Beta") < version_key("1.0.0-beta")
    assert version_key("not-a-version") is None
    assert version_key("1.0.0-beta..1") is None
    assert version_key("1.0.0-beta.01") is None
    assert version_key("１.0.0") is None


def test_check_for_update_reads_latest_manifest_without_calling_the_api() -> None:
    session = FakeSession(
        [
            FakeResponse(
                make_manifest("0.3.0-beta.1", digest="b" * 64),
                url=UPDATE_MANIFEST_URL,
            )
        ]
    )

    update = UpdateManager(session).check_for_update("0.1.0-beta")

    assert update is not None
    assert update.version == "0.3.0-beta.1"
    assert update.sha256 == "b" * 64
    assert update.asset_size == 100
    assert session.calls[0][0] == UPDATE_MANIFEST_URL
    assert session.calls[0][1]["timeout"] == (5, 15)
    assert "api.github.com" not in session.calls[0][0]


def test_check_for_update_returns_none_when_app_is_current() -> None:
    session = FakeSession(
        [FakeResponse(make_manifest("0.1.0-beta"), url=UPDATE_MANIFEST_URL)]
    )

    assert UpdateManager(session).check_for_update("0.1.0-beta") is None


def test_check_details_reports_latest_release_when_installed_build_is_newer() -> None:
    session = FakeSession(
        [FakeResponse(make_manifest("0.2.2-beta"), url=UPDATE_MANIFEST_URL)]
    )

    result = UpdateManager(session).check_for_update_details("0.3.0-beta")

    assert isinstance(result, UpdateCheckResult)
    assert result.installed_version == "0.3.0-beta"
    assert result.latest_version == "0.2.2-beta"
    assert result.available_update is None
    assert result.installed_is_newer is True


def test_check_details_includes_available_update_and_release_link() -> None:
    session = FakeSession(
        [FakeResponse(make_manifest("0.3.0-beta"), url=UPDATE_MANIFEST_URL)]
    )

    result = UpdateManager(session).check_for_update_details("0.2.2-beta")

    assert result.latest_version == "0.3.0-beta"
    assert result.available_update is not None
    assert result.available_update.version == "0.3.0-beta"
    assert result.latest_release_url.endswith("/v0.3.0-beta")
    assert result.installed_is_newer is False


def test_check_for_update_rejects_a_redirected_manifest_response() -> None:
    session = FakeSession(
        [
            FakeResponse(
                make_manifest("0.2.0"),
                url="https://example.invalid/releases",
            )
        ]
    )

    with pytest.raises(UpdateError, match="redirecionada para um endereço não confiável"):
        UpdateManager(session).check_for_update("0.1.0-beta")


def test_check_for_update_reports_an_unpublished_manifest_with_manual_link() -> None:
    session = FakeSession(
        [
            FakeResponse(
                {},
                url=UPDATE_MANIFEST_URL,
                status_code=404,
            )
        ]
    )

    with pytest.raises(UpdateError) as error:
        UpdateManager(session).check_for_update("0.1.0-beta")

    assert "ainda não foi publicado" in str(error.value)
    assert RELEASES_PAGE_URL in str(error.value)
    assert len(session.calls) == 1


def test_check_for_update_rejects_manifest_without_sha256() -> None:
    manifest = make_manifest("0.2.0")
    manifest["sha256"] = None
    session = FakeSession(
        [FakeResponse(manifest, url=UPDATE_MANIFEST_URL)]
    )

    with pytest.raises(UpdateError, match="arquivo de atualização.*inválido"):
        UpdateManager(session).check_for_update("0.1.0-beta")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", 1.0),
        ("version", "../outside"),
        ("tag", "v0.3.0"),
        ("size", True),
        ("sha256", "short"),
    ],
)
def test_check_for_update_rejects_invalid_manifest_fields(field: str, value: object) -> None:
    manifest = make_manifest("0.2.0")
    manifest[field] = value
    session = FakeSession([FakeResponse(manifest, url=UPDATE_MANIFEST_URL)])

    with pytest.raises(UpdateError, match="arquivo de atualização.*inválido"):
        UpdateManager(session).check_for_update("0.1.0-beta")


def test_check_for_update_rejects_asset_urls_outside_the_official_release() -> None:
    manifest = make_manifest("0.2.0")
    manifest["installer_url"] = (
        "https://github.com/LithLG/Yomirai/releases/download/v0.2.0/"
        "../Yomirai-Setup-windows-x64.exe"
    )
    session = FakeSession([FakeResponse(manifest, url=UPDATE_MANIFEST_URL)])

    with pytest.raises(UpdateError, match="arquivo de atualização.*inválido"):
        UpdateManager(session).check_for_update("0.1.0-beta")


def test_check_for_update_rejects_nonstandard_asset_port() -> None:
    manifest = make_manifest("0.2.0")
    manifest["installer_url"] = (
        "https://github.com:444/LithLG/Yomirai/releases/download/v0.2.0/"
        f"{INSTALLER_ASSET_NAME}"
    )
    session = FakeSession([FakeResponse(manifest, url=UPDATE_MANIFEST_URL)])

    with pytest.raises(UpdateError, match="arquivo de atualização.*inválido"):
        UpdateManager(session).check_for_update("0.1.0-beta")


def test_download_installer_checks_size_digest_and_reports_progress(tmp_path: Path) -> None:
    content = b"verified-yomirai-installer"
    update = UpdateManager(
        FakeSession(
            [
                FakeResponse(
                    content=content,
                    url="https://release-assets.githubusercontent.com/yomirai.exe",
                    headers={"Content-Length": str(len(content))},
                )
            ]
        )
    )
    info = UpdateManager(
        FakeSession([FakeResponse(make_manifest("0.2.0", digest=hashlib.sha256(content).hexdigest(), size=len(content)), url=UPDATE_MANIFEST_URL)])
    ).check_for_update("0.1.0-beta")
    assert info is not None
    progress = []

    destination = update.download_installer(
        info,
        progress_callback=lambda downloaded, total: progress.append((downloaded, total)),
        destination_root=tmp_path,
    )

    assert destination.read_bytes() == content
    assert progress == [(len(content), len(content))]
    assert not destination.with_suffix(destination.suffix + ".part").exists()


def test_download_installer_discards_bad_digest(tmp_path: Path) -> None:
    content = b"tampered"
    info = UpdateManager(
        FakeSession(
            [FakeResponse(make_manifest("0.2.0", digest="0" * 64, size=len(content)), url=UPDATE_MANIFEST_URL)]
        )
    ).check_for_update("0.1.0-beta")
    assert info is not None
    manager = UpdateManager(
        FakeSession(
            [
                FakeResponse(
                    content=content,
                    url="https://release-assets.githubusercontent.com/yomirai.exe",
                    headers={"Content-Length": str(len(content))},
                )
            ]
        )
    )

    with pytest.raises(UpdateError, match="SHA-256"):
        manager.download_installer(info, destination_root=tmp_path)

    assert not (tmp_path / info.tag / INSTALLER_ASSET_NAME).exists()
    assert not (tmp_path / info.tag / f"{INSTALLER_ASSET_NAME}.part").exists()


def test_download_installer_rejects_untrusted_redirect_and_cleans_partial_file(
    tmp_path: Path,
) -> None:
    content = b"installer"
    info = UpdateManager(
        FakeSession(
            [FakeResponse(make_manifest("0.2.0", digest=hashlib.sha256(content).hexdigest(), size=len(content)), url=UPDATE_MANIFEST_URL)]
        )
    ).check_for_update("0.1.0-beta")
    assert info is not None
    manager = UpdateManager(
        FakeSession(
            [
                FakeResponse(
                    content=content,
                    url="https://example.invalid/yomirai.exe",
                    headers={"Content-Length": str(len(content))},
                )
            ]
        )
    )

    with pytest.raises(UpdateError, match="endereço não confiável"):
        manager.download_installer(info, destination_root=tmp_path)

    assert not (tmp_path / info.tag / f"{INSTALLER_ASSET_NAME}.part").exists()


def test_download_installer_cancels_and_removes_partial_file(tmp_path: Path) -> None:
    content = b"installer"
    info = UpdateManager(
        FakeSession(
            [
                FakeResponse(
                    make_manifest(
                        "0.2.0",
                        digest=hashlib.sha256(content).hexdigest(),
                        size=len(content),
                    ),
                    url=UPDATE_MANIFEST_URL,
                )
            ]
        )
    ).check_for_update("0.1.0-beta")
    assert info is not None
    cancel_event = threading.Event()
    cancel_event.set()
    manager = UpdateManager(FakeSession([]))

    from core.update_manager import UpdateCancelled

    with pytest.raises(UpdateCancelled):
        manager.download_installer(
            info,
            cancel_event=cancel_event,
            destination_root=tmp_path,
        )

    assert not (tmp_path / info.tag / f"{INSTALLER_ASSET_NAME}.part").exists()
    assert list(tmp_path.iterdir()) == []


def test_download_rejects_forged_tag_before_creating_a_path(tmp_path: Path) -> None:
    content = b"installer"
    info = UpdateInfo(
        version="0.2.0",
        tag="../outside",
        asset_url=(
            "https://github.com/LithLG/Yomirai/releases/download/v0.2.0/"
            f"{INSTALLER_ASSET_NAME}"
        ),
        asset_size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        release_url="https://github.com/LithLG/Yomirai/releases/tag/v0.2.0",
    )
    manager = UpdateManager(FakeSession([]))

    with pytest.raises(UpdateError, match="dados da atualização não são válidos"):
        manager.download_installer(info, destination_root=tmp_path)

    assert list(tmp_path.iterdir()) == []
