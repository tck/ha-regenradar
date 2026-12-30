"""Einrichtung über die Oberfläche. Der Standort kommt aus der Home-Assistant-Konfiguration."""
from __future__ import annotations

import secrets
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_FRAME_MS,
    CONF_SCALE,
    CONF_SIZE,
    CONF_THEME,
    CONF_TOKEN,
    DEFAULT_FRAME_MS,
    DEFAULT_SCALE,
    DEFAULT_SIZE,
    DEFAULT_THEME,
    DOMAIN,
)
from .core.projection import inside_composite
from .core.render import THEMES


def _number(minimum: float, maximum: float, step: float, unit: str) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum, max=maximum, step=step, unit_of_measurement=unit, mode=selector.NumberSelectorMode.BOX
        )
    )


def _schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_THEME, default=defaults.get(CONF_THEME, DEFAULT_THEME)): selector.SelectSelector(
                selector.SelectSelectorConfig(options=list(THEMES), translation_key=CONF_THEME)
            ),
            vol.Required(CONF_SIZE, default=defaults.get(CONF_SIZE, DEFAULT_SIZE)): _number(20, 400, 10, "km"),
            vol.Required(CONF_SCALE, default=defaults.get(CONF_SCALE, DEFAULT_SCALE)): _number(1, 20, 0.5, "px/km"),
            vol.Required(CONF_FRAME_MS, default=defaults.get(CONF_FRAME_MS, DEFAULT_FRAME_MS)): _number(100, 5000, 50, "ms"),
        }
    )


class RegenradarConfigFlow(ConfigFlow, domain=DOMAIN):
    """Erstes Einrichten (nur eine Instanz, siehe single_config_entry im Manifest)."""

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
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return RegenradarOptionsFlow()


class RegenradarOptionsFlow(OptionsFlow):
    """Farbschema, Größe, Maßstab und Bilddauer nachträglich ändern."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(step_id="init", data_schema=_schema(dict(self.config_entry.options)))
