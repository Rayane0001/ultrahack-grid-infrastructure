"""V2: a figure or date with no allowed origin gets the line rejected; a reading line holds no digit."""
from onrecord.verify import check_line, fill, model_counts, stray_figures


def test_code_filled_values_pass():
    text, allowed = fill("{unit} stopped at {t}: {mw} MW lost.", unit="Tihange 3", t="18:54", mw="1,030")
    assert check_line(text, kind="fact", allowed=allowed) == []


def test_injected_figure_rejected():
    text, allowed = fill("{unit} stopped: {mw} MW lost.", unit="Tihange 3", mw="1,030")
    assert stray_figures(text + " Prices may reach 5,000 EUR/MWh.", allowed) == ["5,000"]
    assert check_line(text.replace("1,030", "1,031"), kind="fact", allowed=allowed)


def test_reading_with_digit_rejected():
    assert check_line("The shortfall was driven by about 1 GW of outages.", kind="reading")
    assert check_line("The shortfall was driven mostly by the outage.", kind="reading") == []
    assert model_counts("Three forced outages drove the shortfall.")  # a count, in words (10 Dec 2026)
    assert model_counts("Drie onbeschikbaarheden, onze grootste zorg.") == ["count written by the model: Drie"]


def test_figures_inside_verified_quote_allowed():
    quote = "lower aFRR costs compared to 2024"
    assert stray_figures(f'Febeliec, supports: "{quote}"', [quote]) == []
