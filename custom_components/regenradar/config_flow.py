"""Einrichtung über die Oberfläche. Der Standort kommt aus der Home-Assistant-Konfiguration."""
from __future__ import annotations

import secrets
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_FRAME_MS,
    CONF_SCALE,
    CONF_SIZE,
    CONF_TOKEN,
    DEFAULT_FRAME_MS,
    DEFAULT_SCALE,
    DEFAULT_SIZE,
    DOMAIN,
)
from .core.projection import inside_composite


def _schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_SIZE, default=defaults.get(CONF_SIZE, DEFAULT_SIZE)): selector.NumberSelector(
                selector.NumberSelectorConfig(min=20, max=400, step=10, unit_of_measurement="km", mode=selector.NumberSelectorMode.BOX)
            ),
            vol.Required(CONF_SCALE, default=defaults.get(CONF_SCALE, DEFAULT_SCALE)): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=20, step=0.5, unit_of_measurement="px/km", mode=selector.NumberSelectorMode.BOX)
            ),
            vol.Required(CONF_FRAME_MS, default=defaults.get(CONF_FRAME_MS, DEFAULT_FRAME_MS)): selector.NumberSelector(
                selector.NumberSelectorConfig(min=100, max=5000, step=50, unit_of_measurement="ms", mode=selector.NumberSelectorMode.BOX)
            ),
        }
    )


class RegenradarConfigFlow(ConfigFlow, domain=DOMAIN):
    """Erstes Einrichten."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if not inside_composite(self.hass.config.latitude, self.hass.config.longitude):
            return self.async_abort(reason="outside_composite")
        if user_input is not None:
            return self.async_create_entry(
                title="Regenradar",
                data={CONF_TOKEN: secrets.token_urlsafe(24)},
                options=user_input,
            )
        return self.async_show_form(step_id="user", data_schema=_schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return RegenradarOptionsFlow()


class RegenradarOptionsFlow(OptionsFlow):
    """Größe, Maßstab und Bilddauer nachträglich ändern."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(step_id="init", data_schema=_schema(dict(self.config_entry.options)))
