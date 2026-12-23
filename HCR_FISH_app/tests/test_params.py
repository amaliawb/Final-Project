"""The settings: defaults, and how values that come from the website are checked."""
import unittest

import synthetic  # noqa: F401  (puts the app folder on the import path)
import params


class TestSettingsList(unittest.TestCase):
    def test_every_setting_belongs_to_a_step(self):
        steps = {s for s, _ in params.STEPS}
        for p in params.PARAMS:
            self.assertIn(p["step"], steps, p["id"])
            for other in p["also"]:
                self.assertIn(other, steps, p["id"])

    def test_ids_are_unique(self):
        ids = [p["id"] for p in params.PARAMS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_setting_is_explained(self):
        for p in params.PARAMS:
            self.assertTrue(p["name"] and p["what"], p["id"])

    def test_defaults_lie_inside_their_range(self):
        for p in params.PARAMS:
            if p["kind"] in ("range", "number"):
                self.assertLessEqual(p["lo"], p["default"], p["id"])
                self.assertLessEqual(p["default"], p["hi"], p["id"])
            if p["kind"] == "choice":
                self.assertIn(p["default"], [o[0] for o in p["options"]], p["id"])


class TestClean(unittest.TestCase):
    def test_nothing_sent_gives_the_defaults(self):
        for raw in (None, {}):
            out = params.clean(raw)
            for k, v in params.DEFAULTS.items():
                self.assertEqual(out[k], v, k)
            self.assertEqual(out["thresholds"], {})
            self.assertEqual(out["min_dots_gene"], {})

    def test_numbers_are_kept_inside_their_range(self):
        out = params.clean({"min_dots": 500, "sigma": -3})
        self.assertEqual(out["min_dots"], 30)          # the highest allowed
        self.assertEqual(out["sigma"], 0.8)            # the lowest allowed

    def test_numbers_sent_as_text_are_read(self):
        self.assertEqual(params.clean({"min_dots": "5"})["min_dots"], 5)
        self.assertIsInstance(params.clean({"min_dots": "5"})["min_dots"], int)

    def test_bad_numbers_become_the_default(self):
        for bad in ("abc", None, [], "nan"):
            self.assertEqual(params.clean({"cell_radius": bad})["cell_radius"], params.DEFAULTS["cell_radius"], bad)

    def test_unknown_choices_become_the_default(self):
        self.assertEqual(params.clean({"z_mode": "sideways"})["z_mode"], "auto")
        self.assertEqual(params.clean({"z_mode": "manual"})["z_mode"], "manual")

    def test_switches(self):
        self.assertIs(params.clean({"stitch_on": 0})["stitch_on"], False)
        self.assertIs(params.clean({"edge_on": 1})["edge_on"], True)

    def test_colour_to_move(self):
        self.assertEqual(params.clean({"pair_gene": 2})["pair_gene"], "2")
        self.assertEqual(params.clean({"pair_gene": "red"})["pair_gene"], "auto")

    def test_own_thresholds_for_each_gene(self):
        out = params.clean({"thresholds": {"slide1|ACTB": "40", "slide1|GAPDH": "", "slide2|X": -5, "slide2|Y": "abc"}})
        self.assertEqual(out["thresholds"], {"slide1|ACTB": 40.0})

    def test_infinity_and_nan_are_not_accepted_as_thresholds(self):
        out = params.clean({"thresholds": {"a|b": "inf", "a|c": float("inf"), "a|d": "nan"}, "min_dots_gene": {"a|b": "1e999"}})
        self.assertEqual(out["thresholds"], {})
        self.assertEqual(out["min_dots_gene"], {})


if __name__ == "__main__":
    unittest.main()
