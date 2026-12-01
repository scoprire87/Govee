"""Constants for the Govee Plus integration."""

from __future__ import annotations

DOMAIN = "govee_plus"
NAME = "Govee Plus"

API_BASE = "https://openapi.api.govee.com/router/api/v1"

CONF_API_KEY = "api_key"
CONF_POLL_INTERVAL = "poll_interval"
CONF_LAN_ENABLED = "lan_enabled"
CONF_LAN_IPS = "lan_ips"
CONF_SEGMENT_PROTOCOL = "segment_protocol"
CONF_CLOUD_EFFECT_INTERVAL = "cloud_effect_interval"

DEFAULT_POLL_INTERVAL = 60  # seconds
MIN_POLL_INTERVAL = 15
DEFAULT_CLOUD_EFFECT_INTERVAL = 4.0  # kept for old options, no longer used
MIN_CLOUD_EFFECT_INTERVAL = 2.0
# The cloud refuses bursts (HTTP 429): paint at most this many distinct colors
MAX_CLOUD_SEGMENT_GROUPS = 5
DEFAULT_RATE_LIMIT_BACKOFF = 60  # seconds, when Govee gives no Retry-After
MIN_LAN_EFFECT_INTERVAL = 0.1

SEGMENT_PROTOCOL_15 = "33_05_15"  # most recent RGBIC strips (H61xx, H70xx ...)
SEGMENT_PROTOCOL_0B = "33_05_0b"  # older RGBIC models
SEGMENT_PROTOCOLS = [SEGMENT_PROTOCOL_15, SEGMENT_PROTOCOL_0B]

LAN_COMMAND_PORT = 4003

# Govee capability types / instances (Platform API v2)
CAP_ON_OFF = "devices.capabilities.on_off"
CAP_RANGE = "devices.capabilities.range"
CAP_COLOR = "devices.capabilities.color_setting"
CAP_SEGMENT = "devices.capabilities.segment_color_setting"
CAP_DYNAMIC_SCENE = "devices.capabilities.dynamic_scene"
CAP_ONLINE = "devices.capabilities.online"
CAP_MUSIC = "devices.capabilities.music_setting"

INST_POWER = "powerSwitch"
INST_BRIGHTNESS = "brightness"
INST_COLOR_RGB = "colorRgb"
INST_COLOR_TEMP = "colorTemperatureK"
INST_SEGMENT_RGB = "segmentedColorRgb"
INST_SEGMENT_BRIGHTNESS = "segmentedBrightness"
INST_LIGHT_SCENE = "lightScene"
INST_DIY_SCENE = "diyScene"
INST_SNAPSHOT = "snapshot"
INST_ONLINE = "online"
INST_MUSIC = "musicMode"


STORAGE_KEY = f"{DOMAIN}.effects"
STORAGE_VERSION = 1

SIGNAL_EFFECTS_UPDATED = f"{DOMAIN}_effects_updated"

FRONTEND_URL = f"/{DOMAIN}/govee-plus-segment-card.js"

# Services
SERVICE_SET_SEGMENT_COLOR = "set_segment_color"
SERVICE_SET_SEGMENT_COLORS = "set_segment_colors"
SERVICE_PLAY_EFFECT = "play_effect"
SERVICE_STOP_EFFECT = "stop_effect"
SERVICE_SAVE_SEGMENTS_AS_EFFECT = "save_segments_as_effect"
SERVICE_SAVE_EFFECT = "save_effect"
SERVICE_DELETE_EFFECT = "delete_effect"
SERVICE_LIST_EFFECTS = "list_effects"
SERVICE_REFRESH_SCENES = "refresh_scenes"
SERVICE_SET_MUSIC_MODE = "set_music_mode"

DEFAULT_MUSIC_SENSITIVITY = 80

VERSION = "1.1.0"
