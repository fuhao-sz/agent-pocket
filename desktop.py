"""Keep the current local console link private to this Windows account."""
import ctypes as ct
from ctypes import wintypes as w
import os
from pathlib import Path
import socket
import webbrowser

from paths import DATA
LINK = DATA / "console.bin"


class Blob(ct.Structure):
    _fields_ = [("length", w.DWORD), ("data", ct.c_void_p)]


def dpapi(raw, encrypt):
    buf = ct.create_string_buffer(raw)
    source = Blob(len(raw), ct.addressof(buf))
    dest = Blob()
    func = ct.windll.crypt32.CryptProtectData if encrypt else ct.windll.crypt32.CryptUnprotectData
    if not func(ct.byref(source), None, None, None, None, 1, ct.byref(dest)):
        raise ct.WinError()
    try:
        return ct.string_at(dest.data, dest.length)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(dest.data))


def remember(url):
    DATA.mkdir(parents=True, exist_ok=True)
    LINK.write_bytes(dpapi(url.encode(), True))


def address():
    return dpapi(LINK.read_bytes(), False).decode()


def reopen():
    try:
        with socket.create_connection(("127.0.0.1", 8765), timeout=.4):
            url = address()
            if url.startswith("http://127.0.0.1:8765/#"):
                webbrowser.open(url)
                return True
    except OSError:
        pass
    return False
