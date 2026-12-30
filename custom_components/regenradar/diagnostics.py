"""Diagnosedaten (Einstellungen → Geräte & Dienste → Regenradar → Diagnose herunterladen)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_TOKEN
from .coordinator import RegenradarConfigEntry

TO_REDACT = {CONF_TOKEN, "latitude", "longitude"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: RegenradarConfigEntry) -> dict[str, Any]:
    coordinator = entry.runtime_data
    r = coordinator.renderer
    data = coordinator.data
    fetch = coordinator.last_fetch
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "renderer": {
            "latitude": r.lat,
            "longitude": r.lon,
            "size_km": r.size,
            "scale": r.scale,
            "image_px": [r.W, r.H],
            "theme": r.theme,
            "compact": r.compact,
        },
        "radar": {
            "product_time": data.product_time.isoformat() if data else None,
            "rendered": data.updated.isoformat() if data else None,
            "next_check": fetch.next_check if fetch else None,
            "update_interval_s": coordinator.update_interval.total_seconds() if coordinator.update_interval else None,
            "last_update_success": coordinator.last_update_success,
        },
        "layer_bytes": {
            name: len(layer.body)
            for name, layer in {**coordinator.static, **(data.layers if data else {})}.items()
        },
    }
