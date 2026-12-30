"""Step 5 (the Z-stack, the circles and the threshold plot) and the Spearman correlation of step 6, on the fake images."""
import io
import json
import unittest
from unittest import mock

import numpy as np
from PIL import Image
from scipy import stats
from tornado.testing import AsyncHTTPTestCase

import synthetic
import params
import server

BOTH = set(synthetic.GENE_A_CELLS) & set(synthetic.GENE_B_CELLS)
EITHER = set(synthetic.GENE_A_CELLS) | set(synthetic.GENE_B_CELLS)


def png(data):
    return Image.open(io.BytesIO(data))


def counted_at(d, threshold):
    """What the page circles at a threshold (app.js, zCounted): stronger than it, and not a glowing speck."""
    D = d["dots"]
    return [i for i, h in enumerate(D["h"]) if h > threshold and not (d["removing"] and D["glow"][i])]


class TestStep(unittest.TestCase):
    def test_step_comes_before_the_results(self):
        ids = [k for k, _ in params.STEPS]
        self.assertEqual(ids.index("zcheck"), ids.index("results") - 1)
        self.assertEqual(ids.index("zcheck"), ids.index("dots") + 1)


class TestZCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.P, cls.painter, cls.p, _ = synthetic.analysed()

    def genes(self):
        for i, r in enumerate(self.P.regions):
            for c in r["panel"]["genes"]:
                yield i, r, c

    def test_circles_at_the_used_threshold_are_the_counted_dots(self):
        for i, r, c in self.genes():
            d = self.painter.zcheck(i, c["index"])
            f, D = d["scale"], d["dots"]
            shown = sorted((round(D["y"][k] * f - 0.5), round(D["x"][k] * f - 0.5)) for k in counted_at(d, d["threshold"]))
            dots = self.P.dots[(self.P.dots.region == i) & (self.P.dots.channel == c["index"])]
            self.assertEqual(shown, sorted(zip(dots.y.astype(int), dots.x.astype(int))), (r["name"], c["label"]))

    def test_positive_cells_on_the_page_match_the_results(self):
        P, i = self.P, 0                               # slide1 is one area, so its numbers are those of the panel
        for c in P.regions[i]["panel"]["genes"]:
            d = self.painter.zcheck(i, c["index"])
            D, per = d["dots"], {}
            for k in counted_at(d, d["threshold"]):
                if D["cell"][k] > 0:
                    per[D["cell"][k]] = per.get(D["cell"][k], 0) + 1
            positive = sum(per.get(cell, 0) >= d["need"] for cell in d["cells"])
            row = next(q for q in P.gene_table if q["Panel"] == "slide1" and q["Gene"] == c["label"])
            self.assertEqual(positive, row["Positive cells"], c["label"])

    def test_a_higher_threshold_circles_fewer_dots(self):
        d = self.painter.zcheck(0, self.P.regions[0]["panel"]["genes"][0]["index"])
        self.assertGreater(len(counted_at(d, d["threshold"])), len(counted_at(d, d["threshold"] * 3)))

    def test_the_automatic_threshold_lets_the_allowed_spots_through_the_control(self):
        for i, r, c in self.genes():
            curve = self.painter.zcheck(i, c["index"])["curve"]
            control = curve["lines"][-1]                   # the control line is last (or the only one in the control)
            self.assertIsNotNone(curve["allowed"])
            self.assertLessEqual(control["at_auto"], curve["allowed"] + 1e-9, (r["name"], c["label"]))

    def test_curves_fall_as_the_threshold_rises(self):
        for i, r, c in self.genes():
            curve = self.painter.zcheck(i, c["index"])["curve"]
            self.assertEqual(curve["t"], sorted(curve["t"]))
            self.assertTrue(curve["t"][0] <= curve["auto"] <= curve["t"][-1])
            for line in curve["lines"]:
                self.assertTrue(all(a >= b for a, b in zip(line["y"], line["y"][1:])), line["name"])

    def test_slice_picture(self):
        i, c = 0, self.P.regions[0]["panel"]["genes"][0]["index"]
        d = self.painter.zcheck(i, c)
        self.assertEqual(d["slices"], synthetic.SLICES)
        im = png(self.painter.zslice(i, c, 3))
        self.assertEqual(im.size, (d["w"], d["h"]))
        plain, blue = (np.asarray(png(self.painter.zslice(i, c, 3, nuclei=n)).convert("RGB")) for n in (False, True))
        self.assertTrue((blue[..., 2] >= plain[..., 2]).all())
        self.assertGreater(int(blue[..., 2].sum()), int(plain[..., 2].sum()))

    def test_slices_that_do_not_exist(self):
        c = self.P.regions[0]["panel"]["genes"][0]["index"]
        for z in (-1, synthetic.SLICES):
            with self.assertRaises(KeyError):
                self.painter.zslice(0, c, z)
        with self.assertRaises(KeyError):              # the nuclei channel is not a gene
            self.painter.zcheck(0, self.P.regions[0]["panel"]["nuclei"])


class TestCorrelation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.P, cls.painter, cls.p, _ = synthetic.analysed()

    def test_number_of_cells(self):
        for which, cells in (("both", BOTH), ("either", EITHER), ("all", range(len(synthetic.GRID)))):
            self.assertEqual(self.painter.correlation("slide1", "ACTB", "GAPDH", which)["n"], len(cells), which)

    def test_rho_is_spearman_of_the_dots_per_cell(self):
        t = self.P.per_panel["slide1"]
        t = t[t.counted]
        need = self.p["min_dots"]
        for which in ("both", "either", "all"):
            a, b = t["dots ACTB"] >= need, t["dots GAPDH"] >= need
            keep = {"both": a & b, "either": a | b, "all": a | ~a}[which]
            expected = stats.spearmanr(t["dots ACTB"][keep], t["dots GAPDH"][keep])
            d = self.painter.correlation("slide1", "ACTB", "GAPDH", which)
            self.assertAlmostEqual(d["rho"], float(expected.statistic), places=12)
            self.assertAlmostEqual(d["p"], float(expected.pvalue), places=12)
            self.assertEqual(sum(q["n"] for q in d["points"]), d["n"])

    def test_too_few_cells_gives_no_number(self):
        with mock.patch.object(self.P, "need", return_value=1000):           # no cell is positive
            d = self.painter.correlation("slide1", "ACTB", "GAPDH", "both")
        self.assertEqual(d["n"], 0)
        self.assertIsNone(d["rho"])
        self.assertIn("cannot be calculated", d["why"])

    def test_wrong_choices(self):
        with self.assertRaises(ValueError):
            self.painter.correlation("slide1", "ACTB", "ACTB")
        for args in (("nope", "ACTB", "GAPDH"), ("slide1", "ACTB", "XYZ"), ("slide1", "ACTB", "GAPDH", "some")):
            with self.assertRaises(KeyError):
                self.painter.correlation(*args)

    def test_picture_outlines_the_cells_with_both_genes(self):
        im = np.asarray(png(self.painter.correlation_image(0, "ACTB", "GAPDH", "both")).convert("RGB"))
        white = (im == 255).all(2)
        self.assertGreater(int(white.sum()), 100)      # white outlines: cells with both genes
        H, W = self.P.regions[0]["shape"]
        self.assertEqual(im.shape[:2], (H, W))


class TestServer(AsyncHTTPTestCase):
    def get_app(self):
        return server.make_app()

    def setUp(self):
        super().setUp()
        P, painter, settings, _ = synthetic.analysed()
        server.APP.project, server.APP.painter, server.APP.settings = P, painter, settings
        server.APP.images, server.APP.ready = {}, True
        server.APP.job = dict(running=False, progress=1.0, text="", error=None)
        self.v = server.APP.version
        self.gene = P.regions[0]["panel"]["genes"][0]["index"]

    def test_zcheck(self):
        r = self.fetch(f"/api/zcheck?v={self.v}&region=0&channel={self.gene}")
        self.assertEqual(r.code, 200)
        self.assertIn("curve", json.loads(r.body))
        self.assertEqual(self.fetch("/api/zcheck?region=0&channel=0").code, 404)       # the nuclei channel
        self.assertEqual(self.fetch("/api/zcheck?region=9&channel=1").code, 404)
        self.assertEqual(self.fetch("/api/zcheck?region=x&channel=1").code, 400)

    def test_zslice(self):
        r = self.fetch(f"/api/zslice?v={self.v}&region=0&channel={self.gene}&z=2&nuclei=1")
        self.assertEqual(r.code, 200)
        self.assertEqual(r.headers["Content-Type"], "image/png")
        self.assertEqual(self.fetch(f"/api/zslice?v={self.v}&region=0&channel={self.gene}&z=99").code, 404)
        self.assertEqual(self.fetch(f"/api/zslice?v=old&region=0&channel={self.gene}&z=2").code, 404)   # after a reload

    def test_correlation(self):
        r = self.fetch("/api/corr?panel=slide1&a=ACTB&b=GAPDH&which=either")
        self.assertEqual(r.code, 200)
        self.assertEqual(json.loads(r.body)["n"], len(EITHER))
        self.assertEqual(self.fetch("/api/corr?panel=slide1&a=ACTB&b=ACTB").code, 400)
        self.assertEqual(self.fetch("/api/corr?panel=slide1&a=ACTB&b=XYZ").code, 404)
        r = self.fetch(f"/api/corrimg?v={self.v}&region=0&a=ACTB&b=GAPDH&which=both")
        self.assertEqual(r.code, 200)
        self.assertEqual(r.headers["Content-Type"], "image/png")
        self.assertEqual(self.fetch(f"/api/corrimg?v={self.v}&region=0&a=ACTB&b=ACTB").code, 400)


if __name__ == "__main__":
    unittest.main()
