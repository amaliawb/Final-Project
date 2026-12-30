"""The local web server of the HCR FISH app. Start it with Start_HCR_App_Windows.bat (Windows), Start_HCR_App_Mac_Linux.command (Mac, Linux),
or: python server.py"""
import asyncio
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pandas as pd
import tornado.ioloop
import tornado.web

import params
import reader
from figures import Painter
from pipeline import Project, UserError

HERE = Path(__file__).absolute().parent
PORT = int(os.environ.get("HCR_PORT", 8765))
MIME = {"png": "image/png", "pdf": "application/pdf", "svg": "image/svg+xml"}
WORK = ThreadPoolExecutor(2)
STARTED = time.time()
LOCK = threading.Lock()                         # only one calculation at a time
EXAMPLE = "C:\\Users\\me\\Documents" if os.name == "nt" else str(Path.home() / "Documents")


class Stopped(BaseException):
    """Raised inside the analysis when the user presses Stop. A BaseException, so that no `except Exception` swallows it."""


class App:
    """What the app remembers while it is running."""
    def __init__(self):
        self.project = self.painter = None
        self.version = 0
        self.ready = False
        self.job = dict(running=False, progress=0.0, text="", error=None)
        self.images = {}                        # finished pictures of the current version
        self.stop = threading.Event()           # set by the Stop button

    def run(self, files, raw):
        def progress(x, text):
            if self.stop.is_set():              # every progress report is a safe point to stop
                raise Stopped
            self.job.update(progress=round(float(x), 3), text=text)
        with LOCK:
            try:
                self.ready = False
                self.images = {}
                if files is not None:
                    self.project = Project(files)
                if self.project is None:
                    raise UserError("Please choose your images first.")
                p = params.clean(raw)
                self.project.run(p, progress)
                self.painter = Painter(self.project, p)
                self.settings = p
                self.version += 1
                self.ready = True
                self.job.update(error=None)
            except Stopped:
                # integrity: stopped by the user. No results are shown: a step that was stopped halfway runs again next time.
                print("  The analysis was stopped by the user.")
                self.job.update(error=None, stopped=True, text="Stopped")
            except UserError as e:
                self.job.update(error=str(e))
            except MemoryError:
                self.job.update(error="The computer ran out of memory. Close other programs, or choose fewer images.")
            except Exception as e:
                traceback.print_exc()
                self.job.update(error=f"Something unexpected went wrong: {type(e).__name__}: {e}")
            finally:
                self.job.update(running=False)

    # ------------------------------------------------------------------ text under each step
    def notes(self):
        P, out = self.project, {k: [] for k, _ in params.STEPS}
        merged = [r for r in P.regions if len(r["tiles"]) > 1]
        for r in merged:
            out["stitch"].append(["good", f"{r['name']}: {len(r['tiles'])} images were merged into one picture."])
        for g in P.panels.values():
            areas = [r for r in P.regions if r["panel"] is g]
            if len(areas) > 1:
                why = "do not overlap" if P.p["stitch_on"] else "were not stitched because stitching is off"
                out["stitch"].append(["info", f"{g['name']}: the images form {len(areas)} separate areas, because they {why}. "
                                      "Their cells are still counted together."])
            if not g["files"][0]["calibrated"]:
                out["stitch"].append(["warn", f"{g['name']}: the file does not say how big a pixel is. The app uses {g['px']:.4f} µm. "
                                      "If that is wrong, correct it in the file list."])
        if not out["stitch"]:
            out["stitch"].append(["info", "Every slide has one image, so there was nothing to stitch."])
        z = P.zinfo
        out["z"].append(["info", f"{z['slices']} of {z['total']} slices are used for every image."])
        if z["total"] > 4 and z["edge"] > 1.5 * z["even"]:
            out["z"].append(["warn", f"{z['edge']:.0f}% of the dots are sharpest in the very first or last slice "
                             f"(you would expect about {z['even']:.0f}%). So there are probably more dots above or below your stack. "
                             "Next time, image a thicker Z-stack."])
        for g in P.panels.values():
            t = P.per_panel[g["name"]]
            out["cells"].append(["info", f"{g['name']}: {len(t)} objects, {int(t.clump.sum())} are clumps, {int(t.counted.sum())} are counted as cells."])
        if not P.control:
            out["dots"].append(["warn", "There is no negative control, so the thresholds are only a guess. Check the blue circles by eye "
                                "and change the thresholds if needed."])
        for q in P.checks:
            name, b = f"{q['panel']}, {q['gene']}", q["best"]
            if b:
                why = f" In the control, {q['edges']}% of the 'dots' are edges of bright blobs, and these push the threshold up." \
                    if q["edges"] >= 25 and not P.p["edge_on"] and P.thresholds[q["key"]]["how"] == "negative control" else ""
                tip = " You can also switch on 'Ignore the edges of bright blobs'." if why else ""
                full = f" Also, {q['full']:g}% of the image is overexposed, so use a shorter exposure next time." if q["full"] >= 1 else ""
                out["dots"].append(["alert", f"{name}: real dots are probably treated as background. In {b['area']}, the threshold of {q['now']} "
                                    f"throws away about {b['lost']}% of the dots that are above the control level. With threshold {b['threshold']} and "
                                    f"{b['need']} dots needed, {b['row']['% positive']:g}% of the cells there are positive (now {b['before']:g}%), and "
                                    f"{b['row']['Control: % positive']:g}% in the control.{why}{tip}{full} This is a suggestion: look at the circles before you trust it.",
                                    dict(key=q["key"], threshold=b["threshold"], need=b["need"])])
                out["results"].append(["warn", f"{name}: the number of positive cells is probably too low. See the alert in step 4."])
            elif q["verdict"] == "too loose":
                out["dots"].append(["bad", f"{name}: background is probably counted as dots. {q['false']:g}% of the control cells are positive, and "
                                    "they have no probe. Raise the threshold, or the number of dots needed."])
        fine = [f"{q['panel']}, {q['gene']}" for q in P.checks if q["verdict"] == "fine"]
        if fine:
            out["dots"].append(["good", "Threshold check: lower thresholds were tested and do not give a clearly better result for " + "; ".join(fine) + "."])
        shifts = [f"{c['label']} {np_hypot(P.shift[c['index']]):.1f} pixels" for g in P.samples for c in g["genes"]
                  if np_hypot(P.shift.get(c["index"], (0, 0))) > 0.5]
        if shifts:
            out["dots"].append(["info", "Some colours are slightly shifted on the microscope, and the app corrected this: " + ", ".join(dict.fromkeys(shifts)) + "."])
        for q in P.double_table:
            if q["What they probably are"] != "this is the control":
                nc = q["Control: per 100 cells"]
                out["dots"].append(["info", f"{q['Panel']}: {q['Double-colour spots']} double-colour spots of {q['Gene A']} and {q['Gene B']}"
                                    + (f", or {q['Per 100 cells']:g} per 100 cells (control: {nc:g})" if nc is not None else "")
                                    + f". They are: {q['What they probably are']}."])
        for r in P.regions:
            if len(r["panel"]["genes"]) > 1 and not r["panel"]["control"] and not len(self.painter.several(r)):
                out["results"].append(["info", f"{r['name']}: no cell expresses more than one gene with these settings, so there are no close-ups for it."])
        if P.double_table and P.p["pair_count"] == "count":
            out["dots"].append(["warn", "Double-colour spots are now counted, and so is debris that glows in two colours. "
                                "This makes co-expression look higher."])
        for q in P.glow_table:
            if q["% expected by chance"] >= 10 and q["Specks removed"] == "yes":
                out["dots"].append(["warn", f"{q['Panel']}, {q['Gene']}: about {q['% expected by chance']:g}% of the dots are removed by chance only. "
                                    "Lower the autofluorescence distance."])
        for q in P.gene_table:
            if q["Signal"] == "not above background":
                th = P.thresholds[f"{q['Panel']}|{q['Gene']}"]
                need = P.p["min_dots_gene"].get(f"{q['Panel']}|{q['Gene']}", P.p["min_dots"])
                out["results"].append(["warn", f"{q['Panel']}, {q['Gene']}: not above background with threshold {th['value']:.0f} ({th['how']}) and {need:g} dots needed. "
                                       f"{q['% positive']:g}% of the cells are positive, and {q['Control: % positive']:g}% in the control. Its positive cells cannot be trusted. "
                                       "A lower threshold helps only if your slide gains many more dots than the control."])
            elif q["Signal"].startswith("weak"):
                out["results"].append(["warn", f"{q['Panel']}, {q['Gene']}: weak signal, {q['Dots per cell (mean)']:g} dots per cell"
                                       + (f". It is clearly above the control {q['Signal'][6:-1]}. " if "only in" in q["Signal"] else ". ") +
                                       "Cells without this gene may simply have been missed."])
            elif q["Signal"] == "strong":
                out["results"].append(["good", f"{q['Panel']}, {q['Gene']}: strong signal, {q['Times above control']:g} times above the negative control."])
        for q in P.span_table:
            if q["Dots found"]:
                size = f"one dot usually spans {q['Slices per dot (usual)']} slices ({q['Slices per dot (80% of them)']})" if q["Slices per dot (usual)"] else "too few could be measured to say how tall they are"
                out["results"].append(["info", f"{q['Panel']}, {q['Gene']}: {q['Dots found']} dots, mostly in slices {q['Slices where the dots lie (90% of them)']}; {size}."])
        for q in P.pair_stats:
            if q["Together"] in ("more than chance", "less than chance"):
                out["results"].append(["info", f"{q['Panel']}: {q['Gene A']} and {q['Gene B']} are in the same cell {q['Together']} "
                                       f"({q['Cells with both']} cells, {q['Expected by chance']:g} expected)."])
            if q["Cells with clearly different depths"]:
                out["results"].append(["warn", f"{q['Panel']}: in {q['Cells with clearly different depths']} of the {q['Cells with both']} cells with {q['Gene A']} and {q['Gene B']}, "
                                       "the two genes are at clearly different depths. These could be two cells on top of each other. "
                                       "They are marked 'yes' in the list of Z gaps below: check them in the original images."])
        bad = list(dict.fromkeys(q["Gene"] for q in P.gene_table if q["Signal"] == "not above background"))
        if bad:
            out["final"].append(["warn", f"Colour in the picture is not proof. {', '.join(bad)} is not above background, so most of its colour "
                                 "in A and C is glow. Panel D shows only the dots that were counted."])
        return out

    def state(self):
        P = self.project
        genes = []
        for g in P.samples + P.control:
            for c in g["genes"]:
                k = P.key(g, c)
                genes.append(dict(key=k, channel=c["index"], panel=g["name"], gene=c["label"], color=c["color"], control=g["control"],
                                  auto=round(P.thresholds[k]["auto"], 1), threshold=round(P.thresholds[k]["value"], 1),
                                  need=P.need(g, c)))
        regions = [dict(i=i, name=r["name"], h=r["shape"][0], w=r["shape"][1], px=r["px"],
                        channels=[dict(id=str(c["index"]), label=c["label"], color=c["color"], role=c["role"],
                                       move=self.painter.move(r["panel"], c) if self.settings["pair_on"] else None)
                                  for c in r["panel"]["files"][0]["channels"] if c["role"] != "ignore"])
                   for i, r in enumerate(P.regions)]
        return dict(version=self.version, files=P.files, figures=self.painter.catalogue(), notes=self.notes(), genes=genes, regions=regions,
                    tables=dict(stitch=P.pair_table, doubles=P.double_table, dots=P.glow_table, results=P.gene_table, together=P.pair_stats, gaps=P.gap_table,
                                combos=P.combo_table, span=P.span_table, checks=[r for q in P.checks for r in q["rows"]]), settings=self.settings)

    # ------------------------------------------------------------------ saving
    def excel(self, target):
        P = self.project
        cells = pd.concat(P.per_panel.values(), ignore_index=True).drop(columns=["region"])
        for c in [c for c in cells if c.startswith("dots ")]:      # genes of other panels stay empty
            cells[c] = cells[c].astype("Int64")
        info = {q["id"]: q for q in params.PARAMS}
        rows = [(info[k]["name"], v, info[k]["unit"], info[k]["what"]) for k, v in self.settings.items() if k in info]
        rows += [(f"Threshold {k.replace('|', ', ')}", round(v["value"], 1), v["how"], "") for k, v in P.thresholds.items()]
        rows += [(f"Dots needed {P.key(g, c).replace('|', ', ')}", P.need(g, c), "dots", "") for g in P.panels.values() for c in g["genes"]]
        sheets = {"genes": pd.DataFrame(P.gene_table), "combinations": pd.DataFrame(P.combo_table), "pairs": pd.DataFrame(P.pair_stats),
                  "cells": cells, "dots": pd.DataFrame(P.glow_table), "stitching": pd.DataFrame(P.pair_table),
                  "microscope": self.microscope(),
                  "settings": pd.DataFrame(rows, columns=["setting", "value", "unit or source", "what it does"])}
        if P.double_table:
            sheets["double-colour spots"] = pd.DataFrame(P.double_table)
            sheets["double-colour list"] = P.doubles.drop(columns=["region"]).round(2)
        if P.gap_table:
            sheets["Z gap per cell"] = pd.DataFrame(P.gap_table)
        sheets["dots in Z"] = pd.DataFrame(P.span_table)
        if P.checks:
            sheets["threshold check"] = pd.DataFrame([r for q in P.checks for r in q["rows"]])
        with pd.ExcelWriter(target) as xw:
            for name, t in sheets.items():
                t.to_excel(xw, sheet_name=name, index=False)

    def microscope(self):
        """The microscope settings as one table: a row for each setting, a column for each file."""
        F = [f for f in self.project.files if f.get("meta")]
        rows = [{"setting": name, **{f["file"]: f["meta"]["values"].get(k) for f in F}, "what it means": what} for k, name, what in reader.META]
        for part, name in (("exposure", "Exposure"), ("filter", "Filter"), ("emission", "Emission"), ("detail", "Smallest visible detail")):
            for c in dict.fromkeys(c["name"] for f in F for c in f["meta"]["channels"]):
                rows.append({"setting": f"{name}, {c}", **{f["file"]: next((q.get(part) for q in f["meta"]["channels"] if q["name"] == c), None) for f in F}})
        return pd.DataFrame(rows)

    def target(self, chosen):
        """A NEW folder inside the chosen one, so that older results and other files are never overwritten."""
        now = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        base = Path(chosen) if chosen else HERE / "results"
        if not base.is_absolute():
            raise UserError(f"Please give the full folder, for example {EXAMPLE}, or use Browse.")
        if base != HERE / "results" and not base.is_dir() and not base.parent.is_dir():
            raise UserError("This folder does not exist. Check the spelling, or use Browse.")
        return base / (now if base == HERE / "results" else f"HCR_results_{now}")

    def export(self, progress, folder):
        folder.mkdir(parents=True)
        figs = self.painter.catalogue()
        for n, f in enumerate(figs):
            progress(n / len(figs), f"Saving figure {n + 1} of {len(figs)}")
            step = 1 + [s for s, _ in params.STEPS].index(f["step"])
            (folder / f"{step}_{safe(f['title'])}.png").write_bytes(self.painter.save(f["id"], "png", 300))
        progress(0.95, "Saving the Excel file")
        self.excel(folder / "HCR_results.xlsx")
        (folder / "settings.json").write_text(json.dumps(self.settings, indent=2, ensure_ascii=False), encoding="utf8")
        return folder


def np_hypot(v):
    return (v[0] ** 2 + v[1] ** 2) ** 0.5


def safe(text):
    return re.sub(r"[^\w\-]+", "_", text).strip("_")[:90]


APP = App()


# ---------------------------------------------------------------------- web pages
class Base(tornado.web.RequestHandler):
    def prepare(self):
        # Only pages of this app on this computer may talk to the server.
        host = self.request.host.split(":")[0]
        origin = self.request.headers.get("Origin")
        if host not in ("127.0.0.1", "localhost") or (origin and origin != f"{self.request.protocol}://{self.request.host}"):
            raise tornado.web.HTTPError(403)
        self.set_header("Cache-Control", "no-store")

    def body(self):
        return json.loads(self.request.body or b"{}")

    def send(self, data):
        self.set_header("Content-Type", "application/json; charset=utf-8")
        self.finish(json.dumps(data, default=lambda o: o.item() if hasattr(o, "item") else str(o)))

    def fail(self, text, code=400):
        self.set_status(code)
        self.send(dict(error=text))

    async def work(self, f, *a):
        def locked():
            with LOCK:
                return f(*a)
        return await asyncio.get_running_loop().run_in_executor(WORK, locked)

    def check_ready(self):
        if not APP.ready:
            self.fail("The analysis is not finished yet.", 409)
        return APP.ready


class Home(Base):
    def get(self):
        self.set_header("Content-Type", "text/html; charset=utf-8")
        self.set_header("Cache-Control", "no-cache")
        page = (HERE / "static" / "index.html").read_text(encoding="utf8")
        # the date of each file is added to its address, so that the browser never uses an old copy after an update
        self.finish(re.sub(r"/static/([\w.]+)", lambda m: f"{m[0]}?v={int((HERE / 'static' / m[1]).stat().st_mtime)}", page))


class Setup(Base):
    def get(self):
        # Python reads its files only at the start. If they are newer, this window still runs the old version.
        old = any(f.stat().st_mtime > STARTED for f in HERE.glob("*.py"))
        self.send(dict(old=old, meta=reader.META, folder=str(HERE.parent.parent), results=str(HERE / "results"), steps=params.STEPS, params=params.PARAMS))


# The computer's own folder window. It runs as a small separate program, because a Mac allows windows only in the
# main thread of a program, and here that thread runs the web server.
PICK_SCRIPT = """
import sys, tkinter as tk
from tkinter import filedialog
root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)               # in front of the browser
root.update()
print(filedialog.askdirectory(initialdir=sys.argv[1] or None, title=sys.argv[2], parent=root, mustexist=True) or "", end="")
"""


def pick_folder(start, title):
    """Open the computer's folder window. Returns the chosen folder, or "" if the user pressed Cancel."""
    r = subprocess.run([sys.executable, "-c", PICK_SCRIPT, start if Path(start).is_dir() else "", title],
                       capture_output=True, encoding="utf8", env=dict(os.environ, PYTHONIOENCODING="utf8"))
    if r.returncode:
        raise OSError(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else f"exit code {r.returncode}")
    return str(Path(r.stdout.strip())) if r.stdout.strip() else ""


class Pick(Base):
    """Both Browse buttons (the images, and where to save the results): open the computer's own folder window."""
    open = False

    async def post(self):
        if Pick.open:
            return self.fail("A folder window is already open. It may be behind the browser.", 409)
        b = self.body()
        Pick.open = True
        try:
            folder = await asyncio.get_running_loop().run_in_executor(None, pick_folder, b.get("folder", ""), b.get("title", "Choose a folder"))
        except OSError as e:
            print(f"  The folder window could not be opened: {e}")
            return self.fail(f"The folder window of this computer could not be opened ({e}). Type the folder instead.", 500)
        finally:
            Pick.open = False
        self.send(dict(folder=folder))


class Scan(Base):
    async def post(self):
        try:
            folder = self.body().get("folder", "").strip().strip('"')
            files, problems = await asyncio.get_running_loop().run_in_executor(WORK, reader.scan, folder)
            self.send(dict(files=files, problems=problems))
        except (ValueError, OSError) as e:
            self.fail(str(e))


@tornado.web.stream_request_body
class Upload(Base):
    """Receives one image that was dropped on the page, piece by piece (files can be several GB)."""
    def prepare(self):
        super().prepare()
        self.request.connection.set_max_body_size(200 * 1024 ** 3)
        name = Path(self.get_argument("name")).name
        batch = safe(self.get_argument("batch"))
        if not name.lower().endswith(reader.EXT) or not batch:
            raise tornado.web.HTTPError(400)
        self.folder = HERE / "uploads" / batch
        self.folder.mkdir(parents=True, exist_ok=True)
        self.target = self.folder / name
        self.part = self.folder / (name + ".part")
        self.out = open(self.part, "wb")

    def data_received(self, chunk):
        self.out.write(chunk)

    def put(self):
        self.out.close()
        os.replace(self.part, self.target)
        self.send(dict(folder=str(self.folder)))

    def on_connection_close(self):
        if not hasattr(self, "out"):                    # the upload was refused before a file was opened
            return
        self.out.close()
        self.part.unlink(missing_ok=True)


class Run(Base):
    def post(self):
        if APP.job["running"]:
            return self.fail("The app is still working. Please wait.", 409)
        b = self.body()
        APP.stop.clear()
        APP.job = dict(running=True, progress=0.0, text="Starting", error=None, stopped=False, stoppable=True)
        WORK.submit(APP.run, b.get("files"), b.get("params"))
        self.send(dict(ok=True))


class Stop(Base):
    """The Stop button: the analysis stops at its next progress report (at least once per image and step)."""
    def post(self):
        if not (APP.job["running"] and APP.job.get("stoppable")):
            return self.fail("Only a running analysis can be stopped.", 409)
        APP.stop.set()
        APP.job.update(text="Stopping...")
        self.send(dict(ok=True))


class Status(Base):
    def get(self):
        self.send(dict(APP.job, ready=APP.ready))


class State(Base):
    async def get(self):
        if self.check_ready():
            self.send(await self.work(APP.state))


class Figure(Base):
    async def get(self):
        if not self.check_ready():
            return
        fig, fmt = self.get_argument("id"), self.get_argument("fmt", "png")
        save = self.get_argument("save", "")
        if fmt not in MIME:
            return self.fail("Unknown format.")
        dpi = 300 if save else 200
        key = (fig, fmt, dpi)
        # A reload can finish while this picture is drawn. The picture then goes into the store of ITS version,
        # which was thrown away, and never into the store of the new results.
        images, painter = APP.images, APP.painter

        def draw():
            # A picture that was asked for before the last reload is not needed any more, so it is not drawn.
            if self.get_argument("v", str(APP.version)) != str(APP.version) or not APP.ready or APP.painter is not painter:
                raise KeyError(fig)
            return painter.save(fig, fmt, dpi)
        try:
            if key not in images:
                images[key] = await self.work(draw)
        except KeyError:
            return self.fail("This figure does not exist any more.", 404)
        self.set_header("Content-Type", MIME[fmt])
        if save:
            title = next(f["title"] for f in painter.catalogue() if f["id"] == fig)
            self.set_header("Content-Disposition", f'attachment; filename="{safe(title).encode("ascii", "ignore").decode()}.{fmt}"')
        self.finish(images[key])


class Layer(Base):
    async def get(self):
        if not self.check_ready():
            return
        try:
            i, name = int(self.get_argument("region")), self.get_argument("name")
        except ValueError:
            return self.fail("Unknown area.")
        if not 0 <= i < len(APP.project.regions):
            return self.fail("Unknown area.", 404)
        key, images, painter = ("layer", i, name), APP.images, APP.painter       # see Figure: a reload may finish meanwhile

        def draw():
            if self.get_argument("v", str(APP.version)) != str(APP.version) or APP.painter is not painter:
                raise KeyError(name)
            return painter.viewer_layer(i, name)
        try:
            if key not in images:
                images[key] = await self.work(draw)
        except KeyError:                                # an old version, or a channel that does not exist
            return self.fail("This layer does not exist any more.", 404)
        self.set_header("Content-Type", "image/png")
        self.finish(images[key])


class ZCheck(Base):
    """Step 5: the candidate dots and the threshold curve of one area and one gene (the page draws them)."""
    async def get(self):
        if not self.check_ready():
            return
        try:
            i, channel = int(self.get_argument("region")), int(self.get_argument("channel"))
        except ValueError:
            return self.fail("Unknown area or gene.")
        if not 0 <= i < len(APP.project.regions):
            return self.fail("Unknown area.", 404)
        painter = APP.painter
        try:
            self.send(await self.work(lambda: painter.zcheck(i, channel)))
        except KeyError:
            self.fail("This gene is not in this area.", 404)


class ZSlice(Base):
    """Step 5: one slice of the Z-stack as a picture."""
    async def get(self):
        if not self.check_ready():
            return
        try:
            i, channel, z = (int(self.get_argument(k)) for k in ("region", "channel", "z"))
            nuclei = self.get_argument("nuclei", "0") == "1"
        except ValueError:
            return self.fail("Unknown slice.")
        if not 0 <= i < len(APP.project.regions):
            return self.fail("Unknown area.", 404)
        key, images, painter = ("zslice", i, channel, z, nuclei), APP.images, APP.painter     # see Figure

        def draw():
            if self.get_argument("v", str(APP.version)) != str(APP.version) or APP.painter is not painter:
                raise KeyError(z)
            return painter.zslice(i, channel, z, nuclei)
        try:
            if key not in images:
                images[key] = await self.work(draw)
        except KeyError:                                # an old version, another gene, or a slice that does not exist
            return self.fail("This slice does not exist.", 404)
        self.set_header("Content-Type", "image/png")
        self.finish(images[key])


class Correlation(Base):
    """Step 6: Spearman correlation between two genes of a panel (JSON), and the picture of the chosen cells (PNG)."""
    async def get(self):
        if not self.check_ready():
            return
        panel, a, b, which = (self.get_argument(k, "") for k in ("panel", "a", "b", "which"))
        painter = APP.painter
        try:
            self.send(await self.work(lambda: painter.correlation(panel, a, b, which or "both")))
        except KeyError:
            self.fail("This panel or gene does not exist.", 404)
        except ValueError as e:
            self.fail(str(e))


class CorrelationImage(Base):
    async def get(self):
        if not self.check_ready():
            return
        try:
            i = int(self.get_argument("region"))
        except ValueError:
            return self.fail("Unknown area.")
        if not 0 <= i < len(APP.project.regions):
            return self.fail("Unknown area.", 404)
        a, b, which = (self.get_argument(k, "") for k in ("a", "b", "which"))
        key, images, painter = ("corr", i, a, b, which), APP.images, APP.painter       # see Figure

        def draw():
            if self.get_argument("v", str(APP.version)) != str(APP.version) or APP.painter is not painter:
                raise KeyError(a)
            return painter.correlation_image(i, a, b, which or "both")
        try:
            if key not in images:
                images[key] = await self.work(draw)
        except KeyError:
            return self.fail("This picture does not exist any more.", 404)
        except ValueError as e:
            return self.fail(str(e))
        self.set_header("Content-Type", "image/png")
        self.finish(images[key])


class Cell(Base):
    """What is in the cell under the mouse?"""
    def get(self):
        if not self.check_ready():
            return
        P = APP.project
        try:
            i = int(self.get_argument("region"))
            y, x = int(float(self.get_argument("y"))), int(float(self.get_argument("x")))
        except (ValueError, OverflowError):              # the mouse was outside the picture (NaN or infinity)
            return self.send(dict(cell=0))
        if not 0 <= i < len(P.cells):
            return self.send(dict(cell=0))
        L = P.cells[i]["cell"]
        n = int(L[y, x]) if 0 <= y < L.shape[0] and 0 <= x < L.shape[1] else 0
        if not n:
            return self.send(dict(cell=0))
        row = P.region_tables[i].set_index("cell").loc[n]
        self.send(dict(cell=n, expresses=row.expresses, clump=bool(row.clump), counted=bool(row.counted), nucleus=round(float(row.nucleus_um2)),
                       dots={c["label"]: int(row[f"dots {c['label']}"]) for c in P.regions[i]["panel"]["genes"]}))


class Excel(Base):
    async def get(self):
        if not self.check_ready():
            return
        import io
        out = io.BytesIO()
        await self.work(APP.excel, out)
        self.set_header("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.set_header("Content-Disposition", 'attachment; filename="HCR_results.xlsx"')
        self.finish(out.getvalue())


class Export(Base):
    async def post(self):
        if APP.job["running"]:
            return self.fail("The app is still working. Please wait, then save again.", 409)
        if not self.check_ready():
            return
        APP.job = dict(running=True, progress=0.0, text="Saving", error=None)
        try:
            chosen = str(self.body().get("folder") or "").strip().strip('"')
            target = APP.target(chosen)                        # checked first, so that a wrong folder is reported at once
            folder = await self.work(APP.export, lambda x, t: APP.job.update(progress=x, text=t), target)
            self.send(dict(folder=str(folder)))
        except UserError as e:
            self.fail(str(e))
        except OSError as e:
            self.fail(f"The results could not be saved: {e}")
        finally:
            APP.job.update(running=False)


def make_app():
    """The web addresses of the app, and the class that answers each one. The tests use it too."""
    return tornado.web.Application([
        (r"/", Home), (r"/api/setup", Setup), (r"/api/pick", Pick), (r"/api/scan", Scan),
        (r"/api/upload", Upload), (r"/api/run", Run), (r"/api/stop", Stop), (r"/api/status", Status), (r"/api/state", State),
        (r"/api/fig", Figure), (r"/api/layer", Layer), (r"/api/zcheck", ZCheck), (r"/api/zslice", ZSlice),
        (r"/api/corr", Correlation), (r"/api/corrimg", CorrelationImage), (r"/api/cell", Cell), (r"/api/excel", Excel), (r"/api/export", Export),
        (r"/static/(.*)", tornado.web.StaticFileHandler, dict(path=str(HERE / "static")))])


def is_this_app(port):
    """True if the HCR FISH app already answers on this port (and not some other program)."""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/setup", timeout=3) as r:
            return "steps" in json.loads(r.read())
    except (OSError, ValueError):               # integrity: no answer, or not this app: the port belongs to another program
        return False


def listen(app, first=PORT, tries=20):
    """Start on the first free port. Returns (port, already running)."""
    for port in range(first, first + tries):
        try:
            app.listen(port, "127.0.0.1")
            return port, False
        except OSError:
            if is_this_app(port):
                return port, True
            print(f"  Port {port} is used by another program. Trying {port + 1}.")
    raise SystemExit(f"Ports {first} to {first + tries - 1} are all in use. Close some programs, or start with another port: "
                     f"set the environment variable HCR_PORT, for example HCR_PORT=9000.")


async def main():
    app = make_app()
    port, running = listen(app)
    url = f"http://127.0.0.1:{port}"
    browser = "--no-browser" not in sys.argv
    if running:
        print(f"The app is already running at {url}." + (" Opening it in your browser." if browser else ""))
        if browser:
            webbrowser.open(url)
        return
    print(f"\n  The HCR FISH app is running at {url}\n  Keep this window open while you work. Close it to stop the app.\n")
    if browser:
        webbrowser.open(url)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
