"""A thin layer over python-pptx for the pitch deck.

Every element goes to the slide as a native, editable object and is drawn on a preview image with the real
font files, so text overflow shows without PowerPoint on the machine. Sizes in inches, fonts in points.
"""
import re
import zipfile
from pathlib import Path

from lxml import etree
from PIL import Image, ImageChops, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

W, H, PX = 13.333, 7.5, 144
HEAD, BODY = "Segoe UI Semibold", "Segoe UI"
FILES = {"body": "segoeui.ttf", "bold": "segoeuib.ttf", "head": "seguisb.ttf"}
ALIGN = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}
ANCHOR = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}
NS = ('xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
      'xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main"')
MORPH = (f'<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" {NS}>'
         '<mc:Choice xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main" Requires="p159">'
         '<p:transition spd="slow" p14:dur="{ms}"><p159:morph option="byObject"/></p:transition></mc:Choice>'
         '<mc:Fallback><p:transition spd="med"><p:fade/></p:transition></mc:Fallback></mc:AlternateContent>')
TIMED = (f'<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" {NS}>'
         '<mc:Choice Requires="p14"><p:transition spd="med" p14:dur="{ms}">{kind}</p:transition></mc:Choice>'
         '<mc:Fallback><p:transition spd="med">{kind}</p:transition></mc:Fallback></mc:AlternateContent>')
PLAIN = {"fade": "<p:fade/>", "push": '<p:push dir="l"/>'}


def rgb(hex6):
    return tuple(int(hex6[i:i + 2], 16) for i in (0, 2, 4))


def font(kind, pt):
    return ImageFont.truetype(f"C:/Windows/Fonts/{FILES[kind]}", round(pt * PX / 72))


class Deck:
    def __init__(self, assets):
        self.prs, self.assets = Presentation(), Path(assets)
        self.prs.slide_width, self.prs.slide_height = Inches(W), Inches(H)
        self.previews, self.warnings = [], []

    def slide(self, bg, transition=None, ms=900, notes="", hidden=False):
        self.s = self.prs.slides.add_slide(self.prs.slide_layouts[6])
        if hidden:  # stays in the file and in the editor, skipped by the slide show
            self.s._element.set("show", "0")
        self.im = Image.new("RGBA", (round(W * PX), round(H * PX)), rgb(bg) + (255,))
        self.previews.append(self.im)
        fill = self.s.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string(bg)
        if transition:
            xml = (MORPH if transition == "morph" else TIMED).format(ms=ms, kind=PLAIN.get(transition))
            self.s._element.find(qn("p:clrMapOvr")).addnext(etree.fromstring(xml))
        if notes:
            self.s.notes_slide.notes_text_frame.text = notes

    def _paste(self, layer, x, y):
        full = Image.new("RGBA", self.im.size, (0, 0, 0, 0))
        full.paste(layer, (round(x * PX), round(y * PX)))
        self.im.alpha_composite(full)

    def pic(self, file, x, y, w, h=None, src=None, name=None, alpha=1, radius=0, border=None):
        """src = (left, top, width, height) in image pixels; a missing height follows the box."""
        path = self.assets / file
        im = Image.open(path).convert("RGBA")
        sx, sy, sw, sh = src or (0, 0, im.width, None)
        h = h or w * (sh or im.height) / sw
        sh = sh or sw * h / w
        assert sx + sw <= im.width and sy + sh <= im.height + 1, f"{file}: crop outside the image"
        p = self.s.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w), Inches(h))
        p.crop_left, p.crop_top = sx / im.width, sy / im.height
        p.crop_right, p.crop_bottom = 1 - (sx + sw) / im.width, 1 - (sy + sh) / im.height
        p.name = name or p.name
        if alpha < 1:
            etree.SubElement(p._element.find(".//" + qn("a:blip")), qn("a:alphaModFix"), amt=str(int(alpha * 1e5)))
        if radius:
            geom = p._element.spPr.find(qn("a:prstGeom"))
            geom.set("prst", "roundRect")
            av = geom.find(qn("a:avLst"))
            av = etree.SubElement(geom, qn("a:avLst")) if av is None else av
            etree.SubElement(av, qn("a:gd"), name="adj", fmt=f"val {int(radius / min(w, h) * 1e5)}")
        if border:
            p.line.color.rgb, p.line.width = RGBColor.from_string(border), Pt(1)
        size = (round(w * PX), round(h * PX))
        layer = im.crop((sx, sy, sx + sw, round(sy + sh))).resize(size, Image.LANCZOS)
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius * PX, fill=round(alpha * 255))
        layer.putalpha(ImageChops.multiply(layer.getchannel("A"), mask))
        self._paste(layer, x, y)
        return p

    def box(self, x, y, w, h, fill=None, line=None, lw=1, radius=0, name=None, alpha=1, glow=None, oval=False,
            text=None, **style):
        kind = MSO_SHAPE.OVAL if oval else MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
        sh = self.s.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
        sh.name = name or sh.name
        if radius and not oval:
            sh.adjustments[0] = radius / min(w, h)
        if fill:
            sh.fill.solid()
            sh.fill.fore_color.rgb = RGBColor.from_string(fill)
            if alpha < 1:
                etree.SubElement(sh._element.spPr.find(qn("a:solidFill"))[0], qn("a:alpha"), val=str(int(alpha * 1e5)))
        else:
            sh.fill.background()
        if line:
            sh.line.color.rgb, sh.line.width = RGBColor.from_string(line), Pt(lw)
        else:
            sh.line.fill.background()
        sh.shadow.inherit = False
        if glow:
            g = etree.SubElement(sh._element.spPr.find(qn("a:effectLst")), qn("a:glow"), rad=str(Inches(.14)))
            etree.SubElement(etree.SubElement(g, qn("a:srgbClr"), val=glow), qn("a:alpha"), val="45000")
        layer = Image.new("RGBA", (round(w * PX) + 1, round(h * PX) + 1), (0, 0, 0, 0))
        d, box = ImageDraw.Draw(layer), [0, 0, round(w * PX), round(h * PX)]
        ink = dict(fill=rgb(fill) + (round(alpha * 255),) if fill else None, outline=rgb(line) if line else None,
                   width=round(lw * 2) if line else 0)
        d.ellipse(box, **ink) if oval else d.rounded_rectangle(box, radius * PX, **ink)
        self._paste(layer, x, y)
        if text is not None:
            self._text(sh.text_frame, x, y, w, h, text, **{"align": "c", "anchor": "m", **style})
        return sh

    def txt(self, x, y, w, h, content, name=None, **style):
        tb = self.s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tb.name = name or tb.name
        self._text(tb.text_frame, x, y, w, h, content, **style)
        return tb

    def _text(self, tf, x, y, w, h, content, size=16, color="F4F7FB", font_="body", align="l", anchor="t",
              spacing=1.0, after=0, track=0):
        """content: a string, or a list of paragraphs; a paragraph is a string or a list of (text, overrides)
        runs, the overrides being size, color and font_."""
        tf.word_wrap, tf.vertical_anchor = True, ANCHOR[anchor]
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        paras = [content] if isinstance(content, str) else content
        lines = []
        for i, para in enumerate(paras):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment, p.line_spacing, p.space_after = ALIGN[align], spacing, Pt(after)
            words = []
            for run in ([para] if isinstance(para, str) else para):
                text, over = (run, {}) if isinstance(run, str) else run
                st = {"size": size, "color": color, "font_": font_, **over}
                r = p.add_run()
                r.text, r.font.size, r.font.bold = text, Pt(st["size"]), st["font_"] == "bold"
                r.font.color.rgb = RGBColor.from_string(st["color"])
                if st["font_"] == "head":
                    r.font.name = "+mj-lt"
                if track:
                    r._r.get_or_add_rPr().set("spc", str(track))
                f = font(st["font_"], st["size"])
                words += [(part, f, st["color"]) for part in re.findall(r"\S+\s*|\s+", text)]
            row, used = [], 0
            for part, f, c in words:  # greedy wrap, as PowerPoint does
                adv = f.getlength(part) + track / 100 * PX / 72 * len(part)
                if row and used + f.getlength(part.rstrip()) > w * PX:
                    lines.append((row, i))
                    row, used = [], 0
                row.append((part, f, c, adv))
                used += adv
            lines.append((row, i))
        heights = [max(sum(f.getmetrics()) for _, f, _, _ in row) * spacing if row else 0 for row, _ in lines]
        gaps = [after * PX / 72 if j + 1 < len(lines) and lines[j + 1][1] != i else 0 for j, (_, i) in enumerate(lines)]
        total = sum(heights) + sum(gaps)
        if total > h * PX + 4:
            self.warnings.append(f"slide {len(self.previews)}: text taller than its box by "
                                 f"{(total - h * PX) / PX:.2f} in: {str(content)[:60]}")
        top = y * PX + {"t": 0, "m": (h * PX - total) / 2, "b": h * PX - total}[anchor]
        d = ImageDraw.Draw(self.im)
        for (row, _), lh, gap in zip(lines, heights, gaps, strict=True):
            width = sum(adv for *_, adv in row)
            left = x * PX + {"l": 0, "c": (w * PX - width) / 2, "r": w * PX - width}[align]
            for part, f, c, adv in row:
                d.text((left, top + (lh - sum(f.getmetrics())) / 2), part, font=f, fill=rgb(c))
                left += adv
            top += lh + gap

    def line(self, x1, y1, x2, y2, color, lw=1, dash=False, name=None):
        c = self.s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
        c.name = name or c.name
        c.line.color.rgb, c.line.width = RGBColor.from_string(color), Pt(lw)
        if dash:
            c.line.dash_style = MSO_LINE.DASH
        ImageDraw.Draw(self.im).line([x1 * PX, y1 * PX, x2 * PX, y2 * PX], fill=rgb(color), width=round(lw * 2))
        return c

    def poly(self, pts, color, lw=2, name=None):
        fb = self.s.shapes.build_freeform(Inches(pts[0][0]), Inches(pts[0][1]))
        fb.add_line_segments([(Inches(x), Inches(y)) for x, y in pts[1:]], close=False)
        sh = fb.convert_to_shape()
        sh.name = name or sh.name
        sh.fill.background()
        sh.line.color.rgb, sh.line.width = RGBColor.from_string(color), Pt(lw)
        sh.shadow.inherit = False
        ImageDraw.Draw(self.im).line([(x * PX, y * PX) for x, y in pts], fill=rgb(color), width=round(lw * 2),
                                     joint="curve")
        return sh

    def save(self, path, preview_dir):
        self.prs.save(path)
        with zipfile.ZipFile(path) as z:  # theme fonts: change them once here, every slide follows
            parts = {n: z.read(n) for n in z.namelist()}
        theme = parts["ppt/theme/theme1.xml"].decode()
        for tag, face in (("majorFont", HEAD), ("minorFont", BODY)):
            theme = re.sub(rf'(<a:{tag}>\s*<a:latin typeface=")[^"]*', rf"\g<1>{face}", theme)
        parts["ppt/theme/theme1.xml"] = theme.encode()
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for n, data in parts.items():
                z.writestr(n, data)
        Path(preview_dir).mkdir(parents=True, exist_ok=True)
        for i, im in enumerate(self.previews, 1):
            im.convert("RGB").save(Path(preview_dir) / f"slide-{i}.png")
        return self.warnings
