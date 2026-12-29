"""Reading microscope files (.nd2, .tif, .tiff) and guessing which channel is which gene."""
import hashlib
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import nd2
import numpy as np
import tifffile

EXT = (".nd2", ".tif", ".tiff")


def cache_folder():
    """Where copies of the images are kept for a fast reload: the usual place for such files on each system."""
    if os.environ.get("LOCALAPPDATA"):                                   # Windows
        base = Path(os.environ["LOCALAPPDATA"])
    elif sys.platform == "darwin":                                       # Mac
        base = Path.home() / "Library" / "Caches"
    elif os.environ.get("XDG_CACHE_HOME") or Path.home().is_dir():       # Linux
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    else:                                                                # integrity: no home folder (rare); the cache is only a speed-up
        base = Path(tempfile.gettempdir())
    return base / "HCR_FISH_app_cache"


CACHE = cache_folder()
CACHE_MAX_GB = 12
MEMBRANE = {"WGA", "CONA", "PHALLOIDIN", "ACTIN", "CD45", "MEMBRANE"}
NUCLEAR = {"DAPI", "HOECHST", "DRAQ5", "NUCLEI"}
GENE_COLORS = ["#ff2a2a", "#ffe600", "#22dd44", "#ff4dff", "#ff9a1f", "#39e6ff"]   # red, yellow, green ...


def dye_from_wavelength(em):
    if not em:
        return None
    for top, dye in ((490, "405"), (550, "488"), (605, "546"), (650, "594")):
        if em < top:
            return dye
    return "647"


def dye_from_name(name):
    n = name.lower()
    for words, dye in ((("dapi", "hoechst", "405"), "405"), (("gfp", "fitc", "488"), "488"),
                       (("tmr", "cy3", "tritc", "546", "555"), "546"), (("594", "texas", "mcherry"), "594"),
                       (("cy5", "647", "far red"), "647")):
        if any(w in n for w in words):
            return dye
    return None


def names_in_filename(filename):
    """'s100a9-647_CSF3R-a594' -> {'647': 'S100A9', '594': 'CSF3R'}"""
    near = {"555": "546", "565": "546", "550": "546", "610": "594", "633": "647", "640": "647", "514": "488"}
    out = {}
    for part in re.split(r"[_\s]+", Path(filename).stem):
        m = re.fullmatch(r"(.+?)-(?:alexa|af|a|cy)?(\d{3})", part, re.I)
        if m:
            out[near.get(m[2], m[2])] = m[1].upper()
    return out


def _tiff_info(path):
    """-> list of series that look like images, plus metadata."""
    with tifffile.TiffFile(path) as t:
        series = [s for s in t.series if s.axes.replace("S", "").endswith("YX")]
        if not series:
            raise ValueError("no microscope image found inside this TIFF")
        px = zstep = None
        stage, names = [], []
        if t.is_ome:
            meta = tifffile.xml2dict(t.ome_metadata).get("OME", {})
            images = meta.get("Image", [])
            for im in images if isinstance(images, list) else [images]:
                pix = im.get("Pixels", {})
                px = px or pix.get("PhysicalSizeX")
                zstep = zstep or pix.get("PhysicalSizeZ")
                ch = pix.get("Channel", [])
                names = names or [str(c.get("Name", "")) for c in (ch if isinstance(ch, list) else [ch])]
                pl = pix.get("Plane", [])
                pl = pl[0] if isinstance(pl, list) and pl else pl
                ok = isinstance(pl, dict) and "PositionX" in pl and "PositionY" in pl
                stage.append((float(pl["PositionX"]), float(pl["PositionY"])) if ok else None)
        elif t.is_imagej:
            ij = t.imagej_metadata or {}
            zstep = ij.get("spacing")
            tag = t.pages[0].tags.get("XResolution")
            if tag and tag.value[0] and str(ij.get("unit", "")).lower().strip() in ("um", "µm", "micron", "\\u00b5m"):
                px = tag.value[1] / tag.value[0]
            # ImageJ labels every slice; only use them if there is exactly one per channel
            labels = ij.get("Labels") or []
            names = [str(x) for x in labels]
        return [(s.axes, s.shape) for s in series], px, zstep, stage, names


def _split(axes, shape):
    """Sizes of position, Z and channel for one TIFF series."""
    size = dict(zip(axes, shape))
    if size.get("T", 1) > 1:
        raise ValueError("time-lapse files are not supported")
    if "S" in size:
        raise ValueError("this is a colour (RGB) picture. Please use the original microscope file")
    other = [a for a in axes if a not in "YXZCT"]
    pos = int(np.prod([size[a] for a in other])) if other else 1
    return pos, size.get("Z", 1), size.get("C", 1), size["Y"], size["X"], other


# ------------------------------------------------------------------ microscope settings ("metadata")
META = [                                                # (key, name, what it means)
    ("date", "Imaged on", "Date and start time saved by the microscope."),
    ("images", "Images (positions)", "How many places on the slide were imaged."),
    ("z", "Z-slices", "How many pictures were taken at different depths, at every place."),
    ("zstep", "Z-step", "The distance between two slices."),
    ("depth", "Z-stack length", "The distance from the first to the last slice: (number of slices - 1) x Z-step. Cells thicker than this "
                                "are not imaged completely."),
    ("pixels", "Image size", "Width x height of one image."),
    ("px", "Pixel size", "How much of the sample one pixel covers. Smaller = more detail."),
    ("field", "Field of view", "The area of the slide in one image."),
    ("objective", "Objective", "The lens that was used."),
    ("na", "Numerical aperture (NA)", "How much light the lens collects. Higher = sharper and brighter dots."),
    ("ri", "Refractive index", "Of the liquid between lens and glass. About 1.515 is immersion oil."),
    ("mode", "Microscopy type", "Widefield also records light from above and below the focus. That is the glow the LoG filter removes."),
    ("scope", "Microscope", "The microscope model."),
    ("camera", "Camera", "The camera model."),
    ("binning", "Binning", "1x1 = every camera pixel is kept. 2x2 = four pixels are joined: brighter, but less detail."),
    ("bits", "Bit depth", "How finely brightness is stored. 16-bit = up to 65,535 steps."),
    ("zoom", "Extra zoom", "Extra magnification after the objective."),
]


def _nd2_meta(f):
    """Collect the settings the microscope saved in an .nd2 file. Anything that is missing is left out."""
    out, chans = {}, []
    text = {}
    try:
        text = f.text_info or {}
    except Exception:
        pass
    desc = text.get("description", "").replace("\r", "")

    def find(pattern, source=desc):
        m = re.search(pattern, source)
        return m[1].strip() if m else None

    def attempt(work):                                   # old or unusual files may lack some of the information
        try:
            return work()
        except Exception:
            return None

    def when():
        """The date is saved as 09/12/2026, which can be read in two ways. The clock inside the file tells which is right."""
        jd = f.frame_metadata(0).channels[0].time.absoluteJulianDayNumber
        day = datetime(2000, 1, 1, 12) + timedelta(days=jd - 2451545)
        options = []
        for form in ("%d/%m/%Y %H:%M:%S", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %I:%M:%S %p", "%d/%m/%Y %I:%M:%S %p"):
            try:
                options.append(datetime.strptime(" ".join(text["date"].split()), form))
            except ValueError:
                pass
        best = min(options, key=lambda d: abs(d - day))
        return f"{best.day} {best:%b %Y, %H:%M}"

    out["date"] = attempt(when) or text.get("date")
    scope = attempt(lambda: f.metadata.channels[0].microscope)
    if scope:
        out["objective"] = scope.objectiveName
        out["na"] = scope.objectiveNumericalAperture
        out["ri"] = scope.immersionRefractiveIndex
        out["zoom"] = f"{scope.zoomMagnification:g}x" if scope.zoomMagnification else None
    out["mode"] = find(r"Modality: (.+)")
    out["scope"] = find(r"Microscope: (.+)")
    out["camera"] = find(r"Camera Name: (.+)")
    out["binning"] = find(r"Binning: (.+)")
    out["bits"] = attempt(lambda: f"{f.attributes.bitsPerComponentSignificant}-bit")
    planes = re.split(r"\nPlane #\d+:", "\n" + desc)[1:]
    channels = attempt(lambda: f.metadata.channels) or []
    for i, c in enumerate(channels):
        own = planes[i] if len(planes) == len(channels) else desc if len(channels) == 1 else ""
        em, na = c.channel.emissionLambdaNm, out.get("na")
        chans.append(dict(
            name=c.channel.name, exposure=find(r"Exposure: (.+)", own),
            filter=find(r"FilterChanger\([^)]*\): \d+ \((.+)\)", own),
            emission=f"{em:g} nm" if em else None,
            detail=f"{0.61 * em / na / 1000:.2f} µm" if em and na else None))
    return out, chans


def _meta(info, extra, channels):
    """Add what is known for every file type, and turn everything into text."""
    z, step, px = info["z"], info["zstep"], info["px"] if info["calibrated"] else None
    out = dict(extra, images=info["positions"], z=z, pixels=f"{info['width']} x {info['height']} pixels",
               zstep=f"{step:g} µm" if step and z > 1 else None, depth=f"{(z - 1) * step:g} µm" if step and z > 1 else None,
               px=f"{px:.4f} µm" if px else None,
               field=f"{info['width'] * px:.0f} x {info['height'] * px:.0f} µm" if px else None)
    return dict(values={k: str(out[k]) for k, _, _ in META if out.get(k) not in (None, "")},
                channels=channels or [dict(name=c["name"]) for c in info["channels"]])


def describe(path):
    """Read only the description of a file (fast), and guess the role of each channel."""
    path = str(path)
    name = os.path.basename(path)
    extra, extra_channels = {}, []
    if path.lower().endswith(".nd2"):
        with nd2.ND2File(path) as f:
            s = f.sizes
            if s.get("T", 1) > 1:
                raise ValueError("time-lapse files are not supported")
            npos, nz, nc, h, w = s.get("P", 1), s.get("Z", 1), s.get("C", 1), s["Y"], s["X"]
            v = f.voxel_size()
            px, zstep = v.x, v.z
            chans = [(c.channel.name, c.channel.emissionLambdaNm) for c in (f.metadata.channels or [])]
            stage = [None] * npos
            for loop in f.experiment:
                if loop.type == "XYPosLoop":
                    stage = [(p.stagePositionUm.x, p.stagePositionUm.y) for p in loop.parameters.points]
            calibrated = True
            extra, extra_channels = _nd2_meta(f)
    else:
        series, px, zstep, stage, names = _tiff_info(path)
        per = [_split(a, s) for a, s in series]
        npos, (_, nz, nc, h, w, _) = sum(p[0] for p in per), per[0]
        if any(p[1:5] != per[0][1:5] for p in per):
            raise ValueError("the images inside this TIFF have different sizes")
        chans = [(n, None) for n in names] if len(names) == nc else []
        stage = stage if len(stage) == npos else [None] * npos
        calibrated = bool(px)
        px = float(px or 0.1817)
    chans = chans or [(f"Channel {i + 1}", None) for i in range(nc)]

    from_name = names_in_filename(name)
    control = bool(re.search(r"(^|[_\-\s])(nc|neg|negative|noprobes?|control|ctrl)([_\-\s.]|$)", name, re.I))
    dyes = [dye_from_wavelength(em) or dye_from_name(cname) for cname, em in chans]
    # Many .tif files do not say which dye each channel shows, so the gene names in the file name cannot be matched.
    # If there is exactly one channel more than names, guess the usual order: DAPI first, then the dyes from short
    # to long wavelength. The user is asked to check it (see "guessed").
    guessed = not any(dyes) and len(from_name) == nc - 1 >= 1 and "405" not in from_name
    if guessed:
        dyes = ["405"] + sorted(from_name, key=int)
    channels, n_gene = [], 0
    for i, ((cname, em), dye) in enumerate(zip(chans, dyes)):
        label = from_name.get(dye) or (cname.upper() if not dye else None)
        if (label in NUCLEAR) or (dye == "405" and label is None):
            role, label, color = "nuclei", "DAPI", "#3b6bff"
        elif label in MEMBRANE or (dye == "488" and label is None and from_name == {} and nc > 3):
            role, label, color = "membrane", label or "WGA", "#ffffff"
        else:
            role, color = "gene", GENE_COLORS[n_gene % len(GENE_COLORS)]
            label = label or f"{dye} channel"
            n_gene += 1
        channels.append(dict(index=i, name=cname, dye=dye, role=role, label=label, color=color))
    info = dict(path=path, file=name, size_mb=round(os.path.getsize(path) / 1e6), positions=npos, z=nz, height=h,
                width=w, px=px, zstep=zstep, calibrated=calibrated, guessed=guessed, stage=stage, channels=channels,
                panel=Path(name).stem.split("_")[0] if not control else "Negative control", control=control, use=True)
    info["meta"] = _meta(info, extra, extra_channels)
    return info


def scan(folder):
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError("This folder does not exist. Copy the address from the bar at the top of File Explorer.")
    files, problems = [], []
    for p in sorted(folder.iterdir()):
        if p.suffix.lower() in EXT and p.is_file():
            try:
                files.append(describe(p))
            except Exception as e:                      # one broken file should not block the others
                problems.append(f"{p.name}: {e}")
    return files, problems


# ------------------------------------------------------------------ pixels, kept in a fast local copy
def _prune():
    items = sorted(CACHE.glob("*.npy"), key=lambda p: p.stat().st_atime)
    total = sum(p.stat().st_size for p in items)
    for p in items:
        if total < CACHE_MAX_GB * 1e9:
            break
        size = p.stat().st_size
        try:
            p.unlink()
            total -= size
        except OSError:
            pass                                        # still in use


def load(info, progress=lambda done, text: None):
    """Return the pixels as (position, Z, channel, Y, X). Reads from a local copy if there is one."""
    path = info["path"]
    st = os.stat(path)
    key = hashlib.sha1(f"{path}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:20]
    CACHE.mkdir(parents=True, exist_ok=True)
    local = CACHE / f"{key}.npy"
    if local.exists():
        os.utime(local)
        progress(1, f"{info['file']}: using the fast local copy")
        return np.load(local, mmap_mode="r")
    _prune()
    tmp = CACHE / f"{key}.part"
    shape = (info["positions"], info["z"], len(info["channels"]), info["height"], info["width"])
    out = None
    try:
        if path.lower().endswith(".nd2"):
            with nd2.ND2File(path) as f:
                lazy = f.to_dask()
                order = [a for a in f.sizes if a in "PZCYX"]
                keep = tuple(slice(None) if a in "PZCYX" else 0 for a in f.sizes)
                lazy = lazy[keep]
                for a in "PZC":
                    if a not in order:
                        lazy, order = lazy[None], [a] + order
                lazy = lazy.transpose([order.index(a) for a in "PZCYX"])
                out = np.lib.format.open_memmap(tmp, "w+", dtype=f.dtype, shape=shape)
                for p in range(shape[0]):
                    for z in range(shape[1]):
                        out[p, z] = np.asarray(lazy[p, z])
                        progress((p * shape[1] + z + 1) / (shape[0] * shape[1]),
                                 f"Reading {info['file']}, image {p + 1} of {shape[0]}")
        else:
            with tifffile.TiffFile(path) as t:
                series = [s for s in t.series if s.axes.replace("S", "").endswith("YX")]
                out, at = None, 0
                for s in series:
                    npos, nz, nc, h, w, other = _split(s.axes, s.shape)
                    a, axes = s.asarray(), s.axes
                    if "T" in axes:
                        a, axes = a.squeeze(axes.index("T")), axes.replace("T", "")
                    for x in "ZC":
                        if x not in axes:
                            a, axes = a[None], x + axes
                    a = a.transpose([axes.index(x) for x in other] + [axes.index(x) for x in "ZCYX"])
                    a = a.reshape(npos, nz, nc, h, w)
                    if out is None:
                        out = np.lib.format.open_memmap(tmp, "w+", dtype=a.dtype, shape=shape)
                    out[at:at + npos] = a
                    at += npos
                    progress(at / shape[0], f"Reading {info['file']}")
        out.flush()
        del out
    except BaseException:
        # integrity: reading stopped halfway (Stop button or an error). The unfinished copy is deleted, never used.
        out = None                              # closes the file, so that Windows allows deleting it
        try:
            tmp.unlink(missing_ok=True)
        except OSError:                         # still open somewhere: the next read of this file overwrites it
            print(f"  Could not delete the unfinished copy {tmp}; it will be overwritten next time.")
        raise
    os.replace(tmp, local)
    return np.load(local, mmap_mode="r")
