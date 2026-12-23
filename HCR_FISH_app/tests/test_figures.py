"""Every figure and every layer of the zoom viewer can be drawn."""
import io
import unittest

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from PIL import Image  # noqa: E402

import synthetic  # noqa: E402

PNG = b"\x89PNG"


class TestFigures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.P, cls.painter, _, _ = synthetic.analysed()
        cls.figs = cls.painter.catalogue()

    def tearDown(self):
        plt.close("all")

    def test_catalogue(self):
        ids = [f["id"] for f in self.figs]
        self.assertEqual(len(ids), len(set(ids)))
        for f in self.figs:
            self.assertTrue(f["title"] and f["caption"], f["id"])
        # Two genes in one cell: the overview and the close-ups of these cells are there
        self.assertIn("multi_map|0", ids)
        self.assertIn("multi_cells|0", ids)
        # but not for the negative control, which has no positive cells
        self.assertNotIn("multi_map|1", ids)

    def test_every_figure_is_drawn(self):
        for f in self.figs:
            with self.subTest(f["id"]):
                data = self.painter.save(f["id"], "png", 72)
                self.assertTrue(data.startswith(PNG))
                plt.close("all")

    def test_other_formats(self):
        self.assertTrue(self.painter.save("positive", "pdf", 72).startswith(b"%PDF"))
        self.assertIn(b"<svg", self.painter.save("positive", "svg", 72)[:500])

    def test_unknown_figure(self):
        with self.assertRaises(KeyError):
            self.painter.save("nothing|7")

    def test_saved_figures_are_sharp(self):
        """The final image keeps every pixel of the microscope image, even at a low requested sharpness."""
        im = Image.open(io.BytesIO(self.painter.save("final|0", "png", 50)))
        self.assertGreaterEqual(max(im.size), synthetic.SIZE)


class TestViewer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.P, cls.painter, _, _ = synthetic.analysed()

    def test_layers_have_the_size_of_the_image(self):
        for name in ("map", "outline", "dots", "0", "1", "2"):
            with self.subTest(name):
                im = Image.open(io.BytesIO(self.painter.viewer_layer(0, name)))
                self.assertEqual(im.size, (synthetic.SIZE, synthetic.SIZE))

    def test_unknown_channel(self):
        with self.assertRaises(KeyError):
            self.painter.viewer_layer(0, "9")


if __name__ == "__main__":
    unittest.main()
