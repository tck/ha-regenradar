"""SVG-Erzeugung: Karte, Regenebenen (SMIL-Animation), Kopfzeile mit Regenstreifen, Legende.

Ausgabe in getrennten, deckungsgleichen Ebenen (gleiche Größe, transparenter Hintergrund
außer "unten"), damit die unveränderlichen Teile nicht bei jeder Aktualisierung neu
übertragen werden müssen:
  unten  – Hintergrund, Gelände, Grenzen, Gewässer, feste Kopfzeilentexte, Legende
  regen  – Regenflächen je Zeitschritt, Zeitangaben, Regenstreifen, Fehlgebiet-Hinweis
  oben   – Orte, Standortmarke, Entfernungsringe, Maßstab, Rahmen
  komplett – alles in einer Datei

Farbschema: Alle themenabhängigen Elemente tragen CSS-Klassen. Die hellen Farben stehen
als Attribute im SVG, das dunkle Schema überschreibt sie per <style> – fest ("dark") oder
abhängig von der Hell/Dunkel-Einstellung des Betrachters ("auto", prefers-color-scheme).
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import urllib.parse
from datetime import datetime, timedelta, timezone
from html import escape

from . import contour, http
from .projection import to_geo, to_grid
from .terrain import Terrain
from .wn import Frame

_LOGGER = logging.getLogger(__name__)

LEVELS: dict[int, str] = {
    1: "#a4fafc", 10: "#54cafc", 19: "#2caefc", 28: "#3432fc",
    37: "#9c329c", 46: "#9c02fc", 55: "#fc02fc", 65: "#fc0204",
}
# Höhenstufe -> (hell, dunkel)
TERRAIN_BANDS: dict[int, tuple[str, str]] = {
    100: ("#e4ecd6", "#283024"), 200: ("#e9efd4", "#2c3225"), 300: ("#eef0d1", "#303426"),
    400: ("#f1edcc", "#343527"), 500: ("#f1e7c4", "#383528"), 600: ("#efe0bb", "#3c3629"),
    800: ("#ead6af", "#41372a"), 1000: ("#e4cba3", "#46382b"), 1200: ("#ddc099", "#4b3a2d"),
    1500: ("#d5b58f", "#513d30"), 2000: ("#e4ddd6", "#5a5450"), 2500: ("#efecea", "#6a6663"),
    3000: ("#f9f9f9", "#7a7876"),
}
DARK_CSS = (
    ".bg{fill:#1c1c1e}.tx{fill:#e5e7eb}.mu{fill:#9ca3af}.fa{fill:#7c838f}"
    ".sb{fill:#2c2c2e}.ax{stroke:#6b7280}.axt{fill:#7c838f}.dry{fill:#4b5563}"
    ".an{fill:#34d399}.fc{fill:#fbbf24}"
    ".mb{fill:#252a21}.cl{stroke:#a89a80;stroke-opacity:.22}"
    ".st{stroke:#8f8597}.bh{stroke:#000;stroke-opacity:.45}.bd{stroke:#b8a6c0}"
    ".lk{fill:#1f3a52;stroke:#3d6d96}.rv{stroke:#3f7fb8}"
    ".ct{fill:#e5e7eb;stroke:#111318}"
    ".rg{stroke:#d1d5db}.rgt{fill:#d1d5db}.mh{stroke:#1c1c1e}"
    ".sbx{fill:#1c1c1e}.sbl{stroke:#e5e7eb}.fr{stroke:#4b5563}.rn{opacity:.85}"
    ".lb{stroke:#1c1c1e}"
    + "".join(f".t{k}{{fill:{dark}}}" for k, (_, dark) in enumerate(TERRAIN_BANDS.values()))
)
THEMES = ("auto", "light", "dark")


def _scoped_dark(scope: str) -> str:
    """DARK_CSS mit vorangestelltem Selektor (jede Regel hat genau einen Selektor)."""
    return "".join(f"{scope} {rule}}}" for rule in DARK_CSS.split("}") if rule)


MARGIN = 12
LAYOUT_FRAMES = 25  # Layout unabhängig von der tatsächlichen Bildanzahl (feste Ebenen)
MAP_CACHE_VERSION = "py2"
DAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
ATTRIBUTION = [
    "Quelle: Deutscher Wetterdienst (WN)",
    "Karte: Natural Earth, GeoNames (CC BY 4.0)",
    "© OpenStreetMap (ODbL)",
    "Höhen: Terrain Tiles (Mapzen/AWS)",
]
NODATA_LABEL = "keine Daten / keine Vorhersage möglich"
FONT = "Segoe UI, Helvetica, Arial, sans-serif"
COLOR_ANALYSIS = "#047857"
COLOR_FORECAST = "#b45309"


def esc(s: str) -> str:
    """Text für SVG/XML kodieren (&, <, >, ", ')."""
    return escape(s, quote=True)


def tw(s: str, fs: float, bold: bool = False) -> float:
    """Geschätzte Textbreite in Pixeln."""
    return len(s) * fs * (0.6 if bold else 0.55)


def wrap(parts: list[str], fs: float, max_w: float, sep: str = " · ") -> list[str]:
    lines: list[str] = []
    cur = ""
    for p in parts:
        trial = p if not cur else cur + sep + p
        if cur and tw(trial, fs) > max_w:
            lines.append(cur)
            cur = p
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def nice(x: float) -> float:
    best = 1.0
    for v in (1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 250, 500):
        if v <= x:
            best = float(v)
    return best


def fmt_num(v: float) -> str:
    return (f"{v:g}").replace(".", ",")


def rate(dbz: float) -> float:
    """Regenrate in mm/h (Marshall-Palmer Z = 200·R^1.6), unter 1 dBZ trocken."""
    return 0.0 if dbz < 1 else (10 ** (dbz / 10) / 200) ** (1 / 1.6)


def dbz_from_rate(r: float) -> float:
    return 10 * math.log10(200 * r ** 1.6)


def fmt_rate(r: float | None) -> str:
    if r is None:
        return "keine Daten"
    if r <= 0:
        return "trocken"
    if r < 0.1:
        return "< 0,1 mm/h"
    return (f"{r:.1f}" if r < 10 else f"{r:.0f}").replace(".", ",") + " mm/h"


def fmt_level_rate(dbz: int) -> str:
    """Regenrate einer Farbstufe für die Legende (0,04 · 0,2 · 2 · 27 …)."""
    r = rate(dbz)
    s = f"{r:.2f}" if r < 0.1 else (f"{r:.1f}" if r < 1 else f"{r:.0f}")
    return s.replace(".", ",")


def local_time(t: datetime) -> tuple[datetime, str]:
    """UTC -> deutsche Ortszeit (MEZ/MESZ nach EU-Regel), ohne Zeitzonendatenbank."""
    t = t.astimezone(timezone.utc)

    def last_sunday(year: int, month: int) -> datetime:
        d = datetime(year, month + 1, 1, 1, tzinfo=timezone.utc) - timedelta(days=1)
        return d - timedelta(days=(d.weekday() + 1) % 7)

    start = last_sunday(t.year, 3)
    end = last_sunday(t.year, 10)
    if start <= t < end:
        return t + timedelta(hours=2), "MESZ"
    return t + timedelta(hours=1), "MEZ"


class Renderer:
    def __init__(
        self,
        lat: float,
        lon: float,
        size_km: float = 120.0,
        scale: float = 6.0,
        frame_ms: int = 500,
        data_dir: str = ".",
        cache_dir: str = "./cache",
        *,
        compact: bool = False,
        theme: str = "light",
    ) -> None:
        if theme not in THEMES:
            raise ValueError(f"Unbekanntes Farbschema {theme!r}")
        self.lat = lat
        self.lon = lon
        self.size = float(size_km)
        self.scale = float(scale)
        self.frame_ms = int(frame_ms)
        self.data_dir = data_dir
        self.cache_dir = cache_dir
        self.compact = compact
        self.theme = theme
        ic, jc = to_grid(lat, lon)
        self.imin = ic - self.size / 2
        self.jmin = jc - self.size / 2
        self.px = int(round(self.size * self.scale))
        self.hl = self._header_compact() if compact else self._header_layout(LAYOUT_FRAMES)
        self.head = self.hl["height"]
        self.legend_h = self._legend(0, None)[1]
        self.W = self.px
        self.H = self.head + self.px + self.legend_h

    # ------------------------------------------------------------ Geometrie

    def radar_window(self) -> tuple[int, int, int, int]:
        i0 = math.floor(self.imin) - 2
        j0 = math.floor(self.jmin) - 2
        i1 = math.ceil(self.imin + self.size) + 2
        j1 = math.ceil(self.jmin + self.size) + 2
        return i0, i1, j0, j1

    def xy(self, i: float, j: float) -> tuple[float, float]:
        return (i - self.imin) * self.scale, (j - self.jmin) * self.scale

    def geo_xy(self, lat: float, lon: float) -> tuple[float, float]:
        return self.xy(*to_grid(lat, lon))

    def font_factor(self) -> float:
        return max(0.8, min(1.0, self.px / 560))

    def scale_bar_km(self) -> float:
        return nice(self.size / 6)

    def fmt_coord(self) -> str:
        return "{:.4f}° {}, {:.4f}° {}".format(
            abs(self.lat), "N" if self.lat >= 0 else "S", abs(self.lon), "O" if self.lon >= 0 else "W"
        )

    # ------------------------------------------------------------ Karte (zwischengespeichert)

    def map_layers(self) -> dict[str, str]:
        key = f"{self.lat:.4f}_{self.lon:.4f}_{self.size:g}_{self.scale:g}_{MAP_CACHE_VERSION}"
        path = os.path.join(self.cache_dir, "maps", key + ".json")
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        with open(os.path.join(self.data_dir, "basemap.json"), encoding="utf-8") as fh:
            base = json.load(fh)
        layers = {
            "below": self._terrain_layer() + self._border_layer(base) + self._water_layer(base),
            "above": self._city_layer(base),
        }
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(layers, fh)
        os.replace(path + ".tmp", path)
        return layers

    def _terrain_layer(self) -> str:
        step = 0.5
        margin = 1.0
        n = math.ceil((self.size + 2 * margin) / step) + 1
        i0 = self.imin - margin
        j0 = self.jmin - margin
        dem = Terrain(os.path.join(self.cache_dir, "terrain")).grid(i0, j0, n, step)

        def tf(p):
            return self.xy(i0 + p[0] * step, j0 + p[1] * step)

        bands = contour.contour_levels(dem, list(TERRAIN_BANDS))
        s = [f'<g id="gelaende"><rect class="mb" width="{self.px}" height="{self.px}" fill="#dfe8d4"/>']
        lines = []
        for k, (h, (color, _)) in enumerate(TERRAIN_BANDS.items()):
            rings = bands[h]
            if not rings:
                continue
            d = contour.path_data(rings, tf, 0.5, 0.3, 2)
            if not d:
                continue
            s.append(f'<path class="t{k}" fill="{color}" fill-rule="evenodd" d="{d}"/>')
            w = 0.7 if h % 500 == 0 else 0.4
            lines.append(f'<path stroke-width="{w}" d="{d}"/>')
        s.append('<g class="cl" fill="none" stroke="#a8977a" stroke-opacity="0.45">' + "".join(lines) + "</g></g>")
        return "".join(s)

    def _clip_line(self, coords, pad: float = 10) -> list[list[tuple[float, float]]]:
        pts = [self.geo_xy(c[1], c[0]) for c in coords]
        lo, hi = -pad, self.px + pad

        def inside(p):
            return lo <= p[0] <= hi and lo <= p[1] <= hi

        parts, cur = [], []
        n = len(pts)
        for k in range(n):
            if inside(pts[k]) or (k > 0 and inside(pts[k - 1])) or (k + 1 < n and inside(pts[k + 1])):
                cur.append(pts[k])
            elif cur:
                if len(cur) > 1:
                    parts.append(cur)
                cur = []
        if len(cur) > 1:
            parts.append(cur)
        return parts

    def _osm_rivers(self):
        """Flüsse (waterway=river) aus OpenStreetMap über Overpass; None bei Fehler."""
        corners = [to_geo(self.imin + a * self.size, self.jmin + b * self.size) for a, b in ((0, 0), (1, 0), (0, 1), (1, 1))]
        lats = [c[0] for c in corners]
        lons = [c[1] for c in corners]
        bbox = f"{min(lats) - 0.05:.4f},{min(lons) - 0.05:.4f},{max(lats) + 0.05:.4f},{max(lons) + 0.05:.4f}"
        path = os.path.join(self.cache_dir, "osm", "rivers_" + hashlib.md5(bbox.encode()).hexdigest() + ".json")
        if not os.path.isfile(path):
            query = f'[out:json][timeout:90];way["waterway"="river"]({bbox});out geom;'
            try:
                data = json.loads(http.get("https://overpass-api.de/api/interpreter?data=" + urllib.parse.quote(query), 120))
            except (http.HttpError, ValueError) as err:
                _LOGGER.warning("OSM-Flüsse nicht verfügbar (%s), nutze Natural Earth", err)
                return None
            lines = []
            for el in data.get("elements", []):
                geom = el.get("geometry")
                if not geom:
                    continue
                lines.append({
                    "n": str(el.get("tags", {}).get("name", "")),
                    "c": [[round(g["lon"], 5), round(g["lat"], 5)] for g in geom],
                })
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(lines, fh)
            os.replace(path + ".tmp", path)
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def _water_layer(self, base: dict) -> str:
        lakes = []
        for poly in base["lakes"]:
            d = ""
            for ring in poly:
                pts = [self.geo_xy(c[1], c[0]) for c in ring]
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                if max(xs) < 0 or min(xs) > self.px or max(ys) < 0 or min(ys) > self.px:
                    continue
                d += contour.poly(pts, True)
            if d:
                lakes.append(f'<path d="{d}"/>')
        s = ['<g id="gewaesser"><g class="lk" fill="#b3d3ec" stroke="#6fa6d6" stroke-width="0.6" fill-rule="evenodd">'
             + "".join(lakes) + "</g>"]
        by_width: dict[str, list[str]] = {}
        osm = self._osm_rivers()
        rivers = base["rivers"]
        if osm is not None:
            parts = []
            length: dict[str, float] = {}
            for idx, river in enumerate(osm):
                name = river["n"] or f"__{idx}"
                for part in self._clip_line(river["c"]):
                    parts.append((name, part))
                    length[name] = length.get(name, 0.0) + sum(
                        math.hypot(part[k][0] - part[k - 1][0], part[k][1] - part[k - 1][1]) for k in range(1, len(part))
                    )
            for name, part in parts:
                km = length[name] / self.scale
                w = "2.2" if km > 80 else ("1.4" if km > 30 else "0.9")
                by_width.setdefault(w, []).append(contour.poly(contour.simplify(part, 0.4, False), False))
            rivers = []
        for r in rivers:
            w = "1.8" if r["r"] <= 6 else ("1.2" if r["r"] <= 8 else "0.8")
            for part in self._clip_line(r["c"]):
                by_width.setdefault(w, []).append(contour.poly(contour.chaikin(part, 1, False), False))
        for w, ds in by_width.items():
            s.append(f'<path class="rv" fill="none" stroke="#5b9bd5" stroke-width="{w}" stroke-linejoin="round" '
                     f'stroke-linecap="round" d="{"".join(ds)}"/>')
        return "".join(s) + "</g>"

    def _border_layer(self, base: dict) -> str:
        states = "".join(contour.poly(p, False) for l in base["states"] for p in self._clip_line(l))
        borders = "".join(contour.poly(p, False) for l in base["borders"] for p in self._clip_line(l))
        s = ['<g id="grenzen" fill="none" stroke-linejoin="round">']
        if states:
            s.append(f'<path class="st" stroke="#8a7d8f" stroke-width="0.8" stroke-dasharray="5 3" d="{states}"/>')
        if borders:
            s.append(f'<path class="bh" stroke="#ffffff" stroke-opacity="0.7" stroke-width="3.5" d="{borders}"/>')
            s.append(f'<path class="bd" stroke="#6b5873" stroke-width="1.4" stroke-dasharray="8 3 2 3" d="{borders}"/>')
        return "".join(s) + "</g>"

    def _city_layer(self, base: dict) -> str:
        out = []
        count = 0
        c = self.px / 2
        boxes = [
            (c - 10, c - 10, c + 10, c + 10),  # Standortmarke
            (self.px - 30 - max(40, self.scale_bar_km() * self.scale), self.px - 34, self.px, self.px),  # Maßstab
        ]
        limit = max(8, int(self.px * self.px / 16000))
        for name, la, lo, pop in base["cities"]:
            if count >= limit:
                break
            x, y = self.geo_xy(la, lo)
            if x < 8 or y < 14 or x > self.px - 8 or y > self.px - 8:
                continue
            big = pop >= 100000
            fs = 15 if pop >= 500000 else (13 if big else (11 if pop >= 20000 else 10))
            w = len(name) * fs * 0.56
            r = 3.2 if big else 2.2
            ty = y + fs * 0.32
            cand = [
                (x + r + 3, y - fs * 0.75, x + r + 3 + w, y + fs * 0.3, "start", x + r + 3, ty),
                (x - r - 3 - w, y - fs * 0.75, x - r - 3, y + fs * 0.3, "end", x - r - 3, ty),
                (x - w / 2, y - 12 - fs, x + w / 2, y - 10, "middle", x, y - 12),
                (x - w / 2, y + 10, x + w / 2, y + 12 + fs, "middle", x, y + 10 + fs * 0.85),
            ]
            ok = None
            for b in cand:
                if b[0] < 2 or b[2] > self.px - 2:
                    continue
                if not any(b[0] < o[2] and b[2] > o[0] and b[1] < o[3] and b[3] > o[1] for o in boxes):
                    ok = b
                    break
            if not ok:
                continue
            boxes.append(ok[:4])
            boxes.append((x - r - 1, y - r - 1, x + r + 1, y + r + 1))
            count += 1
            if math.hypot(x - c, y - c) > 9:
                out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}"/>')
            anchor = f' text-anchor="{ok[4]}"' if ok[4] != "start" else ""
            weight = ' font-weight="600"' if big else ""
            out.append(f'<text x="{ok[5]:.1f}" y="{ok[6]:.1f}" font-size="{fs}"{anchor}{weight}>{esc(name)}</text>')
        return ('<g id="orte" class="ct" fill="#2b2b33" stroke="#ffffff" stroke-width="2.6" stroke-linejoin="round" '
                'paint-order="stroke">' + "".join(out) + "</g>")

    # ------------------------------------------------------------ Radar

    def _frame_layer(self, grid, ci0: int, cj0: int) -> str:
        def tf(p):
            return self.xy(ci0 + p[0], cj0 + p[1])

        has_nodata = any(v is None for row in grid for v in row)
        s = []
        if has_nodata:
            mask = [[1.0 if v is None else 0.0 for v in row] for row in grid]
            d = contour.path_data(contour.rings(mask, 0.5), tf, 0, 0.3, 2)
            if d:
                s.append(f'<path fill="url(#keineDaten)" fill-rule="evenodd" d="{d}"/>')
        rain = [[-50.0 if v is None else v for v in row] for row in grid]
        all_rings = contour.contour_levels(rain, [float(k) for k in LEVELS])
        g = []
        for dbz, color in LEVELS.items():
            rings = all_rings[float(dbz)]
            if not rings:
                continue
            d = contour.path_data(rings, tf, 0.12, 0.25, 2)
            if d:
                g.append(f'<path fill="{color}" fill-rule="evenodd" d="{d}"/>')
        if g:
            s.append('<g class="rn" opacity="0.78">' + "".join(g) + "</g>")
        return "".join(s)

    def _any_nodata_visible(self, frames: list[Frame], ci0: int, cj0: int) -> bool:
        c0 = max(0, math.floor(self.imin) - ci0)
        c1 = math.ceil(self.imin + self.size) - ci0
        r0 = max(0, math.floor(self.jmin) - cj0)
        r1 = math.ceil(self.jmin + self.size) - cj0
        for f in frames:
            for row in f.grid[r0:r1 + 1]:
                if any(v is None for v in row[c0:c1 + 1]):
                    return True
        return False

    def location_rates(self, frames: list[Frame], ci0: int, cj0: int) -> list[float | None]:
        """Mittlere Regenrate (mm/h) im 3×3-km-Feld um den Standort; None = keine Daten."""
        ic, jc = to_grid(self.lat, self.lon)
        c = int(round(ic)) - ci0
        r = int(round(jc)) - cj0
        out: list[float | None] = []
        for f in frames:
            g = f.grid
            if g[r][c] is None:
                out.append(None)
                continue
            vals = [g[r + dr][c + dc] for dr in (-1, 0, 1) for dc in (-1, 0, 1)]
            vals = [rate(v) for v in vals if v is not None]
            out.append(sum(vals) / len(vals))
        return out

    @staticmethod
    def sum_text(rates: list[float | None], frames: list[Frame]) -> str:
        total = 0.0
        gap = False
        for k in range(1, len(rates)):
            a, b = rates[k - 1], rates[k]
            if a is None or b is None:
                gap = True
                continue
            total += (a + b) / 2 * (frames[k].forecast - frames[k - 1].forecast) / 60
        hours = frames[-1].forecast / 60
        label = f"Summe {fmt_num(round(hours, 1))} h"
        if total < 0.05 and not gap:
            return f"{label}: trocken"
        mm = "0" if total < 0.05 else (f"{total:.1f}" if total < 10 else f"{total:.0f}").replace(".", ",")
        return f"{label} {'≥' if gap else '≈'} {mm} mm"

    # ------------------------------------------------------------ Layout

    def _header_layout(self, n: int) -> dict:
        """Ausführliche Kopfzeile: Titel links, Zeit und Regenstreifen rechts."""
        W, M, f = self.px, MARGIN, self.font_factor()
        L: dict = {"titleFs": 15 * f, "subFs": 11 * f, "timeFs": 15 * f, "kindFs": 10.5 * f,
                   "infoFs": 9.5 * f, "chartH": round(26 * f), "longTime": True}
        sub_parts = [self.fmt_coord(), f"{self.size:g} × {self.size:g} km", "Radarkomposit + Nowcast (DWD WN)"]
        time_w = tw("Mi 29.12.2026 21:15 MESZ", L["timeFs"], True)
        kind_w = tw("Vorhersage +120 min", L["kindFs"])
        title_w = tw("Regenradar", L["titleFs"], True)
        info_w = tw("Standort: 100 mm/h", L["infoFs"], True) + 12 + tw("Summe 2 h ≥ 99,9 mm", L["infoFs"])
        right_w = max(time_w, kind_w, n * 8, info_w)
        left_max = W - 2 * M - right_w - 20
        L["titleY"] = 6 + L["titleFs"]
        line_h = L["subFs"] * 1.3
        if left_max >= max(title_w, 150):
            L["sub"] = wrap(sub_parts, L["subFs"], left_max)
            L["subY"] = L["titleY"] + 4 + line_h
            L["timeAnchor"] = L["kindAnchor"] = "end"
            L["timeX"] = L["kindX"] = W - M
            L["timeY"] = L["titleY"]
            L["kindY"] = L["timeY"] + L["kindFs"] * 1.3
            L["chartX"] = W - M - right_w
            L["chartW"] = right_w
            sub_bottom = L["subY"] + (len(L["sub"]) - 1) * line_h
        else:
            L["sub"] = wrap(sub_parts, L["subFs"], W - 2 * M)
            L["subY"] = L["titleY"] + 4 + line_h
            last_sub = L["subY"] + (len(L["sub"]) - 1) * line_h
            L["timeAnchor"] = L["kindAnchor"] = "start"
            L["timeX"] = L["kindX"] = M
            L["timeY"] = last_sub + 8 + L["timeFs"]
            L["kindY"] = L["timeY"] + L["kindFs"] * 1.35
            L["chartX"] = M
            L["chartW"] = W - 2 * M
            sub_bottom = 0
        L["chartTop"] = L["kindY"] + 7
        L["chartBot"] = L["chartTop"] + L["chartH"]
        L["infoY"] = L["chartBot"] + L["infoFs"] * 1.35
        L["sumAnchorEnd"] = info_w <= L["chartW"]
        L["sumY"] = L["infoY"] if L["sumAnchorEnd"] else L["infoY"] + L["infoFs"] * 1.3
        L["height"] = int(math.ceil(max(sub_bottom, L["sumY"]) + 9))
        return L

    def _header_compact(self) -> dict:
        """Kompakte Kopfzeile: Uhrzeit links, Analyse/Vorhersage rechts in einer Zeile,
        darunter der Regenstreifen über die ganze Breite und die Standortwerte."""
        W, M, f = self.px, MARGIN, self.font_factor()
        L: dict = {"timeFs": 17 * f, "kindFs": 13 * f, "infoFs": 12 * f, "chartH": round(30 * f),
                   "longTime": False, "sub": []}
        L["timeX"] = M
        L["kindX"] = W - M
        L["timeAnchor"] = "start"
        L["kindAnchor"] = "end"
        L["timeY"] = L["kindY"] = 6 + L["timeFs"]
        L["chartX"] = M
        L["chartW"] = W - 2 * M
        L["chartTop"] = L["timeY"] + 8
        L["chartBot"] = L["chartTop"] + L["chartH"]
        L["infoY"] = L["chartBot"] + L["infoFs"] * 1.4
        info_w = tw("Standort: < 0,1 mm/h", L["infoFs"], True) + 16 + tw("Summe 2 h ≥ 99,9 mm", L["infoFs"])
        L["sumAnchorEnd"] = info_w <= L["chartW"]
        L["sumY"] = L["infoY"] if L["sumAnchorEnd"] else L["infoY"] + L["infoFs"] * 1.3
        L["height"] = int(math.ceil(L["sumY"] + 8))
        return L

    def _legend(self, top: float, part: str | None) -> tuple[str, int]:
        """Legende. part=None: nur Höhe; 'static': feste Teile; 'nodata': nur Fehlgebiet-Eintrag.

        Der Platz für den Fehlgebiet-Eintrag ist immer reserviert, damit die feste Ebene
        nicht von den Radardaten abhängt.
        """
        M, f = MARGIN, self.font_factor()
        avail = self.px - 2 * M
        fs_n, fs_a = 9 * f, 8.5 * f
        s: list[str] = []
        if self.compact:
            # nur Farbbalken mit Regenrate, ohne Überschrift und Reflektivität
            fs1 = 10.5 * f
            box_h = 8
            y = 10.0
            need = tw("≥ 0,04 mm/h", fs1) + 6
            labels = [(f"≥ {fmt_level_rate(dbz)} mm/h", None) for dbz in LEVELS]
            row_h = box_h + 1.3 * fs1 + 8
        else:
            fs_t, fs1, fs2 = 11 * f, 10 * f, 9.5 * f
            box_h = 14
            title = "Niederschlagsintensität (Radarreflektivität)"
            if tw(title, fs_t, True) > avail:
                title = "Niederschlagsintensität"
            y = 12 + fs_t
            s.append(f'<text class="tx" x="0" y="{y:.1f}" font-size="{fs_t:.1f}" font-weight="600" fill="#1f2937">{esc(title)}</text>')
            y += 7
            need = max(tw("≥ 65 dBZ", fs1), tw("≈ 0,04 mm/h", fs2)) + 6
            labels = [(f"≥ {dbz} dBZ", f"≈ {fmt_level_rate(dbz)} mm/h") for dbz in LEVELS]
            row_h = box_h + 2.4 * fs1 + 8
        cols = 2
        for cc in (8, 4, 2):
            if avail / cc >= need:
                cols = cc
                break
        box_w = avail / cols
        for k, ((label1, label2), color) in enumerate(zip(labels, LEVELS.values())):
            x = (k % cols) * box_w
            by = y + (k // cols) * row_h
            s.append(f'<rect class="lb" x="{x:.1f}" y="{by:.1f}" width="{box_w:.1f}" height="{box_h}" fill="{color}" fill-opacity="0.78" stroke="#ffffff"/>')
            s.append(f'<text class="tx" x="{x + 2:.1f}" y="{by + box_h + 1.2 * fs1:.1f}" font-size="{fs1:.1f}" fill="#1f2937">{esc(label1)}</text>')
            if label2:
                s.append(f'<text class="mu" x="{x + 2:.1f}" y="{by + box_h + 1.2 * fs1 + 1.25 * fs2:.1f}" font-size="{fs2:.1f}" fill="#6b7280">{esc(label2)}</text>')
        y += math.ceil(len(LEVELS) / cols) * row_h - 2
        nodata = (f'<rect x="0" y="{y:.1f}" width="10" height="10" fill="url(#keineDaten)"/>'
                  f'<text class="mu" x="14" y="{y + 9:.1f}" font-size="{fs_n:.1f}" fill="#6b7280">{esc(NODATA_LABEL)}</text>')
        beside_w = avail - 14 - tw(NODATA_LABEL, fs_n) - 16
        one = " · ".join(ATTRIBUTION)
        if tw(one, fs_a) <= beside_w:
            s.append(f'<text class="fa" x="{avail:.1f}" y="{y + 9:.1f}" font-size="{fs_a:.1f}" text-anchor="end" fill="#9ca3af">{esc(one)}</text>')
            y += 10
        else:
            y += 10
            for line in wrap(ATTRIBUTION, fs_a, avail):
                y += fs_a * 1.35
                s.append(f'<text class="fa" x="0" y="{y:.1f}" font-size="{fs_a:.1f}" fill="#9ca3af">{esc(line)}</text>')
        height = int(math.ceil(y + 10))
        body = nodata if part == "nodata" else "".join(s)
        return f'<g transform="translate({M} {top:.1f})">{body}</g>', height

    # ------------------------------------------------------------ Animation

    def _anim(self, k: int, n: int) -> str:
        slots = n + 3  # letztes Bild etwas länger stehen lassen
        dur = slots * self.frame_ms / 1000
        a = k / slots
        b = 1.0 if k == n - 1 else (k + 1) / slots
        if k == 0:
            values, times = "visible;hidden", f"0;{b:.5f}"
        elif b >= 1.0:
            values, times = "hidden;visible", f"0;{a:.5f}"
        else:
            values, times = "hidden;visible;hidden", f"0;{a:.5f};{b:.5f}"
        return (f'<animate attributeName="visibility" values="{values}" keyTimes="{times}" dur="{dur:g}s" '
                f'calcMode="discrete" repeatCount="indefinite"/>')

    def _vis(self, k: int) -> str:
        return "visible" if k == 0 else "hidden"

    # ------------------------------------------------------------ Ebenen (Fragmente)

    def _frag_unten(self) -> tuple[str, str]:
        hl, M, W = self.hl, MARGIN, self.W
        defs = f'<clipPath id="karteU"><rect width="{W}" height="{self.px}"/></clipPath>'
        body = [f'<rect class="bg" width="{W}" height="{self.H}" fill="#ffffff"/>',
                f'<g transform="translate(0 {self.head})" clip-path="url(#karteU)">{self.map_layers()["below"]}</g>']
        if not self.compact:
            body.append(f'<text class="tx" x="{M}" y="{hl["titleY"]:.1f}" font-size="{hl["titleFs"]:.1f}" font-weight="700" fill="#1f2937">Regenradar</text>')
            for k, line in enumerate(hl["sub"]):
                body.append(f'<text class="mu" x="{M}" y="{hl["subY"] + k * hl["subFs"] * 1.3:.1f}" font-size="{hl["subFs"]:.1f}" fill="#6b7280">{esc(line)}</text>')
        body.append(self._legend(self.head + self.px, "static")[0])
        return defs, "".join(body)

    def _frag_oben(self) -> tuple[str, str]:
        defs = f'<clipPath id="karteO"><rect width="{self.W}" height="{self.px}"/></clipPath>'
        body = (f'<g transform="translate(0 {self.head})" clip-path="url(#karteO)">{self._overlay()}{self.map_layers()["above"]}</g>'
                f'<rect class="fr" y="{self.head}" width="{self.W}" height="{self.px}" fill="none" stroke="#9aa0a6" stroke-width="1"/>')
        return defs, body

    def _frag_regen(self, frames: list[Frame]) -> tuple[str, str]:
        ci0, _, cj0, _ = self.radar_window()
        hl, n = self.hl, len(frames)
        defs = (f'<clipPath id="karteR"><rect width="{self.W}" height="{self.px}"/></clipPath>'
                '<pattern id="keineDaten" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
                '<rect width="8" height="8" fill="#888" fill-opacity="0.25"/>'
                '<line x1="0" y1="0" x2="0" y2="8" stroke="#666" stroke-width="2" stroke-opacity="0.5"/></pattern>')
        body = [f'<g transform="translate(0 {self.head})" clip-path="url(#karteR)">']
        for k, f in enumerate(frames):
            body.append(f'<g visibility="{self._vis(k)}">{self._anim(k, n)}{self._frame_layer(f.grid, ci0, cj0)}</g>')
        body.append("</g>")

        # Regenstreifen
        rates = self.location_rates(frames, ci0, cj0)
        tick = hl["chartW"] / n
        for k, f in enumerate(frames):
            cls, color = ("an", COLOR_ANALYSIS) if f.forecast == 0 else ("fc", COLOR_FORECAST)
            x = hl["chartX"] + k * tick
            body.append(
                f'<g visibility="{self._vis(k)}">{self._anim(k, n)}'
                f'<rect class="{cls}" x="{x:.1f}" y="{hl["chartTop"]:.1f}" width="{tick:.1f}" height="{hl["chartH"]:.1f}" fill="{color}" fill-opacity="0.18"/>'
                f'<rect class="{cls}" x="{x:.1f}" y="{hl["chartBot"]:.1f}" width="{tick:.1f}" height="3" fill="{color}"/></g>'
            )
        body.append(self._rain_bars(rates, frames, tick))
        if hl["sumAnchorEnd"]:
            sx = f' x="{hl["chartX"] + hl["chartW"]:.1f}" text-anchor="end"'
        else:
            sx = f' x="{hl["chartX"]:.1f}"'
        body.append(f'<text class="mu"{sx} y="{hl["sumY"]:.1f}" font-size="{hl["infoFs"]:.1f}" fill="#4b5563">{esc(self.sum_text(rates, frames))}</text>')

        # Zeitangaben
        t_anchor = ' text-anchor="end"' if hl["timeAnchor"] == "end" else ""
        k_anchor = ' text-anchor="end"' if hl["kindAnchor"] == "end" else ""
        for k, f in enumerate(frames):
            lt, zone = local_time(f.time + timedelta(minutes=f.forecast))
            if hl["longTime"]:
                label = f"{DAYS[lt.weekday()]} {lt:%d.%m.%Y %H:%M} {zone}"
            else:
                label = f"{lt:%H:%M} {zone}"
            kind = "Analyse" if f.forecast == 0 else f"Vorhersage +{f.forecast} min"
            cls, color = ("an", COLOR_ANALYSIS) if f.forecast == 0 else ("fc", COLOR_FORECAST)
            body.append(
                f'<g visibility="{self._vis(k)}">{self._anim(k, n)}'
                f'<text class="tx" x="{hl["timeX"]:.1f}" y="{hl["timeY"]:.1f}" font-size="{hl["timeFs"]:.1f}" font-weight="600"{t_anchor} fill="#1f2937">{esc(label)}</text>'
                f'<text class="{cls}" x="{hl["kindX"]:.1f}" y="{hl["kindY"]:.1f}" font-size="{hl["kindFs"]:.1f}"{k_anchor} fill="{color}">{esc(kind)}</text>'
                f'<text class="tx" x="{hl["chartX"]:.1f}" y="{hl["infoY"]:.1f}" font-size="{hl["infoFs"]:.1f}" font-weight="600" fill="#1f2937">Standort: {esc(fmt_rate(rates[k]))}</text></g>'
            )
        if self._any_nodata_visible(frames, ci0, cj0):
            body.append(self._legend(self.head + self.px, "nodata")[0])
        return defs, "".join(body)

    def _rain_bars(self, rates: list[float | None], frames: list[Frame], t: float) -> str:
        hl = self.hl
        x0, top, bot, H = hl["chartX"], hl["chartTop"], hl["chartBot"], hl["chartH"]
        gap = 1.5 if t > 5 else 0.5
        lab_fs = 7.5 * hl["infoFs"] / 9.5
        s = ['<g id="regenstreifen">',
             f'<rect class="sb" x="{x0:.1f}" y="{top:.1f}" width="{hl["chartW"]:.1f}" height="{H:.1f}" fill="#f3f4f6"/>']
        for k, f in enumerate(frames):
            if k > 0 and f.forecast % 60 == 0:
                x = x0 + k * t
                s.append(f'<line class="ax" x1="{x:.1f}" y1="{top:.1f}" x2="{x:.1f}" y2="{bot:.1f}" stroke="#9ca3af" stroke-width="0.6" stroke-dasharray="2 2"/>')
                s.append(f'<text class="axt" x="{x + 2:.1f}" y="{top + 8 * hl["infoFs"] / 9.5:.1f}" font-size="{lab_fs:.1f}" fill="#9ca3af">+{f.forecast // 60} h</text>')
        levels = list(LEVELS)
        for k, r in enumerate(rates):
            x = x0 + k * t + gap / 2
            w = max(1.0, t - gap)
            if r is None:
                s.append(f'<rect x="{x:.1f}" y="{top:.1f}" width="{w:.1f}" height="{H:.1f}" fill="url(#keineDaten)"/>')
                continue
            if r <= 0:
                s.append(f'<rect class="dry" x="{x:.1f}" y="{bot - 1.5:.1f}" width="{w:.1f}" height="1.5" fill="#d1d5db"/>')
                continue
            frac = math.log10(r / 0.04) / math.log10(100 / 0.04)
            h = max(2.5, min(1.0, max(0.0, frac)) * H)
            dbz = dbz_from_rate(r)
            color = LEVELS[levels[0]]
            for lv in levels:
                if dbz >= lv:
                    color = LEVELS[lv]
            s.append(f'<rect x="{x:.1f}" y="{bot - h:.1f}" width="{w:.1f}" height="{h:.1f}" rx="0.8" fill="{color}"/>')
        s.append(f'<line class="ax" x1="{x0:.1f}" y1="{bot:.1f}" x2="{x0 + hl["chartW"]:.1f}" y2="{bot:.1f}" stroke="#9ca3af" stroke-width="0.8"/>')
        return "".join(s) + "</g>"

    def _overlay(self) -> str:
        c = self.px / 2
        s = ['<g id="standort" fill="none">']
        step = nice(self.size * 0.21)
        km = step
        while km <= self.size / 2 * 0.95:
            r = km * self.scale
            s.append(f'<circle class="rg" cx="{c:.1f}" cy="{c:.1f}" r="{r:.1f}" stroke="#374151" stroke-opacity="0.35" stroke-width="0.8" stroke-dasharray="3 4"/>')
            s.append(f'<text class="rgt" x="{c + 3:.1f}" y="{c - r - 3:.1f}" font-size="9" fill="#374151" fill-opacity="0.7" stroke="none">{fmt_num(km)} km</text>')
            km += step
        s.append(f'<circle class="mh" cx="{c:.1f}" cy="{c:.1f}" r="7" stroke="#ffffff" stroke-width="4"/>')
        s.append(f'<circle cx="{c:.1f}" cy="{c:.1f}" r="7" stroke="#dc2626" stroke-width="2"/>')
        s.append(f'<circle cx="{c:.1f}" cy="{c:.1f}" r="2" fill="#dc2626" stroke="none"/></g>')
        km = self.scale_bar_km()
        length = km * self.scale
        label = f"{fmt_num(km)} km"
        box_w = max(length, tw(label, 10)) + 16
        x = self.px - 6 - box_w / 2 - length / 2
        y = self.px - 16
        s.append(f'<g id="massstab"><rect class="sbx" x="{self.px - 6 - box_w:.1f}" y="{y - 14:.1f}" width="{box_w:.1f}" height="22" rx="3" fill="#ffffff" fill-opacity="0.8"/>')
        s.append(f'<path class="sbl" d="M{x:.1f} {y:.1f}v4h{length:.1f}v-4" fill="none" stroke="#1f2937" stroke-width="1.5"/>')
        s.append(f'<text class="tx" x="{x + length / 2:.1f}" y="{y - 3:.1f}" font-size="10" text-anchor="middle" fill="#1f2937">{esc(label)}</text></g>')
        return "".join(s)

    # ------------------------------------------------------------ Dokumente

    def _style(self) -> str:
        if self.theme == "dark":
            return f"<style>{DARK_CSS}</style>"
        if self.theme == "auto":
            # Die Adresse kann das Schema vorgeben: ...svg#dark bzw. ...svg#light (die
            # Dashboard-Karte folgt so dem HA-Design). Ohne Fragment gilt die
            # Browser-/Systemeinstellung.
            return (f"<style>{_scoped_dark('#dark:target')}"
                    f"@media (prefers-color-scheme: dark){{{_scoped_dark('#light:not(:target) #dark')}}}"
                    "</style>")
        return ""

    def _doc(self, defs: str, body: str) -> str:
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.W}" height="{self.H}" '
                f'viewBox="0 0 {self.W} {self.H}" font-family="{FONT}">'
                f'<title>Regenradar</title>{self._style()}'
                f'<g id="light"><g id="dark"><defs>{defs}</defs>{body}</g></g></svg>')

    def static_layers(self) -> dict[str, str]:
        """Feste Ebenen 'unten' und 'oben' (ändern sich nur mit Standort/Größe/Maßstab/Schema)."""
        return {"unten": self._doc(*self._frag_unten()), "oben": self._doc(*self._frag_oben())}

    def dynamic_layers(self, frames: list[Frame]) -> dict[str, str]:
        """Regenebene und Gesamtbild für ein Produkt."""
        frames = sorted(frames, key=lambda f: f.forecast)
        du, bu = self._frag_unten()
        dr, br = self._frag_regen(frames)
        do, bo = self._frag_oben()
        return {"regen": self._doc(dr, br), "komplett": self._doc(du + dr + do, bu + br + bo)}
