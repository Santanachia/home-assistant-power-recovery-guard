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
    BEHAVIOR_OPTIONS,
    CONF_BEHAVIOR,
    CONF_MANAGEMENT,
    DOMAIN,
    MANAGEMENT_OPTIONS,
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
    entities: list[SelectEntity] = []
    for spec in manager.device_specs():
        for option_key, options in (
            (CONF_MANAGEMENT, MANAGEMENT_OPTIONS),
            (CONF_BEHAVIOR, BEHAVIOR_OPTIONS),
        ):
            entities.append(
                PowerRecoveryGuardSelect(
                    manager, spec, option_key, options
                )
            )
    async_add_entities(entities)


class PowerRecoveryGuardSelect(SelectEntity):
    """Configure one protected device."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        manager: PowerRecoveryGuardManager,
        spec: dict[str, Any],
        option_key: str,
        options: list[str],
    ) -> None:
        """Initialize a select entity."""
        self._manager = manager
        self._spec = spec
        self._option_key = option_key
        self._attr_options = options
        self._attr_translation_key = option_key
        self._attr_unique_id = (
            f"{manager.entry.entry_id}:{spec['key']}:{option_key}"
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
            "native_power_on_behavior": any(
                manager._has_native_power_on_behavior(entity_id)
                for entity_id in spec["entity_ids"]
            ),
        }

    @property
    def current_option(self) -> str:
        """Return the current option."""
        return self._manager.async_get_device_option(
            self._spec["key"], self._option_key
        )

    async def async_select_option(self, option: str) -> None:
        """Persist the selected option."""
        await self._manager.async_set_device_option(
            self._spec["key"], self._option_key, option
        )
