"""Charts (F8): one Vega-Lite description, interactive in the page, an image for email and Teams, CSV on demand."""
import csv
import io

import vl_convert

from onrecord.render import local, word


def event_chart(rows: list[dict], lang: str, title: str) -> dict:
    """rows: [{"time": ISO UTC, "price": EUR/MWh, "imbalance": MW}] from the stored series, values unchanged."""
    values = [{**r, "time": local(r["time"]).strftime("%Y-%m-%dT%H:%M")} for r in rows]
    x = {"field": "time", "type": "temporal", "title": word(lang, "belgian_time"),
         "axis": {"format": "%H:%M", "labelAngle": 0}}

    def panel(field, unit, mark):
        return {"mark": mark, "height": 140, "encoding": {
            "x": x, "y": {"field": field, "type": "quantitative", "title": unit},
            "tooltip": [{"field": "time", "type": "temporal", "format": "%d %b %H:%M"},
                        {"field": field, "type": "quantitative", "format": ",.2f"}]}}

    return {"$schema": "https://vega.github.io/schema/vega-lite/v5.json", "title": title, "width": "container",
            "data": {"values": values},
            "vconcat": [panel("price", "EUR/MWh", {"type": "line", "point": True}),
                        panel("imbalance", "MW", {"type": "area", "opacity": 0.6})]}


def png(spec: dict) -> bytes:
    fixed = {**spec, "width": 600}  # "container" has no meaning off-page
    return vl_convert.vegalite_to_png(fixed, scale=2)


def to_csv(spec: dict) -> str:
    rows = spec["data"]["values"]
    out = io.StringIO()
    w = csv.DictWriter(out, list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    return out.getvalue()
