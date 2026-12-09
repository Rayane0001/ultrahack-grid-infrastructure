"""Charts (F8): one Vega-Lite description per answer, drawn as an image for the page, email and Teams; CSV on demand.
Sized for a phone: 360 px wide at twice the density, text at 12 px or more, the product's own ink and paper."""
import csv
import io
import textwrap

import vl_convert

from onrecord.render import local, mw, num, word

INK, MUTED, GRID, PAPER, SHORT, LONG, GREY = "#16140f", "#554f40", "#ebe5d2", "#fffdf6", "#b0101c", "#0a55a3", "#8f8775"
SOLAR = "#b07a00"
WIDTH = 340
STYLE = {"background": PAPER, "padding": 12, "view": {"stroke": None},
         "font": "Liberation Sans, Arial, Helvetica, sans-serif",
         "title": {"anchor": "start", "fontSize": 15, "fontWeight": "bold", "color": INK, "subtitleColor": MUTED,
                   "subtitleFontSize": 12, "offset": 10},
         "axis": {"labelColor": MUTED, "titleColor": MUTED, "labelFontSize": 12, "titleFontSize": 12,
                  "titleFontWeight": "normal", "domainColor": GRID, "tickColor": GRID, "gridColor": GRID},
         "legend": {"labelColor": MUTED, "labelFontSize": 12, "orient": "top", "title": None},
         "concat": {"spacing": 22}}


LOCALE = {"en": "en-GB", "fr": "fr-FR", "nl": "nl-NL", "de": "de-DE"}  # month names and separators on the axes


def styled(spec: dict, lang: str) -> dict:
    return {"$schema": "https://vega.github.io/schema/vega-lite/v5.json", "config": STYLE,
            "usermeta": {"lang": lang}, **spec}


def event_chart(rows: list[dict], lang: str, title: str, units: tuple = (), drivers: dict | None = None) -> dict:
    """rows: [{"time": ISO UTC, "price": EUR/MWh, "imbalance": MW}] from the stored series, values unchanged.
    units: [{"unit", "start", "lost_mw"}] drawn as the moment they tripped; drivers: {"title", "values": {name: MW}}
    is the event's own breakdown, the same numbers as its text."""
    values = [{**r, "time": local(r["time"]).strftime("%Y-%m-%dT%H:%M")} for r in rows]
    axis = {"format": "%H:%M", "labelAngle": 0, "tickCount": 5, "grid": False}
    x = {"field": "time", "type": "temporal", "title": None, "axis": axis}
    trips = [{"time": local(u["start"]).strftime("%Y-%m-%dT%H:%M"),
              "label": f"{u['unit']} {mw(-u['lost_mw'], lang)}"} for u in units]
    tx = {"field": "time", "type": "temporal"}
    def rule(top, bottom):
        return [{"data": {"values": trips}, "mark": {"type": "rule", "color": INK, "strokeDash": [4, 3]},
                 "encoding": {"x": tx, "y": {"value": top}, "y2": {"value": bottom}}}] if trips else []
    peak = max(values, key=lambda r: abs(r["price"] or 0)) if values else None
    price = {"width": WIDTH, "height": 140, "layer": [
        {"mark": {"type": "line", "color": INK, "strokeWidth": 2, "interpolate": "step-after"},
         "encoding": {"x": x, "y": {"field": "price", "type": "quantitative", "title": "EUR/MWh",
                                    "axis": {"format": ",.0f", "tickCount": 4}}}},
        *rule(18, 140),  # starts below the peak's label
        *([{"data": {"values": trips}, "mark": {"type": "text", "align": "left", "dx": 5, "baseline": "bottom",
                                                 "fontSize": 12, "fontWeight": "bold", "color": INK},
            "encoding": {"x": tx, "y": {"value": 138}, "text": {"field": "label"}}}] if trips else []),
        *([{"data": {"values": [{**peak, "label": f"{num(peak['price'], lang, 2)} EUR/MWh {peak['time'][11:]}"}]},
            "layer": [{"mark": {"type": "point", "filled": True, "size": 70, "color": SHORT, "opacity": 1}},
                      {"mark": {"type": "text", "align": "right", "dx": -8, "fontSize": 12, "fontWeight": "bold",
                                "color": INK}, "encoding": {"text": {"field": "label"}}}],
            "encoding": {"x": tx, "y": {"field": "price", "type": "quantitative"}}}] if peak else [])]}
    edge = [{"mark": {"type": "text", "align": "left", "fontSize": 12, "color": MUTED, "baseline": b},
             "encoding": {"x": {"value": 4}, "y": {"value": y}, "text": {"value": f"{arrow} {word(lang, k)}"}}}
            for k, arrow, y, b in (("surplus", "▲", 0, "top"), ("shortfall", "▼", 100, "bottom"))]
    imbalance = {"width": WIDTH, "height": 100, "layer": [
        {"mark": {"type": "bar", "size": 4},
         "encoding": {"x": {**x, "title": word(lang, "belgian_time")},
                      "y": {"field": "imbalance", "type": "quantitative", "title": "MW",
                            "axis": {"format": ",.0f", "tickCount": 4}},
                      "color": {"condition": {"test": "datum.imbalance < 0", "value": SHORT}, "value": LONG}}},
        *rule(0, 100), *edge]}
    panels = [price, imbalance]
    if drivers:
        bars = [{"driver": k, "mw": round(v)} for k, v in drivers["values"].items()]
        lo, hi = min(0, *(b["mw"] for b in bars)), max(0, *(b["mw"] for b in bars))
        pad = (hi - lo) * 0.22  # room for the value written past the end of each bar
        y = {"field": "driver", "type": "nominal", "sort": None, "title": None,
             "axis": {"labelLimit": 130, "ticks": False, "domain": False}}
        bx = {"field": "mw", "type": "quantitative", "title": None, "scale": {"domain": [lo - pad, hi + pad],
                                                                            "nice": False},
              "axis": {"format": ",.0f", "tickCount": 4}}

        def label(test, align, dx):
            return {"transform": [{"filter": test}], "mark": {"type": "text", "align": align, "dx": dx,
                                                               "fontSize": 12, "color": INK},
                    "encoding": {"text": {"field": "mw", "format": "+,.0f"}}}

        panels.append({"width": WIDTH, "height": 22 * len(bars), "title": {"text": drivers["title"], "fontSize": 13},
                       "data": {"values": bars}, "encoding": {"y": y, "x": bx},
                       "layer": [{"mark": {"type": "bar", "height": {"band": 0.7}, "cornerRadiusEnd": 3},
                                  "encoding": {"color": {"condition": {"test": "datum.mw < 0", "value": SHORT},
                                                         "value": LONG}}},
                                 {"mark": {"type": "rule", "color": MUTED}, "encoding": {"x": {"datum": 0},
                                                                                      "y": {}}},
                                 label("datum.mw < 0", "right", -4), label("datum.mw >= 0", "left", 4)]})
    return styled({"title": title, "data": {"values": values}, "vconcat": panels}, lang)


def outlook_chart(series: list[dict], prices: list[dict], scored: tuple | None, lang: str, title: dict) -> dict:
    """Q7: series [{"time", "series", "mw"}] are Elia's most recent forecasts, prices [{"time", "price"}] the last
    hours of imbalance price, scored the (start, end) our spike model scored; stored values, unchanged."""
    def at(rows):
        return [{**r, **{k: local(r[k]).strftime("%Y-%m-%dT%H:%M") for k in ("time", "end") if k in r}} for r in rows]
    axis = {"format": "%H:%M", "labelAngle": 0, "tickCount": 5, "grid": False}
    x = {"field": "time", "type": "temporal", "title": None, "axis": axis}
    marked = [{"mark": {"type": "rect", "color": SHORT, "opacity": 0.12},
               "data": {"values": at([{"time": scored[0], "end": scored[1]}])},
               "encoding": {"x": {"field": "time", "type": "temporal"}, "x2": {"field": "end"}}}] if scored else []
    panels = []
    if prices:
        panels.append({"width": WIDTH, "height": 110, "layer": [*marked, {
            "data": {"values": at(prices)}, "mark": {"type": "line", "color": INK, "strokeWidth": 2,
                                                     "interpolate": "step-after"},
            "encoding": {"x": x, "y": {"field": "price", "type": "quantitative", "title": "EUR/MWh",
                                       "axis": {"format": ",.0f", "tickCount": 4}}}}]})
    if series:
        names = list(dict.fromkeys(r["series"] for r in series))
        panels.append({"width": WIDTH, "height": 140, "layer": [*marked, {
            "data": {"values": at(series)}, "mark": {"type": "line", "strokeWidth": 2, "strokeDash": [5, 3]},
            "encoding": {"x": {**x, "title": word(lang, "belgian_time")},
                         "y": {"field": "mw", "type": "quantitative", "title": "MW",
                               "axis": {"format": ",.0f", "tickCount": 4}},
                         "color": {"field": "series", "type": "nominal", "sort": names,
                                   "scale": {"domain": names, "range": [INK, LONG, SOLAR]}}}}]})
    return styled({"title": title, "vconcat": panels, "resolve": {"scale": {"x": "shared"}}}, lang)


def timeline_chart(steps: list[dict], lang: str, title: str, subtitle: list[str]) -> dict:
    """A file's dated steps, one row each in order: [{"step": label, "date": "YYYY-MM-DD", "next": bool}]."""
    rows = [{**r, "step": "\n".join(textwrap.wrap(r["step"], 22))} for r in steps]  # two short lines on a phone
    return styled({"title": {"text": title, "subtitle": subtitle}, "width": WIDTH - 150, "height": 34 * len(rows),
                   "data": {"values": rows},
                   "encoding": {"y": {"field": "step", "type": "nominal", "sort": None, "title": None,
                                      "axis": {"labelExpr": "split(datum.label, '\\n')", "ticks": False,
                                               "domain": False, "grid": True, "labelLimit": 160}},
                                "x": {"field": "date", "type": "temporal", "title": None, "scale": {"padding": 14},
                                      "axis": {"format": "%b %Y", "tickCount": 3, "labelAngle": 0}}},
                   "layer": [{"mark": {"type": "point", "size": 110, "strokeWidth": 2.5, "opacity": 1},
                              "encoding": {"color": {"value": INK}, "fill": {"condition": {
                                  "test": "datum.next", "value": PAPER}, "value": INK}}},
                             {"mark": {"type": "text", "align": "left", "dx": 9, "fontSize": 12, "color": INK},
                              "encoding": {"text": {"field": "date", "type": "temporal", "format": "%-d %b"}}}]},
                  lang)


def png(spec: dict) -> bytes:
    locale = LOCALE[spec.get("usermeta", {}).get("lang", "en")]
    return vl_convert.vegalite_to_png(spec, scale=2, format_locale=locale, time_format_locale=locale)


def to_csv(spec: dict) -> str:
    rows = spec["data"]["values"]
    out = io.StringIO()
    w = csv.DictWriter(out, list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    return out.getvalue()
