from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from pathlib import Path

from dotenv import dotenv_values, unset_key


_DEEPL_TARGET_NAME = "Yomirai:DeepL"
_AZURE_TARGET_NAME = "Yomirai:AzureTranslator"
# Preserve the old DeepL target name for existing callers.
_TARGET_NAME = _DEEPL_TARGET_NAME
_CRED_TYPE_GENERIC = 1
_CRED_PERSIST_LOCAL_MACHINE = 2
_ERROR_NOT_FOUND = 1168
_MAX_CREDENTIAL_BLOB_SIZE = 5 * 1024
_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


class _FileTime(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


class _Credential(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", _FileTime),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


def _wincred():
    if os.name != "nt":
        raise OSError("O armazenamento seguro de credenciais está disponível apenas no Windows.")
    return ctypes.WinDLL("Advapi32.dll", use_last_error=True)


def _load_key(target_name: str) -> str | None:
    api = _wincred()
    credential = ctypes.POINTER(_Credential)()
    read = api.CredReadW
    read.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                     ctypes.POINTER(ctypes.POINTER(_Credential))]
    read.restype = wintypes.BOOL
    if not read(target_name, _CRED_TYPE_GENERIC, 0, ctypes.byref(credential)):
        error = ctypes.get_last_error()
        if error == _ERROR_NOT_FOUND:
            return None
        raise ctypes.WinError(error)

    try:
        item = credential.contents
        raw = ctypes.string_at(item.CredentialBlob, item.CredentialBlobSize)
        return raw.decode("utf-8")
    finally:
        api.CredFree.argtypes = [ctypes.c_void_p]
        api.CredFree.restype = None
        api.CredFree(credential)


def _save_key(key: str, target_name: str, provider_name: str) -> None:
    if not key or not key.strip():
        raise ValueError(f"A chave {provider_name} não pode estar vazia.")
    raw = key.strip().encode("utf-8")
    if len(raw) > _MAX_CREDENTIAL_BLOB_SIZE:
        raise ValueError("A chave informada excede o limite do Windows Credential Manager.")

    api = _wincred()
    blob = ctypes.create_string_buffer(raw)
    credential = _Credential(
        Flags=0,
        Type=_CRED_TYPE_GENERIC,
        TargetName=target_name,
        Comment=f"Chave de tradução {provider_name} do Yomirai",
        LastWritten=_FileTime(0, 0),
        CredentialBlobSize=len(raw),
        CredentialBlob=ctypes.cast(blob, ctypes.POINTER(ctypes.c_byte)),
        Persist=_CRED_PERSIST_LOCAL_MACHINE,
        AttributeCount=0,
        Attributes=None,
        TargetAlias=None,
        UserName="Yomirai",
    )
    write = api.CredWriteW
    write.argtypes = [ctypes.POINTER(_Credential), wintypes.DWORD]
    write.restype = wintypes.BOOL
    if not write(ctypes.byref(credential), 0):
        raise ctypes.WinError(ctypes.get_last_error())


def load_deepl_key() -> str | None:
    """Read the Yomirai DeepL key from the current Windows user's credential store."""
    return _load_key(_DEEPL_TARGET_NAME)


def save_deepl_key(key: str) -> None:
    """Persist a DeepL key encrypted by Windows for the current user."""
    _save_key(key, _DEEPL_TARGET_NAME, "DeepL")


def load_azure_translator_key() -> str | None:
    """Read the Azure Translator key from the current Windows user's credential store."""
    return _load_key(_AZURE_TARGET_NAME)


def save_azure_translator_key(key: str) -> None:
    """Persist an Azure Translator key encrypted by Windows for the current user."""
    _save_key(key, _AZURE_TARGET_NAME, "Azure Translator")


def clear_legacy_deepl_key(env_path: Path = _ENV_PATH) -> bool:
    """Remove a plaintext legacy key after it has been saved to Windows."""
    if not env_path.is_file():
        return False
    if "DEEPL_AUTH_KEY" not in dotenv_values(env_path):
        return False
    removed, _ = unset_key(env_path, "DEEPL_AUTH_KEY")
    if not removed:
        raise OSError("Não foi possível remover a chave antiga do arquivo .env.")
    return True
