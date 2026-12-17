"""Power Recovery Guard integration."""

import asyncio
from typing import Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, Platform
from homeassistant.core import CoreState, Event, HomeAssistant, callback

from .const import DOMAIN
from .manager import PowerRecoveryGuardManager

DATA_MANAGER: Final = "manager"
PLATFORMS: Final = [Platform.SELECT]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Power Recovery Guard."""
    if entry.unique_id != DOMAIN:
        hass.config_entries.async_update_entry(entry, unique_id=DOMAIN)
    manager = PowerRecoveryGuardManager(hass, entry)
    await manager.async_setup()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        DATA_MANAGER: manager
    }

    async def async_setup_platforms() -> None:
        manager.cleanup_stale_entities()
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        await asyncio.sleep(0)
        await manager.async_attach_select_entities()

    if hass.state is CoreState.running:
        await async_setup_platforms()
    else:

        @callback
        def async_start_platforms(event: Event) -> None:
            entry.async_create_background_task(
                hass,
                async_setup_platforms(),
                f"Set up {DOMAIN} device controls",
                eager_start=True,
            )

        entry.async_on_unload(
            hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, async_start_platforms
            )
        )
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload Power Recovery Guard."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    data = hass.data[DOMAIN].pop(entry.entry_id)
    data[DATA_MANAGER].async_unload()
    return True


async def _async_update_listener(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Reload the integration after options change."""
    data = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if data is not None:
        manager: PowerRecoveryGuardManager = data[DATA_MANAGER]
        if manager.suppress_reload:
            manager.suppress_reload = False
            return
    await hass.config_entries.async_reload(entry.entry_id)
