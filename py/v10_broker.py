"""Local worker broker for the v10 home directory.

The UI sends one JSON line over the named pipe \\\\.\\pipe\\MasonJarV10.
The broker names that client with GetNamedPipeClientProcessId and then uses
the image path Windows reports for that process. A path or parent_chain in
the JSON is not the caller. python.exe and electron.exe are never Mason Jar.

Until MASONJAR_V10_CERT_THUMBPRINT is set, the caller must match the alpha
executable path exactly. That comparison is not an Authenticode check. When
the thumbprint is set, the OS-reported image must pass Authenticode for it.
"""

from __future__ import annotations

import ctypes
import hashlib
import hmac
import json
import os
import sys
from ctypes import wintypes
from pathlib import Path

PIPE_NAME = r"\\.\pipe\MasonJarV10"

_NEVER_MASON_JAR = frozenset(
    {
        "python.exe",
        "python",
        "python3",
        "python3.exe",
        "pythonw.exe",
        "pythonw",
        "electron.exe",
    }
)

_WTD_UI_NONE = 2
_WTD_REVOKE_NONE = 0
_WTD_CHOICE_FILE = 1
_WTD_STATEACTION_VERIFY = 1
_WTD_STATEACTION_CLOSE = 2
_WTD_SAFER_FLAG = 0x00000100
_WTD_CACHE_ONLY_URL_RETRIEVAL = 0x00001000
_WTD_DISABLE_MD2_MD4 = 0x00002000
_CERT_SHA1_HASH_PROP_ID = 3
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _WINTRUST_FILE_INFO(ctypes.Structure):
    _fields_ = [
        ("cbStruct", wintypes.DWORD),
        ("pcwszFilePath", wintypes.LPCWSTR),
        ("hFile", wintypes.HANDLE),
        ("pgKnownSubject", ctypes.c_void_p),
    ]


class _WINTRUST_DATA(ctypes.Structure):
    _fields_ = [
        ("cbStruct", wintypes.DWORD),
        ("pPolicyCallbackData", ctypes.c_void_p),
        ("pSIPClientData", ctypes.c_void_p),
        ("dwUIChoice", wintypes.DWORD),
        ("fdwRevocationChecks", wintypes.DWORD),
        ("dwUnionChoice", wintypes.DWORD),
        ("pFile", ctypes.POINTER(_WINTRUST_FILE_INFO)),
        ("dwStateAction", wintypes.DWORD),
        ("hWVTStateData", wintypes.HANDLE),
        ("pwszURLReference", wintypes.LPCWSTR),
        ("dwProvFlags", wintypes.DWORD),
        ("dwUIContext", wintypes.DWORD),
        ("pSignatureSettings", ctypes.c_void_p),
    ]


class _CRYPT_PROVIDER_CERT(ctypes.Structure):
    _fields_ = [
        ("cbStruct", wintypes.DWORD),
        ("pCert", ctypes.c_void_p),
    ]


class _CERT_CONTEXT(ctypes.Structure):
    _fields_ = [
        ("dwCertEncodingType", wintypes.DWORD),
        ("pbCertEncoded", ctypes.c_void_p),
        ("cbCertEncoded", wintypes.DWORD),
        ("pCertInfo", ctypes.c_void_p),
        ("hCertStore", ctypes.c_void_p),
    ]


# WINTRUST_ACTION_GENERIC_VERIFY_V2
_VERIFY_ACTION = _GUID(
    0x00AAC56B,
    0xCD44,
    0x11D0,
    (ctypes.c_ubyte * 8)(0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE),
)

_kernel32_dll = None
_wintrust_dll = None
_crypt32_dll = None


def alpha_exe_path() -> str:
    return os.environ.get("MASONJAR_V10_ALPHA_EXE", "").strip()


def pipe_client_process_id(pipe_handle: int) -> int:
    """GetNamedPipeClientProcessId on the server end of \\\\.\\pipe\\MasonJarV10."""
    if sys.platform != "win32" or not pipe_handle:
        return 0
    try:
        kernel32 = _kernel32()
        pid = wintypes.ULONG(0)
        ok = kernel32.GetNamedPipeClientProcessId(pipe_handle, ctypes.byref(pid))
        if not ok or not pid.value:
            return 0
        return int(pid.value)
    except Exception:
        return 0


def process_image_path(pid: int) -> str:
    """Win32 path of a process image, from QueryFullProcessImageNameW."""
    if sys.platform != "win32" or not pid:
        return ""
    handle = None
    try:
        kernel32 = _kernel32()
        handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return ""
        size = wintypes.DWORD(32768)
        buf = ctypes.create_unicode_buffer(32768)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return ""
        return buf.value
    except Exception:
        return ""
    finally:
        if handle:
            _kernel32().CloseHandle(handle)


def pipe_client_image(pipe_handle: int) -> str:
    """OS image of the process connected to \\\\.\\pipe\\MasonJarV10.

    The pid comes from GetNamedPipeClientProcessId. The path is that process
    image. The request body is not consulted.
    """
    return process_image_path(pipe_client_process_id(pipe_handle))


def authenticode_matches(image_path: str, thumbprint: str) -> bool:
    """True when Windows accepts the signature and the signer thumbprint matches."""
    expected = _normalize_thumbprint(thumbprint)
    if len(expected) not in (40, 64) or not image_path:
        return False
    for candidate in _signer_thumbprints(image_path):
        if len(candidate) == len(expected) and hmac.compare_digest(candidate, expected):
            return True
    return False


def caller_allowed(exe_path: str, parent_chain: list[str] | None = None) -> bool:
    """Allow the OS-reported image. parent_chain is not evidence.

    python.exe and electron.exe are never Mason Jar.
    """
    del parent_chain
    if not exe_path:
        return False
    name = Path(exe_path).name.lower()
    if name in _NEVER_MASON_JAR:
        return False
    pinned = os.environ.get("MASONJAR_V10_CERT_THUMBPRINT", "").strip()
    if pinned:
        return authenticode_matches(exe_path, pinned)
    # Exact alpha-exe path match is not the Authenticode boundary.
    # It remains only until MASONJAR_V10_CERT_THUMBPRINT is configured.
    allowed = alpha_exe_path()
    if allowed:
        return os.path.normcase(os.path.abspath(exe_path)) == os.path.normcase(
            os.path.abspath(allowed)
        )
    return name == "masonjar.exe"


def handle_request(message: dict, caller_exe: str) -> dict:
    # caller_exe is the OS-reported image. A path or parent_chain in message is not.
    if not caller_allowed(caller_exe, None):
        return {"ok": False, "error": "v10 caller rejected"}
    try:
        import grant_v10

        grant_v10.require_data_key(for_write=message.get("op") == "write")
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "op": message.get("op") or "job"}


def handle_pipe_request(pipe_handle: int, message: dict) -> dict:
    """Decide one request from the client Windows names on \\\\.\\pipe\\MasonJarV10."""
    return handle_request(message, pipe_client_image(pipe_handle))


def serve_stdio_for_tests(line: str, caller_exe: str) -> str:
    """Same decision as the pipe, without creating a Windows pipe.

    caller_exe stands in for the image GetNamedPipeClientProcessId would
    report on \\\\.\\pipe\\MasonJarV10. The JSON line is not that image.
    """
    message = json.loads(line)
    return json.dumps(handle_request(message, caller_exe))


def _normalize_thumbprint(value: str) -> str:
    text = "".join((value or "").split()).lower().replace(":", "").replace("-", "")
    if text.startswith("0x"):
        text = text[2:]
    if len(text) not in (40, 64):
        return ""
    if any(ch not in "0123456789abcdef" for ch in text):
        return ""
    return text


def _signer_thumbprints(image_path: str) -> set[str]:
    if sys.platform != "win32" or not image_path:
        return set()
    try:
        return _win_signer_thumbprints(image_path)
    except Exception:
        return set()


def _win_signer_thumbprints(image_path: str) -> set[str]:
    wintrust = _wintrust()
    file_info = _WINTRUST_FILE_INFO()
    file_info.cbStruct = ctypes.sizeof(_WINTRUST_FILE_INFO)
    file_info.pcwszFilePath = str(image_path)
    file_info.hFile = None
    file_info.pgKnownSubject = None

    data = _WINTRUST_DATA()
    data.cbStruct = ctypes.sizeof(_WINTRUST_DATA)
    data.dwUIChoice = _WTD_UI_NONE
    data.fdwRevocationChecks = _WTD_REVOKE_NONE
    data.dwUnionChoice = _WTD_CHOICE_FILE
    data.pFile = ctypes.pointer(file_info)
    data.dwStateAction = _WTD_STATEACTION_VERIFY
    data.dwProvFlags = _WTD_SAFER_FLAG | _WTD_CACHE_ONLY_URL_RETRIEVAL | _WTD_DISABLE_MD2_MD4

    action = _VERIFY_ACTION
    status = wintrust.WinVerifyTrust(None, ctypes.byref(action), ctypes.byref(data))
    try:
        if status != 0:
            return set()
        return _thumbprints_from_state(data.hWVTStateData)
    finally:
        data.dwStateAction = _WTD_STATEACTION_CLOSE
        wintrust.WinVerifyTrust(None, ctypes.byref(action), ctypes.byref(data))


def _thumbprints_from_state(state) -> set[str]:
    if not state:
        return set()
    wintrust = _wintrust()
    provider = wintrust.WTHelperProvDataFromStateData(state)
    if not provider:
        return set()
    signer = wintrust.WTHelperGetProvSignerFromChain(provider, 0, False, 0)
    if not signer:
        return set()
    cert_addr = wintrust.WTHelperGetProvCertFromChain(signer, 0)
    if not cert_addr:
        return set()
    cert = ctypes.cast(cert_addr, ctypes.POINTER(_CRYPT_PROVIDER_CERT)).contents
    if not cert.pCert:
        return set()
    prop_sha1 = _cert_sha1_property(cert.pCert)
    ctx = _CERT_CONTEXT.from_address(int(cert.pCert))
    encoded_len = int(ctx.cbCertEncoded)
    if not prop_sha1 or not ctx.pbCertEncoded or encoded_len <= 0 or encoded_len > 262144:
        return set()
    blob = ctypes.string_at(ctx.pbCertEncoded, encoded_len)
    digest = hashlib.sha1(blob).hexdigest()
    if not hmac.compare_digest(prop_sha1, digest):
        return set()
    return {digest, hashlib.sha256(blob).hexdigest()}


def _cert_sha1_property(cert_context: int) -> str:
    crypt32 = _crypt32()
    size = wintypes.DWORD(0)
    if not crypt32.CertGetCertificateContextProperty(
        cert_context, _CERT_SHA1_HASH_PROP_ID, None, ctypes.byref(size)
    ):
        return ""
    if int(size.value) != 20:
        return ""
    buf = ctypes.create_string_buffer(20)
    size = wintypes.DWORD(20)
    if not crypt32.CertGetCertificateContextProperty(
        cert_context, _CERT_SHA1_HASH_PROP_ID, buf, ctypes.byref(size)
    ):
        return ""
    return buf.raw[:20].hex()


def _kernel32():
    global _kernel32_dll
    if _kernel32_dll is None:
        dll = ctypes.WinDLL("kernel32", use_last_error=True)
        dll.GetNamedPipeClientProcessId.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.ULONG),
        ]
        dll.GetNamedPipeClientProcessId.restype = wintypes.BOOL
        dll.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        dll.OpenProcess.restype = wintypes.HANDLE
        dll.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        dll.QueryFullProcessImageNameW.restype = wintypes.BOOL
        dll.CloseHandle.argtypes = [wintypes.HANDLE]
        dll.CloseHandle.restype = wintypes.BOOL
        _kernel32_dll = dll
    return _kernel32_dll


def _wintrust():
    global _wintrust_dll
    if _wintrust_dll is None:
        dll = ctypes.WinDLL("wintrust", use_last_error=True)
        dll.WinVerifyTrust.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(_GUID),
            ctypes.POINTER(_WINTRUST_DATA),
        ]
        dll.WinVerifyTrust.restype = ctypes.c_long
        dll.WTHelperProvDataFromStateData.argtypes = [ctypes.c_void_p]
        dll.WTHelperProvDataFromStateData.restype = ctypes.c_void_p
        dll.WTHelperGetProvSignerFromChain.argtypes = [
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.DWORD,
        ]
        dll.WTHelperGetProvSignerFromChain.restype = ctypes.c_void_p
        dll.WTHelperGetProvCertFromChain.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        dll.WTHelperGetProvCertFromChain.restype = ctypes.c_void_p
        _wintrust_dll = dll
    return _wintrust_dll


def _crypt32():
    global _crypt32_dll
    if _crypt32_dll is None:
        dll = ctypes.WinDLL("crypt32", use_last_error=True)
        dll.CertGetCertificateContextProperty.argtypes = [
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.POINTER(wintypes.DWORD),
        ]
        dll.CertGetCertificateContextProperty.restype = wintypes.BOOL
        _crypt32_dll = dll
    return _crypt32_dll
