"""Tests der Einrichtung und der Optionen."""
from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.regenradar.const import (
    CONF_FRAME_MS,
    CONF_SCALE,
    CONF_SIZE,
    CONF_THEME,
    CONF_TOKEN,
    DOMAIN,
)

OPTIONS = {CONF_THEME: "dark", CONF_SIZE: 100, CONF_SCALE: 5, CONF_FRAME_MS: 400}


async def test_user_flow_creates_entry(hass: HomeAssistant, location_in_germany) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], OPTIONS)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Regenradar"
    assert result["options"] == OPTIONS
    token = result["data"][CONF_TOKEN]
    assert isinstance(token, str) and len(token) >= 24


async def test_user_flow_outside_composite(hass: HomeAssistant) -> None:
    hass.config.latitude = 40.0  # Madrid
    hass.config.longitude = -3.7
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "outside_composite"


async def test_single_instance(hass: HomeAssistant, location_in_germany) -> None:
    MockConfigEntry(domain=DOMAIN, data={CONF_TOKEN: "x"}, options=OPTIONS).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_options_flow(hass: HomeAssistant, location_in_germany) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_TOKEN: "x"}, options=OPTIONS)
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    new = {**OPTIONS, CONF_THEME: "light", CONF_SIZE: 150}
    result = await hass.config_entries.options.async_configure(result["flow_id"], new)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == new
