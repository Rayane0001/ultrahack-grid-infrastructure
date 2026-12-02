"""Part 3: On Record, the product and how it is built (docs/spec.md)."""
from kit import *


def chat(question, lines, receipt, width=13.4):
    """A chat window: the question bubble, answer lines, the offer of the brief and the receipt."""
    q = panel(T(question, 24, FG, width=72), BLUE, pad=0.25)
    body = VGroup(*lines).arrange(DOWN, aligned_edge=LEFT, buff=0.3)
    more = T("Do you want the full brief?", 22, AMBER)
    rec = M(receipt, 18)
    content = VGroup(q, body, more, rec).arrange(DOWN, aligned_edge=LEFT, buff=0.3)
    q.align_to(content, RIGHT)
    box = RoundedRectangle(corner_radius=0.2, width=width, height=content.height + 0.6, fill_color=PANEL,
                           fill_opacity=1, stroke_color=LINE, stroke_width=2)
    content.move_to(box)
    return VGroup(box, q, body, more, rec)


class Product(Narrated):
    def construct(self):
        chapter(self, 3, "On Record", "What it is, the rules it keeps, how an answer is made")
        h = heading("An assistant for Elia's market teams", GREEN)
        where = VGroup(*[chip(s, c, 30) for s, c in [("Teams", PURPLE), ("Email", BLUE), ("Mobile web page", GREEN)]]
                       ).arrange(RIGHT, buff=0.5)
        three = VGroup(*[panel(VGroup(T(f"{i}", 32, AMBER, bold=True), T("one fact", 30),
                                      M("source · date · query", 22)).arrange(RIGHT, buff=0.4), LINE, w=9.0, h=1.0)
                         for i in (1, 2, 3)]).arrange(DOWN, buff=0.25)
        offer = T("then: \"Do you want the full brief?\"", 30, AMBER)
        VGroup(where, three, offer).arrange(DOWN, buff=0.5).move_to(AREA)
        self.say("On Record is an assistant for Elia's market teams. You ask in Teams, by email, or on a mobile web "
                 "page. Every answer is three sourced, dated lines, then an offer of the full brief.", FadeIn(h),
                 LaggedStart(*[FadeIn(w) for w in where], lag_ratio=0.3),
                 LaggedStart(*[FadeIn(t, shift=UP * 0.2) for t in three], lag_ratio=0.3), FadeIn(offer), run_time=4)
        self.wipe()
        h = heading("The name is the promise", GREEN)
        promise = VGroup(card("Figures", "come from a query on public data, written by code", AMBER, w=4.0, h=2.0),
                         card("Statements", "are exact quotes, checked word for word", BLUE, w=4.0, h=2.0),
                         card("Nothing found", "it says where it looked: sources, period, documents", GREEN, w=4.0, h=2.0)
                         ).arrange(RIGHT, buff=0.3)
        with self.voice("The name is the promise: everything it says is on the record. A figure comes from a query on "
                        "public data. A statement by a company is an exact quote from its letter. And when it finds "
                        "nothing, it says where it looked.") as d:
            self.play(FadeIn(h), run_time=0.4)
            self.play(LaggedStart(*[FadeIn(p, shift=UP * 0.3) for p in promise], lag_ratio=1.0), run_time=d - 0.8)
        self.wipe()
        lines = [kind_line("FACT", "Tihange 3 stopped automatically at 18:54 (Belgian time): 1,030 MW lost. Notice "
                           "published at 18:56.", "[Elia ods202 · published 9 Nov 2026 · query]", BLUE, width=88, size=20),
                 kind_line("FACT", "The shortfall reached 1,440 MW at 20:15 and the price 1,234.34 EUR/MWh at 19:30: the "
                           "deepest shortfall since 29 June 2024. Wind +93 MW, load −52 MW, solar 0 MW against forecast; "
                           "451 MW not explained.", "[Elia ods134, ods031, ods001, ods209 · queries]", BLUE, width=88, size=20),
                 kind_line("FACT", "Five earlier days went beyond 1,150 MW: three driven by solar, two by wind (all "
                           "\"different cause\"); price peaks 454 to 800 EUR/MWh.",
                           "[Elia ods134, ods032, ods031 · query]", BLUE, width=88, size=20)]
        c = chat("Prices spiked on Monday 9 November in the evening. What happened, and has this happened before?",
                 lines, "Receipt: 6 datasets · 11 figures recomputed · 0 lines rejected · 4 s   (illustrative)")
        c.move_to(ORIGIN)
        self.add(c[0])
        self.say("Here is a real example. Ask: prices spiked on Monday the ninth of November in the evening; what "
                 "happened, and has this happened before?", FadeIn(c[0]), FadeIn(c[1], shift=LEFT * 0.3), run_time=1.2)
        self.say("Line one, a fact: Tihange 3 stopped automatically at eighteen fifty-four, Belgian time. One thousand "
                 "and thirty megawatts lost. The notice was published two minutes later.",
                 FadeIn(c[2][0], shift=UP * 0.2), run_time=1)
        self.say("Line two: the shortfall reached one thousand four hundred and forty megawatts, the deepest since June "
                 "2024, and the price peaked at one thousand two hundred and thirty-four euros. Wind, solar and load "
                 "were close to forecast, so four hundred and fifty-one megawatts stay unexplained, and the answer "
                 "says so.", FadeIn(c[2][1], shift=UP * 0.2), run_time=1)
        self.say("Line three: five earlier days went beyond eleven hundred and fifty megawatts, three driven by solar "
                 "and two by wind, so all of them are a different cause.", FadeIn(c[2][2], shift=UP * 0.2), run_time=1)
        self.say("Then the offer of the full brief, and under every answer, a receipt: datasets used, figures "
                 "recomputed, lines rejected, seconds taken.", FadeIn(c[3]), FadeIn(c[4]), Indicate(c[4], color=AMBER),
                 run_time=1.5)
        self.wipe()


class CoreRules(Narrated):
    def construct(self):
        h = heading("Eleven rules; four matter most", GREEN)
        big = [("R1", "The model never writes a figure", "Code writes every number from a dataset or a computation, "
                "with its query one click away", AMBER),
               ("R2", "Exact quotes or nothing", "Every statement attributed to a party is checked word for word "
                "against the stored text, or dropped", BLUE),
               ("R9", "The error count is shown", "Zero is never claimed. What failed stays visible", RED),
               ("R10", "Closed answering, open collection", "Answers come only from the dated record; a missing "
                "subject is collected and stored first", GREEN)]
        cards = VGroup(*[card(f"{k} · {t}", b, c, w=6.2, h=1.75, size=24) for k, t, b, c in big]
                       ).arrange_in_grid(2, 2, buff=0.3).move_to(AREA)
        self.say("Eleven rules make that possible. Four matter most.", FadeIn(h), run_time=0.6)
        texts = ["Rule one: the model never writes a figure. Every number is written by code from a public dataset or "
                 "a computation, with its query one click away.",
                 "Rule two: every statement attributed to a party is an exact quote, checked word for word against the "
                 "stored text, or dropped.",
                 "Rule nine: the error count is shown, and zero is never claimed. What failed stays visible.",
                 "Rule ten: closed answering, open collection. Answers come only from our dated record. If a subject "
                 "is missing, the tool collects it first, stores it with dates, then answers. No web result goes "
                 "straight into an answer."]
        for cd, t in zip(cards, texts):
            self.say(t, FadeIn(cd, shift=UP * 0.2), run_time=0.8)
        self.wipe()
        h = heading("The other seven", GREEN)
        rest = bullets(["R3  a link and a publication date on every line",
                        "R4  nothing found: say which sources, period, number of documents",
                        "R5  fact, quote, reading, prediction: labelled by a word",
                        "R6  registers before press; one story counts once",
                        "R7  organisations only, never a person",
                        "R8  public sources only, terms respected; elia.be never fetched by script",
                        "R11 every query has an \"as of\" date: replay any day with only what was public then"],
                       26, GREEN, width=70, buff=0.25).move_to(AREA).to_edge(LEFT, buff=1.0)
        with self.voice("The others: a link and a date on every line. Say where it looked when nothing is found. Fact, "
                        "quote, reading and prediction are labelled by a word. Registers before press, and one story "
                        "counted once. Organisations only. Public sources only. And every query has an as-of date, so "
                        "we can replay any past day with only what was public then.") as d:
            self.play(FadeIn(h), run_time=0.4)
            self.play(LaggedStart(*[FadeIn(r, shift=RIGHT * 0.2) for r in rest], lag_ratio=1.0), run_time=d - 0.8)
        self.wipe()


class Chain(Narrated):
    def construct(self):
        h = heading("How an answer is made", GREEN)
        boxes, arrows = flow(["Understand", "Search", "Choose", "Verify", "Display"],
                             [PURPLE, AMBER, PURPLE, GREEN, BLUE], w=2.2, h=1.0, buff=0.42, size=24)
        boxes.shift(UP * 1.2)
        arrows.shift(UP * 1.2)
        who = VGroup(*[T(s, 20, PURPLE if s == "model" else MUTED, bold=True).next_to(b, UP, buff=0.15)
                       for s, b in zip(["model", "code", "model", "code", "code"], boxes)])
        self.say("How an answer is made: five steps, and the model touches only two of them.", FadeIn(h),
                 LaggedStart(*[FadeIn(b) for b in boxes], lag_ratio=0.2), LaggedStart(*[GrowArrow(a) for a in arrows]),
                 FadeIn(who), run_time=2.5)
        details = [
            (0, M('{"type": "Q2", "party": null, "topic": "price spike",\n "period": "2026-11-09 evening", "language": "en"}',
                  26, FG),
             "Understand: a fast model turns the question into a small structured object: which of the six "
             "questions, which party, topic, period and language."),
            (1, VGroup(M("SELECT … FROM fact WHERE … AND visible_from <= as_of", 26, FG),
                       T("each result: identifier · source · dates · query", 28, MUTED)).arrange(DOWN, buff=0.25),
             "Search: plain Python queries our SQLite database, as of a date. Each result is a fact with an "
             "identifier, a source, dates, and the query behind it."),
            (2, VGroup(M('{"lines": [{"fact_id": "f_81234"}, …], "reading": null}', 26, FG),
                       T("at most 3 identifiers, from the list offered · no tools · reading line: no digits", 26, MUTED)
                       ).arrange(DOWN, buff=0.25),
             "Choose: the model picks at most three facts, by identifier only, from the list it was offered. It has "
             "no tools, and it may add one optional reading line with no digits. So it cannot invent a number, and "
             "text hidden in a source cannot make it do anything."),
            (3, bullets(["quotes matched word for word", "every figure traced to an allowed origin",
                         "party names from our table", "link and dates present", "failed line: dropped and counted"],
                        28, GREEN, buff=0.15),
             "Verify, in code, not with a second model: quotes matched word for word, figures traced to an allowed "
             "origin, party names from our table, links and dates present. Any line that fails is dropped and "
             "counted on the receipt."),
            (4, VGroup(*[chip(s, BLUE, 28) for s in ["Teams", "Email", "Web page", "Command line", "MCP"]]
                       ).arrange(RIGHT, buff=0.3),
             "Display: templates in four languages turn the same answer object into a Teams message, an email, a web "
             "page, or a command-line answer.")]
        shown = None
        for i, mob, text in details:
            mob.move_to(DOWN * 1.3)
            ring = SurroundingRectangle(boxes[i], color=FG, buff=0.08, corner_radius=0.15)
            with self.voice(text):
                if shown:
                    self.play(*[FadeOut(m) for m in shown], run_time=0.3)
                self.play(FadeIn(mob, shift=UP * 0.2), Create(ring), run_time=0.7)
            shown = (mob, ring)
        self.wipe()


class Recipes(Narrated):
    def construct(self):
        h = heading("One recipe per question", GREEN)
        rec = [("Q1 · This week", "New since your last update, filtered by profile and rarity. Ask twice: "
                "\"nothing new\"."),
               ("Q2 · Price spike", "Drivers in MW, the unexplained share, up to 5 precedents; same main driver "
                "first."),
               ("Q3 · Rule change", "Dated timeline of the file, next step if a source states it, effect on Elia's "
                "simulation, who said what."),
               ("Q4 · Before a meeting", "What it did (registers first), what it said, what was not found."),
               ("Q5 · Support or oppose", "Per party: stance + exact quote, letter date, CREG link; who did not "
                "respond."),
               ("Q6 · Likely reaction", "Stance labelled \"prediction\", past quotes behind it, measured hit rate. "
                "No role play.")]
        cards = VGroup(*[card(t, b, AMBER if i < 3 else BLUE, w=4.3, h=2.1, size=24) for i, (t, b) in enumerate(rec)]
                       ).arrange_in_grid(2, 3, buff=0.25).move_to(AREA)
        self.say("Each of the six questions has its own recipe.", FadeIn(h), run_time=0.5)
        texts = ["Q1, this week: items new since your last update, filtered by your profile and by rarity. Ask twice, "
                 "and the second answer is: nothing new.",
                 "Q2, a price spike: the drivers in megawatts, the unexplained share, and up to five precedents, with "
                 "those sharing the same main driver first.",
                 "Q3, a rule change: the dated timeline of the file, the next step if a source states it, the effect "
                 "measured on Elia's simulation, and who said what.",
                 "Q4, before a meeting: what the company did, registers first, what it said, and what was not found.",
                 "Q5, who supports and who opposes: per party, the stance and an exact quote, plus who did not respond.",
                 "Q6, a likely reaction: a stance labelled prediction, with the past quotes behind it and our measured "
                 "hit rate. Never a role play, and specific points are not guessed."]
        for cd, t in zip(cards, texts):
            self.say(t, FadeIn(cd, shift=UP * 0.2), run_time=0.8)
        self.wipe()
        lines = [kind_line("QUOTE", "FEBEG, supports: \"In general, FEBEG welcomes the proposed changes to the FRR "
                           "activation strategy, as they contribute to reducing overall balancing costs and help refine "
                           "the imbalance price formation mechanism.\"", "[response letter · annex of CREG decision (B)3047]",
                           GREEN, width=88, size=19),
                 kind_line("QUOTE", "Febeliec, supports: \"Febeliec is in favor of the proposed amendments of Elia, "
                           "insofar the expectation of lower aFRR costs compared to mFRR materializes and of course "
                           "system security is not jeopardized.\"", "[response letter · annex of CREG decision (B)3047]",
                           GREEN, width=88, size=19),
                 kind_line("QUOTE", "Yuso, asks for a change: \"However, we note that the impact of changing the "
                           "activation strategy on reactive balancing - a key part of Elia's balancing philosophy - has "
                           "not been addressed.\"", "[response letter · annex of CREG decision (B)3047]",
                           AMBER, width=88, size=19)]
        c = chat("Who supports the new FRR activation strategy, who opposes it, and why?", lines,
                 "+ tally by code: who opposes, or \"none found\"; who did not respond")
        self.say("Here is Q5 on a real file, the new activation strategy for reserves. Three exact quotes from the "
                 "letters, each with its stance and its source. FEBEG and Febeliec support it; Yuso asks for a change. "
                 "Code then adds a tally: who opposes, and who did not respond.", FadeIn(c[0]), FadeIn(c[1]),
                 LaggedStart(*[FadeIn(x, shift=UP * 0.2) for x in c[2]], lag_ratio=0.6), FadeIn(c[3]), FadeIn(c[4]),
                 run_time=6)
        self.wipe()


class Proactive(Narrated):
    def construct(self):
        h = heading("It also speaks without being asked", GREEN)
        items = [("Spike alert", "our model, on near-real-time data", RED),
                 ("Outage alert", "forced outage of 300 MW or more", RED),
                 ("Digest", "daily or weekly, per profile, by email and Teams", BLUE),
                 ("Rule change", "new CREG decision, consultation opened or closed", AMBER),
                 ("Predictions", "stances on open consultations, logged before the responses", PURPLE)]
        cards = VGroup(*[card(t, b, c, w=4.3, h=1.6, size=24) for t, b, c in items]).arrange_in_grid(2, 3, buff=0.3)
        cards.move_to(AREA)
        with self.voice("On Record also speaks without being asked. A spike alert from our model, on near-real-time "
                        "data. An alert when a forced outage of three hundred megawatts or more is announced. A daily "
                        "or weekly digest per profile, by email and Teams. A flag when a rule changes. And predictions "
                        "on open consultations, logged and dated before the responses are published, so the jury can "
                        "check them against the real ones.") as d:
            self.play(FadeIn(h), run_time=0.4)
            self.play(LaggedStart(*[FadeIn(c, shift=UP * 0.2) for c in cards], lag_ratio=1.0), run_time=d - 0.8)
        self.wipe()
        h = heading("Profiles: only what matters to you", GREEN)
        profiles = VGroup(*[chip(s, c, 24) for s, c in [("aFRR / mFRR reserves (BSP)", AMBER), ("Imbalance (BRP)", RED),
                                                        ("Storage and new entrants", GREEN), ("Client relations", BLUE)]]
                          ).arrange_in_grid(2, 2, buff=0.3)
        item = kind_line("FACT", "Aspiravi Harelbeke BESS, 60 MW, first listed 25 Nov 2026.",
                         "[Elia ods179 · seen 25 Nov 2026]", GREEN, width=70, size=24)
        why = T("why for you: storage profile, new unit of 25 MW or more", 24, GREEN, bold=True)
        quiet = M("journal · 2 Dec · imbalance profile: nothing notable (kept silent: below rarity threshold)", 18)
        detail = VGroup(item, why, quiet).arrange(DOWN, aligned_edge=LEFT, buff=0.35)
        VGroup(profiles, detail).arrange(DOWN, buff=0.7).move_to(AREA)
        self.say("To stay relevant, each user has a profile: a product and a role. We start with four: reserves, "
                 "imbalance, storage and new entrants, and client relations.", FadeIn(h),
                 LaggedStart(*[FadeIn(p) for p in profiles], lag_ratio=0.4), run_time=2.5)
        self.say("An item appears only if it is rare for that profile, and it says why: storage profile, new unit of "
                 "twenty-five megawatts or more.", FadeIn(item, shift=UP * 0.2), FadeIn(why), run_time=1.5)
        self.say("On a quiet day it says nothing notable, and the journal records what it kept silent, and why.",
                 FadeIn(quiet, shift=UP * 0.2), run_time=1)
        self.wipe()
        h = heading("One core, thin surfaces", GREEN)
        surf = VGroup(*[card(t, b, c, w=4.3, h=1.5, size=24) for t, b, c in [
            ("Command line", "used by the tests", MUTED), ("Teams bot", "answers, digests, alerts", PURPLE),
            ("Mailbox", "write to it, it replies", BLUE), ("Web page by QR", "the jury asks here, no account", GREEN),
            ("MCP server", "for assistants Elia already has", AMBER), ("Replay", "any past day, only what was public",
                                                                       RED)]]).arrange_in_grid(2, 3, buff=0.3)
        surf.move_to(AREA)
        with self.voice("One core, thin surfaces. The command line, used by the tests. A Teams bot. A mailbox you write "
                        "to. A mobile web page opened by QR code, where the jury asks its own questions. An MCP server, "
                        "for the assistants Elia already has. And a replay page that replays any past day with only "
                        "what was public at each instant.") as d:
            self.play(FadeIn(h), run_time=0.4)
            self.play(LaggedStart(*[FadeIn(c, shift=UP * 0.2) for c in surf], lag_ratio=1.0), run_time=d - 0.8)
        self.wipe()
        h = heading("It grades itself, every day", GREEN)
        ev = bullets(["A fixed set of 36+ questions in 4 languages, 6 of them traps, with frozen answers",
                      "A scoreboard: Elia's 5 measures, alert precision, prediction rate, and the failures",
                      "A journal: what it collected, said, and kept silent",
                      "A prediction ledger, graded when the real response is published",
                      "50 model-graded rows checked by a person"], 28, GREEN, width=64).move_to(AREA)
        ev.to_edge(LEFT, buff=1.0)
        with self.voice("And it grades itself every day. A fixed set of at least thirty-six questions in four languages, "
                        "six of them traps, with frozen expected answers. A scoreboard of Elia's five measures, with the "
                        "failures. A journal of what it collected, said, and kept silent. A ledger that grades every "
                        "prediction once the real response is published. And fifty model-graded rows, checked by a "
                        "person.") as d:
            self.play(FadeIn(h), run_time=0.4)
            self.play(LaggedStart(*[FadeIn(b, shift=RIGHT * 0.2) for b in ev], lag_ratio=1.0), run_time=d - 0.8)
        self.wipe()


class Build(Narrated):
    def construct(self):
        h = heading("Under the hood: deliberately simple", GREEN)
        src = VGroup(*[chip(s, MUTED, 20) for s in ["Elia Open Data", "CREG", "ENTSO-E · energy-charts",
                                                     "RSS · press pages", "GDELT", "ACER"]]
                     ).arrange_in_grid(2, 3, buff=(0.3, 0.2)).move_to(UP * 1.7)
        col = card("Collectors", "one file per source, every 5 min or nightly", AMBER, w=2.9, h=1.7, size=22)
        db = card("SQLite", "one file · FTS5 · the fact table", BLUE, w=2.7, h=1.7, size=22)
        ask = card("ask", "the 5-step chain", GREEN, w=2.3, h=1.7, size=22)
        out = card("Surfaces", "Teams · email · web · MCP", PURPLE, w=2.6, h=1.7, size=22)
        pipe = VGroup(col, db, ask, out).arrange(RIGHT, buff=0.4).move_to(DOWN * 0.5)
        arrows = VGroup(Arrow(src.get_bottom(), col.get_top(), color=MUTED, buff=0.1),
                        *[Arrow(a.get_right(), b.get_left(), color=MUTED, buff=0.06) for a, b in zip(pipe, pipe[1:])])
        self.say("Under the hood it is deliberately simple. Python with uv, and one SQLite file with full-text search. "
                 "One collector per source. Everything is precomputed at collection, so answering is just choosing "
                 "among prepared facts.", FadeIn(h), LaggedStart(*[FadeIn(s) for s in src], lag_ratio=0.15),
                 LaggedStart(*[AnimationGroup(GrowArrow(a), FadeIn(p, shift=RIGHT * 0.2)) for a, p in zip(arrows, pipe)],
                             lag_ratio=0.5), run_time=5)
        ops = VGroup(chip("live: Claude Haiku understands, Sonnet chooses", PURPLE, 22),
                     chip("offline: headless Claude sessions, cached", PURPLE, 22),
                     chip("one Azure VM · worker every 5 min + nightly", BLUE, 22)).arrange(RIGHT, buff=0.2)
        ops.scale_to_fit_width(min(ops.width, 13.4))
        ops.to_edge(DOWN, buff=0.3)
        self.say("Live answers use Claude: Haiku to understand, Sonnet to choose, kept only with zero errors on the "
                 "test set. Offline extraction of letters runs through headless Claude sessions, with a cache. It all "
                 "runs on one Azure VM, with a worker every five minutes and a nightly job.",
                 LaggedStart(*[FadeIn(o, shift=UP * 0.2) for o in ops], lag_ratio=0.6), run_time=3)
        self.wipe()
        h = heading("Build order: spec §12", GREEN)
        p0 = card("0 · Contracts and fixtures", "schema with the fact table · answer object · fixture database "
                  "from proof/ · CI", AMBER, w=12.2, h=1.4, size=26)
        pk = ["1 Collectors", "2 Facts", "3 ask chain", "4 Other questions", "5 Proactive", "6 Surfaces",
              "7 Evaluation", "8 Operations"]
        grid = VGroup(*[chip(p, BLUE, 24) for p in pk]).arrange_in_grid(2, 4, buff=(0.35, 0.3))
        VGroup(p0, grid).arrange(DOWN, buff=0.5).move_to(UP * 0.2)
        self.say("The build order is in section twelve of the spec. Package zero comes first: the database schema, "
                 "the answer object, a fixture database from our proof data, and continuous integration.", FadeIn(h),
                 FadeIn(p0, shift=DOWN * 0.2), run_time=1.5)
        self.say("Then eight packages run in parallel, each tested against the fixtures: collectors, facts, the "
                 "answer chain, the remaining questions, alerts, surfaces, evaluation, and operations. Deploy as soon "
                 "as the collectors run: the journal's length counts.",
                 LaggedStart(*[FadeIn(g, scale=1.1) for g in grid], lag_ratio=0.25), run_time=4)
        rule = T("Test fails at code freeze → out of the demo, onto \"what does not work\".\n"
                 "\"Done\" date in the spec only when the test passes.", 26, AMBER, bold=True).to_edge(DOWN, buff=0.5)
        self.say("A requirement whose test fails at code freeze leaves the demo, and goes on the list of what does not "
                 "work. Nothing half done on screen. And write the date in the spec's Done column only when its test "
                 "passes.", FadeIn(rule, shift=UP * 0.2), run_time=1.2)
        self.wipe()
        h = heading("The pitch demo, in six steps", GREEN)
        demo = bullets(["The real journal since deployment", "9 Nov replayed: only what was public at each instant",
                        "The jury asks on its own phones (QR code)", "A trick question: \"nothing found, here is where I "
                        "looked\"", "Our logged predictions on current consultations", "The scoreboard, failures included"],
                       30, AMBER, width=60).move_to(AREA).to_edge(LEFT, buff=1.2)
        with self.voice("The pitch demo has six steps. The real journal since deployment. The ninth of November "
                        "replayed, with only what was public at each instant. The jury asking on its own phones. A "
                        "trick question that returns: nothing found, here is where I looked. Our logged predictions "
                        "on current consultations. And the scoreboard, failures included.") as d:
            self.play(FadeIn(h), run_time=0.4)
            self.play(LaggedStart(*[FadeIn(b, shift=RIGHT * 0.2) for b in demo], lag_ratio=1.0), run_time=d - 0.8)
        self.wipe()
