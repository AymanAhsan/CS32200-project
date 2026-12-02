"""Build the Smart Bookstore E/R diagram (Chen notation) as SVG and PNG.

Run:  python docs/er/build_er.py
Writes docs/er/er_diagram.svg and docs/er/er_diagram.png next to this file.
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

W, H = 2560, 1560
OUT = Path(__file__).resolve().parent

# Colours match Figure 3.1 in the Phase II report.
ENT_FILL, ENT_STROKE = "#eaf2ff", "#2f6fd6"
ATT_FILL, ATT_STROKE = "#ecf8ec", "#3fa34d"
REL_FILL, REL_STROKE = "#fde4f1", "#d6338a"
ISA_FILL, ISA_STROKE = "#fff1d6", "#e8901c"
LINE, CARD, INK = "#555b66", "#c0262d", "#1b1f24"
FONT = "Arial, Helvetica, sans-serif"

lines: list[str] = []
shapes: list[str] = []
labels: list[str] = []
pos: dict[str, tuple[float, float]] = {}


def tw(text: str, size: float = 12) -> float:
    return len(text) * size * 0.56


def text(x, y, s, size=12, weight="normal", fill=INK, anchor="middle", deco=""):
    d = f' text-decoration="{deco}"' if deco else ""
    return (
        f'<text x="{x:.1f}" y="{y + size * 0.35:.1f}" font-size="{size}" '
        f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{d}>{escape(s)}</text>'
    )


def entity(key, label, x, y, weak=False, w=None):
    pos[key] = (x, y)
    parts = label.split("\n")
    w = w or max(150, max(tw(p, 12.5) for p in parts) + 34)
    h = 30 + 15 * (len(parts) - 1)
    r = f'<rect x="{x - w / 2:.1f}" y="{y - h / 2:.1f}" width="{w:.1f}" height="{h}" fill="{ENT_FILL}" stroke="{ENT_STROKE}" stroke-width="2"/>'
    if weak:
        r += f'<rect x="{x - w / 2 + 4:.1f}" y="{y - h / 2 + 4:.1f}" width="{w - 8:.1f}" height="{h - 8}" fill="none" stroke="{ENT_STROKE}" stroke-width="1.4"/>'
    shapes.append(r)
    for i, p in enumerate(parts):
        shapes.append(text(x, y + (i - (len(parts) - 1) / 2) * 15, p, 12.5, "bold"))


def rel(key, label, x, y, ident=False, w=None):
    pos[key] = (x, y)
    w = w or max(118, tw(label, 11) + 54)
    h = 50
    pts = f"{x - w / 2},{y} {x},{y - h / 2} {x + w / 2},{y} {x},{y + h / 2}"
    s = f'<polygon points="{pts}" fill="{REL_FILL}" stroke="{REL_STROKE}" stroke-width="2"/>'
    if ident:
        w2, h2 = w - 16, h - 10
        pts2 = f"{x - w2 / 2},{y} {x},{y - h2 / 2} {x + w2 / 2},{y} {x},{y + h2 / 2}"
        s += f'<polygon points="{pts2}" fill="none" stroke="{REL_STROKE}" stroke-width="1.3"/>'
    shapes.append(s)
    shapes.append(text(x, y, label, 11, "bold"))


def isa(key, x, y):
    pos[key] = (x, y)
    shapes.append(
        f'<polygon points="{x},{y - 20} {x + 24},{y + 18} {x - 24},{y + 18}" fill="{ISA_FILL}" stroke="{ISA_STROKE}" stroke-width="2"/>'
    )
    shapes.append(text(x, y + 6, "IS A", 9, "bold"))


def attr(owner, label, x, y, kind="plain"):
    """kind: plain | key | partial | derived | multi"""
    w = tw(label, 11.5) + 26
    h = 28
    dash = ' stroke-dasharray="5 3"' if kind == "derived" else ""
    s = f'<ellipse cx="{x}" cy="{y}" rx="{w / 2:.1f}" ry="{h / 2}" fill="{ATT_FILL}" stroke="{ATT_STROKE}" stroke-width="1.6"{dash}/>'
    if kind == "multi":
        s += f'<ellipse cx="{x}" cy="{y}" rx="{w / 2 - 4:.1f}" ry="{h / 2 - 4}" fill="none" stroke="{ATT_STROKE}" stroke-width="1.2"/>'
    shapes.append(s)
    if kind == "key":
        shapes.append(text(x, y, label, 11.5, "bold"))
        uw = tw(label, 11.5)
        shapes.append(f'<line x1="{x - uw / 2:.1f}" y1="{y + 7}" x2="{x + uw / 2:.1f}" y2="{y + 7}" stroke="{INK}" stroke-width="1.2"/>')
    elif kind == "partial":
        shapes.append(text(x, y, label, 11.5, "bold"))
        uw = tw(label, 11.5)
        shapes.append(
            f'<line x1="{x - uw / 2:.1f}" y1="{y + 7}" x2="{x + uw / 2:.1f}" y2="{y + 7}" stroke="{INK}" stroke-width="1.2" stroke-dasharray="3 2"/>'
        )
    else:
        shapes.append(text(x, y, label, 11.5))
    ox, oy = pos[owner]
    lines.append(f'<line x1="{ox}" y1="{oy}" x2="{x}" y2="{y}" stroke="{ATT_STROKE}" stroke-width="1.2"/>')


def path(*pts, double=False, dashed=False):
    d = " ".join(f"{x},{y}" for x, y in pts)
    extra = ' stroke-dasharray="7 4"' if dashed else ""
    if double:
        lines.append(f'<polyline points="{d}" fill="none" stroke="{LINE}" stroke-width="5"{extra}/>')
        lines.append(f'<polyline points="{d}" fill="none" stroke="#ffffff" stroke-width="1.6"/>')
    else:
        lines.append(f'<polyline points="{d}" fill="none" stroke="{LINE}" stroke-width="1.6"{extra}/>')


def card(x, y, s):
    labels.append(text(x, y, s, 12, "bold", CARD))


def region(x, y, w, h, title):
    lines.insert(
        0,
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="#f7f8fa" stroke="#c9ced6" stroke-width="1.2" stroke-dasharray="6 5"/>'
        + text(x + 14, y + 16, title, 13, "bold", "#5b6470", "start"),
    )


# ---------------------------------------------------------------- regions
region(20, 20, 460, 1000, "Face / voice login models")
region(490, 20, 1290, 470, "Accounts and roles")
region(1800, 20, 740, 700, "Purchases and finance")
region(490, 500, 1290, 520, "Ratings, comments, moderation, browsing history")
region(20, 1040, 1140, 500, "Chat assistant (RAG + LLM)")
region(1170, 1040, 1370, 500, "Catalogue, picture search, book lists")

# ---------------------------------------------------------------- accounts
entity("USER", "USER", 640, 200)
attr("USER", "user_id", 540, 90, "key")
attr("USER", "name", 650, 75)
attr("USER", "role", 750, 100)

isa("ISA1", 820, 200)
entity("SU", "SUPER-USER", 820, 330)
entity("RC", "REGISTERED\nCUSTOMER", 1080, 200)
attr("RC", "balance", 935, 105)
attr("RC", "warnings", 1005, 62)
attr("RC", "purchase_count", 1115, 48)
attr("RC", "amount_paid", 1230, 80)
attr("RC", "status", 1280, 130)
attr("RC", "suspend_reason", 1265, 275)
isa("ISA2", 1080, 300)
entity("VIP", "VIP CUSTOMER", 1080, 400)
attr("VIP", "discount", 1250, 400)

path((715, 200), (796, 200))
path((844, 200), (995, 200))
path((820, 218), (820, 315))
path((1080, 222), (1080, 280))
path((1080, 318), (1080, 385))

rel("MANAGES", "MANAGES", 940, 410)
path((800, 345), (800, 410), (881, 410))
path((999, 410), (1010, 410), (1010, 222))
card(788, 372, "1")
card(1022, 250, "N")

# ---------------------------------------------------------------- biometrics
rel("ENROLLS", "ENROLLS", 400, 200, ident=True)
entity("SAMPLE", "BIOMETRIC\nSAMPLE", 160, 200, weak=True)
attr("SAMPLE", "sample_no", 90, 92, "partial")
attr("SAMPLE", "kind (face|voice)", 240, 70)
attr("SAMPLE", "file_path", 70, 300)
attr("SAMPLE", "captured_at", 290, 300)
path((565, 200), (459, 200))
path((341, 200), (237, 200), double=True)
card(530, 188, "1")
card(255, 188, "N")

rel("TRAINED", "TRAINED ON", 160, 400)
entity("MODEL", "AI MODEL", 160, 560)
attr("MODEL", "model_id", 340, 470, "key")
attr("MODEL", "name", 360, 515)
attr("MODEL", "task", 370, 560)
attr("MODEL", "file_path", 360, 605)
attr("MODEL", "trained_at", 340, 650)
attr("MODEL", "version", 330, 695)
path((160, 222), (160, 375))
path((160, 425), (160, 545))
card(172, 250, "N")
card(172, 525, "M")

rel("IDENT", "IDENTIFIES", 320, 840)
path((210, 575), (210, 840), (261, 840))
path((379, 840), (500, 840), (500, 280), (600, 280), (600, 215))
card(222, 600, "M")
card(588, 240, "N")
attr("IDENT", "confidence", 320, 920)

# ---------------------------------------------------------------- purchases
rel("PLACES", "PLACES", 1900, 200)
entity("ORDER", "ORDER", 2150, 200)
attr("ORDER", "order_id", 2050, 95, "key")
attr("ORDER", "subtotal", 2160, 70)
attr("ORDER", "discount", 2275, 95)
attr("ORDER", "fine", 2340, 150)
attr("ORDER", "amount_paid", 2390, 210)
attr("ORDER", "time", 2330, 265)
path((1165, 200), (1841, 200))
path((1959, 200), (2105, 200))
card(1180, 188, "1")
card(2062, 188, "N")

rel("SUMM", "SUMMARIZES", 2150, 380)
entity("FIN", "FINANCE\nSUMMARY", 2150, 540)
attr("FIN", "summary_id", 1950, 480, "key")
attr("FIN", "total_sales", 1960, 600)
attr("FIN", "fines_collected", 2370, 480)
attr("FIN", "order_count", 2370, 600)
path((2150, 215), (2150, 355))
path((2150, 405), (2150, 518))
card(2162, 240, "N")
card(2162, 505, "1")

rel("CONTAINS", "CONTAINS", 2440, 660)
attr("CONTAINS", "unit_price", 2440, 560)
path((2195, 200), (2210, 200), (2210, 320), (2440, 320), (2440, 635))
path((2440, 685), (2440, 1010), (1430, 1010), (1430, 1175))
card(2222, 345, "M")
card(1442, 1150, "N")

# ---------------------------------------------------------------- ratings etc.
BUS_Y = 520
path((640, 215), (640, BUS_Y), (1560, BUS_Y))

rel("RATES", "RATES", 760, 600)
entity("RATING", "RATING", 760, 720)
rel("ISFOR", "IS FOR", 760, 860)
attr("RATING", "rating_id", 565, 660, "key")
attr("RATING", "stars (1-5)", 565, 705)
attr("RATING", "is_purchaser", 570, 750)
attr("RATING", "weight", 890, 790, "derived")
path((760, BUS_Y), (760, 575))
path((760, 625), (760, 705))
path((760, 735), (760, 835))
path((760, 885), (760, 960), (1360, 960), (1360, 1175))
card(782, 548, "0..1")
card(772, 690, "N")
card(772, 760, "N")
card(1372, 1150, "1")

rel("WRITES", "WRITES", 1080, 600)
entity("COMMENT", "COMMENT", 1080, 720)
rel("ISABOUT", "IS ABOUT", 1080, 860)
attr("COMMENT", "comment_id", 950, 655, "key")
attr("COMMENT", "time", 960, 800)
attr("COMMENT", "text", 1185, 650)
attr("COMMENT", "status", 1180, 790)
path((1080, BUS_Y), (1080, 575))
path((1080, 625), (1080, 705))
path((1080, 735), (1080, 835))
path((1080, 885), (1080, 960))
card(1102, 548, "0..1")
card(1092, 690, "N")
card(1092, 760, "N")

rel("FLAGS", "HAS TABOO", 1260, 720, w=124)
entity("TABOO", "TABOO LIST", 1260, 890)
attr("TABOO", "word", 1170, 920, "key")
attr("FLAGS", "count", 1335, 790)
path((1135, 720), (1198, 720))
path((1260, 745), (1260, 875))
card(1160, 706, "M")
card(1272, 862, "N")

rel("MAINT", "MAINTAINS", 1425, 890)
path((850, 345), (850, 460), (1425, 460), (1425, 865))
path((1367, 890), (1335, 890))
card(862, 375, "1")
card(1350, 876, "N")

rel("DOES", "DOES", 1560, 600)
entity("ACTIVITY", "ACTIVITY", 1560, 720)
rel("INVOLVES", "INVOLVES", 1560, 860)
attr("ACTIVITY", "activity_id", 1700, 660, "key")
attr("ACTIVITY", "kind (view|buy)", 1690, 720)
attr("ACTIVITY", "time", 1700, 780)
path((1560, BUS_Y), (1560, 575))
path((1560, 625), (1560, 705))
path((1560, 735), (1560, 835))
path((1560, 885), (1560, 960), (1360, 960))
card(1582, 548, "0..1")
card(1572, 690, "N")
card(1572, 760, "N")

# ---------------------------------------------------------------- chat
rel("ASKS", "ASKS", 640, 1110)
path((640, BUS_Y), (640, 1085))
card(662, 548, "0..1")
entity("CHAT", "CHAT MESSAGE", 640, 1230)
path((640, 1135), (640, 1215))
card(652, 1200, "N")
attr("CHAT", "message_id", 800, 1100, "key")
attr("CHAT", "question", 830, 1150)
attr("CHAT", "answer", 840, 1200)
attr("CHAT", "answered_via (RAG|LLM)", 900, 1250)
attr("CHAT", "top_score", 850, 1300)
attr("CHAT", "time", 470, 1160)
attr("CHAT", "role_at_time", 480, 1300)

rel("GEN", "GENERATED BY", 380, 1230)
path((160, 575), (160, 1230), (305, 1230))
path((455, 1230), (565, 1230))
card(172, 600, "1")
card(552, 1218, "N")

rel("RETR", "RETRIEVED", 640, 1350)
attr("RETR", "similarity", 790, 1360)
path((640, 1245), (640, 1325))
path((640, 1375), (640, 1435))
card(652, 1268, "M")
card(652, 1420, "N")

entity("CHUNK", "DOC CHUNK", 640, 1450, weak=True)
attr("CHUNK", "chunk_no", 540, 1515, "partial")
attr("CHUNK", "text", 650, 1520)
attr("CHUNK", "vector", 750, 1515)
rel("SPLIT", "SPLIT INTO", 900, 1450, ident=True)
entity("DOC", "STORE DOCUMENT", 1060, 1450, w=170)
attr("DOC", "doc_id", 990, 1370, "key")
attr("DOC", "title", 1110, 1365)
attr("DOC", "file_path", 950, 1515)
attr("DOC", "min_role", 1090, 1515)
path((975, 1450), (959, 1450))
path((841, 1450), (707, 1450), double=True)
card(990, 1438, "1")
card(728, 1436, "N")

rel("EMB1", "EMBEDDED BY", 380, 1450)
path((110, 575), (110, 1450), (305, 1450))
path((455, 1450), (573, 1450))
card(122, 600, "1")
card(552, 1436, "N")

# ---------------------------------------------------------------- catalogue
entity("BOOK", "BOOK", 1390, 1190)
attr("BOOK", "book_id", 1250, 1265, "key")
attr("BOOK", "title", 1320, 1305)
attr("BOOK", "author", 1420, 1310)
attr("BOOK", "category", 1520, 1280)
attr("BOOK", "pub_date", 1245, 1110)
attr("BOOK", "description", 1530, 1100)
attr("BOOK", "price", 1580, 1235)
attr("BOOK", "avg_rating", 1240, 1200, "derived")

rel("HASIMG", "HAS IMAGE", 1800, 1190, ident=True)
entity("IMG", "BOOK IMAGE", 2050, 1190, weak=True)
attr("IMG", "image_no", 1960, 1100, "partial")
attr("IMG", "kind (cover|figure)", 2170, 1100)
attr("IMG", "file_path", 2220, 1260)
attr("IMG", "clip_vector", 1940, 1270)
path((1465, 1190), (1741, 1190))
path((1859, 1190), (1985, 1190), double=True)
card(1480, 1178, "1")
card(1960, 1176, "N")

rel("EMB2", "EMBEDDED BY", 2050, 1420)
path((2050, 1205), (2050, 1395))
card(2062, 1230, "N")

rel("ONLIST", "ON LIST", 1390, 1420)
entity("LIST", "BOOK LIST", 1700, 1420)
attr("LIST", "list_name (to-order|no-order)", 1700, 1495, "key")
path((1390, 1205), (1390, 1395))
path((1449, 1420), (1645, 1420))
card(1402, 1335, "N")
card(1612, 1406, "1")

# CLIP link back to AI MODEL runs along the bottom and up the left edge
path((2050, 1445), (2050, 1550), (40, 1550), (40, 560), (85, 560))
card(52, 540, "1")

# ---------------------------------------------------------------- legend
legend_y = 1020
leg = [
    f'<g transform="translate(1830,{legend_y - 250})">',
    text(0, 10, "Key", 13, "bold", INK, "start"),
]
lx = 0
legend_items = [
    ("ent", "Entity"),
    ("weak", "Weak entity (double box)"),
    ("rel", "Relationship"),
    ("ident", "Identifying relationship"),
    ("att", "Attribute"),
    ("key", "Key attribute (underlined)"),
    ("partial", "Partial key (dashed underline)"),
    ("derived", "Derived attribute (dashed oval)"),
    ("isa", "IS A = subtype"),
    ("dbl", "Total participation (double line)"),
]
for i, (k, label) in enumerate(legend_items):
    cx = (i % 2) * 360
    cy = 40 + (i // 2) * 42
    if k in ("ent", "weak"):
        leg.append(f'<rect x="{cx}" y="{cy - 11}" width="54" height="22" fill="{ENT_FILL}" stroke="{ENT_STROKE}" stroke-width="2"/>')
        if k == "weak":
            leg.append(f'<rect x="{cx + 4}" y="{cy - 7}" width="46" height="14" fill="none" stroke="{ENT_STROKE}" stroke-width="1.2"/>')
    elif k in ("rel", "ident"):
        leg.append(f'<polygon points="{cx},{cy} {cx + 27},{cy - 14} {cx + 54},{cy} {cx + 27},{cy + 14}" fill="{REL_FILL}" stroke="{REL_STROKE}" stroke-width="2"/>')
        if k == "ident":
            leg.append(f'<polygon points="{cx + 8},{cy} {cx + 27},{cy - 9} {cx + 46},{cy} {cx + 27},{cy + 9}" fill="none" stroke="{REL_STROKE}" stroke-width="1.2"/>')
    elif k in ("att", "key", "partial", "derived"):
        dash = ' stroke-dasharray="5 3"' if k == "derived" else ""
        leg.append(f'<ellipse cx="{cx + 27}" cy="{cy}" rx="27" ry="12" fill="{ATT_FILL}" stroke="{ATT_STROKE}" stroke-width="1.6"{dash}/>')
        if k == "key":
            leg.append(text(cx + 27, cy, "id", 10, "bold", deco="underline"))
        if k == "partial":
            leg.append(text(cx + 27, cy, "no", 10, "bold"))
            leg.append(f'<line x1="{cx + 20}" y1="{cy + 6}" x2="{cx + 34}" y2="{cy + 6}" stroke="{INK}" stroke-dasharray="3 2"/>')
    elif k == "isa":
        leg.append(f'<polygon points="{cx + 27},{cy - 13} {cx + 45},{cy + 12} {cx + 9},{cy + 12}" fill="{ISA_FILL}" stroke="{ISA_STROKE}" stroke-width="2"/>')
    elif k == "dbl":
        leg.append(f'<line x1="{cx}" y1="{cy}" x2="{cx + 54}" y2="{cy}" stroke="{LINE}" stroke-width="5"/>')
        leg.append(f'<line x1="{cx}" y1="{cy}" x2="{cx + 54}" y2="{cy}" stroke="#fff" stroke-width="1.6"/>')
    leg.append(text(cx + 66, cy, label, 12, "normal", INK, "start"))
leg.append(text(120, 10, "Red labels: 1, N, M, 0..1 = how many take part", 12, "normal", CARD, "start"))
leg.append("</g>")


def build() -> str:
    body = "\n".join(lines + shapes + labels + leg)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        f'font-family="{FONT}" role="img" aria-label="Smart Bookstore E/R diagram">\n'
        f'<rect width="{W}" height="{H}" fill="#ffffff"/>\n{body}\n</svg>\n'
    )


if __name__ == "__main__":
    svg = build()
    (OUT / "er_diagram.svg").write_text(svg, encoding="utf-8")
    try:
        import pymupdf

        doc = pymupdf.open(stream=svg.encode("utf-8"), filetype="svg")
        doc[0].get_pixmap(dpi=144).save(OUT / "er_diagram.png")
        print("wrote svg + png")
    except ImportError:
        print("wrote svg (install pymupdf for the png)")
