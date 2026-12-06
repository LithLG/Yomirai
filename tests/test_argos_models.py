from __future__ import annotations

import sys
import types
import json
from types import SimpleNamespace

import pytest

from translation import argos_models as argos_models_module
from translation.argos_models import ArgosModelManager, resolve_model_route
from translation.argos_provider import ArgosTranslator, argos_import_error
from translation.base import TranslationError
from core import argos_setup_task as setup_task_module


def model(source: str, target: str, *, install=None) -> SimpleNamespace:
    return SimpleNamespace(
        from_code=source,
        to_code=target,
        from_name=source,
        to_name=target,
        install=install or (lambda: None),
    )


def test_japanese_model_route_uses_english_pivot() -> None:
    ja_en = model("ja", "en")
    en_pb = model("en", "pb")

    route = resolve_model_route("ja", "pb", [ja_en, en_pb], [])

    assert route is not None
    assert route.languages == ("ja", "en", "pb")
    assert route.packages_to_install == (ja_en, en_pb)


def test_english_route_installs_only_direct_brazilian_portuguese_model() -> None:
    en_pb = model("en", "pb")

    route = resolve_model_route("en", "pb", [en_pb, model("ja", "en")], [])

    assert route is not None
    assert route.languages == ("en", "pb")
    assert route.packages_to_install == (en_pb,)


def test_installed_edge_is_reused_when_computing_missing_packages() -> None:
    ja_en = model("ja", "en")
    en_pb = model("en", "pb")

    route = resolve_model_route("ja", "pb", [ja_en, en_pb], [ja_en])

    assert route is not None
    assert route.languages == ("ja", "en", "pb")
    assert route.packages_to_install == (en_pb,)


def test_route_is_missing_when_catalog_has_no_path() -> None:
    assert resolve_model_route("ja", "pb", [model("en", "pb")], []) is None


def test_manager_downloads_and_installs_only_missing_route_packages() -> None:
    installed = []
    progress = []

    class InstallableModel:
        def __init__(self, source: str, target: str) -> None:
            self.from_code = source
            self.to_code = target
            self.from_name = source
            self.to_name = target

        def install(self) -> None:
            installed.append(model(self.from_code, self.to_code))

    ja_en = InstallableModel("ja", "en")
    en_pb = InstallableModel("en", "pb")

    class PackageApi:
        def update_package_index(self) -> None:
            pass

        def get_available_packages(self):
            return [ja_en, en_pb]

        def get_installed_packages(self):
            return list(installed)

    route = ArgosModelManager(PackageApi()).install_for_language("JA", progress.append)

    assert route.languages == ("ja", "en", "pb")
    assert [(item.from_code, item.to_code) for item in installed] == [("ja", "en"), ("en", "pb")]
    assert progress == [
        "Baixando modelos de tradução Argos…",
        "Modelo Argos instalado.",
        "Baixando modelos de tradução Argos…",
        "Modelo Argos instalado.",
    ]


def test_manager_reports_missing_route_instead_of_installing_everything() -> None:
    class PackageApi:
        def update_package_index(self) -> None:
            pass

        def get_available_packages(self):
            return [model("fr", "en")]

        def get_installed_packages(self):
            return []

    with pytest.raises(RuntimeError, match="não contém uma rota"):
        ArgosModelManager(PackageApi()).install_for_language("JA")


def test_installed_route_can_be_verified_without_internet() -> None:
    ja_en = model("ja", "en")
    en_pb = model("en", "pb")

    class PackageApi:
        def update_package_index(self) -> None:
            raise AssertionError("an installed route should not require the network")

        def get_installed_packages(self):
            return [ja_en, en_pb]

    route = ArgosModelManager(PackageApi()).install_for_language("JA")

    assert route.languages == ("ja", "en", "pb")
    assert route.packages_to_install == ()


def test_production_downloader_uses_timeouts_and_cleans_archives(tmp_path, monkeypatch) -> None:
    installed_archives = []
    requests_seen = []

    class InstallableModel:
        def __init__(self, source: str, target: str) -> None:
            self.from_code = source
            self.to_code = target
            self.from_name = source
            self.to_name = target
            self.code = f"translate-{source}_{target}"
            self.package_version = "1.0"
            self.links = [f"https://models.example/{source}-{target}.argosmodel"]

    ja_en = InstallableModel("ja", "en")
    en_pb = InstallableModel("en", "pb")

    class FakeResponse:
        def __init__(self, url: str) -> None:
            self.url = url
            self.body = (
                json.dumps([{"from": "test catalog"}]).encode("utf-8")
                if url.endswith("index.json")
                else b"fake model archive"
            )
            self.headers = {"Content-Length": str(len(self.body))}

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

        def raise_for_status(self) -> None:
            pass

        def iter_content(self, chunk_size: int):
            assert chunk_size in (64 * 1024, 1024 * 256)
            return iter([self.body])

    def fake_get(url: str, **kwargs):
        requests_seen.append((url, kwargs))
        return FakeResponse(url)

    monkeypatch.setattr(argos_models_module.requests, "get", fake_get)

    class PackageApi:
        def get_installed_packages(self):
            return []

        def get_available_packages(self):
            return [ja_en, en_pb]

        def install_from_path(self, path) -> None:
            assert path.exists()
            installed_archives.append(path.read_bytes())

    settings = SimpleNamespace(
        remote_package_index="https://catalog.example/index.json",
        local_package_index=tmp_path / "index.json",
        downloads_dir=tmp_path / "downloads",
    )
    manager = ArgosModelManager(PackageApi(), settings)

    route = manager.install_for_language("JA")

    assert route.languages == ("ja", "en", "pb")
    assert requests_seen[0][1]["timeout"] == (5, 20)
    assert [request[1]["timeout"] for request in requests_seen[1:]] == [(5, 60), (5, 60)]
    assert json.loads((tmp_path / "index.json").read_text(encoding="utf-8")) == [
        {"from": "test catalog"}
    ]
    assert installed_archives == [b"fake model archive", b"fake model archive"]
    assert list((tmp_path / "downloads").iterdir()) == []


def test_model_downloader_rejects_oversized_stream_and_cleans_partial_file(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(argos_models_module, "MAX_MODEL_ARCHIVE_BYTES", 4)
    installed = []

    class FakeResponse:
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

        def raise_for_status(self) -> None:
            pass

        def iter_content(self, chunk_size: int):
            assert chunk_size == 1024 * 256
            return iter([b"too large"])

    monkeypatch.setattr(argos_models_module.requests, "get", lambda *_args, **_kwargs: FakeResponse())
    settings = SimpleNamespace(downloads_dir=tmp_path / "downloads")

    class PackageApi:
        def install_from_path(self, path) -> None:
            installed.append(path)

    package = SimpleNamespace(
        code="translate-ja_en",
        package_version="1.0",
        links=["https://models.example/ja-en.argosmodel"],
    )

    with pytest.raises(RuntimeError, match="excede o limite"):
        ArgosModelManager(PackageApi(), settings)._download_and_install(package, PackageApi())

    assert installed == []
    assert list(settings.downloads_dir.iterdir()) == []


def test_model_downloader_checks_catalog_sha256_when_available(tmp_path, monkeypatch) -> None:
    body = b"model archive"
    expected = "0" * 64

    class FakeResponse:
        headers = {"Content-Length": str(len(body))}

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

        def raise_for_status(self) -> None:
            pass

        def iter_content(self, chunk_size: int):
            return iter([body])

    monkeypatch.setattr(argos_models_module.requests, "get", lambda *_args, **_kwargs: FakeResponse())
    settings = SimpleNamespace(downloads_dir=tmp_path / "downloads")
    package = SimpleNamespace(
        code="translate-ja_en",
        package_version="1.0",
        links=["https://models.example/ja-en.argosmodel"],
        sha256=expected,
    )

    with pytest.raises(RuntimeError, match="SHA-256.*não corresponde"):
        ArgosModelManager(object(), settings)._download_and_install(package, object())

    assert list(settings.downloads_dir.iterdir()) == []


def test_model_index_downloader_rejects_oversized_stream(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(argos_models_module, "MAX_MODEL_INDEX_BYTES", 4)

    class FakeResponse:
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

        def raise_for_status(self) -> None:
            pass

        def iter_content(self, chunk_size: int):
            assert chunk_size == 64 * 1024
            return iter([b"too large"])

    monkeypatch.setattr(argos_models_module.requests, "get", lambda *_args, **_kwargs: FakeResponse())
    settings = SimpleNamespace(
        remote_package_index="https://catalog.example/index.json",
        local_package_index=tmp_path / "index.json",
    )

    with pytest.raises(RuntimeError, match="catálogo excede o limite"):
        ArgosModelManager(object(), settings)._refresh_index(object())

    assert not settings.local_package_index.exists()


def test_argos_adapter_targets_brazilian_portuguese(monkeypatch) -> None:
    calls = []
    argos_package = types.ModuleType("argostranslate")
    argos_translate = types.ModuleType("argostranslate.translate")

    def fake_translate(text: str, source: str, target: str) -> str:
        calls.append((text, source, target))
        return "  Olá  "

    argos_translate.translate = fake_translate
    argos_package.translate = argos_translate
    monkeypatch.setitem(sys.modules, "argostranslate", argos_package)

    translated = ArgosTranslator("JA").translate("こんにちは", context="ignored")

    assert translated == "Olá"
    assert calls == [("こんにちは", "ja", "pb")]


def test_argos_adapter_wraps_runtime_failure_with_actionable_error(monkeypatch) -> None:
    argos_package = types.ModuleType("argostranslate")
    argos_translate = types.ModuleType("argostranslate.translate")
    argos_translate.translate = lambda *_args: (_ for _ in ()).throw(RuntimeError("missing pair"))
    argos_package.translate = argos_translate
    monkeypatch.setitem(sys.modules, "argostranslate", argos_package)

    with pytest.raises(TranslationError, match="modelos necessários"):
        ArgosTranslator("EN").translate("There is no sound.")


def test_missing_argos_dependency_error_gives_install_command() -> None:
    error = argos_import_error(ModuleNotFoundError("missing", name="argostranslate"))

    assert "não está instalado" in str(error)
    assert "pip install -r requirements-ocr.txt" in str(error)


def test_setup_task_uses_simple_installed_models_message(monkeypatch) -> None:
    class FakeManager:
        def install_for_language(self, source_language, progress=None):
            assert source_language == "JA"
            return SimpleNamespace(packages_to_install=(model("ja", "en"),))

    monkeypatch.setattr(setup_task_module, "ArgosModelManager", FakeManager)
    task = setup_task_module.ArgosModelSetupTask("JA")
    finished = []
    task.signals.finished.connect(lambda *values: finished.append(values))

    task.run()

    assert finished == [(True, "Os modelos Argos já estão instalados.")]
