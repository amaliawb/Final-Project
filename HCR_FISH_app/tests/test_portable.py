"""The app on other computers: Windows, Mac and Linux, and a computer where the app's port is already taken.

These tests check the parts that differ between systems: the start files, the library list, the cache folder,
the folder picker and the choice of port.
"""
import ast
import asyncio
import json
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from tornado.testing import AsyncHTTPTestCase, gen_test

import synthetic
import reader
import server

APP_DIR = Path(server.__file__).absolute().parent
ROOT = APP_DIR.parent
OWN = {p.stem for p in APP_DIR.glob("*.py")}                 # the app's own modules
PIP_NAME = {"PIL": "pillow", "skimage": "scikit-image"}       # import name -> name in requirements.txt


def requirements():
    """{library: version} from requirements.txt."""
    rows = [r.strip() for r in (APP_DIR / "requirements.txt").read_text(encoding="utf8").splitlines()]
    return dict(r.split("==") for r in rows if r and not r.startswith("#"))


def imported_libraries():
    """The libraries (not part of Python itself) that the app's code imports."""
    found = set()
    for f in APP_DIR.glob("*.py"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
            found |= {n.split(".")[0] for n in names}
    return {n for n in found if n not in sys.stdlib_module_names and n not in OWN}


def launcher_check(name):
    """The libraries that a start file tries to load to check that the setup worked."""
    m = re.search(r"import (numpy[\w, ]+)", (APP_DIR / name).read_text(encoding="utf8"))
    return {n.strip() for n in m[1].split(",")}


class TestStartFiles(unittest.TestCase):
    def test_every_imported_library_is_in_requirements(self):
        need = {PIP_NAME.get(n, n) for n in imported_libraries()}
        self.assertTrue(need, "no libraries found: the test itself is broken")
        self.assertEqual(need - set(requirements()), set())

    def test_requirements_have_fixed_versions(self):
        # Fixed versions give the same results on every computer.
        for lib, version in requirements().items():
            self.assertRegex(version, r"^\d+(\.\d+)+$", lib)

    def test_start_files_check_every_library(self):
        windows, mac = launcher_check("Start_HCR_App_Windows.bat"), launcher_check("Start_HCR_App_Mac_Linux.command")
        self.assertEqual(windows, mac)
        self.assertEqual({PIP_NAME.get(n, n) for n in windows}, set(requirements()))

    def test_windows_start_file_has_windows_line_endings(self):
        b = (APP_DIR / "Start_HCR_App_Windows.bat").read_bytes()
        self.assertEqual(b.count(b"\n"), b.count(b"\r\n"))    # cmd.exe misreads "goto" with Linux line endings

    def test_mac_start_file_has_linux_line_endings(self):
        b = (APP_DIR / "Start_HCR_App_Mac_Linux.command").read_bytes()
        self.assertTrue(b.startswith(b"#!/bin/sh\n"))
        self.assertNotIn(b"\r", b)                             # "/bin/sh^M: bad interpreter" otherwise

    def test_line_endings_are_kept_in_git(self):
        rules = (ROOT / ".gitattributes").read_text(encoding="utf8")
        self.assertIn("*.bat text eol=crlf", rules)
        self.assertIn("*.command text eol=lf", rules)

    def test_mac_start_file_knows_both_mac_and_linux(self):
        s = (APP_DIR / "Start_HCR_App_Mac_Linux.command").read_text(encoding="utf8")
        for part in ("apple-darwin", "unknown-linux-gnu", "aarch64", "x86_64", "--python 3.12", "requirements.txt"):
            self.assertIn(part, s)


class TestCacheFolder(unittest.TestCase):
    def folder(self, platform, env):
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(reader.sys, "platform", platform), \
                mock.patch.object(reader.Path, "home", return_value=Path("/home/me")):
            return reader.cache_folder()

    def test_windows(self):
        self.assertEqual(self.folder("win32", {"LOCALAPPDATA": "C:/Users/me/AppData/Local"}),
                         Path("C:/Users/me/AppData/Local/HCR_FISH_app_cache"))

    def test_mac(self):
        self.assertEqual(self.folder("darwin", {}), Path("/home/me/Library/Caches/HCR_FISH_app_cache"))

    def test_linux(self):
        self.assertEqual(self.folder("linux", {"XDG_CACHE_HOME": "/data/cache"}), Path("/data/cache/HCR_FISH_app_cache"))

    def test_tests_never_use_the_real_cache(self):
        self.assertEqual(reader.CACHE, synthetic.WORK / "cache")


class FakeApp:
    """Stands in for the web app: the ports in `busy` are taken by other programs."""
    def __init__(self, busy):
        self.busy, self.tried = busy, []

    def listen(self, port, host):
        self.tried.append(port)
        if port in self.busy:
            raise OSError("port in use")


@mock.patch("builtins.print")                    # the messages for the user are not needed here
class TestPort(unittest.TestCase):
    def test_free_port_is_used(self, _print):
        self.assertEqual(server.listen(FakeApp(set()), 9100), (9100, False))

    def test_port_of_another_program_is_skipped(self, _print):
        app = FakeApp({9100, 9101})
        with mock.patch.object(server, "is_this_app", return_value=False):
            self.assertEqual(server.listen(app, 9100), (9102, False))
        self.assertEqual(app.tried, [9100, 9101, 9102])

    def test_app_that_is_already_running_is_opened(self, _print):
        with mock.patch.object(server, "is_this_app", return_value=True):
            self.assertEqual(server.listen(FakeApp({9100}), 9100), (9100, True))

    def test_all_ports_taken_stops_with_a_message(self, _print):
        with mock.patch.object(server, "is_this_app", return_value=False), self.assertRaises(SystemExit) as e:
            server.listen(FakeApp(set(range(9100, 9103))), 9100, tries=3)
        self.assertIn("HCR_PORT", str(e.exception))


class TestOnThisComputer(AsyncHTTPTestCase):
    def get_app(self):
        return server.make_app()

    @gen_test(timeout=30)
    async def test_is_this_app_recognises_the_app(self):
        # urlopen waits for the answer, so it runs beside the test server, not in its loop
        loop = asyncio.get_running_loop()
        self.assertTrue(await loop.run_in_executor(None, server.is_this_app, self.get_http_port()))

    @gen_test(timeout=30)
    async def test_is_this_app_on_an_empty_port(self):
        import socket
        with socket.socket() as s:                    # a port that nobody answers on
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.assertFalse(await asyncio.get_running_loop().run_in_executor(None, server.is_this_app, port))

    def test_browse_opens_a_subfolder_with_this_systems_separator(self):
        top = synthetic.WORK / "pick"
        (top / "sub folder").mkdir(parents=True, exist_ok=True)
        d = json.loads(self.fetch("/api/browse?folder=" + quote(str(top))).body)
        self.assertEqual(d["sep"], os.sep)
        self.assertEqual(d["folders"], ["sub folder"])
        # the page joins the folder names like this (app.js, browse)
        sub = json.loads(self.fetch("/api/browse?folder=" + quote(d["folder"].rstrip("\\/") + d["sep"] + "sub folder")).body)
        self.assertEqual(Path(sub["folder"]), top / "sub folder")

    def test_drives_exist(self):
        places = server.drives()
        self.assertTrue(places)
        for p in places:
            self.assertTrue(Path(p).is_dir(), p)

    def test_example_folder_suits_this_system(self):
        with self.assertRaises(server.UserError) as e:
            server.APP.target("relative/folder")
        self.assertIn(server.EXAMPLE, str(e.exception))
        self.assertTrue(Path(server.EXAMPLE).is_absolute())


if __name__ == "__main__":
    unittest.main()
