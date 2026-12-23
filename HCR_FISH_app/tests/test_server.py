"""The web server: what the website asks for, and what it gets back.

The server runs inside the test on a free port, with the results of the fake images already loaded.
"""
import json
import unittest
from unittest import mock

from tornado.testing import AsyncHTTPTestCase

import synthetic
import server

PNG = b"\x89PNG"


def load_results():
    """Put the finished analysis of the fake images into the app, as if the user had pressed Run."""
    P, painter, settings, _ = synthetic.analysed()
    server.APP.project, server.APP.painter, server.APP.settings = P, painter, settings
    server.APP.images = {}
    server.APP.version += 1
    server.APP.ready = True
    server.APP.job = dict(running=False, progress=1.0, text="", error=None)


class ServerTest(AsyncHTTPTestCase):
    def get_app(self):
        return server.make_app()

    def setUp(self):
        super().setUp()
        load_results()

    def get(self, url, **kw):
        return self.fetch(url, **kw)

    def post(self, url, data=None, **kw):
        return self.fetch(url, method="POST", body=json.dumps(data or {}), **kw)

    def json(self, r):
        return json.loads(r.body)


class TestPages(ServerTest):
    def test_home_page(self):
        r = self.get("/")
        self.assertEqual(r.code, 200)
        self.assertIn(b"/static/app.js?v=", r.body)       # the browser never uses an old copy after an update

    def test_settings_list(self):
        d = self.json(self.get("/api/setup"))
        self.assertEqual(len(d["params"]), len(server.params.PARAMS))
        self.assertTrue(d["steps"])

    def test_other_websites_are_refused(self):
        r = self.get("/api/status", headers={"Origin": "http://evil.example"})
        self.assertEqual(r.code, 403)

    def test_browse_folders(self):
        d = self.json(self.get("/api/browse?folder=" + str(synthetic.make_folder(synthetic.WORK / "browse"))))
        self.assertEqual(d["images"], 2)
        r = self.get("/api/browse?folder=" + str(synthetic.WORK / "does not exist"))
        self.assertEqual(r.code, 400)

    def test_scan(self):
        folder = synthetic.make_folder(synthetic.WORK / "scan_server")
        d = self.json(self.post("/api/scan", dict(folder=str(folder))))
        self.assertEqual(len(d["files"]), 2)
        self.assertEqual(self.post("/api/scan", dict(folder=str(folder / "nope"))).code, 400)


class TestResults(ServerTest):
    def test_not_ready(self):
        server.APP.ready = False
        self.assertEqual(self.get("/api/state").code, 409)
        self.assertEqual(self.get("/api/fig?id=positive").code, 409)

    def test_state(self):
        d = self.json(self.get("/api/state"))
        self.assertEqual(len(d["regions"]), 2)
        self.assertEqual({g["gene"] for g in d["genes"]}, {"ACTB", "GAPDH"})
        self.assertIn("results", d["notes"])

    def test_figure(self):
        r = self.get(f"/api/fig?id=positive&v={server.APP.version}")
        self.assertEqual(r.code, 200)
        self.assertTrue(r.body.startswith(PNG))

    def test_figure_download_has_a_file_name(self):
        r = self.get("/api/fig?id=positive&fmt=svg&save=1")
        self.assertIn("attachment", r.headers["Content-Disposition"])

    def test_unknown_figure_or_format(self):
        self.assertEqual(self.get("/api/fig?id=nothing").code, 404)
        self.assertEqual(self.get("/api/fig?id=positive&fmt=exe").code, 400)

    def test_figure_of_an_old_version_is_not_drawn(self):
        r = self.get(f"/api/fig?id=positive&v={server.APP.version - 1}")
        self.assertEqual(r.code, 404)
        self.assertEqual(server.APP.images, {})

    def test_figure_finished_after_a_reload_is_not_kept_with_the_new_results(self):
        """A reload finishes while a picture is drawn: the old picture must not be shown with the new results."""
        old_painter = server.APP.painter
        real_save = old_painter.save

        def save_while_reloading(*a):
            out = real_save(*a)
            server.APP.images = {}                      # the reload has finished meanwhile
            server.APP.version += 1
            return out
        with mock.patch.object(old_painter, "save", side_effect=save_while_reloading):
            self.get(f"/api/fig?id=positive&v={server.APP.version}")
        self.assertEqual(server.APP.images, {})

    def test_viewer_layers(self):
        for name in ("map", "outline", "dots", "0"):
            r = self.get(f"/api/layer?region=0&name={name}")
            self.assertEqual(r.code, 200, name)
            self.assertTrue(r.body.startswith(PNG))

    def test_wrong_viewer_layer(self):
        self.assertEqual(self.get("/api/layer?region=abc&name=map").code, 400)
        self.assertEqual(self.get("/api/layer?region=99&name=map").code, 404)
        self.assertEqual(self.get("/api/layer?region=0&name=9").code, 404)

    def test_cell_under_the_mouse(self):
        y, x = synthetic.GRID[7]                        # a cell with both genes
        d = self.json(self.get(f"/api/cell?region=0&y={y}&x={x}"))
        self.assertGreater(d["cell"], 0)
        self.assertEqual(d["expresses"], "ACTB + GAPDH")
        self.assertGreaterEqual(d["dots"]["ACTB"], 3)

    def test_mouse_outside_the_picture(self):
        for q in ("y=5&x=5", "y=-1&x=4", "y=99999&x=3", "y=NaN&x=NaN", "y=inf&x=1", "y=abc&x=1"):
            self.assertEqual(self.json(self.get(f"/api/cell?region=0&{q}")), {"cell": 0}, q)
        self.assertEqual(self.json(self.get("/api/cell?region=42&y=40&x=40")), {"cell": 0})

    def test_excel(self):
        r = self.get("/api/excel")
        self.assertEqual(r.code, 200)
        self.assertTrue(r.body.startswith(b"PK"))       # an .xlsx file is a zip file


class TestSaving(ServerTest):
    def test_save_all_results(self):
        target = synthetic.WORK / "saved"
        with mock.patch.object(server.APP.painter, "save", return_value=PNG):    # drawing every figure is tested elsewhere
            d = self.json(self.post("/api/export", dict(folder=str(target))))
        folder = target / d["folder"].split("\\")[-1].split("/")[-1]
        self.assertTrue(folder.name.startswith("HCR_results_"))
        self.assertTrue((folder / "HCR_results.xlsx").exists())
        self.assertTrue((folder / "settings.json").exists())
        self.assertEqual(len(list(folder.glob("*.png"))), len(server.APP.painter.catalogue()))
        self.assertFalse(server.APP.job["running"])

    def test_folder_must_be_a_full_path(self):
        r = self.post("/api/export", dict(folder="my results"))
        self.assertEqual(r.code, 400)
        self.assertIn("full folder", self.json(r)["error"])
        self.assertFalse(server.APP.job["running"])

    def test_saving_while_the_app_works_is_refused_with_a_message(self):
        server.APP.job["running"] = True
        r = self.post("/api/export", dict(folder=str(synthetic.WORK)))
        self.assertEqual(r.code, 409)
        self.assertIn("still working", self.json(r)["error"])

    def test_run_while_running_is_refused(self):
        server.APP.job["running"] = True
        self.assertEqual(self.post("/api/run", {}).code, 409)


class TestUpload(ServerTest):
    def setUp(self):
        super().setUp()
        self.here = mock.patch.object(server, "HERE", synthetic.WORK / "upload_app")     # uploads stay in the test folder
        self.here.start()

    def tearDown(self):
        self.here.stop()
        super().tearDown()

    def test_upload_an_image(self):
        r = self.fetch("/api/upload?name=a.tif&batch=one", method="PUT", body=b"1234")
        self.assertEqual(r.code, 200)
        saved = synthetic.WORK / "upload_app" / "uploads" / "one" / "a.tif"
        self.assertEqual(saved.read_bytes(), b"1234")
        self.assertFalse(saved.with_name("a.tif.part").exists())

    def refused(self, url):
        """The server refuses before it reads the file. Windows then sometimes reports a reset connection instead of the answer."""
        try:
            return self.fetch(url, method="PUT", body=b"x").code == 400
        except ConnectionResetError:
            return True

    def test_files_that_are_not_images_are_refused(self):
        self.assertTrue(self.refused("/api/upload?name=virus.exe&batch=one"))

    def test_a_path_in_the_name_cannot_write_elsewhere(self):
        self.assertTrue(self.refused("/api/upload?name=..%2F..%2Fescape.tif&batch=.."))
        self.assertFalse((synthetic.WORK / "escape.tif").exists())
        self.assertFalse((synthetic.WORK / "upload_app" / "escape.tif").exists())


if __name__ == "__main__":
    unittest.main()
