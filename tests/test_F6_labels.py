"""F6: templates and labels exist in the 4 languages, with the same placeholders; numbers and times per language."""
import re
import string
from pathlib import Path

from onrecord import render
from onrecord.render import LANGS, eur, labels, mw, num, t, when


def test_every_label_in_four_languages_same_placeholders():
    for key, by_lang in labels().items():
        assert set(by_lang) == set(LANGS), key
        if isinstance(by_lang["en"], str):
            fields = {f for lang in LANGS for _, f, _, _ in string.Formatter().parse(by_lang[lang]) if f}
            for lang in LANGS:
                assert {f for _, f, _, _ in string.Formatter().parse(by_lang[lang]) if f} == fields, (key, lang)


def test_numbers_and_times_per_language():
    assert eur(1234.34, "en") == "1,234.34 EUR/MWh"
    assert eur(1234.34, "nl") == "1.234,34 EUR/MWh"
    assert num(-15000, "fr") == "-15 000"
    assert mw(93, "de", signed=True) == "+93 MW"
    assert when("2026-11-09T17:54:00Z", "en") == "9 November 2026, 18:54 (Belgian time)"
    assert when("2026-07-01T12:00:00Z", "fr") == "1 juillet 2026, 14:00 (heure belge)"


def test_t_returns_allowed_values():
    text, allowed = t("de", "stale", source="ods134", since="2. Dezember 2026")
    assert text == "ods134 nicht aktuell seit 2. Dezember 2026." and allowed == ["ods134", "2. Dezember 2026"]



def test_no_label_defined_twice():
    """YAML keeps the last of two equal keys silently: one agent's words replaced another's ("more", 9 Dec)."""
    keys = re.findall(r"^(\w+):", (Path(render.__file__).with_name("labels.yaml")).read_text("utf-8"), re.M)
    assert sorted(k for k in set(keys) if keys.count(k) > 1) == []


def test_profile_names_in_the_answers_language():
    """Jury pass, 10 Dec 2026: "Storage and new entrants" inside French answers."""
    from onrecord.tags import label, profiles

    for p in profiles().values():
        assert all(label(p, lang) != p["label"] for lang in ("fr", "nl", "de"))
    assert label(profiles()["storage"], "fr") == "Stockage et nouveaux entrants"
