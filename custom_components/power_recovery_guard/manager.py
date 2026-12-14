"""Runtime manager for Power Recovery Guard."""

from collections.abc import Mapping
import asyncio
from datetime import datetime
import logging
import re
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ATTR_RGB_COLOR,
    ATTR_XY_COLOR,
    DOMAIN as LIGHT_DOMAIN,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er, group
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.target import (
    TargetSelection,
    TargetStateChangedData,
    async_extract_referenced_entity_ids,
    async_track_target_selector_state_change_event,
)

from .const import (
    BEHAVIOR_OFF,
    BEHAVIOR_ON,
    BEHAVIOR_PREVIOUS,
    CONF_DEFAULT_BEHAVIOR,
    CONF_DEVICE_OVERRIDES,
    CONF_RECOVERY_DELAY,
    CONF_TARGET,
    CONF_UPS_ENTITY,
    DEFAULT_RECOVERY_DELAY,
    DOMAIN,
    MANAGEMENT_AUTO,
    MANAGEMENT_IGNORED,
    MANAGEMENT_MANAGED,
    STORAGE_VERSION,
)

_LOGGER = logging.getLogger(__name__)

_NATIVE_POWER_ON_PATTERN = re.compile(
    r"power[-_. ]?on|start[-_. ]?up|startup.*onoff",
    re.IGNORECASE,
)
_UNAVAILABLE_STATES = {"unavailable", "unknown"}


def normalize_ups_status(state: str) -> str | None:
    """Normalize NUT status data and human-readable UPS status."""
    raw = state.strip()
    tokens = {token.upper() for token in re.split(r"[^A-Za-z0-9]+", raw) if token}
    if "OB" in tokens or "ONBATT" in tokens:
        return "battery"
    if "OL" in tokens:
        return "online"

    normalized = " ".join(raw.lower().replace("_", " ").split())
    if "on battery" in normalized or normalized == "battery":
        return "battery"
    if normalized in {"online", "on line", "line power", "mains", "ac power"}:
        return "online"
    return None


class PowerRecoveryGuardManager:
    """Manage power recovery behavior for an entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the manager."""
        self.hass = hass
        self.entry = entry
        self.options = {**entry.data, **entry.options}
        self._store = Store[dict[str, Any]](
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self._unsubscribe: list[CALLBACK_TYPE] = []
        self._tracked_lights: set[str] = set()
        self._outage_active = False
        self._snapshots: dict[str, dict[str, Any]] = {}
        self._recovery_cancel: CALLBACK_TYPE | None = None
        self._tasks: set[Any] = set()

    async def async_setup(self) -> None:
        """Set up listeners and restore state."""
        device_registry = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(
            device_registry, self.entry.entry_id
        ):
            if dict(device.identifiers).get(DOMAIN) == self.entry.entry_id:
                device_registry.async_remove_device(device.id)

        self._tracked_lights = self._expanded_lights()

        stored = await self._store.async_load()
        if stored is not None:
            self._outage_active = bool(stored.get("outage_active"))
            snapshots = stored.get("snapshots")
            if isinstance(snapshots, dict):
                self._snapshots = snapshots

        target = self.options[CONF_TARGET]
        target_unsub = await async_track_target_selector_state_change_event(
            self.hass,
            target,
            self._handle_target_state_change,
            entity_filter=lambda entities: {
                entity_id
                for entity_id in self._expand_light_entities(entities)
                if entity_id.startswith("light.")
            },
            on_entities_update=self._handle_target_update,
        )
        self._unsubscribe.append(target_unsub)
        self._unsubscribe.append(
            async_track_state_change_event(
                self.hass,
                self.options[CONF_UPS_ENTITY],
                self._handle_ups_state_change,
            )
        )

        ups_state = self.hass.states.get(self.options[CONF_UPS_ENTITY])
        if ups_state is not None:
            status = normalize_ups_status(ups_state.state)
            if status == "battery" and not self._outage_active:
                await self._begin_outage()
            elif status == "online" and self._outage_active:
                self._schedule_recovery()

    @callback
    def async_unload(self) -> None:
        """Unload callbacks and timers."""
        for unsubscribe in self._unsubscribe:
            unsubscribe()
        self._unsubscribe.clear()
        if self._recovery_cancel is not None:
            self._recovery_cancel()
            self._recovery_cancel = None
        for task in self._tasks:
            task.cancel()
        self._tasks.clear()

    async def _handle_target_update(
        self,
        added: set[str],
        removed: set[str],
        states: Mapping[str, State | None],
    ) -> None:
        """Track changes to the selected target."""
        self._tracked_lights = self._expand_light_entities(set(states))
        if self._outage_active and added:
            self._snapshots.update(
                self._snapshot_states(
                    {
                        entity_id: state
                        for entity_id, state in states.items()
                        if entity_id in added
                    }
                )
            )
            await self._save_state()

    @callback
    def _handle_target_state_change(self, data: TargetStateChangedData) -> None:
        """Handle a selected light state change."""
        event = data.state_change_event
        if event.data["entity_id"] not in self._expanded_lights():
            return
        old_state = event.data["old_state"]
        new_state = event.data["new_state"]
        if (
            old_state is None
            or new_state is None
            or old_state.state not in _UNAVAILABLE_STATES
            or new_state.state != STATE_ON
        ):
            return

        self._create_task(
            self._apply_behavior(event.data["entity_id"], direct_recovery=True),
            "Apply direct light recovery behavior",
        )

    @callback
    def _handle_ups_state_change(self, event: Event) -> None:
        """Handle a UPS status change."""
        old_state = event.data["old_state"]
        new_state = event.data["new_state"]
        if old_state is None or new_state is None:
            return

        old_status = normalize_ups_status(old_state.state)
        new_status = normalize_ups_status(new_state.state)
        if old_status == "online" and new_status == "battery":
            self._create_task(self._begin_outage(), "Record power outage")
        elif new_status == "online" and (
            old_status == "battery" or self._outage_active
        ):
            self._schedule_recovery()

    async def _begin_outage(self) -> None:
        """Snapshot selected lights before recovery."""
        if self._recovery_cancel is not None:
            self._recovery_cancel()
            self._recovery_cancel = None
        if self._outage_active:
            return
        self._outage_active = True
        states = {
            entity_id: self.hass.states.get(entity_id)
            for entity_id in self._expanded_lights()
        }
        self._snapshots = self._snapshot_states(states)
        await self._save_state()

    def _schedule_recovery(self) -> None:
        """Schedule recovery handling after devices reconnect."""
        if self._recovery_cancel is not None:
            self._recovery_cancel()

        @callback
        def run(now: datetime) -> None:
            self._recovery_cancel = None
            self._create_task(self._finish_recovery(), "Apply power recovery behavior")

        self._recovery_cancel = async_call_later(
            self.hass,
            float(self.options.get(CONF_RECOVERY_DELAY, DEFAULT_RECOVERY_DELAY)),
            run,
        )

    async def _finish_recovery(self) -> None:
        """Apply configured behavior after UPS recovery."""
        ups_state = self.hass.states.get(self.options[CONF_UPS_ENTITY])
        if (
            ups_state is None
            or normalize_ups_status(ups_state.state) != "online"
        ):
            _LOGGER.warning(
                "UPS %s is no longer online; postponing recovery actions",
                self.options[CONF_UPS_ENTITY],
            )
            return

        for entity_id in sorted(self._expanded_lights()):
            await self._apply_behavior(entity_id, direct_recovery=False)
        self._outage_active = False
        self._snapshots = {}
        await self._save_state()

    async def _apply_behavior(
        self, entity_id: str, *, direct_recovery: bool
    ) -> None:
        """Apply the effective behavior to a selected entity."""
        behavior, managed = self._effective_behavior(entity_id)
        if not managed:
            return

        state = self.hass.states.get(entity_id)
        if behavior == BEHAVIOR_ON:
            if state is not None and state.state == STATE_ON:
                return
            await self._call_light_service(SERVICE_TURN_ON, entity_id)
            return

        if behavior == BEHAVIOR_PREVIOUS and not direct_recovery:
            snapshot = self._snapshots.get(entity_id)
            if snapshot is None:
                _LOGGER.warning(
                    "No previous state is available for %s; keeping it off",
                    entity_id,
                )
            elif snapshot["state"] == STATE_ON:
                await self._call_light_service(
                    SERVICE_TURN_ON, entity_id, snapshot.get("data", {})
                )
                return

        if state is not None and state.state == STATE_OFF:
            return
        await self._call_light_service(SERVICE_TURN_OFF, entity_id)

    def _effective_behavior(self, entity_id: str) -> tuple[str, bool]:
        """Return behavior and management state for a light."""
        native_behavior = self._has_native_power_on_behavior(entity_id)
        key = self._override_key(entity_id)
        override = self.options.get(CONF_DEVICE_OVERRIDES, {}).get(key, {})
        management = override.get("management", MANAGEMENT_AUTO)
        behavior = override.get(
            "behavior",
            self.options.get(CONF_DEFAULT_BEHAVIOR, BEHAVIOR_OFF),
        )
        if management == MANAGEMENT_IGNORED:
            return behavior, False
        if management == MANAGEMENT_AUTO and native_behavior:
            return behavior, False
        if management == MANAGEMENT_MANAGED:
            return behavior, True
        return behavior, not native_behavior

    def _has_native_power_on_behavior(self, entity_id: str) -> bool:
        """Return whether the light's device exposes a native behavior select."""
        registry = er.async_get(self.hass)
        light_entry = registry.async_get(entity_id)
        if light_entry is None or light_entry.device_id is None:
            return False

        for entry in registry.entities.get_entries_for_device_id(
            light_entry.device_id
        ):
            if not entry.entity_id.startswith("select."):
                continue
            metadata = " ".join(
                str(value or "")
                for value in (
                    entry.entity_id,
                    entry.original_name,
                    entry.translation_key,
                    entry.unique_id,
                )
            )
            if _NATIVE_POWER_ON_PATTERN.search(metadata):
                return True
        return False

    def _override_key(self, entity_id: str) -> str:
        """Return the config key used for per-device overrides."""
        entry = er.async_get(self.hass).async_get(entity_id)
        if entry is not None and entry.device_id is not None:
            return f"device:{entry.device_id}"
        return f"entity:{entity_id}"

    def _expanded_lights(self) -> set[str]:
        """Resolve selected target to light entities."""
        selected = async_extract_referenced_entity_ids(
            self.hass,
            TargetSelection(self.options[CONF_TARGET]),
            expand_group=True,
        )
        candidates = {
            entity_id
            for entity_id in selected.referenced | selected.indirectly_referenced
            if entity_id.startswith("light.")
        }
        return self._expand_light_entities(candidates)

    def _expand_light_entities(self, entities: set[str]) -> set[str]:
        """Expand light platform groups and Home Assistant groups recursively."""
        expanded: set[str] = set()
        pending = list(
            group.expand_entity_ids(self.hass, entities, include_groups=False)
        )
        while pending:
            entity_id = pending.pop()
            state = self.hass.states.get(entity_id)
            members = (
                state.attributes.get(ATTR_ENTITY_ID)
                if state is not None and entity_id.startswith("light.")
                else None
            )
            if members:
                pending.extend(
                    group.expand_entity_ids(
                        self.hass, members, include_groups=False
                    )
                )
                continue
            if entity_id.startswith("light."):
                expanded.add(entity_id)
        return expanded

    def device_specs(self) -> list[dict[str, Any]]:
        """Return discovered logical devices and their light entities."""
        registry = er.async_get(self.hass)
        device_registry = dr.async_get(self.hass)
        specs: dict[str, dict[str, Any]] = {}

        for entity_id in sorted(self._expanded_lights()):
            entry = registry.async_get(entity_id)
            if entry is not None and entry.device_id is not None:
                key = f"device:{entry.device_id}"
                source_device = device_registry.async_get(entry.device_id)
                name = (
                    source_device.name_by_user or source_device.name or entity_id
                    if source_device is not None
                    else entity_id
                )
            else:
                key = f"entity:{entity_id}"
                state = self.hass.states.get(entity_id)
                name = state.name if state is not None else entity_id

            spec = specs.setdefault(
                key,
                {
                    "key": key,
                    "name": name,
                    "entity_ids": [],
                    "device_entry": source_device
                    if entry is not None and entry.device_id is not None
                    else None,
                },
            )
            spec["entity_ids"].append(entity_id)

        return [specs[key] for key in sorted(specs)]

    async def async_set_device_option(
        self, key: str, option: str, value: str
    ) -> None:
        """Persist a per-device option."""
        overrides = {
            **self.options.get(CONF_DEVICE_OVERRIDES, {}),
            key: {
                **self.options.get(CONF_DEVICE_OVERRIDES, {}).get(key, {}),
                option: value,
            },
        }
        options = {**self.options, CONF_DEVICE_OVERRIDES: overrides}
        self.options = options
        self.hass.config_entries.async_update_entry(self.entry, options=options)

    async def async_attach_select_entities(self) -> None:
        """Attach PRG selects to source devices and remove old virtual devices."""
        entity_registry = er.async_get(self.hass)
        device_registry = dr.async_get(self.hass)
        valid_unique_ids = {
            f"{self.entry.entry_id}:{spec['key']}:{option}"
            for spec in self.device_specs()
            for option in ("management", "behavior")
        }
        for entity in er.async_entries_for_config_entry(
            entity_registry, self.entry.entry_id
        ):
            if entity.platform == DOMAIN and entity.unique_id not in valid_unique_ids:
                entity_registry.async_remove(entity.entity_id)

        virtual_devices = {
            device.id
            for device in dr.async_entries_for_config_entry(
                device_registry, self.entry.entry_id
            )
            if dict(device.identifiers).get(DOMAIN, "").startswith(
                ("device:", "entity:")
            )
        }

        for _attempt in range(5):
            pending = False
            for spec in self.device_specs():
                source_device = spec.get("device_entry")
                if source_device is None:
                    continue
                for option in ("management", "behavior"):
                    unique_id = (
                        f"{self.entry.entry_id}:{spec['key']}:{option}"
                    )
                    entity_id = entity_registry.async_get_entity_id(
                        "select", DOMAIN, unique_id
                    )
                    if entity_id is None:
                        pending = True
                        continue
                    entry = entity_registry.async_get(entity_id)
                    if entry is not None and entry.device_id != source_device.id:
                        entity_registry.async_update_entity(
                            entity_id, device_id=source_device.id
                        )
            if not pending:
                break
            await asyncio.sleep(0.1)

        for device_id in virtual_devices:
            if entity_registry.entities.get_entries_for_device_id(device_id):
                continue
            if device_registry.async_get(device_id) is not None:
                device_registry.async_remove_device(device_id)

    def async_get_device_option(self, key: str, option: str) -> str:
        """Read a per-device option."""
        override = self.options.get(CONF_DEVICE_OVERRIDES, {}).get(key, {})
        if option == "management":
            return override.get(option, MANAGEMENT_AUTO)
        return override.get(
            option,
            self.options.get(CONF_DEFAULT_BEHAVIOR, BEHAVIOR_OFF),
        )

    @staticmethod
    def _snapshot_states(
        states: Mapping[str, State | None],
    ) -> dict[str, dict[str, Any]]:
        """Create compact, serializable light snapshots."""
        result: dict[str, dict[str, Any]] = {}
        for entity_id, state in states.items():
            if state is None or state.state in _UNAVAILABLE_STATES:
                continue
            attrs = state.attributes
            data = (
                {ATTR_BRIGHTNESS: attrs[ATTR_BRIGHTNESS]}
                if ATTR_BRIGHTNESS in attrs
                else {}
            )
            color_mode = attrs.get(ATTR_COLOR_MODE)
            if color_mode == "color_temp" and ATTR_COLOR_TEMP_KELVIN in attrs:
                data[ATTR_COLOR_TEMP_KELVIN] = attrs[ATTR_COLOR_TEMP_KELVIN]
            elif color_mode == "xy" and ATTR_XY_COLOR in attrs:
                data[ATTR_XY_COLOR] = attrs[ATTR_XY_COLOR]
            elif color_mode == "rgb" and ATTR_RGB_COLOR in attrs:
                data[ATTR_RGB_COLOR] = attrs[ATTR_RGB_COLOR]
            elif color_mode in {"hs", "rgbw", "rgbww"} and ATTR_HS_COLOR in attrs:
                data[ATTR_HS_COLOR] = attrs[ATTR_HS_COLOR]
            result[entity_id] = {"state": state.state, "data": data}
        return result

    async def _call_light_service(
        self, service: str, entity_id: str, data: dict[str, Any] | None = None
    ) -> None:
        """Call a light service and report failures explicitly."""
        try:
            await self.hass.services.async_call(
                LIGHT_DOMAIN,
                service,
                data or {},
                target={ATTR_ENTITY_ID: entity_id},
                blocking=True,
            )
        except HomeAssistantError:
            _LOGGER.exception(
                "Failed to call light.%s for %s", service, entity_id
            )

    async def _save_state(self) -> None:
        """Persist outage state."""
        await self._store.async_save(
            {
                "outage_active": self._outage_active,
                "snapshots": self._snapshots,
            }
        )

    def _create_task(self, coroutine, name: str) -> None:
        """Create and track a background task."""
        task = self.hass.async_create_background_task(coroutine, name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def diagnostics_data(self) -> dict[str, Any]:
        """Return diagnostic data."""
        return {
            "ups_entity": self.options.get(CONF_UPS_ENTITY),
            "target": self.options.get(CONF_TARGET),
            "tracked_lights": sorted(self._tracked_lights),
            "detected_lights": [
                {
                    "entity_id": entity_id,
                    "native_power_on_behavior": (
                        self._has_native_power_on_behavior(entity_id)
                    ),
                    "override": self.options.get(CONF_DEVICE_OVERRIDES, {}).get(
                        self._override_key(entity_id)
                    ),
                }
                for entity_id in sorted(self._tracked_lights)
            ],
            "outage_active": self._outage_active,
            "snapshotted_lights": sorted(self._snapshots),
            "device_overrides": self.options.get(CONF_DEVICE_OVERRIDES, {}),
        }
