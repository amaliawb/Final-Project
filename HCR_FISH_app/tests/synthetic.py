"""Small fake microscope images for the tests, so that no real (very large) image files are needed.

Each fake slide is a grid of 16 round nuclei (DAPI). Around some of them there are HCR dots of two genes:

    gene ACTB (546 channel): cells 0 to 9   -> 10 positive cells, 8 dots each
    gene GAPDH (647 channel): cells 6 to 13 ->  8 positive cells, 6 dots each
    both genes:               cells 6 to 9  ->  4 cells

The negative control has the same nuclei, but no dots: only noise.
"""
import functools
import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import tifffile

APP_DIR = Path(__file__).absolute().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import reader  # noqa: E402

PX = 0.25                   # µm per pixel
ZSTEP = 0.3                 # µm between slices
SIZE = 320                  # pixels
SLICES = 7
GRID = [(40 + 64 * i, 40 + 64 * j) for i in range(4) for j in range(4)]       # nucleus centres (y, x)
GENE_A_CELLS, GENE_B_CELLS = range(0, 10), range(6, 14)
DOTS_A, DOTS_B = 8, 6

# Every test run uses its own folder inside tests/_work, also for the fast local copies of the images.
# Nothing is written outside the project folder, and the real cache is never touched.
(Path(__file__).absolute().parent / "_work").mkdir(exist_ok=True)
WORK = Path(tempfile.mkdtemp(prefix="run_", dir=Path(__file__).absolute().parent / "_work"))
reader.CACHE = WORK / "cache"


def _blob(shape, y, x, sigma):
    yy, xx = np.ogrid[:shape[0], :shape[1]]
    return np.exp(-((yy - y) ** 2 + (xx - x) ** 2) / (2 * sigma ** 2))


def field(rng, with_dots=True, size=(SIZE, SIZE), centres=GRID):
    """-> (Z, C, Y, X) uint16. Channel 0 = DAPI, 1 = ACTB, 2 = GAPDH."""
    H, W = size
    out = np.zeros((SLICES, 3, H, W), np.float32)
    yy, xx = np.ogrid[:H, :W]
    nuclei = np.zeros((H, W), np.float32)
    for y, x in centres:
        nuclei += ((yy - y) ** 2 + (xx - x) ** 2 <= 12 ** 2)
    from scipy import ndimage as ndi
    nuclei = ndi.gaussian_filter(nuclei, 1.5) * 3000
    for z in range(SLICES):
        out[z, 0] = 200 + nuclei * np.exp(-((z - 3) ** 2) / 8)
        out[z, 1:] = 300
    if with_dots:
        for gene, cells, n in ((1, GENE_A_CELLS, DOTS_A), (2, GENE_B_CELLS, DOTS_B)):
            for k in cells:
                if k >= len(centres):
                    continue
                cy, cx = centres[k]
                for d in range(n):
                    angle, radius = rng.uniform(0, 2 * np.pi), rng.uniform(6, 17)
                    y, x, z0 = cy + radius * np.sin(angle), cx + radius * np.cos(angle), rng.integers(2, 5)
                    spot = _blob((H, W), y, x, 1.3) * 1500
                    for z in range(SLICES):
                        out[z, gene] += spot * np.exp(-((z - z0) ** 2) / 2)
    out += rng.normal(0, 25, out.shape)
    return np.clip(out, 0, 65535).astype(np.uint16)


def write_imagej(path, stack):
    tifffile.imwrite(path, stack, imagej=True, resolution=(1 / PX, 1 / PX),
                     metadata={"axes": "ZCYX", "spacing": ZSTEP, "unit": "um"})
    return Path(path)


def as_user(info, genes=("ACTB", "GAPDH")):
    """The file list as the user sets it up on the page: channel 1 is the nuclei, the others are genes."""
    for c in info["channels"]:
        if c["index"] == 0:
            c.update(role="nuclei", label="DAPI")
        else:
            c.update(role="gene", label=genes[c["index"] - 1])
    return info


def make_folder(folder=None):
    """A folder with one slide and one negative control, as the user would have it."""
    folder = Path(folder or WORK / "images")
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(1)
    write_imagej(folder / "slide1_ACTB-546_GAPDH-647.tif", field(rng, True))
    write_imagej(folder / "slide9_NC.tif", field(rng, False))
    return folder


@functools.lru_cache(maxsize=None)
def analysed():
    """One full analysis with the default settings. Many tests look at it, so it runs only once.

    -> (project, painter, settings, files)
    """
    import params
    from figures import Painter
    from pipeline import Project

    files, problems = reader.scan(make_folder())
    assert not problems, problems
    files = [as_user(f) for f in files]
    settings = params.clean({})
    project = Project(files)
    project.run(settings, lambda x, text: None)
    # The images were read from memory-mapped files, which Windows cannot delete while they are open.
    # Ordinary copies in memory let the test folder be deleted at the end.
    for t in project.tiles:
        t["raw"] = np.array(t["raw"])
    import gc
    gc.collect()
    return project, Painter(project, settings), settings, files


def cleanup():
    """Delete this run's folder, and any folder that an earlier, interrupted run left behind."""
    import gc
    import shutil
    # The fast local copies are opened as memory maps. Windows cannot delete a file that is still open,
    # so the results that hold them are let go first.
    analysed.cache_clear()
    if "server" in sys.modules:
        sys.modules["server"].APP.__init__()
    gc.collect()
    for old in WORK.parent.glob("run_*"):
        shutil.rmtree(old, ignore_errors=True)


if os.environ.get("HCR_KEEP_TEST_FILES") != "1":
    import atexit
    atexit.register(cleanup)
