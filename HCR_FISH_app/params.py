"""Every setting of the app, with its default and a plain-English explanation.

The website and the README both use these texts, so they are written only once, here.
"""

STEPS = [
    ("stitch", "Stitch"), ("z", "Z-projection"), ("cells", "Cells"),
    ("dots", "Dots (LoG)"), ("zcheck", "Check the dots in Z"), ("results", "Results"), ("final", "Final HCR image"),
]


def P(id, step, name, default, kind, what, up, down, unit="", lo=None, hi=None, inc=None,
      options=None, threshold=False, also=()):
    """`step` is where the setting lives; `also` lists other steps that show it too."""
    return dict(id=id, step=step, name=name, default=default, kind=kind, what=what, up=up, down=down, unit=unit,
                lo=lo, hi=hi, inc=inc, options=options, threshold=threshold, also=list(also))


PARAMS = [
    # ---------------------------------------------------------------- stitch
    P("stitch_on", "stitch", "Stitch overlapping images", True, "bool",
      "Join neighbouring images of the same slide into one big picture, if they overlap.",
      "On: cells in the overlap are counted once.",
      "Off: every image is analysed alone. Cells in an overlap are then counted twice."),
    P("min_match", "stitch", "Minimum match to merge", 0.4, "range",
      "How alike two images must look in the area they share (0 = nothing alike, 1 = identical). "
      "Pairs below this are not merged.",
      "Stricter. Images that only partly match stay separate.",
      "More forgiving. Too low can glue together images that do not belong together.",
      lo=0.1, hi=0.95, inc=0.05, threshold=True),
    # ---------------------------------------------------------------- z
    P("z_mode", "z", "How to choose the Z-range", "auto", "choice",
      "Automatic finds the slices where the dots are sharpest. Manual lets you type the first and last slice.",
      "", "", options=[["auto", "Automatic (recommended)"], ["manual", "Manual"]]),
    P("z_coverage", "z", "Dots to keep in the Z-range", 90, "range",
      "Automatic mode only. Every dot is sharpest in one slice. The app keeps the shortest range of slices that "
      "holds this percentage of the dots.",
      "More slices: fewer dots are lost, but more blur and noise are added.",
      "Fewer slices: a cleaner image, but dots in cells lying higher or lower are lost.",
      unit="%", lo=40, hi=100, inc=5, threshold=True),
    P("z_first", "z", "First slice", 1, "number", "Manual mode only. The first slice to include.",
      "Leaves out more of the bottom of the stack.", "Includes more of the bottom.", lo=1, hi=500, inc=1),
    P("z_last", "z", "Last slice", 21, "number", "Manual mode only. The last slice to include.",
      "Includes more of the top of the stack.", "Leaves out more of the top.", lo=1, hi=500, inc=1),
    P("z_method", "z", "How to flatten the slices", "max", "choice",
      "Maximum keeps the brightest value of every pixel, which is best for dots. Average is smoother, but makes "
      "dots fainter.", "", "", options=[["max", "Maximum (recommended)"], ["mean", "Average"]]),
    P("bar_on", "z", "Show a scale bar", True, "bool",
      "Draws a white line with its length in µm on the pictures of steps 2, 4 and 6, and in the files you save.",
      "On: every picture has a scale bar.", "Off: no scale bar.", also=["dots", "final"]),
    P("bar_um", "z", "Scale bar length", 0, "range",
      "The length of the scale bar. 0 means that the app picks a length that fits each picture. A bar longer than the "
      "picture is replaced by one that fits.",
      "Longer bar.", "Shorter bar.", unit="µm", lo=0, hi=200, inc=5, also=["dots", "final"]),
    # ---------------------------------------------------------------- cells
    P("nuc_sens", "cells", "Nucleus sensitivity", 1.0, "range",
      "How easily a DAPI-stained area is accepted as a nucleus.",
      "Finds fainter nuclei, but outlines get bigger and haze may be counted.",
      "Only clear, bright nuclei are kept. Faint ones are missed.",
      lo=0.3, hi=3, inc=0.1, threshold=True),
    P("min_nuc", "cells", "Smallest nucleus", 12, "range",
      "DAPI objects smaller than this are treated as debris.",
      "Removes more small objects. Too high removes real small nuclei.",
      "Keeps small objects, including debris.", unit="µm²", lo=2, hi=100, inc=1, threshold=True),
    P("split_um", "cells", "Splitting touching nuclei", 2.5, "range",
      "Two nucleus centres must be at least this far apart to be cut into two cells.",
      "Fewer cuts. Touching nuclei may stay joined as one cell.",
      "More cuts. One nucleus (such as a lobed neutrophil nucleus) may be cut into pieces.",
      unit="µm", lo=1, hi=8, inc=0.5),
    P("cell_radius", "cells", "Cell size around the nucleus", 4, "range",
      "The app cannot see exact cell edges, so each cell is its nucleus grown outwards by this distance.",
      "Bigger cells with more dots each, but dots from a neighbour may be included.",
      "Smaller cells. Dots far from the nucleus are not counted.", unit="µm", lo=0, hi=15, inc=0.5),
    P("clump_um2", "cells", "Clump size limit", 200, "range",
      "A nucleus bigger than this is probably several cells stuck together. A clump can look like one cell "
      "that expresses everything, so clumps are marked and left out of the results.",
      "Fewer objects are called clumps. Real clumps may then look like co-expressing cells.",
      "More objects are called clumps. Large single cells (such as umbrella cells) may be left out.",
      unit="µm²", lo=40, hi=1000, inc=10, threshold=True),
    # ---------------------------------------------------------------- dots
    P("sigma", "dots", "Dot size (LoG sigma)", 1.5, "range",
      "The size of dot the LoG filter looks for. A dot is about 2.8 x this number wide.",
      "Looks for bigger, blurrier spots. Dots close together may merge.",
      "Looks for smaller, sharper spots. Too low picks up camera noise.",
      unit="pixels", lo=0.8, hi=5, inc=0.1),
    P("nc_dots", "dots", "False dots allowed in the negative control", 0.2, "range",
      "Sets the automatic dot threshold. The app raises the threshold until the negative control, which has no "
      "probe, has at most this many dots per cell.",
      "Lower threshold: more dots are found, but more of them are background.",
      "Higher threshold: fewer false dots, but weak real dots are lost.",
      unit="dots per cell", lo=0.02, hi=2, inc=0.02, threshold=True),
    P("noise_k", "dots", "Threshold when there is no negative control", 12, "range",
      "Used only if you did not choose a negative control. A dot must be this many times stronger than the noise. "
      "This is a guess, so please check the circles by eye.",
      "Stricter: fewer dots.", "Looser: more dots, more background.", unit="x noise", lo=3, hi=60, inc=1,
      threshold=True),
    P("af_on", "dots", "Remove autofluorescence", True, "bool",
      "Some debris glows in every colour. A real HCR dot is in one colour only. Dots found at the same place in "
      "two gene channels are removed.",
      "On: glowing debris is removed.", "Off: all dots are kept, including glowing debris."),
    P("af_radius", "dots", "Autofluorescence distance", 1.5, "range",
      "How close two dots of different colours must be to count as the same glowing speck (or the same double-colour "
      "spot, if you search for those).",
      "Removes more. If one gene has very many dots, real dots are also removed by chance.",
      "Removes less. Some glowing specks stay.", unit="pixels", lo=0.5, hi=5, inc=0.5, threshold=True),
    P("edge_on", "dots", "Ignore the edges of bright blobs (optional)", False, "bool",
      "Glowing debris has rough edges that can look like dots. This skips a dot if it lies next to a big bright object "
      "that is stronger than the dot itself. It is also done in the negative control, so debris there no longer pushes "
      "the automatic threshold up.",
      "On: fewer false dots, and often a lower automatic threshold. Some real dots beside bright objects are lost too.",
      "Off: nothing changes."),
    P("edge_max", "dots", "Blob strength allowed next to a dot", 1, "range",
      "Only used if blob edges are ignored. 1 means: the brightness step of the big object may be as large as the dot itself.",
      "More forgiving: keeps more dots, but more blob edges too.", "Stricter: removes more edges, but more real dots too.",
      unit="x the dot", lo=0.3, hi=4, inc=0.1, threshold=True),
    P("pair_on", "dots", "Find double-colour spots (optional)", False, "bool",
      "Looks for spots that have two fluorophores at the same place, such as green on top of red, which looks yellow. "
      "New pictures show these spots, and show them again with one colour moved aside so that you can see both dots.",
      "On: adds the pictures and a table of double-colour spots.", "Off: nothing changes."),
    P("pair_count", "dots", "What to do with double-colour spots", "show", "choice",
      "A double-colour spot can be two RNAs lying together, or debris that glows in every colour. Compare with the "
      "negative control before you count them.", "", "",
      options=[["show", "Only show them, do not count them"], ["count", "Count them as one dot of each gene"]]),
    P("pair_gene", "dots", "Which colour to move", "auto", "gene",
      "Only for the picture. The dots are still counted at their real place.", "", ""),
    P("pair_shift", "dots", "How far to move the colour", 5, "range",
      "Only for the picture. It never changes the results.",
      "The two dots are further apart. Too far, and they mix with other dots.",
      "The two dots are closer, and may still overlap.", unit="pixels", lo=1, hi=20, inc=1),
    # ---------------------------------------------------------------- results
    P("min_dots", "results", "Dots needed to call a cell positive", 3, "range",
      "A cell 'expresses' a gene if it has at least this many dots of it. You can also set it for each gene separately.",
      "Stricter: fewer positive cells, and fewer false ones.",
      "Looser: more positive cells, but one or two stray dots can make a cell positive.",
      unit="dots", lo=1, hi=30, inc=1, threshold=True),
    P("use_clumps", "results", "Include clumps in the results", False, "bool",
      "Choose whether clumps (see step 3) count as cells.",
      "On: clumps are counted. Co-expression will look higher than it really is.",
      "Off: only single cells are counted (recommended)."),
    # ---------------------------------------------------------------- final
    P("bright", "final", "Brightness", 99.9, "range",
      "Only changes how the picture looks. It never changes the results. The value is the percentage of pixels "
      "that stay below full brightness.",
      "Darker picture: only the brightest dots stand out.", "Brighter picture: weak signal and background show up.",
      unit="%", lo=98, hi=99.99, inc=0.01),
    P("bg_sigma", "final", "Glow removal", 8, "range",
      "Only changes how the picture looks. Smooth glow wider than this is removed from the gene colours.",
      "Keeps more of the glow.", "Removes more glow, so only small dots stay.",
      unit="pixels", lo=2, hi=60, inc=1),
    P("zoom_um", "final", "Size of the zoom area", 70, "range",
      "Width of the close-up in the figures. The app zooms in where most cells express more than one gene.",
      "Shows a larger area.", "Shows a closer view.", unit="µm", lo=20, hi=250, inc=5),
]

DEFAULTS = {p["id"]: p["default"] for p in PARAMS}


def clean(raw):
    """Check the values that come from the website. Anything missing or invalid becomes the default."""
    out = dict(DEFAULTS)
    for p in PARAMS:
        v = (raw or {}).get(p["id"], p["default"])
        if p["kind"] == "bool":
            v = bool(v)
        elif p["kind"] == "gene":                          # "auto" or the number of a channel
            v = str(v) if str(v).isdigit() else "auto"
        elif p["kind"] == "choice":
            v = v if v in [o[0] for o in p["options"]] else p["default"]
        else:
            try:
                v = min(max(float(v), p["lo"]), p["hi"])
                if isinstance(p["default"], int) and v == int(v):
                    v = int(v)
            except (TypeError, ValueError):
                v = p["default"]
        out[p["id"]] = v
    for name in ("thresholds", "min_dots_gene"):          # per-gene values, {"panel|gene": number}
        d = {}
        for k, v in ((raw or {}).get(name) or {}).items():
            try:
                if v not in (None, "") and 0 < float(v) < float("inf"):      # NaN and infinity are not numbers you can use
                    d[str(k)] = float(v)
            except (TypeError, ValueError):
                pass
        out[name] = d
    return out
