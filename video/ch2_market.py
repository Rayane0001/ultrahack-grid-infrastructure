"""Part 2: Elia and the Belgian electricity market (docs/elia-context.md, docs/open-data-sources.md, spec §5.4, §9.1)."""
import json
from datetime import datetime, timedelta

from kit import *


def evening():
    """Belgian-time hours (UTC+1 in November) and the ods134 rows of 9 Nov 2026."""
    rows = json.loads((ROOT / "data" / "ods134_2026-11-09.json").read_text())
    day = datetime.fromisoformat("2026-11-09T00:00:00+00:00")
    hours = [(datetime.fromisoformat(r["datetime"]) - day + timedelta(hours=1)).total_seconds() / 3600 for r in rows]
    return hours, rows


class EliaGroup(Narrated):
    def construct(self):
        chapter(self, 2, "Elia and the Belgian electricity market", "Who runs the grid, how balance is kept, who sets the rules")
        h = heading("Elia: the transmission system operator")
        levels = VGroup(*[VGroup(T(f"{kv} kV", 26, AMBER if kv >= 30 else MUTED, bold=True),
                                 Line(LEFT, RIGHT * 4, color=AMBER if kv >= 30 else LINE, stroke_width=3 + kv / 40))
                                 .arrange(RIGHT, buff=0.3) for kv in [380, 220, 150, 70, 30, 10]]
                        ).arrange(DOWN, aligned_edge=LEFT, buff=0.3).to_edge(LEFT, buff=1.2).shift(DOWN * 0.3)
        brace = Brace(levels[:5], RIGHT, color=AMBER)
        tso = T("Elia Transmission Belgium\n30 to 380 kV", 26, AMBER, bold=True).next_to(brace, RIGHT)
        dso = T("distribution grids (DSOs)", 22, MUTED).next_to(levels[5], RIGHT, buff=0.4)
        with self.voice("Elia is the transmission system operator, or TSO, for Belgium. It runs the high-voltage "
                        "grid, from thirty to three hundred and eighty kilovolts."):
            self.play(FadeIn(h), LaggedStart(*[Create(l) for l in levels], lag_ratio=0.2), run_time=2)
            self.play(GrowFromCenter(brace), FadeIn(tso), FadeIn(dso), run_time=1)
        group = VGroup(card("Elia Transmission Belgium", "Belgian high-voltage grid", AMBER, w=4.4),
                       card("50Hertz", "North and east Germany", BLUE, w=4.4)).arrange(DOWN, buff=0.3)
        group.to_edge(RIGHT, buff=0.8).shift(DOWN * 0.3)
        users = chip("> 30 million end users", GREEN, 24).next_to(group, DOWN, buff=0.35)
        self.say("Elia Group also owns 50Hertz, the TSO for the north and east of Germany. Together they serve more "
                 "than thirty million end users.", FadeOut(tso), FadeOut(brace), FadeOut(dso),
                 FadeIn(group, shift=LEFT * 0.3), FadeIn(users), run_time=1.5)
        self.wipe()
        h = heading("Below the TSO: the DSOs")
        top = chip("Elia (TSO)", AMBER, 30).shift(UP * 1.4)
        dsos = VGroup(*[chip(s, BLUE, 26) for s in ["Fluvius", "ORES", "Resa", "Sibelga"]]).arrange(RIGHT, buff=0.5)
        homes = T("homes and small businesses", 26, MUTED).shift(DOWN * 2.2)
        lines = VGroup(*[Line(top.get_bottom(), d.get_top(), color=LINE) for d in dsos],
                       *[Line(d.get_bottom(), homes.get_top(), color=LINE) for d in dsos])
        self.say("Below the transmission grid sit the distribution system operators, the DSOs, such as Fluvius in "
                 "Flanders, and ORES, Resa and Sibelga. They bring power to homes and small businesses.",
                 FadeIn(h), FadeIn(top), LaggedStart(*[FadeIn(d) for d in dsos], lag_ratio=0.3), Create(lines),
                 FadeIn(homes), run_time=3)
        self.wipe()


class Balancing(Narrated):
    def construct(self):
        h = heading("One hard rule: balance, every moment")
        pivot = Triangle(color=MUTED, fill_opacity=1, fill_color=LINE).scale(0.4).shift(DOWN * 0.8)
        beam = VGroup(Line(LEFT * 4, RIGHT * 4, color=FG, stroke_width=6),
                      T("generation", 28, GREEN, bold=True).shift(LEFT * 3 + UP * 0.4),
                      T("consumption", 28, BLUE, bold=True).shift(RIGHT * 3 + UP * 0.4)).shift(DOWN * 0.35)
        hz = ValueTracker(50.0)
        freq = T("50.00 Hz", 60, GREEN, bold=True).shift(UP * 1.6)
        freq.add_updater(lambda m: m.become(T(f"{hz.get_value():.2f} Hz", 60,
                                              GREEN if abs(hz.get_value() - 50) < 0.02 else RED, bold=True).move_to(m)))
        with self.voice("The grid has one hard rule: at every moment, generation must equal consumption. When they "
                        "drift apart, the frequency moves away from fifty hertz."):
            self.play(FadeIn(h), FadeIn(pivot), Create(beam[0]), FadeIn(beam[1:]), FadeIn(freq), run_time=1.5)
            self.wait(1.5)
            self.play(Rotate(beam, -0.12, about_point=pivot.get_top()), hz.animate.set_value(49.93), run_time=1.5)
            self.play(Rotate(beam, 0.12, about_point=pivot.get_top()), hz.animate.set_value(50.0), run_time=1.5)
        freq.clear_updaters()
        self.wipe()
        h = heading("Balance responsible parties (BRPs)")
        vals = [120, -260, 80, -310, -90, 40]
        brps = VGroup()
        for i, v in enumerate(vals):
            bar = Rectangle(width=0.8, height=abs(v) / 150, fill_color=GREEN if v > 0 else RED, fill_opacity=1, stroke_width=0)
            bar.move_to(ORIGIN, aligned_edge=DOWN if v > 0 else UP)
            brps.add(VGroup(bar, T(f"BRP {chr(65 + i)}", 20, MUTED).move_to(DOWN * 2.4)).shift(RIGHT * (i * 1.3 - 6.0)))
        axis = Line(LEFT * 6.8, RIGHT * 0.8, color=LINE)
        with self.voice("Elia does not balance every power plant itself. Each market player that injects or takes "
                        "power belongs to a balance responsible party, a BRP. Each BRP must keep its own portfolio "
                        "balanced, quarter-hour by quarter-hour."):
            self.play(FadeIn(h), Create(axis), run_time=0.8)
            self.play(LaggedStart(*[GrowFromEdge(b[0], DOWN if v > 0 else UP) for b, v in zip(brps, vals)],
                                  *[FadeIn(b[1]) for b in brps], lag_ratio=0.15), run_time=2.5)
        total = sum(vals)
        si = Rectangle(width=1.4, height=abs(total) / 150, fill_color=RED, fill_opacity=1, stroke_width=0)
        si.move_to(RIGHT * 2.4, aligned_edge=UP)
        si_lab = VGroup(T("system imbalance", 26, FG, bold=True), T(f"{total} MW: shortfall", 24, RED)
                        ).arrange(DOWN, buff=0.1).next_to(si, RIGHT, buff=0.3)
        sign = VGroup(T("+  surplus", 24, GREEN), T("−  shortfall", 24, RED)).arrange(DOWN, aligned_edge=LEFT
                                                                                       ).to_corner(UR, buff=0.7)
        self.say("What remains, summed over all BRPs, is the system imbalance. Positive means a surplus; negative "
                 "means a shortfall. A shortfall beyond a thousand megawatts is rare in Belgium.",
                 TransformFromCopy(VGroup(*[b[0] for b in brps]), si), FadeIn(si_lab), FadeIn(sign), run_time=2)
        self.wipe()
        h = heading("Reserves close the gap")
        res = VGroup(card("FCR", "reacts within seconds", GREEN, w=3.8, h=1.6),
                     card("aFRR", "automatic, follows Elia's signal within minutes", AMBER, w=3.8, h=1.6),
                     card("mFRR", "activated on Elia's order, for larger or longer gaps", BLUE, w=3.8, h=1.6)
                     ).arrange(RIGHT, buff=0.35).shift(UP * 0.4)
        bsp = T("bought from balancing service providers (BSPs)", 26, MUTED).next_to(res, UP, buff=0.4)
        eu = VGroup(chip("PICASSO · European aFRR platform", AMBER, 22), chip("MARI · European mFRR platform", BLUE, 22)
                    ).arrange(RIGHT, buff=0.4).next_to(res, DOWN, buff=0.6)
        with self.voice("To close the gap, Elia activates reserves bought from balancing service providers, BSPs. "
                        "FCR reacts within seconds. aFRR is automatic and follows Elia's signal within minutes. mFRR "
                        "is activated on Elia's order, for larger or longer gaps.") as d:
            self.play(FadeIn(h), FadeIn(bsp), run_time=0.8)
            self.play(LaggedStart(*[FadeIn(r, shift=UP * 0.3) for r in res], lag_ratio=1.0), run_time=d - 1.2)
        self.say("Belgium shares these activations with other countries through the European platforms: PICASSO "
                 "for aFRR, and MARI for mFRR.", LaggedStart(*[FadeIn(e) for e in eu], lag_ratio=0.5), run_time=1.5)
        self.wipe()


class Prices(Narrated):
    def construct(self):
        h = heading("The imbalance price")
        hours, rows = evening()
        ax = Axes(x_range=[15, 24, 1], y_range=[0, 1400, 200], x_length=10.5, y_length=4.6,
                  axis_config={"color": LINE, "include_tip": False}).shift(DOWN * 0.6 + RIGHT * 0.5)
        xl = VGroup(*[T(f"{x}:00", 18, MUTED).next_to(ax.c2p(x, 0), DOWN, buff=0.15) for x in range(15, 25, 3)])
        yl = VGroup(*[T(f"{y:,}", 18, MUTED).next_to(ax.c2p(15, y), LEFT, buff=0.15) for y in range(0, 1401, 400)])
        unit = T("EUR/MWh, one value per quarter-hour · 9 Nov 2026, Belgian time · Elia ods134", 20, MUTED
                 ).next_to(ax, DOWN, buff=0.6)
        price = ax.plot_line_graph(hours, [r["imbalanceprice"] for r in rows], add_vertex_dots=False,
                                   line_color=AMBER, stroke_width=4)
        with self.voice("The cost of that balancing energy sets the imbalance price: one price per quarter-hour. "
                        "BRPs that are out of balance are settled at this price. When the system is short and "
                        "expensive reserves run, the price jumps."):
            self.play(FadeIn(h), Create(ax), FadeIn(xl), FadeIn(yl), FadeIn(unit), run_time=1.2)
            self.play(Create(price), run_time=4, rate_func=linear)
        th = VGroup()
        for y, lab, c in [(286, "top 5%: 286", BLUE), (400, "top 1%: 400", PURPLE)]:
            ln = DashedLine(ax.c2p(15, y), ax.c2p(24, y), color=c, dash_length=0.12)
            th.add(VGroup(ln, T(lab, 18, c, bold=True).next_to(ln.get_start(), UR, buff=0.08)))
        peak = max(rows, key=lambda r: r["imbalanceprice"])
        px = hours[rows.index(peak)]
        star = VGroup(Dot(ax.c2p(px, peak["imbalanceprice"]), color=RED, radius=0.1),
                      T("1,234.34", 24, RED, bold=True).next_to(ax.c2p(px, peak["imbalanceprice"]), RIGHT, buff=0.2))
        with self.voice("Since our data history starts, on the twenty-second of May 2024, the top five percent of "
                        "quarter-hours are above two hundred and eighty-six euros per megawatt-hour, and the top one "
                        "percent above four hundred. On the evening of the ninth of November 2026, it reached one "
                        "thousand two hundred and thirty-four."):
            self.play(LaggedStart(*[Create(t) for t in th], lag_ratio=0.8), run_time=3)
            self.wait(3)
            self.play(FadeIn(star, scale=1.4), run_time=0.8)
        self.wipe()
        neg, tr = count_up(-15000, "{:,.0f}", 110, RED)
        lab = VGroup(T("EUR/MWh", 32, RED), T("6 April 2026 (Easter Monday), midday · Elia ods134", 24, MUTED)
                     ).arrange(DOWN, buff=0.2).next_to(neg, DOWN, buff=0.4)
        with self.voice("It can also go deeply negative. On Easter Monday 2026, at midday, it hit minus fifteen "
                        "thousand euros. In a big surplus, a negative price pays those who help absorb it, and charges those who add to it."):
            self.add(neg)
            self.play(tr.animate.set_value(-15000), FadeIn(lab), run_time=2.5, rate_func=rush_into)
        neg.clear_updaters()
        self.wipe()
        h = heading("What drives a spike: public data shows it")
        drivers = VGroup(*[card(t, b, c, w=3.0, h=1.6, size=24) for t, b, c in [
            ("Forced outage", "a unit trips; notice in Elia's outage data", RED),
            ("Wind", "measured vs Elia's latest forecast", BLUE),
            ("Solar", "measured vs Elia's latest forecast", AMBER),
            ("Load", "measured vs Elia's latest forecast", PURPLE)]]).arrange(RIGHT, buff=0.3).shift(UP * 0.8)
        si = chip("system imbalance (MW)", FG, 28).shift(DOWN * 1.8)
        arrows = VGroup(*[Arrow(d.get_bottom(), si.get_top(), color=MUTED, buff=0.1, stroke_width=3) for d in drivers])
        rest = T("what is left: \"not explained\"", 24, MUTED).next_to(si, DOWN, buff=0.3)
        self.say("Spikes have drivers we can see in public data: a power plant that trips, or wind, solar or "
                 "consumption that differs from Elia's forecast. What remains is reported as not explained.",
                 FadeIn(h), LaggedStart(*[FadeIn(d, shift=DOWN * 0.2) for d in drivers], lag_ratio=0.3),
                 LaggedStart(*[GrowArrow(a) for a in arrows], lag_ratio=0.2), FadeIn(si), FadeIn(rest), run_time=3.5)
        self.wipe()


class Regulation(Narrated):
    def construct(self):
        h = heading("How a market rule changes")
        steps = [("Elia drafts", "e.g. T&C BRP, T&C BSP, balancing rules", AMBER),
                 ("Public consultation", "open to all, with a deadline", AMBER),
                 ("Response letters", "market parties write in", BLUE),
                 ("Elia's report", "answers each comment", AMBER),
                 ("Proposal to CREG", "federal regulator", PURPLE),
                 ("CREG decision", "letters + report published in its annex", GREEN)]
        boxes = [card(t, b, c, w=3.7, h=1.5, size=24) for t, b, c in steps]
        for i, b in enumerate(boxes[:3]):
            b.move_to([-4.3 + i * 4.3, 1.0, 0])
        for i, b in enumerate(boxes[3:]):
            b.move_to([4.3 - i * 4.3, -1.6, 0])
        arrows = [Arrow(boxes[i].get_right(), boxes[i + 1].get_left(), buff=0.08, color=MUTED) for i in (0, 1)]
        arrows += [Arrow(boxes[2].get_bottom(), boxes[3].get_top(), buff=0.08, color=MUTED)]
        arrows += [Arrow(boxes[i].get_left(), boxes[i + 1].get_right(), buff=0.08, color=MUTED) for i in (3, 4)]
        with self.voice("Market rules change all the time, and here is how. Elia drafts a change, for example to the "
                        "terms and conditions for BRPs or BSPs, and opens a public consultation."):
            self.play(FadeIn(h), FadeIn(boxes[0], shift=RIGHT * 0.3), run_time=1)
            self.play(GrowArrow(arrows[0]), FadeIn(boxes[1], shift=RIGHT * 0.3), run_time=1)
        with self.voice("Market parties send response letters. Elia answers them in a consultation report, then "
                        "submits its proposal to the federal regulator, CREG. CREG decides, and publishes the letters "
                        "and Elia's report in the annex of its decision.") as d:
            for a, b in zip(arrows[1:], boxes[2:]):
                self.play(GrowArrow(a), FadeIn(b, shift=DOWN * 0.2), run_time=(d - 0.5) / 4)
        gold = SurroundingRectangle(boxes[5], color=GREEN, buff=0.12, corner_radius=0.2)
        note = T("our source: public, stable, word for word", 24, GREEN, bold=True).next_to(gold, DOWN, buff=0.2
                                                                                        ).align_to(gold, LEFT)
        self.say("That annex is gold for us. elia.be blocks scripts, so we never fetch it; CREG's copies are public and "
                 "stable.", Create(gold), FadeIn(note), run_time=1.2)
        others = VGroup(chip("VREG · CWaPE · BRUGEL: regional", MUTED, 22), chip("ACER · ENTSO-E: European", MUTED, 22)
                        ).arrange(RIGHT, buff=0.4).to_edge(DOWN, buff=0.35)
        self.say("Regional regulators, VREG, CWaPE and BRUGEL, and at European level ACER and ENTSO-E, run their own "
                 "files.", FadeIn(others, shift=UP * 0.2), run_time=1)
        self.wipe()
        h = heading("The parties in our record so far")
        ps = [("FEBEG", "electricity and gas companies", AMBER), ("Febeliec", "industrial energy consumers", BLUE),
              ("BOP", "Belgian Offshore Platform", GREEN), ("Centrica", "energy company", PURPLE),
              ("Yuso", "aggregator for renewables and batteries", RED), ("Fluvius", "Flemish DSO", MUTED),
              ("ABOUSCO", "market party", MUTED)]
        cards = VGroup(*[card(t, b, c, w=3.9, h=1.3, size=26) for t, b, c in ps]).arrange_in_grid(3, 3, buff=0.3)
        cards.move_to(AREA)
        with self.voice("The parties in our record so far: FEBEG, the federation of Belgian electricity and gas "
                        "companies; Febeliec, the federation of industrial energy consumers; the Belgian Offshore "
                        "Platform; Centrica; Yuso, an aggregator for renewables and batteries; Fluvius; and ABOUSCO.") as d:
            self.play(FadeIn(h), run_time=0.5)
            self.play(LaggedStart(*[FadeIn(c, shift=UP * 0.2) for c in cards], lag_ratio=0.9), run_time=d - 1)
        self.wipe()


class OpenData(Narrated):
    def construct(self):
        h = heading("Elia Open Data")
        big, tr = count_up(110, "{:.0f}", 130, AMBER)
        big.shift(LEFT * 3.5)
        lab = VGroup(T("public datasets", 34, FG, bold=True), T("no key · CC BY 4.0", 26, MUTED),
                     T("credit: \"Elia Open Data\"", 26, MUTED)).arrange(DOWN, aligned_edge=LEFT, buff=0.2
                                                                       ).next_to(big, RIGHT, buff=0.6)
        with self.voice("The other half of our evidence is Elia Open Data: a hundred and ten public datasets, no key "
                        "needed, under a CC BY licence, so we must show the credit: Elia Open Data."):
            self.play(FadeIn(h), run_time=0.4)
            self.add(big)
            self.play(tr.animate.set_value(110), FadeIn(lab, shift=LEFT * 0.2), run_time=2)
        big.clear_updaters()
        self.wipe()
        h = heading("The datasets you will use daily")
        ds = [("ods134", "imbalance price + system imbalance, quarter-hour, since 22 May 2024", AMBER),
              ("ods162", "the same, near real time: keeps about a day, so we store it", AMBER),
              ("ods202", "unit outages, with the minute each notice was published", RED),
              ("ods179", "register of production units, storage included", GREEN),
              ("ods031 · ods209 · ods001", "wind, solar, load, each with Elia's forecast", BLUE),
              ("ods212", "Elia's simulation of the new imbalance price formula", PURPLE)]
        rows = VGroup(*[VGroup(T(i, 24, c, bold=True, font=MONO), T(t, 24, FG, width=50)) for i, t, c in ds])
        for k, r in enumerate(rows):
            r[0].move_to([-6.0, 2.0 - k * 0.85, 0], aligned_edge=LEFT)
            r[1].move_to([-1.2, 2.0 - k * 0.85, 0], aligned_edge=LEFT)
        with self.voice("A few you will use daily: historical quarter-hour imbalance prices and system imbalance; the "
                        "near-real-time version, which keeps only about a day, so we must store it ourselves; unit "
                        "outages, with the minute each notice was published; the register of production units, "
                        "storage included; wind, solar and load, each with Elia's forecast; and Elia's simulation of "
                        "the new imbalance price formula.") as d:
            self.play(FadeIn(h), run_time=0.4)
            self.play(LaggedStart(*[FadeIn(r, shift=RIGHT * 0.2) for r in rows], lag_ratio=1.0), run_time=d - 0.8)
        self.wipe()
        h = heading("One dataset with personal fields: ods196")
        fields = ["displayname", "officialname", "eiccode", "contact", "phone", "email"]
        col = VGroup(*[T(f, 30, GREEN if i < 3 else MUTED, font=MONO) for i, f in enumerate(fields)]
                     ).arrange(DOWN, aligned_edge=LEFT, buff=0.3).shift(LEFT * 2)
        strikes = VGroup(*[Line(f.get_left() + LEFT * 0.1, f.get_right() + RIGHT * 0.1, color=RED, stroke_width=5)
                           for f in col[3:]])
        ok = T("read", 28, GREEN, bold=True).next_to(col[:3], RIGHT, buff=1.2)
        never = T("never read", 28, RED, bold=True).next_to(col[3:], RIGHT, buff=1.2)
        self.say("One warning. The list of BRPs has contact, phone and email fields. We read only three "
                 "fields: the display name, the official name and the EIC code. Never the rest.", FadeIn(h),
                 FadeIn(col), FadeIn(ok), LaggedStart(*[Create(s) for s in strikes], lag_ratio=0.3), FadeIn(never),
                 run_time=3)
        self.wipe()
        h = heading("Storage in Elia's register: 914 MW in 20 units")
        units = [("Luminus, Visé", 150, BLUE), ("Vilvoorde (1 of 2)", 100, BLUE), ("Vilvoorde (2 of 2)", 100, BLUE),
                 ("Estor-Lux II, Aubange", 100, BLUE), ("Harmignies", 76.3, BLUE), ("Aspiravi, Harelbeke", 60, GREEN)]
        chart = bars(units, 150, length=6.5, fmt="{:g} MW", size=24, h=0.45, gap=0.3)
        chart.move_to(DOWN * 0.3 + RIGHT * 1.2)
        new = T("first listed 25 Nov 2026", 22, GREEN, bold=True).next_to(chart[-1], RIGHT, buff=0.3)
        src = M("Elia Open Data ods179 · 28 Nov 2026", 18).to_edge(DOWN, buff=0.4)
        with self.voice("Finally, batteries. Elia's register now lists twenty storage units: nine hundred and fourteen "
                        "megawatts in total. A sixty-megawatt Aspiravi battery in Harelbeke first appeared on the "
                        "twenty-fifth of November."):
            self.play(FadeIn(h), FadeIn(src), grow(chart), run_time=3)
            self.play(FadeIn(new, shift=LEFT * 0.2), run_time=0.8)
        self.say("Registers carry facts like this first. That is why one of our rules is: registers before press.",
                 Indicate(chart[-1], color=GREEN), run_time=1.5)
        self.wipe()
