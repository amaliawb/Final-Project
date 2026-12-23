# HCR FISH app

A small website that runs on your own computer. It takes microscope images of HCR FISH on urine cells and shows which cells express which genes.

The app was written with Claude Code (an AI coding assistant) from the requests below. The app is in the folder [`HCR_FISH_app`](HCR_FISH_app).

---

## Part 1: What I asked for

**The problem.** In HCR FISH, every RNA molecule of a gene is seen as a small glowing dot under the microscope. The raw files are hard to read: each slide is several images, each image has many depth slices, and the dots lie on top of blurry glow. I wanted an app that turns these files into clear pictures and numbers.

**What the app had to do:**

1. **Stitch** the images of a slide into one picture, if they overlap.
2. Find the **best range of Z-slices**, and flatten the image in that range (a Z-projection).
3. Apply a **LoG filter**, so that real dots can be seen.
4. Make **figures** that explain the results, and a **final HCR image for each panel** that shows which cells express the genes, and whether the genes are in the same cell or in separate cells.

**How it had to work:**

- Be able to **export figures** as images.
- Explain every **parameter**, and say which ones are thresholds.
- Run first with **default settings**. Then show the settings next to the images, explain what changing them does, and allow the images to be **reloaded**.
- Be **easy for beginners**, with an explanation at each step.
- Have a **light blue** design with drawings of FISH and HCR.

**Changes and additions I asked for later, in order:**

*15 December 2026*

1. An option for a **scale bar** on the pictures after the Z-projection and after the LoG filter.
2. An **optional** tool for spots with **two fluorophores** (for example green on top of red, which looks yellow). It finds these spots and moves one colour a little, so that both dots can be seen. It is off unless the user switches it on.
3. A way to **choose which channels** to look at, and leave out the others.
4. A start file that does the **setup by itself**, so that the app can run on other computers.
5. A **microscope settings** section at the start, such as the number of Z-slices and the length of the Z-stack in µm.
6. Better choices for **different cell types**. Urine has small immune cells and large epithelial cells, so I asked what the smallest nucleus should be, how to set the cell size around the nucleus, and how many dots make a cell positive (based on published research).
7. **Sharper figures**, because the first ones were a little blurry.
8. A way to **change the background threshold**, because I could see many KRT13 dots in slide 2 that the app treated as background.
9. An option to **ignore the edges of bright blobs**, and an **alert** if the app treats most dots as background. The app must test several thresholds itself.
10. One button that **reloads all results** after a setting is changed, not only the step it belongs to.
11. A correction: **do not compare the 546 (TMR) channel of slide 1 and slide 2**. UPK1B in slide 1 has the same dye as KRT13 in slide 2, so slide 1 is not a control for KRT13.
12. Use the number of **Z-slices** a dot spans to tell real dots from false ones. I then changed this request: do not use it as a rule, only **report the number of dots and their Z-range** after the analysis.
13. A **check of the whole app** and of all the settings I asked for.

*16 December 2026*

14. Pictures of the **areas where cells express more than one gene**, and **close-ups** of these cells with each gene in its own colour.
15. An option to **choose the folder** for the saved results, by browsing the folders of the computer.
16. **No test results in my results folder.** It may hold only what I saved myself.
17. The **Z-slice gap** between the dots of two genes in the same cell, next to the number of cells that have both. Two cells can lie on top of each other, and their dots would then look as if they were in one cell.

*23 December 2026*

18. A **check of the app for mistakes**, and a fix for each one found. See [What was fixed](#what-was-fixed-on-23-december) below.
19. **Automatic tests** for the app. See [Tests](#tests) below.
20. Use the **gene names from the file name for `.tif` files** too (an idea from Michal Azimov, who tested the app). A `.tif` file often does not say which dye is in which channel. If the file name has one name less than the file has channels, the first channel becomes DAPI and the names follow from short to long wavelength. A note asks the user to check it.

---

## Part 2: The app

The microscope images are not in this repository, because each one is larger than GitHub allows (100 MB). Choose your own images in step 1.

### How to start it

1. Double-click **`HCR_FISH_app/Start_HCR_App.bat`**. A black window opens, and then the website opens in your browser.
2. Keep the black window open while you work. Close it to stop the app.

**On a new computer** (Windows, 64-bit), the same file does the setup by itself. The first start needs the internet and takes about 5 minutes. It downloads Python and the libraries into one folder, `%LOCALAPPDATA%\HCR_FISH_app_env` (about 450 MB), for this user only. No administrator rights are needed. To remove it, delete that folder. Later starts skip the setup.

**Without the `.bat` file** (for example on a Mac, not tested), install Python 3.12, open a terminal in the `HCR_FISH_app` folder, and run:

```
pip install -r requirements.txt
python server.py
```

### How to use it

1. **Choose the folder** with your images (`.nd2`, `.tif` or `.tiff`) and press **Look for images**. You can also drop files on the page.
2. **Check the setup.** The app reads the gene names from file names such as `slide1_s100a9-647_CSF3R-a594.nd2`. An `.nd2` file says which dye is in each channel. A `.tif` file often does not, so the app then guesses the usual order (DAPI first, then 488, 546, 594, 647) and asks you to check it. Tick **Negative control** for a slide without probes.
3. **Read the microscope settings.** They appear below the files (see the next section).
4. Press **Run the analysis**. The first run on 4 GB of images takes about 3 to 4 minutes.
5. **Scroll through the steps.** Read the notes marked "Check".
6. **Change a setting** next to a picture in any step. A yellow bar at the bottom lists what you changed. Press **Reload all results** once: every picture, table and result is updated. (Steps that do not depend on the change keep their result, which saves time.)
7. Press **Save all results**. The figures, an Excel file and the settings are saved in `HCR_FISH_app/results`, or in any folder you choose with **Browse** next to the button. Each time, the app makes a new folder with the date and time, so nothing is overwritten.

The original image files are never changed, and nothing is sent to the internet.

### Microscope settings (metadata)

A microscope file also stores how the images were taken. The app shows this before step 1, with an explanation of each line:

- **Z-stack:** number of slices, step between slices, and total length. The length is the distance from the first to the last slice: (slices - 1) x step. Example: 21 slices with a step of 0.3 µm give 6 µm.
- **Image:** pixel size, image size, field of view, and number of images.
- **Microscope:** objective, numerical aperture, camera, binning, and date.
- **Each colour:** filter, emission and exposure time.

The app also checks that all files were imaged with the same settings. If not, it warns you, because the negative control is then not a fair comparison. The lamp power and the camera gain are not shown, because they were not readable in the files. A `.tif` file usually stores much less than an `.nd2` file. The table is also saved in the Excel file, in the sheet `microscope`.

### What happens in each step

| Step | What the app does | Why |
|---|---|---|
| 1. Stitch | Uses the stage position saved in the file, then slides the images until the nuclei in the overlap fit. It merges only images that really match. | A cell in an overlap is counted once, not twice. |
| 2. Z-projection | Finds the slice in which each dot is sharpest, and keeps the shortest range that holds 90% of the dots. Then it keeps the brightest value of each pixel. | Cells lie at different depths, so one slice does not show all dots. |
| 3. Cells | Finds the nuclei (DAPI), cuts touching ones apart, and draws a cell area around each. Very large nuclei are marked as clumps. | A clump of cells looks like one cell that expresses everything. |
| 4. Dots (LoG) | Filters the image, counts spots above a threshold, and removes debris that glows in several colours. | Only real dots should be counted. |
| 5. Results | Counts the dots of each gene in each cell, and compares the genes. | Shows if genes are in the same cell or in separate cells. |
| 6. Final HCR image | Draws the real image next to a map of the cells. You can also zoom and move around in the image. | One picture that shows the result. |

**What is the LoG filter?** LoG means *Laplacian of Gaussian*. It first blurs the image a little (Gaussian), which removes noise. Then it asks for every pixel: is it brighter than the ring around it (Laplacian)? A dot gets a high score. A smooth glow gets a score of about 0, even if it is very bright.

**How is the dot threshold chosen?** The negative control has no probes, so it should have no dots. The app raises the threshold until the control has at most 0.2 dots per cell, and uses the same threshold on the real slides. Without a negative control the app can only guess from the noise, and it says so.

**How does the app know that a threshold is wrong?** After every run it tests lower thresholds for each gene, with 3, 5 or 10 dots needed. A lower threshold always gives more dots, so the app compares each area with the negative control. It shows a red alert only if:

- at least a third of the dots above the control level are lost now, and
- many more cells become positive (at least twice as many, and at least 10 cells), and
- at most 2% of the control cells become positive.

The alert has a button that tries the suggested values. It is a suggestion, so always look at the circles. The app also warns you about the opposite: a threshold so low that more than 5% of the control cells are positive. Every tested threshold is in a table in step 4 and in the Excel file. If part of the image is overexposed (the camera's highest value), the alert says so.

**What are blob edges?** Glowing debris has rough edges that look like dots to the LoG filter. If the control has a lot of debris, the automatic threshold becomes too high. The option compares each dot with the brightness step of the big objects next to it. If the big object is stronger, the dot is skipped.

**How many Z-slices does a dot span?** Step 5 shows this for every gene, next to the number of dots. It is only information and does not change which dots count. In theory a dot is about 3 slices tall with a step of 0.3 µm. In the first test slides, the dots of S100A9 (a strong signal) were usually 6 to 8 slices tall, and almost none fitted in 3. The glowing specks in the negative control were just as tall. So the height alone cannot tell real dots from false ones on those slides.

**Which cells express more than one gene?** Step 5 has two pictures for each area. The first shows the whole area, with a coloured outline around every cell that expresses more than one gene. The second shows close-ups of up to 8 of these cells: all genes together, each gene alone in its own colour, and the dots that were counted. The app picks the clearest cells of every combination, so they are examples and not typical cells. Check that the dots are really inside the white outline, because the outline is only an estimate of the cell edge.

**What is the Z gap between two genes?** The app flattens the stack, so two cells on top of each other look like one cell. Step 5 therefore shows how far apart in depth the two genes are. For each cell with both genes, it takes the middle slice (the median) of the dots of each gene. The gap is the distance between these two slices, also given in µm. The table shows the usual gap, and the number of cells where the two genes are at "clearly different depths": a gap of at least 3 slices that is unlikely to be luck (Mann-Whitney rank test, p below 0.01). With only a few dots the test cannot tell, so "not clear" does not mean "same depth". Dots in the first or last slice may really lie outside the stack, and then the true gap is larger. A list below it has every cell, with the largest gap first, and is also in the Excel file (sheet `Z gap per cell`). A large gap is a reason to look at the original images, not proof of two cells: one round cell can be thicker than the whole stack. A small gap is not proof of one cell either. The gap changes no result. If a cell lies on the seam of two stitched images, only the dots from one image are used, because the two images can be at different heights.

**What does "not above background" mean?** The dots of the whole slide are compared with the control at the same threshold. A lower threshold adds dots to both, so it helps only if the slide gains many more. The app also looks at each area alone, because a gene can be present in one area only.

**What about double-colour spots?** They can be two RNAs lying together, or debris that glows in every colour. With the option switched on, the app shows each spot, moves the colours apart, and compares the number of spots with chance and with the negative control. They are counted only if you choose that.

### All settings

You do not need to change anything for the first run. Settings marked "yes" under *Threshold?* decide what counts and what does not, so check those by eye.

#### Step 1: Stitch

| Setting | Default | Threshold? | What it does | What changing it does |
|---|---|---|---|---|
| Stitch overlapping images | on |  | Join neighbouring images of the same slide into one big picture, if they overlap. | On: cells in the overlap are counted once. Off: every image is analysed alone. Cells in an overlap are then counted twice. |
| Minimum match to merge | 0.4 | yes | How alike two images must look in the area they share (0 = nothing alike, 1 = identical). Pairs below this are not merged. | **Higher:** Stricter. Images that only partly match stay separate. **Lower:** More forgiving. Too low can glue together images that do not belong together. |

#### Step 2: Z-projection

| Setting | Default | Threshold? | What it does | What changing it does |
|---|---|---|---|---|
| How to choose the Z-range | Automatic (recommended) |  | Automatic finds the slices where the dots are sharpest. Manual lets you type the first and last slice. | - |
| Dots to keep in the Z-range | 90 % | yes | Automatic mode only. Every dot is sharpest in one slice. The app keeps the shortest range of slices that holds this percentage of the dots. | **Higher:** More slices: fewer dots are lost, but more blur and noise are added. **Lower:** Fewer slices: a cleaner image, but dots in cells lying higher or lower are lost. |
| First slice | 1 |  | Manual mode only. The first slice to include. | **Higher:** Leaves out more of the bottom of the stack. **Lower:** Includes more of the bottom. |
| Last slice | 21 |  | Manual mode only. The last slice to include. | **Higher:** Includes more of the top of the stack. **Lower:** Leaves out more of the top. |
| How to flatten the slices | Maximum (recommended) |  | Maximum keeps the brightest value of every pixel, which is best for dots. Average is smoother, but makes dots fainter. | - |
| Show a scale bar | on |  | Draws a white line with its length in µm on the pictures of steps 2, 4 and 6, and in the files you save. | On: every picture has a scale bar. Off: no scale bar. |
| Scale bar length | 0 (automatic) |  | The length of the scale bar. 0 means that the app picks a length that fits each picture. A bar longer than the picture is replaced by one that fits. | **Higher:** Longer bar. **Lower:** Shorter bar. |

#### Step 3: Cells

| Setting | Default | Threshold? | What it does | What changing it does |
|---|---|---|---|---|
| Nucleus sensitivity | 1.0 | yes | How easily a DAPI-stained area is accepted as a nucleus. | **Higher:** Finds fainter nuclei, but outlines get bigger and haze may be counted. **Lower:** Only clear, bright nuclei are kept. Faint ones are missed. |
| Smallest nucleus | 12 µm² | yes | DAPI objects smaller than this are treated as debris. | **Higher:** Removes more small objects. Too high removes real small nuclei. **Lower:** Keeps small objects, including debris. |
| Splitting touching nuclei | 2.5 µm |  | Two nucleus centres must be at least this far apart to be cut into two cells. | **Higher:** Fewer cuts. Touching nuclei may stay joined as one cell. **Lower:** More cuts. One nucleus (such as a lobed neutrophil nucleus) may be cut into pieces. |
| Cell size around the nucleus | 4 µm |  | The app cannot see exact cell edges, so each cell is its nucleus grown outwards by this distance. | **Higher:** Bigger cells with more dots each, but dots from a neighbour may be included. **Lower:** Smaller cells. Dots far from the nucleus are not counted. |
| Clump size limit | 200 µm² | yes | A nucleus bigger than this is probably several cells stuck together. A clump can look like one cell that expresses everything, so clumps are marked and left out of the results. | **Higher:** Fewer objects are called clumps. Real clumps may then look like co-expressing cells. **Lower:** More objects are called clumps. Large single cells (such as umbrella cells) may be left out. |

#### Step 4: Dots (LoG)

| Setting | Default | Threshold? | What it does | What changing it does |
|---|---|---|---|---|
| Dot size (LoG sigma) | 1.5 pixels |  | The size of dot the LoG filter looks for. A dot is about 2.8 x this number wide. | **Higher:** Looks for bigger, blurrier spots. Dots close together may merge. **Lower:** Looks for smaller, sharper spots. Too low picks up camera noise. |
| False dots allowed in the negative control | 0.2 dots per cell | yes | Sets the automatic dot threshold. The app raises the threshold until the negative control, which has no probe, has at most this many dots per cell. | **Higher:** Lower threshold: more dots are found, but more of them are background. **Lower:** Higher threshold: fewer false dots, but weak real dots are lost. |
| Threshold when there is no negative control | 12 x noise | yes | Used only if you did not choose a negative control. A dot must be this many times stronger than the noise. This is a guess, so please check the circles by eye. | **Higher:** Stricter: fewer dots. **Lower:** Looser: more dots, more background. |
| Remove autofluorescence | on |  | Some debris glows in every colour. A real HCR dot is in one colour only. Dots found at the same place in two gene channels are removed. | On: glowing debris is removed. Off: all dots are kept, including glowing debris. |
| Autofluorescence distance | 1.5 pixels | yes | How close two dots of different colours must be to count as the same glowing speck (or the same double-colour spot, if you search for those). | **Higher:** Removes more. If one gene has very many dots, real dots are also removed by chance. **Lower:** Removes less. Some glowing specks stay. |
| Ignore the edges of bright blobs (optional) | off |  | Glowing debris has rough edges that can look like dots. This skips a dot if it lies next to a big bright object that is stronger than the dot itself. It is also done in the negative control, so debris there no longer pushes the automatic threshold up. | On: fewer false dots, and often a lower automatic threshold. Some real dots beside bright objects are lost too. Off: nothing changes. |
| Blob strength allowed next to a dot | 1 x the dot | yes | Only used if blob edges are ignored. 1 means: the brightness step of the big object may be as large as the dot itself. | **Higher:** More forgiving: keeps more dots, but more blob edges too. **Lower:** Stricter: removes more edges, but more real dots too. |
| Find double-colour spots (optional) | off |  | Looks for spots that have two fluorophores at the same place, such as green on top of red, which looks yellow. New pictures show these spots, and show them again with one colour moved aside so that you can see both dots. | On: adds the pictures and a table of double-colour spots. Off: nothing changes. |
| What to do with double-colour spots | Only show them, do not count them |  | A double-colour spot can be two RNAs lying together, or debris that glows in every colour. Compare with the negative control before you count them. | - |
| Which colour to move | all except the first colour |  | Only for the picture. The dots are still counted at their real place. | - |
| How far to move the colour | 5 pixels |  | Only for the picture. It never changes the results. | **Higher:** The two dots are further apart. Too far, and they mix with other dots. **Lower:** The two dots are closer, and may still overlap. |
| Dot threshold for each gene | automatic | yes | Replaces the automatic threshold of one gene with your own number. | **Higher:** fewer dots, only strong ones. **Lower:** more dots, more background. |

#### Step 5: Results

| Setting | Default | Threshold? | What it does | What changing it does |
|---|---|---|---|---|
| Dots needed to call a cell positive | 3 dots | yes | A cell 'expresses' a gene if it has at least this many dots of it. You can also set it for each gene separately. | **Higher:** Stricter: fewer positive cells, and fewer false ones. **Lower:** Looser: more positive cells, but one or two stray dots can make a cell positive. |
| Include clumps in the results | off |  | Choose whether clumps (see step 3) count as cells. | On: clumps are counted. Co-expression will look higher than it really is. Off: only single cells are counted (recommended). |
| Dots needed, for each gene | same as above | yes | Sets the number of dots for one gene only. | Same as above. |

#### Step 6: Final HCR image

| Setting | Default | Threshold? | What it does | What changing it does |
|---|---|---|---|---|
| Brightness | 99.9 % |  | Only changes how the picture looks. It never changes the results. The value is the percentage of pixels that stay below full brightness. | **Higher:** Darker picture: only the brightest dots stand out. **Lower:** Brighter picture: weak signal and background show up. |
| Glow removal | 8 pixels |  | Only changes how the picture looks. Smooth glow wider than this is removed from the gene colours. | **Higher:** Keeps more of the glow. **Lower:** Removes more glow, so only small dots stay. |
| Size of the zoom area | 70 µm |  | Width of the close-up in the figures. The app zooms in where most cells express more than one gene. | **Higher:** Shows a larger area. **Lower:** Shows a closer view. |

### How the code is organised

All files are in the folder `HCR_FISH_app`.

| File | What it does |
|---|---|
| `server.py` | The web server. Receives the clicks from the website, starts the analysis, and sends back pictures and tables. |
| `reader.py` | Opens `.nd2` and `.tif` files and guesses which channel is which gene. |
| `pipeline.py` | The analysis (steps 1 to 5). The class `Project` has one method for each step. |
| `figures.py` | Draws all figures (class `Painter`). |
| `params.py` | The list of settings, with defaults and explanations. The website uses this list too. |
| `Start_HCR_App.bat` | Starts the app, and installs what it needs the first time. |
| `static/` | The website: `index.html` (content), `style.css` (design), `app.js` (buttons and viewer). |
| `tests/` | The automatic tests (see [Tests](#tests)). |
| `results/` | Your saved results, one folder for each time you save. Created when you first save. |
| `uploads/` | Copies of files that you dropped on the page. Created when needed. You can delete them. |

```
image files -> reader.py -> pipeline.py -> figures.py -> server.py -> website
                                 ^                                       |
                                 +--- new settings (Reload all results) --+
```

**Python ideas used in the code**

- **Classes:** `Project` keeps the data of one analysis together, so each step can use the results of the step before.
- **Dictionaries and lists:** every image, panel and setting is a dictionary.
- **NumPy arrays:** an image is a table of numbers. A maximum projection is one line: `stack.max(0)`.
- **pandas tables:** one row for each cell or dot. `groupby` counts the dots in each cell.
- **Remembering results (caching):** `Project.step` runs a step again only if its settings changed. This makes reloading fast.
- **Threads:** the analysis runs in the background, so the website can show the progress.
- **Errors:** `UserError` is for problems the user can fix. Its text is shown on the website.
- **Tests:** `unittest` checks the app automatically on fake images whose answer is known.

**Libraries:** `nd2` and `tifffile` (read images), `numpy`, `scipy` and `scikit-image` (image analysis), `pandas` and `openpyxl` (tables and Excel), `matplotlib` and `pillow` (figures), `tornado` (web server).

### What was fixed on 23 December

A check of the code found these mistakes. Each one is now fixed, and a test makes sure it stays fixed.

| Problem | What happens now |
|---|---|
| A figure that was still being drawn when **Reload all results** finished could be shown with the new results, although it belonged to the old ones. | Such a figure is thrown away, and the new one is drawn. |
| Asking the zoom viewer for an area or a colour that does not exist stopped the request with an error. | The server answers "This layer does not exist any more". |
| Moving the mouse outside the picture could send an impossible position to the server and cause an error. | The server answers "no cell here". |
| Pressing **Save all results** while the app was still working saved nothing, and showed the wrong message "The app does not answer. Is the black window still open?". | A message asks you to wait, then save again. |
| A refused upload (a file that is not an image) caused an error inside the server. | The file is refused cleanly. |
| A dot threshold of "infinity" or "nan" was accepted. | Only real, positive numbers are accepted. Anything else keeps the automatic threshold. |
| The overexposure warning in the threshold alert assumed a 16-bit camera (highest value 65535). A 12-bit camera stops at 4095, so its overexposed pixels were never noticed. | The app uses the highest value of the camera that took the image. |

### Tests

The tests check the app on small **fake images** that are made when the tests start, so no real image files are needed. Each fake slide has 16 nuclei. 10 cells have dots of gene ACTB, 8 have dots of GAPDH, and 4 have both. A fake negative control has the same nuclei, but no dots. Because the right answer is known, the tests can check that the app finds it.

| File | What it checks |
|---|---|
| `tests/synthetic.py` | Makes the fake images, and runs the analysis once for all tests. |
| `tests/test_params.py` | The settings: every setting has a default and an explanation, and wrong values from the website are corrected. |
| `tests/test_reader.py` | Reading `.tif` files, the microscope settings, gene names from file names (also for `.tif` files without dye information), and broken files. |
| `tests/test_pipeline.py` | The analysis finds every nucleus, the right positive cells and the cells with both genes; the negative control has no positive cells; **Reload** runs only the steps that changed; mistakes in the file list are explained. |
| `tests/test_figures.py` | Every figure and every layer of the zoom viewer can be drawn. |
| `tests/test_server.py` | The website's requests: pictures, tables, the cell under the mouse, saving, uploads, and the mistakes in the table above. |

**To run the tests**, open a terminal in the `HCR_FISH_app` folder and run:

```
python -m unittest discover -s tests -t tests
```

Use the Python that has the app's libraries (for example `%LOCALAPPDATA%\HCR_FISH_app_env\venv\Scripts\python.exe` after the first start). The 84 tests take about 30 seconds. They write only to `tests/_work`, and delete it at the end.

### What to be careful about

- **Cell borders are an estimate.** They are drawn around the nuclei, because the real edges are not visible. A dot near a border can be given to the neighbour. A large cell can be split or missed.
- **A weak probe cannot prove that a gene is absent.** If the app says "weak" or "not above background", cells without dots may simply have been missed.
- **Colour in the picture is not proof.** Some channels glow without any probe. Trust the counted dots, not the colour.
- **Bigger cells collect more dots** of every gene, so small differences between cells can come from size only.
- **Very dense signal is undercounted.** When dots touch each other, the LoG filter cannot separate them.

### If something goes wrong

| Problem | What to do |
|---|---|
| "The setup did not finish" | Check the internet connection and double-click the file again. Some work computers block downloads; then ask IT support. |
| Windows warns about the file | Windows can show a warning for files on a network drive. Choose *Run* if you trust the source of the file. |
| The page says the app does not answer | The black window was closed. Start the app again. |
| No nuclei channel | Choose *Nuclei (DAPI)* for one channel of every file. |
| Images are not merged | They may not overlap. If they do, lower *Minimum match to merge*. |
| Too many or too few circles in step 4 | Change the *Dot threshold* of that gene and reload. |
| A red alert in step 4 | Look at the dots in the picture first. If real dots have no circle, press the button in the alert, or switch on *Ignore the edges of bright blobs*. |
| The disk is getting full | The app keeps a fast copy of recent images (about 12 GB) in `%LOCALAPPDATA%\HCR_FISH_app_cache`. You can delete that folder when the app is closed. |
