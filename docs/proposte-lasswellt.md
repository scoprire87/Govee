# Proposte per lasswellt/govee-homeassistant

Bozze di issue da aprire su https://github.com/lasswellt/govee-homeassistant/issues/new
Una issue per proposta, in quest'ordine (la prima è la più utile e la più semplice da accettare).
Prima di aprirle controlla che nel frattempo non ne esistano di simili.

Il codice di riferimento è in questo repository (`custom_components/govee_plus`): puoi linkarlo se il repository è pubblico.

---

## Issue 1 — Segment colors over LAN (ptReal)

**Title:** Feature request: send segment colors over LAN (ptReal) when LAN control is available

**Body:**

### Problem
Segment colors always go through the cloud API (`segmentedColorRgb`). Painting a gradient on a strip with many segments needs one request per distinct color, which quickly hits the rate limit (100/min, 10,000/day). Issue #310 also shows the cloud ignoring segments 16–30 on some models.

### Proposal
When the device has LAN control enabled, send segment colors as raw BLE packets wrapped in the LAN `ptReal` command (UDP port 4003, `{"msg":{"cmd":"ptReal","data":{"command":[<base64>, ...]}}}`), and fall back to the cloud otherwise.

Packet used for segment color (20 bytes, XOR checksum in the last byte):

```
33 05 15 01 RR GG BB 00 00 00 00 00 <segment mask, little endian, 2+ bytes> ... padding ... XOR
```

Older RGBIC models use `33 05 0B RR GG BB <mask>`. Segment brightness: `33 05 15 02 <0-100> <mask>`.
Several packets fit in one `ptReal` message, so a full 30-segment gradient is a single UDP datagram instead of up to 30 cloud requests.

### Notes
- This is the same packet format the Govee app sends over BLE, so it is model dependent: a per-device option to choose the packet variant (or disable LAN segments) helps.
- Reference implementation: `lan.py` and `coordinator.async_set_segments` in https://github.com/scoprire87/Govee
- Used on an H7020 (30 segments); other models need confirmation.

---

## Issue 2 — Custom effects created in Home Assistant

**Title:** Feature request: user-defined effects (static patterns, gradients, simple animations) run by Home Assistant

### Problem
Effects are limited to the Govee-side scenes and DIY scenes. The public API cannot create DIY scenes, so users cannot build their own patterns from Home Assistant.

### Proposal
A small effect engine in the integration:
- Effects stored in `.storage` and shown in the light's `effect_list` (e.g. under a "Custom" group).
- Types: `static` (one color per segment), `gradient`, `gradient_flow`, `rainbow`, `chase`, `breathe`, `twinkle`, `frames` (step-by-step list of colors with hold times).
- Services: `save_effect`, `delete_effect`, `list_effects` (response), `play_effect`, `stop_effect`, `save_segments_as_effect` (save the current segment colors).
- Static effects are applied once (cloud or LAN). Animated effects run only over LAN (ptReal, see the LAN segments request), sending only the segments that changed each frame; over the cloud they would burn the rate limit.

### Notes
- Rendering is pure Python and unit tested: `render(effect, segment_count, t)` returns one RGB value per segment, so it is easy to test without devices.
- Reference: `effects.py`, `effect_store.py` and `coordinator._async_run_animation` in https://github.com/scoprire87/Govee

---

## Issue 3 — Scene categories

**Title:** Feature request: group scenes by category (Nature, Weather, Life, Emotion, Festival) like the Govee Home app

### Problem
Devices expose 80+ scenes as one flat list, which is hard to browse in the dropdown and in `effect_list`.

### Proposal
The public API returns scenes without categories, so derive the category from the scene name: an exact-name table for the common Govee scenes, keyword matching as fallback, and an "Other" bucket. Then:
- Prefix effect names (`Nature › Aurora`) or expose an `effect_categories` attribute (category → list of effects) that cards can use.
- Optionally a "scene category" select that filters the scene select.

Reference: `categories.py` in https://github.com/scoprire87/Govee (79 scenes of an H7020 all categorized, tested).

---

## Issue 4 — Segment editor card

**Title:** Feature request: Lovelace card to select and color segments like the Govee Home app

### Proposal
A card shipped with the integration (served as a static path and loaded with `add_extra_js_url`), no external dependencies:
- Strip view with one box per segment: click, drag or shift-click to select.
- Color presets, color picker, brightness for the selected segments, two-color gradient over the selection.
- Category + effect pickers, "save as effect".
- Reads `segment_count` / segment colors from the light attributes.

Reference: `frontend/govee-plus-segment-card.js` in https://github.com/scoprire87/Govee
