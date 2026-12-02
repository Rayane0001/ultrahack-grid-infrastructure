"""Intro and part 1: the challenge (docs/c1-brief.md, HANDOFF.md, docs/pitch-notes.md, docs/competitors-c1.md)."""
from kit import *


class Intro(Narrated):
    def construct(self):
        title = T("On Record", 110, FG, bold=True)
        sub = T("Team briefing  ·  Elia hackathon, Challenge 1: Market Intelligence", 28, MUTED)
        top = VGroup(title, sub).arrange(DOWN, buff=0.35)
        self.say("This is the team briefing for On Record, our entry to Challenge 1 of the Elia "
                 "Grid Infrastructure Hackathon.", Write(title), FadeIn(sub, shift=UP * 0.2), run_time=2)
        parts = VGroup(*[chip(f"{i + 1}  {s}", c, 26) for i, (s, c) in enumerate(
            [("The challenge", AMBER), ("Elia and the market", BLUE), ("On Record", GREEN), ("What we measured", PURPLE)])]
        ).arrange_in_grid(2, 2, buff=(0.4, 0.3))
        with self.voice("In about twenty-five minutes you will learn four things: what the challenge asks, how Elia and "
                        "the Belgian electricity market work, what On Record is and how it is built, and what we "
                        "have already measured.") as d:
            self.play(top.animate.scale(0.7).to_edge(UP, buff=1.0), run_time=0.8)
            self.play(LaggedStart(*[FadeIn(p, shift=UP * 0.3) for p in parts], lag_ratio=0.8), run_time=d - 1.5)
        line = kind_line("FACT", "Tihange 3 stopped at 18:54 (Belgian time): 1,030 MW lost.",
                         "Elia Open Data ods202 · published 9 Nov 2026 · query", BLUE, width=60, size=28)
        line.next_to(parts, DOWN, buff=1.0)
        tick = T("✓ checked by code", 26, GREEN, bold=True).next_to(line, DOWN, buff=0.4)
        with self.voice("One idea runs through all of it. An assistant that sounds right but gets one figure wrong "
                        "is not trusted twice. So every line we show carries its source, its date, and a check done "
                        "by code."):
            self.play(FadeIn(line, shift=UP * 0.2), run_time=1)
            self.wait(2.5)
            self.play(Indicate(line[1][1], color=AMBER), run_time=1.2)
            self.play(FadeIn(tick, scale=1.3), run_time=0.6)
        self.wipe()


class Challenge(Narrated):
    def construct(self):
        chapter(self, 1, "The challenge", "Grid Infrastructure Hackathon · Ultrahack × Elia Group")
        h = heading("Three challenges, one is ours")
        boxes = VGroup(card("Crisis Response", "Intelligence", MUTED, w=3.6),
                       card("Market Intelligence", "Challenge 1: ours", AMBER, w=3.6),
                       card("Security Risk", "Intelligence", MUTED, w=3.6)).arrange(RIGHT, buff=0.4)
        prize = VGroup(chip("€5,000 prize pool", GREEN), chip("path into Elia's AI incubator", BLUE)
                       ).arrange(RIGHT, buff=0.4).next_to(boxes, DOWN, buff=0.7)
        with self.voice("The hackathon is run by Ultrahack with Elia Group. It has three challenges. Ours is "
                        "Challenge 1, Market Intelligence, with a five thousand euro prize pool and a path into "
                        "Elia's AI incubator."):
            self.play(FadeIn(h), LaggedStart(*[FadeIn(b, shift=UP * 0.3) for b in boxes], lag_ratio=0.3), run_time=1.5)
            self.play(boxes[1].animate.scale(1.08), run_time=0.6)
            self.play(LaggedStart(*[FadeIn(p) for p in prize], lag_ratio=0.5), run_time=1.2)
        self.wipe()
        q = T("“How can AI strengthen market intelligence to support timely, insight-based decisions "
              "and better-informed engagement with clients and partners?”", 40, FG, width=46)
        who = T("Elia's question for Challenge 1", 24, MUTED).next_to(q, DOWN, buff=0.5)
        self.say("Elia's question is this: how can AI strengthen market intelligence to support timely, "
                 "insight-based decisions, and better-informed engagement with clients and partners?",
                 Write(q), FadeIn(who), run_time=4)
        self.wipe()
        h = heading("Why market intelligence is getting harder")
        why = VGroup(*[card(t, b, c, w=4.0, h=1.6, size=24) for t, b, c in [
            ("EU coupling", "Belgium's market is tied to its neighbours", BLUE),
            ("Batteries", "Storage changes balancing fast", GREEN),
            ("Small assets", "More units at lower voltage levels", PURPLE),
            ("Price extremes", "More spikes and negative prices", RED),
            ("Rules", "Frequent consultations and rule changes", AMBER),
            ("Geopolitics", "Markets react to the wider context", MUTED)]]).arrange_in_grid(2, 3, buff=0.35)
        with self.voice("Why now? The market is getting harder to follow. Europe's markets are more tightly coupled. "
                        "Batteries are changing balancing fast. Many small assets connect at lower voltages. Price "
                        "spikes and negative prices are more frequent. And consultations and rule changes keep "
                        "coming.") as d:
            self.play(FadeIn(h), run_time=0.5)
            self.play(LaggedStart(*[FadeIn(c, shift=UP * 0.3) for c in why], lag_ratio=0.9), run_time=d - 1.2)
        self.wipe()
        h = heading("Who it is for")
        users = VGroup(card("Decide", "Colleagues who decide how Elia's market products evolve", AMBER, w=5.2, h=2.0),
                       card("Engage", "Colleagues who meet clients and partners, such as balancing service "
                            "providers (BSPs)", BLUE, w=5.2, h=2.0)).arrange(RIGHT, buff=0.6).shift(UP * 0.3)
        self.say("There are two kinds of users. Colleagues who decide how Elia's market products evolve, and "
                 "colleagues who meet clients and partners, such as balancing service providers.",
                 FadeIn(h), LaggedStart(*[FadeIn(u, shift=UP * 0.3) for u in users], lag_ratio=0.6), run_time=2.5)
        stories = VGroup(*[chip(s, c, 24) for s, c in [("Ask it myself", AMBER), ("Tailored to me", BLUE),
                                                        ("Source + date", GREEN), ("Easy and familiar", PURPLE)]]
                         ).arrange(RIGHT, buff=0.3).next_to(users, DOWN, buff=0.8)
        with self.voice("In interviews, they asked for four things. Ask it myself, without waiting for a colleague or "
                        "the next report. Tailored to me: only what matters for my product and role. Reliable: a "
                        "source and a date on every answer. And easy and familiar: inside tools they already use, "
                        "like chat or email, not another portal.") as d:
            self.play(LaggedStart(*[FadeIn(s, scale=1.2) for s in stories], lag_ratio=1.0), run_time=d - 0.5)
        self.wipe()


class SixQuestions(Narrated):
    def construct(self):
        h = heading("The six questions: Q1 to Q6")
        qs = [("Q1", "What happened this week that matters for my product?"),
              ("Q2", "Prices spiked on Tuesday evening. What happened, and has this happened before?"),
              ("Q3", "Where does this regulatory change stand, what would it mean for us, what is the next step?"),
              ("Q4", "I meet Company X on Thursday. What should I know?"),
              ("Q5", "Who supports this proposal, who opposes it, and why?"),
              ("Q6", "Based on its past positions, how is Company Y likely to react to this new topic?")]
        rows = VGroup(*[VGroup(chip(k, AMBER if i < 3 else BLUE, 26), T(s, 28, width=58)).arrange(RIGHT, buff=0.35)
                        for i, (k, s) in enumerate(qs)]).arrange(DOWN, aligned_edge=LEFT, buff=0.28)
        a1 = T("Area 1 · Stay ahead of the market", 30, AMBER, bold=True)
        a2 = T("Area 2 · Know the market parties", 30, BLUE, bold=True)
        col = VGroup(a1, *rows[:3], a2, *rows[3:]).arrange(DOWN, aligned_edge=LEFT, buff=0.22).move_to(AREA)
        col.to_edge(LEFT, buff=1.0)
        a2.shift(DOWN * 0.15)
        self.say("The brief has two problem areas, each with three example questions. These six questions are the "
                 "core of our product, and the jury will test them.", FadeIn(h), run_time=0.8)
        with self.voice("Area one: stay ahead of the market. What happened this week that matters for my product? "
                        "Prices spiked on Tuesday evening: what happened, and has this happened before? And where "
                        "does this regulatory change stand, what would it mean for us, and what is the next step?") as d:
            self.play(FadeIn(a1), run_time=0.6)
            self.play(LaggedStart(*[FadeIn(r, shift=RIGHT * 0.3) for r in rows[:3]], lag_ratio=1.2), run_time=d - 1)
        with self.voice("Area two: know the market parties. I meet company X on Thursday: what should I know? Who "
                        "supports this proposal, who opposes it, and why? And based on its past positions, how is "
                        "company Y likely to react to this new topic?") as d:
            self.play(FadeIn(a2), run_time=0.6)
            self.play(LaggedStart(*[FadeIn(r, shift=RIGHT * 0.3) for r in rows[3:]], lag_ratio=1.2), run_time=d - 1)
        self.say("We call them Q1 to Q6, in that order. You will hear these labels everywhere in the spec.",
                 LaggedStart(*[Indicate(r[0], scale_factor=1.25) for r in rows], lag_ratio=0.25), run_time=2.5)
        self.wipe()


class Rules(Narrated):
    def construct(self):
        h = heading("The rules of the brief")
        items = [("Public data only", "Nothing internal to Elia, nothing behind a login or paywall", AMBER),
                 ("Organisations only", "No profiling of individuals", RED),
                 ("Epistemic honesty", "Source + date on every statement; say when nothing is found or sources "
                                       "disagree; fact apart from interpretation; predictions show their basis", GREEN),
                 ("Deduplication and memory", "Same news counts once; mark what is new since last time", BLUE),
                 ("Four languages", "Sources in English, Dutch, French, German", PURPLE),
                 ("Daily maintainability", "Sources refresh on their own; adding one is little work", MUTED)]
        rows = VGroup(*[VGroup(T(t, 26, c, bold=True), T(b, 22, FG, width=60)).arrange(DOWN, aligned_edge=LEFT, buff=0.08)
                        for t, b, c in items]).arrange(DOWN, aligned_edge=LEFT, buff=0.26)
        rows.move_to(AREA).to_edge(LEFT, buff=1.2)
        self.add(h)
        lines = ["The rules are strict. Public data only: nothing internal to Elia, nothing behind a login or a paywall.",
                 "Organisations only: no profiling of individuals.",
                 "Epistemic honesty: a source and a publication date on every statement. Say when nothing was found, "
                 "or when sources disagree. Keep facts apart from interpretation, and label every prediction with the "
                 "past statements it relies on.",
                 "The same news from several outlets counts once, and what is new since the last update is marked.",
                 "Sources come in English, Dutch, French and German.",
                 "And it must stay cheap to run: sources refresh on their own, and adding one is little work."]
        for row, text in zip(rows, lines):
            self.say(text, FadeIn(row, shift=RIGHT * 0.3), run_time=0.8)
        self.wipe()


class Judging(Narrated):
    def construct(self):
        h = heading("How the jury scores")
        prim = VGroup(*[card(t, b, c, w=3.8, h=1.8) for t, b, c in [
            ("Relevance", "What matters for the product and role, nothing else", AMBER),
            ("Reliability", "Source and date everywhere, few errors, says when it does not know", GREEN),
            ("Usefulness", "Usable as is in an analysis or a meeting", BLUE)]]).arrange(RIGHT, buff=0.35)
        sec = VGroup(*[chip(s, MUTED, 22) for s in ["Innovation", "Usability", "Security & privacy",
                                                     "Scalability"]]).arrange(RIGHT, buff=0.3)
        VGroup(prim, sec).arrange(DOWN, buff=0.6).move_to(AREA)
        self.say("The jury scores three primary criteria: relevance, reliability, and usefulness. Then innovation, "
                 "usability, security and privacy, and scalability.", FadeIn(h),
                 LaggedStart(*[FadeIn(p, shift=UP * 0.3) for p in prim], *[FadeIn(s) for s in sec], lag_ratio=0.3),
                 run_time=3)
        self.wipe()
        h = heading("Elia's five measures")
        table = [("Traceability", "lines with a working link + a date", "→ 100%", GREEN),
                 ("Accuracy", "wrong facts, figures, dates, names", "→ 0", GREEN),
                 ("Relevance", "reviewer rating per item, for a role", "higher", AMBER),
                 ("Novelty control", "old or repeated news shown as new", "→ 0", GREEN),
                 ("Speed", "time from question to usable answer", "lower", AMBER)]
        rows = VGroup(*[VGroup(T(a, 28, FG, bold=True), T(b, 24, MUTED), T(c, 28, col, bold=True)) for a, b, c, col in table])
        for i, r in enumerate(rows):
            y = 1.6 - i * 0.95
            r[0].move_to([-5.8, y, 0], aligned_edge=LEFT)
            r[1].move_to([-2.0, y, 0], aligned_edge=LEFT)
            r[2].move_to([5.8, y, 0], aligned_edge=RIGHT)
        with self.voice("Elia also gave five measures. Traceability: lines with a working link and a date, target one "
                        "hundred percent. Accuracy: wrong facts, figures, dates or names, target zero. Relevance, "
                        "rated by reviewers. Novelty control: old news shown as new, target zero. And speed, from "
                        "question to usable answer.") as d:
            self.play(FadeIn(h), run_time=0.5)
            self.play(LaggedStart(*[FadeIn(r, shift=UP * 0.2) for r in rows], lag_ratio=1.0), run_time=d - 1)
        self.wipe()
        h = heading("What we must show on 11 December")
        dl = bullets(["A working demonstrator on live public data",
                      "A live demo, including unprepared questions from the jury",
                      "Sources, refresh cadence and self-verification",
                      "Daily operations: hosting, cost, maintenance",
                      "Code + README that another team can run"], 30).move_to(AREA).to_edge(LEFT, buff=1.2)
        with self.voice("On the eleventh of December we must show a working demonstrator on live public data; a live "
                        "demo that takes unprepared questions from the jury; an overview of sources, refresh and "
                        "self-verification; a view on daily operations and cost; and code with a README that another "
                        "team can run.") as d:
            self.play(FadeIn(h), run_time=0.5)
            self.play(LaggedStart(*[FadeIn(b, shift=RIGHT * 0.3) for b in dl], lag_ratio=1.0), run_time=d - 1)
        self.wipe()
        self.calendar()
        self.field()

    def calendar(self):
        h = heading("The calendar")
        events = [("29 Nov", "submitted"), ("1 Dec", "selected"), ("3 Dec 14:00", "mentor onboarding"),
                  ("9 Dec 16:30", "hacking starts, Brussels"), ("10 Dec 17:00", "code freeze"),
                  ("11 Dec 09:00", "pitch materials due"), ("11 Dec 10:00", "pitch + jury questions")]
        axis = Line(LEFT * 6.2, RIGHT * 6.2, color=LINE, stroke_width=4).shift(DOWN * 0.2)
        xs = [-6.0 + i * 2.0 for i in range(7)]
        marks = VGroup()
        for i, ((d, what), x) in enumerate(zip(events, xs)):
            col = GREEN if i < 2 else (RED if "freeze" in what else AMBER)
            dot = Dot([x, -0.2, 0], radius=0.12, color=col)
            lab = VGroup(T(d, 22, col, bold=True), T(what, 20, FG, width=14)).arrange(DOWN, buff=0.08)
            lab.next_to(dot, UP if i % 2 == 0 else DOWN, buff=0.35)
            marks.add(VGroup(dot, lab))
        with self.voice("The calendar. We submitted on the twenty-ninth of November and were selected on the first of "
                        "December. Onboarding with the mentors is on the third of December at two p.m. Hacking "
                        "starts in Brussels on the ninth at four thirty p.m. Code freezes on the tenth at five p.m. "
                        "Pitch materials are due on the eleventh at nine a.m., and we pitch at ten.") as d:
            self.play(FadeIn(h), Create(axis), run_time=1)
            self.play(LaggedStart(*[FadeIn(m, shift=UP * 0.2) for m in marks], lag_ratio=1.0), run_time=d - 1.5)
        self.wipe()

    def field(self):
        h = heading("The field: 12 entries, 6 on the brief")
        teams = ["Evidence Desk", "Provenance Grid", "Primiton", "380kV Signal", "Briefcase", "Monitor-AI"]
        cards = VGroup(*[card(t, None, MUTED, w=3.4, h=0.9, size=24) for t in teams]).arrange_in_grid(2, 3, buff=0.3)
        four = chip("4 of 6 already promise a source and a date on every line", MUTED, 22)
        ours = card("On Record", "measured error rate, failures included", AMBER, w=6.0, h=1.4)
        VGroup(cards, four, ours).arrange(DOWN, buff=0.35).move_to(AREA)
        with self.voice("Twelve teams entered this challenge; six are really on the brief. Four of them already "
                        "promise a source and a date on every line."):
            self.play(FadeIn(h), LaggedStart(*[FadeIn(c) for c in cards], lag_ratio=0.2), run_time=1.5)
            self.play(FadeIn(four, shift=UP * 0.2), run_time=0.8)
        self.say("The closest rival is Evidence Desk, which also explains price spikes with precedents. But nobody "
                 "else claims a measured error rate. That is our edge: measured proof, failures included.",
                 FadeIn(ours, shift=UP * 0.3), Indicate(cards[0], color=AMBER), run_time=1.5)
        self.wipe()
