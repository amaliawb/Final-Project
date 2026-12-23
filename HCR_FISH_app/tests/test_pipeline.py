"""The analysis (steps 1 to 5) on fake images whose answer is known."""
import copy
import unittest

import numpy as np

import synthetic
import params
import pipeline
from pipeline import Project, UserError


def nearest_grid_cell(y, x):
    """Which of the 16 fake nuclei is at (y, x)?"""
    return int(np.argmin([(y - gy) ** 2 + (x - gx) ** 2 for gy, gx in synthetic.GRID]))


class TestResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.P, _, cls.p, _ = synthetic.analysed()
        cls.slide = cls.P.per_panel["slide1"]
        cls.control = cls.P.per_panel["Negative control"]

    def row(self, panel, gene):
        return next(r for r in self.P.gene_table if r["Panel"] == panel and r["Gene"] == gene)

    def test_every_nucleus_is_found(self):
        self.assertEqual(len(self.slide), 16)
        self.assertEqual(len(self.control), 16)
        self.assertFalse(self.slide.clump.any())

    def test_positive_cells(self):
        self.assertEqual(self.row("slide1", "ACTB")["Positive cells"], len(synthetic.GENE_A_CELLS))
        self.assertEqual(self.row("slide1", "GAPDH")["Positive cells"], len(synthetic.GENE_B_CELLS))

    def test_the_right_cells_are_positive(self):
        need = self.p["min_dots"]
        for gene, cells in (("ACTB", synthetic.GENE_A_CELLS), ("GAPDH", synthetic.GENE_B_CELLS)):
            positive = self.slide[self.slide[f"dots {gene}"] >= need]
            found = {nearest_grid_cell(y, x) for y, x in zip(positive.y, positive.x)}
            self.assertEqual(found, set(cells), gene)

    def test_cells_with_both_genes(self):
        both = next(r for r in self.P.combo_table if r["Panel"] == "slide1" and r["Genes in the cell"] == "ACTB + GAPDH")
        self.assertEqual(both["Cells"], len(set(synthetic.GENE_A_CELLS) & set(synthetic.GENE_B_CELLS)))
        pair = self.P.pair_stats[0]
        self.assertEqual(pair["Cells with both"], 4)

    def test_every_cell_is_in_one_combination(self):
        for panel in ("slide1", "Negative control"):
            self.assertEqual(sum(r["Cells"] for r in self.P.combo_table if r["Panel"] == panel), 16)

    def test_negative_control_has_no_positive_cells(self):
        for gene in ("ACTB", "GAPDH"):
            self.assertEqual(self.row("Negative control", gene)["Positive cells"], 0)

    def test_thresholds_come_from_the_negative_control(self):
        for k, v in self.P.thresholds.items():
            self.assertEqual(v["how"], "negative control", k)
            self.assertGreater(v["value"], 0, k)

    def test_signal_is_strong_and_threshold_check_is_fine(self):
        for gene in ("ACTB", "GAPDH"):
            self.assertEqual(self.row("slide1", gene)["Signal"], "strong")
        self.assertEqual({q["verdict"] for q in self.P.checks}, {"fine"})

    def test_z_range(self):
        self.assertEqual(self.P.zinfo["total"], synthetic.SLICES)
        self.assertLessEqual(self.P.zinfo["slices"], synthetic.SLICES)

    def test_two_genes_at_the_same_depth_have_no_z_gap_warning(self):
        self.assertEqual(self.P.pair_stats[0]["Cells with clearly different depths"], 0)


class TestReload(unittest.TestCase):
    """'Reload all results' runs again only the steps whose settings changed."""

    def test_only_changed_steps_run_again(self):
        P, _, p, _ = synthetic.analysed()
        dots, cells = P.dots, P.cells
        try:
            P.run(params.clean({"min_dots": 9}), lambda x, t: None)        # every fake cell has at most 8 dots
            self.assertIs(P.dots, dots)                                     # the dots were not searched again
            self.assertIs(P.cells, cells)
            self.assertEqual(sum(r["Positive cells"] for r in P.gene_table), 0)
        finally:
            P.run(p, lambda x, t: None)
        self.assertEqual(sum(r["Positive cells"] for r in P.gene_table if r["Panel"] == "slide1"), 18)

    def test_own_threshold_for_one_gene(self):
        P, _, p, _ = synthetic.analysed()
        try:
            P.run(params.clean({"thresholds": {"slide1|ACTB": 1e6}}), lambda x, t: None)
            self.assertEqual(P.thresholds["slide1|ACTB"]["value"], 1e6)
            row = next(r for r in P.gene_table if r["Panel"] == "slide1" and r["Gene"] == "ACTB")
            self.assertEqual(row["Positive cells"], 0)
        finally:
            P.run(p, lambda x, t: None)


class TestFileChecks(unittest.TestCase):
    """Mistakes in the file list are explained to the user, not crashed on."""

    def files(self):
        return copy.deepcopy(synthetic.analysed()[3])

    def test_nothing_selected(self):
        f = self.files()
        for x in f:
            x["use"] = False
        with self.assertRaisesRegex(UserError, "No images"):
            Project(f)

    def test_no_nuclei_channel(self):
        f = self.files()
        for x in f:
            x["channels"][0]["role"] = "ignore"
        with self.assertRaisesRegex(UserError, "nuclei"):
            Project(f)

    def test_no_gene_channel(self):
        f = self.files()
        for x in f:
            for c in x["channels"][1:]:
                c["role"] = "ignore"
        with self.assertRaisesRegex(UserError, "no gene"):
            Project(f)

    def test_gene_name_used_twice(self):
        f = self.files()
        f[0]["channels"][2]["label"] = f[0]["channels"][1]["label"]
        with self.assertRaisesRegex(UserError, "own name"):
            Project(f)

    def test_everything_is_a_control(self):
        f = self.files()
        for x in f:
            x["control"] = True
        with self.assertRaises(UserError):
            Project(f)


class TestOverexposure(unittest.TestCase):
    """The overexposure warning must use the highest value of the camera, which is not always 65535."""

    def panel(self, bits=None, dtype=np.uint16):
        P = Project.__new__(Project)
        P.tiles = [dict(panel="A", raw=np.zeros((1, 1), dtype))]
        meta = dict(values=dict(bits=bits)) if bits else {}
        return P, dict(name="A", files=[dict(meta=meta)])

    def test_12_bit_camera(self):
        P, g = self.panel("12-bit")
        self.assertEqual(P.brightest(g), 4095)

    def test_16_bit_camera(self):
        P, g = self.panel("16")
        self.assertEqual(P.brightest(g), 65535)

    def test_unknown_camera_uses_the_image_type(self):
        P, g = self.panel(None, np.uint8)
        self.assertEqual(P.brightest(g), 255)
        P, g = self.panel("unknown", np.uint16)
        self.assertEqual(P.brightest(g), 65535)


class TestLogFilter(unittest.TestCase):
    def test_a_dot_scores_high_and_smooth_glow_scores_low(self):
        im = np.full((256, 256), 1000.0)
        im += synthetic._blob(im.shape, 128, 128, 40) * 5000        # wide glow, 10 times brighter than the dot
        im += synthetic._blob(im.shape, 40, 40, 1.5) * 500          # one small dot
        L = pipeline.log_filter(im, 1.5)
        self.assertGreater(L[40, 40], 5 * abs(L[128, 128]))


if __name__ == "__main__":
    unittest.main()
