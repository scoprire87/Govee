"""End-to-end tests with a real Home Assistant core and a mocked Govee cloud.

Needs: pip install pytest-homeassistant-custom-component
"""

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from conftest import ensure_custom_components_path, load  # noqa: E402
from test_models import DEVICE  # noqa: E402

models = load("models")


@pytest.fixture(autouse=True)
def auto_enable(enable_custom_integrations):
    ensure_custom_components_path()
    yield


@pytest.fixture
def api():
    from custom_components.govee_plus.models import GoveeDevice, SceneOption

    with patch("custom_components.govee_plus.GoveeCloudApi") as cls:
        inst = cls.return_value
        inst.get_devices = AsyncMock(return_value=[GoveeDevice.from_api(DEVICE)])
        inst.get_state = AsyncMock(return_value={"capabilities": [
            {"instance": "powerSwitch", "state": {"value": 1}},
            {"instance": "brightness", "state": {"value": 50}},
            {"instance": "colorRgb", "state": {"value": 0x00FF00}},
        ]})
        inst.get_scenes = AsyncMock(return_value=[
            SceneOption("Aurora", "lightScene", {"paramId": 1, "id": 2})])
        inst.get_diy_scenes = AsyncMock(return_value=[SceneOption("Mio DIY", "diyScene", 77)])
        inst.control = AsyncMock()
        inst.rate_limited_for = 0
        inst.rate_limit_remaining = None
        yield inst


async def _setup(hass, options=None):
    entry = MockConfigEntry(domain="govee_plus", data={"api_key": "k"}, options=options or {})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _find(hass):
    return sorted(s.entity_id for s in hass.states.async_all("light"))


async def test_setup_entities_and_effects(hass, api):
    await _setup(hass)
    ids = _find(hass)
    assert len(ids) == 16  # main light + 15 segments
    main = hass.states.get("light.striscia_tv")
    assert main.state == "on"
    assert main.attributes["segment_count"] == 15
    effects = main.attributes["effect_list"]
    assert "Natura › Aurora" in effects
    assert "DIY › Mio DIY" in effects
    assert "Snapshot › Sera" in effects
    assert "Musica › Energic" in effects
    assert effects.index("Natura › Aurora") < effects.index("Musica › Energic")
    cats = main.attributes["effect_categories"]
    assert cats["Musica"] == ["Musica › Energic", "Musica › Rhythm"]
    assert hass.states.get("number.striscia_tv_sensibilita_musica") or hass.states.get(
        "number.striscia_tv_music_sensitivity")


async def test_scene_and_segments(hass, api):
    await _setup(hass)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": "light.striscia_tv", "effect": "Natura › Aurora"},
        blocking=True)
    api.control.assert_awaited_with(
        api.control.await_args.args[0], "lightScene", {"paramId": 1, "id": 2})

    api.control.reset_mock()
    await hass.services.async_call(
        "govee_plus", "set_segment_color",
        {"entity_id": "light.striscia_tv", "segments": "0-2", "rgb_color": [255, 0, 0]},
        blocking=True)
    api.control.assert_awaited_once()
    assert api.control.await_args.args[1:] == (
        "segmentedColorRgb", {"segment": [0, 1, 2], "rgb": 0xFF0000})
    await hass.async_block_till_done()
    seg = hass.states.get("light.striscia_tv_segmento_1") or hass.states.get("light.striscia_tv_segment_1")
    assert seg is not None and seg.attributes["rgb_color"] == (255, 0, 0)

    # gradient over the cloud -> colors reduced to stay under the rate limit
    api.control.reset_mock()
    await hass.services.async_call(
        "govee_plus", "set_segment_colors",
        {"entity_id": "light.striscia_tv", "colors": [[255, 0, 0], [0, 0, 255]], "mode": "gradient"},
        blocking=True)
    assert api.control.await_count == 5


async def test_custom_effects(hass, api):
    await _setup(hass)
    resp = await hass.services.async_call(
        "govee_plus", "save_effect",
        {"name": "Tramonto", "type": "gradient", "colors": [[255, 60, 0], [80, 0, 255]]},
        blocking=True, return_response=True)
    assert resp["effect"]["name"] == "Tramonto"
    await hass.async_block_till_done()
    main = hass.states.get("light.striscia_tv")
    assert "Personalizzati › Tramonto" in main.attributes["effect_list"]

    api.control.reset_mock()
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": "light.striscia_tv", "effect": "Personalizzati › Tramonto"},
        blocking=True)
    assert api.control.await_count == 5
    assert hass.states.get("light.striscia_tv").attributes["effect"] == "Personalizzati › Tramonto"

    # animated effects need LAN
    from homeassistant.exceptions import HomeAssistantError
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "govee_plus", "play_effect",
            {"entity_id": "light.striscia_tv", "effect": {"type": "rainbow"}}, blocking=True)

    await hass.services.async_call(
        "govee_plus", "save_segments_as_effect",
        {"entity_id": "light.striscia_tv", "name": "Copia"}, blocking=True)
    listed = await hass.services.async_call(
        "govee_plus", "list_effects", {}, blocking=True, return_response=True)
    assert {e["name"] for e in listed["effects"]} == {"Tramonto", "Copia"}

    await hass.services.async_call("govee_plus", "delete_effect", {"name": "Copia"}, blocking=True)


async def test_animated_effect_over_lan(hass, api):
    entry = await _setup(hass, {"lan_enabled": True, "lan_ips": {DEVICE["device"]: "192.168.1.50"}})
    coord = entry.runtime_data
    sent = []

    async def fake_send(ip, cmd, data):
        sent.append((ip, cmd, data))

    coord.lan.send = fake_send
    await hass.services.async_call(
        "govee_plus", "play_effect",
        {"entity_id": "light.striscia_tv", "effect": {"type": "rainbow", "duration": 2, "interval": 0.1}},
        blocking=True)
    await asyncio.sleep(0.35)
    assert hass.states.get("light.striscia_tv").attributes["effect_running"] is True
    await hass.services.async_call(
        "govee_plus", "stop_effect", {"entity_id": "light.striscia_tv"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("light.striscia_tv").attributes["effect_running"] is False
    pt = [s for s in sent if s[1] == "ptReal"]
    assert len(pt) >= 2 and all(s[0] == "192.168.1.50" for s in pt)
    api.control.assert_not_awaited()
    await hass.config_entries.async_unload(entry.entry_id)


async def test_config_flow(hass):
    with patch("custom_components.govee_plus.config_flow._validate", AsyncMock(return_value=1)), \
         patch("custom_components.govee_plus.async_setup_entry", AsyncMock(return_value=True)), \
         patch("custom_components.govee_plus.async_unload_entry", AsyncMock(return_value=True)):
        result = await hass.config_entries.flow.async_init("govee_plus", context={"source": "user"})
        assert result["type"] == "form"
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"api_key": "abc"})
        assert result["type"] == "create_entry"
        assert result["data"] == {"api_key": "abc"}
        await hass.config_entries.async_remove(result["result"].entry_id)


async def test_music_mode(hass, api):
    await _setup(hass)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": "light.striscia_tv", "effect": "Musica › Rhythm"},
        blocking=True)
    assert api.control.await_args.args[1:] == (
        "musicMode", {"musicMode": 3, "sensitivity": 80, "autoColor": 1})
    await hass.services.async_call(
        "govee_plus", "set_music_mode",
        {"entity_id": "light.striscia_tv", "mode": "energic", "sensitivity": 40,
         "auto_color": False, "rgb_color": [255, 0, 0]}, blocking=True)
    assert api.control.await_args.args[2] == {
        "musicMode": 5, "sensitivity": 40, "autoColor": 0, "rgb": 0xFF0000}
    assert hass.states.get("light.striscia_tv").attributes["effect"] == "Musica › Energic"
    # bare scene name is accepted too
    await hass.services.async_call(
        "govee_plus", "play_effect", {"entity_id": "light.striscia_tv", "name": "Aurora"},
        blocking=True)
    assert api.control.await_args.args[1] == "lightScene"


async def test_lan_ip_from_govee_light_local(hass, api):
    from types import SimpleNamespace

    local = MockConfigEntry(domain="govee_light_local", data={})
    local.add_to_hass(hass)
    local.runtime_data = SimpleNamespace(devices=[SimpleNamespace(
        ip="192.168.1.77", fingerprint=DEVICE["device"].lower(), sku="H619A")])
    entry = await _setup(hass)
    coord = entry.runtime_data
    sent = []

    async def fake_send(ip, cmd, data):
        sent.append((ip, cmd))

    coord.lan.send = fake_send
    state = hass.states.get("light.striscia_tv")
    assert state.attributes["lan_ip"] == "192.168.1.77"
    assert state.attributes["lan_source"] == "govee_light_local"
    api.control.reset_mock()
    await hass.services.async_call(
        "govee_plus", "set_segment_colors",
        {"entity_id": "light.striscia_tv", "colors": [[255, 0, 0], [0, 0, 255]], "mode": "gradient"},
        blocking=True)
    api.control.assert_not_awaited()
    assert sent and sent[0] == ("192.168.1.77", "ptReal")
    await hass.config_entries.async_unload(entry.entry_id)


async def test_rate_limit_keeps_entities_available(hass, api):
    from homeassistant.exceptions import HomeAssistantError
    from custom_components.govee_plus.api import GoveeRateLimitError

    entry = await _setup(hass)
    api.control.side_effect = GoveeRateLimitError(42)
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": "light.striscia_tv"}, blocking=True)
    assert err.value.translation_key == "rate_limited"
    api.get_state.side_effect = GoveeRateLimitError(42)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("light.striscia_tv").state != "unavailable"
