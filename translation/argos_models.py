from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Callable, Iterable

import requests

from translation.argos_provider import ARGOS_SOURCE_CODES, ARGOS_TARGET_CODE, argos_import_error


MAX_MODEL_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_MODEL_INDEX_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True)
class ModelRoute:
    languages: tuple[str, ...]
    packages_to_install: tuple[object, ...]


def resolve_model_route(
    source_code: str,
    target_code: str,
    available_packages: Iterable[object],
    installed_packages: Iterable[object],
) -> ModelRoute | None:
    """Find a shortest directed package route, preferring already installed edges."""
    installed_edges: set[tuple[str, str]] = set()
    for model in installed_packages:
        source = getattr(model, "from_code", None)
        target = getattr(model, "to_code", None)
        if source and target:
            installed_edges.add((source, target))

    available_by_edge: dict[tuple[str, str], object] = {}
    for model in available_packages:
        source = getattr(model, "from_code", None)
        target = getattr(model, "to_code", None)
        if source and target and (source, target) not in installed_edges:
            available_by_edge.setdefault((source, target), model)

    neighbors: dict[str, list[str]] = {}
    for source, target in installed_edges:
        neighbors.setdefault(source, []).append(target)
    for source, target in available_by_edge:
        neighbors.setdefault(source, []).append(target)
    for source in neighbors:
        neighbors[source] = sorted(
            set(neighbors[source]),
            key=lambda target: (0 if (source, target) in installed_edges else 1, target),
        )

    queue = deque([source_code])
    previous: dict[str, str | None] = {source_code: None}
    while queue:
        current = queue.popleft()
        if current == target_code:
            break
        for neighbor in neighbors.get(current, []):
            if neighbor not in previous:
                previous[neighbor] = current
                queue.append(neighbor)
    if target_code not in previous:
        return None

    languages: list[str] = []
    current: str | None = target_code
    while current is not None:
        languages.append(current)
        current = previous[current]
    languages.reverse()
    missing = tuple(
        available_by_edge[(source, target)]
        for source, target in zip(languages, languages[1:])
        if (source, target) not in installed_edges
    )
    return ModelRoute(tuple(languages), missing)


class ArgosModelManager:
    """Discovers and installs only the Argos model packages required by Yomirai."""

    def __init__(
        self,
        package_api: object | None = None,
        settings_api: object | None = None,
    ) -> None:
        self._package_api = package_api
        self._settings_api = settings_api

    @property
    def package_api(self):
        if self._package_api is None:
            try:
                from argostranslate import package as package_api
                from argostranslate import translate as _translate  # noqa: F401
                from argostranslate import settings as settings_api
            except Exception as exc:
                raise argos_import_error(exc) from exc
            self._package_api = package_api
            self._settings_api = settings_api
        return self._package_api

    def _refresh_index(self, api: object) -> None:
        if self._settings_api is None:
            # Use the package API when the settings module is unavailable.
            api.update_package_index()
            return
        index_url = getattr(self._settings_api, "remote_package_index", "")
        index_path_value = getattr(self._settings_api, "local_package_index", None)
        if not index_url or not index_path_value:
            raise RuntimeError("A configuração do catálogo Argos está incompleta.")
        index_path = Path(index_path_value)
        temporary_path = index_path.with_suffix(index_path.suffix + ".tmp")
        try:
            with requests.get(index_url, stream=True, timeout=(5, 20)) as response:
                response.raise_for_status()
                content_length = response.headers.get("Content-Length")
                if content_length:
                    try:
                        declared_size = int(content_length)
                    except ValueError as exc:
                        raise ValueError("o catálogo informou um tamanho inválido") from exc
                    if declared_size < 0 or declared_size > MAX_MODEL_INDEX_BYTES:
                        raise ValueError("o catálogo excede o limite de 10 MiB")
                chunks: list[bytes] = []
                downloaded_bytes = 0
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    downloaded_bytes += len(chunk)
                    if downloaded_bytes > MAX_MODEL_INDEX_BYTES:
                        raise ValueError("o catálogo excede o limite de 10 MiB")
                    chunks.append(chunk)
                if (
                    content_length
                    and response.headers.get("Content-Encoding", "identity").lower() == "identity"
                    and downloaded_bytes != int(content_length)
                ):
                    raise ValueError("o download do catálogo foi interrompido antes de terminar")
                index_data = json.loads(b"".join(chunks))
            if not isinstance(index_data, list):
                raise ValueError("O catálogo retornou um formato inesperado.")
            index_path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path.write_text(
                json.dumps(index_data, ensure_ascii=False), encoding="utf-8"
            )
            temporary_path.replace(index_path)
        except (OSError, requests.RequestException, ValueError) as exc:
            raise RuntimeError(
                "Não foi possível acessar o catálogo Argos. Verifique a conexão com a internet "
                f"e tente novamente. Detalhe: {exc}"
            ) from exc
        finally:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _download_and_install(self, model: object, api: object) -> None:
        settings = self._settings_api
        if settings is None:
            model.install()
            return
        download_dir = Path(getattr(settings, "downloads_dir"))
        download_dir.mkdir(parents=True, exist_ok=True)
        links = [
            link for link in getattr(model, "links", [])
            if isinstance(link, str) and link.startswith("https://")
        ]
        code = str(getattr(model, "code", "translate-model"))
        safe_code = re.sub(r"[^A-Za-z0-9_-]", "_", code)
        identity = json.dumps(
            [code, getattr(model, "package_version", ""), links], ensure_ascii=True
        ).encode("utf-8")
        digest = hashlib.sha256(identity).hexdigest()[:16]
        archive_path = download_dir / f"yomirai-{safe_code}-{digest}.argosmodel"
        partial_path = archive_path.with_suffix(archive_path.suffix + ".part")
        failures: list[str] = []

        for link in links:
            try:
                with requests.get(link, stream=True, timeout=(5, 60)) as response:
                    response.raise_for_status()
                    content_length = response.headers.get("Content-Length")
                    if content_length:
                        try:
                            content_length_value = int(content_length)
                        except ValueError as exc:
                            raise ValueError("o servidor informou um tamanho de modelo inválido") from exc
                        if content_length_value < 0:
                            raise ValueError("o servidor informou um tamanho de modelo inválido")
                        if content_length_value > MAX_MODEL_ARCHIVE_BYTES:
                            raise ValueError("o modelo excede o limite de 512 MiB")
                    expected_sha256 = getattr(model, "sha256", "")
                    if expected_sha256 and (
                        not isinstance(expected_sha256, str)
                        or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256)
                    ):
                        raise ValueError("o catálogo Argos forneceu um SHA-256 inválido")
                    downloaded_bytes = 0
                    digest = hashlib.sha256()
                    with partial_path.open("wb") as output:
                        for chunk in response.iter_content(chunk_size=1024 * 256):
                            if chunk:
                                downloaded_bytes += len(chunk)
                                if downloaded_bytes > MAX_MODEL_ARCHIVE_BYTES:
                                    raise ValueError("o modelo excede o limite de 512 MiB")
                                digest.update(chunk)
                                output.write(chunk)
                    if (
                        content_length
                        and response.headers.get("Content-Encoding", "identity").lower() == "identity"
                        and downloaded_bytes != int(content_length)
                    ):
                        raise ValueError("o download do modelo foi interrompido antes de terminar")
                    if expected_sha256 and digest.hexdigest().lower() != expected_sha256.lower():
                        raise ValueError("o SHA-256 do modelo não corresponde ao catálogo Argos")
                partial_path.replace(archive_path)
                api.install_from_path(archive_path)
                return
            except Exception as exc:
                failures.append(str(exc))
            finally:
                for temporary_file in (partial_path, archive_path):
                    try:
                        temporary_file.unlink(missing_ok=True)
                    except OSError:
                        pass

        detail = failures[-1] if failures else "o catálogo não contém um link HTTP(S) utilizável"
        raise RuntimeError(f"Falha ao baixar ou instalar o modelo Argos. Detalhe: {detail}")

    @staticmethod
    def source_code(source_language: str) -> str:
        try:
            return ARGOS_SOURCE_CODES[source_language]
        except KeyError as exc:
            raise ValueError("Idioma de origem não suportado pelo Argos neste app.") from exc

    def installed_route(self, source_language: str) -> ModelRoute | None:
        installed = self.package_api.get_installed_packages()
        return resolve_model_route(
            self.source_code(source_language), ARGOS_TARGET_CODE, (), installed
        )

    def is_ready(self, source_language: str) -> bool:
        return self.installed_route(source_language) is not None

    def install_for_language(
        self,
        source_language: str,
        progress: Callable[[str], None] | None = None,
    ) -> ModelRoute:
        api = self.package_api
        installed = api.get_installed_packages()
        installed_route = resolve_model_route(
            self.source_code(source_language), ARGOS_TARGET_CODE, (), installed
        )
        if installed_route is not None:
            return installed_route

        self._refresh_index(api)
        available = api.get_available_packages()
        route = resolve_model_route(
            self.source_code(source_language), ARGOS_TARGET_CODE, available, installed
        )
        if route is None:
            raise RuntimeError(
                "O catálogo do Argos não contém uma rota até português brasileiro "
                "para o idioma selecionado."
            )

        for model in route.packages_to_install:
            if progress is not None:
                progress("Baixando modelos de tradução Argos…")
            try:
                self._download_and_install(model, api)
            except Exception as exc:
                raise RuntimeError(
                    "Não foi possível baixar ou instalar um modelo Argos necessário. "
                    f"Verifique a conexão e o espaço disponível. Detalhe: {exc}"
                ) from exc
            if progress is not None:
                progress("Modelo Argos instalado.")

        try:
            from argostranslate import translate

            translate.get_installed_languages.cache_clear()
        except (ImportError, AttributeError):
            pass
        return route
