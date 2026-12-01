"""Group Govee app scenes into categories, like the tabs of the Govee Home app.

The public Govee API returns scenes as a flat list without categories, so the
category is derived from the scene name: first an exact match, then keywords.
"""

from __future__ import annotations

import re

CAT_NATURE = "Natura"
CAT_LIFE = "Vita"
CAT_EMOTION = "Emozioni"
CAT_FESTIVAL = "Feste"
CAT_WEATHER = "Meteo"
CAT_OTHER = "Altre scene"
CAT_DIY = "DIY"
CAT_SNAPSHOT = "Snapshot"
CAT_MUSIC = "Musica"
CAT_CUSTOM = "Personalizzati"

# Order in which categories are shown
CATEGORY_ORDER = [
    CAT_NATURE,
    CAT_WEATHER,
    CAT_LIFE,
    CAT_EMOTION,
    CAT_FESTIVAL,
    CAT_OTHER,
    CAT_MUSIC,
    CAT_DIY,
    CAT_SNAPSHOT,
    CAT_CUSTOM,
]

SEPARATOR = " › "

_EXACT: dict[str, str] = {}


def _add(category: str, names: str) -> None:
    for name in names.split("|"):
        _EXACT[name.strip().lower()] = category


_add(
    CAT_NATURE,
    "Twilight|Meteor|Nebula|Aurora|Sunset Glow|Night|Moonlight|Spring|Summer|Fall|"
    "Autumn|Winter|Sea bottom|Wave|Firefly|Deep sea|Desert|Karst Cave|Forest|Glacier|"
    "Cornfield|Flower Field|Tree shadow|Cherry blossoms|Ripple|Rustling leaves|Devour|"
    "Desert B|Sand Grains|Sunrise|Sunset|Starry Sky|Ocean|Lake|Volcano|Lava|Fire|"
    "Flame|Lightning|Galaxy|Universe|Milky Way|Mountain|Grassland|Jungle|Stream|"
    "Waterfall|Breeze|Dusk|Dawn|Morning|Afternoon|Evening|Star|Stars|Moon",
)
_add(
    CAT_WEATHER,
    "Warm Sun|Cloudy|Sunny|Rain|Snowing|Snow|Thick Fog|Fog|Windy Day|"
    "Rainbow After the Rain|Spring Rain|Thunder|Thunderstorm|Storm|Hail|Drizzle|"
    "Overcast",
)
_add(
    CAT_LIFE,
    "Rainbow|Illumination|Bright|Colorful|Candy|Flying|Spin|Dancing|Competition|"
    "Siren|Disco|Movie|Reading|Work|Study|Sleep|Game|Gaming|Sports|Fitness|Workout|"
    "Cooking|Dinner|Breakfast|Night Light|Wake up|Energetic|Bloom|Stacking|Swing|"
    "Marquee|Gradient|Fade|Breathe|Flash|Strobe|Chase|Fireworks|Racing|Video",
)
_add(
    CAT_EMOTION,
    "Candlelight|Dreamland|Cheerful|Meditation|Heartbeat|Romantic|Mild|Dreamlike|"
    "Healing|Relax|Relaxing|Calm|Happy|Sweet|Warm|Cozy|Lonely|Sad|Passion|Excited|"
    "Love|Dating|Yoga|Tender",
)
_add(
    CAT_FESTIVAL,
    "Easter|Easter B|Halloween|Halloween B|Halloween C|Christmas|Christmas B|Carnival|"
    "Party|Christmas Tree|Sled|Christmas Gift|Candy Cane|Father's Day|Mother's Day|"
    "Birthday|Ghost|Saint Patrick's Day|Thanksgiving|Christmas Wreath|Beer Festival|"
    "Christmas Bell|Valentine's Day|New Year|New Year's Eve|Independence Day|"
    "Spring Festival|Lantern Festival|Ramadan|Diwali|Hanukkah|Graduation|Wedding|"
    "Celebration|Pumpkin|Santa|Snowman|Reindeer|Firecracker",
)

_KEYWORDS: list[tuple[str, str]] = [
    (CAT_FESTIVAL, r"christmas|xmas|halloween|easter|valentine|thanksgiving|"
     r"birthday|festival|new year|santa|day$|holiday|party|carnival|wedding"),
    (CAT_WEATHER, r"rain|snow|fog|cloud|wind|storm|thunder|sunny|weather"),
    (CAT_NATURE, r"sea|ocean|forest|desert|flower|leaf|leaves|tree|sky|star|moon|"
     r"sun|wave|river|lake|aurora|meteor|nebula|glacier|cave|fire|spring|summer|"
     r"autumn|fall|winter|night"),
    (CAT_EMOTION, r"romantic|love|heart|dream|relax|calm|medita|heal|cozy|mood"),
]


def scene_category(name: str) -> str:
    """Return the category of an app scene from its name."""
    key = name.strip().lower()
    if key in _EXACT:
        return _EXACT[key]
    # "Christmas C", "Halloween 2" ... -> base name
    base = re.sub(r"\s+([a-z]|\d+)$", "", key)
    if base in _EXACT:
        return _EXACT[base]
    for category, pattern in _KEYWORDS:
        if re.search(pattern, key):
            return category
    return CAT_OTHER


def effect_label(category: str, name: str) -> str:
    """Name shown in the effect list, e.g. 'Natura › Aurora'."""
    return f"{category}{SEPARATOR}{name}"


def split_label(label: str) -> tuple[str | None, str]:
    """Inverse of effect_label."""
    if SEPARATOR in label:
        category, name = label.split(SEPARATOR, 1)
        return category, name
    return None, label


def category_sort_key(category: str) -> int:
    try:
        return CATEGORY_ORDER.index(category)
    except ValueError:
        return len(CATEGORY_ORDER)
