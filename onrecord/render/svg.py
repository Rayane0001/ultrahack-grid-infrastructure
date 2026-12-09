"""Time charts of the dashboard (S9), drawn by code as inline SVG: no script, no image to fetch, readable at
360 px. A series is told apart by its dash as well as its colour; a missing value breaks the line, never joins it."""
from datetime import datetime, timedelta
from html import escape

from onrecord.render import BRUSSELS, local, num

W, LEFT, RIGHT, TOP, BOTTOM = 640, 56, 8, 12, 26
INK, MUTED, GRID, RED, BLUE, SUN, GREEN = "#16140f", "#554f40", "#ebe5d2", "#b0101c", "#0a55a3", "#b07a00", "#2d6a2d"
DASH = {"solid": "", "dash": "6 4", "dot": "2 3"}


def _step(span: float, n: int = 4) -> float:
    """A round step (1, 2 or 5 times a power of ten) giving about n ticks over the span."""
    raw = span / n
    mag = 10 ** len(str(int(raw))) / 10 if raw >= 1 else 1
    return next(m * mag for m in (1, 2, 5, 10) if m * mag >= raw)


def _hours(lo: datetime, hi: datetime) -> list[tuple[datetime, str]]:
    """Ticks on Belgian clock hours; midnight shows the day instead of 00:00."""
    span = (hi - lo).total_seconds() / 3600
    if span > 24 * 10:
        days = max(1, round(span / 24 / 6))
        t, out = lo.astimezone(BRUSSELS).replace(hour=0, minute=0, second=0, microsecond=0), []
        while t <= hi:
            if t >= lo:
                out.append((t, t.strftime("%d %b")))
            t += timedelta(days=days)
        return out
    every = 3 if span <= 14 else 6 if span <= 40 else 12 if span <= 80 else 24
    t, out = lo.astimezone(BRUSSELS).replace(minute=0, second=0, microsecond=0), []
    while t <= hi:
        if t >= lo and t.hour % every == 0:
            out.append((t, t.strftime("%d %b") if t.hour == 0 else t.strftime("%H:%M")))
        t += timedelta(hours=1)
    return out


def chart(series: list[dict], unit: str, height: int = 200, now: str | None = None, label: str = "") -> str:
    """series: [{"name", "color", "dash": solid|dash|dot, "step": bool, "bars": bool, "points": [(ISO UTC, y)]}].
    Returns "" when no series holds a value: the page then says so in words."""
    pts = [(local(t), y) for s in series for t, y in s["points"] if y is not None]
    if not pts:
        return ""
    t0, t1 = min(p[0] for p in pts), max(p[0] for p in pts)
    lo, hi = min(0, *(p[1] for p in pts)), max(0, *(p[1] for p in pts))
    step = _step((hi - lo) or 1)
    lo, hi = step * (lo // step), step * -(-hi // step)
    secs = (t1 - t0).total_seconds() or 1
    x = lambda t: LEFT + (W - LEFT - RIGHT) * (t - t0).total_seconds() / secs  # noqa: E731
    y = lambda v: TOP + (height - TOP - BOTTOM) * (hi - v) / ((hi - lo) or 1)  # noqa: E731
    out = [f'<svg class="plot" viewBox="0 0 {W} {height}" role="img" aria-label="{escape(label)}">']
    v = lo
    while v <= hi + step / 2:
        out.append(f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="'
                   f'{INK if v == 0 else GRID}" stroke-width="1"/><text x="{LEFT - 6}" y="{y(v) + 4:.1f}" '
                   f'text-anchor="end">{num(v, "en")}</text>')
        v += step
    out.append(f'<text x="{LEFT + 5}" y="{TOP + 11}">{escape(unit)}</text>')
    for t, text in _hours(t0, t1):
        out.append(f'<text x="{x(t):.1f}" y="{height - 6}" text-anchor="middle">{text}</text>')
    for s in series:
        own = [(local(t), v) for t, v in s["points"]]
        if s.get("bars"):
            w = max(1.0, (W - LEFT - RIGHT) / max(len(own), 1) * 0.8)
            out += [f'<rect x="{x(t) - w / 2:.1f}" y="{min(y(v), y(0)):.1f}" width="{w:.1f}" height="'
                    f'{abs(y(v) - y(0)):.1f}" fill="{RED if v < 0 else BLUE}"/>' for t, v in own if v is not None]
            continue
        runs, run = [], []
        for t, v in own:  # a gap in the data is a gap in the line
            if v is None:
                runs, run = runs + [run], []
            else:
                run.append((t, v))
        for part in [r for r in [*runs, run] if r]:
            d, prev = f"M{x(part[0][0]):.1f} {y(part[0][1]):.1f}", None
            for t, v in part[1:]:
                d += (f" H{x(t):.1f} V{y(v):.1f}" if s.get("step") else f" L{x(t):.1f} {y(v):.1f}")
                prev = v
            if len(part) == 1 and prev is None:
                d += f" h{max(2.0, (W - LEFT - RIGHT) / 96):.1f}"
            out.append(f'<path d="{d}" fill="none" stroke="{s["color"]}" stroke-width="2" stroke-dasharray="'
                       f'{DASH[s.get("dash", "solid")]}" vector-effect="non-scaling-stroke"/>')
    if now and t0 <= local(now) <= t1:
        at = x(local(now))
        out.append(f'<line x1="{at:.1f}" x2="{at:.1f}" y1="{TOP}" y2="{height - BOTTOM}" stroke="{INK}" '
                   f'stroke-dasharray="3 3"/><text x="{at + 4:.1f}" y="{TOP + 10}">now</text>')
    return "".join(out) + "</svg>"
