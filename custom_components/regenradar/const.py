"""Konstanten der Regenradar-Integration."""
from __future__ import annotations

DOMAIN = "regenradar"

CONF_TOKEN = "token"
CONF_SIZE = "size_km"
CONF_SCALE = "scale"
CONF_FRAME_MS = "frame_ms"

DEFAULT_SIZE = 120
DEFAULT_SCALE = 6.0
DEFAULT_FRAME_MS = 500

LAYERS = ("unten", "regen", "oben", "komplett")
VIEW_URL = "/api/regenradar/{token}/{layer}"
