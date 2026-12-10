"""Builds on-record-pitch.pptx: 7 slides, 3 minutes, then a hidden technical slide.
`python pitch/build_deck.py [preview dir]`.

Every figure on a slide is in docs/pitch-numbers.md or on the deployed /scoreboard (run of 10 Dec 2026, 01:03).
Objects whose name starts with "!!" exist on neighbouring slides: PowerPoint's Morph moves them.
"""
import csv
import sys
from pathlib import Path

from deckkit import Deck, H, W
from notes import NOTES

HERE = Path(__file__).parent
BG, PANEL, RULE = "070B14", "0F1829", "263857"
WHITE, MUTED, CYAN, YELLOW, RED, INK = "F4F7FB", "9AA8BF", "35D6E6", "FFD200", "E5484D", "16140F"
SOURCES = ["Elia Open Data", "CREG decisions", "Consultation letters", "ACER consultations", "Outage notices",
           "Day-ahead prices", "Press"]
d = Deck(HERE / "assets")


def start(n, transition=None, net=(-1, -.6, 15.3, .5), ms=900, hidden=False):
    d.slide(BG, transition, ms, NOTES[n - 1], hidden)
    d.pic("bg.png", 0, 0, W, H, name="bg")
    d.pic("net.png", net[0], net[1], net[2], name="!!net", alpha=net[3])
    d.txt(.7, .42, 3, .3, "ON RECORD", size=12, color=YELLOW, font_="bold", track=200)


def corner(text="Challenge 1 · Market Intelligence"):
    d.txt(8.63, .42, 4, .3, text, size=11, color=MUTED, align="r")


def signal(x, y, color=YELLOW, size=.26):
    d.box(x - size / 2, y - size / 2, size, size, fill=color, oval=True, glow=color, name="!!signal")


def title(text, y=.95, w=11.9, size=36, h=None):
    d.txt(.7, y, w, h or .7, text, size=size, font_="head", spacing=.95, name="title")


def label(x, y, w, text, color=CYAN):
    d.txt(x, y, w, .26, text.upper(), size=12, color=color, font_="bold", track=120)


def chip(i, x, y, w, h, size):
    d.box(x, y, w, h, fill=PANEL, line=RULE, radius=h / 2, name=f"!!src{i}", text=SOURCES[i], size=size)


def strip(y, steps):
    """A row of five stages; a stage is (name, who does it, accent)."""
    w, gap = 2.2, .235
    for i, (name, who, accent) in enumerate(steps):
        x = .7 + i * (w + gap)
        d.box(x, y, w, .62, fill=PANEL, line=accent, lw=1.25, radius=.12,
              text=[[(name, {"font_": "bold", "color": WHITE}), ("  " + who, {"color": accent})]], size=13)
        if i:
            d.txt(x - gap, y, gap, .62, "›", size=18, color=MUTED, align="c", anchor="m")


# 1 HOOK: the real imbalance price of 9 November 2026
start(1, net=(-1, -.6, 15.3, .32))
corner()
rows = list(csv.DictReader(open(HERE / "assets" / "spike.csv")))
price = [float(r["price"]) for r in rows]
peak = price.index(max(price))
assert rows[peak]["time"].endswith("19:30") and round(max(price), 2) == 1234.34, rows[peak]
x0, x1, base, top = .7, 12.63, 6.45, 3.75
xs = [x0 + (x1 - x0) * i / len(rows) for i in range(len(rows) + 1)]


def py(v):
    return base - (base - top) * v / 1300


at = {r["time"][11:]: xs[i] for i, r in enumerate(rows)}
stop = at["18:45"] + (at["19:00"] - at["18:45"]) * 9 / 15  # 18:54
d.line(x0, base, x1, base, RULE)
d.line(stop, top - .1, stop, base, CYAN, 1.25, dash=True)
d.poly([p for i, v in enumerate(price) for p in ((xs[i], py(v)), (xs[i + 1], py(v)))], WHITE, 2.25, name="price")
signal(xs[peak], py(max(price)), RED)
for hh in ("15:00", "21:00", "00:00"):
    d.txt(at[hh] - .5, base + .1, 1, .25, hh, size=11, color=MUTED, align="c")
d.txt(stop - 3.4, base + .1, 3.3, .25, "18:54  Tihange 3 stops: 1,030 MW lost", size=11, color=CYAN, align="r")
d.txt(xs[peak] - .12, py(max(price)) - .62, 3, .4, "1,234 EUR/MWh", size=18, color=RED, font_="bold")
title([[("18:54", {"color": CYAN}), "  A reactor stops."], [("19:30", {"color": RED}), "  Power costs 1,234 EUR/MWh."]],
      y=1.0, size=44, h=1.7)
d.txt(8.3, 4.05, 4.33, 1.5, ["The next morning, everyone asks:",
                              [("what happened, and has it happened before?", {"color": YELLOW})]],
      size=20, font_="head", align="r", after=2)
d.txt(.7, 6.92, 11, .25, "Belgian imbalance price per quarter-hour, 9 November 2026, Belgian time. "
      "Data: Elia Open Data (ods134), CC BY 4.0.", size=10, color=MUTED)

# 2 PROBLEM: zoom into the network; the sources are scattered
start(2, "morph", net=(-9.5, -6.2, 30, .55), ms=1000)
corner()
title("The answer is public. It is scattered.")
for i, (head, body) in enumerate([
        ("Scattered", "Registers, regulators, consultation letters, press. In four languages."),
        ("Slow", "Colleagues depend on someone else, or wait for the next update."),
        ("Hard to trust", "An AI summary you must re-check saves no time.")]):
    label(.7, 2.3 + i * 1.3, 5, head)
    d.txt(.7, 2.62 + i * 1.3, 5.2, .8, body, size=20)
d.txt(.7, 6.35, 5.6, .6, [[("Elia's brief, from interviews with colleagues: ", {"color": MUTED}),
                           "ask it myself · tailored to me · reliable · easy and familiar"]], size=12)
for i, (x, y, w) in enumerate([(7.0, 2.0, 2.2), (10.1, 2.55, 2.2), (8.2, 3.35, 2.6), (6.6, 4.5, 2.5),
                               (10.2, 4.15, 2.2), (9.2, 5.35, 2.3), (7.2, 5.95, 1.2)]):
    chip(i, x, y, w, .52, 14)
for lang, x, y in (("NL", 9.6, 2.1), ("FR", 12.0, 3.45), ("DE", 6.95, 3.5), ("EN", 11.95, 5.55)):
    d.txt(x, y, .5, .3, lang, size=14, color=CYAN, font_="bold")
signal(9.55, 4.6)

# 3 SOLUTION: the sources line up behind one ask box; two real answers
start(3, "morph", net=(-2.5, -1.2, 17, .3), ms=1000)
signal(6.7, 1.62)
title("Ask it yourself.\nThree lines, each with\nits source and its date.".split("\n"), y=1.2, w=5.7, size=32, h=1.75)
for y, text in ((3.3, "Asked in English, French, Dutch or German"),
                (3.77, "Answered only from a dated public record"),
                (4.24, "Filtered for your product: reserves, imbalance, storage, client relations"),
                (5.0, "Full brief, chart and meeting card on request")):
    d.box(.7, y + .09, .11, .11, fill=YELLOW, oval=True)
    d.txt(1.0, y, 5.2, .62, text, size=16)
d.txt(.7, 5.7, 5.6, .26, "35 public sources, each with its terms of use checked", size=12, color=MUTED)
x = .7
for i, w in enumerate((1.4, 1.4, 1.75, 1.75, 1.4, 1.5, .75)):
    if i == 3:
        x = .7
    chip(i, x, 6.05 if i < 3 else 6.5, w, .34, 10.5)
    x += w + .1
PHONES = (("p_spike.png", "Stay ahead of the market"), ("p_who.png", "Know the market parties"))
for i, (file, head) in enumerate(PHONES):
    px = 6.78 + i * 3.3
    label(px, .47, 2.9, head)
    d.box(px - .08, .87, 3.06, 7.2, fill=PANEL, line=RULE, radius=.3)
    d.pic(file, px, .95, 2.9, 6.75, src=(0, 300, 1170, None), radius=.22, name="!!shot" if i == 0 else "phone2")

# 4 WHAT IS DIFFERENT: zoom into one real line
start(4, "morph", net=(-4, -3, 20, .25), ms=1000)
corner()
title("The model never writes a figure or a name.")
d.txt(.7, 1.62, 11.9, .4, "It picks among facts that code can check. Code writes every line. "
      "What fails is dropped, and counted.", size=17, color=MUTED)
strip(2.3, [("Understand", "model", CYAN), ("Search", "code", YELLOW), ("Choose 3", "model, by id", CYAN),
            ("Verify", "code", YELLOW), ("Write", "code", YELLOW)])
d.txt(.7, 3.2, 4.3, .25, "One real line of an answer, enlarged, and its receipt", size=11, color=MUTED)
d.pic("p_spike.png", .7, 3.5, 4.0, src=(0, 2228, 1170, 790), radius=.08, name="!!shot")
d.pic("p_spike.png", .7, 6.27, 4.0, src=(0, 4620, 1170, 215), radius=.08, name="receipt")
signal(.7, 3.5)
for i, (big, text, small) in enumerate([
        ("334 of 340", "quotes found word for word in the party's own letter",
         "The 6 others are never shown."),
        ("66 figures", "in this one answer, each recomputed by code from a query you can open",
         "0 lines rejected, 2.1 s: printed on the receipt."),
        ("62%", "of party stances predicted from their past letters (77 of 125)",
         "Graded by a model. Guessing their exact points failed (12 of 64): shown, not offered.")]):
    y = 3.45 + i * 1.22
    d.txt(5.6, y - .06, 2.5, .6, big, size=28, color=YELLOW, font_="head")
    d.txt(8.2, y, 4.43, .6, text, size=15)
    d.txt(8.2, y + .6, 4.43, .5, small, size=12, color=MUTED)

# 5 TRUST: three cards, the live scoreboard, European principles
start(5, "fade", net=(-1, -3.5, 16, .2), ms=600)
corner()
title("Trust is measured, and the misses stay on screen.")
cards = [("Reliability", "1 of 42", "answers wrong on our fixed question set; the scoreboard shows which",
          ["97 of 97 lines: link and date", "Says so when it finds nothing",
           "Fact, quote, prediction: labelled"]),
         ("Usability", "3 lines", "first; the full brief only if you ask",
          ["Phone or desktop, no account", "English, French, Dutch, German", "Median answer: 1.5 s"]),
         ("Security and privacy", "0 persons", "named in 199 production answers, checked every night",
          ["Public sources only, terms checked", "Nothing behind a login or a paywall",
           "The model has no tools: it cannot act"])]
for i, (head, big, cap, lines) in enumerate(cards):
    x = .7 + i * 4.08
    d.box(x, 1.8, 3.78, 2.95, fill=PANEL, line=RULE, radius=.14, alpha=.92)
    label(x + .28, 2.0, 3.3, head)
    d.txt(x + .28, 2.3, 3.3, .6, big, size=32, color=YELLOW, font_="head")
    d.txt(x + .28, 2.93, 3.25, .5, cap, size=12, color=MUTED)
    d.txt(x + .28, 3.55, 3.3, 1.1, lines, size=14, after=4)
signal(.7, 1.8)
d.txt(.7, 5.0, 5, .25, "The tool's own scoreboard, live: run of 10 December 2026", size=11, color=MUTED)
d.pic("score_crop.png", .7, 5.3, 4.7, radius=.06, name="scoreboard")
label(5.9, 5.0, 6.7, "European AI and data principles")
d.txt(5.9, 5.32, 6.73, 1.3, [
    [("Data minimisation  ", {"font_": "bold"}), "organisations only; questions deleted after 30 days"],
    [("Transparency  ", {"font_": "bold"}), "every line shows its kind, its source and its date"],
    [("Human oversight  ", {"font_": "bold"}), "it informs; a person decides"]], size=14, after=5)
d.txt(5.9, 6.55, 6.73, .25, "Design choices, not a certification.", size=11, color=MUTED)

# 6 ONE QUESTION, START TO FINISH
start(6, "push", net=(-6, -2, 22, .22), ms=700)
corner()
title("One real question, start to finish.")
strip(1.72, [("35 sources", "public", CYAN), ("Collect", "5 min to weekly", CYAN), ("Dated record", "", CYAN),
             ("Verify", "code", YELLOW), ("3 lines", "+ receipt", YELLOW)])
signal(.7, 1.72)
SHOT_X, SHOT_Y, SHOT_W, TOP = 7.63, 2.6, 5.0, 292
d.pic("answer_desktop.png", SHOT_X, SHOT_Y, SHOT_W, src=(0, TOP, 1410, 1225), radius=.08, name="answer")
steps = [("What happened", "Tihange 3 stopped at 18:54: 1,030 MW lost. Price peak: 1,234.34 EUR/MWh.", 354),
         ("The evidence", "Elia Open Data, published 9 November 2026. Each figure opens its rows.", 459),
         ("Why it matters", "The deepest shortfall since 29 June 2024. Main driver: forced outages.", 614),
         ("How sure", "66 figures recomputed, 0 lines rejected. A source that is behind says so.", 790),
         ("What to watch", "5 earlier days compared. Spike alerts: 84% right on the 2026 backtest.", 919)]
for i, (head, text, at_px) in enumerate(steps):
    y = 2.55 + i * .9
    d.box(.7, y + .02, .4, .4, fill=YELLOW, oval=True, text=str(i + 1), size=13, color=INK, font_="bold")
    label(1.3, y, 5, head)
    d.txt(1.3, y + .27, 5.5, .56, text, size=14)
    d.box(SHOT_X - .46, SHOT_Y + (at_px - TOP) * SHOT_W / 1410 - .15, .34, .34, fill=YELLOW, oval=True,
          text=str(i + 1), size=11, color=INK, font_="bold")

# 7 SCALE AND CLOSE: the network opens
start(7, "morph", net=(-1.5, -1, 16.5, .4), ms=1100)
corner()
title("One edit to grow. No one to run it.")
for i, (head, text) in enumerate([("A source", "one entry in a file, with its terms of use"),
                                  ("A market", "one line: FR, NL and DE are already in"),
                                  ("A topic", "one word, in any of the four languages")]):
    label(.7, 2.06 + i * .72, 1.6, head)
    d.txt(2.2, 2.0 + i * .72, 4.6, .4, text, size=16)
d.txt(.7, 4.2, 6, .25, "Each addition is pinned by an automated test.", size=12, color=MUTED)
for i, (big, cap) in enumerate([("since 7 Dec", "live and unattended, on one small server"),
                                ("46 USD", "a month, at list price"), ("1.1 calls", "to the model per answer")]):
    d.txt(.7 + i * 2.1, 4.75, 2.0, .5, big, size=22, color=YELLOW, font_="head")
    d.txt(.7 + i * 2.1, 5.25, 1.85, .5, cap, size=11, color=MUTED)
nodes = {"BE": (9.3, 3.0), "FR": (8.0, 3.85), "NL": (9.9, 1.9), "DE": (11.3, 2.85)}
later = [(7.3, 2.2), (12.35, 1.75), (12.25, 3.95), (10.5, 4.15), (7.0, 3.1)]
for a, b in (("BE", "FR"), ("BE", "NL"), ("BE", "DE"), ("NL", "DE")):
    d.line(*nodes[a], *nodes[b], CYAN, 1.5)
for (x, y), near in zip(later, ("FR", "DE", "DE", "BE", "FR"), strict=True):
    d.line(x, y, *nodes[near], "3F5C85", 1, dash=True)
    d.box(x - .11, y - .11, .22, .22, fill=PANEL, line="3F5C85", lw=1.25, oval=True)
for code, (x, y) in nodes.items():
    if code == "BE":
        d.box(x - .34, y - .34, .68, .68, fill=YELLOW, oval=True, glow=YELLOW, name="!!signal",
              text=code, size=14, color=INK, font_="bold")
    else:
        d.box(x - .28, y - .28, .56, .56, fill=PANEL, line=CYAN, lw=1.5, oval=True, text=code, size=12, font_="bold")
d.txt(7.0, 4.55, 5.63, .25, "Day-ahead markets collected today. The next one is one line.", size=11, color=MUTED,
      align="r")
d.txt(.7, 5.95, 6.6, 1.0, ["Scattered public data in.",
                            [("Three lines you can put ", {}), ("on record", {"color": YELLOW}), (", out.", {})]],
      size=24, font_="head", spacing=.95)
d.box(10.83, 5.1, 1.8, 1.8, fill="FFFFFF", radius=.12)
d.pic("qr.png", 10.93, 5.2, 1.6, name="qr")
d.txt(7.4, 5.55, 3.2, .8, ["Now ask it", "your own question."], size=20, font_="head", align="r", spacing=.95)
d.txt(6.6, 6.5, 4.0, .25, "onrecord-c1.polandcentral.cloudapp.azure.com", size=11, color=CYAN, align="r")

# 8 HIDDEN: technology and how it is used, asked for by Elia for the incubation review (context.md, "Pitch")
start(8, net=(-1, -.6, 15.3, .12), hidden=True)
corner("Technical appendix · hidden slide")
title("How it is built, and what the model is allowed to do.", size=30)
COLUMNS = [
    ("Stack and operations", [
        "Python 3.12, FastAPI with server-rendered pages, SQLite.",
        "One Azure VM (Standard_B2als_v2) under systemd, over HTTPS: 46 USD a month at list price.",
        "A worker collects 35 public sources on a schedule, from every 5 minutes to weekly. "
        "A source is one entry in one file, with its terms of use.",
        "One core, four surfaces: web page, Teams bot, email, MCP server.",
        "Offline tests and the linter run on every push."]),
    ("The language model", [
        "At most two calls per answer: understand the question, then choose up to three facts by identifier. "
        "Measured: 1.1 calls per answer.",
        "It never writes a figure, a name or a quote. Code writes each line from the stored row, "
        "recomputes the figures and matches quotes word for word.",
        "No tools, no web access. A line that fails a check is dropped, and counted on the receipt.",
        "The provider is one setting, known to one file. Today: Nemotron, hosted by NVIDIA."]),
    ("Forecasts", [
        "Classical machine learning: gradient boosting (scikit-learn) on Elia Open Data. "
        "The language model takes no part in it.",
        "Price spike within 90 minutes: 84% of 1,631 alerts right on the 2026 test, "
        "against 71% for \"prices already high in the last hour\".",
        "Tomorrow's risky hours: 51% of 407 alerts right, against 35% for \"same hour yesterday\".",
        "What lost to its baseline is not shown: the day-ahead price forecast, "
        "and risky hours without day-ahead prices."])]
for i, (head, paras) in enumerate(COLUMNS):
    x = .7 + i * 4.08
    d.box(x, 1.75, 3.78, 4.5, fill=PANEL, line=RULE, radius=.14, alpha=.92)
    label(x + .28, 1.97, 3.3, head)
    d.txt(x + .28, 2.4, 3.25, 3.75, paras, size=12.5, after=7)
d.txt(.7, 6.45, 11.93, .6, [
    [("Inside Elia  ", {"font_": "bold", "color": CYAN}),
     "the same core can run in your tenant, as a Teams bot or an MCP server. "
     "Public sources only; organisations, never people."],
    [("Limits  ", {"font_": "bold", "color": CYAN}),
     "what does not work is listed in the README and on /scoreboard. The code and the README are handed over."]],
    size=13, after=4)

out = HERE / "on-record-pitch.pptx"
for w_ in d.save(out, sys.argv[1] if len(sys.argv) > 1 else HERE / "preview"):
    print("WARNING", w_)
print(out)
