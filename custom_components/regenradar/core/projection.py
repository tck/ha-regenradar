"""Polar-stereographische Projektion des DWD DE1200-Gitters (WGS84-Erdmodell).

proj-String laut DWD-Formatbeschreibung:
  +proj=stere +lat_0=90 +lat_ts=60 +lon_0=10 +a=6378137 +b=6356752.3142451802
  +x_0=543196.83521776402 +y_0=3622588.8619310018

Gitterkoordinaten in diesem Projekt:
  i = Spalte von West nach Ost (0 ... 1099), in km
  j = Zeile von Nord nach Süd  (0 ... 1199), in km
Pixelmittelpunkte liegen auf ganzzahligen (i, j).
"""
from __future__ import annotations

import math

A = 6378137.0
B = 6356752.3142451802
LON0 = 10.0
LAT_TS = 60.0
X0 = 543196.83521776402
Y0 = 3622588.8619310018

COLS = 1100
ROWS = 1200

_E = math.sqrt(1 - (B * B) / (A * A))


def _m(ph: float) -> float:
    s = math.sin(ph)
    return math.cos(ph) / math.sqrt(1 - _E * _E * s * s)


def _t(ph: float) -> float:
    es = _E * math.sin(ph)
    return math.tan(math.pi / 4 - ph / 2) / ((1 - es) / (1 + es)) ** (_E / 2)


_MC = _m(math.radians(LAT_TS))
_TC = _t(math.radians(LAT_TS))


def to_grid(lat: float, lon: float) -> tuple[float, float]:
    """Geografische Koordinaten -> Gitterkoordinaten (i, j) in km."""
    ph = math.radians(lat)
    dl = math.radians(lon - LON0)
    rho = A * _MC * _t(ph) / _TC
    easting = rho * math.sin(dl) + X0
    northing = -rho * math.cos(dl) + Y0
    return easting / 1000.0, -northing / 1000.0


def to_geo(i: float, j: float) -> tuple[float, float]:
    """Gitterkoordinaten (i, j) in km -> (lat, lon)."""
    x = i * 1000.0 - X0
    y = -j * 1000.0 - Y0
    rho = math.hypot(x, y)
    t = rho * _TC / (A * _MC)
    ph = math.pi / 2 - 2 * math.atan(t)
    for _ in range(15):
        es = _E * math.sin(ph)
        nxt = math.pi / 2 - 2 * math.atan(t * ((1 - es) / (1 + es)) ** (_E / 2))
        if abs(nxt - ph) < 1e-12:
            ph = nxt
            break
        ph = nxt
    lon = LON0 + math.degrees(math.atan2(x, -y))
    return math.degrees(ph), lon


def inside_composite(lat: float, lon: float) -> bool:
    i, j = to_grid(lat, lon)
    return 0 <= i <= COLS and 0 <= j <= ROWS
