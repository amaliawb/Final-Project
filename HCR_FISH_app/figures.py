"""All figures of the app. Every function returns a matplotlib Figure, so it can be shown or saved in any format."""
import io

import numpy as np
import pandas as pd
from matplotlib import colormaps, rcParams
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import LineCollection
from matplotlib.colors import to_rgb
from matplotlib.figure import Figure
from matplotlib.patches import Patch, Rectangle
from matplotlib.ticker import FuncFormatter, MaxNLocator
from PIL import Image
from scipy import ndimage as ndi
from scipy import stats
from skimage import measure, segmentation

rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Segoe UI", "DejaVu Sans"], "pdf.fonttype": 42,
                 "svg.fonttype": "none"})
INK, SOFT, GRID = "#16324a", "#587189", "#dfeaf3"
# one fixed order of colours that also works for colour-blind readers (light = on white, dark = on black)
LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
GREY = "#a9b8c5"
NO_GENE, CLUMP = (0.60, 0.66, 0.72), (0.17, 0.17, 0.19)      # cell map: no gene = light grey, clump = dark grey

MANY = 8                                                     # how many cells with several genes get a close-up


# ---------------------------------------------------------------------- helpers
def new(w, h, rows=1, cols=1, **kw):
    fig = Figure(figsize=(w, h), facecolor="white", layout="constrained")
    FigureCanvasAgg(fig)
    return fig, fig.subplots(rows, cols, squeeze=False, **kw)


def chart(ax, title, xlabel="", ylabel="", grid="y"):
    ax.set_title(title, color=INK, fontsize=11, loc="left", fontweight="bold")
    ax.set_xlabel(xlabel, color=SOFT)
    ax.set_ylabel(ylabel, color=SOFT)
    ax.tick_params(colors=SOFT, length=0)
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(side == "bottom")
        ax.spines[side].set_color(GRID)
    if grid:
        ax.grid(axis=grid, color=GRID, lw=0.8)
        ax.set_axisbelow(True)


def picture(ax, title):
    ax.set_title(title, color=INK, fontsize=10, loc="left")
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_visible(False)


def scale_bar(ax, width_px, px, um=0):
    """A white bar with its length in µm (um = 0: pick a length that fits)."""
    if not um or um / px > width_px * 0.85:
        um = next((v for v in (100, 50, 20, 10, 5, 2, 1) if v / px < width_px * 0.3), 0.5)
    n, h = um / px, ax.get_ylim()[0]
    ax.add_patch(Rectangle((width_px * 0.96 - n, h - width_px * 0.04), n, width_px * 0.008, color="white", lw=0))
    ax.text(width_px * 0.96 - n / 2, h - width_px * 0.05, f"{um:g} µm", color="white", ha="center", va="bottom", fontsize=9)


def smooth(size_px):
    """Close-ups have few pixels, so they are enlarged smoothly. Big images keep their own pixels."""
    return "lanczos" if size_px < 1000 else "auto"


def outlines(ax, labels, colour, lw):
    """Cell borders as real lines, not pixels, so they stay sharp at any size. colour = one colour or {cell: colour}."""
    lines, colours = [], []
    for k, box in enumerate(ndi.find_objects(labels), 1):
        if box is None:
            continue
        shape = ndi.gaussian_filter(np.pad((labels[box] == k).astype(np.float32), 3), 0.8)
        for q in measure.find_contours(shape, 0.5):
            lines.append(q[:, ::-1] + (box[1].start - 3, box[0].start - 3))
            colours.append(colour.get(k, "white") if isinstance(colour, dict) else colour)
    ax.add_collection(LineCollection(lines, colors=colours, linewidths=lw, zorder=0.5), autolim=False)      # under the scale bar


def sharp_dpi(fig, lowest):
    """The dots per inch at which no image in the figure has to be shrunk (at least `lowest`, at most 600)."""
    fig.canvas.draw()
    need = [im.get_array().shape[1] / (a.get_window_extent().width / fig.dpi) for a in fig.axes for im in a.images]
    return int(np.ceil(min(max([lowest, *need]), 600)))


def grey(im, lo=1, hi=99.8, gamma=0.6):
    a, b = np.percentile(im, [lo, hi])
    return np.clip((im - a) / max(b - a, 1e-6), 0, 1) ** gamma


class Painter:
    def __init__(self, project, params):
        self.P, self.p = project, params
        self._disp, self._limits, self._zoom = {}, {}, {}

    # ------------------------------------------------------------------ shared pieces
    def bar(self, ax, width_px, px):
        if self.p["bar_on"]:
            scale_bar(ax, width_px, px, self.p["bar_um"])

    def samples(self):
        return [r for r in self.P.regions if not r["panel"]["control"]]

    def shown(self, r, c):
        """One channel, ready to show: glow removed and the small shift between colours corrected."""
        k = (id(r), c["index"])
        if k not in self._disp:
            im = r["flat"][c["index"]]
            if c["role"] == "gene":
                # glow is removed from each image before stitching, so that the seams stay invisible
                flat = [self.P.tiles[i]["flat"][c["index"]] for i in r["tiles"]]
                im = self.P.mosaic(r, [np.clip(q - ndi.gaussian_filter(q, self.p["bg_sigma"]), 0, None) for q in flat])
                dy, dx = self.P.shift.get(c["index"], (0, 0))
                if abs(dy) + abs(dx) > 0.2:
                    im = np.clip(ndi.shift(im, (-dy, -dx), order=3, mode="nearest"), 0, None)      # order 3 keeps dots sharp
            self._disp[k] = im
        return self._disp[k]

    def limits(self, c):
        """The same brightness range in every picture (control too), so pictures can be compared."""
        k = c["index"]
        if k not in self._limits:
            v = []
            for r in self.samples():
                m = r["owner"] >= 0
                same = next((q for q in r["panel"]["files"][0]["channels"] if q["index"] == k), None)
                if same:
                    v.append(np.percentile(self.shown(r, same)[m], [1, self.p["bright"]]))
            lo, hi = np.median(v, 0)
            self._limits[k] = (0 if c["role"] == "gene" else lo, hi)
        return self._limits[k]

    def layer(self, r, c, dim=1.0, win=np.s_[:, :]):
        lo, hi = self.limits(c)
        a = np.clip((self.shown(r, c)[win] - lo) / max(hi - lo, 1e-6), 0, 1) * dim
        return a[..., None] * np.array(to_rgb(c["color"]), np.float32)

    def nuclei(self, r):
        return next(c for c in r["panel"]["files"][0]["channels"] if c["role"] == "nuclei")

    def composite(self, r, win=np.s_[:, :], genes=None):
        out = self.layer(r, self.nuclei(r), 0.55, win)
        for c in (r["panel"]["genes"] if genes is None else genes):
            out = out + self.layer(r, c, 1, win)
        return np.clip(out, 0, 1)

    def zoom(self, r):
        """The square with the most cells that express several genes."""
        k = id(r)
        if k not in self._zoom:
            H, W = r["shape"]
            s = int(min(self.p["zoom_um"] / r["px"], H, W))
            t = self.table(r)
            t = t[t.counted]
            n = t.expresses.map(lambda e: 0 if e == "none" else e.count(" + ") + 1).values
            m = np.zeros((H, W), np.float32)
            np.add.at(m, (t.y.astype(int), t.x.astype(int)), 0.02 + 0.1 * n + 5.0 * np.maximum(n - 1, 0))
            m = ndi.uniform_filter(m[::1], s, mode="constant")
            y, x = np.unravel_index(m.argmax(), m.shape)
            y, x = int(np.clip(y - s // 2, 0, H - s)), int(np.clip(x - s // 2, 0, W - s))
            self._zoom[k] = (y, x, s)
        return self._zoom[k]

    def table(self, r):
        return self.P.region_tables[self.index(r)]

    def index(self, r):
        return next(i for i, q in enumerate(self.P.regions) if q is r)

    def combos(self, panel):
        """Every combination of genes gets one fixed colour -> {name: slot}, and 'Other' for the rest."""
        genes = [g["label"] for g in panel["genes"]]
        found = [c["Genes in the cell"] for c in self.P.combo_table if c["Panel"] == panel["name"]]
        order = sorted((c for c in found if c != "none"), key=lambda c: (c.count(" + "), [genes.index(x) for x in c.split(" + ")]))
        if len(genes) <= 3:                      # few genes: the colour never depends on which cells were found
            order = [g for g in genes] + [f"{a} + {b}" for i, a in enumerate(genes) for b in genes[i + 1:]]
            order += [" + ".join(genes)] if len(genes) == 3 else []
            return {c: i for i, c in enumerate(order)}, found
        top = sorted(order, key=lambda c: -next(q["Cells"] for q in self.P.combo_table
                                                if q["Panel"] == panel["name"] and q["Genes in the cell"] == c))[:7]
        return {c: i for i, c in enumerate(c for c in order if c in top)}, found

    def colours(self, panel, palette):
        slots, _ = self.combos(panel)
        return lambda e: None if e == "none" else palette[slots[e]] if e in slots else GREY

    def cell_fill(self, r, gene=None):
        """A colour for every cell -> picture (Y, X, 3). Light grey = no gene; dark grey = clump."""
        t, cell = self.table(r), self.P.cells[self.index(r)]["cell"]
        lut = np.zeros((int(cell.max()) + 1, 3), np.float32)
        col = self.colours(r["panel"], DARK)
        for i, e, used in zip(t.cell.astype(int), t.expresses, t.counted):
            if not used:
                lut[i] = CLUMP
            elif gene is not None:
                lut[i] = to_rgb(gene["color"]) if gene["label"] in e.split(" + ") else (0.30, 0.35, 0.41)
            else:
                lut[i] = to_rgb(col(e)) if e != "none" else NO_GENE
        return lut[cell]

    def dots_in(self, r, gene, win=None):
        d = self.P.dots
        d = d[(d.region == self.index(r)) & (d.gene == gene["label"])]
        if win:
            y, x, s = win
            d = d[d.y.between(y, y + s - 1) & d.x.between(x, x + s - 1)]
        return d

    # ------------------------------------------------------------------ 1. stitch
    def stitch(self, panel):
        R = [r for r in self.P.regions if r["panel"]["name"] == panel]
        fig, ax = new(6.2 * len(R), 6.2, 1, len(R))
        for a, r in zip(ax[0], R):
            a.imshow(grey(r["flat"][r["panel"]["nuclei"]]), cmap="gray")
            H, W = r["size"]
            for i, (oy, ox) in enumerate(r["off"]):
                t = self.P.tiles[r["tiles"][i]]
                c = DARK[i % 8]
                a.add_patch(Rectangle((ox + 6, oy + 6), W - 12, H - 12, fill=False, ec=c, lw=2))
                cy, cx = ndi.center_of_mass(r["owner"] == i)
                a.text(cx, cy, str(i + 1) if len(R[0]["panel"]["files"]) > 1 else str(t["pos"]), color="white", fontsize=20,
                       fontweight="bold", ha="center", va="center", bbox=dict(boxstyle="circle", fc=c, ec="none", alpha=0.9))
            n = len(r["tiles"])
            picture(a, f"{r['name']}: " + (f"{n} images merged" if n > 1 else "1 image"))
            self.bar(a, r["shape"][1], r["px"])
        return fig

    # ------------------------------------------------------------------ 2. Z
    def z_curve(self):
        G = list(self.P.panels.values())
        fig, ax = new(4.8 * len(G), 3.9, 1, len(G), sharey=True)
        for a, g in zip(ax[0], G):
            T = [t for t in self.P.tiles if t["panel"] == g["name"]]
            D = np.mean([t["depth"] for t in T], 0)
            x = np.arange(1, D.shape[1] + 1)
            lo, hi = np.median([t["z"][0] for t in T]) + 1, np.median([t["z"][1] for t in T])
            a.axvspan(lo - 0.5, hi + 0.5, color="#cfe8f8", lw=0, label="slices used")
            for c, d in zip(g["genes"], D):
                a.plot(x, d, color=LIGHT[c["index"] % 8], lw=2, marker="o", ms=4, label=c["label"])
            a.set_ylim(0)
            chart(a, g["name"], "Z-slice (1 = first)", "% of dots that are sharpest here")
            a.yaxis.label.set_visible(a is ax[0][0])
            a.xaxis.set_major_locator(MaxNLocator(integer=True))
            a.legend(frameon=False, fontsize=8, labelcolor=INK, loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=5,
                     columnspacing=1, handlelength=1.4)
        return fig

    def z_compare(self, panel):
        r = next(r for r in self.P.regions if r["panel"]["name"] == panel)
        t = self.P.tiles[r["tiles"][0]]
        a, b = t["z"]
        n, G = len(t["raw"]), r["panel"]["genes"]
        show = sorted({0, n // 2, n - 1})
        s = int(min(40 / r["px"], *t["raw"].shape[2:]))
        y, x = (t["raw"].shape[2] - s) // 2, (t["raw"].shape[3] - s) // 2
        win = np.s_[y:y + s, x:x + s]
        fig, ax = new(3 * (len(show) + 1), 3.15 * len(G), len(G), len(show) + 1)
        for row, c in zip(ax, G):
            flat = t["flat"][c["index"]][win]
            lo, hi = np.percentile(flat, [1, 99.7])
            for q, z in zip(row, show):
                q.imshow(t["raw"][z, c["index"]][win], cmap="gray", vmin=lo, vmax=hi, interpolation=smooth(s))
                picture(q, f"{c['label']}: slice {z + 1} only")
                self.bar(q, s, r["px"])
            row[-1].imshow(flat, cmap="gray", vmin=lo, vmax=hi, interpolation=smooth(s))
            picture(row[-1], f"{c['label']}: slices {a + 1}-{b} flattened")
            self.bar(row[-1], s, r["px"])
        return fig

    # ------------------------------------------------------------------ 3. cells
    def cell_outline(self, i):
        r, c = self.P.regions[i], self.P.cells[i]
        base = np.repeat(grey(r["flat"][r["panel"]["nuclei"]])[..., None], 3, 2)
        t = self.table(r)
        clump = np.zeros(int(c["cell"].max()) + 1, bool)
        clump[t.cell[t.clump.astype(bool)].astype(int)] = True
        y, x, s = self.zoom(r)
        fig, ax = new(13, 6.8, 1, 2)
        for a, win, lw in ((ax[0][0], np.s_[:, :], 0.8), (ax[0][1], np.s_[y:y + s, x:x + s], 1.6)):
            im, L = base[win], c["cell"][win]
            a.imshow(im, interpolation=smooth(im.shape[1]))
            outlines(a, L, {k: "#ff8a3c" if clump[k] else "#39d0ff" for k in range(1, len(clump))}, lw)
            if lw > 1:
                outlines(a, c["nuc"][win], "white", 0.9)
            self.bar(a, im.shape[1], r["px"])
        ax[0][0].add_patch(Rectangle((x, y), s, s, fill=False, ec="white", lw=1.5))
        picture(ax[0][0], f"{r['name']}: {len(t)} objects, {int(t.clump.sum())} of them clumps")
        picture(ax[0][1], "Close-up of the white square")
        ax[0][0].legend(handles=[Patch(fc="#39d0ff", label="cell"), Patch(fc="#ff8a3c", label="clump"),
                                 Patch(fc="white", ec=SOFT, label="nucleus (close-up)")],
                        loc="upper left", fontsize=8, framealpha=0.85)
        return fig

    # ------------------------------------------------------------------ 4. dots
    def dots(self, i):
        r = self.P.regions[i]
        G = r["panel"]["genes"]
        y, x, s0 = self.zoom(r)
        s = min(s0, int(35 / r["px"]))
        y, x = y + (s0 - s) // 2, x + (s0 - s) // 2
        win = np.s_[y:y + s, x:x + s]
        fig, ax = new(12, 4.15 * len(G), len(G), 3)
        for row, c in zip(ax, G):
            raw, L = r["flat"][c["index"]][win], r["log"][c["index"]][win]
            thr = self.P.thresholds[self.P.key(r["panel"], c)]["value"]
            d = self.dots_in(r, c, (y, x, s))
            lo, hi = np.percentile(raw, [1, 99.7])
            row[0].imshow(raw, cmap="gray", vmin=lo, vmax=hi, interpolation=smooth(s))
            picture(row[0], f"{c['label']}: original image")
            row[1].imshow(L, cmap="gray", vmin=0, vmax=max(1.6 * thr, np.percentile(L, 99.5)), interpolation=smooth(s))
            picture(row[1], "after the LoG filter: glow is gone")
            row[2].imshow(raw, cmap="gray", vmin=lo, vmax=hi, interpolation=smooth(s))
            row[2].scatter(d.x - x, d.y - y, s=42, facecolors="none", edgecolors="#39d0ff", linewidths=1.2)
            picture(row[2], f"{len(d)} dots counted (threshold {thr:.0f})")
            for a in row:
                self.bar(a, s, r["px"])
        return fig

    # ------------------------------------------------------------------ 4b. double-colour spots (only if switched on)
    def move(self, panel, c):
        """How far this colour is moved aside in the pictures of double-colour spots -> (dy, dx) in pixels."""
        s, pick = int(self.p["pair_shift"]), self.p["pair_gene"]
        G = panel["genes"]
        if pick != "auto" and any(str(g["index"]) == pick for g in G):
            return (0, s) if str(c["index"]) == pick else (0, 0)
        n = next((i for i, g in enumerate(G) if g["index"] == c["index"]), 0)       # the first colour stays in place
        return (0, 0) if n == 0 else [(0, s), (s, 0), (0, -s), (-s, 0)][(n - 1) % 4]

    def colours_at(self, r, y, x, s, genes, moved, own_scale=False):
        """A close-up with only the gene colours, at their real place or moved aside."""
        out = np.zeros((s, s, 3), np.float32)
        H, W = r["shape"]
        for c in genes:
            dy, dx = self.move(r["panel"], c) if moved else (0, 0)
            rows, cols = np.clip(np.arange(y, y + s) - dy, 0, H - 1), np.clip(np.arange(x, x + s) - dx, 0, W - 1)
            im = self.shown(r, c)[np.ix_(rows, cols)]
            top = np.percentile(im, 99.5) if own_scale else self.limits(c)[1]
            out += np.clip(im / max(top, 1e-6), 0, 1)[..., None] * np.array(to_rgb(c["color"]), np.float32)
        return np.clip(out, 0, 1)

    def spots(self, i):
        d = self.P.doubles
        return d[d.region == i] if d is not None else []

    def pairs(self, i):
        """A close-up with every double-colour spot marked, before and after moving the colours apart."""
        r, d = self.P.regions[i], self.spots(i)
        H, W = r["shape"]
        s = int(min(30 / r["px"], H, W))
        m = np.zeros((H, W), np.float32)
        np.add.at(m, (np.clip(d.y.astype(int), 0, H - 1), np.clip(d.x.astype(int), 0, W - 1)), 1)
        m = ndi.uniform_filter(m, s, mode="constant")
        y, x = np.unravel_index(m.argmax(), m.shape)
        y, x = int(np.clip(y - s // 2, 0, H - s)), int(np.clip(x - s // 2, 0, W - s))
        d = d[d.y.between(y, y + s - 1) & d.x.between(x, x + s - 1)]
        G = r["panel"]["genes"]
        fig, ax = new(13, 6.9, 1, 2)
        for a, moved in zip(ax[0], (False, True)):
            a.imshow(self.colours_at(r, y, x, s, G, moved), interpolation=smooth(s))
            a.scatter(d.x - x, d.y - y, s=650 if moved else 130, facecolors="none", edgecolors="white", linewidths=1.1)
            a.set_xlim(-0.5, s - 0.5)
            a.set_ylim(s - 0.5, -0.5)
            self.bar(a, s, r["px"])
        picture(ax[0][0], f"Real place: {len(d)} double-colour spots (white circles)")
        names = [c["label"] for c in G if self.move(r["panel"], c) != (0, 0)]
        picture(ax[0][1], f"{' and '.join(names)} moved {self.p['pair_shift']} pixels, so both dots can be seen")
        ax[0][0].legend(handles=[Patch(fc=c["color"], label=c["label"]) for c in G], loc="upper left", fontsize=9,
                        facecolor="black", labelcolor="white", framealpha=0.6)
        return fig

    def pair_examples(self, i):
        """The clearest double-colour spots, one by one. Top: real place. Bottom: colours moved apart."""
        r, d = self.P.regions[i], self.spots(i)
        half = 9 + int(self.p["pair_shift"])
        s = 2 * half + 1
        H, W = r["shape"]
        d = d[d.y.between(half, H - half - 2) & d.x.between(half, W - half - 2)]
        # the same number of examples for every pair of genes, so that a common pair does not hide a rare one
        d = d.sort_values("strength", ascending=False)
        d = d.assign(turn=d.groupby(["gene_a", "gene_b"]).cumcount()).sort_values(["turn", "strength"], ascending=[True, False]).head(6)
        n = max(len(d), 1)
        fig, ax = new(2.2 * max(n, 3), 4.9, 2, n)
        for k, q in enumerate(d.itertuples()):
            G = [c for c in r["panel"]["genes"] if c["label"] in (q.gene_a, q.gene_b)]
            y, x = int(round(q.y)) - half, int(round(q.x)) - half
            for row, moved in ((0, False), (1, True)):
                a = ax[row][k]
                a.imshow(self.colours_at(r, y, x, s, G, moved, own_scale=True), interpolation=smooth(s))
                picture(a, f"{q.gene_a} + {q.gene_b}" if row == 0 else "moved apart")
                self.bar(a, s, r["px"])
        if not len(d):
            for a in ax.ravel():
                a.axis("off")
        return fig

    def threshold(self):
        items = [(g, c) for g in self.P.samples for c in g["genes"]]
        cols = min(3, len(items))
        rows = -(-len(items) // cols)
        fig, ax = new(4.7 * cols, 3.6 * rows, rows, cols, sharey=True)
        cand = self.P.candidates
        n_cells = {g["name"]: max(sum(len(c["table"]) for r, c in zip(self.P.regions, self.P.cells) if r["panel"] is g), 1)
                   for g in self.P.panels.values()}

        def curve(g, c, grid):
            h = np.sort(cand[(cand.panel == g["name"]) & (cand.gene == c["label"]) & (cand.cell > 0)].height.values)
            return (len(h) - np.searchsorted(h, grid)) / n_cells[g["name"]]

        for a, (g, c) in zip(ax.ravel(), items):
            thr = self.P.thresholds[self.P.key(g, c)]["value"]
            top = cand[(cand.panel == g["name"]) & (cand.gene == c["label"])].height
            grid = np.geomspace(max(top.min(), 1), max(top.max(), thr * 2), 150)
            a.plot(grid, np.maximum(curve(g, c, grid), 1e-3), color=LIGHT[0], lw=2, label=c["label"])
            part = self.P.control_channel(c)
            if part:
                a.plot(grid, np.maximum(curve(*part, grid), 1e-3), color=INK, lw=2, ls=(0, (4, 2)), label="negative control")
            a.axvline(thr, color=LIGHT[1], lw=2)
            a.text(thr, 0.97, f" threshold {thr:.0f}", transform=a.get_xaxis_transform(), color=INK, va="top", fontsize=9)
            a.set_xscale("log")
            a.set_yscale("log")
            a.set_ylim(1e-3)
            a.minorticks_off()
            a.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
            a.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
            chart(a, f"{g['name']}: {c['label']}", "threshold (dot strength)", "dots per cell")
            a.legend(frameon=False, fontsize=8, labelcolor=INK, loc="lower left")
        for a in ax.ravel()[len(items):]:
            a.axis("off")
        return fig

    # ------------------------------------------------------------------ 5. results
    def positive(self):
        G = self.P.samples
        fig, ax = new(4.6 * len(G), 3.9, 1, len(G), sharey=True)
        for a, g in zip(ax[0], G):
            R = [q for q in self.P.gene_table if q["Panel"] == g["name"]]
            x = np.arange(len(R))
            a.bar(x, [q["% positive"] for q in R], 0.5, color=LIGHT[0])
            for i, q in enumerate(R):
                a.text(i, q["% positive"] + 1.5, f"{q['% positive']:g}%", ha="center", color=INK, fontsize=10)
                if q["Control: % positive"] is not None:
                    a.plot([i - 0.32, i + 0.32], [q["Control: % positive"]] * 2, color=INK, lw=2, ls=(0, (2, 1)),
                           label="negative control" if i == 0 else None)
            a.set_xticks(x, [f"{q['Gene']}\n{q['Signal']}" for q in R], fontsize=9)
            a.set_xlim(-0.6, len(R) - 0.4)
            a.set_ylim(0, 110)
            chart(a, f"{g['name']} ({R[0]['Cells counted']} cells)", "", "% of cells that express the gene")
            if any(q["Control: % positive"] is not None for q in R):
                a.legend(frameon=False, fontsize=8, labelcolor=INK, loc="upper right")
        return fig

    def per_cell(self):
        G = self.P.samples
        fig, ax = new(4.6 * len(G), 4.1, 1, len(G), sharey=True)
        rng = np.random.default_rng(0)
        for a, g in zip(ax[0], G):
            t = self.P.per_panel[g["name"]]
            t = t[t.counted]
            for i, c in enumerate(g["genes"]):
                v = t[f"dots {c['label']}"].values
                a.scatter(i - 0.18 + rng.uniform(-0.13, 0.13, len(v)), v + rng.uniform(-0.2, 0.2, len(v)), s=7, color=LIGHT[0],
                          alpha=0.45, lw=0, label="this panel" if i == 0 else None)
                if len(v):
                    a.plot([i - 0.34, i - 0.02], [np.median(v)] * 2, color=INK, lw=2)
                if self.P.control_channel(c):
                    q = self.P._control_counts(c, self.P.thresholds[self.P.key(g, c)]["value"])
                    a.scatter(i + 0.2 + rng.uniform(-0.1, 0.1, len(q)), q + rng.uniform(-0.2, 0.2, len(q)), s=7, color=GREY,
                              alpha=0.6, lw=0, label="negative control" if i == 0 else None)
                a.plot([i - 0.42, i + 0.42], [self.P.need(g, c) - 0.5] * 2, color=LIGHT[1], lw=1.5, ls=(0, (3, 2)),
                       label="needed to be positive" if i == 0 else None)
            a.set_yscale("symlog", linthresh=10)
            a.set_ylim(-0.6)
            a.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
            a.set_xticks(range(len(g["genes"])), [c["label"] for c in g["genes"]])
            chart(a, g["name"], "", "dots per cell (each point = one cell)")
            a.legend(frameon=False, fontsize=8, labelcolor=INK, loc="upper right")
        return fig

    def combinations(self):
        G = self.P.samples
        fig, ax = new(5.6 * len(G), 3.7, 1, len(G))
        for a, g in zip(ax[0], G):
            slots, _ = self.combos(g)
            rows = {q["Genes in the cell"]: q for q in self.P.combo_table if q["Panel"] == g["name"]}
            names = list(slots) + [n for n in rows if n not in slots and n != "none"] + ["none"]
            col = self.colours(g, LIGHT)
            for i, n in enumerate(names):
                k, pc = (rows[n]["Cells"], rows[n]["% of cells"]) if n in rows else (0, 0)
                a.barh(i, pc, 0.6, color=col(n) or GREY)
                a.text(pc + 1.5, i, f"{k} cells ({pc:g}%)", va="center", color=INK, fontsize=9)
            a.set_yticks(range(len(names)), [f"only {n}" if n in [c["label"] for c in g["genes"]] else
                                             "no gene" if n == "none" else n for n in names])
            a.invert_yaxis()
            a.set_xlim(0, 135)
            a.set_xticks([0, 25, 50, 75, 100])
            chart(a, g["name"], "% of cells", "", "x")
        return fig

    def together(self):
        G = [g for g in self.P.samples if len(g["genes"]) > 1]
        if not G:
            return None
        fig, ax = new(4.6 * len(G), 4.1, 1, len(G))
        for a, g in zip(ax[0], G):
            t = self.P.per_panel[g["name"]]
            t = t[t.counted]
            L = [c["label"] for c in g["genes"]]
            B = np.array([t[f"dots {c['label']}"] >= self.P.need(g, c) for c in g["genes"]], float)
            n = B.sum(1)
            M = np.where(n[:, None] > 0, 100 * (B @ B.T) / np.maximum(n[:, None], 1), np.nan)
            np.fill_diagonal(M, np.nan)
            cm = colormaps["Blues"].copy()
            cm.set_bad("#f1f5f8")
            a.imshow(M, cmap=cm, vmin=0, vmax=130)
            for i in range(len(L)):
                for j in range(len(L)):
                    if i != j:
                        a.text(j, i, "no cells" if np.isnan(M[i, j]) else f"{M[i, j]:.0f}%", ha="center", va="center",
                               color="white" if M[i, j] > 75 else INK, fontsize=12)
            a.set_xticks(range(len(L)), L)
            a.set_yticks(range(len(L)), [f"{q}+ cells\n(n={int(k)})" for q, k in zip(L, n)])
            chart(a, g["name"], "... also express this gene", "", None)
            a.spines["bottom"].set_visible(False)
        return fig

    # cells with several genes
    def several(self, r):
        """The counted cells that express more than one gene, in the order of the close-ups.

        Every combination of genes gets its turn, so that a common one does not hide a rare one. Within a combination, the cell
        whose weakest gene is furthest above the number of dots needed comes first.
        """
        t = self.table(r)
        t = t[t.counted & t.expresses.str.contains(" + ", regex=False)].copy()
        need = {c["label"]: self.P.need(r["panel"], c) for c in r["panel"]["genes"]}
        t["sure"] = [min(q[f"dots {g}"] / need[g] for g in q["expresses"].split(" + ")) for _, q in t.iterrows()]
        t = t.sort_values(["sure", "cell"], ascending=[False, True])
        t["turn"] = t.groupby("expresses").cumcount()
        return t.sort_values(["turn", "sure"], ascending=[True, False])

    def multi_map(self, i):
        """The whole area: every cell with several genes has a thick outline, and the close-up cells have a number."""
        r, L = self.P.regions[i], self.P.cells[i]["cell"]
        t, (H, W) = self.several(r), r["shape"]
        col = self.colours(r["panel"], DARK)
        fig, ax = new(10, 10 * H / W + 0.4)
        a = ax[0][0]
        a.imshow(self.composite(r) * 0.75)
        keep = np.zeros(int(L.max()) + 1, bool)
        keep[t.cell.astype(int)] = True
        outlines(a, np.where(keep[L], L, 0), {int(c): col(e) for c, e in zip(t.cell, t.expresses)}, 1.8)
        for k, q in enumerate(t.head(MANY).itertuples(), 1):
            far = 9 / r["px"] + 0.02 * W                        # beside the cell, not on top of it
            x, y = q.x + far * (1 if q.x < W * 0.9 else -1), q.y - far * (1 if q.y > H * 0.1 else -1)
            a.annotate(str(k), (q.x, q.y), (x, y), color="black", fontsize=10, fontweight="bold", ha="center", va="center",
                       bbox=dict(boxstyle="circle,pad=0.25", fc="white", ec="none"), arrowprops=dict(arrowstyle="-", color="white", lw=1))
        a.set_xlim(-0.5, W - 0.5)
        a.set_ylim(H - 0.5, -0.5)
        n = t.expresses.value_counts()
        a.legend(handles=[Patch(fc=c["color"], label=f"{c['label']} signal") for c in r["panel"]["genes"]]
                 + [Patch(fc="none", ec=col(e), lw=2, label=f"{e} ({k} cell{'' if k == 1 else 's'})") for e, k in n.items()],
                 loc="upper left", fontsize=9, facecolor="black", labelcolor="white", framealpha=0.7)
        picture(a, f"{r['name']}: {len(t)} of {int(self.table(r).counted.sum())} cells express more than one gene")
        self.bar(a, W, r["px"])
        return fig

    def multi_cells(self, i):
        """Close-ups: one row for each cell. All genes together, every gene alone, and the dots that were counted."""
        r, L = self.P.regions[i], self.P.cells[i]["cell"]
        t, G, (H, W) = self.several(r).head(MANY), r["panel"]["genes"], r["shape"]
        boxes, nuc = ndi.find_objects(L), self.nuclei(r)
        fig, ax = new(2.6 * (len(G) + 2), 2.85 * len(t), len(t), len(G) + 2)
        for k, (row, (_, q)) in enumerate(zip(ax, t.iterrows()), 1):
            cell, box = int(q["cell"]), boxes[int(q["cell"]) - 1]
            s = int(min(max(22 / r["px"], *(1.25 * (b.stop - b.start) for b in box)), H, W))
            y, x = (int(np.clip((b.start + b.stop - s) // 2, 0, n - s)) for b, n in zip(box, (H, W)))
            win = np.s_[y:y + s, x:x + s]
            near, me = L[win], np.where(L[win] == cell, 1, 0)
            for a, genes in zip(row, [G, *([c] for c in G), []]):
                a.imshow(self.composite(r, win, genes), interpolation=smooth(s))
                outlines(a, np.where(near == cell, 0, near), "#7d8b97", 0.5)
                outlines(a, me, "white", 1.3)
                self.bar(a, s, r["px"])
            picture(row[0], f"{k}. {q['expresses']}")
            for a, c in zip(row[1:], G):
                n, need = int(q[f"dots {c['label']}"]), self.P.need(r["panel"], c)
                picture(a, f"{c['label']}: {n} dot{'' if n == 1 else 's'} " + ("(positive)" if n >= need else "(negative)"))
                d = self.dots_in(r, c)
                d = d[d.cell == cell]
                row[-1].scatter(d.xc - x, d.yc - y, s=16, color=c["color"], edgecolors="black", linewidths=0.3)
            picture(row[-1], f"counted dots, cell {cell}")
            for a in row:
                a.set_xlim(-0.5, s - 0.5)
                a.set_ylim(s - 0.5, -0.5)
        return fig

    # ------------------------------------------------------------------ 6. final
    def final(self, i):
        """The summary picture of one area: real image and cell map, whole field and close-up."""
        r = self.P.regions[i]
        G = r["panel"]["genes"]
        y, x, s = self.zoom(r)
        win = np.s_[y:y + s, x:x + s]
        H, W = r["shape"]
        fig, ax = new(13, 13 * (H / W + 1) / 2 + 0.4, 2, 2, height_ratios=[H / W, 1])
        fill, L = self.cell_fill(r), self.P.cells[i]["cell"]
        a = ax[0][0]
        a.imshow(self.composite(r))
        a.add_patch(Rectangle((x, y), s, s, fill=False, ec="white", lw=1.5))
        picture(a, f"A. {r['name']}: HCR image")
        a.legend(handles=[Patch(fc=c["color"], label=c["label"]) for c in G] + [Patch(fc=self.nuclei(r)["color"], label="nuclei")],
                 loc="upper left", fontsize=9, facecolor="black", labelcolor="white", framealpha=0.6)
        self.bar(a, W, r["px"])
        a = ax[0][1]
        a.imshow(fill)
        outlines(a, L, "#1c2730", 0.7)
        a.add_patch(Rectangle((x, y), s, s, fill=False, ec="white", lw=1.5))
        picture(a, "B. Cell map: which genes does each cell express?")
        t = self.table(r)
        count = t[t.counted].expresses.value_counts()
        col = self.colours(r["panel"], DARK)
        slots, _ = self.combos(r["panel"])
        hand = [Patch(fc=col(n), label=f"{n} ({count[n]})") for n in slots if n in count]
        rest = [n for n in count.index if n != "none" and n not in slots]
        hand += [Patch(fc=GREY, label=f"other ({int(count[rest].sum())})")] if rest else []
        hand += [Patch(fc=NO_GENE, label=f"no gene ({count.get('none', 0)})")]
        if (~t.counted).any():
            hand += [Patch(fc=CLUMP, ec="#888", label=f"clump, not counted ({int((~t.counted).sum())})")]
        a.legend(handles=hand, loc="upper left", fontsize=9, facecolor="black", labelcolor="white", framealpha=0.6)
        self.bar(a, W, r["px"])
        a = ax[1][0]
        a.imshow(self.composite(r, win), interpolation=smooth(s))
        picture(a, "C. Close-up of the white square: HCR image")
        self.bar(a, s, r["px"])
        a = ax[1][1]
        im = np.clip(self.layer(r, self.nuclei(r), 0.5, win), 0, 1)
        a.imshow(im, interpolation=smooth(s))
        inside, first = np.unique(L[win], return_index=True)
        tint = np.clip(fill[win].reshape(-1, 3)[first] * 1.1 + 0.12, 0, 1)
        outlines(a, L[win], dict(zip(inside.tolist(), map(tuple, tint))), 1.3)
        for c in G:
            d = self.dots_in(r, c, (y, x, s))
            a.scatter(d.xc - x, d.yc - y, s=14, color=c["color"], edgecolors="black", linewidths=0.3, label=f"{c['label']} ({len(d)} dots)")
        a.set_xlim(-0.5, s - 0.5)
        a.set_ylim(s - 0.5, -0.5)
        a.legend(loc="upper left", fontsize=9, facecolor="black", labelcolor="white", framealpha=0.6)
        picture(a, "D. Same close-up: counted dots only; outline = colour in B")
        self.bar(a, s, r["px"])
        return fig

    def gene_maps(self, i):
        r = self.P.regions[i]
        G = r["panel"]["genes"]
        H, W = r["shape"]
        fig, ax = new(5 * len(G), 5 * H / W + 0.4, 1, len(G))
        t = self.table(r)
        for a, c in zip(ax[0], G):
            a.imshow(self.cell_fill(r, c))
            outlines(a, self.P.cells[i]["cell"], "#1c2730", 0.4)
            k = int((t[t.counted][f"dots {c['label']}"] >= self.P.need(r["panel"], c)).sum())
            picture(a, f"{c['label']}: {k} of {int(t.counted.sum())} cells")
            self.bar(a, W, r["px"])
        return fig

    # ------------------------------------------------------------------ list, saving, viewer
    def catalogue(self):
        """Every figure: (id, step, title, how to read it)."""
        out = []
        P = self.P
        for g in P.panels.values():
            if len([t for t in P.tiles if t["panel"] == g["name"]]) > 1:
                out.append((f"stitch|{g['name']}", "stitch", f"{g['name']}: how the images fit together",
                            "Grey = nuclei. Each coloured frame is one image, with its number. Images in the same picture were merged; "
                            "separate pictures did not overlap."))
        out.append(("z_curve", "z", "Where are the dots sharpest?",
                    "Each line is one gene. A high point means many dots are sharpest in that slice. The blue area shows the slices that were used."))
        for g in P.samples:
            out.append((f"z_compare|{g['name']}", "z", f"{g['name']}: single slices compared with the flattened image",
                        "One slice shows only the dots at that depth. The last column should show the dots of all depths together."))
        for i, r in enumerate(P.regions):
            out.append((f"cell_outline|{i}", "cells", f"{r['name']}: cells that were found",
                        "Check by eye: does every nucleus have its own blue outline? Orange outlines are clumps."))
        for i, r in enumerate(P.regions):
            out.append((f"dots|{i}", "dots", f"{r['name']}: original, LoG filter and dots found",
                        "Left: the original. Middle: after the filter, dots are bright and glow is black. Right: blue circles are the dots "
                        "that were counted. A bright spot without a circle is below the threshold, or was removed as glowing debris."))
        if self.p["pair_on"]:
            for i in range(len(P.regions)):
                if len(self.spots(i)):
                    name = P.regions[i]["name"]
                    out.append((f"pairs|{i}", "dots", f"{name}: double-colour spots",
                                "White circles are spots with two colours at the same place. Left: as they are, so the colours mix (green on red "
                                "looks yellow). Right: the same area with one colour moved aside, so each spot becomes two dots."))
                    out.append((f"pair_examples|{i}", "dots", f"{name}: the clearest double-colour spots, one by one",
                                "Top: the spot at its real place. Bottom: the same spot with the colours moved apart. Two small round dots can be two "
                                "RNAs. A large or uneven shape in both colours is usually debris. Each small picture has its own brightness."))
        out.append(("threshold", "dots", "How the threshold was chosen",
                    "Moving right = stricter threshold. The gap between the blue line (your gene) and the dashed line (negative control) is the "
                    "real signal. If the two lines lie on each other, the gene looks the same as no probe."))
        out.append(("positive", "results", "How many cells express each gene?",
                    "Height = % of cells with enough dots. The dashed line is the negative control: a bar must be clearly above it."))
        out.append(("per_cell", "results", "How many dots does each cell have?",
                    "Each point is one cell. Blue = your slide, grey = negative control. The dark line is the middle cell (median). "
                    "Cells above the orange line count as positive."))
        out.append(("combinations", "results", "Same cell or separate cells?",
                    "Every cell is in exactly one row. 'Only' rows are cells with one gene. Rows with '+' are cells with several genes."))
        if any(len(g["genes"]) > 1 for g in P.samples):
            out.append(("together", "results", "If a cell has gene A, does it also have gene B?",
                        "Read along a row: of all cells that express the gene on the left, how many % also express the gene below. "
                        "Be careful with rows that have a small n."))
        for i, r in enumerate(P.regions):
            n = 0 if r["panel"]["control"] else len(self.several(r))
            if n:
                out.append((f"multi_map|{i}", "results", f"{r['name']}: where are the cells with more than one gene?",
                            "Every cell with a coloured outline expresses more than one gene. The outline colour shows which genes. "
                            "The numbers are the cells in the close-ups below."))
                out.append((f"multi_cells|{i}", "results", f"{r['name']}: close-ups of cells with more than one gene",
                            f"Each row is one cell (white outline). {'All' if n <= MANY else f'{MANY} of the'} {n} cells are shown"
                            f"{'' if n <= MANY else ', the clearest of every combination first, so they are not typical cells'}. First picture: all genes together. "
                            "Next: each gene alone, on the nuclei. Last: the dots that were counted in this cell. Dots outside the white "
                            "outline belong to other cells, or to no cell."))
        order = sorted(range(len(P.regions)), key=lambda i: P.regions[i]["panel"]["control"])
        for i in order:
            r = P.regions[i]
            out.append((f"final|{i}", "final", f"{r['name']}: final HCR image",
                        "A and C are the real image. B and D show the result: each cell is coloured by the genes it expresses."))
            if len(r["panel"]["genes"]) > 1 and not r["panel"]["control"]:
                out.append((f"gene_maps|{i}", "final", f"{r['name']}: one map for each gene",
                            "Coloured = the cell expresses this gene. Look at the same place in each map to compare genes."))
        return [dict(id=a, step=b, title=c, caption=d) for a, b, c, d in out]

    def draw(self, fig_id):
        name, _, arg = fig_id.partition("|")
        if fig_id not in [c["id"] for c in self.catalogue()]:
            raise KeyError(fig_id)
        f = getattr(self, name)
        return f(int(arg)) if name in ("cell_outline", "dots", "final", "gene_maps", "pairs", "pair_examples", "multi_map", "multi_cells") else f(arg) if arg else f()

    def save(self, fig_id, fmt="png", dpi=200):
        """dpi is the lowest sharpness. It goes up by itself when a big image needs more to keep all its pixels."""
        out, fig = io.BytesIO(), self.draw(fig_id)
        fig.savefig(out, format=fmt, dpi=sharp_dpi(fig, dpi), facecolor="white")
        return out.getvalue()

    def viewer_layer(self, i, name):
        """One see-through layer of the interactive viewer, as PNG."""
        r = self.P.regions[i]
        if name == "map":
            im = np.clip(self.cell_fill(r), 0, 1)
        elif name == "outline":
            e = segmentation.find_boundaries(self.P.cells[i]["cell"], mode="inner")
            im = e[..., None] * np.array([0.75, 0.85, 0.95], np.float32)
        elif name == "dots":
            im = np.zeros((*r["shape"], 3), np.float32)
            ring = [(a, b) for a in range(-4, 5) for b in range(-4, 5) if 9 <= a * a + b * b <= 17]
            for c in r["panel"]["genes"]:
                d = self.dots_in(r, c)
                for a, b in ring:
                    yy = np.clip(d.yc.round().astype(int) + a, 0, r["shape"][0] - 1)
                    xx = np.clip(d.xc.round().astype(int) + b, 0, r["shape"][1] - 1)
                    im[yy, xx] = to_rgb(c["color"])
        else:
            c = next((c for c in r["panel"]["files"][0]["channels"] if str(c["index"]) == name), None)
            if c is None:                               # a channel that does not exist
                raise KeyError(name)
            im = self.layer(r, c)
        out = io.BytesIO()
        Image.fromarray((np.clip(im, 0, 1) * 255).astype(np.uint8)).save(out, "PNG", compress_level=1)
        return out.getvalue()

    # ------------------------------------------------------------------ step 5: the Z-stack and the dot threshold
    ZVIEW = 1600                                        # longest side of a slice on the page, in pixels

    def zscale(self, r):
        """Big areas are shown smaller: every `f` x `f` pixels become one (their brightest, so that dots stay visible)."""
        return max(1, int(np.ceil(max(r["shape"]) / self.ZVIEW)))

    def zslices(self, r):
        return min(len(self.P.tiles[t]["raw"]) for t in r["tiles"])

    def _gene(self, r, channel):
        c = next((c for c in r["panel"]["genes"] if c["index"] == channel), None)
        if c is None:                                   # not a gene of this area
            raise KeyError(channel)
        return c

    def zcheck(self, i, channel):
        """What the page needs for one area and one gene: the size of the stack, every candidate dot and the threshold
        curve. The page draws the circles and the plot itself, so that a new threshold is shown at once."""
        P, r = self.P, self.P.regions[i]
        c, g, f = self._gene(r, channel), r["panel"], self.zscale(r)
        k, th = P.key(g, c), P.thresholds[P.key(g, c)]
        cand = P.candidates
        mine = cand[(cand.region == i) & (cand.channel == channel)]
        table = P.region_tables[i]
        used = sorted({(int(t["z"][0]) + 1, int(t["z"][1])) for t in (P.tiles[q] for q in r["tiles"])})
        H, W = r["shape"]
        return dict(
            key=k, gene=c["label"], color=c["color"], panel=g["name"], area=r["name"], control=g["control"],
            slices=self.zslices(r), used=[list(u) for u in used], scale=f, h=-(-H // f), w=-(-W // f),
            # exact values (not rounded): the automatic threshold is the strength of one spot, which must stay below it
            threshold=float(th["value"]), auto=float(th["auto"]), how=th["how"], need=P.need(g, c),
            removing=bool(P.removing),
            dots=dict(y=((mine.y + 0.5) / f).round(2).tolist(), x=((mine.x + 0.5) / f).round(2).tolist(),
                      h=mine.height.astype(float).tolist(), s=mine.slice.astype(int).tolist(),
                      cell=mine.cell.astype(int).tolist(), glow=mine.glow.astype(bool).tolist()),
            cells=table.cell[table.counted].astype(int).tolist(), curve=self.threshold_curve(g, c))

    def threshold_curve(self, g, c):
        """Dots per cell at every threshold, for the slide and for its negative control.

        The control line counts every spot inside cells, as the automatic threshold does: it is the threshold at
        which the control has the allowed number of spots per cell. The slide line counts the dots that are counted.
        """
        P, cand = self.P, self.P.candidates

        def line(panel, gene, counted, name, color):
            h = cand[(cand.panel == panel["name"]) & (cand.gene == gene["label"]) & (cand.cell > 0)]
            if counted and P.removing:
                h = h[~h.glow]
            cells = max(sum(len(q["table"]) for r, q in zip(P.regions, P.cells) if r["panel"] is panel), 1)
            return dict(name=name, color=color, h=np.sort(h.height.values), cells=cells)

        partner = P.control_channel(c)
        if g["control"]:
            lines = [line(g, c, False, f"{g['name']} {c['label']}: every spot", "#7a8a99")]
        else:
            lines = [line(g, c, True, f"{g['name']} {c['label']}: counted dots", c["color"])]
            if partner:
                lines.append(line(*partner, False, "Negative control: every spot", "#7a8a99"))
        auto = float(P.thresholds[P.key(g, c)]["auto"])
        every = np.concatenate([q["h"] for q in lines])
        every = every[every > 0]
        lo, hi = (every.min(), every.max()) if len(every) else (auto / 3, auto * 3)
        lo, hi = min(lo, auto) * 0.9, max(hi, auto) * 1.1
        t = np.geomspace(lo, hi, 120)
        above = lambda h, x: len(h) - np.searchsorted(h, x, side="right")     # how many are stronger than x
        return dict(t=t.round(3).tolist(), auto=auto,
                    allowed=float(self.p["nc_dots"]) if (partner or g["control"]) else None,
                    lines=[dict(name=q["name"], color=q["color"], cells=q["cells"],
                                y=(above(q["h"], t) / q["cells"]).round(4).tolist(),
                                at_auto=round(float(above(q["h"], np.array([auto]))[0] / q["cells"]), 4)) for q in lines])

    def _plane(self, r, z, ch, f):
        im = self.P.mosaic(r, [np.asarray(self.P.tiles[t]["raw"][z, ch], np.float32) for t in r["tiles"]])
        H, W = im.shape
        pad = np.zeros((-(-H // f) * f, -(-W // f) * f), np.float32)
        pad[:H, :W] = im
        return pad.reshape(pad.shape[0] // f, f, pad.shape[1] // f, f).max((1, 3))

    def _zlimits(self, i, ch):
        """Black and white for a channel, from its flattened picture: the same for every slice, so slices can be compared."""
        key = ("z", i, ch)
        if key not in self._limits:
            r = self.P.regions[i]
            v = r["flat"][ch][r["owner"] >= 0]
            lo, hi = np.percentile(v, [1, 99.9]) if v.size else (0.0, 1.0)
            self._limits[key] = (float(lo), float(max(hi, lo + 1e-6)))
        return self._limits[key]

    def zslice(self, i, channel, z, nuclei=False):
        """One slice of the stack (z counts from 0), as PNG: the gene in grey, and the nuclei in blue if asked."""
        r = self.P.regions[i]
        self._gene(r, channel)
        if not 0 <= z < self.zslices(r):
            raise KeyError(z)
        f = self.zscale(r)
        lo, hi = self._zlimits(i, channel)
        grey = np.clip((self._plane(r, z, channel, f) - lo) / (hi - lo), 0, 1)
        rgb = np.repeat(grey[..., None], 3, axis=2)
        if nuclei:
            n = r["panel"]["nuclei"]
            lo, hi = self._zlimits(i, n)
            rgb[..., 2] = np.maximum(rgb[..., 2], 0.7 * np.clip((self._plane(r, z, n, f) - lo) / (hi - lo), 0, 1))
        out = io.BytesIO()
        Image.fromarray((rgb * 255).astype(np.uint8)).save(out, "PNG", compress_level=1)
        return out.getvalue()

    # ------------------------------------------------------------------ step 6: Spearman correlation of two genes
    WHICH = {"both": "cells positive for both genes", "either": "cells positive for at least one of the two genes",
             "all": "all cells"}

    def _pair(self, panel, a, b, which):
        P = self.P
        if panel not in P.panels or which not in self.WHICH:
            raise KeyError(panel)
        g = P.panels[panel]
        A, B = (next((c for c in g["genes"] if c["label"] == x), None) for x in (a, b))
        if A is None or B is None:
            raise KeyError(a if A is None else b)
        if A is B:
            raise ValueError("Choose two different genes.")
        return g, A, B

    def _classes(self, t, g, A, B, which):
        """For every counted cell: is it positive for A, for B? And is it one of the chosen cells?"""
        t = t[t.counted]
        x, y = t[f"dots {A['label']}"].astype(int), t[f"dots {B['label']}"].astype(int)
        pa, pb = x >= self.P.need(g, A), y >= self.P.need(g, B)
        keep = {"both": pa & pb, "either": pa | pb, "all": pa | ~pa}[which]
        return t, x, y, pa, pb, keep

    def correlation(self, panel, a, b, which="both"):
        """Spearman's rank correlation between the dots of two genes per cell, in the chosen cells of one panel."""
        P = self.P
        g, A, B = self._pair(panel, a, b, which)
        t, x, y, pa, pb, keep = self._classes(P.per_panel[panel], g, A, B, which)
        xs, ys = x[keep], y[keep]
        rho = pv = None
        if len(xs) < 3:
            why = f"Only {len(xs)} cell(s) of this kind, so the correlation cannot be calculated (at least 3 are needed)."
        elif xs.nunique() < 2 or ys.nunique() < 2:
            why = "One gene has the same number of dots in every chosen cell, so the correlation cannot be calculated."
        else:
            res = stats.spearmanr(xs, ys)
            rho, pv, why = float(res.statistic), float(res.pvalue), None
        kind = np.where(pa & pb, "both", np.where(pa, "a", np.where(pb, "b", "none")))[keep.values]
        pts = pd.DataFrame(dict(x=xs.values, y=ys.values, kind=kind)).groupby(["x", "y", "kind"]).size().reset_index(name="n")
        return dict(panel=panel, a=A["label"], b=B["label"], color_a=A["color"], color_b=B["color"],
                    need_a=P.need(g, A), need_b=P.need(g, B), which=which, which_text=self.WHICH[which],
                    n=int(len(xs)), cells=int(len(t)), rho=rho, p=pv, why=why,
                    points=pts.astype({"x": int, "y": int, "n": int}).to_dict("records"),
                    areas=[dict(i=i, name=r["name"]) for i, r in enumerate(P.regions) if r["panel"] is g])

    def correlation_image(self, i, a, b, which="both"):
        """The area with both genes, and an outline around every chosen cell, coloured by what it expresses."""
        P, r = self.P, self.P.regions[i]
        g, A, B = self._pair(r["panel"]["name"], a, b, which)
        t, x, y, pa, pb, keep = self._classes(P.region_tables[i], g, A, B, which)
        im = self.composite(r, genes=[A, B])
        lab = P.cells[i]["cell"]
        for ids, color in ((t.cell[keep & pa & pb], (1.0, 1.0, 1.0)), (t.cell[keep & pa & ~pb], to_rgb(A["color"])),
                           (t.cell[keep & pb & ~pa], to_rgb(B["color"])), (t.cell[keep & ~pa & ~pb], (0.55, 0.6, 0.65))):
            if len(ids):
                edge = segmentation.find_boundaries(np.where(np.isin(lab, ids.values), lab, 0), mode="inner")
                im[ndi.binary_dilation(edge)] = color
        f = self.zscale(r)
        H, W, _ = im.shape
        pad = np.zeros((-(-H // f) * f, -(-W // f) * f, 3), np.float32)
        pad[:H, :W] = im
        small = pad.reshape(pad.shape[0] // f, f, pad.shape[1] // f, f, 3).max((1, 3))
        out = io.BytesIO()
        Image.fromarray((np.clip(small, 0, 1) * 255).astype(np.uint8)).save(out, "PNG", compress_level=1)
        return out.getvalue()
