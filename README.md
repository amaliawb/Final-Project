# HCR FISH app

A small website that runs on your own computer. It takes microscope images of HCR FISH on urine cells and shows which cells express which genes.

I built this app with Claude Code (an AI coding assistant): I described what the app had to do and each change I wanted, and Claude wrote the code. The app is in the folder [`HCR_FISH_app`](HCR_FISH_app).

- [Part 1: The app](#part-1-the-app)
- [Part 2: Changes and bug fixes](#part-2-changes-and-bug-fixes)

---

## Part 1: The app

### Why I made it

In HCR FISH, every RNA molecule of a gene is seen as a small glowing dot under the microscope. The raw files are hard to read: each slide is several images, each image has many depth slices, and the dots lie on top of blurry glow. The app turns these files into clear pictures and numbers.

### What it does

1. **Stitches** the images of a slide into one picture, if they overlap.
2. Finds the **best range of Z-slices**, and flattens the image in that range (a Z-projection).
3. Finds the **nuclei** and draws a cell around each one.
4. Applies a **LoG filter**, so that real dots can be seen and counted.
5. Shows the **full Z-stack** with a slider, with blinking circles around the counted dots, and a **plot of the dot threshold** on which you can try your own threshold.
6. Counts the dots of each gene in each cell, shows whether the genes are in the **same cell or in separate cells**, and measures how two genes go up and down together (**Spearman correlation**).
7. Makes **figures** that explain the results, and a **final HCR image for each panel**.

Every setting is explained next to the picture it changes, and the settings that are thresholds are marked. The app first runs with default settings; after a change, one button reloads all results. Each step has a short explanation for beginners. Figures, tables (Excel) and settings can be saved.

The microscope images are not in this repository, because each one is larger than GitHub allows (100 MB). Choose your own images in step 1.

### What is in this project folder

Everything the app needs to run is in the folder `HCR_FISH_app`: the code, the website, the start files, the list of libraries and the tests. This keeps the app apart from the project's other files and from the large image files, and the folder can be copied to another computer on its own.

| File or folder | What it is |
|---|---|
| `HCR_FISH_app/` | The app (see [How the code is organised](#how-the-code-is-organised)). |
| `README.md` | This description. |
| `.gitignore` | The files that are never uploaded to GitHub: images (`.nd2`, `.tif`, `.tiff`), saved results, dropped files and test leftovers. |
| `.gitattributes` | Keeps Windows line endings in the `.bat` start file and Linux line endings in the `.command` start file, so that both work after a download from GitHub. |
| `*.nd2` | My microscope images, if they are kept next to the app. They stay on my computer only (see `.gitignore`). |

### How to start it

| Computer | What to do |
|---|---|
| **Windows** | Double-click **`HCR_FISH_app/Start_HCR_App_Windows.bat`**. |
| **Mac** | Double-click **`HCR_FISH_app/Start_HCR_App_Mac_Linux.command`**. If the Mac says it cannot open a file from an unknown developer, right-click the file, choose *Open*, then *Open* again. This is needed only once. |
| **Linux** | Open a terminal in the `HCR_FISH_app` folder and run `sh Start_HCR_App_Mac_Linux.command`. |

A window with text opens, and then the website opens in your browser. Keep that window open while you work. Close it to stop the app.

**On a new computer** the same file does the setup by itself. The first start needs the internet and takes about 5 minutes. It downloads Python 3.12 and the libraries into one folder, for this user only. No administrator rights are needed. Later starts skip the setup. To remove everything, delete the folder:

| Computer | Setup folder (about 450 MB) | Fast copies of recent images (up to 12 GB) |
|---|---|---|
| Windows | `%LOCALAPPDATA%\HCR_FISH_app_env` | `%LOCALAPPDATA%\HCR_FISH_app_cache` |
| Mac | `~/Library/Application Support/HCR_FISH_app_env` | `~/Library/Caches/HCR_FISH_app_cache` |
| Linux | `~/.local/share/HCR_FISH_app_env` | `~/.cache/HCR_FISH_app_cache` |

**With your own Python** (3.12), open a terminal in the `HCR_FISH_app` folder and run:

```
pip install -r requirements.txt
python server.py
```

The **Browse** buttons use `tkinter`, which comes with Python. On Linux it is sometimes a separate package (for example `sudo apt install python3-tk`). The start files install a Python that already has it.

The app uses port 8765 (the address `http://127.0.0.1:8765`). If another program already uses it, the app takes the next free port and prints the address. To choose a port yourself, set the environment variable `HCR_PORT`. The app is only reachable from your own computer.

### How to use it

1. **Choose the folder** with your images (`.nd2`, `.tif` or `.tiff`): press **Browse** to choose it in your computer's own folder window, and the app looks for images in it right away. You can also type the folder and press **Look for images**, or drop files on the page.
2. **Check the setup.** The app reads the gene names from file names such as `slide1_s100a9-647_CSF3R-a594.nd2`. An `.nd2` file says which dye is in each channel. A `.tif` file often does not, so the app then guesses the usual order (DAPI first, then 488, 546, 594, 647) and asks you to check it. Tick **Negative control** for a slide without probes.
3. **Read the microscope settings.** They appear below the files (see the next section).
4. Press **Run the analysis**. The first run on 4 GB of images takes about 3 to 4 minutes. To cancel it, press **Stop the analysis** under the progress bar. The app usually stops within a few seconds (it finishes the image or slice it is working on); your files are not changed, and the next run starts again from the step that was stopped.
5. **Scroll through the steps.** Read the notes marked "Check". In step 5, move through the Z-slices and look at the circles; click on the threshold plot to see which dots would be counted at another threshold.
6. **Change a setting** next to a picture in any step. A yellow bar at the bottom lists what you changed. Press **Reload all results** once: every picture, table and result is updated. (Steps that do not depend on the change keep their result, which saves time.)
7. Press **Save all results**. The figures, an Excel file and the settings are saved in `HCR_FISH_app/results`, or in any folder you choose with **Browse** next to the button (it opens your computer's own folder window). Each time, the app makes a new folder with the date and time, so nothing is overwritten.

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
| 5. Check the dots in Z | Shows every slice of the original stack, with blinking circles around the counted dots, and a plot of the dots per cell at every threshold. | You can see if the counted dots are real, and test another threshold before using it. |
| 6. Results | Counts the dots of each gene in each cell, compares the genes, and gives the Spearman correlation of two genes. | Shows if genes are in the same cell or in separate cells. |
| 7. Final HCR image | Draws the real image next to a map of the cells. You can also zoom and move around in the image. | One picture that shows the result. |

**What is the LoG filter?** LoG means *Laplacian of Gaussian*. It first blurs the image a little (Gaussian), which removes noise. Then it asks for every pixel: is it brighter than the ring around it (Laplacian)? A dot gets a high score. A smooth glow gets a score of about 0, even if it is very bright.

**How is the dot threshold chosen?** The negative control has no probes, so it should have no dots. The app raises the threshold until the control has at most 0.2 dots per cell, and uses the same threshold on the real slides. Without a negative control the app can only guess from the noise, and it says so.

**How does the app know that a threshold is wrong?** After every run it tests lower thresholds for each gene, with 3, 5 or 10 dots needed. A lower threshold always gives more dots, so the app compares each area with the negative control. It shows a red alert only if:

- at least a third of the dots above the control level are lost now, and
- many more cells become positive (at least twice as many, and at least 10 cells), and
- at most 2% of the control cells become positive.

The alert has a button that tries the suggested values. It is a suggestion, so always look at the circles. The app also warns you about the opposite: a threshold so low that more than 5% of the control cells are positive. Every tested threshold is in a table in step 4 and in the Excel file. If part of the image is overexposed (the camera's highest value), the alert says so.

**Step 5: checking the dots in Z.** Choose an area and a gene. The slider (or the mouse wheel over the picture) moves through every slice of the original stack; the text under it says which slices the flat image of step 2 uses. Circles mark the dots that are counted: coloured inside a cell, dashed grey outside every cell. They blink, so the dot under each circle can be seen. A dot is found in the flat image, so it is circled in every slice; tick *only dots that are sharpest in this slice* to see each dot near its own depth. Very large areas are shown smaller (each pixel shows the brightest of a small square, so dots stay visible); use *Zoom* to look closer.

**The threshold plot (step 5).** For every threshold it shows the dots per cell: your slide (counted dots) and the negative control (every spot). The automatic threshold is circled. Click or drag on the plot, or type a number under it, and the circles and the numbers (dots, positive cells) change at once. At the threshold that was used in the last run they are exactly the counted dots. Press **Reload all results** to use a new threshold everywhere; *Use the automatic threshold* goes back. A box under the plot explains how the threshold of this gene was chosen, with its own numbers.

**How is the dot threshold chosen, step by step?**

1. **Candidate spots.** The LoG filter runs on the flat image of each image (before stitching). Every pixel that is the strongest in its 5 x 5 neighbourhood and stronger than 3 x the noise is a candidate. The noise is a robust standard deviation of the LoG image inside the cells (1.4826 x the median absolute deviation), so a few bright dots do not change it.
2. **Automatic threshold.** With a negative control of the same dye: the control spots inside cells are sorted from strong to weak. With 0.2 false dots allowed per cell and, for example, 16 control cells, 3 spots may pass, so the threshold is the strength of spot number 4. Without a negative control: 12 x the noise (a guess). Your own number replaces it for that gene.
3. **Counting.** Candidates stronger than the threshold are dots. Dots at the same place in two gene colours are removed as glowing debris. A cell is positive with at least 3 dots (or your number).

**Spearman correlation (step 6).** Choose a panel, two of its genes, and which cells to use: cells positive for both genes, cells positive for at least one, or all cells. Each point of the plot is a cell (its dots of gene A and of gene B); bigger points are several cells with the same numbers, so no point is moved at random. Spearman's ρ compares the ranks of the two counts: +1 means more A always comes with more B, −1 the opposite, 0 no link. The p-value and the number of cells are shown; with fewer than 3 cells, or if one gene has the same count in every chosen cell, no ρ is given and the app says why. Using only cells positive for both genes leaves out the cells without one of them, so ρ then describes the amount of each gene, not whether both are present. Next to the plot, a picture of the area shows both genes with every chosen cell outlined: white for both genes, the colour of a gene for only that gene. Click it to see it bigger.

**What are blob edges?** Glowing debris has rough edges that look like dots to the LoG filter. If the control has a lot of debris, the automatic threshold becomes too high. The option compares each dot with the brightness step of the big objects next to it. If the big object is stronger, the dot is skipped.

**How many Z-slices does a dot span?** Step 6 shows this for every gene, next to the number of dots. It is only information and does not change which dots count. In theory a dot is about 3 slices tall with a step of 0.3 µm. In the first test slides, the dots of S100A9 (a strong signal) were usually 6 to 8 slices tall, and almost none fitted in 3. The glowing specks in the negative control were just as tall. So the height alone cannot tell real dots from false ones on those slides.

**Which cells express more than one gene?** Step 6 has two pictures for each area. The first shows the whole area, with a coloured outline around every cell that expresses more than one gene. The second shows close-ups of up to 8 of these cells: all genes together, each gene alone in its own colour, and the dots that were counted. The app picks the clearest cells of every combination, so they are examples and not typical cells. Check that the dots are really inside the white outline, because the outline is only an estimate of the cell edge.

**What is the Z gap between two genes?** The app flattens the stack, so two cells on top of each other look like one cell. Step 6 therefore shows how far apart in depth the two genes are. For each cell with both genes, it takes the middle slice (the median) of the dots of each gene. The gap is the distance between these two slices, also given in µm. The table shows the usual gap, and the number of cells where the two genes are at "clearly different depths": a gap of at least 3 slices that is unlikely to be luck (Mann-Whitney rank test, p below 0.01). With only a few dots the test cannot tell, so "not clear" does not mean "same depth". Dots in the first or last slice may really lie outside the stack, and then the true gap is larger. A list below it has every cell, with the largest gap first, and is also in the Excel file (sheet `Z gap per cell`). A large gap is a reason to look at the original images, not proof of two cells: one round cell can be thicker than the whole stack. A small gap is not proof of one cell either. The gap changes no result. If a cell lies on the seam of two stitched images, only the dots from one image are used, because the two images can be at different heights.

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

#### Step 5: Check the dots in Z

| Setting | Default | Threshold? | What it does | What changing it does |
|---|---|---|---|---|
| Dot threshold for each gene | automatic | yes | The same setting as in step 4. Here it can also be set by clicking on the threshold plot. | **Higher:** fewer dots, only strong ones. **Lower:** more dots, more background. The circles show the change at once. |
| Circles, blinking, only dots sharpest in this slice, nuclei, zoom, brightness | circles and blinking on |  | Only change what the picture shows. They never change the results. | - |

#### Step 6: Results

| Setting | Default | Threshold? | What it does | What changing it does |
|---|---|---|---|---|
| Dots needed to call a cell positive | 3 dots | yes | A cell 'expresses' a gene if it has at least this many dots of it. You can also set it for each gene separately. | **Higher:** Stricter: fewer positive cells, and fewer false ones. **Lower:** Looser: more positive cells, but one or two stray dots can make a cell positive. |
| Include clumps in the results | off |  | Choose whether clumps (see step 3) count as cells. | On: clumps are counted. Co-expression will look higher than it really is. Off: only single cells are counted (recommended). |
| Dots needed, for each gene | same as above | yes | Sets the number of dots for one gene only. | Same as above. |

#### Step 7: Final HCR image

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
| `pipeline.py` | The analysis (steps 1 to 4, and the counting of step 6). The class `Project` has one method for each step. |
| `figures.py` | Draws all figures (class `Painter`), the Z-slices and the data of the threshold plot (step 5), and the Spearman correlation (step 6). |
| `params.py` | The list of settings, with defaults and explanations. The website uses this list too. |
| `Start_HCR_App_Windows.bat` | Starts the app on Windows, and installs what it needs the first time. |
| `Start_HCR_App_Mac_Linux.command` | The same for a Mac or Linux computer. |
| `requirements.txt` | The libraries the app needs, each with a fixed version, so that every computer gets the same ones. |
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

### Tests

The tests check the app on small **fake images** that are made when the tests start, so no real image files are needed. Each fake slide has 16 nuclei. 10 cells have dots of gene ACTB, 8 have dots of GAPDH, and 4 have both. A fake negative control has the same nuclei, but no dots. Because the right answer is known, the tests can check that the app finds it.

| File | What it checks |
|---|---|
| `tests/synthetic.py` | Makes the fake images, and runs the analysis once for all tests. |
| `tests/test_params.py` | The settings: every setting has a default and an explanation, and wrong values from the website are corrected. |
| `tests/test_reader.py` | Reading `.tif` files, the microscope settings, gene names from file names (also for `.tif` files without dye information), and broken files. |
| `tests/test_pipeline.py` | The analysis finds every nucleus, the right positive cells and the cells with both genes; the negative control has no positive cells; **Reload** runs only the steps that changed; mistakes in the file list are explained. |
| `tests/test_figures.py` | Every figure and every layer of the zoom viewer can be drawn. |
| `tests/test_server.py` | The website's requests: pictures, tables, the cell under the mouse, saving, uploads, and the mistakes fixed in Part 2. |
| `tests/test_zcheck_and_correlation.py` | Step 5: at the threshold of the last run, the circles are exactly the counted dots and the positive cells match the results; a higher threshold circles fewer dots; at the automatic threshold the control lets through no more than the allowed spots; the slice pictures. Step 6: ρ and p are Spearman's on the dots per cell, the number of cells for each choice, too few cells, wrong choices, and the picture. |
| `tests/test_stop_and_pick.py` | The **Stop** button: stopping while the images are read leaves no unfinished copy, and a run that was stopped and started again gives the same results as a run that was never stopped. The **Browse** buttons: the chosen folder (also as the place to save the results), Cancel, and a computer without a folder window. |
| `tests/test_portable.py` | Running on other computers: both start files check every library the code uses, the libraries have fixed versions, the start files have the right line endings for their system, the cache folder of Windows, Mac and Linux, the example folder in messages, and the choice of a free port. |

**To run the tests**, open a terminal in the `HCR_FISH_app` folder and run:

```
python -m unittest discover -s tests -t tests
```

Use the Python that has the app's libraries (after the first start: `%LOCALAPPDATA%\HCR_FISH_app_env\venv\Scripts\python.exe` on Windows, or `venv/bin/python` in the setup folder on a Mac or Linux). The 131 tests take about 35 seconds. They write only to `tests/_work`, and delete it at the end.

### What to be careful about

- **Cell borders are an estimate.** They are drawn around the nuclei, because the real edges are not visible. A dot near a border can be given to the neighbour. A large cell can be split or missed.
- **A weak probe cannot prove that a gene is absent.** If the app says "weak" or "not above background", cells without dots may simply have been missed.
- **Colour in the picture is not proof.** Some channels glow without any probe. Trust the counted dots, not the colour.
- **Bigger cells collect more dots** of every gene, so small differences between cells can come from size only.
- **Very dense signal is undercounted.** When dots touch each other, the LoG filter cannot separate them.

### If something goes wrong

| Problem | What to do |
|---|---|
| "The setup did not finish" | Check the internet connection and start the file again. Some work computers block downloads; then ask IT support. |
| Windows warns about the file | Windows can show a warning for files on a network drive. Choose *Run* if you trust the source of the file. |
| A Mac does not open the `.command` file | Right-click it and choose *Open*. If it says it has no permission, open a terminal in the `HCR_FISH_app` folder and run `sh Start_HCR_App_Mac_Linux.command`. |
| The page says the app does not answer | The app's window was closed. Start the app again. |
| Nothing happens after pressing **Browse** | The folder window may be behind the browser. Look for it in the taskbar (Windows) or the Dock (Mac). |
| "The folder window of this computer could not be opened" | Type the folder into the box and press **Look for images**. On Linux, install `python3-tk` (see [How to start it](#how-to-start-it)). |
| "Port ... is used by another program" | Nothing to do: the app takes the next free port and prints its address. |
| No nuclei channel | Choose *Nuclei (DAPI)* for one channel of every file. |
| Images are not merged | They may not overlap. If they do, lower *Minimum match to merge*. |
| Too many or too few circles in step 4 | Change the *Dot threshold* of that gene and reload. |
| A red alert in step 4 | Look at the dots in the picture first. If real dots have no circle, press the button in the alert, or switch on *Ignore the edges of bright blobs*. |
| The disk is getting full | Delete the folder of fast image copies (see [How to start it](#how-to-start-it)) when the app is closed. The app makes it again when needed. |

---

## Part 2: Changes and bug fixes

These are the changes I made to the app after the first version, in order.

### 15 December 2026

1. An option for a **scale bar** on the pictures after the Z-projection and after the LoG filter.
2. An **optional** tool for spots with **two fluorophores** (for example green on top of red, which looks yellow). It finds these spots and moves one colour a little, so that both dots can be seen. It is off unless it is switched on.
3. A way to **choose which channels** to look at, and leave out the others.
4. A start file that does the **setup by itself**, so that the app can run on other computers.
5. A **microscope settings** section at the start, such as the number of Z-slices and the length of the Z-stack in µm.
6. Better defaults for **different cell types**. Urine has small immune cells and large epithelial cells, so the smallest nucleus, the cell size around the nucleus and the number of dots that make a cell positive were set from published research.
7. **Sharper figures**, because the first ones were a little blurry.
8. A way to **change the background threshold**, because many KRT13 dots in slide 2 were treated as background.
9. An option to **ignore the edges of bright blobs**, and an **alert** if the app treats most dots as background. The app tests several thresholds itself.
10. One button that **reloads all results** after a setting is changed, not only the step it belongs to.
11. **The 546 (TMR) channel of slide 1 and slide 2 is no longer compared.** UPK1B in slide 1 has the same dye as KRT13 in slide 2, so slide 1 is not a control for KRT13.
12. A report of the number of **Z-slices** each dot spans, and of the dots' Z-range, after the analysis. At first this was a rule to tell real dots from false ones; it is now only information, because on the test slides real dots and specks in the control were equally tall.

### 16 December 2026

13. Pictures of the **areas where cells express more than one gene**, and **close-ups** of these cells with each gene in its own colour.
14. An option to **choose the folder** for the saved results, by browsing the folders of the computer.
15. **No test results in the results folder.** It holds only what was saved by the user.
16. The **Z-slice gap** between the dots of two genes in the same cell, next to the number of cells that have both. Two cells can lie on top of each other, and their dots would then look as if they were in one cell.

### 23 December 2026

17. **Automatic tests** for the app, on fake images whose answer is known (see [Tests](#tests)).
18. The **gene names from the file name are used for `.tif` files** too (an idea from Michal Azimov, who tested the app). A `.tif` file often does not say which dye is in which channel. If the file name has one name less than the file has channels, the first channel becomes DAPI and the names follow from short to long wavelength. A note asks the user to check it.

**Bugs fixed.** Each one now has a test that makes sure it stays fixed.

| Problem | What happens now |
|---|---|
| A figure that was still being drawn when **Reload all results** finished could be shown with the new results, although it belonged to the old ones. | Such a figure is thrown away, and the new one is drawn. |
| Asking the zoom viewer for an area or a colour that does not exist stopped the request with an error. | The server answers "This layer does not exist any more". |
| Moving the mouse outside the picture could send an impossible position to the server and cause an error. | The server answers "no cell here". |
| Pressing **Save all results** while the app was still working saved nothing, and showed the wrong message "The app does not answer". | A message asks you to wait, then save again. |
| A refused upload (a file that is not an image) caused an error inside the server. | The file is refused cleanly. |
| A dot threshold of "infinity" or "nan" was accepted. | Only real, positive numbers are accepted. Anything else keeps the automatic threshold. |
| The overexposure warning in the threshold alert assumed a 16-bit camera (highest value 65535). A 12-bit camera stops at 4095, so its overexposed pixels were never noticed. | The app uses the highest value of the camera that took the image. |

### 29 December 2026

19. The app now **runs on Mac and Linux** too, not only on Windows. The new start file `Start_HCR_App_Mac_Linux.command` does the same setup as the Windows one, for Intel and Apple Silicon Macs and for Linux. All libraries in `requirements.txt` have ready-made versions for these computers with Python 3.12.
20. The **start files say in their name which computer they are for**: `Start_HCR_App_Windows.bat` and `Start_HCR_App_Mac_Linux.command`.
21. If **another program uses the app's port**, the app now takes the next free port. Before, it said "The app is already running" and opened the other program in the browser. It still recognises when the app itself is already running, and then opens it.
22. **Cache folder for each system:** the fast copies of the images are kept where each system expects such files (see [How to start it](#how-to-start-it)).
23. The **Windows start file checks the libraries** before it uses a Python environment that was already on the computer, and installs its own if any library is missing.
24. **More tests** for running on other computers (`tests/test_portable.py`).
25. A **Stop the analysis** button under the progress bar, to cancel an analysis while it runs (also while the images are read). Steps that were finished are kept, so the next run is faster.
26. Both **Browse** buttons (for the images, and for the folder where the results are saved) now open the computer's own folder window (Windows Explorer, the Mac Finder, or the Linux folder window) instead of a list of folders inside the app. After a folder of images is chosen, the app looks for images in it right away. The list of folders inside the app was removed, and with it two problems it had on Mac and Linux computers (folder names joined with `\`, and drives without a disk in the list).
27. **Tests** for the Stop button and the folder window (`tests/test_stop_and_pick.py`).
28. A new **step 5, "Check the dots in every Z-slice"**, before the results: the full Z-stack of each area and gene with a slider, blinking circles around the counted dots (optionally only near their own slice), nuclei, zoom and brightness. Results are now step 6 and the final image step 7.
29. A **threshold plot** in step 5: dots per cell at every threshold for the slide and the negative control, with the automatic threshold circled. A click on the plot, or a typed number, sets your own threshold, and the circles and numbers immediately show the dots that are counted at that threshold. A box explains how the threshold of the gene was chosen, with its own numbers.
30. A **Spearman correlation** of two genes in step 6, with dropdowns for the panel, the two genes and the cells to use, a plot of the dots per cell, and a picture of the chosen cells outlined by what they express.
31. **Tests** for step 5 and the correlation (`tests/test_zcheck_and_correlation.py`), 131 tests in all.

**Bugs fixed.**

| Problem | What happens now |
|---|---|
| The Windows start file could get Linux line endings when the project was downloaded from GitHub as a ZIP, or copied with git on another system. Windows then runs `.bat` files wrongly. | A `.gitattributes` file keeps Windows line endings for the `.bat` file and Linux line endings for the `.command` file. |
| Messages gave a Windows folder (`C:\Users\me\Documents`) as an example, and spoke of "the black window" and the `.bat` file. | The messages fit the computer the app runs on. |
| If a step ended halfway because of an error, its half-changed results were kept. Running again with the old settings then skipped that step and used them. | A step that did not finish always runs again. |
| If reading an image ended halfway because of an error, an unfinished copy stayed in the cache folder. | The unfinished copy is deleted. |
