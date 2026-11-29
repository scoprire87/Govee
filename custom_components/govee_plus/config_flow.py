"""Config flow for Govee Plus."""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import ipaddress
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import GoveeApiError, GoveeAuthError, GoveeCloudApi
from .const import (
    CONF_API_KEY,
    CONF_CLOUD_EFFECT_INTERVAL,
    CONF_LAN_ENABLED,
    CONF_LAN_IPS,
    CONF_POLL_INTERVAL,
    CONF_SEGMENT_PROTOCOL,
    DEFAULT_CLOUD_EFFECT_INTERVAL,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    MIN_CLOUD_EFFECT_INTERVAL,
    MIN_POLL_INTERVAL,
    NAME,
    SEGMENT_PROTOCOL_15,
    SEGMENT_PROTOCOLS,
)

API_KEY_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_KEY): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


async def _validate(hass, api_key: str) -> int:
    """Return the number of devices, raise on error."""
    api = GoveeCloudApi(async_get_clientsession(hass), api_key)
    return len(await api.get_devices())


class GoveePlusConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input[CONF_API_KEY].strip()
            await self.async_set_unique_id(hashlib.sha256(key.encode()).hexdigest()[:16])
            self._abort_if_unique_id_configured()
            try:
                await _validate(self.hass, key)
            except GoveeAuthError:
                errors["base"] = "invalid_auth"
            except GoveeApiError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(title=NAME, data={CONF_API_KEY: key})
        return self.async_show_form(
            step_id="user", data_schema=API_KEY_SCHEMA, errors=errors
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input[CONF_API_KEY].strip()
            try:
                await _validate(self.hass, key)
            except GoveeAuthError:
                errors["base"] = "invalid_auth"
            except GoveeApiError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(), data_updates={CONF_API_KEY: key}
                )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=API_KEY_SCHEMA, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return GoveePlusOptionsFlow()


class GoveePlusOptionsFlow(OptionsFlow):
    """Options: polling, LAN and effect settings."""

    def __init__(self) -> None:
        self._options: dict[str, Any] = {}

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        current = dict(self.config_entry.options)
        if user_input is not None:
            self._options = {**current, **user_input}
            if user_input.get(CONF_LAN_ENABLED):
                return await self.async_step_lan()
            return self.async_create_entry(data=self._options)

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_POLL_INTERVAL,
                    default=current.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_POLL_INTERVAL,
                        max=3600,
                        step=1,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_LAN_ENABLED, default=current.get(CONF_LAN_ENABLED, False)
                ): bool,
                vol.Required(
                    CONF_SEGMENT_PROTOCOL,
                    default=current.get(CONF_SEGMENT_PROTOCOL, SEGMENT_PROTOCOL_15),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=SEGMENT_PROTOCOLS,
                        translation_key=CONF_SEGMENT_PROTOCOL,
                    )
                ),
                vol.Required(
                    CONF_CLOUD_EFFECT_INTERVAL,
                    default=current.get(
                        CONF_CLOUD_EFFECT_INTERVAL, DEFAULT_CLOUD_EFFECT_INTERVAL
                    ),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_CLOUD_EFFECT_INTERVAL,
                        max=60,
                        step=0.5,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

    async def async_step_lan(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        coordinator = getattr(self.config_entry, "runtime_data", None)
        devices = list(coordinator.devices.values()) if coordinator else []
        labels = {f"{d.name} ({d.sku})": d.device_id for d in devices}
        current_ips: dict[str, str] = dict(self._options.get(CONF_LAN_IPS) or {})
        errors: dict[str, str] = {}

        if user_input is not None:
            ips: dict[str, str] = {}
            for label, device_id in labels.items():
                value = (user_input.get(label) or "").strip()
                if not value:
                    continue
                try:
                    ipaddress.ip_address(value)
                except ValueError:
                    errors[label] = "invalid_ip"
                    continue
                ips[device_id] = value
            if not errors:
                self._options[CONF_LAN_IPS] = ips
                return self.async_create_entry(data=self._options)

        fields: dict[Any, Any] = {}
        for label, device_id in labels.items():
            fields[
                vol.Optional(
                    label,
                    description={"suggested_value": current_ips.get(device_id, "")},
                )
            ] = str
        return self.async_show_form(
            step_id="lan", data_schema=vol.Schema(fields), errors=errors
        )
