"""Select entities for Power Recovery Guard."""

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DATA_MANAGER
from .const import (
    CONF_BEHAVIOR,
    DEVICE_BEHAVIOR_OPTIONS,
    DOMAIN,
)
from .manager import PowerRecoveryGuardManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up select entities."""
    manager: PowerRecoveryGuardManager = hass.data[DOMAIN][entry.entry_id][
        DATA_MANAGER
    ]
    async_add_entities(
        PowerRecoveryGuardSelect(manager, spec)
        for spec in manager.device_specs()
    )


class PowerRecoveryGuardSelect(SelectEntity):
    """Configure power-on behavior for one protected device."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = DEVICE_BEHAVIOR_OPTIONS
    _attr_translation_key = CONF_BEHAVIOR

    def __init__(
        self,
        manager: PowerRecoveryGuardManager,
        spec: dict[str, Any],
    ) -> None:
        """Initialize a select entity."""
        self._manager = manager
        self._spec = spec
        self._attr_unique_id = (
            f"{manager.entry.entry_id}:{spec['key']}:{CONF_BEHAVIOR}"
        )
        if spec.get("device_entry") is not None:
            self.device_entry = spec["device_entry"]
        else:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, spec["key"])},
                name=spec["name"],
                manufacturer="Power Recovery Guard",
                model="Protected light",
            )
        self._attr_extra_state_attributes = {
            "source_entities": spec["entity_ids"],
        }

    @property
    def current_option(self) -> str:
        """Return the current option."""
        return self._manager.get_device_behavior(self._spec["key"])

    async def async_select_option(self, option: str) -> None:
        """Persist the selected option."""
        await self._manager.async_set_device_behavior(
            self._spec["key"], option
        )
        self.async_write_ha_state()
