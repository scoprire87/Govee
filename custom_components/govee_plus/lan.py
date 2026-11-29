"""Govee LAN API: plain commands and raw "ptReal" BLE packets over UDP.

Only commands are sent (UDP port 4003). Nothing listens on port 4002, so this
coexists with the core ``govee_light_local`` integration.

Per-segment packets are not officially documented: they are the same BLE
packets the Govee Home app sends, wrapped in the LAN ``ptReal`` command. Two
formats exist, selectable in the options.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from typing import Any

from .const import LAN_COMMAND_PORT, SEGMENT_PROTOCOL_0B, SEGMENT_PROTOCOL_15
from .models import RGB

_LOGGER = logging.getLogger(__name__)

PACKET_LEN = 20  # 19 data bytes + 1 XOR checksum


def _finalize(data: list[int]) -> bytes:
    """Pad to 19 bytes and append the XOR checksum."""
    if len(data) > PACKET_LEN - 1:
        raise ValueError("BLE packet too long")
    data = data + [0] * (PACKET_LEN - 1 - len(data))
    checksum = 0
    for byte in data:
        checksum ^= byte
    return bytes(data + [checksum])


def segment_mask(segments: list[int], min_bytes: int = 2) -> list[int]:
    """Little-endian bitmask of the selected segments."""
    mask = 0
    for seg in segments:
        mask |= 1 << seg
    length = max(min_bytes, (max(segments, default=0) // 8) + 1)
    return list(mask.to_bytes(length, "little"))


def build_segment_color_packet(
    rgb: RGB, segments: list[int], protocol: str = SEGMENT_PROTOCOL_15
) -> bytes:
    """BLE packet that paints the given segments with one color."""
    r, g, b = (max(0, min(255, int(c))) for c in rgb)
    mask = segment_mask(segments)
    if protocol == SEGMENT_PROTOCOL_0B:
        return _finalize([0x33, 0x05, 0x0B, r, g, b] + mask)
    return _finalize([0x33, 0x05, 0x15, 0x01, r, g, b, 0, 0, 0, 0, 0] + mask)


def build_segment_brightness_packet(brightness: int, segments: list[int]) -> bytes:
    """BLE packet that sets the brightness (0-100) of the given segments."""
    level = max(0, min(100, int(brightness)))
    return _finalize([0x33, 0x05, 0x15, 0x02, level] + segment_mask(segments))


def encode_packets(packets: list[bytes]) -> list[str]:
    """Base64-encode BLE packets for the ptReal command."""
    return [base64.b64encode(p).decode() for p in packets]


class _Protocol(asyncio.DatagramProtocol):
    def error_received(self, exc: Exception) -> None:  # pragma: no cover
        _LOGGER.debug("Govee LAN socket error: %s", exc)


class GoveeLanClient:
    """Fire-and-forget UDP sender for the Govee LAN API."""

    def __init__(self) -> None:
        self._transport: asyncio.DatagramTransport | None = None

    async def _ensure(self) -> asyncio.DatagramTransport:
        if self._transport is None or self._transport.is_closing():
            loop = asyncio.get_running_loop()
            transport, _ = await loop.create_datagram_endpoint(
                _Protocol, local_addr=("0.0.0.0", 0)
            )
            self._transport = transport  # type: ignore[assignment]
        return self._transport  # type: ignore[return-value]

    async def send(self, ip: str, cmd: str, data: dict[str, Any]) -> None:
        """Send a LAN command."""
        transport = await self._ensure()
        msg = json.dumps({"msg": {"cmd": cmd, "data": data}}).encode()
        _LOGGER.debug("LAN -> %s: %s", ip, msg)
        transport.sendto(msg, (ip, LAN_COMMAND_PORT))

    async def turn(self, ip: str, on: bool) -> None:
        await self.send(ip, "turn", {"value": 1 if on else 0})

    async def brightness(self, ip: str, value: int) -> None:
        await self.send(ip, "brightness", {"value": max(1, min(100, int(value)))})

    async def color(self, ip: str, rgb: RGB) -> None:
        r, g, b = rgb
        await self.send(
            ip, "colorwc", {"color": {"r": r, "g": g, "b": b}, "colorTemInKelvin": 0}
        )

    async def color_temp(self, ip: str, kelvin: int) -> None:
        await self.send(
            ip,
            "colorwc",
            {"color": {"r": 0, "g": 0, "b": 0}, "colorTemInKelvin": int(kelvin)},
        )

    async def pt_real(self, ip: str, packets: list[bytes]) -> None:
        """Send raw BLE packets (max a handful per datagram)."""
        for i in range(0, len(packets), 8):
            await self.send(
                ip, "ptReal", {"command": encode_packets(packets[i : i + 8])}
            )

    def close(self) -> None:
        if self._transport is not None:
            self._transport.close()
            self._transport = None
