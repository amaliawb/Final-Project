"""The analysis: stitch -> Z-projection -> cells -> dots (LoG) -> results.

Each step stores its output. When a setting changes, only that step and the ones after it run again.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations

import numpy as np
import pandas as pd
from scipy import ndimage as ndi
from scipy import stats
from scipy.spatial import cKDTree
from skimage import feature, filters, measure, morphology, registration, segmentation

import reader

POOL = ThreadPoolExecutor(8)


class UserError(Exception):
    """A problem the user can fix. The text is shown on the website."""


# ---------------------------------------------------------------------- small helpers
def log_filter(im, sigma):
    """LoG 'dot detector': high where there is a bright spot about `sigma` pixels in size, 0 on smooth areas."""
    return -ndi.gaussian_laplace(np.asarray(im, np.float32), sigma) * sigma ** 2


def find_peaks(L, minimum, border=5):
    """Every pixel that is the highest of its 5 x 5 neighbourhood and above `minimum` -> (y, x)."""
    top = (L == ndi.maximum_filter(L, 5)) & (L > minimum)
    top[:border] = top[-border:] = False
    top[:, :border] = top[:, -border:] = False
    return np.nonzero(top)


def blob_step(im, sigma):
    """How much the big bright objects change in brightness around every pixel. Dots are too small to count."""
    k = 2 * int(np.ceil(2.6 * sigma)) + 1
    im = ndi.gaussian_filter(np.asarray(im, np.float32), 1)
    big = ndi.maximum_filter(ndi.minimum_filter(im, k), k)                # everything smaller than k pixels disappears
    return ndi.maximum_filter(big, 11) - ndi.minimum_filter(big, 11)


def noise_of(a):
    """Typical size of the random noise (a robust standard deviation)."""
    a = a.ravel()[::7]
    return float(1.4826 * np.median(np.abs(a - np.median(a)))) or 1e-6


def band(im):
    """Keep structures of cell size only. Used to compare two images when stitching."""
    im = np.asarray(im, np.float32)
    return ndi.gaussian_filter(im, 2) - ndi.gaussian_filter(im, 20)


def overlap(a, b, dy, dx, least=40):
    """The parts of a and b that cover the same area, if b starts at (dy, dx) inside a."""
    H, W = a.shape
    y0, y1, x0, x1 = max(0, dy), min(H, H + dy), max(0, dx), min(W, W + dx)
    if y1 - y0 < least or x1 - x0 < least:
        return None
    return a[y0:y1, x0:x1], b[y0 - dy:y1 - dy, x0 - dx:x1 - dx]


def match(a, b, dy, dx):
    """How alike the shared area is: 1 = identical, 0 = unrelated."""
    o = overlap(a, b, dy, dx)
    if o is None:
        return -1.0
    u, v = o[0][::2, ::2].ravel(), o[1][::2, ::2].ravel()
    return float(np.corrcoef(u, v)[0, 1]) if u.std() > 0 and v.std() > 0 else -1.0


class Project:
    def __init__(self, files):
        self.files = [f for f in files if f.get("use")]
        self.memo = {}
        self.check_files()

    # ------------------------------------------------------------------ set-up
    def check_files(self):
        if not self.files:
            raise UserError("No images are selected. Tick at least one file.")
        self.panels = {}
        for f in self.files:
            f["panel"] = (f.get("panel") or "").strip() or f["file"]
            g = self.panels.setdefault(f["panel"], dict(name=f["panel"], control=bool(f["control"]), files=[]))
            g["files"].append(f)
            if bool(f["control"]) != g["control"]:
                raise UserError(f"Panel '{f['panel']}' has both a control and a normal file. "
                                "Give them different panel names.")
        for g in self.panels.values():
            first = g["files"][0]
            size = lambda f: (len(f["channels"]), f["height"], f["width"])
            if any(size(f) != size(first) for f in g["files"]):
                raise UserError(f"The files of panel '{g['name']}' have different sizes or channels. "
                                "Give different slides different panel names.")
            g["px"] = float(first["px"])
            g["zstep"] = float(first.get("zstep") or 0) if first["z"] > 1 else 0      # 0: not known
            g["genes"] = [c for c in first["channels"] if c["role"] == "gene"]
            g["nuclei"] = next((c["index"] for c in first["channels"] if c["role"] == "nuclei"), None)
            g["membrane"] = next((c["index"] for c in first["channels"] if c["role"] == "membrane"), None)
            if g["nuclei"] is None:
                raise UserError(f"Panel '{g['name']}' has no nuclei (DAPI) channel. Choose 'Nuclei' for one channel. "
                                "The app needs it to find the cells.")
            if not g["genes"]:
                raise UserError(f"Panel '{g['name']}' has no gene channel. Choose 'Gene' for at least one channel.")
            labels = [c["label"].strip() for c in g["genes"]]
            if len(set(labels)) != len(labels) or not all(labels):
                raise UserError(f"Every gene of panel '{g['name']}' needs its own name. One is empty or used twice.")
        self.control = [g for g in self.panels.values() if g["control"]]
        self.samples = [g for g in self.panels.values() if not g["control"]]
        if not self.samples:
            raise UserError("All files are marked as negative control. Untick 'Negative control' for your real slides.")

    @staticmethod
    def key(panel, gene):
        return f"{panel['name']}|{gene['label']}"

    def tile_name(self, t):
        """'image 2', or with the file name if a panel is made of several files."""
        many = len(self.panels[t["panel"]]["files"]) > 1
        return f"{t['file']} image {t['pos']}" if many else f"image {t['pos']}"

    def step(self, name, inputs, work):
        """Run `work` only if its inputs changed since last time."""
        tag = json.dumps(inputs, sort_keys=True, default=str)
        if name in self.memo and self.memo[name][0] == tag:
            return tag, self.memo[name][1]
        try:
            out = work()
        except BaseException:
            # A step that stopped halfway (Stop button or an error) may have changed part of its results,
            # so it must run again next time, even with the old settings.
            self.memo.pop(name, None)
            raise
        self.memo[name] = (tag, out)
        return tag, out

    def run(self, p, progress):
        self.p = p

        def pick(*names):
            return {i: p[i] for i in names}

        t0, self.tiles = self.step("load", 0, lambda: self.load(progress))
        t1, self.regions = self.step("stitch", [t0, pick("stitch_on", "min_match")], lambda: self.stitch(progress))
        t2, self.zinfo = self.step(
            "z", [t1, pick("z_mode", "z_coverage", "z_first", "z_last", "z_method", "sigma")],
            lambda: self.project(progress))
        self.z_tag = t2
        t3, self.cells = self.step(
            "cells", [t2, pick("nuc_sens", "min_nuc", "split_um", "cell_radius", "clump_um2")],
            lambda: self.find_cells(progress))
        t4, self.dots = self.step(
            "dots", [t3, pick("nc_dots", "noise_k", "af_on", "af_radius", "edge_on", "edge_max", "thresholds", "pair_on", "pair_count")],
            lambda: self.find_dots(progress))
        self.step("results", [t4, pick("min_dots", "min_dots_gene", "use_clumps")], lambda: self.summarise(progress))

    # ------------------------------------------------------------------ 0. load
    def load(self, progress):
        tiles = []
        for i, f in enumerate(self.files):
            data = reader.load(f, lambda d, text: progress((i + d) / len(self.files) * 0.45, text))
            for pos in range(f["positions"]):
                tiles.append(dict(panel=f["panel"], file=f["file"], pos=pos + 1, raw=data[pos], stage=f["stage"][pos],
                                  px=self.panels[f["panel"]]["px"]))
        return tiles

    # ------------------------------------------------------------------ 1. stitch
    def stitch(self, progress):
        progress(0.46, "Step 1: checking which images overlap")
        for t in self.tiles:
            nuc = self.panels[t["panel"]]["nuclei"]
            t["guide"] = band(np.asarray(t["raw"][:, nuc], np.float32).mean(0))     # DAPI guides the stitching
        regions = []
        self.pair_table = []
        for g in self.panels.values():
            ids = [i for i, t in enumerate(self.tiles) if t["panel"] == g["name"]]
            good = self._pairs(ids) if self.p["stitch_on"] and len(ids) > 1 else []
            group = {i: i for i in ids}                    # which images are connected to each other
            for a, b, *_ in good:
                old, new = group[b], group[a]
                group = {k: (new if v == old else v) for k, v in group.items()}
            sets = {}
            for i in ids:
                sets.setdefault(group[i], []).append(i)
            for n, members in enumerate(sets.values()):
                pairs = [q for q in good if q[0] in members]
                regions.append(self._layout(g, members, pairs, n, len(sets)))
        return regions

    def _pairs(self, ids):
        """Compare all pairs of images. Returns the pairs that fit: (a, b, dy, dx, match)."""
        T = self.tiles
        pairs = list(combinations(ids, 2))
        known = all(T[i]["stage"] is not None for i in ids) and len({tuple(T[i]["stage"]) for i in ids if T[i]["stage"]}) == len(ids)

        def refine(a, b, dy, dx):
            o = overlap(T[a]["guide"], T[b]["guide"], dy, dx)
            if o is None:
                return None
            s = registration.phase_cross_correlation(*o, normalization=None)[0]
            y, x = dy + int(round(s[0])), dx + int(round(s[1]))
            return y, x, match(T[a]["guide"], T[b]["guide"], y, x)

        best = {}
        if known:
            # The stage and the camera can point in opposite directions, so try all four ways and keep the best one.
            top_score = -1
            for sx in (1, -1):
                for sy in (1, -1):
                    found = {}
                    for a, b in pairs:
                        d = (np.array(T[b]["stage"]) - np.array(T[a]["stage"])) / T[a]["px"]
                        r = refine(a, b, int(round(sy * d[1])), int(round(sx * d[0])))
                        if r:
                            # a true match lies close to where the stage says it should be
                            drift = np.hypot(r[0] - sy * d[1], r[1] - sx * d[0]) * T[a]["px"]
                            found[(a, b)] = r if drift < 15 else (r[0], r[1], 0.0)
                    score = sum(max(r[2], 0) for r in found.values())
                    if score > top_score:
                        top_score, best = score, found
        else:
            # No stage positions in the file: try every possible overlap on small copies of the images (fast),
            # then fit the best one at full size.
            small = {i: ndi.zoom(T[i]["guide"], 0.25, order=1) for i in ids}
            for a, b in pairs:
                A, B = small[a], small[b]
                full = np.ones(A.shape, bool)
                s = registration.phase_cross_correlation(A, B, reference_mask=full, moving_mask=full, overlap_ratio=0.08)[0]
                r = refine(a, b, int(round(s[0] * 4)), int(round(s[1] * 4)))
                if r:
                    best[(a, b)] = r
        good = []
        for a, b in pairs:
            r = best.get((a, b))
            ok = bool(r and r[2] >= self.p["min_match"])
            self.pair_table.append({
                "Panel": T[a]["panel"], "Image A": self.tile_name(T[a]), "Image B": self.tile_name(T[b]),
                "Match (0-1)": round(max(r[2], 0), 2) if r else "no overlap", "Merged": "yes" if ok else "no"})
            if ok:
                good.append((a, b, *r))
        return good

    def _layout(self, g, members, pairs, n, total):
        """Find one position for every image that agrees best with all its neighbours."""
        at = {m: i for i, m in enumerate(members)}
        A, by, bx = [np.eye(len(members))[0]], [0.0], [0.0]
        for a, b, dy, dx, m in pairs:
            row = np.zeros(len(members))
            row[at[b]], row[at[a]] = m, -m                  # better matches count more
            A.append(row)
            by.append(dy * m)
            bx.append(dx * m)
        y, x = (np.linalg.lstsq(np.array(A), np.array(v), rcond=None)[0] for v in (by, bx))
        off = np.round(np.stack([y - y.min(), x - x.min()], 1)).astype(int)
        H, W = self.tiles[members[0]]["guide"].shape
        shape = tuple(int(v) for v in off.max(0) + (H, W))
        # In an overlap, each pixel comes from the image whose edge is furthest away. Nothing is averaged,
        # so dots stay sharp and are never doubled.
        ey = np.minimum(np.arange(H), np.arange(H)[::-1])[:, None]
        ex = np.minimum(np.arange(W), np.arange(W)[::-1])[None]
        edge = np.minimum(ey, ex) + 1
        best, owner = np.zeros(shape, np.int32), np.full(shape, -1, np.int16)
        for i, (oy, ox) in enumerate(off):
            win = np.s_[oy:oy + H, ox:ox + W]
            m = edge > best[win]
            best[win][m] = edge[m]
            owner[win][m] = i
        name = g["name"] if total == 1 else f"{g['name']} (area {n + 1})"
        return dict(panel=g, name=name, tiles=members, off=off, shape=shape, owner=owner, px=g["px"], size=(H, W))

    @staticmethod
    def mosaic(region, images):
        """Put one picture per tile together into the stitched picture."""
        out = np.zeros(region["shape"], np.float32)
        H, W = region["size"]
        for i, ((oy, ox), im) in enumerate(zip(region["off"], images)):
            win = np.s_[oy:oy + H, ox:ox + W]
            m = region["owner"][win] == i
            out[win][m] = im[m]
        return out

    # ------------------------------------------------------------------ 2. Z-projection
    def _dot_depth(self, t, sigma):
        """For the 800 strongest dots of each gene: in which slice is the dot sharpest? -> % of dots per slice."""
        curves = []
        for c in self.panels[t["panel"]]["genes"]:
            L = np.stack(list(POOL.map(lambda z: log_filter(t["raw"][z, c["index"]], sigma), range(len(t["raw"])))))
            peaks = feature.peak_local_max(L.max(0), min_distance=2, num_peaks=800, exclude_border=8)
            h = np.bincount(L.argmax(0)[tuple(peaks.T)], minlength=len(L)).astype(float)
            curves.append(100 * h / max(h.sum(), 1))
        return np.array(curves)

    def project(self, progress):
        p, sigma = self.p, self.p["sigma"]
        for n, t in enumerate(self.tiles):
            progress(0.5 + 0.2 * n / len(self.tiles), f"Step 2: finding the sharpest slices, image {n + 1} of {len(self.tiles)}")
            if t.get("depth_sigma") != sigma:
                t["depth"], t["depth_sigma"] = self._dot_depth(t, sigma), sigma
        samples = [t for t in self.tiles if not self.panels[t["panel"]]["control"]]
        shortest = min(len(t["raw"]) for t in self.tiles)

        def window(curve, width):
            """The run of `width` slices that holds the most dots -> (first slice, % of dots)."""
            s = np.convolve(curve, np.ones(width), "valid")
            return int(s.argmax()), float(s.max())

        if p["z_mode"] == "manual":
            lo, hi = sorted((int(p["z_first"]), int(p["z_last"])))
            for t in self.tiles:
                n = len(t["raw"])
                t["z"] = (min(lo, n) - 1, min(hi, n))
        else:
            widths = []
            for t in samples:
                curve = t["depth"].mean(0)
                widths.append(next((w for w in range(1, len(curve) + 1)
                                    if window(curve, w)[1] >= p["z_coverage"] - 1e-6), len(curve)))
            # every image gets the SAME number of slices, so that it can be compared fairly with the control
            width = min(int(np.ceil(np.median(widths))), shortest)
            for t in self.tiles:
                a = window(t["depth"].mean(0), width)[0]
                t["z"] = (a, a + width)
        for n, t in enumerate(self.tiles):
            progress(0.7 + 0.05 * n / len(self.tiles), "Step 2: flattening the slices")
            genes = {q["index"] for q in self.panels[t["panel"]]["genes"]}
            a, b = t["z"]
            t["kept"] = float(t["depth"].mean(0)[a:b].sum())
            t["flat"] = {}
            for c in range(t["raw"].shape[1]):
                stack = t["raw"][a:b, c]
                use_max = c in genes and p["z_method"] == "max"
                t["flat"][c] = stack.max(0).astype(np.float32) if use_max else np.asarray(stack, np.float32).mean(0)
        for r in self.regions:
            T = [self.tiles[i] for i in r["tiles"]]
            r["flat"] = {c: self.mosaic(r, [t["flat"][c] for t in T]) for c in T[0]["flat"]}
            # The LoG filter runs on each image BEFORE stitching, so a seam can never look like a dot.
            r["log"] = {q["index"]: self.mosaic(r, [log_filter(t["flat"][q["index"]], sigma) for t in T])
                        for q in r["panel"]["genes"]}
        first_last = float(np.mean([t["depth"].mean(0)[[0, -1]].sum() for t in samples])) if shortest > 1 else 0
        return dict(edge=first_last, even=200 / shortest, slices=samples[0]["z"][1] - samples[0]["z"][0], total=shortest)

    # ------------------------------------------------------------------ 3. cells
    def find_cells(self, progress):
        out = []
        for n, r in enumerate(self.regions):
            progress(0.76 + 0.08 * n / len(self.regions), f"Step 3: finding cells in {r['name']}")
            out.append(self._segment(r))
        if not any(len(c["table"]) for c in out):
            raise UserError("No nuclei were found. Check that the right channel is set to 'Nuclei', "
                            "or raise 'Nucleus sensitivity' in step 3.")
        return out

    def _segment(self, r):
        p, px, inside = self.p, r["px"], r["owner"] >= 0
        g = ndi.gaussian_filter(r["flat"][r["panel"]["nuclei"]], 0.36 / px)
        low, high = np.percentile(g[inside], [1, 99.5])
        g = np.where(inside, g, low)
        bright = np.log(np.clip((g - low) / max(high - low, 1e-6), 0, None) + 0.02)   # log: faint nuclei count too
        around = ndi.gaussian_filter(bright, 12 / px)         # typical brightness of the neighbourhood
        cut = filters.threshold_otsu(bright[inside])
        fg = (bright > cut - 0.5 * np.log(p["nuc_sens"])) & (bright > around + 0.10 / p["nuc_sens"]) & inside
        fg = ndi.binary_opening(fg, iterations=max(1, round(0.5 / px)))
        fg = ndi.binary_fill_holes(fg)
        # cut touching nuclei: each nucleus is thick in the middle AND brighter than its surroundings
        thick = ndi.gaussian_filter(ndi.distance_transform_edt(fg) * px, 1 / px)
        hill = thick + 2 * (ndi.gaussian_filter(bright, 0.27 / px) - around)
        hill = ndi.gaussian_filter(hill, 0.5 / px)
        peaks = feature.peak_local_max(hill, min_distance=max(1, int(p["split_um"] / px)), labels=measure.label(fg),
                                       exclude_border=False)
        seeds = np.zeros(fg.shape, np.int32)
        seeds[tuple(peaks.T)] = np.arange(1, len(peaks) + 1)
        nuc = segmentation.watershed(-hill, seeds, mask=fg)
        small = np.bincount(nuc.ravel()) < p["min_nuc"] / px ** 2
        nuc = segmentation.relabel_sequential(np.where(small[nuc], 0, nuc))[0].astype(np.int32)
        cell = segmentation.expand_labels(nuc, p["cell_radius"] / px) if p["cell_radius"] else nuc.copy()
        stain = r["panel"]["membrane"]
        if stain is not None:                                 # the surface stain shows where there are cells at all
            w = ndi.gaussian_filter(r["flat"][stain], 0.7 / px)
            cell = np.where((w > filters.threshold_otsu(w[inside]) * 0.8) | (nuc > 0), cell, 0)
        cell[~inside] = 0
        t = pd.DataFrame(measure.regionprops_table(nuc, properties=["label", "area", "centroid"]))
        t.columns = ["cell", "nucleus_um2", "y", "x"]
        t["nucleus_um2"] *= px ** 2
        t["cell_um2"] = np.bincount(cell.ravel(), minlength=nuc.max() + 1)[t.cell.astype(int)] * px ** 2
        t["clump"] = t.nucleus_um2 > p["clump_um2"]
        return dict(nuc=nuc, cell=cell, table=t)

    # ------------------------------------------------------------------ 4. dots
    def control_channel(self, gene):
        """The negative control channel that was imaged with the same colour."""
        for nc in self.control:
            same = [c for c in nc["genes"] if c["name"] == gene["name"]] or \
                   [c for c in nc["genes"] if c["index"] == gene["index"]]
            if same:
                return nc, same[0]
        return None

    def _span(self, n, channel, y, x):
        """In how many neighbouring slices is each dot at least half as strong as in its best slice?

        Returns that number and the best slice of each dot. 0 slices means: cannot be measured, because the dot is
        cut off by the top or bottom of the stack. This is only reported; it does not decide which dots count.
        """
        r, sigma = self.regions[n], self.p["sigma"]
        H, W = r["size"]
        out, best, owner = np.zeros(len(y), int), np.zeros(len(y), int), r["owner"][y, x]
        for i, (tile, (oy, ox)) in enumerate(zip(r["tiles"], r["off"])):
            me = np.nonzero(owner == i)[0]
            raw = self.tiles[tile]["raw"]
            if not len(me) or len(raw) < 3:
                continue
            yy, xx = y[me] - oy, x[me] - ox
            # 3 x 3 pixels, because a dot can lie one pixel further in another slice
            h = np.stack(list(POOL.map(lambda z: ndi.maximum_filter(log_filter(raw[z, channel], sigma), 3)[yy, xx], range(len(raw)))))
            top, row = h.argmax(0), np.arange(len(me))
            half, last = h.max(0) / 2, len(h) - 1
            side, cut = [], []
            for way in (1, -1):
                going, k, open_end = np.ones(len(me), bool), np.zeros(len(me), int), np.zeros(len(me), bool)
                for s in range(1, len(h) + 1):
                    z = top + way * s
                    inside = (z >= 0) & (z <= last)
                    open_end |= going & ~inside
                    going &= inside & (h[np.clip(z, 0, last), row] >= half)
                    k += going
                side.append(k)
                cut.append(open_end)
            up = np.where(cut[0], np.maximum(*side), side[0])             # one side cut off: assume it is like the other side
            down = np.where(cut[1], np.maximum(*side), side[1])
            unknown = (top == 0) | (top == last) | (cut[0] & cut[1])
            out[me], best[me] = np.where(unknown, 0, up + down + 1), top + 1
        return out, best

    def find_dots(self, progress):
        p = self.p
        rows, noise, self.noise = [], {}, {}
        for n, r in enumerate(self.regions):
            progress(0.85 + 0.06 * n / len(self.regions), f"Step 4: finding dots in {r['name']}")
            for c in r["panel"]["genes"]:
                L = r["log"][c["index"]]
                s = noise.setdefault(self.key(r["panel"], c), noise_of(L[r["owner"] >= 0]))
                k = self.key(r["panel"], c)
                self.noise[k] = max(self.noise.get(k, 0), noise_of(L[r["owner"] >= 0]))      # the noisiest area, for the threshold check
                y, x = find_peaks(L, 3 * s)
                progress(0.85 + 0.06 * n / len(self.regions), f"Step 4: measuring how many slices the dots span in {r['name']}")
                span, best = self.step(f"span {n} {c['index']}", self.z_tag, lambda: self._span(n, c["index"], y, x))[1]
                rows.append(pd.DataFrame(dict(region=n, panel=r["panel"]["name"], gene=c["label"], channel=c["index"],
                                              y=y, x=x, height=L[y, x], cell=self.cells[n]["cell"][y, x],
                                              blob=blob_step(r["flat"][c["index"]], p["sigma"])[y, x] / L[y, x], span=span, slice=best)))
        every = cand = pd.concat(rows, ignore_index=True)
        if p["edge_on"]:
            cand = cand[cand.blob < p["edge_max"]].reset_index(drop=True)
        self.candidates = cand

        # --- the threshold of each gene
        self.thresholds = {}
        for g in self.panels.values():
            for c in g["genes"]:
                k = self.key(g, c)
                partner = self.control_channel(c)
                if partner:
                    nc, nc_gene = partner
                    n_cells = sum(len(q["table"]) for r, q in zip(self.regions, self.cells) if r["panel"] is nc)
                    h = cand[(cand.panel == nc["name"]) & (cand.gene == nc_gene["label"]) & (cand.cell > 0)].height
                    h = np.sort(h.values)[::-1]
                    allowed = int(p["nc_dots"] * n_cells)
                    auto = float(h[allowed]) if len(h) > allowed else 3 * noise[k]
                    how = "negative control"
                else:
                    auto, how = p["noise_k"] * noise[k], "noise (no control)"
                manual = p["thresholds"].get(k)
                self.thresholds[k] = dict(value=manual or auto, auto=auto, how="your value" if manual else how)
        values = {k: v["value"] for k, v in self.thresholds.items()}
        dots = cand[cand.height > (cand.panel + "|" + cand.gene).map(values)].copy()
        strong = every[every.height > (every.panel + "|" + every.gene).map(values)]
        self.edges = (strong.blob >= p["edge_max"]).groupby(strong.panel + "|" + strong.gene).mean().to_dict()     # share of blob edges

        # --- glowing debris
        progress(0.92, "Step 4: looking for glowing debris")
        self.shift = self._colour_shift(cand, dots)
        dots["yc"] = dots.y - dots.channel.map({c: v[0] for c, v in self.shift.items()})
        dots["xc"] = dots.x - dots.channel.map({c: v[1] for c, v in self.shift.items()})
        dots["glow"], dots["chance"] = False, 0.0
        for (region, channel), me in dots.groupby(["region", "channel"]):
            other = dots[(dots.region == region) & (dots.channel != channel)]
            if len(other):
                tree, xy = cKDTree(other[["yc", "xc"]].values), me[["yc", "xc"]].values
                dots.loc[me.index, "glow"] = tree.query(xy)[0] <= p["af_radius"]
                # the same test with the dots moved aside shows how many would be removed by pure chance
                moved = [np.mean(tree.query(xy + d)[0] <= p["af_radius"]) for d in ((19, 0), (-19, 0), (0, 19), (0, -19))]
                dots.loc[me.index, "chance"] = float(np.mean(moved))
        # the same for every weaker candidate, so that other thresholds can be tested fairly
        cand["yc"] = cand.y - cand.channel.map({c: v[0] for c, v in self.shift.items()})
        cand["xc"] = cand.x - cand.channel.map({c: v[1] for c, v in self.shift.items()})
        cand["glow"] = False
        for (region, channel), me in cand.groupby(["region", "channel"]):
            other = dots[(dots.region == region) & (dots.channel != channel)]
            if len(other):
                cand.loc[me.index, "glow"] = cKDTree(other[["yc", "xc"]].values).query(me[["yc", "xc"]].values)[0] <= p["af_radius"]
        keep_doubles = p["pair_on"] and p["pair_count"] == "count"
        remove = self.removing = p["af_on"] and not keep_doubles
        self.doubles, self.double_table = self._double_spots(dots) if p["pair_on"] else (None, [])
        self.glow_table = []
        for g in self.panels.values():
            for c in g["genes"]:
                d = dots[(dots.panel == g["name"]) & (dots.gene == c["label"])]
                th = self.thresholds[self.key(g, c)]
                self.glow_table.append({
                    "Panel": g["name"], "Gene": c["label"], "Threshold": round(th["value"]), "Threshold from": th["how"],
                    "Dots above threshold": len(d), "Glowing specks": int(d.glow.sum()),
                    "% specks": round(100 * d.glow.mean(), 1) if len(d) else 0.0,
                    "% expected by chance": round(100 * d.chance.mean(), 1) if len(d) else 0.0,
                    "Specks removed": "yes" if remove else "no"})
        return dots[~dots.glow].copy() if remove else dots

    def _double_spots(self, dots):
        """Spots with two fluorophores: a dot of gene A and a dot of gene B that are each other's nearest neighbour.

        Returns every spot, and a table that compares each panel with chance and with the negative control.
        """
        radius, spots, table = self.p["af_radius"], [], []

        def partners(A, B, move=(0, 0)):
            """For each dot of A: the row of its partner in B, or -1."""
            if not len(A) or not len(B):
                return np.full(len(A), -1)
            a, b = A[["yc", "xc"]].values + move, B[["yc", "xc"]].values
            dist, j = cKDTree(b).query(a)
            back = cKDTree(a).query(b)[1]
            return np.where((dist <= radius) & (back[j] == np.arange(len(a))), j, -1)

        for n, r in enumerate(self.regions):
            here = dots[dots.region == n]
            for a, b in combinations(r["panel"]["genes"], 2):
                A, B = (here[here.gene == c["label"]].reset_index(drop=True) for c in (a, b))
                j = partners(A, B)
                A2, B2 = A[j >= 0].reset_index(drop=True), B.iloc[j[j >= 0]].reset_index(drop=True)
                limit = [self.thresholds[self.key(r["panel"], c)]["value"] for c in (a, b)]
                chance = np.mean([(partners(A, B, m) >= 0).sum() for m in ((19, 0), (-19, 0), (0, 19), (0, -19))])
                spots.append(pd.DataFrame(dict(
                    region=n, panel=r["panel"]["name"], area=r["name"], gene_a=a["label"], gene_b=b["label"],
                    y=(A2.yc + B2.yc) / 2, x=(A2.xc + B2.xc) / 2, cell=A2.cell, slice_a=A2.slice, slice_b=B2.slice,
                    strength=np.minimum(A2.height / limit[0], B2.height / limit[1]))))
                known = (A2.slice > 0) & (B2.slice > 0)
                table.append(dict(panel=r["panel"], a=a, b=b, spots=len(A2), chance=chance, gap=(A2.slice - B2.slice)[known].abs().tolist()))
        rate = {}                                              # spots per 100 cells in the control, for each pair of colours
        rows = []
        for g in self.control + self.samples:
            cells = max(sum(len(c["table"]) for r, c in zip(self.regions, self.cells) if r["panel"] is g), 1)
            for a, b in combinations(g["genes"], 2):
                part = [t for t in table if t["panel"] is g and t["a"] is a and t["b"] is b]
                k, chance = sum(t["spots"] for t in part), sum(t["chance"] for t in part)
                per100, gap = 100 * k / cells, [v for t in part for v in t["gap"]]
                if g["control"]:
                    rate[(g["name"], a["label"], b["label"])] = (k, cells)
                    nc, verdict = None, "this is the control"
                else:
                    pa, pb = self.control_channel(a), self.control_channel(b)
                    nc = rate.get((pa[0]["name"], pa[1]["label"], pb[1]["label"])) if pa and pb and pa[0] is pb[0] else None
                    if k < 5:
                        verdict = "too few to say"
                    elif k < 2 * chance:
                        verdict = "probably chance"
                    elif nc is None:
                        verdict = "unknown (no control)"
                    else:
                        # are there clearly more spots per cell than in the control? (exact test for two counts)
                        pv = stats.binomtest(k, k + nc[0], cells / (cells + nc[1]), alternative="greater").pvalue
                        verdict = "possibly real, check by eye" if pv < 0.01 else "not clearly more than in the control"
                rows.append({"Panel": g["name"], "Gene A": a["label"], "Gene B": b["label"], "Double-colour spots": k,
                             "Expected by chance": round(float(chance), 1), "Per 100 cells": round(per100, 1),
                             "Z gap between the two dots, usual (slices)": round(float(np.median(gap)), 1) if gap else None,
                             "Control: per 100 cells": None if nc is None else round(100 * nc[0] / nc[1], 1), "What they probably are": verdict})
        return pd.concat(spots, ignore_index=True) if spots else None, rows

    def _colour_shift(self, cand, dots):
        """How far is one colour shifted from another? Returns {channel: (dy, dx)} in pixels.

        Glowing debris shows up in every colour, so it works as a ruler. For each pair of channels we collect the
        steps between neighbouring dots. Dots that are close by chance give steps in all directions; a real shift
        gives the same step again and again, which is a sharp peak.
        """
        chans = sorted({c["index"] for g in self.panels.values() for c in g["genes"]})
        R = 6
        yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
        disk = yy ** 2 + xx ** 2 <= R * R
        rows, by, bx = [], [], []
        for a, b in combinations(chans, 2):
            H = np.zeros((2 * R + 1, 2 * R + 1))
            for n, r in enumerate(self.regions):
                source = cand if r["panel"]["control"] else dots
                source = source[source.region == n]
                if r["panel"]["control"]:
                    source = source.sort_values("height", ascending=False).groupby("channel").head(400)
                A, B = (source[source.channel == c][["y", "x"]].values for c in (a, b))
                if len(A) and len(B):
                    for q, hits in zip(A, cKDTree(B).query_ball_point(A, R)):
                        for h in hits:
                            dy, dx = (B[h] - q).astype(int)
                            H[dy + R, dx + R] += 1
            box = ndi.uniform_filter(H, 3, mode="constant") * 9
            usual = float(np.median(box[disk]))
            cy, cx = np.unravel_index(np.argmax(np.where(disk, box, 0)), H.shape)
            if box[cy, cx] >= 20 and box[cy, cx] > 4 * max(usual, 1):
                win = np.s_[max(cy - 1, 0):cy + 2, max(cx - 1, 0):cx + 2]
                w = np.clip(H[win] - usual / 9, 0, None)
                row = np.zeros(len(chans))
                row[chans.index(b)], row[chans.index(a)] = 1, -1
                rows.append(row)
                by.append(float((w * yy[win]).sum() / w.sum()))
                bx.append(float((w * xx[win]).sum() / w.sum()))
        if not rows:
            return {c: (0.0, 0.0) for c in chans}
        y, x = (np.linalg.lstsq(np.array(rows), np.array(v), rcond=None)[0] for v in (by, bx))
        linked = np.abs(np.array(rows)).sum(0) > 0
        ref = int(np.argmax(linked))                          # shifts are given relative to the first gene colour
        return {c: (float(y[i] - y[ref]), float(x[i] - x[ref])) if linked[i] else (0.0, 0.0) for i, c in enumerate(chans)}

    # ------------------------------------------------------------------ 5. results
    def need(self, panel, gene):
        """How many dots make a cell positive for this gene."""
        return int(self.p["min_dots_gene"].get(self.key(panel, gene), self.p["min_dots"]))

    def _control_counts(self, gene, threshold):
        """Dots per cell in the negative control, using the threshold of `gene` so that the comparison is fair."""
        nc, nc_gene = self.control_channel(gene)
        own = self.thresholds[self.key(nc, nc_gene)]["value"]
        source = self.candidates if threshold < own else self.dots
        if threshold < own and self.removing:
            source = source[~source.glow]
        source = source[(source.panel == nc["name"]) & (source.gene == nc_gene["label"]) & (source.height > threshold)]
        t = self.per_panel[nc["name"]]
        t = t[t.counted]
        hits = source.groupby(["region", "cell"]).size().to_dict()
        return np.array([hits.get((a, b), 0) for a, b in zip(t.region, t.cell)] or [0])

    def summarise(self, progress):
        progress(0.95, "Step 6: counting dots in every cell")
        self.region_tables = []
        for n, (r, c) in enumerate(zip(self.regions, self.cells)):
            t = c["table"].copy()
            t.insert(0, "area", r["name"])
            t.insert(0, "panel", r["panel"]["name"])
            t["region"] = n
            d = self.dots[(self.dots.region == n) & (self.dots.cell > 0)]
            positive = []
            for g in r["panel"]["genes"]:
                count = d[d.gene == g["label"]].groupby("cell").size()
                t[f"dots {g['label']}"] = t.cell.map(count).fillna(0).astype(int)
                positive.append(np.where(t[f"dots {g['label']}"] >= self.need(r["panel"], g), g["label"], ""))
            t["expresses"] = [" + ".join(x for x in row if x) or "none" for row in zip(*positive)]
            t["counted"] = ~t.clump.astype(bool) | self.p["use_clumps"]
            self.region_tables.append(t)
        self.per_panel = {
            g["name"]: pd.concat([t for t, r in zip(self.region_tables, self.regions) if r["panel"] is g], ignore_index=True)
            for g in self.panels.values()}
        self.gene_table, self.combo_table, self.pair_stats, self.gap_table = [], [], [], []
        for g in self.panels.values():
            t = self.per_panel[g["name"]]
            t = t[t.counted]
            self._gene_rows(g, t)
            for combo, k in t.expresses.value_counts().items():
                self.combo_table.append({"Panel": g["name"], "Genes in the cell": combo, "Cells": int(k),
                                         "% of cells": round(100 * k / len(t), 1)})
            if not g["control"]:
                self._pair_rows(g, t)
        self.span_table = [self._span_row(g, c) for g in self.panels.values() for c in g["genes"]]
        self.checks = [self._check_threshold(g, c) for g in self.samples for c in g["genes"] if self.control_channel(c)]
        return True

    def _span_row(self, g, c):
        """How many dots were counted, where in the stack they lie, and how many slices they span. For information only."""
        d = self.dots[(self.dots.panel == g["name"]) & (self.dots.gene == c["label"])]
        known = d.span[d.span > 0]
        low, mid, high = np.percentile(known, [10, 50, 90]).round().astype(int) if len(known) else (None,) * 3
        a, b = np.percentile(d.slice, [5, 95]).round().astype(int) if len(d) else (None, None)
        share = lambda m: round(100 * float(m.mean()), 1) if len(m) else None
        return {"Panel": g["name"], "Gene": c["label"], "Dots found": len(d), "Dots inside cells": int((d.cell > 0).sum()),
                "Slices where the dots lie (90% of them)": f"{a} to {b}" if len(d) else None,
                "Slices per dot (usual)": mid, "Slices per dot (80% of them)": f"{low} to {high}" if len(known) else None,
                "Dots within 3 slices (%)": share(known <= 3), "Cut off by the stack, not measured (%)": share(d.span == 0)}

    def brightest(self, g):
        """The highest value the camera can give (an overexposed pixel). A 12-bit camera stops at 4095, not at 65535."""
        bits = str(g["files"][0].get("meta", {}).get("values", {}).get("bits", ""))
        if bits.split("-")[0].isdigit() and 8 <= int(bits.split("-")[0]) <= 16:
            return 2 ** int(bits.split("-")[0]) - 1
        raw = next((t["raw"] for t in getattr(self, "tiles", []) if t["panel"] == g["name"]), None)
        return np.iinfo(raw.dtype).max if raw is not None and np.issubdtype(raw.dtype, np.integer) else 65535

    def _check_threshold(self, g, c):
        """Is the threshold of this gene sensible? Test lower ones, and compare slide and negative control each time.

        Lowering a threshold always gives more dots. It is only better if the slide gains many more than the control.
        Every area is judged alone, because a gene can be present in one area and absent in another.
        """
        key, now, need = self.key(g, c), self.thresholds[self.key(g, c)]["value"], self.need(g, c)
        nc, nc_gene = self.control_channel(c)
        lowest = 6 * max(self.noise[key], self.noise[self.key(nc, nc_gene)])           # below this it is only noise
        steps = [now] + [float(f"{now * f:.2g}") for f in (0.85, 0.7, 0.6, 0.5, 0.4, 0.3)]
        steps = [s for i, s in enumerate(steps) if i == 0 or (s >= lowest and s < steps[i - 1])]
        t = self.per_panel[g["name"]]
        t = t[t.counted]
        mine = self.candidates[(self.candidates.panel == g["name"]) & (self.candidates.gene == c["label"])]
        if self.removing:
            mine = mine[~mine.glow]
        rows, best, start, most = [], None, {}, {}
        for s in steps:
            hits = mine[mine.height > s].groupby(["region", "cell"]).size().to_dict()
            v = np.array([hits.get((a, b), 0) for a, b in zip(t.region, t.cell)], int)
            q = self._control_counts(c, s)
            for n in sorted({need, *(k for k in (5, 10) if k > need)}):
                false = 100 * float((q >= n).mean())
                careful = 100 * float(((q >= n).sum() + 2) / (len(q) + 4))        # a small control can look clean by luck
                for region in t.region.unique():
                    w = v[(t.region == region).values]
                    pos, real = 100 * float((w >= n).mean()), float(w.mean() - q.mean())
                    start.setdefault((region, n), pos)
                    first = most.setdefault(region, (real, float(w.mean())))
                    row = {"Panel": g["name"], "Gene": c["label"], "Area": self.regions[region]["name"], "Threshold": round(s),
                           "Dots needed": n, "Dots per cell": round(float(w.mean()), 2), "Control: dots per cell": round(float(q.mean()), 2),
                           "% positive": round(pos, 1), "Control: % positive": round(false, 1), "Note": "used now" if s == now and n == need else ""}
                    rows.append(row)
                    better = (s < now and real >= 0.5 and real >= 1.5 * max(first[0], 0) and w.mean() >= 2.5 * q.mean() and false <= 2
                              and pos >= 5 * false and (w >= n).sum() >= 10 and pos >= 2 * start[region, need] and pos - start[region, need] >= 3)
                    score = pos - 5 * careful
                    if better and score > 0 and (best is None or score > best["score"]):
                        best = dict(score=score, row=row, threshold=round(s), need=n, area=row["Area"], region=region,
                                    lost=round(100 * (1 - max(first[0], 0) / real)), before=round(start[region, need], 1))
        if best:
            best["row"]["Note"] = "suggested"
        false = 100 * float((self._control_counts(c, now) >= need).mean())
        top = self.brightest(g)
        full = max(float((self.regions[i]["flat"][c["index"]] >= top).mean()) * 100 for i in t.region.unique()) if len(t) else 0
        return dict(key=key, panel=g["name"], gene=c["label"], now=round(now), need=need, best=best, false=round(false, 1), rows=rows,
                    edges=round(100 * self.edges.get(self.key(nc, nc_gene), 0)), full=round(full, 1),
                    verdict="too strict" if best else "too loose" if false > 5 else "fine")

    def _gene_rows(self, g, t):
        for c in g["genes"]:
            v = t[f"dots {c['label']}"]
            row = {"Panel": g["name"], "Gene": c["label"], "Cells counted": len(t),
                   "Dots per cell (mean)": round(float(v.mean()), 2) if len(t) else 0.0,
                   "Positive cells": int((v >= self.need(g, c)).sum()),
                   "% positive": round(100 * float((v >= self.need(g, c)).mean()), 1) if len(t) else 0.0,
                   "Control: dots per cell": None, "Control: % positive": None, "Times above control": None}
            if g["control"]:
                row["Signal"] = "this is the control"
            elif not self.control_channel(c):
                row["Signal"] = "unknown (no control)"
            else:
                nc = self._control_counts(c, self.thresholds[self.key(g, c)]["value"])
                base = max(float(nc.mean()), 0.5 / len(nc))      # avoids dividing by zero
                ratio = float(v.mean()) / base if len(t) else 0.0
                row.update({"Control: dots per cell": round(float(nc.mean()), 2),
                            "Control: % positive": round(100 * float((nc >= self.need(g, c)).mean()), 1),
                            "Times above control": round(ratio, 1),
                            "Signal": "strong" if ratio >= 10 and v.mean() >= 1 else "weak (few dots)" if ratio >= 2.5 else "not above background"})
                # A gene can be present in one area only, or in a few cells. The average of the whole slide hides that,
                # so the positive cells of each area are also compared with the control.
                hit, false = v >= self.need(g, c), float((nc >= self.need(g, c)).mean())
                clear = [a for a, h in hit.groupby(t.area) if h.sum() >= 10 and h.mean() >= max(0.05, 5 * false)]
                if row["Signal"] == "not above background" and clear:
                    row["Signal"] = "weak (only in some cells)" if len(clear) == t.area.nunique() else f"weak (only in {', '.join(clear)})"
            areas = v.ge(self.need(g, c)).groupby(t.area).mean() if len(t) else []
            row["% positive in each area"] = ", ".join(f"{a.replace(g['name'], '').strip(' ()')}: {100 * h:.1f}" for a, h in areas.items()) if len(areas) > 1 else None
            self.gene_table.append(row)

    def _pair_rows(self, g, t):
        """Are two genes in the same cell more often than chance would give?"""
        n = len(t)
        for a, b in combinations(g["genes"], 2):
            A, B = (t[f"dots {c['label']}"] >= self.need(g, c) for c in (a, b))
            both, na, nb = int((A & B).sum()), int(A.sum()), int(B.sum())
            expected = na * nb / n if n else 0
            pv = stats.fisher_exact([[both, na - both], [nb - both, n - na - nb + both]])[1] if n else 1
            if min(na, nb) < 5:
                verdict = "too few positive cells"
            elif pv >= 0.05:
                verdict = "as expected by chance"
            else:
                verdict = "more than chance" if both > expected else "less than chance"
            self.pair_stats.append({"Panel": g["name"], "Gene A": a["label"], "Gene B": b["label"], "Cells with A": na,
                                    "Cells with B": nb, "Cells with both": both, "Expected by chance": round(expected, 1),
                                    "p-value (Fisher)": float(f"{pv:.2g}"), "Together": verdict,
                                    **self._gaps(g, a, b, t[A & B])})

    def _gaps(self, g, a, b, cells):
        """How far apart in depth are the dots of two genes that are in the same cell? For information only.

        The app looks at a flat picture, so two cells on top of each other look like one cell. For each cell, the gap is
        the distance between the middle slice (median) of the dots of A and that of B. Every cell goes into `gap_table`.
        """
        step, rows = g["zstep"], []
        um = lambda v: round(float(v) * step, 1) if step else None
        for q in cells.itertuples():
            r = self.regions[q.region]
            d = self.dots[(self.dots.region == q.region) & (self.dots.cell == q.cell) & (self.dots.slice > 0)]
            # Slice 5 of one image can be at another height than slice 5 of the next image. So a cell on a seam uses one image only.
            image = r["owner"][d.y, d.x]
            choice = [(d.slice[(d.gene == a["label"]) & (image == i)], d.slice[(d.gene == b["label"]) & (image == i)]) for i in np.unique(image)]
            A, B = max(choice, key=lambda c: (min(len(c[0]), len(c[1])), len(c[0]) + len(c[1])), default=((), ()))
            if not len(A) or not len(B):
                continue
            gap = abs(float(A.median()) - float(B.median()))
            # Are the two groups of slices different, or could this gap be luck? (rank test; 3 slices is more than the colours differ by themselves)
            apart = gap >= 3 and stats.mannwhitneyu(A, B).pvalue < 0.01
            rows.append({"Panel": g["name"], "Area": q.area, "Cell": int(q.cell), "Gene A": a["label"], "Gene B": b["label"],
                         "Dots of A": len(A), "Dots of B": len(B), "Slices of A": f"{A.min()} to {A.max()}", "Slices of B": f"{B.min()} to {B.max()}",
                         "Middle slice of A": float(A.median()), "Middle slice of B": float(B.median()),
                         "Z gap (slices)": gap, "Z gap (µm)": um(gap), "Clearly different depths": "yes" if apart else "not clear"})
        self.gap_table = sorted(self.gap_table + rows, key=lambda q: -q["Z gap (slices)"])
        gaps = [q["Z gap (slices)"] for q in rows]
        low, mid, high = np.percentile(gaps, [10, 50, 90]) if gaps else (None,) * 3
        return {"Z gap, usual (slices)": round(float(mid), 1) if gaps else None, "Z gap, usual (µm)": um(mid) if gaps else None,
                "Z gap, 80% of cells (slices)": f"{low:.1f} to {high:.1f}" if gaps else None,
                "Cells with clearly different depths": sum(q["Clearly different depths"] == "yes" for q in rows) if gaps else None}
