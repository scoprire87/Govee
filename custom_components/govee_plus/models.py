"""Data models for Govee devices (no Home Assistant imports, unit-testable)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .const import (
    CAP_COLOR,
    CAP_DYNAMIC_SCENE,
    CAP_MUSIC,
    CAP_ON_OFF,
    CAP_RANGE,
    CAP_SEGMENT,
    INST_BRIGHTNESS,
    INST_COLOR_RGB,
    INST_COLOR_TEMP,
    INST_DIY_SCENE,
    INST_LIGHT_SCENE,
    INST_MUSIC,
    INST_ONLINE,
    INST_POWER,
    INST_SEGMENT_BRIGHTNESS,
    INST_SEGMENT_RGB,
    INST_SNAPSHOT,
)

RGB = tuple[int, int, int]


def rgb_to_int(rgb: RGB | list[int]) -> int:
    """Convert an (r, g, b) tuple to the integer used by the Govee API."""
    r, g, b = (max(0, min(255, int(c))) for c in rgb)
    return (r << 16) | (g << 8) | b


def int_to_rgb(value: int) -> RGB:
    """Convert a Govee integer color to an (r, g, b) tuple."""
    value = int(value)
    return ((value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF)


@dataclass
class SceneOption:
    """A scene (app scene, DIY scene or snapshot) exposed by the cloud API."""

    name: str
    instance: str  # lightScene / diyScene / snapshot
    value: Any


@dataclass
class DeviceState:
    """Last known state of a device."""

    online: bool = True
    is_on: bool | None = None
    brightness: int | None = None  # 0-100 (Govee scale)
    rgb: RGB | None = None
    color_temp_k: int | None = None
    # Optimistic per-segment state (the cloud does not report it)
    segment_colors: list[RGB | None] = field(default_factory=list)
    segment_brightness: list[int | None] = field(default_factory=list)


@dataclass
class GoveeDevice:
    """A Govee device as described by the Platform API v2."""

    device_id: str
    sku: str
    name: str
    type: str
    capabilities: list[dict[str, Any]]
    state: DeviceState = field(default_factory=DeviceState)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> GoveeDevice:
        """Build a device from an item of GET /user/devices."""
        dev = cls(
            device_id=data["device"],
            sku=data["sku"],
            name=data.get("deviceName") or data["sku"],
            type=data.get("type", ""),
            capabilities=data.get("capabilities") or [],
        )
        n = dev.segment_count
        dev.state.segment_colors = [None] * n
        dev.state.segment_brightness = [None] * n
        return dev

    # ---- capability helpers -------------------------------------------------

    def capability(self, instance: str) -> dict[str, Any] | None:
        """Return the capability with the given instance name, if any."""
        for cap in self.capabilities:
            if cap.get("instance") == instance:
                return cap
        return None

    def has(self, instance: str) -> bool:
        """Return True if the device supports the given instance."""
        return self.capability(instance) is not None

    def cap_type(self, instance: str) -> str:
        """Return the capability type for an instance (with sensible defaults)."""
        cap = self.capability(instance)
        if cap and cap.get("type"):
            return cap["type"]
        return {
            INST_POWER: CAP_ON_OFF,
            INST_BRIGHTNESS: CAP_RANGE,
            INST_COLOR_RGB: CAP_COLOR,
            INST_COLOR_TEMP: CAP_COLOR,
            INST_SEGMENT_RGB: CAP_SEGMENT,
            INST_SEGMENT_BRIGHTNESS: CAP_SEGMENT,
            INST_LIGHT_SCENE: CAP_DYNAMIC_SCENE,
            INST_DIY_SCENE: CAP_DYNAMIC_SCENE,
            INST_SNAPSHOT: CAP_DYNAMIC_SCENE,
            INST_MUSIC: CAP_MUSIC,
        }.get(instance, "")

    @property
    def is_light(self) -> bool:
        """Return True if this device behaves like a light."""
        return (
            self.type == "devices.types.light"
            or self.has(INST_COLOR_RGB)
            or (self.has(INST_BRIGHTNESS) and self.has(INST_POWER))
        )

    @property
    def segment_count(self) -> int:
        """Number of addressable segments (0 if not supported)."""
        cap = self.capability(INST_SEGMENT_RGB) or self.capability(
            INST_SEGMENT_BRIGHTNESS
        )
        if not cap:
            return 0
        for fld in (cap.get("parameters") or {}).get("fields") or []:
            if fld.get("fieldName") == "segment":
                rng = fld.get("elementRange") or {}
                if "max" in rng:
                    return int(rng["max"]) - int(rng.get("min", 0)) + 1
                opts = fld.get("options") or []
                if opts:
                    return len(opts)
        return 0

    @property
    def supports_segment_brightness(self) -> bool:
        """Return True if per-segment brightness is supported."""
        return self.has(INST_SEGMENT_BRIGHTNESS)

    def _range(self, instance: str, default: tuple[int, int]) -> tuple[int, int]:
        cap = self.capability(instance)
        rng = ((cap or {}).get("parameters") or {}).get("range") or {}
        return int(rng.get("min", default[0])), int(rng.get("max", default[1]))

    @property
    def brightness_range(self) -> tuple[int, int]:
        """Brightness range accepted by the API."""
        return self._range(INST_BRIGHTNESS, (1, 100))

    @property
    def color_temp_range(self) -> tuple[int, int]:
        """Color temperature range in Kelvin."""
        return self._range(INST_COLOR_TEMP, (2000, 9000))

    def _music_field(self, name: str) -> dict[str, Any] | None:
        cap = self.capability(INST_MUSIC)
        for fld in ((cap or {}).get("parameters") or {}).get("fields") or []:
            if fld.get("fieldName") == name:
                return fld
        return None

    @property
    def supports_music(self) -> bool:
        """Return True if the device has a cloud music mode."""
        return bool(self.music_modes())

    def music_modes(self) -> list[tuple[str, int]]:
        """Music modes as (name, value), e.g. ("Energic", 5)."""
        fld = self._music_field("musicMode") or {}
        return [
            (str(opt["name"]), opt["value"])
            for opt in fld.get("options") or []
            if "name" in opt and "value" in opt
        ]

    @property
    def music_sensitivity_range(self) -> tuple[int, int]:
        rng = (self._music_field("sensitivity") or {}).get("range") or {}
        return int(rng.get("min", 0)), int(rng.get("max", 100))

    @property
    def music_has_auto_color(self) -> bool:
        return self._music_field("autoColor") is not None

    @property
    def music_has_rgb(self) -> bool:
        return self._music_field("rgb") is not None

    def static_scenes(self) -> list[SceneOption]:
        """Scenes embedded in the device description (usually snapshots)."""
        result: list[SceneOption] = []
        for cap in self.capabilities:
            inst = cap.get("instance")
            if inst not in (INST_LIGHT_SCENE, INST_DIY_SCENE, INST_SNAPSHOT):
                continue
            for opt in (cap.get("parameters") or {}).get("options") or []:
                if "name" in opt and "value" in opt:
                    result.append(SceneOption(opt["name"], inst, opt["value"]))
        return result

    # ---- state --------------------------------------------------------------

    def apply_state(self, payload: dict[str, Any]) -> None:
        """Update state from the payload of POST /device/state."""
        for cap in payload.get("capabilities") or []:
            inst = cap.get("instance")
            value = (cap.get("state") or {}).get("value")
            if value is None or value == "":
                continue
            if inst == INST_ONLINE:
                self.state.online = bool(value)
            elif inst == INST_POWER:
                self.state.is_on = bool(int(value))
            elif inst == INST_BRIGHTNESS:
                self.state.brightness = int(value)
            elif inst == INST_COLOR_RGB:
                rgb = int_to_rgb(value)
                if rgb != (0, 0, 0):
                    self.state.rgb = rgb
            elif inst == INST_COLOR_TEMP:
                k = int(value)
                self.state.color_temp_k = k if k > 0 else None


def parse_scene_options(payload: dict[str, Any]) -> list[SceneOption]:
    """Parse the payload of /device/scenes or /device/diy-scenes."""
    result: list[SceneOption] = []
    for cap in payload.get("capabilities") or []:
        inst = cap.get("instance", INST_LIGHT_SCENE)
        for opt in (cap.get("parameters") or {}).get("options") or []:
            if "name" in opt and "value" in opt:
                result.append(SceneOption(str(opt["name"]), inst, opt["value"]))
    return result


def parse_segments(spec: Any, count: int) -> list[int]:
    """Parse a segment selection.

    Accepts "all", an int, a list of ints, or a string like "0-4,7,9".
    Returns a sorted list of valid indexes (0 based).
    """
    if count <= 0:
        return []
    if spec is None or (isinstance(spec, str) and spec.strip().lower() in ("", "all")):
        return list(range(count))
    items: list[Any]
    if isinstance(spec, int):
        items = [spec]
    elif isinstance(spec, str):
        items = [p.strip() for p in spec.split(",") if p.strip()]
    else:
        items = list(spec)
    result: set[int] = set()
    for item in items:
        if isinstance(item, int):
            result.add(item)
            continue
        text = str(item).strip()
        if "-" in text[1:]:
            start_s, end_s = text.split("-", 1)
            start, end = int(start_s), int(end_s)
            if start > end:
                start, end = end, start
            result.update(range(start, end + 1))
        else:
            result.add(int(text))
    return sorted(i for i in result if 0 <= i < count)
