"""Bild-Entitäten: Gesamtbild (Bildkarte und Dashboard-Karte) und Regenebene."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_TOKEN, VIEW_URL
from .coordinator import RegenradarConfigEntry, RegenradarCoordinator
from .entity import RegenradarEntity

# Nur Lesezugriffe über den Koordinator -> keine Begrenzung nötig
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: RegenradarConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([RegenradarImage(coordinator, "komplett"), RegenradarImage(coordinator, "regen")])


class RegenradarImage(RegenradarEntity, ImageEntity):
    """SVG-Bild, das sich bei jedem neuen DWD-Produkt aktualisiert."""

    _attr_content_type = "image/svg+xml"
    # Adressen mit Zugriffsschlüssel nicht in der Verlaufsdatenbank speichern
    _unrecorded_attributes = frozenset({"url_unten", "url_regen", "url_oben"})

    def __init__(self, coordinator: RegenradarCoordinator, layer: str) -> None:
        RegenradarEntity.__init__(self, coordinator, layer)
        ImageEntity.__init__(self, coordinator.hass)
        self._layer = layer
        self._token: str = coordinator.config_entry.data[CONF_TOKEN]
        self._product_time: datetime | None = None
        self._sync()

    def _sync(self) -> None:
        data = self.coordinator.data
        if data is not None and data.product_time != self._product_time:
            self._product_time = data.product_time
            self._attr_image_last_updated = data.updated

    @callback
    def _handle_coordinator_update(self) -> None:
        self._sync()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        layer = self.coordinator.layer(self._layer)
        return layer.body if layer else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs: dict[str, Any] = {"produktzeit": self._product_time.isoformat() if self._product_time else None}
        if self._layer == "komplett":
            # Adressen der Ebenen für die Dashboard-Karte (custom:regenradar-card)
            attrs["url_unten"] = VIEW_URL.format(token=self._token, layer="unten.svg")
            attrs["url_regen"] = VIEW_URL.format(token=self._token, layer="regen.svg")
            attrs["url_oben"] = VIEW_URL.format(token=self._token, layer="oben.svg")
        return attrs
