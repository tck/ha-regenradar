"""Erzeugt die Brand-Bilder (custom_components/regenradar/brand/*.png) ohne Zusatzpakete.

  python tools/make_brand.py
"""
from __future__ import annotations

import math
import os
import struct
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "custom_components", "regenradar", "brand")
SS = 4  # Supersampling für weiche Kanten


def hexrgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def blob(x: float, y: float, cx: float, cy: float, r: float, wobble: float, seed: float) -> float:
    """Unregelmäßige Regenfläche: Radius schwankt mit dem Winkel."""
    a = math.atan2(y - cy, x - cx)
    rr = r * (1 + wobble * (0.5 * math.sin(3 * a + seed) + 0.3 * math.sin(5 * a + 2 * seed) + 0.2 * math.sin(7 * a - seed)))
    return math.hypot(x - cx, y - cy) - rr


def shade(u: float, v: float, dark: bool) -> tuple[int, int, int, int]:
    """Farbe an Position (u, v) in 0..1 (ohne Kantenglättung)."""
    cx = cy = 0.5
    d = math.hypot(u - cx, v - cy)
    ring = "#cbd5e1" if dark else "#475569"
    bg = "#1e293b" if dark else "#f1f5f9"
    # Standortmarke
    if d < 0.045:
        return (*hexrgb("#dc2626"), 255)
    if 0.075 < d < 0.105:
        return (*hexrgb("#dc2626"), 255)
    if 0.105 <= d < 0.125:
        return (*hexrgb(bg), 255)
    # Regenflächen (verschachtelt nach Stärke)
    layers = [
        ("#3432fc", blob(u, v, 0.30, 0.62, 0.10, 0.25, 1.0)),
        ("#2caefc", blob(u, v, 0.32, 0.60, 0.17, 0.22, 1.7)),
        ("#54cafc", blob(u, v, 0.36, 0.56, 0.25, 0.18, 2.3)),
        ("#a4fafc", blob(u, v, 0.40, 0.52, 0.33, 0.14, 0.4)),
    ]
    inside_disc = d < 0.46
    color = None
    if inside_disc:
        for c, sd in layers:
            if sd < 0:
                color = c
                break
    # Ringe
    for rr, w in ((0.46, 0.022), (0.31, 0.012), (0.18, 0.010)):
        if abs(d - rr) < w / 2:
            return (*hexrgb(ring), 255)
    if color:
        return (*hexrgb(color), 255)
    if inside_disc:
        return (*hexrgb(bg), 255)
    return (0, 0, 0, 0)


def render(size: int, dark: bool) -> bytes:
    rows = []
    n = size * SS
    for y in range(size):
        row = bytearray([0])  # Filter "None"
        for x in range(size):
            acc = [0, 0, 0, 0]
            for sy in range(SS):
                for sx in range(SS):
                    r, g, b, a = shade((x * SS + sx + 0.5) / n, (y * SS + sy + 0.5) / n, dark)
                    acc[0] += r * a
                    acc[1] += g * a
                    acc[2] += b * a
                    acc[3] += a
            a = acc[3]
            if a:
                row += bytes((acc[0] // a, acc[1] // a, acc[2] // a, a // (SS * SS)))
            else:
                row += b"\0\0\0\0"
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    for dark in (False, True):
        prefix = "dark_" if dark else ""
        for name, size in (("icon.png", 256), ("icon@2x.png", 512)):
            with open(os.path.join(OUT, prefix + name), "wb") as fh:
                fh.write(render(size, dark))
            print(prefix + name)


if __name__ == "__main__":
    main()
