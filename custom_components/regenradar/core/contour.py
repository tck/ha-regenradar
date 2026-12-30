"""Konturflächen aus einem Raster (Marching Squares), optimiert für reines Python.

contour_levels(grid, levels) liefert je Schwelle geschlossene Ringe um alle Bereiche
mit Wert >= Schwelle. Kanten werden linear zwischen Pixelmittelpunkten interpoliert;
Löcher sind eigene Ringe (mit fill-rule="evenodd" korrekt ausgespart).

Raster: grid[row][col], Zeile 0 = oben. Ergebnis-Koordinaten (x, y) = (Spalte, Zeile).
Werte None werden wie "sehr klein" behandelt.

Geschwindigkeit: Jede Zeile wird je Schwelle als Bitmaske (Python-int) dargestellt.
Nur Zellen, deren vier Ecken nicht gleich sind, werden einzeln betrachtet – das sind
nur die Randzellen der Flächen.
"""
from __future__ import annotations

from bisect import bisect_right

LOW = -1e9

Ring = list[tuple[float, float]]


def contour_levels(grid: list[list[float | None]], levels: list[float]) -> dict[float, list[Ring]]:
    rows = len(grid)
    cols = len(grid[0])
    C = cols + 2
    R = rows + 2
    levels = sorted(levels)
    # gepolstertes Raster
    g: list[list[float]] = [[LOW] * C]
    for row in grid:
        g.append([LOW] + [LOW if v is None else v for v in row] + [LOW])
    g.append([LOW] * C)
    # Klassenindex je Zelle (Anzahl Schwellen <= Wert) als Bytes, einmal für alle Schwellen
    qrows = [bytes(bisect_right(levels, v) for v in row) for row in g]

    out: dict[float, list[Ring]] = {}
    for li, level in enumerate(levels, start=1):
        table = bytes((49 if k >= li else 48) for k in range(256))  # '1' / '0'
        masks = [int(q.translate(table)[::-1], 2) for q in qrows]
        out[level] = _rings_for_level(g, masks, R, C, level)
    return out


def rings(grid: list[list[float | None]], level: float) -> list[Ring]:
    return contour_levels(grid, [level])[level]


def _rings_for_level(g: list[list[float]], masks: list[int], R: int, C: int, level: float) -> list[Ring]:
    nxt: dict[int, int] = {}
    pts: dict[int, tuple[float, float]] = {}
    cell_mask = (1 << (C - 1)) - 1

    def point(key: int) -> None:
        if key in pts:
            return
        base = key >> 1
        r, c = divmod(base, C)
        if key & 1 == 0:
            a = g[r][c]
            b = g[r][c + 1]
            pts[key] = (c + (level - a) / (b - a) - 1, r - 1)
        else:
            a = g[r][c]
            b = g[r + 1][c]
            pts[key] = (c - 1, r + (level - a) / (b - a) - 1)

    for r in range(R - 1):
        T = masks[r]
        Bm = masks[r + 1]
        d = ((T ^ (T >> 1)) | (Bm ^ (Bm >> 1)) | (T ^ Bm)) & cell_mask
        if not d:
            continue
        rowT = g[r]
        rowB = g[r + 1]
        while d:
            low = d & -d
            c = low.bit_length() - 1
            d ^= low
            tl = (T >> c) & 1
            tr = (T >> (c + 1)) & 1
            bl = (Bm >> c) & 1
            br = (Bm >> (c + 1)) & 1
            idx = (tl << 3) | (tr << 2) | (br << 1) | bl
            kT = 2 * (r * C + c)
            kB = 2 * ((r + 1) * C + c)
            kL = kT + 1
            kR = 2 * (r * C + c + 1) + 1
            # Innenseite rechts (Bildschirmkoordinaten)
            if idx == 1:
                segs = ((kL, kB),)
            elif idx == 2:
                segs = ((kB, kR),)
            elif idx == 3:
                segs = ((kL, kR),)
            elif idx == 4:
                segs = ((kR, kT),)
            elif idx == 6:
                segs = ((kB, kT),)
            elif idx == 7:
                segs = ((kL, kT),)
            elif idx == 8:
                segs = ((kT, kL),)
            elif idx == 9:
                segs = ((kT, kB),)
            elif idx == 11:
                segs = ((kT, kR),)
            elif idx == 12:
                segs = ((kR, kL),)
            elif idx == 13:
                segs = ((kR, kB),)
            elif idx == 14:
                segs = ((kB, kL),)
            else:  # Sattel 5 oder 10
                center_in = (rowT[c] + rowT[c + 1] + rowB[c + 1] + rowB[c]) / 4 >= level
                if idx == 5:  # BL + TR innen
                    segs = ((kL, kT), (kR, kB)) if center_in else ((kL, kB), (kR, kT))
                else:  # 10: TL + BR innen
                    segs = ((kT, kR), (kB, kL)) if center_in else ((kT, kL), (kB, kR))
            for s, e in segs:
                nxt[s] = e
                point(s)
                point(e)

    result: list[Ring] = []
    while nxt:
        start = next(iter(nxt))
        ring: Ring = []
        k = start
        while k in nxt:
            ring.append(pts[k])
            k = nxt.pop(k)
        if len(ring) >= 3:
            result.append(ring)
    return result


def area(ring: Ring) -> float:
    s = 0.0
    n = len(ring)
    j = n - 1
    for k in range(n):
        s += ring[j][0] * ring[k][1] - ring[k][0] * ring[j][1]
        j = k
    return abs(s / 2)


def simplify(pts: Ring, tol: float, closed: bool = True) -> Ring:
    """Douglas-Peucker; geschlossene Ringe werden am entferntesten Punkt geteilt."""
    n = len(pts)
    if n < 5 or tol <= 0:
        return pts
    if closed:
        x0, y0 = pts[0]
        far = max(range(1, n), key=lambda k: (pts[k][0] - x0) ** 2 + (pts[k][1] - y0) ** 2)
        a = _dp(pts[:far + 1], tol)
        b = _dp(pts[far:] + [pts[0]], tol)
        return a[:-1] + b[:-1]
    return _dp(pts, tol)


def _dp(pts: Ring, tol: float) -> Ring:
    n = len(pts)
    if n < 3:
        return pts
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    tol2 = tol * tol
    while stack:
        s, e = stack.pop()
        x1, y1 = pts[s]
        x2, y2 = pts[e]
        dx = x2 - x1
        dy = y2 - y1
        len2 = dx * dx + dy * dy
        mx = 0.0
        idx = -1
        for k in range(s + 1, e):
            px, py = pts[k]
            if len2 == 0:
                d = (px - x1) ** 2 + (py - y1) ** 2
            else:
                cr = dx * (y1 - py) - dy * (x1 - px)
                d = cr * cr / len2
            if d > mx:
                mx = d
                idx = k
        if idx >= 0 and mx > tol2:
            keep[idx] = True
            stack.append((s, idx))
            stack.append((idx, e))
    return [p for p, k in zip(pts, keep) if k]


def chaikin(pts: Ring, iterations: int = 2, closed: bool = True) -> Ring:
    """Chaikin-Glättung (rundet Ecken ab)."""
    for _ in range(iterations):
        n = len(pts)
        if n < 3:
            return pts
        out: Ring = [] if closed else [pts[0]]
        last = n if closed else n - 1
        for k in range(last):
            px, py = pts[k]
            qx, qy = pts[(k + 1) % n]
            out.append((0.75 * px + 0.25 * qx, 0.75 * py + 0.25 * qy))
            out.append((0.25 * px + 0.75 * qx, 0.25 * py + 0.75 * qy))
        if not closed:
            out.append(pts[-1])
        pts = out
    return pts


def path_data(rings_: list[Ring], transform, min_area: float = 0.0, tol: float = 0.0, smooth: int = 2) -> str:
    parts = []
    for ring in rings_:
        if min_area > 0 and area(ring) < min_area:
            continue
        ring = chaikin(simplify(ring, tol), smooth)
        parts.append(poly([transform(p) for p in ring], True))
    return "".join(parts)


def _num(v10: int) -> str:
    a = abs(v10)
    s = str(a // 10) + (f".{a % 10}" if a % 10 else "")
    return "-" + s if v10 < 0 else s


def poly(pts, closed: bool) -> str:
    """Punktliste -> kompakte Pfaddaten (relative Koordinaten, eine Nachkommastelle)."""
    s = []
    px = py = 0
    first = True
    for x, y in pts:
        ix = int(round(x * 10))
        iy = int(round(y * 10))
        if first:
            s.append(f"M{_num(ix)} {_num(iy)}")
            first = False
        else:
            dx = ix - px
            dy = iy - py
            if dx == 0 and dy == 0:
                continue
            s.append(f"l{_num(dx)} {_num(dy)}")
        px, py = ix, iy
    if first:
        return ""
    return "".join(s) + ("z" if closed else "")
