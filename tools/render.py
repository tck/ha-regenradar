"""Entwickler-Werkzeug: SVG-Ebenen außerhalb von Home Assistant erzeugen.

  python tools/render.py --lat 47.99 --lon 7.85 [--size 120] [--scale 6] [--out ausgabe/]
                         [--file WN….tar|.tar.bz2|Ordner]   (lokale Testdaten statt DWD)
"""
from __future__ import annotations

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "custom_components", "regenradar"))

from core import wn  # noqa: E402
from core.projection import inside_composite  # noqa: E402
from core.render import THEMES, Renderer  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--size", type=float, default=120)
    ap.add_argument("--scale", type=float, default=6)
    ap.add_argument("--frame-ms", type=int, default=500)
    ap.add_argument("--out", default="out")
    ap.add_argument("--cache", default=os.path.join(ROOT, ".cache"))
    ap.add_argument("--file")
    ap.add_argument("--compact", action="store_true", help="kompakte Kopf-/Fußzeile (wie in Home Assistant)")
    ap.add_argument("--theme", choices=THEMES, default="light")
    a = ap.parse_args()
    if not inside_composite(a.lat, a.lon):
        print("Standort außerhalb des DWD-Radarkomposits", file=sys.stderr)
        return 1

    t0 = time.time()
    r = Renderer(a.lat, a.lon, a.size, a.scale, a.frame_ms,
                 os.path.join(ROOT, "custom_components", "regenradar", "data"), a.cache,
                 compact=a.compact, theme=a.theme)
    if a.file:
        files = wn.load_files(a.file)
    else:
        res = wn.fetch_latest_cached(os.path.join(a.cache, "radar"))
        print(f"DWD: Produktzeit {time.strftime('%H:%M', time.gmtime(res.product_time))} UTC, neu: {res.changed}", file=sys.stderr)
        files = wn.load_files(tar=res.tar)
    i0, i1, j0, j1 = r.radar_window()
    frames = [wn.parse(n, d, i0, i1, j0, j1) for n, d in files.items()]
    t1 = time.time()
    static = r.static_layers()
    t2 = time.time()
    dyn = r.dynamic_layers(frames)
    t3 = time.time()
    os.makedirs(a.out, exist_ok=True)
    for name, svg in {**static, **dyn}.items():
        with open(os.path.join(a.out, f"{name}.svg"), "w", encoding="utf-8") as fh:
            fh.write(svg)
        print(f"{name}.svg: {len(svg.encode()) / 1e6:.2f} MB", file=sys.stderr)
    print(f"Daten {t1 - t0:.1f} s, feste Ebenen {t2 - t1:.1f} s, Regen {t3 - t2:.1f} s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
