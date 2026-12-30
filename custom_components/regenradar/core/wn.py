"""DWD-Produkt WN: Reflektivitätskomposit + Nowcast bis +120 min in 5-Minuten-Schritten.

Aktuell (ODIM-HDF5 in einem tar-Archiv):
  https://opendata.dwd.de/weather/radar/composite/wn/composite_wn__LATEST.tar
  Einträge composite_wn_YYYYMMDD_hhmm_FFF-hd5 (FFF = Vorhersageminute)
Das ältere Binärformat (WNyymmddhhmm_FFF) wird für lokale Testdaten weiterhin gelesen.
"""
from __future__ import annotations

import bz2
import io
import json
import logging
import os
import re
import struct
import tarfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from . import http
from .hdf5 import Hdf5Reader
from .projection import COLS, ROWS

_LOGGER = logging.getLogger(__name__)

LATEST_URL = "https://opendata.dwd.de/weather/radar/composite/wn/composite_wn__LATEST.tar"

# Neue Produkte alle 5 Minuten; laut Verzeichnisliste des DWD erscheinen sie typisch
# 2,5–3 Minuten (max. ca. 6 Minuten) nach dem Produktzeitpunkt.
INTERVAL = 300
PUBLISH_DELAY = 150
RECHECK_AFTER = 30

_RE_NEW = re.compile(r"^composite_wn_(\d{8})_(\d{4})_(\d{3})-hd5$")
_RE_OLD = re.compile(r"^WN(\d{10})_(\d{3})$")


@dataclass
class Frame:
    time: datetime          # Produktzeitpunkt (UTC)
    forecast: int           # Vorhersageminute
    grid: list[list[float | None]]  # dBZ, None = keine Daten; Zeile 0 = Norden


@dataclass
class FetchResult:
    tar: bytes
    product_time: int       # Unix-Zeit
    changed: bool           # neue Daten seit dem letzten Abruf
    next_check: int         # Unix-Zeit, ab der eine erneute Anfrage sinnvoll ist


def forecast_from_name(name: str) -> int | None:
    m = _RE_NEW.match(name)
    if m:
        return int(m.group(3))
    m = _RE_OLD.match(name)
    if m:
        return int(m.group(2))
    return None


def product_time_from_tar(tar: bytes) -> int | None:
    m = re.search(rb"composite_wn_(\d{8})_(\d{4})_\d{3}", tar[:100])
    if not m:
        return None
    dt = datetime.strptime((m.group(1) + m.group(2)).decode(), "%Y%m%d%H%M").replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def fetch_latest_cached(cache_dir: str, now: float | None = None) -> FetchResult:
    """composite_wn__LATEST.tar mit Zwischenspeicher laden.

    1. Vor dem frühestmöglichen Erscheinen des nächsten Produkts: Cache ohne Anfrage.
    2. Danach: bedingte Anfrage (If-Modified-Since), höchstens alle 30 s. 304 -> Cache.
    3. Netzwerkfehler bei vorhandenem Cache: Cache mit Warnung.
    """
    now = int(now if now is not None else time.time())
    tar_file = os.path.join(cache_dir, "composite_wn__LATEST.tar")
    meta_file = os.path.join(cache_dir, "latest.json")
    meta = None
    if os.path.isfile(meta_file) and os.path.isfile(tar_file):
        try:
            with open(meta_file, encoding="utf-8") as fh:
                meta = json.load(fh)
        except (OSError, ValueError):
            meta = None

    def read_cache() -> bytes:
        with open(tar_file, "rb") as fh:
            return fh.read()

    def next_check(m: dict) -> int:
        return max(m["productTime"] + INTERVAL + PUBLISH_DELAY, m["checkedAt"] + RECHECK_AFTER)

    if meta:
        if now < next_check(meta):
            return FetchResult(read_cache(), meta["productTime"], False, next_check(meta))

    try:
        status, body, last_modified = http.request(
            LATEST_URL, 180, {"If-Modified-Since": meta["lastModified"]} if meta and meta.get("lastModified") else None
        )
    except http.HttpError as err:
        if not meta:
            raise
        _LOGGER.warning("DWD nicht erreichbar (%s), nutze zwischengespeicherte Daten", err)
        meta["checkedAt"] = now
        return FetchResult(read_cache(), meta["productTime"], False, next_check(meta))

    if status == 304 and meta:
        tar = read_cache()
        meta["checkedAt"] = now
        meta["productTime"] = product_time_from_tar(tar) or meta["productTime"]
        _write_json(meta_file, meta)
        return FetchResult(tar, meta["productTime"], False, next_check(meta))

    os.makedirs(cache_dir, exist_ok=True)
    with open(tar_file + ".tmp", "wb") as fh:
        fh.write(body)
    os.replace(tar_file + ".tmp", tar_file)
    old_time = meta["productTime"] if meta else None
    meta = {
        "lastModified": last_modified,
        "productTime": product_time_from_tar(body) or now,
        "checkedAt": now,
    }
    _write_json(meta_file, meta)
    return FetchResult(body, meta["productTime"], meta["productTime"] != old_time, next_check(meta))


def _write_json(path: str, data: dict) -> None:
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(path + ".tmp", path)


def load_files(source: str | None = None, tar: bytes | None = None) -> dict[str, bytes]:
    """WN-Dateien als {Name: Inhalt}: aus tar-Bytes, .tar/.tar.bz2-Datei oder Ordner."""
    files: dict[str, bytes] = {}
    if tar is None and source is not None and not os.path.isdir(source):
        with open(source, "rb") as fh:
            tar = fh.read()
        if source.endswith(".bz2"):
            tar = bz2.decompress(tar)
    if tar is not None:
        with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
            for member in tf.getmembers():
                if member.isfile():
                    fh = tf.extractfile(member)
                    if fh:
                        files[os.path.basename(member.name)] = fh.read()
    elif source is not None:
        for name in os.listdir(source):
            path = os.path.join(source, name)
            if os.path.isfile(path):
                with open(path, "rb") as fh:
                    files[name] = fh.read()
    files = {n: d for n, d in files.items() if forecast_from_name(n) is not None}
    if not files:
        raise ValueError("Keine WN-Dateien gefunden.")
    return dict(sorted(files.items(), key=lambda kv: forecast_from_name(kv[0]) or 0))


def parse(name: str, raw: bytes, i0: int, i1: int, j0: int, j1: int) -> Frame:
    """Ausschnitt einer WN-Datei: Spalten i0..i1, Zeilen (von Nord) j0..j1 inklusive, in dBZ."""
    if raw[:4] == b"\x89HDF":
        return _parse_hdf5(name, raw, i0, i1, j0, j1)
    return _parse_binary(raw, i0, i1, j0, j1)


def _parse_hdf5(name: str, raw: bytes, i0: int, i1: int, j0: int, j1: int) -> Frame:
    h = Hdf5Reader(raw)
    what = h.attrs("/what")
    t = datetime.strptime(str(what["date"]) + str(what["time"]), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    dw = h.attrs("/dataset1/data1/what")
    ds = h.dataset("/dataset1/data1/data")
    rows, cols = ds["dims"]
    if rows != ROWS or cols != COLS:
        raise ValueError(f"Unerwartete Gittergröße {rows}x{cols}")
    if ds["type"]["size"] != 2:
        raise ValueError("Nur 16-Bit-Daten unterstützt.")
    gain = float(dw["gain"])
    offset = float(dw["offset"])
    nodata = int(dw["nodata"])
    undetect = int(dw["undetect"])
    fmt = ">" if ds["type"]["be"] else "<"
    data = ds["data"]
    grid: list[list[float | None]] = []
    width = i1 - i0 + 1
    for j in range(j0, j1 + 1):
        if j < 0 or j >= rows:  # ODIM: erste Zeile = Norden
            grid.append([None] * width)
            continue
        a, b = max(0, i0), min(cols - 1, i1)
        vals = struct.unpack_from(f"{fmt}{b - a + 1}H", data, (j * cols + a) * 2)
        row: list[float | None] = [None] * (a - i0)
        for v in vals:
            if v == nodata:
                row.append(None)
            elif v == undetect:
                row.append(-32.5)
            else:
                row.append(v * gain + offset)
        row.extend([None] * (i1 - b))
        grid.append(row)
    return Frame(t, forecast_from_name(name) or 0, grid)


def _parse_binary(raw: bytes, i0: int, i1: int, j0: int, j1: int) -> Frame:
    etx = raw.find(b"\x03")
    if etx < 0:
        raise ValueError("Ungültige WN-Datei (kein ETX).")
    header = raw[:etx].decode("latin-1")
    m = re.match(r"^WN(\d{2})(\d{2})(\d{2})\d{5}(\d{2})(\d{2})", header)
    if not m:
        raise ValueError(f"Unbekannter Header: {header}")
    t = datetime(2000 + int(m.group(5)), int(m.group(4)), int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=timezone.utc)
    vv = re.search(r"VV\s*(\d+)", header)
    pr = re.search(r"PR\s*E-(\d+)", header)
    prec = 10 ** -int(pr.group(1)) if pr else 0.1
    data = raw[etx + 1:]
    grid: list[list[float | None]] = []
    width = i1 - i0 + 1
    for j in range(j0, j1 + 1):
        k = ROWS - 1 - j  # Datei beginnt im Süden
        if k < 0 or k >= ROWS:
            grid.append([None] * width)
            continue
        a, b = max(0, i0), min(COLS - 1, i1)
        vals = struct.unpack_from(f"<{b - a + 1}H", data, (k * COLS + a) * 2)
        row: list[float | None] = [None] * (a - i0)
        for v in vals:
            if v & 0xA000:  # Bit 13: Fehlkennung, Bit 15: Clutter
                row.append(None)
                continue
            val = (v & 0x0FFF) * prec * (-1 if v & 0x4000 else 1)
            row.append(val / 2 - 32.5)
        row.extend([None] * (i1 - b))
        grid.append(row)
    return Frame(t, int(vv.group(1)) if vv else 0, grid)
