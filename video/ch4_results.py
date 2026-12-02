"""Part 4: what we measured on 29 Nov 2026 (HANDOFF.md, proof/, brainstorm/submission-draft.md), and the outro."""
from ch2_market import evening
from kit import *


class Parties(Narrated):
    def construct(self):
        chapter(self, 4, "What we measured", "29 November 2026 · public data · reproducible in proof/")
        h = heading("Parties: the position ledger", PURPLE)
        letters = VGroup(*[Rectangle(width=0.32, height=0.42, color=BLUE, fill_color=PANEL, fill_opacity=1)
                           for _ in range(21)]).arrange_in_grid(3, 7, buff=0.12).shift(LEFT * 4 + DOWN * 0.2)
        llab = T("21 letters · 7 consultations · 7 parties", 24, MUTED).next_to(letters, DOWN, buff=0.35)
        arrow = Arrow(letters.get_right(), letters.get_right() + RIGHT * 2.2, color=MUTED)
        num, tr = count_up(340, "{:.0f}", 120, PURPLE)
        num.next_to(arrow, RIGHT, buff=0.5)
        nlab = T("positions: topic · stance · quote", 26, FG).next_to(num, DOWN, buff=0.3)
        self.say("Everything here was measured on the twenty-ninth of November, on public data, and every number can "
                 "be reproduced from the proof folder.", FadeIn(h), run_time=0.6)
        with self.voice("First, parties. We took the annexes of seven CREG decisions on Elia proposals: twenty-one "
                        "response letters from seven parties. Headless Claude sessions extracted three hundred and forty "
                        "positions, each with a topic, a stance and a quote."):
            self.play(LaggedStart(*[FadeIn(l, scale=0.5) for l in letters], lag_ratio=0.08), FadeIn(llab), run_time=2.5)
            self.add(num)
            self.play(GrowArrow(arrow), tr.animate.set_value(340), FadeIn(nlab), run_time=2.5)
        num.clear_updaters()
        q = bars([("word for word", 334, GREEN), ("flagged by code", 6, RED)], 340, length=6.5, fmt="{:g}", size=26)
        q.next_to(VGroup(letters, nlab), DOWN, buff=0.8).shift(RIGHT * 1.5)
        note = T("all 6 in one letter", 22, RED).next_to(q[1], RIGHT, buff=0.2).shift(RIGHT * 0.6)
        self.say("Three hundred and thirty-four quotes match the letter word for word. The other six, all from one "
                 "letter, were flagged by code.", grow(q), FadeIn(note), run_time=2)
        self.wipe()
        h = heading("What the 340 positions say", PURPLE)
        st = bars([("asks for a change", 145, AMBER), ("opposes", 63, RED), ("supports", 49, GREEN),
                   ("asks for clarification", 46, BLUE), ("other", 37, MUTED)], 145, length=7, fmt="{:g}", size=26)
        st.move_to(DOWN * 0.2 + RIGHT * 0.6)
        src = M("proof/positions/ledger.json", 18).to_edge(DOWN, buff=0.4)
        self.say("Most often, a party asks for a change. Outright opposition is more common than support.",
                 FadeIn(h), FadeIn(src), grow(st), run_time=2.5)
        self.wipe()
        h = heading("Reading test against Elia's own reports", PURPLE)
        grid = dots(157, 150, 20, GREEN, RED, r=0.1, buff=0.13)
        pct = VGroup(T("150 / 157", 60, GREEN, bold=True), T("96% of the points Elia recorded", 28, FG),
                     T("5 of the 7 misses: thanks or typos", 24, MUTED)).arrange(DOWN, aligned_edge=LEFT, buff=0.25)
        pct.next_to(grid, RIGHT, buff=0.8)
        VGroup(grid, pct).move_to(AREA)
        self.say("Then a reading test. From Elia's own consultation reports alone, we built a key: the points Elia "
                 "recorded for each party. Our extraction, made from the letters without seeing the report, covered "
                 "one hundred and fifty of those one hundred and fifty-seven points. Ninety-six percent. Five of the "
                 "seven misses were thanks, or a typo remark.", FadeIn(h),
                 LaggedStart(*[FadeIn(d, scale=0.3) for d in grid], lag_ratio=0.02), FadeIn(pct), run_time=6)
        warn = panel(T("Graded by a model, not by a person. The spec asks a person to check 50 rows (M6).", 26, AMBER,
                       bold=True, width=60), AMBER).to_edge(DOWN, buff=0.4)
        self.say("One caution you must repeat honestly: these matches were graded by a model, not by a person. The "
                 "spec asks a person to check fifty rows.", FadeIn(warn, shift=UP * 0.2), run_time=1)
        self.wipe()


class Stance(Narrated):
    def construct(self):
        h = heading("Can we anticipate a party's stance?", PURPLE)
        sub = T("4 latest consultations · 125 topics · graded by a model", 24, MUTED).next_to(h, DOWN, buff=0.3
                                                                                           ).align_to(h[1], LEFT)
        b = bars([("with the party's history", 62, GREEN), ("without history", 55, BLUE),
                  ("\"same as usual\" baseline", 38, MUTED)], 100, length=7, size=28).move_to(UP * 0.1 + RIGHT * 1.8)
        self.say("Next: can we anticipate a party's stance? On the four latest consultations, for one hundred and "
                 "twenty-five topics, a model guessed the stance a party took.", FadeIn(h), FadeIn(sub), run_time=1)
        self.say("With the party's history, it was right seventy-seven times: sixty-two percent. Without history, "
                 "fifty-five percent. The naive baseline, same as usual, meaning the party's most frequent past stance, "
                 "gets thirty-eight percent.", grow(b, lag=0.9), run_time=7)
        f = bars([("specific points, with history", 19, RED), ("without history", 17, RED)], 100, length=7, size=26)
        f.next_to(b, DOWN, buff=0.9).align_to(b, LEFT)
        f.shift(RIGHT * (b[0][1].get_left()[0] - f[0][1].get_left()[0]))
        stamp = T("FAILED", 48, RED, bold=True).rotate(0.15).next_to(f, RIGHT, buff=0.4)
        self.say("And what failed: guessing which specific points a party will raise. Twelve of sixty-four came true "
                 "with history, nineteen percent, against eleven without. It does not work yet, and we say so, in the "
                 "pitch and in the product.", grow(f), FadeIn(stamp, scale=1.6), run_time=2.5)
        self.wipe()


class Spikes(Narrated):
    def construct(self):
        h = heading("A model that warns before price spikes", PURPLE)
        line = Line(LEFT * 6, RIGHT * 6, color=LINE, stroke_width=4).shift(UP * 1.2)
        train = Rectangle(width=7.6, height=0.6, fill_color=BLUE, fill_opacity=0.8, stroke_width=0)
        train.move_to(line.get_left(), aligned_edge=LEFT)
        test = Rectangle(width=4.2, height=0.6, fill_color=AMBER, fill_opacity=0.8, stroke_width=0)
        test.next_to(train, RIGHT, buff=0.2)
        tl = VGroup(T("train: 22 May 2024 to end 2025 · 56,543 quarter-hours", 22, BLUE).next_to(train, DOWN, 0.2),
                    T("test: 2026 · 31,862, never seen", 22, AMBER).next_to(test, UP, 0.2))
        self.say("Now the market side. A spike model: gradient boosting, trained on fifty-six thousand quarter-hours up "
                 "to the end of 2025, and tested on almost thirty-two thousand quarter-hours of 2026 it had never "
                 "seen.", FadeIn(h), GrowFromEdge(train, LEFT), GrowFromEdge(test, LEFT), FadeIn(tl), run_time=2.5)
        target = VGroup(T("target: a top-5% price within the next 90 minutes", 26, FG, bold=True),
                        T("inputs: only what is public at that moment: last imbalance and price, forecast errors, "
                          "outage notices, the clock", 22, MUTED, width=90)).arrange(DOWN, buff=0.2).shift(DOWN * 0.6)
        self.say("Its target: will a top-five-percent price happen in the next ninety minutes? Its inputs are only "
                 "what is public at that moment: the last imbalance and price, forecast errors, outage notices, and "
                 "the clock.", FadeIn(target, shift=UP * 0.2), run_time=1.2)
        self.wipe()
        h = heading("How often an alert is right", PURPLE)
        a = bars([("our model", 80, GREEN), ("\"highest price in the last hour\"", 68, MUTED)], 100, length=6.5,
                 size=26).move_to(UP * 1.3 + RIGHT * 0.6)
        at = T("same number of alerts: the 5% riskiest quarter-hours", 22, MUTED).next_to(a, UP, buff=0.3).align_to(a[0][1], LEFT)
        self.say("When it raises an alert on the five percent riskiest quarter-hours, eighty percent of its alerts are "
                 "right. The baseline, the highest price in the last hour, gets sixty-eight.", FadeIn(h), FadeIn(at),
                 grow(a, lag=0.8), run_time=4)
        b = bars([("our model", 37, GREEN), ("baseline", 32, MUTED), ("average chance", 6, LINE)], 100, length=6.5,
                 size=26).next_to(a, DOWN, buff=1.2)
        b.shift(RIGHT * (a[0][1].get_left()[0] - b[0][1].get_left()[0]))
        bt = T("spikes not yet started", 24, MUTED).next_to(b, UP, buff=0.3).align_to(b[0][1], LEFT)
        self.say("The harder case: spikes that have not started yet. There it gets thirty-seven percent, against "
                 "thirty-two, where the average chance is six. Modest, but real.", FadeIn(bt), grow(b, lag=0.8),
                 run_time=4)
        cav = T("Validated data stood in for the live feed: the live rate is measured after deployment.", 24, AMBER
                ).to_edge(DOWN, buff=0.4)
        self.say("One caveat: the test used validated data in place of the live feed, so the live rate must be "
                 "measured after deployment.", FadeIn(cav, shift=UP * 0.2), run_time=1)
        self.wipe()


class Outages(Narrated):
    def construct(self):
        h = heading("After a forced-outage notice of 300 MW or more", PURPLE)
        sub = T("85 first notices since 22 May 2024 · price within the next 90 minutes", 24, MUTED
                ).next_to(h, DOWN, buff=0.3).align_to(h[1], LEFT)
        b = bars([("top-1% price, after a notice", 12, RED), ("top-1% price, any 90 min", 4, MUTED),
                  ("top-5% price, after a notice", 33, AMBER), ("top-5% price, any 90 min", 14, MUTED)], 40,
                 length=4.5, size=24).move_to(DOWN * 0.1 + LEFT * 0.5)
        x = VGroup(T("3.3×", 40, RED, bold=True).next_to(b[0], RIGHT, buff=0.6),
                   T("2.3×", 40, AMBER, bold=True).next_to(b[2], RIGHT, buff=0.6))
        x[0].align_to(x[1], LEFT)
        small = T("12% is only 10 events", 24, RED).to_edge(DOWN, buff=0.5)
        self.say("Forced outages. Since May 2024 there were eighty-five first notices of a unit losing three hundred "
                 "megawatts or more. Within ninety minutes of such a notice, a top-one-percent price followed twelve "
                 "percent of the time, against four percent for any ninety minutes: three point three times more often. "
                 "But that twelve percent is only ten events.", FadeIn(h), FadeIn(sub), grow(b[:2], lag=0.8),
                 FadeIn(x[0]), FadeIn(small), run_time=8)
        self.say("For a top-five-percent price: thirty-three percent against fourteen.", grow(b[2:], lag=0.6),
                 FadeIn(x[1]), run_time=2)
        self.wipe()
        lead, tr = count_up(56, "{:.0f} min", 110, GREEN)
        lab = VGroup(T("median lead of the notice over the price peak", 28, FG),
                     T("notice first in 26 of 28 cases", 26, MUTED)).arrange(DOWN, buff=0.2).next_to(lead, DOWN, 0.4)
        with self.voice("The notice came a median fifty-six minutes before the price peak, and before it in twenty-six "
                        "of twenty-eight cases. That is a real head start for an alert."):
            self.add(lead)
            self.play(tr.animate.set_value(56), FadeIn(lab), run_time=2)
        lead.clear_updaters()
        self.wipe()
        h = heading("The 30 deepest shortfalls: explained?", PURPLE)
        grid = dots(30, 26, 10, GREEN, MUTED, r=0.18, buff=0.24)
        txt = VGroup(T("26 with a public driver ≥ 200 MW", 28, GREEN, bold=True),
                     T("4 \"not explained\"", 28, MUTED, bold=True),
                     T("median share explained: 78%", 26, FG)).arrange(DOWN, aligned_edge=LEFT, buff=0.3)
        txt.next_to(grid, RIGHT, buff=0.7)
        VGroup(grid, txt).move_to(AREA)
        warn = T("Found at the same time is a coincidence, not proven cause.", 24, AMBER).to_edge(DOWN, buff=0.5)
        self.say("Explaining spikes after the fact: on the thirty deepest shortfalls since May 2024, our code found a "
                 "public driver of two hundred megawatts or more in twenty-six, and said not explained in four. "
                 "Median share explained: seventy-eight percent.", FadeIn(h),
                 LaggedStart(*[GrowFromCenter(d) for d in grid], lag_ratio=0.05), FadeIn(txt), run_time=4)
        self.say("Careful: a driver found at the same time is a coincidence, not proven cause.",
                 FadeIn(warn, shift=UP * 0.2), run_time=1)
        self.wipe()


class NewFormula(Narrated):
    def construct(self):
        h = heading("A rule change: the new imbalance price formula", PURPLE)
        sub = T("Elia's simulation (ods212) vs actual prices (ods134) · Jan to Jul 2026 · 20,352 quarter-hours",
                22, MUTED).next_to(h, DOWN, buff=0.3).align_to(h[1], LEFT)
        self.say("Rule changes. Elia consulted on a new imbalance price formula in May 2026, and published a "
                 "simulation. We compared it with actual prices from January to July 2026: over twenty thousand "
                 "quarter-hours.", FadeIn(h), FadeIn(sub), run_time=1.5)
        b = bars([("average · actual", 95.2, MUTED), ("average · simulated", 96.7, MUTED),
                  ("system short · actual", 141.3, RED), ("system short · simulated", 124.9, RED),
                  ("system long · actual", 45.8, BLUE), ("system long · simulated", 66.4, BLUE)], 150,
                 length=5.0, fmt="{:g}", size=24, h=0.42, gap=0.25).move_to(DOWN * 0.5 + LEFT * 1.2)
        for i in (1, 3, 5):
            b[i][1].set_fill(opacity=0.5)
        gap = panel(VGroup(T("gap short − long", 24, FG), T("95.5 → 58.5", 34, AMBER, bold=True),
                           T("−39%", 48, AMBER, bold=True)).arrange(DOWN, buff=0.15), AMBER).to_corner(DR, buff=0.5).shift(UP * 0.6)
        self.say("Average prices barely move: ninety-five point two actual, ninety-six point seven simulated.",
                 grow(b[:2]), run_time=2)
        self.say("But the gap between short and long prices shrinks from ninety-five point five to fifty-eight point "
                 "five euros. Minus thirty-nine percent.", grow(b[2:], lag=0.3), FadeIn(gap, scale=1.2), run_time=3)
        q = T("Is the new formula in force yet? A question for the mentors.", 24, AMBER).to_edge(DOWN, buff=0.3)
        self.say("On Easter Monday, the minus fifteen thousand euro price would have been between about minus two "
                 "thousand seven hundred and minus six thousand six hundred. Whether the new formula is already in "
                 "force is a question for the mentors.", FadeIn(q), run_time=1)
        self.wipe()


class Tihange(Narrated):
    def construct(self):
        h = heading("Case study: 9 November 2026", PURPLE)
        hours, rows = evening()
        ax_p = Axes(x_range=[15, 24, 1], y_range=[0, 1400, 400], x_length=10, y_length=2.4,
                    axis_config={"color": LINE, "include_tip": False}).shift(UP * 0.75 + RIGHT * 1.0)
        ax_s = Axes(x_range=[15, 24, 1], y_range=[-1600, 400, 400], x_length=10, y_length=2.4,
                    axis_config={"color": LINE, "include_tip": False}).shift(DOWN * 2.2 + RIGHT * 1.0)
        labs = VGroup(T("imbalance price\nEUR/MWh", 18, AMBER).next_to(ax_p, LEFT, buff=0.2),
                      T("system imbalance\nMW", 18, RED).next_to(ax_s, LEFT, buff=0.2),
                      *[T(f"{x}:00", 18, MUTED).next_to(ax_s.c2p(x, -1600), DOWN, buff=0.12) for x in range(15, 25, 3)])
        price = ax_p.plot_line_graph(hours, [r["imbalanceprice"] for r in rows], add_vertex_dots=False,
                                     line_color=AMBER, stroke_width=4)
        si = ax_s.plot_line_graph(hours, [r["systemimbalance"] for r in rows], add_vertex_dots=False,
                                  line_color=RED, stroke_width=4)
        zero = DashedLine(ax_s.c2p(15, 0), ax_s.c2p(24, 0), color=MUTED, dash_length=0.1)
        self.say("Let us replay the case that anchors our demo: the evening of the ninth of November 2026. On top, the "
                 "imbalance price; below, the system imbalance, in Belgian time.", FadeIn(h), Create(ax_p),
                 Create(ax_s), FadeIn(labs), Create(zero), run_time=2)
        trip = 18 + 54 / 60
        vline = DashedLine(ax_p.c2p(trip, 1400), ax_s.c2p(trip, -1600), color=FG, dash_length=0.1)
        tag = VGroup(T("18:54 Tihange 3 trips · −1,030 MW", 20, FG, bold=True),
                     T("18:56 notice public (ods202)", 20, GREEN)).arrange(DOWN, aligned_edge=LEFT, buff=0.08)
        tag.next_to(ax_p.c2p(trip, 1400), LEFT, buff=0.15).shift(DOWN * 0.15)
        with self.voice("At eighteen fifty-four, Belgian time, Tihange 3 stops automatically: one thousand and thirty "
                        "megawatts lost. Two minutes later, Elia's outage notice is public."):
            self.play(Create(price), Create(si), run_time=3, rate_func=linear)
            self.play(Create(vline), FadeIn(tag), run_time=1)
        ip = max(range(len(rows)), key=lambda i: rows[i]["imbalanceprice"])
        isi = min(range(len(rows)), key=lambda i: rows[i]["systemimbalance"])
        pk = VGroup(Dot(ax_p.c2p(hours[ip], rows[ip]["imbalanceprice"]), color=AMBER, radius=0.09),
                    T("1,234.34 at 19:30", 20, AMBER, bold=True).next_to(ax_p.c2p(hours[ip], rows[ip]["imbalanceprice"]),
                                                                       UR, buff=0.08))
        lo = VGroup(Dot(ax_s.c2p(hours[isi], rows[isi]["systemimbalance"]), color=RED, radius=0.09),
                    T("−1,440 MW at 20:15", 20, RED, bold=True).next_to(ax_s.c2p(hours[isi], rows[isi]["systemimbalance"]),
                                                                       RIGHT, buff=0.2))
        mfrr = T("up to 893 MW of mFRR activated (ods132)", 20, BLUE).next_to(ax_s, UP, buff=0.05).align_to(ax_s, RIGHT)
        self.say("The price peaks at one thousand two hundred and thirty-four euros per megawatt-hour at seven thirty "
                 "p.m., and the shortfall bottoms at one thousand four hundred and forty megawatts, at a quarter past "
                 "eight. Elia activated up to eight hundred and ninety-three megawatts of mFRR that evening.",
                 FadeIn(pk, scale=1.3), FadeIn(lo, scale=1.3), FadeIn(mfrr), run_time=2)
        self.wipe()
        h = heading("Data in 2 minutes, press in 2 days", PURPLE)
        tl = VGroup(*[VGroup(T(d, 26, c, bold=True), T(w, 24, FG, width=40)).arrange(DOWN, aligned_edge=LEFT, buff=0.1)
                      for d, w, c in [("9 Nov 18:56", "Elia's outage notice (ods202)", GREEN),
                                      ("11 Nov", "VRT runs the story; the same headline is copied that evening", BLUE)]]
                    ).arrange(RIGHT, buff=1.5).shift(UP * 0.8)
        one = chip("one story, counted once", BLUE, 26).next_to(tl, DOWN, buff=0.6)
        self.say("The press told the story two days later: VRT on the eleventh of November, then copies of the same "
                 "headline that evening. One story, counted once. The data had it in two minutes.", FadeIn(h),
                 LaggedStart(*[FadeIn(t, shift=RIGHT * 0.3) for t in tl], lag_ratio=0.7), FadeIn(one), run_time=3)
        read = kind_line("READING", "The day-ahead price was already 550 EUR/MWh that evening, so the peak was not only "
                         "about the outage.", "[energy-charts.info · interpretation, labelled as such]", PURPLE,
                         width=70, size=24).to_edge(DOWN, buff=0.8)
        self.say("One honest nuance: the day-ahead price was already five hundred and fifty euros that evening, so the "
                 "peak was not only about the outage. In the product, that sentence is labelled a reading, not a fact.",
                 FadeIn(read, shift=UP * 0.2), run_time=1.2)
        self.wipe()


class Limits(Narrated):
    def construct(self):
        h = heading("The limits we keep in plain sight", RED)
        lim = bullets(["Matching and stance were graded by a model, not yet by a person",
                       "7 parties is a small sample; 2 of them are in every consultation",
                       "Guessing the specific points of a letter fails (19%)",
                       "15 Aug 2026: 3,121 EUR/MWh with only −72 MW imbalance: a bid-price event we do not analyse; "
                       "the tool says so",
                       "A generic assistant with web access answers plain Elia-data questions well: \"we query the "
                       "data\" is not an edge. The measured proof and the verifier are."], 28, RED, width=62, buff=0.35)
        lim.move_to(AREA).to_edge(LEFT, buff=1.0)
        self.say("Finally, the limits we keep in plain sight.", FadeIn(h), run_time=0.5)
        texts = ["Matching and stance were graded by a model.",
                 "Seven parties is a small sample, and two of them are in every consultation.",
                 "Guessing specific points fails.",
                 "The spike of the fifteenth of August 2026, three thousand one hundred and twenty-one euros with only "
                 "seventy-two megawatts of imbalance, came from bid prices, which we do not analyse. The tool says so.",
                 "And one lesson from testing: a general assistant with web access already answers plain questions about "
                 "Elia data well. So, we query the data, is not a differentiator. Our edge is the measured proof and "
                 "the verifier."]
        for row, t in zip(lim, texts):
            self.say(t, FadeIn(row, shift=RIGHT * 0.2), run_time=0.8)
        self.wipe()


class Outro(Narrated):
    def construct(self):
        h = heading("In one minute")
        recap = VGroup(*[card(t, b, c, w=6.2, h=1.6, size=26) for t, b, c in [
            ("The challenge", "help Elia's market teams decide and prepare, with answers they can trust", AMBER),
            ("The market", "a TSO balancing every quarter-hour; prices that spike or crash; rules set by consultation",
             BLUE),
            ("On Record", "three sourced, dated lines; code checks every figure and quote", GREEN),
            ("Our edge", "measured results, failures included", PURPLE)]]).arrange_in_grid(2, 2, buff=0.3)
        recap.move_to(AREA)
        with self.voice("To wrap up. The challenge: help Elia's market teams decide and prepare, with answers they can "
                        "trust. The market: a TSO balancing a grid quarter-hour by quarter-hour, with prices that can "
                        "spike or crash, and rules set through public consultations. Our product: three sourced, dated "
                        "lines, with code that checks every figure and quote. Our edge: measured results, failures "
                        "included.") as d:
            self.play(FadeIn(h), run_time=0.4)
            self.play(LaggedStart(*[FadeIn(r, shift=UP * 0.2) for r in recap], lag_ratio=1.0), run_time=d - 0.8)
        self.wipe()
        h = heading("Before 3 December")
        qs = VGroup(*[chip(s, AMBER, 24) for s in ["Who graded your 96% and 62%?", "What if the model makes something up?",
                                                   "What does it cost per month?", "What does not work?",
                                                   "How do you add a source?", "Personal data?"]]
                    ).arrange_in_grid(3, 2, buff=(0.4, 0.3)).shift(DOWN * 0.6)
        read = T("Read: HANDOFF.md · docs/spec.md (your package) · docs/pitch-notes.md", 26, FG).next_to(h, DOWN, 0.5)
        read.align_to(h[1], LEFT)
        self.say("Before the third of December, read the handoff file, and the parts of the spec your package touches. "
                 "Then rehearse the jury's likely questions, from the pitch notes: who graded the ninety-six percent? "
                 "What if the model makes something up? What does it cost? What does not work?", FadeIn(h), FadeIn(read),
                 LaggedStart(*[FadeIn(q, scale=1.1) for q in qs], lag_ratio=0.5), run_time=7)
        self.wipe()
        title = T("On Record", 110, FG, bold=True)
        sub = T("Build in the order of §12 · test against the fixtures · keep everything on the record", 26, MUTED)
        VGroup(title, sub).arrange(DOWN, buff=0.4)
        self.say("Then build in the order of section twelve, test against the fixtures, and keep everything on the "
                 "record. See you in Brussels.", Write(title), FadeIn(sub), run_time=2)
        self.wait(1)
        self.wipe(1.0)
