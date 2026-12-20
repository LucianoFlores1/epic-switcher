"""Acceso mínimo al Administrador de credenciales de Windows y a DPAPI (ctypes, sin dependencias).

El launcher EGL v2 guarda su refresh token en la credencial genérica
`credentials.com.epicgames.eglv2.prod`. Aquí solo se copian bytes: nunca se interpretan ni se muestran.
"""
from __future__ import annotations

import ctypes
import json
import sys
from ctypes import wintypes

EPIC_TARGET = "credentials.com.epicgames.eglv2.prod"

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168


class CredentialError(OSError):
    pass


if sys.platform == "win32":

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]

    _advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    _crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    _advapi.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(CREDENTIALW))]
    _advapi.CredReadW.restype = wintypes.BOOL
    _advapi.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIALW), wintypes.DWORD]
    _advapi.CredWriteW.restype = wintypes.BOOL
    _advapi.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    _advapi.CredDeleteW.restype = wintypes.BOOL
    _advapi.CredFree.argtypes = [ctypes.c_void_p]
    _crypt.CryptProtectData.argtypes = [ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p,
                                        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
    _crypt.CryptUnprotectData.argtypes = [ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                          ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
    _kernel.LocalFree.argtypes = [ctypes.c_void_p]


def read(target: str = EPIC_TARGET) -> dict | None:
    """Devuelve {user, blob(bytes), persist} o None si la credencial no existe."""
    ptr = ctypes.POINTER(CREDENTIALW)()
    if not _advapi.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(ptr)):
        err = ctypes.get_last_error()
        if err == ERROR_NOT_FOUND:
            return None
        raise CredentialError(err, f"CredRead falló ({err})")
    try:
        c = ptr.contents
        blob = ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize) if c.CredentialBlobSize else b""
        return {"user": c.UserName or "", "blob": blob, "persist": c.Persist or CRED_PERSIST_LOCAL_MACHINE}
    finally:
        _advapi.CredFree(ptr)


def write(cred: dict, target: str = EPIC_TARGET) -> None:
    blob = cred["blob"]
    buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob) if blob else None
    c = CREDENTIALW()
    c.Type = CRED_TYPE_GENERIC
    c.TargetName = target
    c.UserName = cred.get("user") or None
    c.CredentialBlobSize = len(blob)
    c.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)) if buf is not None else None
    c.Persist = cred.get("persist") or CRED_PERSIST_LOCAL_MACHINE
    if not _advapi.CredWriteW(ctypes.byref(c), 0):
        err = ctypes.get_last_error()
        raise CredentialError(err, f"CredWrite falló ({err})")


def delete(target: str = EPIC_TARGET) -> None:
    if not _advapi.CredDeleteW(target, CRED_TYPE_GENERIC, 0):
        err = ctypes.get_last_error()
        if err != ERROR_NOT_FOUND:
            raise CredentialError(err, f"CredDelete falló ({err})")


def _dpapi(data: bytes, protect: bool) -> bytes:
    buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    src = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    out = DATA_BLOB()
    if protect:
        ok = _crypt.CryptProtectData(ctypes.byref(src), "EpicSwitcher", None, None, None, 0, ctypes.byref(out))
    else:
        ok = _crypt.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out))
    if not ok:
        err = ctypes.get_last_error()
        raise CredentialError(err, f"DPAPI falló ({err})")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        _kernel.LocalFree(out.pbData)


def seal(cred: dict) -> bytes:
    """Serializa la credencial y la cifra con DPAPI (usuario actual de Windows)."""
    raw = json.dumps({"user": cred["user"], "persist": cred["persist"], "blob": cred["blob"].hex()}).encode()
    return _dpapi(raw, protect=True)


def unseal(data: bytes) -> dict:
    d = json.loads(_dpapi(data, protect=False))
    return {"user": d["user"], "persist": d["persist"], "blob": bytes.fromhex(d["blob"])}
