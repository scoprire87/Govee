from conftest import load

models = load("models")

DEVICE = {
    "sku": "H619A",
    "device": "AA:BB:CC:DD:EE:FF:00:11",
    "deviceName": "Striscia TV",
    "type": "devices.types.light",
    "capabilities": [
        {"type": "devices.capabilities.on_off", "instance": "powerSwitch"},
        {"type": "devices.capabilities.range", "instance": "brightness",
         "parameters": {"range": {"min": 1, "max": 100}}},
        {"type": "devices.capabilities.color_setting", "instance": "colorTemperatureK",
         "parameters": {"range": {"min": 2700, "max": 6500}}},
        {"type": "devices.capabilities.segment_color_setting", "instance": "segmentedColorRgb",
         "parameters": {"fields": [
             {"fieldName": "segment", "elementRange": {"min": 0, "max": 14}},
             {"fieldName": "rgb"}]}},
        {"type": "devices.capabilities.music_setting", "instance": "musicMode",
         "parameters": {"dataType": "STRUCT", "fields": [
             {"fieldName": "musicMode", "dataType": "ENUM",
              "options": [{"name": "Energic", "value": 5}, {"name": "Rhythm", "value": 3}]},
             {"fieldName": "sensitivity", "range": {"min": 0, "max": 100}},
             {"fieldName": "autoColor", "options": [{"name": "on", "value": 1}, {"name": "off", "value": 0}]},
             {"fieldName": "rgb"}]}},
        {"type": "devices.capabilities.dynamic_scene", "instance": "snapshot",
         "parameters": {"options": [{"name": "Sera", "value": 123}]}},
    ],
}


def test_device_parsing():
    dev = models.GoveeDevice.from_api(DEVICE)
    assert dev.is_light
    assert dev.segment_count == 15
    assert dev.color_temp_range == (2700, 6500)
    assert not dev.supports_segment_brightness
    assert dev.cap_type("colorRgb") == "devices.capabilities.color_setting"
    assert [s.name for s in dev.static_scenes()] == ["Sera"]
    assert len(dev.state.segment_colors) == 15
    assert dev.music_modes() == [("Energic", 5), ("Rhythm", 3)]
    assert dev.supports_music and dev.music_has_auto_color and dev.music_has_rgb


def test_apply_state():
    dev = models.GoveeDevice.from_api(DEVICE)
    dev.apply_state({"capabilities": [
        {"instance": "online", "state": {"value": True}},
        {"instance": "powerSwitch", "state": {"value": 1}},
        {"instance": "brightness", "state": {"value": 42}},
        {"instance": "colorRgb", "state": {"value": 0xFF8000}},
        {"instance": "colorTemperatureK", "state": {"value": 0}},
    ]})
    assert dev.state.is_on is True
    assert dev.state.brightness == 42
    assert dev.state.rgb == (255, 128, 0)
    assert dev.state.color_temp_k is None


def test_rgb_int_roundtrip():
    assert models.rgb_to_int((1, 2, 3)) == 0x010203
    assert models.int_to_rgb(0x010203) == (1, 2, 3)


def test_parse_segments():
    assert models.parse_segments("all", 4) == [0, 1, 2, 3]
    assert models.parse_segments("0-2, 5, 9", 8) == [0, 1, 2, 5]
    assert models.parse_segments([3, "1-2"], 8) == [1, 2, 3]
    assert models.parse_segments(2, 8) == [2]


def test_parse_scene_options():
    payload = {"capabilities": [{"instance": "lightScene", "parameters": {"options": [
        {"name": "Aurora", "value": {"paramId": 1, "id": 2}}]}}]}
    scenes = models.parse_scene_options(payload)
    assert scenes[0].name == "Aurora" and scenes[0].value == {"paramId": 1, "id": 2}
