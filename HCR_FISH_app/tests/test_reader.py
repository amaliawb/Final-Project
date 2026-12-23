"""Reading image files, and guessing which channel is which gene."""
import unittest

import numpy as np
import tifffile

import synthetic
import reader


class TestNames(unittest.TestCase):
    def test_gene_names_come_from_the_file_name(self):
        self.assertEqual(reader.names_in_filename("slide2_s100a9-647_CSF3R-a594_KRT13-546_WGA-488.nd2"),
                         {"647": "S100A9", "594": "CSF3R", "546": "KRT13", "488": "WGA"})

    def test_similar_dyes_are_grouped(self):
        # Alexa 555 is imaged in the same channel as 546, and 633 in the same as 647
        self.assertEqual(reader.names_in_filename("x_ACTB-555_GAPDH-af633.tif"), {"546": "ACTB", "647": "GAPDH"})

    def test_file_name_without_genes(self):
        self.assertEqual(reader.names_in_filename("slide3_NC.nd2"), {})

    def test_dye_from_wavelength(self):
        self.assertEqual(reader.dye_from_wavelength(461), "405")
        self.assertEqual(reader.dye_from_wavelength(520), "488")
        self.assertEqual(reader.dye_from_wavelength(570), "546")
        self.assertEqual(reader.dye_from_wavelength(620), "594")
        self.assertEqual(reader.dye_from_wavelength(670), "647")
        self.assertIsNone(reader.dye_from_wavelength(None))

    def test_dye_from_channel_name(self):
        self.assertEqual(reader.dye_from_name("DAPI"), "405")
        self.assertEqual(reader.dye_from_name("Cy3"), "546")
        self.assertEqual(reader.dye_from_name("Cy5"), "647")
        self.assertEqual(reader.dye_from_name("mCherry"), "594")
        self.assertIsNone(reader.dye_from_name("Channel 1"))


class TestDescribe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = synthetic.make_folder(synthetic.WORK / "reader")

    def test_imagej_file(self):
        f = reader.describe(self.folder / "slide1_ACTB-546_GAPDH-647.tif")
        self.assertEqual((f["positions"], f["z"], len(f["channels"]), f["height"], f["width"]),
                         (1, synthetic.SLICES, 3, synthetic.SIZE, synthetic.SIZE))
        self.assertAlmostEqual(f["px"], synthetic.PX)
        self.assertAlmostEqual(f["zstep"], synthetic.ZSTEP)
        self.assertTrue(f["calibrated"])
        self.assertEqual(f["panel"], "slide1")
        self.assertFalse(f["control"])

    def test_negative_control_is_recognised_by_its_name(self):
        f = reader.describe(self.folder / "slide9_NC.tif")
        self.assertTrue(f["control"])
        self.assertEqual(f["panel"], "Negative control")

    def test_microscope_settings_table(self):
        v = reader.describe(self.folder / "slide9_NC.tif")["meta"]["values"]
        self.assertEqual(v["z"], str(synthetic.SLICES))
        self.assertEqual(v["depth"], f"{(synthetic.SLICES - 1) * synthetic.ZSTEP:g} µm")     # (slices - 1) x step
        self.assertEqual(v["field"], "80 x 80 µm")

    def test_file_without_pixel_size_uses_a_guess(self):
        path = synthetic.WORK / "reader" / "nosize.tif"
        tifffile.imwrite(path, np.zeros((2, 2, 32, 32), np.uint16), metadata={"axes": "ZCYX"})
        f = reader.describe(path)
        self.assertFalse(f["calibrated"])
        self.assertGreater(f["px"], 0)

    def test_several_positions_in_one_tiff(self):
        path = synthetic.WORK / "reader" / "positions.tif"
        tifffile.imwrite(path, np.zeros((3, 2, 2, 32, 40), np.uint16), metadata={"axes": "QZCYX"})
        f = reader.describe(path)
        self.assertEqual((f["positions"], f["z"], len(f["channels"]), f["height"], f["width"]), (3, 2, 2, 32, 40))

    def test_colour_pictures_are_refused(self):
        path = synthetic.WORK / "reader" / "photo.tif"
        tifffile.imwrite(path, np.zeros((32, 32, 3), np.uint8), photometric="rgb")
        with self.assertRaises(ValueError):
            reader.describe(path)


class TestGeneNamesForTiff(unittest.TestCase):
    """A .tif file often does not say which dye is in which channel. The names in the file name are then used in the usual order."""

    def write(self, name, channels):
        path = synthetic.WORK / "names" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        tifffile.imwrite(path, np.zeros((2, channels, 16, 16), np.uint16), imagej=True, metadata={"axes": "ZCYX"})
        return reader.describe(path)

    def roles(self, f):
        return [(c["role"], c["label"]) for c in f["channels"]]

    def test_names_from_the_file_name(self):
        f = self.write("slide1_ACTB-546_GAPDH-647.tif", 3)
        self.assertTrue(f["guessed"])
        self.assertEqual(self.roles(f), [("nuclei", "DAPI"), ("gene", "ACTB"), ("gene", "GAPDH")])

    def test_order_of_the_names_in_the_file_name_does_not_matter(self):
        f = self.write("slide1_GAPDH-647_ACTB-546.tif", 3)
        self.assertEqual(self.roles(f), [("nuclei", "DAPI"), ("gene", "ACTB"), ("gene", "GAPDH")])

    def test_many_colours_with_wga(self):
        f = self.write("slide2_s100a9-647_CSF3R-a594_KRT13-546_WGA-488.tif", 5)
        self.assertEqual(self.roles(f), [("nuclei", "DAPI"), ("membrane", "WGA"), ("gene", "KRT13"), ("gene", "CSF3R"), ("gene", "S100A9")])

    def test_no_guess_if_the_number_of_names_does_not_fit(self):
        for name, n in (("slide1_ACTB-546.tif", 3), ("slide1_ACTB-546_GAPDH-647.tif", 2), ("slide9_NC.tif", 3)):
            f = self.write(name, n)
            self.assertFalse(f["guessed"], name)
            self.assertNotIn("ACTB", [c["label"] for c in f["channels"]], name)

    def test_the_fake_images_need_no_manual_setup(self):
        f = reader.describe(synthetic.make_folder(synthetic.WORK / "auto") / "slide1_ACTB-546_GAPDH-647.tif")
        self.assertEqual(self.roles(f), self.roles(synthetic.as_user(reader.describe(f["path"]))))


class TestScan(unittest.TestCase):
    def test_a_broken_file_does_not_stop_the_others(self):
        folder = synthetic.make_folder(synthetic.WORK / "scan")
        (folder / "broken.tif").write_bytes(b"this is not an image")
        (folder / "notes.txt").write_text("not an image either")
        files, problems = reader.scan(folder)
        self.assertEqual(sorted(f["file"] for f in files), ["slide1_ACTB-546_GAPDH-647.tif", "slide9_NC.tif"])
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("broken.tif"))

    def test_missing_folder(self):
        with self.assertRaises(ValueError):
            reader.scan(synthetic.WORK / "does not exist")


class TestLoad(unittest.TestCase):
    def test_pixels_come_back_in_the_right_order(self):
        path = synthetic.WORK / "reader" / "order.tif"
        data = np.arange(2 * 3 * 2 * 8 * 10, dtype=np.uint16).reshape(2, 3, 2, 8, 10)      # (position, Z, C, Y, X)
        tifffile.imwrite(path, data, metadata={"axes": "QZCYX"})
        info = reader.describe(path)
        first = reader.load(info)
        np.testing.assert_array_equal(first, data)
        again = reader.load(info)                       # the second time it comes from the fast local copy
        np.testing.assert_array_equal(again, data)


if __name__ == "__main__":
    unittest.main()
