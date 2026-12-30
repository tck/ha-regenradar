"""Webpfad für die SVG-Ebenen.

/api/regenradar/<token>/<ebene>.svg  mit ebene = unten | regen | oben | komplett

Der Pfad enthält ein zufälliges Token je Installation (statt Anmeldung), damit er
direkt in Dashboard-Karten als Bildadresse nutzbar ist. Antworten tragen ein ETag und
"Cache-Control: no-cache": Der Browser fragt jedes Mal nach, bekommt bei unveränderten
Ebenen aber nur "304 Not Modified" ohne Inhalt.
"""
from __future__ import annotations

import hmac

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant

from .const import CONF_TOKEN, DOMAIN, LAYERS


class RegenradarView(HomeAssistantView):
    url = "/api/regenradar/{token}/{layer}"
    name = "api:regenradar:layer"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request: web.Request, token: str, layer: str) -> web.StreamResponse:
        name = layer.removesuffix(".svg")
        if name not in LAYERS:
            raise web.HTTPNotFound
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            coordinator = getattr(entry, "runtime_data", None)
            if coordinator is None or not hmac.compare_digest(entry.data.get(CONF_TOKEN, ""), token):
                continue
            data = coordinator.layer(name)
            if data is None:
                raise web.HTTPServiceUnavailable
            headers = {"ETag": data.etag, "Cache-Control": "no-cache"}
            if data.etag in request.headers.get("If-None-Match", ""):
                return web.Response(status=304, headers=headers)
            return web.Response(body=data.body, content_type="image/svg+xml", charset="utf-8", headers=headers)
        raise web.HTTPNotFound
