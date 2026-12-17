"""Klien HTTP ke API model tim AE (Sun Mart AI API).

Semua respons AE dibungkus {code, success, message, data}; fungsi `call` mengembalikan `data`.
Kunci AE (X-API-Key) hanya ada di server ini, tidak pernah dikirim ke browser.
Memakai urllib bawaan Python supaya tidak menambah dependensi di Vercel.
"""

import json
import urllib.error
import urllib.request
from typing import Any

from app.config import get_settings
from app.errors import DomainError


class AIUnavailable(DomainError):
    """Layanan AI belum diatur, tidak bisa dihubungi, atau membalas error."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message, status_code)


def call(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    s = get_settings()
    if not s.ae_api_url or not s.ae_api_key:
        raise AIUnavailable("Layanan AI belum diatur (AE_API_URL dan AE_API_KEY kosong).", 503)
    req = urllib.request.Request(
        s.ae_api_url.rstrip("/") + path,
        method=method,
        data=json.dumps(body, default=str).encode() if body is not None else None,
        headers={"X-API-Key": s.ae_api_key, "Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=s.ae_timeout_seconds) as r:
            payload = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise AIUnavailable(f"Layanan AI menolak permintaan ({e.code}): {_message(e.read())}") from e
    except TimeoutError as e:
        raise AIUnavailable("Layanan AI terlalu lama merespons. Coba lagi sebentar.", 504) from e
    except (urllib.error.URLError, OSError) as e:
        raise AIUnavailable("Layanan AI tidak bisa dihubungi. Pastikan server AE menyala.") from e
    except json.JSONDecodeError as e:
        raise AIUnavailable("Balasan layanan AI tidak bisa dibaca.") from e
    if isinstance(payload, dict) and payload.get("success") is False:
        raise AIUnavailable(f"Layanan AI gagal: {payload.get('message') or 'tanpa keterangan'}")
    return payload.get("data") if isinstance(payload, dict) and "data" in payload else payload


def _message(raw: bytes) -> str:
    try:
        p = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return raw[:200].decode(errors="replace") or "tanpa keterangan"
    if isinstance(p, dict):
        if p.get("message"):
            return str(p["message"])
        d = p.get("detail")
        if isinstance(d, list) and d and isinstance(d[0], dict):
            return "; ".join(f"{'.'.join(map(str, x.get('loc', [])))}: {x.get('msg')}" for x in d[:3])
        if d:
            return str(d)
    return "tanpa keterangan"
