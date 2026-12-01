"""Number platform: microphone sensitivity used by the music modes."""

from __future__ import annotations

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DEFAULT_MUSIC_SENSITIVITY, DOMAIN
from .coordinator import GoveePlusConfigEntry, GoveePlusCoordinator
from .models import GoveeDevice

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GoveePlusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        MusicSensitivity(coordinator, dev)
        for dev in coordinator.devices.values()
        if dev.supports_music
    )


class MusicSensitivity(CoordinatorEntity[GoveePlusCoordinator], RestoreNumber):
    """Sensitivity applied when a music effect starts."""

    _attr_has_entity_name = True
    _attr_translation_key = "music_sensitivity"
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: GoveePlusCoordinator, dev: GoveeDevice) -> None:
        super().__init__(coordinator)
        self.dev = dev
        self._attr_unique_id = f"{dev.device_id}_music_sensitivity"
        self._attr_native_min_value, self._attr_native_max_value = (
            dev.music_sensitivity_range
        )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, dev.device_id)},
            name=dev.name,
            manufacturer="Govee",
            model=dev.sku,
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        value = (
            last.native_value
            if last and last.native_value is not None
            else DEFAULT_MUSIC_SENSITIVITY
        )
        self.coordinator.music_sensitivity[self.dev.device_id] = int(value)

    @property
    def native_value(self) -> float:
        return self.coordinator.music_sensitivity.get(
            self.dev.device_id, DEFAULT_MUSIC_SENSITIVITY
        )

    async def async_set_native_value(self, value: float) -> None:
        self.coordinator.music_sensitivity[self.dev.device_id] = int(value)
        self.async_write_ha_state()
