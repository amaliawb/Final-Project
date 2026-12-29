"""The Stop button of a running analysis, and the computer's own folder window for choosing the images."""
import copy
import gc
import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from tornado.testing import AsyncHTTPTestCase

import synthetic
import reader
import server
from pipeline import Project


class StopWhen(dict):
    """The progress of the analysis (App.job). It presses Stop as soon as the progress text contains `words`."""
    def __init__(self, app, words):
        super().__init__(running=True, progress=0.0, text="Starting", error=None, stopped=False, stoppable=True)
        self.app, self.words = app, words

    def update(self, *a, **kw):
        super().update(*a, **kw)
        if self.words in str(self.get("text", "")):
            self.app.stop.set()


def gene_counts(project):
    return {(r["Panel"], r["Gene"]): r["Positive cells"] for r in project.gene_table}


class TestStop(unittest.TestCase):
    def tearDown(self):
        gc.collect()                            # releases the memory-mapped images, so that the test folder can be deleted

    def test_stop_while_reading_leaves_no_unfinished_copy(self):
        folder = synthetic.WORK / "stop_images"
        folder.mkdir(parents=True, exist_ok=True)
        synthetic.write_imagej(folder / "slide1_ACTB-546_GAPDH-647.tif", synthetic.field(np.random.default_rng(5), True))
        files, problems = reader.scan(folder)
        self.assertEqual(problems, [])
        before = sorted(reader.CACHE.glob("*.npy")) if reader.CACHE.exists() else []
        app = server.App()
        app.job = StopWhen(app, "never")
        app.stop.set()                          # Stop was pressed before the first image was read
        app.run([synthetic.as_user(f) for f in files], {})
        self.assertTrue(app.job["stopped"])
        self.assertIsNone(app.job["error"])
        self.assertFalse(app.job["running"])
        self.assertFalse(app.ready)
        self.assertEqual(list(reader.CACHE.glob("*.part")), [])                       # the half-written copy is gone
        self.assertEqual(sorted(reader.CACHE.glob("*.npy")), before)                  # and no copy was finished

    def test_stop_in_step_3_then_run_again_gives_the_full_results(self):
        _, _, _, files = synthetic.analysed()
        app = server.App()
        app.job = StopWhen(app, "Step 3")
        app.run(copy.deepcopy(files), {})
        self.assertTrue(app.job["stopped"])
        self.assertFalse(app.ready)
        self.assertIn("load", app.project.memo)                       # finished steps are kept: a rerun is faster
        self.assertNotIn("results", app.project.memo)
        # Run again with the same settings: the stopped step must run again, so the results are complete and correct.
        app.stop.clear()
        app.job = dict(running=True, progress=0.0, text="Starting", error=None, stopped=False, stoppable=True)
        app.run(None, {})
        self.assertIsNone(app.job["error"])
        self.assertTrue(app.ready)
        self.assertEqual(gene_counts(app.project), gene_counts(synthetic.analysed()[0]))
        del app

    def test_a_step_that_stops_halfway_runs_again(self):
        P = Project.__new__(Project)            # only the memory of finished steps is needed here
        P.memo = {"load": ("0", "images"), "cells": ("old settings", "old cells")}

        def stopped_halfway():
            raise server.Stopped
        with self.assertRaises(server.Stopped):
            P.step("cells", "new settings", stopped_halfway)
        self.assertNotIn("cells", P.memo)       # even the old settings will not reuse the half-changed cells
        self.assertIn("load", P.memo)

    def test_stopped_is_not_caught_as_an_ordinary_error(self):
        self.assertFalse(issubclass(server.Stopped, Exception))     # no `except Exception` in the analysis swallows it


class ServerTest(AsyncHTTPTestCase):
    def get_app(self):
        return server.make_app()

    def post(self, url, data=None):
        return self.fetch(url, method="POST", body=json.dumps(data or {}))

    def tearDown(self):
        server.APP.job = dict(running=False, progress=1.0, text="", error=None)
        server.APP.stop.clear()
        server.Pick.open = False
        super().tearDown()


class TestStopButton(ServerTest):
    def test_stop_when_nothing_runs(self):
        server.APP.job = dict(running=False, progress=0.0, text="", error=None)
        r = self.post("/api/stop")
        self.assertEqual(r.code, 409)
        self.assertFalse(server.APP.stop.is_set())

    def test_saving_cannot_be_stopped(self):
        server.APP.job = dict(running=True, progress=0.2, text="Saving", error=None)
        self.assertEqual(self.post("/api/stop").code, 409)
        self.assertFalse(server.APP.stop.is_set())

    def test_stop_a_running_analysis(self):
        server.APP.job = dict(running=True, progress=0.2, text="Step 2", error=None, stopped=False, stoppable=True)
        r = self.post("/api/stop")
        self.assertEqual(r.code, 200)
        self.assertTrue(server.APP.stop.is_set())
        self.assertEqual(server.APP.job["text"], "Stopping...")


def done(stdout="", returncode=0, stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


class TestFolderWindow(ServerTest):
    def test_chosen_folder(self):
        with mock.patch.object(server.subprocess, "run", return_value=done("C:/Data/slides")) as run:
            r = self.post("/api/pick", {"folder": str(synthetic.WORK), "title": "Choose"})
        self.assertEqual(r.code, 200)
        self.assertEqual(json.loads(r.body)["folder"], str(Path("C:/Data/slides")))   # the separator of this computer
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[0], server.sys.executable)
        self.assertEqual(cmd[3:], [str(synthetic.WORK), "Choose"])          # starts in the folder that is typed

    def test_cancel(self):
        with mock.patch.object(server.subprocess, "run", return_value=done("")):
            self.assertEqual(json.loads(self.post("/api/pick").body)["folder"], "")

    def test_folder_that_does_not_exist_is_not_the_start(self):
        with mock.patch.object(server.subprocess, "run", return_value=done("")) as run:
            self.post("/api/pick", {"folder": str(synthetic.WORK / "not here")})
        self.assertEqual(run.call_args[0][0][3], "")

    def test_no_folder_window_on_this_computer(self):
        err = "Traceback ...\nModuleNotFoundError: No module named 'tkinter'"
        with mock.patch.object(server.subprocess, "run", return_value=done(returncode=1, stderr=err)):
            r = self.post("/api/pick")
        self.assertEqual(r.code, 500)
        msg = json.loads(r.body)["error"]
        self.assertIn("No module named 'tkinter'", msg)
        self.assertIn("Type the folder", msg)
        self.assertFalse(server.Pick.open)      # the next click can try again

    def test_results_folder_from_the_window_is_used_for_saving(self):
        chosen = synthetic.WORK / "saved here"
        chosen.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(server.subprocess, "run", return_value=done(chosen.as_posix())):   # Tk answers with "/"
            folder = json.loads(self.post("/api/pick", {"title": "Choose where to save the results"}).body)["folder"]
        target = server.APP.target(folder)
        self.assertEqual(target.parent, chosen)                     # a new folder inside the chosen one
        self.assertTrue(target.name.startswith("HCR_results_"))

    def test_only_one_window_at_a_time(self):
        server.Pick.open = True
        self.assertEqual(self.post("/api/pick").code, 409)

    def test_the_window_script_is_valid_python(self):
        compile(server.PICK_SCRIPT, "pick", "exec")
        self.assertIn("askdirectory", server.PICK_SCRIPT)


if __name__ == "__main__":
    unittest.main()
