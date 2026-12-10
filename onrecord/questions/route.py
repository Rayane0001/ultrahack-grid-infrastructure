"""Routing by code after the model's reading: the model's type alone sent a German question to Belgian price events
and "latest news on Luminus" to the general feed (F7)."""
import re
import textwrap
from datetime import timedelta

from onrecord.facts import parties
from onrecord.facts.dossiers import english
from onrecord.facts.events import ts
from onrecord.questions import STOP, balancing, counts, netpos, reserves
from onrecord.questions.q3 import BOILERPLATE, FORMULA, NAMED
from onrecord.tags import profiles, tag

HOME = ("BE", "EU")
# words that name no subject: "the most impressive event of 2025" is what's new over that year, not a search
GENERIC = set("my our me product products market markets news update updates energy electricity power belgium belgian "
              "week this last recent recently latest thing things anything everything important matters matter "
              "happened new developments today yesterday month year grid balancing event events most biggest big major "
              "key main top notable impressive remarkable significant regulation regulatory weekly daily monthly "
              "yearly annual overview summary recap review report operator operators company companies player players "
              "participant participants dernier dernière derniers dernières récent récente récents récentes laatste "
              "recente neueste letzte aktuelle eu european europe europa européen européenne europees europese "
              "europäisch europäische europäischen marché markt elektriciteitsmarkt strommarkt électricité "
              "l'électricité elektriciteit strom service services".split())
PRICES = re.compile(r"pric|prix|prij|preis|imbalance|balanc|d[ée]s[ée]quilibre|onbalans|ausgleich|peak|pic|piek|spitze|"
                    r"spike|shortfall|surplus|grid|r[ée]seau", re.I)
WHY = re.compile(r"\b(?:why|pourquoi|waarom|warum)\b", re.I)
DECIDED = set("decision decisions decide decided decides ruling rulings approved validated décision décisions décidé "
              "décidée validé beslissing beslissingen besluit besluiten beslist entscheidung entscheidungen "
              "entschieden".split())  # "what did the CREG decide recently?": its newest decisions, no file named
SAID = set("consultation consultations response responses said say says position positions statement statements "
           "letter letters view views opinion opinions stance stances".split())  # what a party said, no file named

# doubts about the assistant itself, no subject named: how answers are made and its measured errors (proof)
RELIABLE = re.compile(r"\bhow often\b.{0,25}\b(?:wrong|mistakes?|errors?)\b|\berror rate\b|\breliable\b|"
                      r"\bcan (?:i|we) trust\b|\bmak\w* (?:things|it|stuff) up\b|\bchat ?gpt\b|\bwrapper\b|"
                      r"\bvous (?:vous )?trompez\b|\btaux d'erreurs?\b|\bfiables?\b|\binventez\b|\bhallucin|"
                      r"\bvergis\w*|\bfoutmarge\b|\bbetrouwba\w*|\bverzin\w*|\bhoe vaak\b.{0,25}\bfout|"
                      r"\birrst\b|\bfehlerquote\b|\bzuverlässig\w*|\berfinde\w*|\bwie oft\b.{0,25}\bfalsch", re.I)
RULE = re.compile(r"formula|formule|formel|m[ée]thodolog|methodiek|methodik", re.I)  # with FORMULA: the new formula

# with a battery word: the storage on Elia's unit register, not its earnings
REGISTER = re.compile(r"regist|install|geïnstalleerd|\bparc\b|fleet|\bpark\b|connected|raccord|aangesloten|"
                      r"angeschlossen", re.I)

# the weather asked for itself, not a warning or its effect on the grid: only the warnings are in the record
WEATHER = re.compile(r"\b(?:weather|m[ée]t[ée]o|quel temps|het weer|wetter)\b", re.I)
OUTLOOK = re.compile(r"warn|alert|avertissement|vigilance|waarschuw|grid|r[ée]seau|\bnet\b|netz|pri[cxj]|preis", re.I)


def route(conn, u: dict, as_of: str, question: str = "") -> dict:
    """Another market: only what the record holds on it ("other", market set). What's new about a company: its brief
    (a regulator or TSO stays what's new). What's new on a topic no profile follows: the full-text search. A forecast
    of a period already over is what happened then (the model read "ya eu koi le 20/11/2025" as a grid outlook); "right
    now" (Q8) is not over, even when the model gives the instant asked as the period's end. A forecast of the weather
    itself is none of ours (the model read "Quel temps fera-t-il à Bruxelles demain ?" as tomorrow's grid outlook)."""
    # Q6 with no company: in a Teams conversation the VM's model read both questions below as a likely reaction and
    # the answer searched the consultation responses (10 Dec 2026); no company, so nothing to forecast
    if (u["type"], u.get("metric")) == ("figure", "balancing") or u["type"] in ("other", "figure", "Q1", "Q2", "Q6") \
            and not u.get("party") and (u.get("period_from") or "") <= as_of and balancing.asked(question):
        return {**u, "type": "figure", "metric": "balancing"}  # alpha, MIP, activated volumes: "the record lacks them"
    if (u["type"], u.get("metric")) == ("figure", "capacity_prices") or not u.get("party") and reserves.asked(question):
        return {**u, "type": "figure", "metric": "capacity_prices"}  # D18: the model read them as other or Q1
    if u["type"] in ("other", "figure") and "elia" in (u.get("party") or "elia").lower() and \
            reserves.BATTERIES.search(question) and REGISTER.search(question):  # Elia's register, no one else's
        return {**u, "type": "figure", "metric": "installed_mw", "fuel": "Energy Storage"}  # NVIDIA said other
    if (u["type"], u.get("metric")) == ("figure", "net_position") or not u.get("party") and netpos.asked(question):
        return {**u, "type": "figure", "metric": "net_position"}  # D18: "is Belgium importing?"
    if u["type"] in ("other", "Q1", "Q6") and not u.get("party") and counts.OUTAGE.search(question) \
            and (u.get("period_from") or "9") <= as_of:  # a past period: counted from ods202, not "not covered"
        return {**u, "type": "figure", "metric": "outage_ranking"}
    if u["type"] == "other" and not u.get("party") and not u.get("topic") and RELIABLE.search(question):
        return {**u, "type": "proof"}  # "how often are you wrong?", "a ChatGPT wrapper?": Gemini read them as other
    if u["type"] == "other" and FORMULA.search(question) and RULE.search(question):
        return {**u, "type": "Q3"}  # "what does the new imbalance price formula mean for us?": Gemini said other
    if u["type"] == "other" and (u.get("period_from") or "") > as_of and not WHY.search(question) and \
            re.search(r"pri[cxj]|preis", question, re.I) and not words(u.get("topic")) & DECIDED:
        return {**u, "type": "figure", "metric": "grid_outlook"}  # "the day-ahead price on 20 December": a forecast,
    # figure.py says how far ahead it sees
    if stats(u, question, as_of):  # "above 1,000 EUR/MWh in 2026 vs 2025", "BE vs FR day-ahead last week": counted
        return {**u, "type": "figure", "metric": "price_stats", "country": "BE"}  # by code (jury pass, 10 Dec 2026)
    if u["type"] == "Q6" and not u.get("party") and u.get("metric"):  # no company to forecast: the figure it named
        return {**u, "type": "figure"}  # (the VM's model read "what is critical on the grid right now?" as Q6)
    if u["type"] == "figure" and WEATHER.search(question) and not OUTLOOK.search(question):
        return {**u, "type": "other", "metric": None}
    if u["type"] == "figure" and u.get("party") and u.get("metric") in ("price_stats", "installed_mw"):
        return {**u, "type": "other", "metric": None}  # "how much did Yuso make from aFRR?": no company's money here
    if u["type"] == "Q1" and u.get("period_from") and u.get("period_to") and not u.get("party") \
            and ts(u["period_to"]) - ts(u["period_from"]) <= timedelta(hours=48) \
            and ts(u["period_to"]) <= ts(as_of) - timedelta(hours=12) and PRICES.search(u.get("topic") or "prices"):
        return {**u, "type": "Q2"}  # "what happened to imbalance prices on 7 July 2025?": that day's events
    if u["type"] == "figure" and u.get("metric") == "price_stats" and WHY.search(question) \
            and not counts.STATS.search(question) and not counts.dayahead(question):
        return {**u, "type": "Q2", "metric": None}  # "the highest price last week and why?": its event explained
    if u["type"] == "Q1" and not u.get("party") and WHY.search(question) and PRICES.search(u.get("topic") or ""):
        return {**u, "type": "Q2"}  # "why were imbalance prices high last week?": the week's events explained
    if u["type"] == "figure" and u.get("period_to") and u["period_to"] <= as_of \
            and u.get("metric") not in ("critical_now", "spike_risk", *counts.METRICS):  # about now, or a past figure
        return {**u, "type": "Q2", "metric": None}
    country = u.get("country") or "BE"  # answers logged before 9 Dec 2026 have no country: they were Belgian
    keeps_party = u["type"] in ("Q4", "Q6") and u.get("party")
    if country not in HOME and not keeps_party:
        return {**u, "type": "other", "market": country}
    named = (m := NAMED.search(question)) and (f"creg_B{m[1]}", f"acer_{int(m[2] or 0):02d}-{m[3]}")
    if u["type"] in ("Q1", "other") and named and conn.execute("SELECT 1 FROM dossier WHERE id IN (?, ?)",
                                                               named).fetchone():
        return {**u, "type": "Q3"}  # "status of B3047?": the model said other
    if u["type"] in ("Q1", "Q3", "other") and not named and (p := u.get("party") and parties.find(conn, u["party"])) \
            and p["type"] == "regulator" and (words(u.get("topic")) | words(question)) & DECIDED \
            and not words(u.get("topic")) - GENERIC - DECIDED - words(u["party"]):
        return {**u, "type": "Q3", "latest": p["name"]}  # its newest decisions, not one file the model picks
    if u["type"] == "other" and u.get("topic") and u.get("party") \
            and (p := parties.find(conn, u["party"])) and p["type"] == "regulator":
        return {**u, "type": "Q3"}  # "when did ACER decide on the pricing methodology?": the model said other
    if u["type"] == "Q5" and u.get("party") and parties.find(conn, u["party"]) \
            and not set(re.findall(r"[^\W\d]+", (u.get("topic") or "").lower())) - STOP - GENERIC - SAID:
        return {**u, "type": "Q4"}  # "Febeliec, qu'ont-ils dit dans les consultations ?": its positions, no file named
    unit = u.get("party") or (u["type"] == "Q4" and plant(conn, question, as_of))
    if u["type"] in ("Q1", "Q4") and unit and not parties.find(conn, unit) and (owner := parties.owner_of_unit(unit)):
        if u["type"] == "Q4":  # "brief me on the owner of the Ringvaart plant", "the company behind the Harelbeke
            return {**u, "party": {parties.slug(n): n for n in parties.seed()}[owner]}  # battery": its owner
        return {**u, "type": "other"}  # "what happened when Tihange 3 tripped?": the plant's own facts
    if u["type"] == "Q4" and u.get("party") and not parties.find(conn, u["party"]) and conn.execute(
            "SELECT 1 FROM fact WHERE search LIKE ? AND visible_from <= ? LIMIT 1", (f"%{u['party']}%", as_of)
            ).fetchone():
        return {**u, "type": "other"}  # "what do we know about Estor-Lux?": no party record, but its unit is there
    if u["type"] == "Q1" and u.get("party"):
        p = parties.find(conn, u["party"])
        if not p or p["type"] not in ("regulator", "TSO"):
            return {**u, "type": "Q4"}
        if p["type"] == "regulator" and unfollowed(u.get("topic")):
            return {**u, "type": "Q3"}  # "quelles enchères CRM la CREG a-t-elle validées ?": its file, not its feed
        return u  # what's new from the regulator, not a full-text search on its topic ("regulation"): h-w-en-reg
    if u["type"] == "Q1" and unfollowed(u.get("topic")):
        return {**u, "type": "other", "news_on": True}  # what's new on a subject: its facts, not a poem's
    return u

RESERVES = re.compile(r"\b(?:a?FRR|mFRR|FCR|capacit\w*|r[ée]serv\w*)", re.I)  # not imbalance or day-ahead prices


def stats(u: dict, question: str, as_of: str) -> bool:
    """A count, average or comparison of past imbalance or day-ahead prices, which counts.py computes."""
    q = question
    if u["type"] not in ("Q1", "Q2", "figure", "other") or u.get("party") or RESERVES.search(q) \
            or u.get("metric") in ("spike_risk", "grid_outlook", "critical_now") \
            or (u.get("period_from") or "") > as_of \
            or not (PRICES.search(q) or counts.DAYAHEAD.search(q) or counts.NEGATIVE.search(q)):
        return False
    asks = counts.STATS.search(q) or counts.VERSUS.search(q)
    return bool(counts.DAYAHEAD.search(q) and (asks or u.get("period_from")) or asks and (counts.dayahead(q) or
        counts.threshold(q) or counts.VERSUS.search(q) or len(set(re.findall(r"\b20[12]\d\b", q))) > 1))


# "what does this proposal mean for us?" with no file named and nothing before it: which file is asked back
THIS = re.compile(r"\b(?:this|that|the) (?:proposal|proposition|draft|decision|file|consultation|change|rule)s?\b|"
                  r"\b(?:ce|cette|cet) (?:proposition|projet|dossier|décision|consultation|changement|règle)\b|"
                  r"\b(?:dit|dat|deze|het) (?:voorstel|ontwerp|dossier|besluit|beslissing|consultatie|wijziging)\b|"
                  r"\b(?:dies\w*|der|die|das) (?:Vorschlag|Entwurf|Verfahren|Entscheidung|Konsultation|Änderung)\b",
                  re.I)
FILLER = set("mean means meaning imply implies impact affect affects change changes do does us we our for to what how "
             "is it que qu est ce cela ça dat dit het is wat es ist das "
             "signifie signifient veut dire implique nous notre pour quoi quel quelle quels impact "
             "betekent betekenen ons onze wij voor wat welke impact gevolgen "
             "bedeutet bedeuten heißt uns unser unsere wir für was welche auswirkung auswirkungen".split())


def unnamed_file(conn, question: str, profile: str | None, as_of: str, n: int = 3) -> list[str]:
    """The newest files for the reader's product (all products if none is set) as topics Q3 finds by their number,
    when the question points at a file it does not name; else []."""
    rest = {w for w in words(THIS.sub(" ", question)) - GENERIC - FILLER if len(w) > 2}
    if not THIS.search(question) or NAMED.search(question) or rest:
        return []
    rows = conn.execute(
        "SELECT d.id, d.title, max(json_extract(f.payload, '$.date')) last FROM dossier d JOIN fact f ON "
        "f.dossier_id = d.id AND f.kind = 'step' AND f.visible_from <= ? AND json_extract(f.payload, '$.date') <= ? "
        "WHERE ? IS NULL OR EXISTS (SELECT 1 FROM json_each(d.products) WHERE value = ?) GROUP BY d.id "
        "ORDER BY last DESC, d.id DESC LIMIT ?", (as_of, as_of[:10], profile, profile, n)).fetchall()
    return [named(r["id"], english(r["title"]) or textwrap.shorten(BOILERPLATE.sub("", r["title"]).strip(" ,"), 90))
            for r in rows]


def named(did: str, title: str) -> str:
    """'B3313 Projet de décision …', 'ACER 13-2026 on the third amendment …': the number Q3 reads in a question."""
    authority, number = did.split("_", 1)
    return f"ACER {title}" if authority == "acer" and title.startswith(number) else \
        f"{'ACER ' * (authority == 'acer')}{number} {title}"


CRM = r"\bCRM\b|capacity remuneration|capacity mechanism|rémunération de (?:la )?capacité|capaciteitsvergoeding|" \
      r"capaciteitsmechanisme|kapazitätsmechanismus|\bY-[14]\b"
AWARDED = r"results?\b|résultats?\b|resultaten|resultaat|ergebnis|\bMW\b|batter|award|contracted|cleared|clearing|" \
          r"\bwon\b|winners?\b|retenu|sélectionn|gegund|geselecteerd|zuschlag|\bpri[cjx]|\bprijs|\bpreis"
# Data the record does not hold, asked live (jury pass, 10 Dec 2026: answered with other data, or with the next 36
# hours for "winter"): (words, label, the sources.yaml entries that would hold it; once one exists, it is answered)
GAPS = [(re.compile(r"capacit\w* (?:price|bid|cost|award)|prix de (?:la )?capacit|"
                    r"capacit[ée] (?:a?FRR|mFRR)|capaciteitsprij|capaciteitsveiling|capaciteitsbiedingen|"
                    r"kapazitätspreis|regelleistungspreis|leistungspreis", re.I), "gap_capacity", ("ods206", "ods207")),
        (re.compile(r"\b(?:winter|hiver|seasonal|saisonni\w*|seizoens?\w*|saison\w*)\b.{0,40}\b(?:outlook|adequacy|"
                    r"forecast|perspectives?|prévisions?|adéquation|vooruitzicht\w*|prognose\w*|toereikendheid|"
                    r"ausblick|versorgungssicherheit)|\b(?:outlook|adequacy|forecast|perspectives?|prévisions?|"
                    r"vooruitzicht\w*|prognose\w*|ausblick)\b.{0,40}\b(?:winter|hiver|seasonal|saisonni\w*|"
                    r"seizoen\w*|saison\w*)|\b(?:this|next|coming) winter\b|\bcet hiver\b|\bdeze winter\b|"
                    r"\bdiesen winter\b", re.I), "gap_season", ()),
        (re.compile(r"\bintra-?day|intrajournalier|infra-?journalier", re.I), "gap_intraday", ()),
        # the record holds CREG's decisions on the CRM auctions (B3312), not what the auctions awarded
        (re.compile(rf"(?=.*(?:{CRM}))(?=.*(?:auction|ench[èe]re|veiling|auktion))(?=.*(?:{AWARDED}))", re.I | re.S),
         "gap_crm_results", ()),
        (re.compile(r"\bgas ?pri[cj]|prix du gaz|\bgaspreis|\bTTF\b", re.I), "gap_gas", ()),
        (re.compile(r"\b(?:CO2|carbon|carbone|koolstof)[- ]?(?:price|prix|prijs|preis)|\bEU ETS\b|prix du carbone",
                    re.I), "gap_carbon", ())]


def gap(question: str) -> str | None:
    """The label of data the record does not collect that the question asks for, from the source registry."""
    from onrecord.collect import sources

    return next((key for rx, key, holds in GAPS if rx.search(question) and not set(holds) & set(sources())), None)


# F15: a second reading by code, from words that name one question type; the model's reading is the other
CUES = {
    "Q5": r"\bwho (?:supports?|opposes?|is (?:for|against))\b|\bqui (?:soutient|s'oppose|est (?:pour|contre))\b|"
          r"\bwie (?:steunt|is (?:voor|tegen))\b|\bwer (?:unterstützt|ist (?:dafür|dagegen))\b",
    "Q6": r"\b(?:likely|how (?:would|will)) .{0,40}\breact|\bréagir(?:ait|a)?\b|\breageren\b|\breagieren\b",
    "Q4": r"\b(?:i(?:'m| am)? meet(?:ing)?|meeting with|before (?:my|our|the) meeting|brief me on|"
          r"je (?:rencontre|vois)|rendez-vous avec|réunion avec|ik (?:ontmoet|zie)|afspraak met|vergadering met|"
          r"ich treffe|treffen mit|termin mit)\b",
    "Q3": r"\bwhere (?:does|do|is|are) .{0,60}\bstand\b|\bwhere are we on\b|\bstatus of\b|\boù en (?:est|sont)\b|"
          r"\bstand van zaken\b|\bwie ist der stand\b",
}


def cue(question: str) -> str | None:
    """The question type its own words name, if they name exactly one."""
    hits = cues(question)
    return next(iter(hits)) if len(hits) == 1 else None


def cues(question: str) -> dict[str, str]:
    """{question type: the words that name it} for each type the question's words name."""
    return {k: m.group() for k, p in CUES.items() if (m := re.search(p, question, re.I))}


def words(topic: str | None) -> set[str]:
    return set(re.findall(r"[^\W\d]+", (topic or "").lower())) - STOP


def unfollowed(topic: str | None) -> bool:
    """A subject no profile follows, named by more than generic words (a year is a period); or more than a profile's
    own words ("offshore wind": the client profile follows "offshore", not wind; its feed answered with a PV plant)."""
    covered = {w[:5] for k in tag(topic or "") for x in profiles()[k]["topics"] for w in words(x)}
    return any(w[:5] not in covered for w in words(topic) - GENERIC if len(w) > 2)


def plant(conn, question: str, as_of: str) -> str | None:
    """A unit of Elia's register named in the question by a capitalised word ("the battery in Harelbeke")."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'elia_ods179'").fetchone():
        return None
    for w in re.findall(r"(?<!^)\b[A-Z][^\W\d]{3,}", question):
        if row := conn.execute("SELECT technicalunit FROM elia_ods179 WHERE technicalunit LIKE ? AND visible_from <= ? "
                               "LIMIT 1", (f"%{w}%", as_of)).fetchone():
            return row[0]
    return None
