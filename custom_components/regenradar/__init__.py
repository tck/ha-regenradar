"""Regenradar (DWD): animiertes Regenradar als SVG für Home-Assistant-Dashboards."""
from __future__ import annotations

from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.const import EVENT_CORE_CONFIG_UPDATE, Platform
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.loader import async_get_integration
from homeassistant.util.hass_dict import HassKey

from .const import CARD_URL, DOMAIN
from .coordinator import RegenradarConfigEntry, RegenradarCoordinator
from .view import RegenradarView

PLATFORMS = [Platform.IMAGE]
_VIEW_KEY: HassKey[bool] = HassKey(f"{DOMAIN}_view_registered")
CARD_FILE = Path(__file__).parent / "frontend" / "regenradar-card.js"


async def async_setup_entry(hass: HomeAssistant, entry: RegenradarConfigEntry) -> bool:
    coordinator = RegenradarCoordinator(hass, entry)
    try:
        await coordinator.async_prepare()
    except Exception as err:  # noqa: BLE001 – z. B. Höhenkacheln nicht erreichbar -> später erneut
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="map_failed",
            translation_placeholders={"error": str(err)},
        ) from err
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    # Der Webpfad gilt für die ganze Laufzeit; er prüft selbst, ob ein Eintrag geladen ist.
    if not hass.data.get(_VIEW_KEY):
        hass.data[_VIEW_KEY] = True
        hass.http.register_view(RegenradarView(hass))
        await _async_register_card(hass)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))

    # Standort in der HA-Konfiguration geändert -> neu einrichten (neue Kartenebenen)
    location = (hass.config.latitude, hass.config.longitude)

    async def _core_config_updated(event: Event) -> None:
        if (hass.config.latitude, hass.config.longitude) != location:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, _core_config_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RegenradarConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload(hass: HomeAssistant, entry: RegenradarConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def _async_register_card(hass: HomeAssistant) -> None:
    """Dashboard-Karte ausliefern und im Frontend laden lassen (keine Ressource nötig)."""
    version = (await async_get_integration(hass, DOMAIN)).version
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(CARD_FILE), True)])
    if "frontend" in hass.config.components:
        from homeassistant.components.frontend import add_extra_js_url  # noqa: PLC0415

        # Versionsparameter, damit der Browser nach einem Update die neue Datei lädt
        add_extra_js_url(hass, f"{CARD_URL}?v={version}")
