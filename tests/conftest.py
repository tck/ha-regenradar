"""Gemeinsame Test-Fixtures."""
from __future__ import annotations

import pytest

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Benutzerdefinierte Integrationen in allen Tests erlauben."""
    return


@pytest.fixture
def location_in_germany(hass):
    """Standort innerhalb des DWD-Komposits (der Testvorgabewert liegt in Kalifornien)."""
    hass.config.latitude = 50.11
    hass.config.longitude = 8.68
    return hass
