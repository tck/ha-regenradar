"""Abruf der DWD-Daten und Erzeugung der SVG-Ebenen."""
from __future__ import annotations

import hashlib
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_FRAME_MS,
    CONF_SCALE,
    CONF_SIZE,
    CONF_THEME,
    DEFAULT_FRAME_MS,
    DEFAULT_SCALE,
    DEFAULT_SIZE,
    DEFAULT_THEME,
    DOMAIN,
)
from .core import wn
from .core.render import Renderer

_LOGGER = logging.getLogger(__name__)

MIN_INTERVAL = 30          # Sekunden
MAX_INTERVAL = 10 * 60
ERROR_INTERVAL = 2 * 60

type RegenradarConfigEntry = ConfigEntry[RegenradarCoordinator]


@dataclass
class Layer:
    body: bytes
    etag: str

    @classmethod
    def of(cls, svg: str) -> Layer:
        body = svg.encode("utf-8")
        return cls(body, '"' + hashlib.sha1(body).hexdigest()[:20] + '"')


@dataclass
class RadarData:
    product_time: datetime
    updated: datetime
    layers: dict[str, Layer] = field(default_factory=dict)


class RegenradarCoordinator(DataUpdateCoordinator[RadarData]):
    """Holt die Daten passend zum 5-Minuten-Takt des DWD und rendert nur bei neuen Produkten."""

    config_entry: RegenradarConfigEntry

    def __init__(self, hass: HomeAssistant, entry: RegenradarConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(seconds=MIN_INTERVAL),
        )
        opts = entry.options
        # Zwischenspeicher (Radar-tar, Höhenkacheln, OSM-Flüsse, Kartenebenen) – nicht in .storage,
        # damit er nicht in jedes Backup wandert.
        cache_path = getattr(hass.config, "cache_path", None)
        self.cache_dir = cache_path(DOMAIN) if callable(cache_path) else hass.config.path(".cache", DOMAIN)
        self._radar_cache = os.path.join(self.cache_dir, "radar")
        self.renderer = Renderer(
            hass.config.latitude,
            hass.config.longitude,
            float(opts.get(CONF_SIZE, DEFAULT_SIZE)),
            float(opts.get(CONF_SCALE, DEFAULT_SCALE)),
            int(opts.get(CONF_FRAME_MS, DEFAULT_FRAME_MS)),
            os.path.join(os.path.dirname(__file__), "data"),
            self.cache_dir,
            compact=True,
            theme=opts.get(CONF_THEME, DEFAULT_THEME),
        )
        self.static: dict[str, Layer] = {}
        self.last_fetch: wn.FetchResult | None = None

    async def async_prepare(self) -> None:
        """Feste Ebenen erzeugen (beim ersten Mal mit Download von Höhen- und Flussdaten)."""
        layers = await self.hass.async_add_executor_job(self.renderer.static_layers)
        self.static = {name: Layer.of(svg) for name, svg in layers.items()}

    def layer(self, name: str) -> Layer | None:
        if name in self.static:
            return self.static[name]
        if self.data:
            return self.data.layers.get(name)
        return None

    async def _async_update_data(self) -> RadarData:
        try:
            result, data = await self.hass.async_add_executor_job(self._update, self.data)
        except Exception as err:  # noqa: BLE001 – Netzwerk-/Formatfehler gesammelt melden
            self.update_interval = timedelta(seconds=ERROR_INTERVAL)
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self.last_fetch = result
        wait = result.next_check - time.time()
        self.update_interval = timedelta(seconds=min(MAX_INTERVAL, max(MIN_INTERVAL, wait)))
        return data

    def _update(self, previous: RadarData | None) -> tuple[wn.FetchResult, RadarData]:
        """Läuft im Executor: abrufen und nur bei neuem Produkt neu rendern."""
        result = wn.fetch_latest_cached(self._radar_cache)
        product_time = datetime.fromtimestamp(result.product_time, tz=timezone.utc)
        if previous is not None and previous.product_time == product_time:
            return result, previous
        files = wn.load_files(tar=result.tar)
        i0, i1, j0, j1 = self.renderer.radar_window()
        frames = [wn.parse(name, raw, i0, i1, j0, j1) for name, raw in files.items()]
        layers = self.renderer.dynamic_layers(frames)
        _LOGGER.debug("Neues Radarprodukt %s gerendert", product_time)
        return result, RadarData(
            product_time=product_time,
            updated=datetime.now(timezone.utc),
            layers={name: Layer.of(svg) for name, svg in layers.items()},
        )
