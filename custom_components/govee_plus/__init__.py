"""Govee Plus: app scenes, DIY scenes, custom effects and per-segment colors."""

from __future__ import annotations

import logging
from pathlib import Path

import voluptuous as vol

from homeassistant.const import Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import GoveeCloudApi
from .const import (
    CONF_API_KEY,
    DOMAIN,
    FRONTEND_URL,
    SERVICE_DELETE_EFFECT,
    SERVICE_LIST_EFFECTS,
    SERVICE_REFRESH_SCENES,
    SERVICE_SAVE_EFFECT,
    VERSION,
)
from .coordinator import GoveePlusConfigEntry, GoveePlusCoordinator
from .effect_store import EffectStore
from .effects import EFFECT_TYPES, EffectError

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.LIGHT, Platform.NUMBER]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

COLOR = vol.Any(cv.string, vol.All(vol.Coerce(list), vol.Length(min=3, max=3)))

SAVE_EFFECT_SCHEMA = vol.Schema(
    {
        vol.Required("name"): cv.string,
        vol.Required("type"): vol.In(EFFECT_TYPES),
        vol.Optional("colors"): [COLOR],
        vol.Optional("segments"): [vol.Any(None, COLOR)],
        vol.Optional("frames"): [
            vol.Schema(
                {
                    vol.Required("colors"): [vol.Any(None, COLOR)],
                    vol.Optional("hold", default=1.0): vol.Coerce(float),
                }
            )
        ],
        vol.Optional("duration"): vol.Coerce(float),
        vol.Optional("interval"): vol.Coerce(float),
        vol.Optional("brightness"): vol.All(vol.Coerce(int), vol.Range(1, 100)),
        vol.Optional("fill"): vol.In(["stretch", "repeat"]),
    }
)


def get_store(hass: HomeAssistant) -> EffectStore:
    """Return the shared effect store."""
    return hass.data[DOMAIN]["store"]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the shared parts: effect store, services and Lovelace card."""
    store = EffectStore(hass)
    await store.async_load()
    hass.data.setdefault(DOMAIN, {})["store"] = store

    async def save_effect(call: ServiceCall) -> ServiceResponse:
        try:
            effect = await store.async_save_effect(dict(call.data))
        except EffectError as err:
            raise ServiceValidationError(str(err)) from err
        return {"effect": effect}

    async def delete_effect(call: ServiceCall) -> None:
        if not await store.async_delete_effect(call.data["name"]):
            raise ServiceValidationError(f"Effect '{call.data['name']}' not found")

    async def list_effects(call: ServiceCall) -> ServiceResponse:
        return {"effects": list(store.effects.values())}

    async def refresh_scenes(call: ServiceCall) -> None:
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            coordinator: GoveePlusCoordinator = entry.runtime_data
            for dev in coordinator.devices.values():
                await coordinator.async_refresh_scenes(dev)
            coordinator.async_update_listeners()

    hass.services.async_register(
        DOMAIN,
        SERVICE_SAVE_EFFECT,
        save_effect,
        schema=SAVE_EFFECT_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_EFFECT,
        delete_effect,
        schema=vol.Schema({vol.Required("name"): cv.string}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_LIST_EFFECTS,
        list_effects,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(DOMAIN, SERVICE_REFRESH_SCENES, refresh_scenes)

    await _async_register_card(hass)
    return True


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve the segment editor card and load it in the frontend."""
    if getattr(hass, "http", None) is None:  # e.g. in tests
        return
    try:
        from homeassistant.components.frontend import add_extra_js_url
        from homeassistant.components.http import StaticPathConfig

        path = Path(__file__).parent / "frontend" / "govee-plus-segment-card.js"
        await hass.http.async_register_static_paths(
            [StaticPathConfig(FRONTEND_URL, str(path), False)]
        )
        # version in the URL so that browsers load the new card after updates
        add_extra_js_url(hass, f"{FRONTEND_URL}?v={VERSION}")
    except Exception:  # noqa: BLE001 - the card is optional
        _LOGGER.warning("Could not register the Govee Plus Lovelace card", exc_info=True)


async def async_setup_entry(hass: HomeAssistant, entry: GoveePlusConfigEntry) -> bool:
    """Set up a Govee account."""
    api = GoveeCloudApi(async_get_clientsession(hass), entry.data[CONF_API_KEY])
    coordinator = GoveePlusCoordinator(hass, entry, api)
    await coordinator.async_load_devices()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: GoveePlusConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GoveePlusConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_shutdown()
    return unloaded

