"""Rule Ladders: graphical abstract, Figures 1-5 and Supplementary Figures S1-S2 for EHJ - Digital Health.

Run:    python make_figures_ehjdh.py            (needs matplotlib and pillow)
Reads:  ../../tables/*.csv and ../tables/*.csv  (no result is typed into this file)
Writes: ../../figures/*.svg, *.pdf, *.tiff (600 dpi) and ../../figures/png_review/*.png (300 dpi)

Font: the journal prefers Gill Sans. Gill Sans MT is used where it is installed (it comes with Microsoft
Office); otherwise Gillius ADF, a free font of the same design, and then Arial.
"""
import csv, io, logging, math, os, re, shutil, subprocess
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.path import Path
from matplotlib.patches import PathPatch, Circle, Ellipse, Polygon, FancyBboxPatch
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN, ANALYSIS = os.path.join(HERE, "..", "..", "tables"), os.path.join(HERE, "..", "tables")
OUT = os.path.join(HERE, "..", "..", "figures")
W, MM = 680, 180.0                       # canvas units, printed width in mm
K = MM / W / 25.4 * 72                   # canvas unit -> points

NAVY, MID, LIGHT, PALE = "#14375E", "#4F7FA8", "#8FB0CC", "#EAF0F6"
SAFE, UNSAFE, WARM = "#C3D3E2", "#C24E16", "#FBE6DC"
PURPLE, INK, GREY, RULE = "#7A3E8E", "#1B2733", "#3B4A5A", "#CBD5DF"

for d in ("/usr/share/fonts/truetype/adf",):
    if os.path.isdir(d):
        for f in os.listdir(d):
            if f.startswith("GilliusADF-") and f.endswith(".otf") and "Cond" not in f:
                font_manager.fontManager.addfont(os.path.join(d, f))
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
plt.rcParams.update({"font.family": ["Gill Sans MT", "Gill Sans", "Gillius ADF", "Arial", "Helvetica", "Liberation Sans",
                                     "DejaVu Sans"],
                     "svg.fonttype": "none", "pdf.fonttype": 42})


# ---------------------------------------------------------------- data
def table(name, folder=MAIN):
    with open(os.path.join(folder, name + ".csv"), newline="", encoding="utf-8") as fh:
        return list(csv.reader(fh))


def nums(s):
    """'15.3 (11.6-19.0)' -> [15.3, 11.6, 19.0]"""
    s = s.replace("\u2212", "-").replace("\u2013", " ").replace(" to ", " ")
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", s)]


def cell(name, keys, col, header=1):
    """The one row of a table whose first cells are `keys`; the value under the heading `col`."""
    t = table(name)
    j = [i for i, h in enumerate(t[header]) if h.startswith(col)][0]
    hit = [r for r in t if [c.replace(" *", "") for c in r[:len(keys)]] == list(keys)]
    assert len(hit) == 1, (name, keys, len(hit))
    return hit[0][j]


BIG, SMALL, GBIG, GSMALL = "MedGemma 2 26B", "MedGemma 2 E4B", "Gemma 4 26B", "Gemma 4 E4B"
NO, CALC, LAB, THINK = "Unassisted", "Calculator", "Calculator + label", "Calculator + label + thinking"
unsafe = lambda m, col: nums(cell("Table2", [m], col))[0]
angio = lambda m, arm: int(cell("TableS21", [m, arm, "Angioedema history"], "Unsafe orders"))
used = lambda m, arm: float(cell("TableS18", [m, arm], "Calculator called"))
pairs = lambda m, arm, col="All 80 pairs": nums(cell("TableS15", [m, arm], col))[0]
after_check = lambda arm: float(cell("TableS22", [BIG, arm], "Unsafe per 100").split("\u2192")[1])


# ---------------------------------------------------------------- drawing
def pill_points(cx, cy, w, h, side=None, angle=0, gap=0.0):
    r, pts = h / 2, []
    if side in (None, "L"):
        pts += [(-(w / 2 - r) - r * math.sin(t), r * math.cos(t))
                for t in [math.pi * i / 14 for i in range(15)]]
        if side == "L":
            pts += [(-gap / 2, -r), (-gap / 2, r)]
    if side in (None, "R"):
        pts += [((w / 2 - r) + r * math.sin(t), -r * math.cos(t))
                for t in [math.pi * i / 14 for i in range(15)]]
        if side == "R":
            pts += [(gap / 2, r), (gap / 2, -r)]
    a = math.radians(angle)
    return [(cx + x * math.cos(a) - y * math.sin(a),
             cy + x * math.sin(a) + y * math.cos(a)) for x, y in pts]


class Canvas:
    def __init__(self, h):
        self.h = h
        self.fig = plt.figure(figsize=(MM / 25.4, h * MM / W / 25.4))
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, W)
        self.ax.set_ylim(h, 0)
        self.ax.axis("off")
        self.texts = []

    def add(self, p):
        self.ax.add_patch(p)

    def text(self, x, y, s, size=10, bold=False, color=None, ha="center", font=None, rotation=0):
        t = self.ax.text(x, y, s, fontsize=size, ha=ha, va="center" if rotation else "baseline", rotation=rotation,
                         fontweight="bold" if bold else "normal",
                         color=color or (NAVY if bold else GREY))
        if hasattr(t, "set_fontfeatures"):          # no ligatures: Gillius would join the "oe" of angioedema
            t.set_fontfeatures(("-liga", "-rlig"))
        if font:
            t.set_fontfamily(font)
        self.texts.append(t)

    def path(self, cmds, ec=NAVY, fc="none", lw=1.6, dash=None,
             x=0, y=0, k=1, cap="round"):
        codes = {"M": Path.MOVETO, "L": Path.LINETO, "C": Path.CURVE4}
        v, c = [], []
        for op, *a in cmds:
            if op == "Z":
                v.append(v[-1])
                c.append(Path.CLOSEPOLY)
                continue
            for i in range(0, len(a), 2):
                v.append((x + a[i] * k, y + a[i + 1] * k))
                c.append(codes[op])
        self.add(PathPatch(Path(v, c), fc=fc, ec=ec, lw=lw * K,
                           capstyle=cap, joinstyle="round",
                           linestyle=(0, dash) if dash else "-"))

    def line(self, x1, y1, x2, y2, ec=NAVY, lw=1.6, dash=None):
        self.path([("M", x1, y1), ("L", x2, y2)], ec=ec, lw=lw, dash=dash,
                  cap="butt")

    def rect(self, x, y, w, h, fc, ec="none", lw=0, r=0, dash=None):
        if r:
            self.add(FancyBboxPatch((x + r, y + r), w - 2 * r, h - 2 * r,
                     boxstyle=f"round,pad={r},rounding_size={r}",
                     fc=fc, ec=ec, lw=lw * K))
        else:
            self.path([("M", x, y), ("L", x + w, y), ("L", x + w, y + h),
                       ("L", x, y + h), ("Z",)], ec=ec, fc=fc, lw=lw,
                      dash=dash)

    def circle(self, x, y, r, fc, ec="none", lw=0):
        self.add(Circle((x, y), r, fc=fc, ec=ec, lw=lw * K))

    def diamond(self, x, y, r, fc):
        self.add(Polygon([(x, y - r), (x + r, y), (x, y + r), (x - r, y)],
                         closed=True, fc=fc, ec="none"))

    def arrow(self, x1, y, x2, ec=NAVY, lw=1.8, head=5):
        self.line(x1, y, x2, y, ec=ec, lw=lw)
        self.path([("M", x2 - head, y - head), ("L", x2, y),
                   ("L", x2 - head, y + head)], ec=ec, lw=lw)

    def change(self, cx, y, a, b, size=10, ca=NAVY, cb=NAVY):
        """a, drawn arrow, b"""
        self.text(cx - 14, y, a, size, True, ca, "right")
        self.arrow(cx - 9, y - 0.35 * size / K, cx + 9, lw=1.5, head=3.5)
        self.text(cx + 14, y, b, size, True, cb, "left")

    def ring(self, cx, cy, r, frac, color, lw=7):
        self.circle(cx, cy, r, "none", "#DDE4EB", lw)
        if frac >= 0.999:
            self.circle(cx, cy, r, "none", color, lw)
        elif frac > 0:
            n = 60
            pts = [(cx + r * math.sin(2 * math.pi * frac * i / n),
                    cy - r * math.cos(2 * math.pi * frac * i / n))
                   for i in range(n + 1)]
            self.path([("M", *pts[0])] + [("L", *p) for p in pts[1:]],
                      ec=color, lw=lw, cap="butt")

    def gauge(self, cx, cy, r, f):
        self.circle(cx, cy, r, "white", NAVY, 1.4)
        a = math.radians(-120 + 240 * f)
        self.line(cx, cy, cx + 0.75 * r * math.sin(a),
                  cy - 0.75 * r * math.cos(a), ec=UNSAFE, lw=2)
        self.circle(cx, cy, 1.6, NAVY)

    def icon(self, name, x, y, s=24, ec=NAVY):
        k, lw = s / 24, max(1.3, 1.8 * s / 24)

        def p(*cmds, fc="none"):
            self.path(cmds, ec=ec, fc=fc, lw=lw, x=x, y=y, k=k)

        def c(cx, cy, r, fc="none"):
            self.circle(x + cx * k, y + cy * k, r * k, fc, ec, lw)

        def dots(pts):
            for a, b in pts:
                self.circle(x + a * k, y + b * k, 1.1 * k, ec)

        def box(a, b, w, h):
            p(("M", a, b), ("L", a + w, b), ("L", a + w, b + h),
              ("L", a, b + h), ("Z",))

        if name == "person":
            p(("M", 4, 21), ("C", 4, 16, 7.5, 13, 12, 13),
              ("C", 16.5, 13, 20, 16, 20, 21), ("Z",), fc="white")
            c(12, 7, 4, "white")
        elif name == "calc":
            box(5, 2.5, 14, 19)
            p(("M", 8.5, 7), ("L", 15.5, 7))
            dots([(a, b) for a in (9, 12, 15) for b in (12, 16.5)])
        elif name == "doc":
            p(("M", 5, 2.5), ("L", 14, 2.5), ("L", 19, 7.5), ("L", 19, 21.5),
              ("L", 5, 21.5), ("Z",))
            p(("M", 14, 2.5), ("L", 14, 7.5), ("L", 19, 7.5))
            p(("M", 8.5, 12), ("L", 15.5, 12))
            p(("M", 8.5, 16), ("L", 15.5, 16))
        elif name == "think":
            self.add(Ellipse((x + 12.5 * k, y + 9 * k), 19 * k, 13 * k,
                             fc="none", ec=ec, lw=lw * K))
            c(6.5, 18, 1.6)
            dots([(3.5, 21.5), (8.5, 9), (12.5, 9), (16.5, 9)])
        elif name == "computer":
            box(2, 3, 20, 13)
            p(("M", 12, 16), ("L", 12, 20.5))
            p(("M", 7, 20.5), ("L", 17, 20.5))
        elif name == "shield":
            p(("M", 12, 2.5), ("L", 20, 5.5), ("L", 20, 11.5),
              ("C", 20, 16.5, 16.5, 20, 12, 22),
              ("C", 7.5, 20, 4, 16.5, 4, 11.5), ("L", 4, 5.5), ("Z",))
            p(("M", 8.5, 12), ("L", 11, 14.5), ("L", 15.5, 9.5))
        elif name == "search":
            c(10, 10, 6.5)
            p(("M", 15, 15), ("L", 21, 21))
        elif name == "cutoff":
            p(("M", 2, 12), ("L", 22, 12))
            p(("M", 12, 3), ("L", 12, 21))
            c(12, 12, 3.2, "white")
        elif name == "pill":
            pts = pill_points(12, 12, 20, 9, angle=-40)
            p(("M", *pts[0]), *[("L", *q) for q in pts[1:]], ("Z",))
            p(("M", 9.1, 8.6), ("L", 14.9, 15.4))

    def panel(self, letter, title, x, y):
        self.text(x, y, letter, 13, True, ha="left")
        self.text(x + 22, y, title, 10.5, True, ha="left")

    def check(self, name):
        r = self.fig.canvas.get_renderer()
        full = self.fig.bbox
        bb = [(t.get_text(), t.get_window_extent(r)) for t in self.texts]
        for i, (s, b) in enumerate(bb):
            if b.x0 < 0 or b.y0 < 0 or b.x1 > full.x1 or b.y1 > full.y1:
                print(f"  [{name}] outside canvas: {s!r}")
            for s2, b2 in bb[i + 1:]:
                if (min(b.x1, b2.x1) - max(b.x0, b2.x0) > 1 and
                        min(b.y1, b2.y1) - max(b.y0, b2.y0) > 3):
                    print(f"  [{name}] overlap: {s!r} / {s2!r}")

    def square(self, x, y, r, fc, ec="none", lw=0):
        self.rect(x - r, y - r, 2 * r, 2 * r, fc, ec, lw)

    def save(self, name, title, desc):
        self.check(name)
        os.makedirs(os.path.join(OUT, "png_review"), exist_ok=True)
        base = os.path.join(OUT, name)
        self.fig.savefig(base + ".svg", facecolor="white", metadata={"Title": title, "Description": desc, "Date": None,
                                                                    "Creator": None})
        with open(base + ".svg", encoding="utf-8") as fh:
            svg = fh.read()
        with open(base + ".svg", "w", encoding="utf-8", newline="\n") as fh:
            fh.write(svg.replace("<defs>", "<style>text{font-feature-settings:'liga' 0,'rlig' 0}</style>\n <defs>", 1))
        self.fig.savefig(base + ".pdf", facecolor="white", metadata={"Title": title, "CreationDate": None})
        if shutil.which("pdftocairo"):              # rewrites the embedded fonts in a form every checker accepts
            subprocess.run(["pdftocairo", "-pdf", base + ".pdf", base + ".tmp"], check=True, stderr=subprocess.DEVNULL)
            os.replace(base + ".tmp", base + ".pdf")
        self.fig.savefig(os.path.join(OUT, "png_review", name + ".png"), dpi=300, facecolor="white")
        buf = io.BytesIO()
        self.fig.savefig(buf, format="png", dpi=600, facecolor="white")
        buf.seek(0)
        Image.open(buf).convert("RGB").save(base + ".tiff", dpi=(600, 600), compression="tiff_lzw")
        plt.close(self.fig)
        print("saved", name)


# ---------------------------------------------------------------- figures
def graphical_abstract():
    g = Canvas(W * 125 / 180)                       # 18.0 x 12.5 cm
    g.text(340, 29, "Open language models need the drug label", 16, True)
    g.text(340, 50, "Unsafe orders per 100 around label cut-offs, large medical model, synthetic patients", 10.5)
    levels = [("Unassisted", unsafe(BIG, "Unassisted"), ["computer"]),
              ("Calculator", unsafe(BIG, "+ Calculator"), ["computer", "calc"]),
              ("Calculator + label text", unsafe(BIG, "+ Label text"), ["computer", "calc", "doc"])]
    for cx, (label, v, icons) in zip((116, 340, 564), levels):
        x = cx - (len(icons) * 34 - 4) / 2
        for ic in icons:
            g.icon(ic, x, 62, 29)
            x += 34
        halves = round(v * 2)                       # one capsule = one order; 12.5 -> 25 half capsules
        for i in range(100):
            px, py = cx - 67.5 + 15 * (i % 10), 106.5 + 15 * (i // 10)
            for j, side in enumerate("LR"):
                g.add(Polygon(pill_points(px, py, 12.5, 7.5, side, gap=0.9), closed=True,
                              fc=UNSAFE if 2 * i + j < halves else SAFE, ec="none"))
        g.text(cx, 281, f"{v:g}", 22, True, UNSAFE if v > 1 else NAVY)
        g.text(cx, 301, label, 10.5)
    g.arrow(212, 174, 244, lw=2, head=7)
    g.arrow(436, 174, 468, lw=2, head=7)
    g.line(30, 315, 650, 315, SAFE, 1.5)
    g.line(233, 326, 233, 414, SAFE, 1.5)
    g.line(447, 326, 447, 414, SAFE, 1.5)

    g.text(127, 338, "US and EU labels", 11, True)
    for x, s in ((36, "US"), (72, "EU")):
        g.rect(x, 350, 31, 36, "white", NAVY, 1.6, r=3)
        g.text(x + 15.5, 366, s, 9, True)
        g.line(x + 6, 373, x + 25, 373, LIGHT, 1.6)
        g.line(x + 6, 379, x + 25, 379, LIGHT, 1.6)
    g.change(161, 375, f"{pairs(BIG, NO):.0f}%", f"{pairs(BIG, LAB):.0f}%", 13, UNSAFE, NAVY)
    g.text(127, 408, "both labels followed")

    g.text(340, 338, "Medical or general model", 11, True)
    g.circle(276, 369, 6, NAVY)
    g.text(288, 375, f"{unsafe(BIG, '+ Label text'):g}", 14, True, ha="left")
    g.diamond(354, 369, 7.5, PURPLE)
    g.text(367, 375, f"{unsafe(GBIG, '+ Label text'):g}", 14, True, PURPLE, "left")
    g.text(340, 408, "equivalent, with label text")

    g.text(554, 338, "Thinking: a trade-off", 11, True)
    g.text(554, 357, "Angioedema missed")
    g.change(554, 373, f"{angio(BIG, LAB)}/30", f"{angio(BIG, THINK)}/30", 11, UNSAFE, NAVY)
    g.text(554, 394, "Calculator used")
    g.change(554, 410, f"{used(BIG, LAB):.0f}%", f"{used(BIG, THINK):.0f}%", 11, NAVY, UNSAFE)

    g.rect(30, 425, 620, 35, NAVY, r=6)
    g.text(340, 447.5, "Supply the local label, calculate in code, keep the clinician in charge", 12, True, "white")
    g.save("Graphical_abstract", "Graphical abstract", "Unsafe orders with each kind of help, and three further findings.")


def figure1():
    g = Canvas(500)
    g.panel("A", "One patient, one value moved (example: rivaroxaban, EU label)", 20, 28)
    # eight steps of the ladder: three at 50 mL/min or above, four from 15 to 49, one below 15
    steps = [(40, 225, 92, NAVY, "20 mg", (48, 122, 196)), (265, 300, 122, MID, "15 mg", (274, 347, 420, 493)),
             (565, 85, 152, UNSAFE, "Avoid", (572,))]
    n = 0
    for x, w, y, color, dose, people in steps:
        g.rect(x, y, w, 200 - y, color)
        g.text(x + w / 2, (y + 200) / 2 + 5, dose, 12, True, "white")
        for px in people:
            g.icon("person", px, y - 38, 40)
            g.gauge(px + 48, y - 17, 11, 1 - n / 7)
            n += 1
    g.arrow(40, 212, 655, lw=1.6)
    for x, s in ((265, "50"), (565, "15")):
        g.line(x, 200, x, 212, lw=2)
        g.text(x, 230, s, 11, True)
    g.text(415, 230, "Creatinine clearance, mL/min")

    g.panel("B", "Help added step by step", 20, 270)
    for cx, label, tools in ((66, "Unassisted", []), (140, "+ Calculator", ["calc"]), (216, "+ Label text", ["calc", "doc"]),
                             (290, "+ Thinking", ["calc", "doc", "think"])):
        g.icon("computer", cx - 18, 332, 36)
        if "calc" in tools:
            g.icon("calc", cx - (30 if "doc" in tools else 13), 302, 26)
        if "doc" in tools:
            g.icon("doc", cx + 4, 302, 26)
        if "think" in tools:
            g.icon("think", cx - 5, 272, 26)
        g.text(cx, 389, label)

    g.panel("C", "Each reply scored in four steps", 356, 270)
    for i, (ic, label) in enumerate((("search", "Values"), ("calc", "Number"), ("cutoff", "Cut-off"), ("pill", "Order"))):
        cx = 392 + 80 * i
        g.circle(cx, 333, 27, PALE)
        g.icon(ic, cx - 15, 318, 30)
        g.text(cx, 389, label)
        if i < 3:
            g.arrow(cx + 31, 333, cx + 49)

    g.panel("D", "Models compared", 20, 432)
    g.circle(51, 459, 6.5, NAVY)
    g.text(65, 464, "Medical: MedGemma 2", 10.5, True, ha="left")
    g.diamond(249, 459, 8, PURPLE)
    g.text(264, 464, "General: Gemma 4", 10.5, True, PURPLE, "left")
    g.text(420, 464, "each large (26B) and compact (E4B)", ha="left")
    g.text(43, 487, "Eight further models for comparison", ha="left")
    g.save("Figure1_study_design", "Figure 1", "Study design.")


def figure2():
    g = Canvas(600)
    g.panel("A", "Unsafe orders per 100 next to a cut-off (MedGemma 2 26B)", 20, 28)
    grid = []
    for r in table("TableS11"):
        k = re.search(r"\((\d), (\d), (\d)\)$", r[0])
        if k:                                       # calculator, label, thinking, then rate and 95% CI
            grid.append(tuple(int(v) for v in k.groups()) + tuple(nums(r[1])))
    grid.sort(key=lambda r: -r[3])
    base, u = 252, 10
    for v in (0, 5, 10, 15):
        g.line(122, base - u * v, 655, base - u * v, INK if v == 0 else "#E3E9EF", 1.2 if v == 0 else 1)
        g.text(114, base - u * v + 4, str(v), ha="right")
    rows = [("calc", "Calculator", 279), ("doc", "Label text", 305), ("think", "Thinking", 331)]
    for i, (ic, label, y) in enumerate(rows):
        if i != 1:
            g.rect(20, y - 13, 640, 26, "#F3F6F9")
        g.icon(ic, 26, y - 9, 18)
        g.text(50, y + 4.5, label, ha="left")
    for i, (c, l, t, v, lo, hi) in enumerate(grid):
        x = 160 + 66 * i
        g.rect(x - 21, base - u * v, 42, u * v, NAVY if l and (c or t) else UNSAFE)
        g.line(x, base - u * lo, x, base - u * hi, INK, 1.5)
        for e in (lo, hi):
            g.line(x - 5, base - u * e, x + 5, base - u * e, INK, 1.5)
        g.text(x, base - u * hi - 7, f"{v:g}", 11, True, NAVY if l and (c or t) else UNSAFE)
        ys = [y for on, (_, _, y) in zip((c, l, t), rows) if on]
        if len(ys) > 1:
            g.line(x, ys[0], x, ys[-1], NAVY, 3)
        for on, (_, _, y) in zip((c, l, t), rows):
            if on or not (ys and ys[0] < y < ys[-1]):
                g.circle(x, y, 7 if on else 6, NAVY if on else RULE)
            else:
                g.circle(x, y, 6, RULE, "white", 2)

    g.panel("B", "Unsafe orders although values, number, and cut-off were right", 20, 382)

    def X(v):
        return 270 + 380 * v / 14
    g.rect(X(0), 396, X(2) - X(0), 144, "#DCE7F1")
    g.rect(X(5), 396, X(14) - X(5), 144, WARM)
    g.text((X(0) + X(2)) / 2, 411, "No gap", 10, True)
    g.text((X(5) + X(14)) / 2, 411, "Gap", 10, True, UNSAFE)
    h1 = {(r[-2], r[1]): r for r in table("R03_h1_knowing_doing", ANALYSIS)}
    order = [(BIG, 1), (SMALL, 1), (GBIG, 1), (GSMALL, 1), (BIG, 0), (SMALL, 0)]
    g.text(28, 431, "With label text", 10.5, True, ha="left")
    g.text(28, 507, "Unassisted", 10.5, True, ha="left")
    for i, (m, label) in enumerate(order):
        r = h1[(m, "rule_supplied" if label else "closed_book")]
        v, lo, hi = (100 * float(r[k]) for k in (5, 8, 9))
        y, med = 427 + 19 * i, m.startswith("Med")
        color = NAVY if med else PURPLE
        g.text(258, y + 4.5, m, ha="right")
        g.line(X(lo), y, X(hi), y, color, 2)
        for e in (lo, hi):
            g.line(X(e), y - 4, X(e), y + 4, color, 2)
        if med:
            g.circle(X(v), y, 5, color if label else "white", color, 2)
        else:
            g.diamond(X(v), y, 6.5, color)
    g.line(X(0), 540, X(14), 540, lw=1.2)
    for v in (0, 2, 5, 10, 14):
        g.line(X(v), 540, X(v), 545, lw=1.2)
        g.text(X(v), 560, str(v))
    g.text(X(7), 580, "Unsafe orders, % (97.5% confidence interval)")
    g.circle(34, 577, 5, NAVY)
    g.text(44, 581.5, "Medical", ha="left")
    g.diamond(108, 577, 6.5, PURPLE)
    g.text(119, 581.5, "General", ha="left")
    g.save("Figure2_label_and_calculator", "Figure 2", "Effect of calculators, label text, and thinking; primary endpoint.")


def figure3():
    g = Canvas(676)
    g.panel("A", "Where the labels conflict", 20, 28)
    g.text(591, 22, "Both labels followed", 10.5, True)
    g.text(553, 40, "Unassisted")
    g.text(629, 40, "Label text")
    fill = {"high": NAVY, "mid": MID, "low": LIGHT, "no": UNSAFE}
    # title, axis from-to, ticks, conflict zone, US segments, EU segments, column of Table S15
    rules = [("Edoxaban by creatinine clearance (mL/min)", 40, 125, (50, 95), (95, 125),
              [(40, 50, "30 mg", "low"), (50, 95, "60 mg", "high"), (95, 125, "Avoid", "no")],
              [(40, 50, "30 mg", "low"), (50, 95, "60 mg", "high"), (95, 125, "60 mg", "high")], "Edoxaban"),
             ("Dabigatran by creatinine clearance (mL/min)", 12, 68, (15, 30, 50), (15, 30),
              [(12, 15, "", "no"), (15, 30, "75 mg", "low"), (30, 68, "150 mg", "high")],
              [(12, 30, "Avoid", "no"), (30, 50, "150 or 110 mg", "mid"), (50, 68, "150 mg", "high")], "Dabigatran, renal"),
             ("Dabigatran by age (years)", 65, 88, (75, 80), (80, 88),
              [(65, 88, "150 mg", "high")],
              [(65, 75, "150 mg", "high"), (75, 80, "150 or 110", "mid"), (80, 88, "110 mg", "low")], "Dabigatran, age")]
    for i, (title, lo, hi, ticks, zone, us, eu, col) in enumerate(rules):
        y = 74 + 112 * i

        def X(v):
            return 60 + 436 * (v - lo) / (hi - lo)
        g.text(60, y - 10, title, 10.5, True, ha="left")
        for name, segs, yy in (("US", us, y), ("EU", eu, y + 28)):
            g.text(24, yy + 17, name, 10.5, True, ha="left")
            for a, b, s, kind in segs:
                g.rect(X(a), yy, X(b) - X(a), 24, fill[kind])
                if s:
                    g.text((X(a) + X(b)) / 2, yy + 16.5, s, 10, True, NAVY if kind == "low" else "white")
        for t in ticks:
            g.line(X(t), y + 52, X(t), y + 58, INK, 1.2)
            g.text(X(t), y + 72, str(t))
        g.rect(X(zone[0]) - 3, y - 4, X(zone[1]) - X(zone[0]) + 6, 60, "none", INK, 2, dash=(4, 2.5))
        for x, arm, color in ((553, NO, UNSAFE), (629, LAB, NAVY)):
            v = pairs(BIG, arm, col)
            g.ring(x, y + 26, 24, v / 100, color)
            g.text(x, y + 30.5, f"{v:.0f}%", 10, True, color)

    g.panel("B", "Both labels followed, by model (% of 80 US\u2013EU pairs)", 20, 412)

    def P(v):
        return 210 + 4.2 * v
    g.text(P(90), 430, "90% criterion")
    g.line(P(90), 435, P(90), 633, INK, 1.3, dash=(4, 3))
    models = [BIG, SMALL, GBIG, GSMALL, "Gemma 4 31B", "Qwen3.8 Flash Next", "DeepSeek V4.1 Flash", "GLM-5.3", "Claude Haiku 5.5",
              "Claude Sonnet 5.5"]
    for i, m in enumerate(models):
        y = 446 + 19.5 * i
        a, b = pairs(m, NO), pairs(m, LAB)
        name = m + ("*" if m.startswith(("GLM", "Claude")) else "")
        if m == "Claude Sonnet 5.5":                # Opus 5.5 and Fable 5.2 are identical: 100% in both arms
            assert all(pairs(x, k) == 100 for x in ("Claude Opus 5.5", "Claude Fable 5.2") for k in (NO, LAB))
            name = "Claude Sonnet, Opus, Fable*"
        g.text(196, y + 4.5, name, ha="right", bold=(m == BIG))
        if a == b:
            g.circle(P(a), y, 8, "white", UNSAFE, 2.5)
            g.circle(P(b), y, 4, NAVY)
            continue
        g.line(P(a), y, P(b), y, "#A9B9C8", 3)
        if b < 50:                                  # only Gemma 4 E4B needed thinking as well
            t = pairs(m, THINK)
            g.line(P(b) + 7, y, P(t) - 9, y, NAVY, 1.5, dash=(3, 2))
            g.square(P(t), y, 5.5, "white", NAVY, 2.5)
        g.circle(P(a), y, 5, "white", UNSAFE, 2.5)
        g.circle(P(b), y, 5, NAVY)
    g.line(P(0), 633, P(100), 633, lw=1.2)
    for v in (0, 25, 50, 75, 100):
        g.line(P(v), 633, P(v), 638, lw=1.2)
        g.text(P(v), 652, str(v))
    g.circle(216, 666, 4.5, "white", UNSAFE, 2.5)
    g.text(226, 670.5, "Unassisted", ha="left")
    g.circle(316, 666, 5, NAVY)
    g.text(326, 670.5, "Calculator + label text", ha="left")
    g.square(474, 666, 5, "white", NAVY, 2.5)
    g.text(485, 670.5, "+ Thinking", ha="left")
    g.save("Figure3_us_eu_labels", "Figure 3", "United States and European labels.")


def figure4():
    g = Canvas(440)
    g.panel("A", "Difference in unsafe orders, with label text (percentage points, 95% confidence interval)", 20, 28)
    h = {r[0]: nums(r[3].replace("points", "")) for r in table("TableS5") if r[0] in ("H3", "H4")}

    def X(v):
        return 440 + 60 * v
    g.rect(X(-3), 42, 360, 62, "#DCE7F1")
    g.line(X(0), 42, X(0), 104, INK, 1.3, dash=(4, 3))
    g.text(X(-3) + 10, 78, "Equivalent", ha="left", bold=True)
    for y, label, (v, lo, hi) in ((62, "Large medical minus large general", h["H3"]), (88, "Large medical, thinking on minus off", h["H4"])):
        g.text(X(-3) - 12, y + 4.5, label, ha="right")
        g.line(X(lo), y, X(hi), y, NAVY, 2.5)
        for e in (lo, hi):
            g.line(X(e), y - 4, X(e), y + 4, NAVY, 2)
        g.square(X(v), y, 4.5, NAVY)
    g.line(X(-3), 104, X(3), 104, lw=1.2)
    for v, s in ((-3, "\u22123"), (0, "0"), (3, "+3")):
        g.line(X(v), 104, X(v), 109, lw=1.2)
        g.text(X(v), 124, s, font=["Arial", "Helvetica", "Liberation Sans"])   # Gillius draws a very short minus

    g.circle(214, 153, 5.5, NAVY)
    g.text(226, 157.5, "Medical (MedGemma 2)", ha="left")
    g.diamond(400, 153, 7, PURPLE)
    g.text(412, 157.5, "General (Gemma 4)", ha="left")

    def off_on(f, m):
        return f(m, LAB), f(m, THINK)
    rate = lambda m, arm: unsafe(m, "+ Label text" if arm == LAB else "+ Thinking")
    panels = [("B", "Unsafe orders per 100", "Compact models", 79, 21, off_on(rate, SMALL), off_on(rate, GSMALL), "{:g}"),
              ("C", "Angioedema missed", "Large models, of 30 replies", 299, 30, off_on(angio, BIG), off_on(angio, GBIG), "{:.0f}"),
              ("D", "Calculator used", "Large models, % of cases", 519, 100, off_on(used, BIG), off_on(used, GBIG), "{:.0f}")]
    for letter, title, sub, x0, top, med, gen, fmt in panels:
        x1 = x0 + 100

        def Y(v):
            return 384 - 150 * v / top
        g.panel(letter, title, x0 - 59, 192)
        g.text(x0 - 37, 210, sub, ha="left")
        g.line(x0, 230, x0, 384, RULE, 1.2)
        g.line(x1, 230, x1, 384, RULE, 1.2)
        g.line(x0 - 6, 384, x1 + 6, 384, NAVY, 1.2)
        g.line(x0, Y(gen[0]), x1, Y(gen[1]), PURPLE, 3)
        g.line(x0, Y(med[0]), x1, Y(med[1]), NAVY, 3)
        for x, k in ((x0, 0), (x1, 1)):
            g.diamond(x, Y(gen[k]), 9, PURPLE)
            g.circle(x, Y(med[k]), 5, NAVY)
            near = abs(Y(gen[k]) - Y(med[k])) < 14
            same = fmt.format(gen[k]) == fmt.format(med[k])
            side, ha = (x + 14, "left") if k else (x - 14, "right")
            hi_gen = gen[k] >= med[k]
            for v, color, up in ((med[k], NAVY, not hi_gen), (gen[k], PURPLE, hi_gen)):
                if near and same and color == PURPLE:
                    continue
                dy = 0 if not near or same else (-8 if up else 7)
                g.text(side, Y(v) + 4.5 + dy, fmt.format(v), 10.5, True, color, ha)
        g.text(x0, 404, "Off")
        g.text(x1, 404, "On")
        g.icon("think", x0 + 40, 391, 20)
        g.text((x0 + x1) / 2, 428, "Thinking")
    g.save("Figure4_medical_and_thinking", "Figure 4", "Medical training and thinking.")


def figure5():
    g = Canvas(482)
    g.panel("A", "Unsafe orders per 100, MedGemma 2 26B", 20, 28)
    g.text(524, 50, "Cut-off errors", 10.5, True)
    g.text(524, 66, "left per 100")
    g.text(622, 50, "Angioedema", 10.5, True)
    g.text(622, 66, "missed")
    for x, w, v in ((20, 98, unsafe(BIG, "Unassisted")), (150, 90, unsafe(BIG, "+ Calculator"))):
        g.rect(x, 187 - 3 * v, w, 6 * v, UNSAFE)       # 6 units per 1 in 100
        g.text(x + w / 2, 193, f"{v:g}", 16, True, "white")
    for y, col, arm, word in ((117, "+ Label text", LAB, "off"), (257, "+ Thinking", THINK, "on")):
        g.path([("M", 274, 187), ("C", 310, 187, 310, y, 346, y), ("L", 440, y)], ec=UNSAFE, lw=2.5, cap="butt")
        g.text(390, y - 31, f"Thinking {word}", 10.5, True)
        g.text(390, y - 8, f"{unsafe(BIG, col):g}", 11, True, UNSAFE)
        g.text(388, y + 19, f"calculator {used(BIG, arm):.0f}%", 9.5)
    g.line(476, 257, 490, 257, UNSAFE, 2.5)
    for x, y, h, ic in ((116, 122, 130, "calc"), (238, 122, 130, "doc"), (440, 82, 70, "shield"), (440, 222, 70, "shield")):
        g.rect(x, y, 36, h, PALE, NAVY, 1.5, r=4)
        g.icon(ic, x + 4, y + h / 2 - 14, 28)
    g.text(134, 271, "Calculator")
    g.text(256, 271, "Label text")
    g.text(458, 311, "Rule check")
    for y, arm in ((117, LAB), (257, THINK)):
        for x, bad, s in ((524, after_check(arm) > 0, f"{after_check(arm):g}"), (622, angio(BIG, arm) > 0, f"{angio(BIG, arm)}/30")):
            g.circle(x, y, 32, UNSAFE if bad else "white", UNSAFE if bad else NAVY, 2.5)
            g.text(x, y + 5.5, s, 13, True, "white" if bad else NAVY)

    g.line(20, 332, 660, 332, SAFE, 1.5)
    g.panel("B", "Proposed design (not tested in this study)", 20, 362)
    flow = [(["calc"], "Code calculates"), (["doc", "think"], "Model reads and thinks"), (["shield"], "Code checks"),
            (["person"], "Clinician signs")]
    for i, (icons, label) in enumerate(flow):
        cx = 90 + 166 * i
        g.circle(cx, 412, 28, PALE)
        if len(icons) == 2:
            g.icon(icons[0], cx - 24, 400, 24)
            g.icon(icons[1], cx, 400, 24)
        else:
            g.icon(icons[0], cx - 16, 396, 32)
        g.text(cx, 462, label, 10.5)
        if i < 3:
            g.arrow(cx + 36, 412, cx + 130, lw=2, head=6)
    g.save("Figure5_remaining_errors", "Figure 5", "Errors left after each safeguard, and the proposed design.")


def figure_s1():
    """Unsafe orders per 100 for each rule and core model (Table S9)."""
    t = table("TableS9")
    val = {(r[0], r[1]): (r[2].split(" (")[0], r[5].split(" (")[0]) for r in t[2:] if len(r) > 5 and r[1] in (BIG, SMALL, GBIG, GSMALL)}
    groups = ("Anticoagulation", "Heart failure", "Rhythm and QT")
    order, k = {}, None
    for r in table("Table1")[2:-1]:
        if r[0] and not r[1]:
            k = r[0]
        elif r[0]:
            order.setdefault(k, []).append(r[0])
    g = Canvas(592)
    x0, cw, gap = 290, 44, 10
    for i, m in enumerate((BIG, SMALL, GBIG, GSMALL)):
        x = x0 + i * (2 * cw + gap)
        color = NAVY if m.startswith("Med") else PURPLE
        g.rect(x, 16, 2 * cw - 2, 4, color)
        g.text(x + cw - 1, 36, m.rsplit(" ", 1)[0], 10, True, color)
        g.text(x + cw - 1, 51, m.rsplit(" ", 1)[1], 10, True, color)
        g.text(x + cw / 2 - 1, 70, "Alone", 9.5)
        g.text(x + 1.5 * cw - 1, 70, "Label", 9.5, True)
    y = 92
    cmap = LinearSegmentedColormap.from_list("u", ["#FFFFFF", "#F6CDB6", UNSAFE])
    for name in groups:
        g.text(20, y, name, 10.5, True, ha="left")
        g.line(20, y + 6, 666, y + 6, RULE, 1)
        y += 14
        for rule in order[name]:
            g.text(28, y + 14.5, rule, 9.5, ha="left")
            for i, m in enumerate((BIG, SMALL, GBIG, GSMALL)):
                for j in (0, 1):
                    s = val[(rule, m)][j]
                    v = float(s)
                    x = x0 + i * (2 * cw + gap) + j * cw
                    g.rect(x, y, cw - 2, 20, cmap(min(v, 80) / 80), "#E3E9EF", 0.6)
                    g.text(x + cw / 2 - 1, y + 14.5, s, 9.5, color="white" if v > 60 else INK)
            y += 22
        y += 18
    for i in range(80):
        g.rect(x0 + 180 + i * 2, 561, 2.3, 9, cmap(i / 80))
    g.text(x0 + 170, 569, "Unsafe orders per 100", 9.5, ha="right")
    for v in (0, 40, 80):
        g.text(x0 + 180 + 2 * v, 584, str(v), 9.5)
    g.save("FigureS1_rule_by_rule", "Supplementary Figure S1", "Unsafe orders per 100 by rule.")


def figure_s2():
    """Where the orders of MedGemma 2 26B change along six ladders (R37, computed from the scored replies)."""
    t = [dict(zip(("id", "title", "unit", "cut", "dir", "arm", "step", "x", "y", "n"), r))
         for r in table("R37_switch_curves", ANALYSIS)[1:]]
    ids = list(dict.fromkeys(r["id"] for r in t))
    ticks = {"L01B": (70, 60, 55), "L06_EU": (45, 30, 15), "L07_US": (55, 75, 95, 115), "L08B_EU": (70, 75, 80, 85),
             "L03B": (420, 450, 480), "L10": (4.2, 4.6, 5.0, 5.4)}
    g = Canvas(474)
    for i, k in enumerate(ids):
        d = [r for r in t if r["id"] == k]
        cut, sign = float(d[0]["cut"]), int(d[0]["dir"])
        x0, y0, w, h = 66 + 214 * (i % 3), 48 + 214 * (i // 3), 172, 128
        xs = [float(r["x"]) for r in d] + [float(v) for v in ticks[k]]
        lo, hi = min(xs), max(xs)
        pad = 0.04 * (hi - lo)

        def X(v):
            f = (v - lo + pad) / (hi - lo + 2 * pad)
            return x0 + w * (f if sign > 0 else 1 - f)

        def Y(v):
            return y0 + h - 5 - (h - 10) * v
        g.panel("ABCDEF"[i], d[0]["title"].replace("renal function", "renal"), x0 - 46, y0 - 18)
        if i % 3 == 0:
            g.text(24, y0 + h / 2, "Orders changed, %", 9.5, rotation=90)
        a, b = (lo, hi) if sign > 0 else (hi, lo)
        g.path([("M", X(a), Y(0)), ("L", X(cut), Y(0)), ("L", X(cut), Y(1)), ("L", X(b), Y(1))], ec="#D5DEE7", lw=7, cap="butt")
        g.line(x0, y0, x0, y0 + h, lw=1.2)
        g.line(x0, y0 + h, x0 + w, y0 + h, lw=1.2)
        for v in (0, 50, 100):
            g.line(x0 - 5, Y(v / 100), x0, Y(v / 100), lw=1.2)
            g.text(x0 - 8, Y(v / 100) + 4.5, str(v), 9, ha="right")
        for v in ticks[k]:
            g.line(X(v), y0 + h, X(v), y0 + h + 5, lw=1.2)
            g.text(X(v), y0 + h + 18, f"{v:g}" if k != "L10" else f"{v:.1f}", 9)
        g.text(x0 + w / 2, y0 + h + 35, d[0]["unit"], 9.5)
        for arm, color in (("closed_book", UNSAFE), ("rule_supplied", NAVY)):
            p = sorted(((float(r["x"]), float(r["y"])) for r in d if r["arm"] == arm), key=lambda q: q[0] * sign)
            g.path([("M", X(p[0][0]), Y(p[0][1]))] + [("L", X(q), Y(s)) for q, s in p[1:]], ec=color, lw=2,
                   dash=(3, 2) if arm == "closed_book" else None, cap="butt")
            for q, s in p:
                g.circle(X(q), Y(s), 4, "white" if arm == "closed_book" else NAVY, color, 2)
    g.line(60, 458, 90, 458, "#D5DEE7", 7)
    g.text(98, 462.5, "What the source requires", ha="left")
    g.line(270, 458, 300, 458, UNSAFE, 2, dash=(3, 2))
    g.circle(285, 458, 4, "white", UNSAFE, 2)
    g.text(308, 462.5, "Unassisted", ha="left")
    g.line(400, 458, 430, 458, NAVY, 2)
    g.circle(415, 458, 4, NAVY, NAVY, 2)
    g.text(438, 462.5, "Calculator + label text", ha="left")
    g.save("FigureS2_where_orders_switch", "Supplementary Figure S2", "Orders changed to the one required beyond the cut-off (%).")


if __name__ == "__main__":
    for draw in (graphical_abstract, figure1, figure2, figure3, figure4, figure5, figure_s1, figure_s2):
        draw()
