"""Client for the official Govee Platform API v2 (cloud)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any
import uuid

import aiohttp

from .const import API_BASE
from .models import GoveeDevice, SceneOption, parse_scene_options

_LOGGER = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=15)


class GoveeApiError(Exception):
    """Generic API error."""


class GoveeAuthError(GoveeApiError):
    """Invalid API key."""


class GoveeRateLimitError(GoveeApiError):
    """Too many requests."""


class GoveeCloudApi:
    """Minimal async client for https://openapi.api.govee.com."""

    def __init__(self, session: aiohttp.ClientSession, api_key: str) -> None:
        self._session = session
        self._api_key = api_key
        # The API dislikes bursts: serialize requests and keep a small gap.
        self._lock = asyncio.Lock()
        self._min_gap = 0.12

    async def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        headers = {"Govee-API-Key": self._api_key, "Content-Type": "application/json"}
        body = None
        if payload is not None:
            body = {"requestId": str(uuid.uuid4()), "payload": payload}
        async with self._lock:
            try:
                async with self._session.request(
                    method, f"{API_BASE}{path}", json=body, headers=headers, timeout=TIMEOUT
                ) as resp:
                    if resp.status == 401:
                        raise GoveeAuthError("Invalid Govee API key")
                    if resp.status == 429:
                        raise GoveeRateLimitError("Govee API rate limit reached")
                    try:
                        data = await resp.json(content_type=None)
                    except (aiohttp.ContentTypeError, ValueError) as err:
                        raise GoveeApiError(
                            f"Invalid response ({resp.status}) from {path}"
                        ) from err
            except (aiohttp.ClientError, TimeoutError) as err:
                raise GoveeApiError(f"Error talking to Govee: {err}") from err
            finally:
                await asyncio.sleep(self._min_gap)

        code = data.get("code", resp.status) if isinstance(data, dict) else resp.status
        if code == 401:
            raise GoveeAuthError("Invalid Govee API key")
        if code == 429:
            raise GoveeRateLimitError("Govee API rate limit reached")
        if code != 200:
            msg = data.get("msg") or data.get("message") if isinstance(data, dict) else data
            raise GoveeApiError(f"Govee API error {code} on {path}: {msg}")
        return data

    async def get_devices(self) -> list[GoveeDevice]:
        """Return all devices linked to the account."""
        data = await self._request("GET", "/user/devices")
        return [GoveeDevice.from_api(item) for item in data.get("data") or []]

    async def get_state(self, device: GoveeDevice) -> dict[str, Any]:
        """Return the raw state payload of a device."""
        data = await self._request(
            "POST", "/device/state", {"sku": device.sku, "device": device.device_id}
        )
        return data.get("payload") or {}

    async def control(
        self, device: GoveeDevice, instance: str, value: Any
    ) -> None:
        """Send a control command."""
        _LOGGER.debug("Cloud control %s %s=%s", device.name, instance, value)
        await self._request(
            "POST",
            "/device/control",
            {
                "sku": device.sku,
                "device": device.device_id,
                "capability": {
                    "type": device.cap_type(instance),
                    "instance": instance,
                    "value": value,
                },
            },
        )

    async def get_scenes(self, device: GoveeDevice) -> list[SceneOption]:
        """Return the dynamic scenes of the Govee Home app for the device."""
        data = await self._request(
            "POST", "/device/scenes", {"sku": device.sku, "device": device.device_id}
        )
        return parse_scene_options(data.get("payload") or {})

    async def get_diy_scenes(self, device: GoveeDevice) -> list[SceneOption]:
        """Return the DIY scenes the user created in the Govee Home app."""
        data = await self._request(
            "POST",
            "/device/diy-scenes",
            {"sku": device.sku, "device": device.device_id},
        )
        return parse_scene_options(data.get("payload") or {})
