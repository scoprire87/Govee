"""Custom effects: definition, validation and per-segment rendering.

An effect is a plain dict, so it can be stored as JSON and written in YAML::

    name: Tramonto
    type: gradient          # see EFFECT_TYPES
    colors: [[255, 60, 0], [255, 0, 120], [80, 0, 255]]
    duration: 6             # seconds per cycle (animated effects)
    interval: 0.3           # seconds between frames (animated effects)
    brightness: 80          # optional, 1-100
    fill: stretch           # stretch | repeat (how colors map to segments)
    segments: [[...], ...]  # static: explicit color for every segment
    frames:                 # type "frames": list of steps
      - colors: [[255,0,0], [0,0,255]]
        hold: 0.5

Rendering never touches I/O: ``render(effect, n, t)`` returns a list with one
(r, g, b) tuple per segment at time ``t`` (seconds since start).
"""

from __future__ import annotations

import colorsys
import math
import random
from typing import Any

from .models import RGB

EFFECT_STATIC = "static"
EFFECT_GRADIENT = "gradient"
EFFECT_GRADIENT_FLOW = "gradient_flow"
EFFECT_RAINBOW = "rainbow"
EFFECT_CHASE = "chase"
EFFECT_BREATHE = "breathe"
EFFECT_TWINKLE = "twinkle"
EFFECT_FRAMES = "frames"

EFFECT_TYPES = [
    EFFECT_STATIC,
    EFFECT_GRADIENT,
    EFFECT_GRADIENT_FLOW,
    EFFECT_RAINBOW,
    EFFECT_CHASE,
    EFFECT_BREATHE,
    EFFECT_TWINKLE,
    EFFECT_FRAMES,
]
STATIC_TYPES = {EFFECT_STATIC, EFFECT_GRADIENT}

FILL_STRETCH = "stretch"
FILL_REPEAT = "repeat"

DEFAULT_DURATION = 5.0
DEFAULT_INTERVAL = 0.3


class EffectError(ValueError):
    """Invalid effect definition."""


def _rgb(value: Any) -> RGB:
    if isinstance(value, str):
        text = value.strip().lstrip("#")
        if len(text) != 6:
            raise EffectError(f"Invalid color: {value}")
        return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
    try:
        r, g, b = (int(c) for c in value)
    except (TypeError, ValueError) as err:
        raise EffectError(f"Invalid color: {value}") from err
    return (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)))


def _rgb_or_none(value: Any) -> RGB | None:
    return None if value is None else _rgb(value)


def normalize_effect(data: dict[str, Any]) -> dict[str, Any]:
    """Validate an effect definition and return a clean copy."""
    name = str(data.get("name") or "").strip()
    if not name:
        raise EffectError("An effect needs a name")
    etype = str(data.get("type") or EFFECT_STATIC).lower()
    if etype not in EFFECT_TYPES:
        raise EffectError(f"Unknown effect type '{etype}', use one of {EFFECT_TYPES}")

    out: dict[str, Any] = {"name": name, "type": etype}
    colors = [_rgb(c) for c in data.get("colors") or []]
    segments = [_rgb_or_none(c) for c in data.get("segments") or []]
    frames = []
    for frame in data.get("frames") or []:
        fcolors = [_rgb_or_none(c) for c in frame.get("colors") or []]
        if not fcolors:
            raise EffectError("Every frame needs at least one color")
        frames.append({"colors": fcolors, "hold": max(0.05, float(frame.get("hold", 1)))})

    if etype == EFFECT_STATIC and not (colors or segments):
        raise EffectError("A static effect needs 'colors' or 'segments'")
    if etype == EFFECT_FRAMES and not frames:
        raise EffectError("A frames effect needs 'frames'")
    if etype in (EFFECT_GRADIENT, EFFECT_GRADIENT_FLOW) and len(colors) < 2:
        raise EffectError("A gradient needs at least two colors")
    if etype in (EFFECT_CHASE, EFFECT_BREATHE, EFFECT_TWINKLE) and not colors:
        raise EffectError(f"Effect '{etype}' needs at least one color")

    if colors:
        out["colors"] = [list(c) for c in colors]
    if segments:
        out["segments"] = [list(c) if c else None for c in segments]
    if frames:
        out["frames"] = [
            {"colors": [list(c) if c else None for c in f["colors"]], "hold": f["hold"]}
            for f in frames
        ]
    out["fill"] = FILL_REPEAT if data.get("fill") == FILL_REPEAT else FILL_STRETCH
    out["duration"] = max(0.5, float(data.get("duration", DEFAULT_DURATION)))
    out["interval"] = max(0.05, float(data.get("interval", DEFAULT_INTERVAL)))
    if data.get("brightness") is not None:
        out["brightness"] = max(1, min(100, int(data["brightness"])))
    return out


def is_animated(effect: dict[str, Any]) -> bool:
    """Return True if the effect changes over time."""
    return effect.get("type") not in STATIC_TYPES


def map_colors(colors: list[Any], n: int, fill: str = FILL_STRETCH) -> list[Any]:
    """Distribute a list of colors over n segments."""
    if n <= 0 or not colors:
        return []
    if fill == FILL_REPEAT:
        return [colors[i % len(colors)] for i in range(n)]
    return [colors[min(len(colors) - 1, i * len(colors) // n)] for i in range(n)]


def _lerp(a: RGB, b: RGB, f: float) -> RGB:
    return tuple(round(a[i] + (b[i] - a[i]) * f) for i in range(3))  # type: ignore[return-value]


def gradient(colors: list[RGB], n: int, offset: float = 0.0, loop: bool = False) -> list[RGB]:
    """Linear gradient through ``colors`` over n segments.

    ``offset`` (0-1) shifts the gradient, ``loop`` wraps the last color back
    to the first (needed for a seamless flowing gradient).
    """
    if n <= 0:
        return []
    if len(colors) == 1:
        return [tuple(colors[0])] * n  # type: ignore[list-item]
    stops = list(colors) + ([colors[0]] if loop else [])
    spans = len(stops) - 1
    out: list[RGB] = []
    for i in range(n):
        pos = (i / n if loop else (i / (n - 1) if n > 1 else 0.0)) + offset
        pos = pos % 1.0 if loop else min(1.0, pos)
        x = pos * spans
        idx = min(spans - 1, int(x))
        out.append(_lerp(stops[idx], stops[idx + 1], x - idx))
    return out


def _scale(rgb: RGB, factor: float) -> RGB:
    return tuple(round(c * factor) for c in rgb)  # type: ignore[return-value]


def render(effect: dict[str, Any], n: int, t: float = 0.0) -> list[RGB | None]:
    """Colors of each of the n segments at time t (None = leave unchanged)."""
    if n <= 0:
        return []
    etype = effect["type"]
    colors: list[RGB] = [tuple(c) for c in effect.get("colors") or []]  # type: ignore[misc]
    fill = effect.get("fill", FILL_STRETCH)
    duration = float(effect.get("duration", DEFAULT_DURATION))
    phase = (t / duration) % 1.0

    if etype == EFFECT_STATIC:
        source = effect.get("segments") or colors
        return [tuple(c) if c else None for c in map_colors(source, n, fill)]

    if etype == EFFECT_GRADIENT:
        return gradient(colors, n)

    if etype == EFFECT_GRADIENT_FLOW:
        return gradient(colors, n, offset=phase, loop=True)

    if etype == EFFECT_RAINBOW:
        out = []
        for i in range(n):
            r, g, b = colorsys.hsv_to_rgb((i / n + phase) % 1.0, 1.0, 1.0)
            out.append((round(r * 255), round(g * 255), round(b * 255)))
        return out

    if etype == EFFECT_CHASE:
        pattern = map_colors(colors, n, fill) if len(colors) > 1 else None
        if pattern is None:
            # one color: a block of 1/3 of the strip running on black
            size = max(1, n // 3)
            pattern = [colors[0] if i < size else (0, 0, 0) for i in range(n)]
        shift = int(phase * n)
        return [pattern[(i - shift) % n] for i in range(n)]

    if etype == EFFECT_BREATHE:
        cycle = int(t / duration)
        color = colors[cycle % len(colors)]
        level = 0.05 + 0.95 * (0.5 - 0.5 * math.cos(2 * math.pi * phase))
        return [_scale(color, level)] * n

    if etype == EFFECT_TWINKLE:
        step = int(t / float(effect.get("interval", DEFAULT_INTERVAL)))
        rnd = random.Random(step)
        base = (0, 0, 0)
        return [
            colors[rnd.randrange(len(colors))] if rnd.random() < 0.3 else base
            for _ in range(n)
        ]

    if etype == EFFECT_FRAMES:
        frames = effect["frames"]
        total = sum(f["hold"] for f in frames)
        pos = t % total
        for frame in frames:
            if pos < frame["hold"]:
                break
            pos -= frame["hold"]
        return [tuple(c) if c else None for c in map_colors(frame["colors"], n, fill)]

    raise EffectError(f"Unknown effect type {etype}")


def group_by_color(colors: list[RGB | None]) -> dict[RGB, list[int]]:
    """Group segment indexes by color (one command per distinct color)."""
    groups: dict[RGB, list[int]] = {}
    for idx, color in enumerate(colors):
        if color is not None:
            groups.setdefault(tuple(color), []).append(idx)  # type: ignore[arg-type]
    return groups


def diff_colors(
    previous: list[RGB | None] | None, current: list[RGB | None]
) -> list[RGB | None]:
    """Keep only the segments that changed since ``previous``."""
    if not previous or len(previous) != len(current):
        return list(current)
    return [c if c != p else None for c, p in zip(current, previous)]


EFFECT_KEYS = {
    "name", "type", "colors", "segments", "frames",
    "duration", "interval", "brightness", "fill",
}


def effect_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Keep only the keys that belong to an effect definition."""
    return {k: v for k, v in data.items() if k in EFFECT_KEYS}


def reduce_groups(colors: list[RGB | None], max_groups: int) -> list[RGB | None]:
    """Limit the number of distinct colors (one cloud request per color).

    Segments are split in ``max_groups`` contiguous blocks and every block
    takes the color found in its middle: a 30-step gradient becomes a
    5-step gradient that the cloud accepts without hitting the rate limit.
    """
    if len(group_by_color(colors)) <= max_groups:
        return list(colors)
    n = len(colors)
    out: list[RGB | None] = list(colors)
    for block in range(max_groups):
        start = block * n // max_groups
        end = (block + 1) * n // max_groups
        present = [colors[i] for i in range(start, end) if colors[i] is not None]
        if not present:
            continue
        color = present[len(present) // 2]
        for i in range(start, end):
            if colors[i] is not None:
                out[i] = color
    return out
