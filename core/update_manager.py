from __future__ import annotations

import hashlib
import os
import re
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import requests
from PySide6.QtCore import QObject, QRunnable, Signal


OWNER = "LithLG"
REPOSITORY = "Yomirai"
UPDATE_MANIFEST_URL = (
    f"https://raw.githubusercontent.com/{OWNER}/{REPOSITORY}/main/updates/latest.json"
)
RELEASES_PAGE_URL = f"https://github.com/{OWNER}/{REPOSITORY}/releases"
INSTALLER_ASSET_NAME = "Yomirai-Setup-windows-x64.exe"
MAX_INSTALLER_BYTES = 1024 * 1024 * 1024
DOWNLOAD_CHUNK_SIZE = 256 * 1024
UPDATE_MANIFEST_SCHEMA_VERSION = 1
_SEMVER = re.compile(
    r"^[vV]?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$",
    re.ASCII,
)
_MANIFEST_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
_ALLOWED_ASSET_REDIRECT_HOSTS = {
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}


class UpdateError(RuntimeError):
    """Safe, user-facing update failure."""


class UpdateCancelled(UpdateError):
    """The user cancelled an update download."""


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    tag: str
    asset_url: str
    asset_size: int
    sha256: str
    release_url: str


@dataclass(frozen=True)
class UpdateCheckResult:
    """Describes the installed and latest published versions."""

    installed_version: str
    latest_version: str
    latest_release_url: str
    available_update: UpdateInfo | None

    @property
    def installed_is_newer(self) -> bool:
        installed = version_key(self.installed_version)
        latest = version_key(self.latest_version)
        return installed is not None and latest is not None and installed > latest


def version_key(version: str) -> tuple[object, ...] | None:
    match = _SEMVER.fullmatch(version.strip())
    if match is None:
        return None
    major, minor, patch = (int(match.group(index)) for index in range(1, 4))
    prerelease = match.group(4)
    if prerelease is not None and any(
        part.isdigit() and len(part) > 1 and part.startswith("0")
        for part in prerelease.split(".")
    ):
        return None
    if prerelease is None:
        prerelease_key: tuple[object, ...] = ((2, ""),)
    else:
        prerelease_key = tuple(
            (0, int(part)) if part.isdigit() else (1, part)
            for part in prerelease.split(".")
        )
    return major, minor, patch, prerelease is None, prerelease_key


def _valid_release_url(value: object, tag: str) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlparse(value)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or hostname != "github.com"
        or port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path != f"/{OWNER}/{REPOSITORY}/releases/tag/{tag}"
    ):
        return None
    return value


def _valid_asset_url(value: object, tag: str) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlparse(value)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or hostname != "github.com"
        or port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path
        != f"/{OWNER}/{REPOSITORY}/releases/download/{tag}/{INSTALLER_ASSET_NAME}"
    ):
        return None
    return value


def _valid_manifest_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlparse(value)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or hostname != "raw.githubusercontent.com"
        or port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path != f"/{OWNER}/{REPOSITORY}/main/updates/latest.json"
    ):
        return None
    return value


def _manifest_to_update(manifest: object) -> UpdateInfo:
    if not isinstance(manifest, dict):
        raise UpdateError("O arquivo de atualização do Yomirai está inválido.")
    schema_version = manifest.get("schema_version")
    version = manifest.get("version")
    tag = manifest.get("tag")
    if (
        type(schema_version) is not int
        or schema_version != UPDATE_MANIFEST_SCHEMA_VERSION
        or not isinstance(version, str)
        or version_key(version) is None
        or not isinstance(tag, str)
        or tag not in {version, f"v{version}", f"V{version}"}
    ):
        raise UpdateError("O arquivo de atualização do Yomirai está inválido.")

    asset_url = _valid_asset_url(manifest.get("installer_url"), tag)
    digest = manifest.get("sha256")
    digest_match = _MANIFEST_SHA256.fullmatch(digest) if isinstance(digest, str) else None
    size = manifest.get("size")
    if (
        asset_url is None
        or digest_match is None
        or isinstance(size, bool)
        or not isinstance(size, int)
        or size <= 0
        or size > MAX_INSTALLER_BYTES
    ):
        raise UpdateError("O arquivo de atualização do Yomirai está inválido.")

    return UpdateInfo(
        version=version,
        tag=tag,
        asset_url=asset_url,
        asset_size=size,
        sha256=digest_match.group(0).lower(),
        release_url=f"https://github.com/{OWNER}/{REPOSITORY}/releases/tag/{tag}",
    )


def _asset_redirect_is_safe(response: requests.Response) -> bool:
    try:
        final_url = urlparse(response.url)
        hostname = final_url.hostname
        port = final_url.port
    except ValueError:
        return False
    return (
        final_url.scheme == "https"
        and hostname in _ALLOWED_ASSET_REDIRECT_HOSTS
        and port in (None, 443)
        and final_url.username is None
        and final_url.password is None
    )


def _validated_update_values(update: UpdateInfo) -> tuple[str, int, str]:
    """Validate public dataclass input before it influences the download or path."""
    if not isinstance(update, UpdateInfo):
        raise UpdateError("Os dados da atualização não são válidos.")
    version = update.version
    tag = update.tag
    if (
        not isinstance(version, str)
        or not isinstance(tag, str)
        or version_key(version) is None
        or tag not in {version, f"v{version}", f"V{version}"}
    ):
        raise UpdateError("Os dados da atualização não são válidos.")

    release_url = _valid_release_url(update.release_url, tag)
    asset_url = _valid_asset_url(update.asset_url, tag)
    digest_match = (
        re.fullmatch(r"[0-9a-fA-F]{64}", update.sha256)
        if isinstance(update.sha256, str)
        else None
    )
    if (
        release_url is None
        or asset_url is None
        or digest_match is None
        or isinstance(update.asset_size, bool)
        or not isinstance(update.asset_size, int)
        or update.asset_size <= 0
        or update.asset_size > MAX_INSTALLER_BYTES
    ):
        raise UpdateError("Os dados da atualização não são válidos.")
    return tag, update.asset_size, digest_match.group(0).lower()


class UpdateManager:
    """Check the public update manifest and download the official installer."""

    def __init__(self, session=None) -> None:
        self._session = session or requests.Session()

    def check_for_update(self, current_version: str) -> UpdateInfo | None:
        """Compatibility helper returning only an installable update, if any."""
        return self.check_for_update_details(current_version).available_update

    def check_for_update_details(self, current_version: str) -> UpdateCheckResult:
        """Fetch the latest published version and compare it with this installation."""
        current_key = version_key(current_version)
        if current_key is None:
            raise UpdateError("A versão instalada não está em um formato reconhecido.")
        try:
            with self._session.get(
                UPDATE_MANIFEST_URL,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "Yomirai-Updater",
                },
                timeout=(5, 15),
            ) as response:
                if _valid_manifest_url(response.url) != UPDATE_MANIFEST_URL:
                    raise UpdateError("A consulta foi redirecionada para um endereço não confiável.")
                response.raise_for_status()
                manifest = response.json()
        except UpdateError:
            raise
        except requests.HTTPError as exc:
            response = exc.response
            if response is not None and response.status_code == 404:
                raise UpdateError(
                    "O arquivo de atualizações ainda não foi publicado. Baixe a versão disponível na página oficial: "
                    f"{RELEASES_PAGE_URL}"
                ) from exc
            raise UpdateError(
                "Não foi possível acessar o arquivo de atualizações do Yomirai. "
                f"Tente novamente ou baixe pela página oficial: {RELEASES_PAGE_URL}"
            ) from exc
        except requests.Timeout as exc:
            raise UpdateError(
                "A consulta ao GitHub expirou. Verifique a conexão e tente novamente."
            ) from exc
        except requests.ConnectionError as exc:
            raise UpdateError(
                "Não foi possível conectar ao GitHub. Verifique a internet, VPN, proxy ou firewall."
            ) from exc
        except (requests.RequestException, ValueError, TypeError) as exc:
            raise UpdateError(
                "Não foi possível consultar as atualizações no GitHub. Confira a conexão e tente novamente."
            ) from exc
        update = _manifest_to_update(manifest)
        latest_key = version_key(update.version)
        return UpdateCheckResult(
            installed_version=current_version,
            latest_version=update.version,
            latest_release_url=update.release_url,
            available_update=update if latest_key > current_key else None,
        )

    def download_installer(
        self,
        update: UpdateInfo,
        *,
        progress_callback=None,
        cancel_event: threading.Event | None = None,
        destination_root: Path | None = None,
    ) -> Path:
        tag, expected_size, expected_digest = _validated_update_values(update)
        if cancel_event is not None and cancel_event.is_set():
            raise UpdateCancelled("Download cancelado.")
        root = destination_root or (
            Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
            / "Yomirai"
            / "updates"
        )
        try:
            self._remove_stale_downloads(root)
            destination_dir = root / tag
            destination_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise UpdateError(
                "Não foi possível preparar o download. Confira as permissões e o espaço livre."
            ) from exc
        destination = destination_dir / INSTALLER_ASSET_NAME
        partial = destination.with_suffix(destination.suffix + ".part")
        actual_size = 0
        digest = hashlib.sha256()
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise UpdateCancelled("Download cancelado.")
            with self._session.get(
                update.asset_url,
                stream=True,
                timeout=(10, 30),
            ) as response:
                response.raise_for_status()
                if not _asset_redirect_is_safe(response):
                    raise UpdateError("O download foi redirecionado para um endereço não confiável.")
                declared_size = response.headers.get("Content-Length")
                if declared_size is not None:
                    try:
                        if int(declared_size) != expected_size:
                            raise UpdateError("O tamanho do instalador não corresponde à release do GitHub.")
                    except ValueError as exc:
                        raise UpdateError("O GitHub informou um tamanho inválido para o instalador.") from exc

                with partial.open("wb") as output:
                    for chunk in response.iter_content(DOWNLOAD_CHUNK_SIZE):
                        if cancel_event is not None and cancel_event.is_set():
                            raise UpdateCancelled("Download cancelado.")
                        if not chunk:
                            continue
                        actual_size += len(chunk)
                        if actual_size > expected_size or actual_size > MAX_INSTALLER_BYTES:
                            raise UpdateError("O download excedeu o tamanho esperado; o arquivo foi descartado.")
                        digest.update(chunk)
                        output.write(chunk)
                        if progress_callback is not None:
                            progress_callback(actual_size, expected_size)
            if actual_size != expected_size:
                raise UpdateError("O download do instalador foi interrompido; tente novamente.")
            if digest.hexdigest() != expected_digest:
                raise UpdateError("O SHA-256 do instalador não corresponde ao informado pelo GitHub.")
            os.replace(partial, destination)
            return destination
        except UpdateCancelled:
            self._remove_partial(partial)
            raise
        except UpdateError:
            self._remove_partial(partial)
            raise
        except Exception as exc:
            self._remove_partial(partial)
            raise UpdateError(
                "Não foi possível concluir o download do GitHub. Confira a conexão, as permissões e o espaço livre."
            ) from exc

    @staticmethod
    def _remove_partial(partial: Path) -> None:
        try:
            partial.unlink(missing_ok=True)
        except OSError:
            return
        try:
            partial.parent.rmdir()
        except OSError:
            pass

    @staticmethod
    def _remove_stale_downloads(root: Path) -> None:
        if not root.is_dir():
            return
        try:
            resolved_root = root.resolve(strict=True)
            expiration = time.time() - (7 * 24 * 60 * 60)
            for child in root.iterdir():
                try:
                    resolved_child = child.resolve(strict=True)
                    if (
                        resolved_child.parent == resolved_root
                        and child.is_dir()
                        and child.stat().st_mtime < expiration
                    ):
                        shutil.rmtree(resolved_child)
                except (OSError, RuntimeError):
                    continue
        except (OSError, RuntimeError):
            return


class UpdateWorkerSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    progress = Signal(int, int)


class UpdateWorker(QRunnable):
    """Run update checks/downloads away from the Qt interface thread."""

    def __init__(self, operation) -> None:
        super().__init__()
        self.operation = operation
        self.signals = UpdateWorkerSignals()
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        try:
            result = self.operation(self.signals.progress.emit, self.cancel_event)
        except UpdateCancelled:
            self.signals.cancelled.emit()
        except Exception as exc:
            self.signals.failed.emit(str(exc))
        else:
            self.signals.finished.emit(result)
