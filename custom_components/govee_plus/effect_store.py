"""Persistent storage for user-created effects (shared by all accounts)."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .const import SIGNAL_EFFECTS_UPDATED, STORAGE_KEY, STORAGE_VERSION
from .effects import normalize_effect


class EffectStore:
    """Effects saved in .storage/govee_plus.effects."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.effects: dict[str, dict[str, Any]] = {}

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.effects = {}
        for item in data.get("effects", []):
            try:
                effect = normalize_effect(item)
            except ValueError:
                continue
            self.effects[effect["name"]] = effect

    async def _async_save(self) -> None:
        await self._store.async_save({"effects": list(self.effects.values())})
        async_dispatcher_send(self.hass, SIGNAL_EFFECTS_UPDATED)

    async def async_save_effect(self, data: dict[str, Any]) -> dict[str, Any]:
        """Validate and store (or replace) an effect."""
        effect = normalize_effect(data)
        self.effects[effect["name"]] = effect
        await self._async_save()
        return effect

    async def async_delete_effect(self, name: str) -> bool:
        if self.effects.pop(name, None) is None:
            return False
        await self._async_save()
        return True

    def get(self, name: str) -> dict[str, Any] | None:
        return self.effects.get(name)
