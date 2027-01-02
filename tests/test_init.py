"""Tests von Einrichtung, Entitäten, Webpfad und Diagnose (ohne Netzwerk)."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import get_diagnostics_for_config_entry

from custom_components.regenradar.const import CARD_URL, CONF_TOKEN, DOMAIN
from custom_components.regenradar.coordinator import Layer, RadarData, RegenradarCoordinator
from custom_components.regenradar.core.wn import FetchResult

TOKEN = "geheimer-test-schluessel"
PRODUCT = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)


async def _fake_prepare(self: RegenradarCoordinator) -> None:
    self.static = {"unten": Layer.of("<svg>unten</svg>"), "oben": Layer.of("<svg>oben</svg>")}


def _fake_update(previous):
    data = RadarData(
        product_time=PRODUCT,
        updated=datetime.now(timezone.utc),
        layers={"regen": Layer.of("<svg>regen</svg>"), "komplett": Layer.of("<svg>komplett</svg>")},
    )
    return FetchResult(b"", PRODUCT.timestamp(), True, time.time() + 300), data


@pytest.fixture
async def loaded_entry(hass: HomeAssistant, location_in_germany):
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_TOKEN: TOKEN}, options={})
    entry.add_to_hass(hass)
    with (
        patch.object(RegenradarCoordinator, "async_prepare", _fake_prepare),
        patch.object(RegenradarCoordinator, "_update", side_effect=_fake_update),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        yield entry


async def test_setup_creates_entities(hass: HomeAssistant, loaded_entry) -> None:
    assert loaded_entry.state is ConfigEntryState.LOADED
    registry = er.async_get(hass)
    for key in ("komplett", "regen"):
        entity_id = registry.async_get_entity_id("image", DOMAIN, f"{loaded_entry.entry_id}_{key}")
        assert entity_id is not None
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.attributes["produktzeit"] == PRODUCT.isoformat()
    komplett = hass.states.get(registry.async_get_entity_id("image", DOMAIN, f"{loaded_entry.entry_id}_komplett"))
    assert komplett.attributes["url_unten"] == f"/api/regenradar/{TOKEN}/unten.svg"
    assert komplett.attributes["url_regen"] == f"/api/regenradar/{TOKEN}/regen.svg"
    assert komplett.attributes["url_oben"] == f"/api/regenradar/{TOKEN}/oben.svg"


async def test_card_is_served(hass: HomeAssistant, loaded_entry, hass_client_no_auth) -> None:
    client = await hass_client_no_auth()
    resp = await client.get(CARD_URL)
    assert resp.status == 200
    assert 'customElements.define("regenradar-card"' in await resp.text()


async def test_view_etag_and_token(hass: HomeAssistant, loaded_entry, hass_client_no_auth) -> None:
    client = await hass_client_no_auth()
    resp = await client.get(f"/api/regenradar/{TOKEN}/unten.svg")
    assert resp.status == 200
    assert resp.headers["Content-Type"].startswith("image/svg+xml")
    assert await resp.text() == "<svg>unten</svg>"
    etag = resp.headers["ETag"]

    resp = await client.get(f"/api/regenradar/{TOKEN}/unten.svg", headers={"If-None-Match": etag})
    assert resp.status == 304

    resp = await client.get(f"/api/regenradar/{TOKEN}/regen.svg")
    assert resp.status == 200
    assert await resp.text() == "<svg>regen</svg>"

    assert (await client.get("/api/regenradar/falsch/unten.svg")).status == 404
    assert (await client.get(f"/api/regenradar/{TOKEN}/gibtsnicht.svg")).status == 404


async def test_diagnostics_redacts(hass: HomeAssistant, loaded_entry, hass_client) -> None:
    diag = await get_diagnostics_for_config_entry(hass, hass_client, loaded_entry)
    assert diag["entry"]["data"][CONF_TOKEN] == "**REDACTED**"
    assert TOKEN not in str(diag)
    assert diag["renderer"]["compact"] is True
    assert diag["radar"]["product_time"] == PRODUCT.isoformat()


async def test_unload(hass: HomeAssistant, loaded_entry) -> None:
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    await hass.async_block_till_done()
    assert loaded_entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_retry_when_map_fails(hass: HomeAssistant, location_in_germany) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_TOKEN: TOKEN}, options={})
    entry.add_to_hass(hass)
    with patch.object(RegenradarCoordinator, "async_prepare", side_effect=OSError("offline")):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
