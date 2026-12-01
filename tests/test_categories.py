from conftest import load

cat = load("categories")


def test_known_scenes():
    assert cat.scene_category("Aurora") == "Natura"
    assert cat.scene_category("Spring Rain") == "Meteo"
    assert cat.scene_category("Christmas Wreath") == "Feste"
    assert cat.scene_category("Halloween D") == "Feste"
    assert cat.scene_category("Romantic") == "Emozioni"
    assert cat.scene_category("Dancing") == "Vita"


def test_keywords_and_fallback():
    assert cat.scene_category("Purple Ocean Night") == "Natura"
    assert cat.scene_category("Zzz unknown") == "Altre scene"


def test_labels_roundtrip():
    label = cat.effect_label("Natura", "Aurora")
    assert label == "Natura › Aurora"
    assert cat.split_label(label) == ("Natura", "Aurora")
    assert cat.split_label("plain") == (None, "plain")
