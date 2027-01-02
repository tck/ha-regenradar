"""Konstanten der Regenradar-Integration."""
from __future__ import annotations

DOMAIN = "regenradar"

CONF_TOKEN = "token"
CONF_SIZE = "size_km"
CONF_SCALE = "scale"
CONF_FRAME_MS = "frame_ms"
CONF_THEME = "theme"

DEFAULT_SIZE = 120
DEFAULT_SCALE = 6.0
DEFAULT_FRAME_MS = 500
DEFAULT_THEME = "auto"

LAYERS = ("unten", "regen", "oben", "komplett")
VIEW_URL = "/api/regenradar/{token}/{layer}"
CARD_URL = "/regenradar/regenradar-card.js"
