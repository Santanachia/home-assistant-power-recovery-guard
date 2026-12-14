"""Config flow for Power Recovery Guard."""

from typing import Any, override

import probatio

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    BEHAVIOR_OFF,
    BEHAVIOR_OPTIONS,
    CONF_DEFAULT_BEHAVIOR,
    CONF_DEVICE_OVERRIDES,
    CONF_RECOVERY_DELAY,
    CONF_TARGET,
    CONF_UPS_ENTITY,
    DEFAULT_NAME,
    DEFAULT_RECOVERY_DELAY,
    DOMAIN,
)


def _global_schema(options: dict[str, Any]) -> probatio.Schema:
    """Return the shared configuration schema."""
    return probatio.Schema(
        {
            probatio.Required(
                CONF_NAME, default=options.get(CONF_NAME, DEFAULT_NAME)
            ): selector.TextSelector(),
            probatio.Required(
                CONF_UPS_ENTITY, default=options.get(CONF_UPS_ENTITY)
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            ),
            probatio.Required(CONF_TARGET, default=options.get(CONF_TARGET)): (
                selector.selector(
                    {"target": {"entity": {"domain": "light"}}}
                )
            ),
            probatio.Required(
                CONF_DEFAULT_BEHAVIOR,
                default=options.get(CONF_DEFAULT_BEHAVIOR, BEHAVIOR_OFF),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=BEHAVIOR_OPTIONS,
                    translation_key=CONF_DEFAULT_BEHAVIOR,
                )
            ),
            probatio.Required(
                CONF_RECOVERY_DELAY,
                default=options.get(
                    CONF_RECOVERY_DELAY, DEFAULT_RECOVERY_DELAY
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=3600,
                    step=1,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
        }
    )


class PowerRecoveryGuardConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the Power Recovery Guard config flow."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry,
    ) -> "PowerRecoveryGuardOptionsFlow":
        """Return the options flow."""
        return PowerRecoveryGuardOptionsFlow()

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        if user_input is not None:
            await self.async_set_unique_id(DOMAIN)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=user_input[CONF_NAME],
                data={**user_input, CONF_DEVICE_OVERRIDES: {}},
            )

        return self.async_show_form(
            step_id="user",
            data_schema=_global_schema({}),
            description_placeholders={"domain": DOMAIN},
        )


class PowerRecoveryGuardOptionsFlow(OptionsFlow):
    """Handle Power Recovery Guard options."""

    @override
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options menu."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["defaults"],
        )

    async def async_step_defaults(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure global defaults."""
        options = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            options.update(user_input)
            return self.async_create_entry(title="", data=options)

        return self.async_show_form(
            step_id="defaults", data_schema=_global_schema(options)
        )
