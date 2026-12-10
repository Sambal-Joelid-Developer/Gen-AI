"""Autentikasi API Key dengan dukungan single key (API_KEY) dan multi-key (API_KEYS)."""
import os
import secrets
from typing import Optional

from fastapi import Security, status
from fastapi.security import APIKeyHeader


class AuthError(Exception):
    """Exception autentikasi dengan status HTTP dan detail error."""
    def __init__(self, status_code: int, kode: str, pesan: str):
        self.status_code = status_code
        self.kode = kode
        self.pesan = pesan


_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def _parse_keys() -> set[str]:
    """Parse API_KEY dan API_KEYS menjadi set key yang valid."""
    keys = set()
    
    # Single key dari API_KEY
    single = os.environ.get("API_KEY", "").strip()
    if single:
        keys.add(single)
    
    # Multi-key dari API_KEYS (format: key1,key2 atau label1:key1,label2:key2)
    multi = os.environ.get("API_KEYS", "").strip()
    if multi:
        for entry in multi.split(","):
            entry = entry.strip()
            if not entry:
                continue
            # Ambil bagian setelah titik dua pertama jika ada label
            if ":" in entry:
                _, key = entry.split(":", 1)
                key = key.strip()
            else:
                key = entry
            if key:
                keys.add(key)
    
    return keys


def verify_api_key(x_api_key: Optional[str] = Security(_api_key_header)) -> None:
    """Verifikasi API key dari header X-API-Key.
    
    Raises:
        AuthError: Jika key tidak valid atau belum dikonfigurasi.
    """
    configured_keys = _parse_keys()
    
    # Mode bypass untuk dev/test
    if not configured_keys:
        if os.environ.get("ALLOW_NO_AUTH") == "1":
            return
        raise AuthError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "AUTH_BELUM_DIKONFIGURASI",
            "API_KEY belum dikonfigurasi pada server."
        )
    
    # Verifikasi key yang diberikan
    if not x_api_key:
        raise AuthError(
            status.HTTP_401_UNAUTHORIZED,
            "TIDAK_BERWENANG",
            "API key tidak valid."
        )
    
    # Constant-time comparison untuk semua key (hindari timing attack)
    try:
        x_api_key_bytes = x_api_key.encode("utf-8")
    except (UnicodeDecodeError, AttributeError):
        raise AuthError(
            status.HTTP_401_UNAUTHORIZED,
            "TIDAK_BERWENANG",
            "API key tidak valid."
        )
    
    # Evaluasi semua key tanpa short-circuit
    valid = False
    for configured_key in configured_keys:
        try:
            configured_bytes = configured_key.encode("utf-8")
            if secrets.compare_digest(x_api_key_bytes, configured_bytes):
                valid = True
        except (UnicodeDecodeError, AttributeError):
            continue
    
    if not valid:
        raise AuthError(
            status.HTTP_401_UNAUTHORIZED,
            "TIDAK_BERWENANG",
            "API key tidak valid."
        )
