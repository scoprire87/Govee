"""Coordinator: polls the cloud, sends commands and runs custom effects."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import GoveeApiError, GoveeAuthError, GoveeCloudApi, GoveeRateLimitError
from .const import (
    CONF_CLOUD_EFFECT_INTERVAL,
    CONF_LAN_ENABLED,
    CONF_LAN_IPS,
    CONF_POLL_INTERVAL,
    CONF_SEGMENT_PROTOCOL,
    DEFAULT_CLOUD_EFFECT_INTERVAL,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    INST_BRIGHTNESS,
    INST_COLOR_RGB,
    INST_COLOR_TEMP,
    INST_POWER,
    INST_SEGMENT_BRIGHTNESS,
    INST_SEGMENT_RGB,
    MIN_CLOUD_EFFECT_INTERVAL,
    MIN_LAN_EFFECT_INTERVAL,
    SEGMENT_PROTOCOL_15,
)
from .effects import diff_colors, group_by_color, is_animated, render
from .lan import (
    GoveeLanClient,
    build_segment_brightness_packet,
    build_segment_color_packet,
)
from .models import RGB, GoveeDevice, SceneOption, rgb_to_int

_LOGGER = logging.getLogger(__name__)

type GoveePlusConfigEntry = ConfigEntry[GoveePlusCoordinator]


class GoveePlusCoordinator(DataUpdateCoordinator[dict[str, GoveeDevice]]):
    """Owns the devices of one Govee account."""

    config_entry: GoveePlusConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: GoveePlusConfigEntry,
        api: GoveeCloudApi,
    ) -> None:
        interval = int(entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self.api = api
        self.lan = GoveeLanClient()
        self.devices: dict[str, GoveeDevice] = {}
        self.scenes: dict[str, list[SceneOption]] = {}
        self.active_effect: dict[str, str | None] = {}
        self._effect_tasks: dict[str, asyncio.Task] = {}

    # ---- options ------------------------------------------------------------

    @property
    def _options(self) -> dict[str, Any]:
        return dict(self.config_entry.options)

    def lan_ip(self, dev: GoveeDevice) -> str | None:
        """LAN IP configured for a device (None if LAN is off/unknown)."""
        if not self._options.get(CONF_LAN_ENABLED, False):
            return None
        ip = (self._options.get(CONF_LAN_IPS) or {}).get(dev.device_id)
        return ip.strip() if isinstance(ip, str) and ip.strip() else None

    @property
    def segment_protocol(self) -> str:
        return self._options.get(CONF_SEGMENT_PROTOCOL, SEGMENT_PROTOCOL_15)

    @property
    def cloud_effect_interval(self) -> float:
        return max(
            MIN_CLOUD_EFFECT_INTERVAL,
            float(
                self._options.get(
                    CONF_CLOUD_EFFECT_INTERVAL, DEFAULT_CLOUD_EFFECT_INTERVAL
                )
            ),
        )

    # ---- setup / polling ----------------------------------------------------

    async def async_load_devices(self) -> None:
        """Load the device list and the scenes of each light."""
        try:
            devices = await self.api.get_devices()
        except GoveeAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        self.devices = {d.device_id: d for d in devices if d.is_light}
        _LOGGER.debug("Govee lights: %s", [d.name for d in self.devices.values()])
        for dev in self.devices.values():
            await self.async_refresh_scenes(dev)

    async def async_refresh_scenes(self, dev: GoveeDevice) -> None:
        """(Re)load app scenes, DIY scenes and snapshots for a device."""
        scenes: list[SceneOption] = []
        try:
            scenes.extend(await self.api.get_scenes(dev))
        except GoveeAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except GoveeApiError as err:
            _LOGGER.debug("No app scenes for %s: %s", dev.name, err)
        try:
            scenes.extend(await self.api.get_diy_scenes(dev))
        except GoveeApiError as err:
            _LOGGER.debug("No DIY scenes for %s: %s", dev.name, err)
        known = {(s.instance, s.name) for s in scenes}
        scenes.extend(
            s for s in dev.static_scenes() if (s.instance, s.name) not in known
        )
        self.scenes[dev.device_id] = scenes

    async def _async_update_data(self) -> dict[str, GoveeDevice]:
        errors = 0
        for dev in self.devices.values():
            if dev.device_id in self._effect_tasks:
                continue  # don't fight a running animation with stale cloud state
            try:
                dev.apply_state(await self.api.get_state(dev))
            except GoveeAuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except GoveeRateLimitError as err:
                raise UpdateFailed(str(err)) from err
            except GoveeApiError as err:
                errors += 1
                _LOGGER.debug("State update failed for %s: %s", dev.name, err)
        if self.devices and errors == len(self.devices):
            raise UpdateFailed("Unable to reach the Govee cloud")
        return self.devices

    # ---- low level commands -------------------------------------------------

    async def _cloud(self, dev: GoveeDevice, instance: str, value: Any) -> None:
        try:
            await self.api.control(dev, instance, value)
        except GoveeApiError as err:
            raise HomeAssistantError(f"{dev.name}: {err}") from err

    async def async_turn(self, dev: GoveeDevice, on: bool) -> None:
        if ip := self.lan_ip(dev):
            await self.lan.turn(ip, on)
        else:
            await self._cloud(dev, INST_POWER, 1 if on else 0)
        dev.state.is_on = on

    async def async_set_brightness(self, dev: GoveeDevice, pct: int) -> None:
        low, high = dev.brightness_range
        pct = max(low, min(high, int(pct)))
        if ip := self.lan_ip(dev):
            await self.lan.brightness(ip, pct)
        else:
            await self._cloud(dev, INST_BRIGHTNESS, pct)
        dev.state.brightness = pct
        dev.state.is_on = True

    async def async_set_rgb(self, dev: GoveeDevice, rgb: RGB) -> None:
        if ip := self.lan_ip(dev):
            await self.lan.color(ip, rgb)
        else:
            await self._cloud(dev, INST_COLOR_RGB, rgb_to_int(rgb))
        dev.state.rgb = tuple(rgb)  # type: ignore[assignment]
        dev.state.color_temp_k = None
        dev.state.is_on = True
        n = dev.segment_count
        dev.state.segment_colors = [tuple(rgb)] * n  # type: ignore[list-item]
        dev.state.segment_brightness = [None] * n

    async def async_set_color_temp(self, dev: GoveeDevice, kelvin: int) -> None:
        low, high = dev.color_temp_range
        kelvin = max(low, min(high, int(kelvin)))
        if ip := self.lan_ip(dev):
            await self.lan.color_temp(ip, kelvin)
        else:
            await self._cloud(dev, INST_COLOR_TEMP, kelvin)
        dev.state.color_temp_k = kelvin
        dev.state.is_on = True

    async def async_activate_scene(self, dev: GoveeDevice, scene: SceneOption) -> None:
        await self._cloud(dev, scene.instance, scene.value)
        dev.state.is_on = True

    async def async_set_segments(
        self,
        dev: GoveeDevice,
        colors: list[RGB | None],
        *,
        notify: bool = True,
    ) -> None:
        """Paint segments: ``colors[i]`` is the color of segment i (None = skip)."""
        n = dev.segment_count
        if n == 0:
            # Not an RGBIC device: use the first color for the whole light
            first = next((c for c in colors if c is not None), None)
            if first is not None:
                await self.async_set_rgb(dev, first)
            return
        colors = list(colors[:n])
        groups = group_by_color(colors)
        if not groups:
            return
        if ip := self.lan_ip(dev):
            packets = [
                build_segment_color_packet(rgb, segs, self.segment_protocol)
                for rgb, segs in groups.items()
            ]
            await self.lan.pt_real(ip, packets)
        else:
            for rgb, segs in groups.items():
                await self._cloud(
                    dev, INST_SEGMENT_RGB, {"segment": segs, "rgb": rgb_to_int(rgb)}
                )
        state = dev.state.segment_colors
        if len(state) != n:
            state = dev.state.segment_colors = [None] * n
        for idx, color in enumerate(colors):
            if color is not None:
                state[idx] = tuple(color)  # type: ignore[assignment]
        dev.state.is_on = True
        if notify:
            self.async_update_listeners()

    async def async_set_segment_brightness(
        self, dev: GoveeDevice, segments: list[int], brightness: int
    ) -> None:
        """Set brightness (0-100) of some segments."""
        if not segments:
            return
        if ip := self.lan_ip(dev):
            await self.lan.pt_real(
                ip, [build_segment_brightness_packet(brightness, segments)]
            )
        elif dev.supports_segment_brightness:
            await self._cloud(
                dev,
                INST_SEGMENT_BRIGHTNESS,
                {"segment": segments, "brightness": int(brightness)},
            )
        else:
            raise HomeAssistantError(
                f"{dev.name} does not support per-segment brightness"
            )
        state = dev.state.segment_brightness
        if len(state) != dev.segment_count:
            state = dev.state.segment_brightness = [None] * dev.segment_count
        for idx in segments:
            if idx < len(state):
                state[idx] = int(brightness)
        self.async_update_listeners()

    # ---- custom effects -----------------------------------------------------

    async def async_play_effect(
        self, dev: GoveeDevice, effect: dict[str, Any], display_name: str
    ) -> None:
        """Start a custom effect (static effects are applied once)."""
        await self.async_stop_effect(dev, notify=False)
        if dev.state.is_on is not True:
            await self.async_turn(dev, True)
        if effect.get("brightness"):
            await self.async_set_brightness(dev, effect["brightness"])
        n = dev.segment_count or 1
        self.active_effect[dev.device_id] = display_name

        if not is_animated(effect):
            await self.async_set_segments(dev, render(effect, n, 0.0))
            return

        lan = self.lan_ip(dev) is not None
        if not lan:
            _LOGGER.warning(
                "Animated effect '%s' on %s runs over the Govee cloud: it is slow and "
                "consumes API quota (10000 requests/day). Configure the LAN IP in the "
                "integration options for smooth animations",
                display_name,
                dev.name,
            )
        task = self.config_entry.async_create_background_task(
            self.hass,
            self._async_run_animation(dev, effect, lan),
            f"{DOMAIN}_effect_{dev.device_id}",
        )
        self._effect_tasks[dev.device_id] = task
        self.async_update_listeners()

    async def _async_run_animation(
        self, dev: GoveeDevice, effect: dict[str, Any], lan: bool
    ) -> None:
        n = dev.segment_count or 1
        interval = float(effect.get("interval", 0.3))
        interval = max(
            interval, MIN_LAN_EFFECT_INTERVAL if lan else self.cloud_effect_interval
        )
        start = time.monotonic()
        previous: list[RGB | None] | None = None
        last_full = start
        try:
            while True:
                frame_start = time.monotonic()
                colors = render(effect, n, frame_start - start)
                # Over LAN resend everything every 5 s (UDP may drop packets)
                full = lan and frame_start - last_full >= 5
                if full:
                    last_full = frame_start
                changed = colors if full else diff_colors(previous, colors)
                try:
                    if dev.segment_count:
                        await self.async_set_segments(dev, changed, notify=False)
                    elif changed and changed[0] is not None:
                        await self.async_set_rgb(dev, changed[0])
                except HomeAssistantError as err:
                    if isinstance(err.__cause__, GoveeRateLimitError):
                        _LOGGER.error("Stopping effect on %s: %s", dev.name, err)
                        return
                    _LOGGER.debug("Effect frame failed on %s: %s", dev.name, err)
                previous = colors
                elapsed = time.monotonic() - frame_start
                await asyncio.sleep(max(0.0, interval - elapsed))
        except asyncio.CancelledError:
            raise
        finally:
            if self._effect_tasks.get(dev.device_id) is asyncio.current_task():
                self._effect_tasks.pop(dev.device_id, None)

    async def async_stop_effect(self, dev: GoveeDevice, notify: bool = True) -> None:
        """Stop a running custom effect."""
        task = self._effect_tasks.pop(dev.device_id, None)
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self.active_effect[dev.device_id] = None
        if notify:
            self.async_update_listeners()

    def effect_running(self, dev: GoveeDevice) -> bool:
        task = self._effect_tasks.get(dev.device_id)
        return task is not None and not task.done()

    async def async_shutdown(self) -> None:
        """Stop all effects and close sockets."""
        for task in list(self._effect_tasks.values()):
            task.cancel()
        self._effect_tasks.clear()
        self.lan.close()
        await super().async_shutdown()
