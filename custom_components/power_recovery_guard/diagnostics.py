"""Diagnostics for Power Recovery Guard."""

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from . import DATA_MANAGER
from .const import DOMAIN


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    manager = hass.data[DOMAIN][entry.entry_id][DATA_MANAGER]
    return manager.diagnostics_data()
