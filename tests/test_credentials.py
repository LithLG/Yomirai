from __future__ import annotations

import ctypes

import pytest

from core import credentials


class FakeFunction:
    def __init__(self, callback) -> None:
        self.callback = callback
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        return self.callback(*args)


class FakeWinCred:
    def __init__(self) -> None:
        self.values: dict[str, bytes] = {}
        self.buffers: list[ctypes.Array] = []
        self.items: list[ctypes.POINTER(credentials._Credential)] = []
        self.CredWriteW = FakeFunction(self.write)
        self.CredReadW = FakeFunction(self.read)
        self.CredFree = FakeFunction(lambda _credential: None)

    def write(self, credential_ptr, _flags) -> bool:
        credential = ctypes.cast(
            credential_ptr, ctypes.POINTER(credentials._Credential)
        ).contents
        self.values[credential.TargetName] = ctypes.string_at(
            credential.CredentialBlob, credential.CredentialBlobSize
        )
        return True

    def read(self, target_name, _credential_type, _flags, out_ptr) -> bool:
        raw = self.values.get(target_name)
        if raw is None:
            ctypes.set_last_error(credentials._ERROR_NOT_FOUND)
            return False

        buffer = ctypes.create_string_buffer(raw)
        self.buffers.append(buffer)
        item = credentials._Credential(
            Type=credentials._CRED_TYPE_GENERIC,
            TargetName=target_name,
            CredentialBlobSize=len(raw),
            CredentialBlob=ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)),
        )
        pointer = ctypes.pointer(item)
        self.items.append(pointer)
        out = ctypes.cast(
            out_ptr, ctypes.POINTER(ctypes.POINTER(credentials._Credential))
        )
        out[0] = pointer
        return True


def test_windows_credential_store_round_trips_key(monkeypatch: pytest.MonkeyPatch) -> None:
    api = FakeWinCred()
    monkeypatch.setattr(credentials.os, "name", "nt")
    monkeypatch.setattr(credentials.ctypes, "WinDLL", lambda *_args, **_kwargs: api, raising=False)

    credentials.save_deepl_key("  secret-test-value  ")

    assert credentials.load_deepl_key() == "secret-test-value"
    assert api.values["Yomirai:DeepL"] == b"secret-test-value"


def test_windows_credential_store_keeps_azure_key_separate(monkeypatch: pytest.MonkeyPatch) -> None:
    api = FakeWinCred()
    monkeypatch.setattr(credentials.os, "name", "nt")
    monkeypatch.setattr(credentials.ctypes, "WinDLL", lambda *_args, **_kwargs: api, raising=False)

    credentials.save_azure_translator_key(" azure-secret ")

    assert credentials.load_azure_translator_key() == "azure-secret"
    assert api.values["Yomirai:AzureTranslator"] == b"azure-secret"
    assert "Yomirai:DeepL" not in api.values


def test_windows_credential_store_rejects_empty_key() -> None:
    with pytest.raises(ValueError, match="não pode estar vazia"):
        credentials.save_deepl_key("  ")


def test_legacy_env_key_is_removed_after_migration(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        'DEEPL_AUTH_KEY=test-placeholder-not-a-real-key\nDEEPL_API_BASE=https://api-free.deepl.com\n',
        encoding="utf-8",
    )

    assert credentials.clear_legacy_deepl_key(env_file)

    contents = env_file.read_text(encoding="utf-8")
    assert "DEEPL_AUTH_KEY" not in contents
    assert "old-plaintext-secret" not in contents
    assert "DEEPL_API_BASE=https://api-free.deepl.com" in contents


def test_legacy_env_without_key_is_left_unchanged(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("DEEPL_API_BASE=https://api-free.deepl.com\n", encoding="utf-8")

    assert not credentials.clear_legacy_deepl_key(env_file)
    assert "DEEPL_API_BASE" in env_file.read_text(encoding="utf-8")
