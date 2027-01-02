"""Tests der Kernbibliothek (Konturen, Zeit, SVG-Ebenen) mit künstlichen Radardaten."""
from __future__ import annotations

import xml.dom.minidom
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from custom_components.regenradar.core import contour
from custom_components.regenradar.core.render import DARK_CSS, Renderer, esc, local_time
from custom_components.regenradar.core.wn import Frame


def test_contour_square_with_hole() -> None:
    grid = [[0.0] * 7 for _ in range(7)]
    for r in range(1, 6):
        for c in range(1, 6):
            grid[r][c] = 10.0
    grid[3][3] = 0.0
    rings = contour.rings(grid, 5.0)
    assert len(rings) == 2  # Außenrand + Loch
    areas = sorted(contour.area(r) for r in rings)
    assert areas[0] < 1.5 < 15 < areas[1]


def test_local_time_dst() -> None:
    assert local_time(datetime(2026, 3, 29, 0, 59, tzinfo=timezone.utc))[1] == "MEZ"
    assert local_time(datetime(2026, 3, 29, 1, 0, tzinfo=timezone.utc))[1] == "MESZ"
    assert local_time(datetime(2026, 10, 25, 1, 0, tzinfo=timezone.utc))[1] == "MEZ"


def test_escape() -> None:
    assert esc('< 0,1 & "x"') == "&lt; 0,1 &amp; &quot;x&quot;"


def _frames(r: Renderer) -> list[Frame]:
    i0, i1, j0, j1 = r.radar_window()
    w, h = i1 - i0 + 1, j1 - j0 + 1
    t = datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)
    frames = []
    for k in range(25):
        grid = [[None if c < 3 else (30.0 if abs(c - k - 20) < 8 and 10 < row < 40 else 0.0)
                 for c in range(w)] for row in range(h)]
        frames.append(Frame(t, 5 * k, grid))
    return frames


@pytest.mark.parametrize("theme", ["light", "dark", "auto"])
@pytest.mark.parametrize("compact", [False, True])
def test_layers_valid_svg(theme: str, compact: bool) -> None:
    r = Renderer(50.11, 8.68, 60, 6, compact=compact, theme=theme)
    with patch.object(Renderer, "map_layers", return_value={"below": "", "above": ""}):
        layers = {**r.static_layers(), **r.dynamic_layers(_frames(r))}
    for name, svg in layers.items():
        xml.dom.minidom.parseString(svg)  # wohlgeformt
        assert f'width="{r.W}" height="{r.H}"' in svg, name
        assert (DARK_CSS in svg) == (theme == "dark"), name
        assert ("prefers-color-scheme" in svg) == (theme == "auto"), name
        # Adressfragment #dark/#light (Dashboard-Karte) nur bei „Automatisch“
        assert ("#dark:target .tx{" in svg) == (theme == "auto"), name
        assert '<g id="light"><g id="dark">' in svg, name
    regen = layers["regen"]
    assert "Vorhersage +120 min" in regen
    assert "14:00 MESZ" in regen
    if compact:
        assert "01.07.2026" not in regen
        assert "dBZ" not in layers["unten"]
        assert "Regenradar</text>" not in layers["unten"]
    else:
        assert "Mi 01.07.2026 14:00 MESZ" in regen
        assert "dBZ" in layers["unten"]
    # Fehlgebiet am linken Rand -> Legendeneintrag in der Regenebene
    assert "keine Daten / keine Vorhersage möglich" in regen


def test_unknown_theme() -> None:
    with pytest.raises(ValueError):
        Renderer(50.11, 8.68, theme="pink")
