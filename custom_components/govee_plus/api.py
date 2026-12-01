"""Client for the official Govee Platform API v2 (cloud)."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any
import uuid

import aiohttp

from .const import API_BASE, DEFAULT_RATE_LIMIT_BACKOFF
from .models import GoveeDevice, SceneOption, parse_scene_options

_LOGGER = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=15)


class GoveeApiError(Exception):
    """Generic API error."""


class GoveeAuthError(GoveeApiError):
    """Invalid API key."""


class GoveeRateLimitError(GoveeApiError):
    """Too many requests."""

    def __init__(self, retry_after: float) -> None:
        self.retry_after = max(1, round(retry_after))
        super().__init__(
            "Govee cloud rate limit reached: retry in "
            f"{self.retry_after} s (configure LAN control to avoid the cloud limits)"
        )


def _retry_after(headers: Any) -> float:
    """Seconds to wait from the response headers (default backoff)."""
    for name in ("Retry-After", "X-RateLimit-Reset", "API-RateLimit-Reset"):
        value = headers.get(name) if headers else None
        if not value:
            continue
        try:
            number = float(value)
        except ValueError:
            continue
        if number > 1e9:  # epoch timestamp (seconds or ms)
            number = (number / 1000 if number > 1e12 else number) - time.time()
        if number > 0:
            return min(number, 3600)
    return DEFAULT_RATE_LIMIT_BACKOFF


class GoveeCloudApi:
    """Minimal async client for https://openapi.api.govee.com."""

    def __init__(self, session: aiohttp.ClientSession, api_key: str) -> None:
        self._session = session
        self._api_key = api_key
        # The API dislikes bursts: serialize requests and keep a small gap.
        self._lock = asyncio.Lock()
        self._min_gap = 0.25
        self.blocked_until = 0.0
        self.rate_limit_remaining: int | None = None

    @property
    def rate_limited_for(self) -> float:
        """Seconds left before the cloud accepts requests again (0 = ok)."""
        return max(0.0, self.blocked_until - time.monotonic())

    def _block(self, seconds: float) -> GoveeRateLimitError:
        self.blocked_until = time.monotonic() + seconds
        _LOGGER.warning("Govee cloud rate limit reached, pausing for %.0f s", seconds)
        return GoveeRateLimitError(seconds)

    async def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        headers = {"Govee-API-Key": self._api_key, "Content-Type": "application/json"}
        body = None
        if payload is not None:
            body = {"requestId": str(uuid.uuid4()), "payload": payload}
        if self.rate_limited_for > 0:
            raise GoveeRateLimitError(self.rate_limited_for)
        async with self._lock:
            try:
                async with self._session.request(
                    method, f"{API_BASE}{path}", json=body, headers=headers, timeout=TIMEOUT
                ) as resp:
                    if resp.status == 401:
                        raise GoveeAuthError("Invalid Govee API key")
                    for name in ("X-RateLimit-Remaining", "API-RateLimit-Remaining"):
                        if (value := resp.headers.get(name)) and value.isdigit():
                            self.rate_limit_remaining = int(value)
                            break
                    if resp.status == 429:
                        raise self._block(_retry_after(resp.headers))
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
            raise self._block(DEFAULT_RATE_LIMIT_BACKOFF)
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
