"""Light platform: one light per device plus one light per segment."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_platform
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    INST_BRIGHTNESS,
    INST_COLOR_RGB,
    INST_COLOR_TEMP,
    INST_DIY_SCENE,
    INST_SNAPSHOT,
    SERVICE_PLAY_EFFECT,
    SERVICE_SAVE_SEGMENTS_AS_EFFECT,
    SERVICE_SET_SEGMENT_COLOR,
    SERVICE_SET_MUSIC_MODE,
    SERVICE_SET_SEGMENT_COLORS,
    SERVICE_STOP_EFFECT,
    SIGNAL_EFFECTS_UPDATED,
)
from .categories import (
    CAT_CUSTOM,
    CAT_DIY,
    CAT_MUSIC,
    CAT_SNAPSHOT,
    category_sort_key,
    effect_label,
    scene_category,
    split_label,
)
from .coordinator import GoveePlusConfigEntry, GoveePlusCoordinator
from .effects import (
    EffectError,
    effect_payload,
    map_colors,
    normalize_effect,
    gradient,
)
from .models import RGB, GoveeDevice, SceneOption, parse_segments

PARALLEL_UPDATES = 0

COLOR = vol.Any(cv.string, vol.All(vol.Coerce(list), vol.Length(min=3, max=3)))
SEGMENTS = vol.Any(cv.string, vol.Coerce(int), [vol.Any(vol.Coerce(int), cv.string)])


def _to_rgb(value: Any) -> RGB:
    if isinstance(value, str):
        text = value.strip().lstrip("#")
        if len(text) != 6:
            raise ServiceValidationError(f"Invalid color '{value}'")
        return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
    r, g, b = (max(0, min(255, int(c))) for c in value)
    return (r, g, b)


def _hex(rgb: RGB | None) -> str | None:
    return None if rgb is None else "#{:02x}{:02x}{:02x}".format(*rgb)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GoveePlusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up lights."""
    coordinator = entry.runtime_data
    entities: list[LightEntity] = []
    for dev in coordinator.devices.values():
        entities.append(GoveePlusLight(coordinator, dev))
        entities.extend(
            GoveeSegmentLight(coordinator, dev, idx) for idx in range(dev.segment_count)
        )
    async_add_entities(entities)

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        SERVICE_SET_SEGMENT_COLOR,
        {
            vol.Optional("segments", default="all"): SEGMENTS,
            vol.Optional("rgb_color"): COLOR,
            vol.Optional("brightness"): vol.All(vol.Coerce(int), vol.Range(0, 100)),
        },
        "async_set_segment_color",
    )
    platform.async_register_entity_service(
        SERVICE_SET_SEGMENT_COLORS,
        {
            vol.Required("colors"): [vol.Any(None, COLOR)],
            vol.Optional("mode", default="stretch"): vol.In(
                ["stretch", "repeat", "gradient", "exact"]
            ),
        },
        "async_set_segment_colors",
    )
    platform.async_register_entity_service(
        SERVICE_PLAY_EFFECT,
        {
            vol.Optional("name"): cv.string,
            vol.Optional("effect"): dict,
        },
        "async_play_effect",
    )
    platform.async_register_entity_service(SERVICE_STOP_EFFECT, {}, "async_stop_effect")
    platform.async_register_entity_service(
        SERVICE_SET_MUSIC_MODE,
        {
            vol.Required("mode"): cv.string,
            vol.Optional("sensitivity"): vol.All(vol.Coerce(int), vol.Range(0, 100)),
            vol.Optional("auto_color", default=True): cv.boolean,
            vol.Optional("rgb_color"): COLOR,
        },
        "async_set_music_mode",
    )
    platform.async_register_entity_service(
        SERVICE_SAVE_SEGMENTS_AS_EFFECT,
        {vol.Required("name"): cv.string},
        "async_save_segments_as_effect",
    )


class _GoveeBase(CoordinatorEntity[GoveePlusCoordinator], LightEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: GoveePlusCoordinator, dev: GoveeDevice) -> None:
        super().__init__(coordinator)
        self.dev = dev
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, dev.device_id)},
            name=dev.name,
            manufacturer="Govee",
            model=dev.sku,
            serial_number=dev.device_id,
        )

    @property
    def available(self) -> bool:
        return super().available and self.dev.state.online


class GoveePlusLight(_GoveeBase):
    """The whole Govee light."""

    _attr_name = None
    _attr_supported_features = LightEntityFeature.EFFECT

    def __init__(self, coordinator: GoveePlusCoordinator, dev: GoveeDevice) -> None:
        super().__init__(coordinator, dev)
        self._attr_unique_id = dev.device_id
        modes: set[ColorMode] = set()
        if dev.has(INST_COLOR_RGB):
            modes.add(ColorMode.RGB)
        if dev.has(INST_COLOR_TEMP):
            modes.add(ColorMode.COLOR_TEMP)
            self._attr_min_color_temp_kelvin, self._attr_max_color_temp_kelvin = (
                dev.color_temp_range
            )
        if not modes:
            modes.add(
                ColorMode.BRIGHTNESS if dev.has(INST_BRIGHTNESS) else ColorMode.ONOFF
            )
        self._attr_supported_color_modes = modes

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_EFFECTS_UPDATED, self.async_write_ha_state
            )
        )

    # ---- effects ----------------------------------------------------------

    def _effect_map(self) -> dict[str, tuple[str, Any]]:
        """All effects, grouped by category: label -> (kind, value)."""
        items: list[tuple[str, str, tuple[str, Any]]] = []
        for scene in self.coordinator.scenes.get(self.dev.device_id, []):
            if scene.instance == INST_DIY_SCENE:
                category = CAT_DIY
            elif scene.instance == INST_SNAPSHOT:
                category = CAT_SNAPSHOT
            else:
                category = scene_category(scene.name)
            items.append((category, scene.name, ("scene", scene)))
        for name, value in self.dev.music_modes():
            items.append((CAT_MUSIC, name, ("music", value)))
        store = self.hass.data[DOMAIN]["store"]
        for name, effect in store.effects.items():
            items.append((CAT_CUSTOM, name, ("custom", effect)))
        # stable sort: category order, then the order given by Govee
        items.sort(key=lambda item: category_sort_key(item[0]))
        result: dict[str, tuple[str, Any]] = {}
        for category, name, value in items:
            result.setdefault(effect_label(category, name), value)
        return result

    def _effect_categories(self) -> dict[str, list[str]]:
        categories: dict[str, list[str]] = {}
        for label in self._effect_map():
            category, _ = split_label(label)
            categories.setdefault(category or "", []).append(label)
        return categories

    @property
    def effect_list(self) -> list[str]:
        return list(self._effect_map())

    @property
    def effect(self) -> str | None:
        return self.coordinator.active_effect.get(self.dev.device_id)

    # ---- state ------------------------------------------------------------

    @property
    def is_on(self) -> bool | None:
        return self.dev.state.is_on

    @property
    def brightness(self) -> int | None:
        if self.dev.state.brightness is None:
            return None
        return max(1, round(self.dev.state.brightness * 255 / 100))

    @property
    def color_mode(self) -> ColorMode:
        modes = self.supported_color_modes or {ColorMode.ONOFF}
        if ColorMode.COLOR_TEMP in modes and self.dev.state.color_temp_k:
            return ColorMode.COLOR_TEMP
        if ColorMode.RGB in modes:
            return ColorMode.RGB
        return next(iter(modes))

    @property
    def rgb_color(self) -> RGB | None:
        return self.dev.state.rgb or (255, 255, 255)

    @property
    def color_temp_kelvin(self) -> int | None:
        return self.dev.state.color_temp_k

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        state = self.dev.state
        return {
            "sku": self.dev.sku,
            "segment_count": self.dev.segment_count,
            "segment_colors": [_hex(c) for c in state.segment_colors],
            "segment_brightness": list(state.segment_brightness),
            "segment_brightness_supported": self.dev.supports_segment_brightness
            or self.coordinator.lan_ip(self.dev) is not None,
            "effect_running": self.coordinator.effect_running(self.dev),
            "effect_categories": self._effect_categories(),
            "lan_ip": self.coordinator.lan_ip(self.dev),
            "lan_source": self.coordinator.lan_source(self.dev),
            "music_modes": [name for name, _ in self.dev.music_modes()],
            "cloud_rate_limited_for": round(self.coordinator.api.rate_limited_for),
            "cloud_requests_remaining": self.coordinator.api.rate_limit_remaining,
            "capabilities": sorted(
                {c.get("instance", "") for c in self.dev.capabilities}
            ),
        }

    # ---- commands ---------------------------------------------------------

    async def async_turn_on(self, **kwargs: Any) -> None:
        dev = self.dev
        coord = self.coordinator
        if ATTR_EFFECT in kwargs:
            await self._async_start_effect(kwargs[ATTR_EFFECT])
            if ATTR_BRIGHTNESS in kwargs:
                await coord.async_set_brightness(
                    dev, round(kwargs[ATTR_BRIGHTNESS] * 100 / 255)
                )
            self.async_write_ha_state()
            return

        if ATTR_RGB_COLOR in kwargs or ATTR_COLOR_TEMP_KELVIN in kwargs:
            await coord.async_stop_effect(dev, notify=False)
        if dev.state.is_on is not True or not kwargs:
            await coord.async_turn(dev, True)
        if ATTR_RGB_COLOR in kwargs:
            await coord.async_set_rgb(dev, tuple(kwargs[ATTR_RGB_COLOR]))
        elif ATTR_COLOR_TEMP_KELVIN in kwargs:
            await coord.async_set_color_temp(dev, kwargs[ATTR_COLOR_TEMP_KELVIN])
        if ATTR_BRIGHTNESS in kwargs:
            await coord.async_set_brightness(
                dev, round(kwargs[ATTR_BRIGHTNESS] * 100 / 255)
            )
        coord.async_update_listeners()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_stop_effect(self.dev, notify=False)
        await self.coordinator.async_turn(self.dev, False)
        self.coordinator.async_update_listeners()

    async def _async_start_effect(self, name: str) -> None:
        effects = self._effect_map()
        entry = effects.get(name)
        if entry is None:
            # accept the bare name too ("Aurora" instead of "Natura › Aurora")
            matches = [k for k in effects if split_label(k)[1] == name]
            if len(matches) == 1:
                name = matches[0]
                entry = effects[name]
        if entry is None:
            raise ServiceValidationError(f"Unknown effect '{name}'")
        kind, value = entry
        coord = self.coordinator
        if kind == "music":
            await coord.async_set_music(self.dev, value)
            coord.active_effect[self.dev.device_id] = name
            coord.async_update_listeners()
        elif kind == "scene":
            await coord.async_stop_effect(self.dev, notify=False)
            scene: SceneOption = value
            await coord.async_activate_scene(self.dev, scene)
            coord.active_effect[self.dev.device_id] = name
            coord.async_update_listeners()
        else:
            await coord.async_play_effect(self.dev, value, name)

    # ---- entity services --------------------------------------------------

    async def async_set_segment_color(
        self,
        segments: Any = "all",
        rgb_color: Any = None,
        brightness: int | None = None,
    ) -> None:
        """Color and/or dim a selection of segments."""
        n = self.dev.segment_count
        if n == 0:
            raise ServiceValidationError(f"{self.dev.name} has no segments")
        try:
            selected = parse_segments(segments, n)
        except ValueError as err:
            raise ServiceValidationError(f"Invalid segments: {segments}") from err
        if not selected:
            raise ServiceValidationError(f"No valid segment in {segments} (0-{n - 1})")
        if rgb_color is None and brightness is None:
            raise ServiceValidationError("Give rgb_color and/or brightness")
        await self.coordinator.async_stop_effect(self.dev, notify=False)
        if rgb_color is not None:
            color = _to_rgb(rgb_color)
            colors: list[RGB | None] = [None] * n
            for idx in selected:
                colors[idx] = color
            await self.coordinator.async_set_segments(self.dev, colors)
        if brightness is not None:
            await self.coordinator.async_set_segment_brightness(
                self.dev, selected, brightness
            )

    async def async_set_segment_colors(
        self, colors: list[Any], mode: str = "stretch"
    ) -> None:
        """Paint all segments from a list of colors."""
        n = self.dev.segment_count or 1
        rgb_list: list[RGB | None] = [None if c is None else _to_rgb(c) for c in colors]
        if not any(rgb_list):
            raise ServiceValidationError("Give at least one color")
        if mode == "gradient":
            stops = [c for c in rgb_list if c is not None]
            result: list[RGB | None] = gradient(stops, n)  # type: ignore[assignment]
        elif mode == "exact":
            result = (rgb_list + [None] * n)[:n]
        else:
            result = map_colors(rgb_list, n, mode)
        await self.coordinator.async_stop_effect(self.dev, notify=False)
        await self.coordinator.async_set_segments(self.dev, result)

    async def async_play_effect(
        self, name: str | None = None, effect: dict[str, Any] | None = None
    ) -> None:
        """Play a saved effect, an app scene, or an inline effect definition."""
        if effect:
            data = effect_payload({"name": "inline", **effect})
            try:
                definition = normalize_effect(data)
            except EffectError as err:
                raise ServiceValidationError(str(err)) from err
            await self.coordinator.async_play_effect(
                self.dev, definition, effect_label(CAT_CUSTOM, definition["name"])
            )
            return
        if not name:
            raise ServiceValidationError("Give 'name' or 'effect'")
        await self._async_start_effect(name)

    async def async_set_music_mode(
        self,
        mode: str,
        sensitivity: int | None = None,
        auto_color: bool = True,
        rgb_color: Any = None,
    ) -> None:
        """Start a music mode by name, with optional sensitivity and color."""
        modes = dict(self.dev.music_modes())
        if not modes:
            raise ServiceValidationError(
                f"{self.dev.name} has no music mode in the Govee cloud API"
            )
        lookup = {k.lower(): v for k, v in modes.items()}
        if mode.lower() not in lookup:
            raise ServiceValidationError(
                f"Unknown music mode '{mode}', use one of {list(modes)}"
            )
        rgb = _to_rgb(rgb_color) if rgb_color is not None else None
        await self.coordinator.async_set_music(
            self.dev,
            lookup[mode.lower()],
            sensitivity=sensitivity,
            auto_color=auto_color,
            rgb=rgb,
        )
        label = next(k for k in modes if k.lower() == mode.lower())
        self.coordinator.active_effect[self.dev.device_id] = effect_label(
            CAT_MUSIC, label
        )
        self.coordinator.async_update_listeners()

    async def async_stop_effect(self) -> None:
        """Stop a running custom effect."""
        await self.coordinator.async_stop_effect(self.dev)

    async def async_save_segments_as_effect(self, name: str) -> None:
        """Save the current segment colors as a static custom effect."""
        colors = self.dev.state.segment_colors
        if not colors or not any(colors):
            raise ServiceValidationError(
                "No segment colors known yet: set some segment colors first"
            )
        store = self.hass.data[DOMAIN]["store"]
        await store.async_save_effect(
            {
                "name": name,
                "type": "static",
                "segments": [list(c) if c else None for c in colors],
            }
        )


class GoveeSegmentLight(_GoveeBase):
    """A single segment of an RGBIC light (like in the Govee Home app)."""

    _attr_translation_key = "segment"
    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_color_mode = ColorMode.RGB
    _attr_assumed_state = True

    def __init__(
        self, coordinator: GoveePlusCoordinator, dev: GoveeDevice, index: int
    ) -> None:
        super().__init__(coordinator, dev)
        self.index = index
        self._attr_unique_id = f"{dev.device_id}_segment_{index}"
        self._attr_translation_placeholders = {"index": str(index + 1)}

    def _color(self) -> RGB | None:
        colors = self.dev.state.segment_colors
        return colors[self.index] if self.index < len(colors) else None

    def _seg_brightness(self) -> int | None:
        values = self.dev.state.segment_brightness
        return values[self.index] if self.index < len(values) else None

    @property
    def is_on(self) -> bool | None:
        if self.dev.state.is_on is False:
            return False
        if self._seg_brightness() == 0:
            return False
        color = self._color()
        if color is not None:
            return color != (0, 0, 0)
        return self.dev.state.is_on

    @property
    def rgb_color(self) -> RGB | None:
        return self._color() or self.dev.state.rgb or (255, 255, 255)

    @property
    def brightness(self) -> int | None:
        value = self._seg_brightness()
        if value is None:
            value = self.dev.state.brightness
        return None if value is None else max(1, round(value * 255 / 100))

    def _brightness_native(self) -> bool:
        return (
            self.dev.supports_segment_brightness
            or self.coordinator.lan_ip(self.dev) is not None
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        coord = self.coordinator
        await coord.async_stop_effect(self.dev, notify=False)
        if self.dev.state.is_on is not True:
            await coord.async_turn(self.dev, True)
        color = kwargs.get(ATTR_RGB_COLOR)
        color = tuple(color) if color else None
        current = self._color()
        if color is None and (current is None or current == (0, 0, 0)):
            color = self.dev.state.rgb or (255, 255, 255)
        bri = kwargs.get(ATTR_BRIGHTNESS)
        if bri is not None and not self._brightness_native():
            # No native per-segment brightness: scale the color instead
            base = color or current or (255, 255, 255)
            color = tuple(round(c * bri / 255) for c in base)
            bri = None
        if color is not None:
            colors: list[RGB | None] = [None] * self.dev.segment_count
            colors[self.index] = color  # type: ignore[assignment]
            await coord.async_set_segments(self.dev, colors)
        if bri is not None:
            await coord.async_set_segment_brightness(
                self.dev, [self.index], max(1, round(bri * 100 / 255))
            )
        elif self._seg_brightness() == 0 and self._brightness_native():
            await coord.async_set_segment_brightness(self.dev, [self.index], 100)

    async def async_turn_off(self, **kwargs: Any) -> None:
        coord = self.coordinator
        await coord.async_stop_effect(self.dev, notify=False)
        if self._brightness_native():
            await coord.async_set_segment_brightness(self.dev, [self.index], 0)
        else:
            colors: list[RGB | None] = [None] * self.dev.segment_count
            colors[self.index] = (0, 0, 0)
            await coord.async_set_segments(self.dev, colors)

    @callback
    def _handle_coordinator_update(self) -> None:
        # Don't flood the recorder while an animation is running
        if self.coordinator.effect_running(self.dev):
            return
        super()._handle_coordinator_update()
