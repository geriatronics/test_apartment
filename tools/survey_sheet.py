# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml>=6", "numpy", "pillow>=10", "reportlab>=4", "matplotlib>=3.8"]
# ///
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Build the printable hand survey: survey/survey.pdf.

Every measurement of survey/measurements.yaml gets a block — what to measure, a rendering of the
model with arrows on what to measure (survey/figures.yaml), the model's current value, and a line
to write on per arrow. Measurements already entered appear filled in, so a fresh printout shows
what is still open.

    docker compose run --rm isaac-survey   # once the views changed: render survey/renders/
    uv run tools/survey_sheet.py           # annotate the renders, write survey/survey.pdf

The arrows are projected with the camera geometry of isaac/render_views.py (horizontal field of
view, square pixels, the same look-at frame); keep the two in step.
"""

import argparse
import math
from datetime import date
from pathlib import Path

import matplotlib
import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (CondPageBreak, Image as RLImage, KeepTogether, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

ROOT = Path(__file__).resolve().parent.parent
SURVEY = ROOT / "survey"
FONTS = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
ORANGE = (255, 122, 0)
SECTIONS = {"rooms": "Rooms", "doors": "Doors", "windows": "Windows", "kitchen": "Kitchen",
            "furniture": "Furniture", "bathroom": "Bathroom", "photos": "Photos"}


# ------------------------------------------------------------------------------------------------
# Figures: the renders with the arrows drawn on
# ------------------------------------------------------------------------------------------------
def projector(view: dict, w: int, h: int):
    """World point -> pixel for a view, as isaac/render_views.py places its camera."""
    eye, look = np.array(view["eye"], float), np.array(view["look"], float)
    fwd = (look - eye) / np.linalg.norm(look - eye)
    up_hint = np.array([0, 0, 1.0]) if abs(fwd[2]) < 0.99 else np.array([0, 1.0, 0])
    right = np.cross(fwd, up_hint)
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    f = (w / 2) / math.tan(math.radians(view.get("fov", 70)) / 2)

    def project(p):
        d = np.asarray(p, float) - eye
        z = d @ fwd
        return np.array([w / 2 + f * (d @ right) / z, h / 2 - f * (d @ up) / z])

    return project


SS = 3                      # supersampling: the overlay is drawn at 3x and scaled down, so edges are smooth
DARK = (20, 20, 20)


def _poly(draw, pts, fill, outline=0.0):
    """A filled polygon, grown by `outline` pixels on every side (round joins)."""
    pts = [tuple(map(float, p)) for p in pts]
    draw.polygon(pts, fill=fill)
    if outline > 0:
        draw.line(pts + [pts[0]], fill=fill, width=int(round(2 * outline)), joint="curve")
        for x, y in pts:
            draw.ellipse([x - outline, y - outline, x + outline, y + outline], fill=fill)


def _bar(a, b, half):
    """The rectangle of a line segment a-b, `half` wide on either side."""
    d = b - a
    n = np.linalg.norm(d)
    if n < 1e-6:
        return None
    nrm = np.array([-d[1], d[0]]) / n * half
    return [a + nrm, b + nrm, b - nrm, a - nrm]


def _head(tip, direction, length, width):
    d = direction / np.linalg.norm(direction)
    nrm = np.array([-d[1], d[0]])
    base = tip - d * length
    return [tip, base + nrm * width / 2, base - nrm * width / 2]


def arrow_shapes(p, q, kind: str, s: float):
    """Polygons of one arrow in overlay pixels: a pointer p -> q, or a dimension p <-> q with
    end ticks. A dimension too short for two heads between its ticks gets them from outside."""
    shaft, head_l, head_w, tick = 4.0 * s, 26.0 * s, 22.0 * s, 17.0 * s
    d = q - p
    n = np.linalg.norm(d)
    if n < 1e-6:
        return []
    u = d / n
    nrm = np.array([-u[1], u[0]])
    shapes = []
    if kind == "guide":  # a thin dashed witness line, e.g. from a dimension's end to the edge it refers to
        dash, gap = 12.0 * s, 8.0 * s
        t = 0.0
        while t < n:
            shapes.append(_bar(p + u * t, p + u * min(t + dash, n), shaft * 0.45))
            t += dash + gap
        return [x for x in shapes if x is not None]
    if kind == "point":
        shapes.append(_bar(p, q - u * head_l * 0.8, shaft))
        shapes.append(_head(q, u, head_l, head_w))
        return [x for x in shapes if x is not None]
    for end in (p, q):  # ticks across the ends mark exactly where the measurement starts and stops
        shapes.append(_bar(end - nrm * tick, end + nrm * tick, shaft * 0.75))
    if n >= 2.4 * head_l:  # |<---->|
        shapes.append(_bar(p + u * head_l * 0.8, q - u * head_l * 0.8, shaft))
        shapes += [_head(q, u, head_l, head_w), _head(p, -u, head_l, head_w)]
    else:  # ->|  |<-  heads outside, pointing in
        tail = head_l * 1.9
        shapes.append(_bar(p - u * tail, p - u * head_l * 0.8, shaft))
        shapes.append(_bar(q + u * head_l * 0.8, q + u * tail, shaft))
        shapes += [_head(p, u, head_l, head_w), _head(q, -u, head_l, head_w)]
        if n > 2 * shaft:
            shapes.append(_bar(p, q, shaft * 0.6))
    return [x for x in shapes if x is not None]


def annotate(render: Path, view: dict, arrows: list, out: Path, number: int | None):
    im = Image.open(render).convert("RGB")
    w, h = im.size
    project = projector(view, w, h)
    layer = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    font = ImageFont.truetype(str(FONTS / "DejaVuSans-Bold.ttf"), 30 * SS)
    pad_x, pad_y, head_l = 12 * SS, 8 * SS, 26 * SS
    shapes, wanted = [], []
    for a in arrows:
        p, q = project(a["from"]) * SS, project(a["to"]) * SS
        kind = a.get("kind", "dim")
        shapes.append(arrow_shapes(p, q, kind, SS))
        label = str(a.get("label", ""))
        if not label or kind == "guide":
            continue
        box = draw.textbbox((0, 0), label, font=font)
        size = np.array([box[2] - box[0] + 2 * pad_x, box[3] - box[1] + 2 * pad_y])
        d = q - p
        n = max(np.linalg.norm(d), 1e-6)
        u = d / n
        normal = np.array([-u[1], u[0]])
        if normal[1] > 0 or (abs(normal[1]) < 1e-6 and normal[0] > 0):  # above, else left of the line
            normal = -normal
        along = abs(u[0]) * size[0] + abs(u[1]) * size[1]  # the label's extent along / across the line
        across = abs(normal[0]) * size[0] + abs(normal[1]) * size[1]
        mid = (p + q) / 2
        if kind == "point":  # on the pointer's tail
            spots = [p, p - u * along / 2, p + normal * across, p - normal * across]
        elif n > along + 3.2 * head_l:  # on the dimension line itself, so it plainly belongs to it
            step = u * (n - along - 3.0 * head_l) / 2
            spots = [mid, mid + step, mid - step, mid + normal * (across / 2 + 14 * SS)]
        else:  # beside a short dimension
            off = across / 2 + 18 * SS
            spots = [mid + normal * off, mid - normal * off, mid + normal * (off + 50 * SS)]
        if "label_offset" in a:  # pixels at 1280 wide, from the first spot
            spots = [spots[0] + np.array(a["label_offset"], float) * SS * w / 1280]
        wanted.append((label, box, size, spots))
    for colour, grow in ((DARK, 2.5 * SS), (ORANGE, 0.0)):  # dark outline under every shape, then the colour
        for arrow in shapes:
            for poly in arrow:
                _poly(draw, poly, colour, grow)
    placed = []
    for label, box, size, spots in wanted:  # the first spot that does not cover a label already placed
        def rect(c):
            x0 = float(np.clip(c[0] - size[0] / 2, 4 * SS, w * SS - size[0] - 4 * SS))
            y0 = float(np.clip(c[1] - size[1] / 2, 4 * SS, h * SS - size[1] - 4 * SS))
            return [x0, y0, x0 + size[0], y0 + size[1]]

        def free(r):
            return all(r[2] < o[0] - 6 * SS or r[0] > o[2] + 6 * SS or r[3] < o[1] - 6 * SS or r[1] > o[3] + 6 * SS
                       for o in placed)
        r = next((rect(c) for c in spots if free(rect(c))), rect(spots[0]))
        placed.append(r)
        draw.rounded_rectangle(r, radius=9 * SS, fill=ORANGE, outline=DARK, width=int(2.5 * SS))
        draw.text((r[0] + pad_x - box[0], r[1] + pad_y - box[1]), label, font=font, fill=(255, 255, 255))
    if number is not None:
        badge = ImageFont.truetype(str(FONTS / "DejaVuSans-Bold.ttf"), 34 * SS)
        draw.rounded_rectangle([12 * SS, 12 * SS, 96 * SS, 66 * SS], radius=10 * SS, fill=DARK)
        draw.text((54 * SS, 39 * SS), str(number), font=badge, fill=(255, 255, 255), anchor="mm")
    im = Image.alpha_composite(im.convert("RGBA"), layer.resize((w, h), Image.LANCZOS)).convert("RGB")
    im.save(out, quality=90)


# ------------------------------------------------------------------------------------------------
# The PDF
# ------------------------------------------------------------------------------------------------
def styles():
    pdfmetrics.registerFont(TTFont("DejaVu", str(FONTS / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(FONTS / "DejaVuSans-Bold.ttf")))
    pdfmetrics.registerFontFamily("DejaVu", normal="DejaVu", bold="DejaVu-Bold")
    base = dict(fontName="DejaVu", fontSize=9.5, leading=12.5, alignment=TA_LEFT)
    return {
        "title": ParagraphStyle("title", **{**base, "fontName": "DejaVu-Bold", "fontSize": 22, "leading": 27}),
        "h1": ParagraphStyle("h1", **{**base, "fontName": "DejaVu-Bold", "fontSize": 15, "leading": 19, "spaceBefore": 6, "spaceAfter": 6}),
        "h2": ParagraphStyle("h2", **{**base, "fontName": "DejaVu-Bold", "fontSize": 11, "leading": 14}),
        "body": ParagraphStyle("body", **base),
        "small": ParagraphStyle("small", **{**base, "fontSize": 8, "leading": 10, "textColor": colors.HexColor("#555555")}),
        "cell": ParagraphStyle("cell", **{**base, "fontSize": 8.5, "leading": 10}),
    }


def esc(text) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def intro(st, plan: Path | None, counts: tuple[int, int]):
    done, total = counts
    flow = [
        Paragraph("Test Apartment — hand survey", st["title"]),
        Spacer(1, 4),
        Paragraph(f"Printed {date.today():%d %B %Y} · {done} of {total} measurements filled in · "
                  "github.com/geriatronics/test_apartment", st["small"]),
        Spacer(1, 10),
        Paragraph("The simulation model of the apartment is built from a phone scan; a tape measure does "
                  "better. Measure what you have time for — any single item helps. The orange arrows show "
                  "<b>what</b> to measure on the model, which is not always where the real thing is.", st["body"]),
        Spacer(1, 8),
        Paragraph("How to measure", st["h2"]),
        Paragraph("• An arrow with short bars across its ends is a dimension: measure exactly between the two "
                  "bars (where they sit — an opening, a frame's outer edge, a top surface — is the point). "
                  "Short dimensions have their arrowheads outside the bars. An arrow without bars points at "
                  "something.<br/>"
                  "• Doors and a drawer are drawn open where that shows what to measure; furniture in the way "
                  "is sometimes left out of a picture.<br/>"
                  "• Metres to the nearest 5 mm (e.g. 0.745), unless the item says otherwise.<br/>"
                  "• Heights from the finished floor (the yellow linoleum).<br/>"
                  "• East is towards the observation windows, north towards the outside windows (plan below).<br/>"
                  "• Write what you measured on the lines; anything odd goes under <i>Note</i>. A guess is a note, "
                  "never a value.<br/>"
                  "• <i>Model</i> is what the simulation has today — a big difference is exactly what we look for.", st["body"]),
        Spacer(1, 8),
        Paragraph("How to hand it in", st["h2"]),
        Paragraph("Enter the values in <b>survey/measurements.yaml</b> on GitHub (pencil icon → fill in "
                  "<i>value</i>, <i>by</i>, <i>date</i> → pull request), or take a photo of this sheet and send it "
                  "to whoever keeps the model. Each block names its id in the YAML file.", st["body"]),
        Spacer(1, 10),
    ]
    if plan:
        flow += [RLImage(str(plan), width=17 * cm, height=17 * cm * 720 / 1280), Paragraph("Floor plan of the model, north up.", st["small"])]
    flow.append(PageBreak())
    return flow


def block(st, number: int, item: dict, figures: list[Path], labels: list[str]):
    head = Paragraph(f"<b>{number}.</b> {esc(item['what'])}", st["h2"])
    meta = Paragraph(f"id <b>{esc(item['id'])}</b> · unit {esc(item.get('unit', 'm'))} · "
                     f"model: <b>{esc(item.get('model') if item.get('model') is not None else '—')}</b>", st["small"])
    rows = []
    value = item.get("value")
    for lab in labels or ["value"]:
        rows.append([Paragraph(esc(lab), st["cell"]), Paragraph(esc(value) if value is not None and len(labels) <= 1 else "", st["cell"])])
    if value is not None and len(labels) > 1:
        rows.append([Paragraph("entered", st["cell"]), Paragraph(esc(value), st["cell"])])
    rows.append([Paragraph("measured by", st["cell"]), Paragraph(esc(item.get("by") or ""), st["cell"])])
    rows.append([Paragraph("date", st["cell"]), Paragraph(esc(item.get("date") or ""), st["cell"])])
    rows.append([Paragraph("note", st["cell"]), Paragraph(esc(item.get("note") or ""), st["cell"])])
    figure_w = 9.4 * cm
    fields_w = 17 * cm - figure_w - 0.4 * cm if figures else 17 * cm
    label_w = 3.3 * cm  # a row is one writing line high, taller where its label wraps (padding 2 + 6, 3 + 3)
    heights = [max(0.72 * cm, r[0].wrap(label_w - 8, 1000)[1] + 8) for r in rows]
    table = Table(rows, colWidths=[label_w, fields_w - label_w], rowHeights=heights)
    table.setStyle(TableStyle([
        ("LINEBELOW", (1, 0), (1, -1), 0.6, colors.HexColor("#888888")),
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#444444")),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
    ]))
    if figures:  # the figures on the left, one under the other, the lines to write on beside them
        pics = Table([[RLImage(str(f), width=figure_w, height=figure_w * 720 / 1280)] for f in figures],
                     colWidths=[figure_w])
        pics.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                  ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        body = Table([[pics, table]], colWidths=[figure_w + 0.4 * cm, fields_w])
        body.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    else:
        body = table
    return KeepTogether([head, Spacer(1, 2), meta, Spacer(1, 4), body, Spacer(1, 12)])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=SURVEY / "survey.pdf")
    a = ap.parse_args()
    measurements = yaml.safe_load((SURVEY / "measurements.yaml").read_text())
    spec = yaml.safe_load((SURVEY / "figures.yaml").read_text())
    renders, annotated = SURVEY / "renders", SURVEY / "figures"
    annotated.mkdir(exist_ok=True)
    st = styles()

    plan = None
    if (renders / "plan.jpg").exists():
        plan = annotated / "plan.jpg"
        rooms = [{"from": [-3.4, 3.4, 0.05], "to": [-3.4, 3.4, 0.05], "kind": "point", "label": "bedroom"},
                 {"from": [0.6, 5.0, 0.05], "to": [0.6, 5.0, 0.05], "kind": "point", "label": "living room"},
                 {"from": [-4.2, 7.0, 0.05], "to": [-4.2, 7.0, 0.05], "kind": "point", "label": "bathroom"},
                 {"from": [-1.0, 8.95, 0.05], "to": [-1.0, 8.95, 0.05], "kind": "point", "label": "outside windows (north)"},
                 {"from": [4.6, 4.8, 0.05], "to": [4.6, 4.8, 0.05], "kind": "point", "label": "observation"}]
        annotate(renders / "plan.jpg", spec["views"]["plan"], rooms, plan, None)

    items = [(sec, i) for sec, lst in measurements.items() for i in lst]
    done = sum(i.get("value") is not None for _, i in items)
    story = intro(st, plan, (done, len(items)))
    missing = []
    current = None
    for n, (sec, item) in enumerate(items, 1):
        if sec != current:
            if current is not None:
                story.append(CondPageBreak(12 * cm))
            story.append(Paragraph(SECTIONS.get(sec, sec.title()), st["h1"]))
            current = sec
        figs = spec.get("figures", {}).get(item["id"]) or []
        if isinstance(figs, dict):  # one figure, or a list of them (several views of one item)
            figs = [figs]
        figures, labels = [], []
        for k, fig in enumerate(figs):
            labels += fig.get("rows") or ([str(x["label"]) for x in fig.get("arrows", [])
                                            if x.get("label") and x.get("kind") != "guide"] + fig.get("fields", []))
            render = renders / f"{fig['view']}.jpg"
            if render.exists():
                figures.append(annotated / f"{n:02d}{'abcdef'[k] if len(figs) > 1 else ''}_{item['id']}.jpg")
                annotate(render, spec["views"][fig["view"]], fig.get("arrows", []), figures[-1],
                         n if k == 0 else None)
            else:
                missing.append(fig["view"])
        story.append(block(st, n, item, figures, labels))

    doc = SimpleDocTemplate(str(a.out), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.6 * cm,
                            bottomMargin=1.6 * cm, title="Test Apartment — hand survey", author="TUM Geriatronics")

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("DejaVu", 8)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawRightString(A4[0] - 2 * cm, 1 * cm, f"Test Apartment survey · page {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    print(f"wrote {a.out.relative_to(ROOT)}: {len(items)} measurements, {done} filled in")
    if missing:
        print(f"no render for views: {', '.join(sorted(set(missing)))} — run `docker compose run --rm isaac-survey`")


if __name__ == "__main__":
    main()
