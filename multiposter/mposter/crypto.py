"""Шифрование токенов. На Windows — DPAPI (расшифровать может только этот пользователь Windows)."""
import base64
import sys

_PREFIX_DPAPI = "dpapi:"
_PREFIX_PLAIN = "plain:"


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(blob_in), None, None, None, None, 0x01, ctypes.byref(blob_out))
    if not ok:
        raise OSError("DPAPI: не удалось обработать данные")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def protect(text: str) -> str:
    if not text:
        return ""
    raw = text.encode("utf-8")
    if sys.platform == "win32":
        return _PREFIX_DPAPI + base64.b64encode(_dpapi(raw, True)).decode("ascii")
    return _PREFIX_PLAIN + base64.b64encode(raw).decode("ascii")


def unprotect(blob) -> str:
    if not blob:
        return ""
    if blob.startswith(_PREFIX_DPAPI):
        return _dpapi(base64.b64decode(blob[len(_PREFIX_DPAPI):]), False).decode("utf-8")
    if blob.startswith(_PREFIX_PLAIN):
        return base64.b64decode(blob[len(_PREFIX_PLAIN):]).decode("utf-8")
    raise ValueError("Неизвестный формат зашифрованных данных")
