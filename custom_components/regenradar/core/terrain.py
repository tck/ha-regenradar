"""Höhenmodell aus den frei nutzbaren "Terrain Tiles" (Mapzen/AWS Open Data).

Terrarium-Kodierung: Höhe = R*256 + G + B/256 - 32768.
https://registry.opendata.aws/terrain-tiles/
"""
from __future__ import annotations

import math
import os

from . import http, png
from .projection import to_geo

URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
ZOOM = 9  # ca. 200 m pro Pixel in Mitteleuropa


class Terrain:
    def __init__(self, cache_dir: str) -> None:
        self.cache_dir = cache_dir
        self._tiles: dict[tuple[int, int], tuple[int, bytes]] = {}

    def grid(self, i0: float, j0: float, n: int, step: float) -> list[list[float]]:
        """Höhenraster im Radar-Gitter: Ursprung (i0, j0) km, n x n Punkte im Abstand step km."""
        out = []
        for r in range(n):
            out.append([self._elevation(*to_geo(i0 + c * step, j0 + r * step)) for c in range(n)])
        return _blur(out)

    def _elevation(self, lat: float, lon: float) -> float:
        scale = 256 * (1 << ZOOM)
        x = (lon + 180) / 360 * scale - 0.5
        phi = math.radians(lat)
        y = (1 - math.log(math.tan(phi) + 1 / math.cos(phi)) / math.pi) / 2 * scale - 0.5
        x0 = math.floor(x)
        y0 = math.floor(y)
        fx = x - x0
        fy = y - y0
        h00 = self._pixel(x0, y0)
        h10 = self._pixel(x0 + 1, y0)
        h01 = self._pixel(x0, y0 + 1)
        h11 = self._pixel(x0 + 1, y0 + 1)
        return (h00 * (1 - fx) + h10 * fx) * (1 - fy) + (h01 * (1 - fx) + h11 * fx) * fy

    def _pixel(self, px: int, py: int) -> float:
        bpp, data = self._tile(px >> 8, py >> 8)
        o = ((py & 255) * 256 + (px & 255)) * bpp
        h = data[o] * 256 + data[o + 1] + data[o + 2] / 256 - 32768
        return max(h, 0.0)  # Meer/Fehlwerte -> 0

    def _tile(self, tx: int, ty: int) -> tuple[int, bytes]:
        key = (tx, ty)
        if key not in self._tiles:
            path = os.path.join(self.cache_dir, str(ZOOM), str(tx), f"{ty}.png")
            http.cached(URL.format(z=ZOOM, x=tx, y=ty), path)
            with open(path, "rb") as fh:
                w, h, bpp, data = png.decode(fh.read())
            if w != 256 or h != 256:
                raise png.PngError(f"Unerwartete Kachelgröße {w}x{h}")
            self._tiles[key] = (bpp, data)
        return self._tiles[key]


def _blur(g: list[list[float]]) -> list[list[float]]:
    """3x3-Weichzeichner (Mitte doppelt gewichtet), damit Höhenlinien ruhig verlaufen."""
    n = len(g)
    m = len(g[0])
    out = [row[:] for row in g]
    for r in range(n):
        for c in range(m):
            s = 0.0
            w = 0
            for dr in (-1, 0, 1):
                rr = r + dr
                if rr < 0 or rr >= n:
                    continue
                row = g[rr]
                for dc in (-1, 0, 1):
                    cc = c + dc
                    if cc < 0 or cc >= m:
                        continue
                    k = 2 if dr == 0 and dc == 0 else 1
                    s += row[cc] * k
                    w += k
            out[r][c] = s / w
    return out
