"""Einfache, blockierende HTTP-Helfer (in Home Assistant im Executor ausführen)."""
from __future__ import annotations

import os
import urllib.error
import urllib.request

USER_AGENT = "regenradar-svg/1.0"


class HttpError(Exception):
    """Download fehlgeschlagen."""


def request(url: str, timeout: int = 60, headers: dict | None = None) -> tuple[int, bytes, str | None]:
    """GET; liefert (status, body, Last-Modified). 304 wird als Status zurückgegeben."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (feste https-URLs)
            return resp.status, resp.read(), resp.headers.get("Last-Modified")
    except urllib.error.HTTPError as err:
        if err.code == 304:
            return 304, b"", err.headers.get("Last-Modified")
        raise HttpError(f"Download fehlgeschlagen ({err.code}): {url}") from err
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise HttpError(f"Download fehlgeschlagen: {url} ({err})") from err


def get(url: str, timeout: int = 60) -> bytes:
    return request(url, timeout)[1]


def cached(url: str, path: str, timeout: int = 120) -> str:
    """Lädt eine Datei einmalig in den Cache und liefert den Pfad."""
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = get(url, timeout)
        tmp = path + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    return path
