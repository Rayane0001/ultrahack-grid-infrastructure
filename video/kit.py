"""Shared look, voice timing and building blocks for the explainer scenes."""
import hashlib, json, re, textwrap
from contextlib import contextmanager
from pathlib import Path

import manimpango
import soundfile as sf
from manim import *

ROOT = Path(__file__).parent
VOICE, SPEED, GAP = "af_heart", 0.9, 0.45

BG, PANEL, LINE = "#0E1420", "#18212F", "#2A3547"
FG, MUTED = "#E8ECF2", "#8A96A8"
AMBER, BLUE, GREEN, RED, PURPLE = "#F5B83D", "#4EA8DE", "#5CC98A", "#EF6461", "#A78BFA"


def _font(*names):
    """First installed family: Pango silently swaps a missing font for a wider one, which breaks layouts."""
    have = set(manimpango.list_fonts())
    return next(n for n in names if n in have)


SANS = _font("Adwaita Sans", "Inter", "Segoe UI")
MONO = _font("JetBrainsMono Nerd Font", "JetBrains Mono", "Consolas")
AREA = DOWN * 0.45  # centre of the space below a heading

# How the voice must say what the screen spells; subtitles keep the written form.
SAY = {r"\bTihange\b": "Tee-ahnzh", r"\bCREG\b": "Kreg", r"\baFRR\b": "a-F-R-R", r"\bmFRR\b": "m-F-R-R",
       r"\bFCR\b": "F-C-R", r"\bTSOs?\b": "T-S-O", r"\bDSOs\b": "D-S-Os", r"\bDSO\b": "D-S-O",
       r"\bBRPs\b": "B-R-Ps", r"\bBSPs\b": "B-S-Ps", r"\bVREG\b": "V-Regg", r"\bCWaPE\b": "C-W-A-P-E",
       r"\bORES\b": "Oress", r"\bResa\b": "Rayza", r"\bSibelga\b": "See-belga",
       r"\bBRUGEL\b": "Brugel", r"\bABOUSCO\b": "Abousco", r"\bVRT\b": "V-R-T", r"\bVM\b": "V-M",
       r"\bEIC\b": "E-I-C", r"\bCC BY\b": "C-C BY", r"\bQ([1-6])\b": r"Q-\1", r"\bHarelbeke\b": "Harrel-bayka",
       r"\bFebeliec\b": "Feb-uh-leek", r"\buv\b": "u-v", r"\bEUR/MWh\b": "euros per megawatt-hour",
       r"\bMW\b": "megawatts", r"\bproof/": "proof ", r"%": " percent"}
_kokoro = None


def speak(text):
    """Synthesise `text` once (cached by content) and return (wav path, seconds)."""
    global _kokoro
    spoken = text
    for pat, rep in SAY.items():
        spoken = re.sub(pat, rep, spoken)
    key = hashlib.sha1(f"{VOICE}|{SPEED}|{spoken}".encode()).hexdigest()[:16]
    path = ROOT / "media" / "voice" / f"{key}.wav"
    if not path.exists():
        if _kokoro is None:
            from kokoro_onnx import Kokoro
            _kokoro = Kokoro(str(ROOT / "models/kokoro-v1.0.onnx"), str(ROOT / "models/voices-v1.0.bin"))
        samples, rate = _kokoro.create(spoken, voice=VOICE, speed=SPEED, lang="en-us")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.stem + ".part.wav")
        sf.write(tmp, samples, rate)
        tmp.replace(path)
    return path, sf.info(str(path)).duration


class Narrated(Scene):
    """A scene whose timing follows the voice: each `voice` block lasts at least as long as its sentence."""

    def setup(self):
        self.camera.background_color = BG
        self.cues = []

    @contextmanager
    def voice(self, text):
        path, dur = speak(text)
        t0 = self.renderer.time
        # Not self.add_sound: Manim drops a sound that follows an animation loaded from its cache.
        self._get_manager().file_writer.add_sound(str(path), t0)
        self.cues.append([t0, t0 + dur, text])
        yield dur
        rest = t0 + dur + GAP - self.renderer.time
        if rest > 0.02:
            self.wait(rest)
        self.check_frame(text)

    def check_frame(self, text):
        w, h = config.frame_width / 2 + 0.05, config.frame_height / 2 + 0.05
        for m in self.mobjects:
            if not isinstance(m, ValueTracker) and any(x.has_points() for x in m.get_family()):
                (l, b, _), (r, t, _) = m.get_corner(DL), m.get_corner(UR)
                if l < -w or r > w or b < -h or t > h:
                    raise ValueError(f"{type(self).__name__}: off screen ({l:.1f},{b:.1f})-({r:.1f},{t:.1f}) "
                                     f"after: {text[:60]}")

    def say(self, text, *anims, run_time=1.2, **kw):
        with self.voice(text) as dur:
            if anims:
                self.play(*anims, run_time=min(run_time, dur), **kw)

    def wipe(self, run_time=0.6):
        if self.mobjects:
            self.play(*[FadeOut(m) for m in self.mobjects], run_time=run_time)

    def tear_down(self):
        out = ROOT / "media" / "cues"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{type(self).__name__}.json").write_text(json.dumps(self.cues))


def T(s, size=30, color=FG, bold=False, font=SANS, width=None):
    if width:
        s = "\n".join(textwrap.fill(p, width) for p in s.split("\n"))
    return Text(s, font=font, font_size=size, color=color, weight=BOLD if bold else NORMAL)


def M(s, size=22, color=MUTED):
    return T(s, size, color, font=MONO)


def heading(s, color=AMBER):
    t = T(s, 40, FG, bold=True).to_corner(UL, buff=0.6)
    bar = Rectangle(width=0.12, height=t.height, fill_color=color, fill_opacity=1, stroke_width=0)
    span = Line([-7, t.get_y(), 0], [7, t.get_y(), 0], stroke_opacity=0)  # centres next_to(heading, DOWN) on screen
    return VGroup(bar.next_to(t, LEFT, buff=0.2), t, span)


def panel(content, color=LINE, pad=0.3, w=None, h=None, fill=PANEL):
    box = RoundedRectangle(corner_radius=0.15, width=w or content.width + 2 * pad,
                           height=h or content.height + 2 * pad, fill_color=fill, fill_opacity=1,
                           stroke_color=color, stroke_width=2)
    return VGroup(box, content.move_to(box))


def card(title, body=None, color=AMBER, w=3.6, h=None, size=28):
    parts = [T(title, size, color, bold=True)]
    if parts[0].width > w - 0.6:
        parts[0].scale_to_fit_width(w - 0.6)
    if body:
        parts.append(T(body, int(size * 0.8), FG, width=max(12, int((w - 0.6) * 140 / (size * 0.8)))))
    content = VGroup(*parts).arrange(DOWN, aligned_edge=LEFT, buff=0.15)
    g = panel(content, color, w=w, h=max(h or 0, content.height + 0.5))
    content.align_to(g[0], LEFT).shift(RIGHT * 0.3)
    return g


def bullets(items, size=30, color=AMBER, width=56, buff=0.32):
    rows = [VGroup(Dot(radius=0.07, color=color), T(s, size, width=width)).arrange(RIGHT, buff=0.25, aligned_edge=UP)
            for s in items]
    for r in rows:
        r[0].shift(DOWN * 0.12)
    return VGroup(*rows).arrange(DOWN, aligned_edge=LEFT, buff=buff)


def chip(s, color=AMBER, size=22):
    t = T(s, size, color, bold=True)
    return VGroup(RoundedRectangle(corner_radius=0.2, width=t.width + 0.4, height=t.height + 0.3,
                                   fill_color=PANEL, fill_opacity=1, stroke_color=color, stroke_width=2), t)


def bars(rows, vmax, length=7.0, h=0.55, fmt="{:g}%", size=26, gap=0.35):
    """Horizontal bars, labels right-aligned on a common axis: rows = [(label, value, color)]."""
    out = []
    for i, (label, value, color) in enumerate(rows):
        bar = Rectangle(width=max(0.02, value / vmax * length), height=h, fill_color=color,
                        fill_opacity=1, stroke_width=0).move_to(DOWN * i * (h + gap), aligned_edge=LEFT)
        lab = T(label, size, FG, width=30).next_to(bar, LEFT, buff=0.3)
        val = T(fmt.format(value), size, color, bold=True).next_to(bar, RIGHT, buff=0.2)
        out.append(VGroup(lab, bar, val))
    return VGroup(*out)


def grow(rows, lag=0.35):
    return LaggedStart(*[AnimationGroup(FadeIn(r[0]), GrowFromEdge(r[1], LEFT), FadeIn(r[2], shift=LEFT * 0.2))
                         for r in rows], lag_ratio=lag)


def dots(n, k, cols, on=GREEN, off=RED, r=0.09, buff=0.12):
    return VGroup(*[Dot(radius=r, color=on if i < k else off) for i in range(n)]).arrange_in_grid(
        cols=cols, buff=buff)


def flow(labels, colors=None, w=2.2, h=1.0, buff=0.45, size=24):
    boxes = VGroup(*[panel(T(s, size, bold=True, width=14), (colors or [AMBER] * len(labels))[i], w=w, h=h)
                     for i, s in enumerate(labels)]).arrange(RIGHT, buff=buff)
    arrows = VGroup(*[Arrow(a.get_right(), b.get_left(), buff=0.06, color=MUTED, stroke_width=3,
                            max_tip_length_to_length_ratio=0.35) for a, b in zip(boxes, boxes[1:])])
    return boxes, arrows


def kind_line(kind, text, source, color, width=58, size=24):
    """One answer line as shown to a user: kind label, text, then source and date."""
    tag = chip(kind, color, 18)
    body = VGroup(T(text, size, width=width), M(source, 17)).arrange(DOWN, aligned_edge=LEFT, buff=0.12)
    return VGroup(tag, body).arrange(RIGHT, buff=0.3, aligned_edge=UP)


def count_up(end, fmt, size=96, color=AMBER, start=0):
    """A number that counts up when its tracker is animated: returns (mobject, tracker)."""
    tr = ValueTracker(start)
    num = T(fmt.format(end), size, color, bold=True)  # final width, so what is placed next to it never overlaps
    num.add_updater(lambda m: m.become(T(fmt.format(tr.get_value()), size, color, bold=True).move_to(m)))
    return num, tr


def chapter(scene, n, title, sub):
    num = T(f"{n:02d}", 120, AMBER, bold=True)
    t = T(title, 54, FG, bold=True)
    s = T(sub, 28, MUTED)
    g = VGroup(num, VGroup(t, s).arrange(DOWN, aligned_edge=LEFT, buff=0.25)).arrange(RIGHT, buff=0.6)
    g.scale_to_fit_width(min(g.width, 12.6)).move_to(ORIGIN)
    line = Line(LEFT * 6, RIGHT * 6, color=LINE).next_to(g, DOWN, buff=0.6)
    scene.say(f"Part {['one', 'two', 'three', 'four'][n - 1]}. {title}.",
              FadeIn(num, shift=RIGHT * 0.5), Write(t), FadeIn(s), Create(line), run_time=1.5)
    scene.wipe()
