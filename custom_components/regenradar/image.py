"""Bild-Entitäten: Gesamtbild (für die Bildkarte) und Regenebene (für picture-elements)."""
from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_TOKEN, DOMAIN, VIEW_URL
from .coordinator import RegenradarCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator: RegenradarCoordinator = entry.runtime_data
    async_add_entities(
        [
            RegenradarImage(coordinator, entry, "komplett"),
            RegenradarImage(coordinator, entry, "regen"),
        ]
    )


class RegenradarImage(CoordinatorEntity[RegenradarCoordinator], ImageEntity):
    """SVG-Bild, das sich bei jedem neuen DWD-Produkt aktualisiert."""

    _attr_content_type = "image/svg+xml"
    _attr_has_entity_name = True

    def __init__(self, coordinator: RegenradarCoordinator, entry: ConfigEntry, layer: str) -> None:
        CoordinatorEntity.__init__(self, coordinator)
        ImageEntity.__init__(self, coordinator.hass)
        self._layer = layer
        self._token = entry.data[CONF_TOKEN]
        self._attr_unique_id = f"{entry.entry_id}_{layer}"
        self._attr_translation_key = layer
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Regenradar",
            manufacturer="Deutscher Wetterdienst (Open Data)",
            model="Radarkomposit WN",
            entry_type=DeviceEntryType.SERVICE,
        )
        self._product_time = None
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
    def extra_state_attributes(self) -> dict:
        attrs = {"produktzeit": self._product_time.isoformat() if self._product_time else None}
        if self._layer == "komplett":
            # Adressen der festen Ebenen für eine picture-elements-Karte
            attrs["url_unten"] = VIEW_URL.format(token=self._token, layer="unten.svg")
            attrs["url_oben"] = VIEW_URL.format(token=self._token, layer="oben.svg")
        return attrs
