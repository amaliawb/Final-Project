// The website of the HCR FISH app. It shows what the Python server calculates.
"use strict";
const $ = (q, el = document) => el.querySelector(q);
const esc = t => String(t ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
let SETUP, FILES = [], STATE = null, VALUES = {}, USED = {}, OUT = "";      // OUT = the folder for "Save all results"

const INTRO = {
  stitch: ["Stitch the images", "A microscope takes several small images of one slide. If they overlap, the app joins them into one big picture.",
    "It uses the stage position saved in the file, then slides the images until the nuclei in the overlap fit. Images that do not overlap stay separate."],
  z: ["Find the best Z-range and flatten it", "Each image is a stack of slices at different depths. The app finds the slices where the dots are sharp, and flattens them into one image.",
    "Cells lie at different depths, so no single slice shows all dots. All images get the same number of slices, so that the comparison with the negative control is fair."],
  cells: ["Find the cells", "To know which dots belong to which cell, the app first finds the nuclei (DAPI) and draws a cell area around each one.",
    "This is an estimate, because the real cell edge is not visible. Where two cells meet, the border is halfway between them. If there is a surface stain such as WGA, empty areas are left out."],
  dots: ["Find the real dots with the LoG filter", "Each dot is an RNA molecule, or a few very close together. The LoG filter keeps small round spots and removes blurry glow. Spots above a threshold are counted.",
    "LoG means Laplacian of Gaussian. It asks for every pixel: is this spot brighter than the ring around it? The threshold comes from your negative control: without a probe there should be almost no dots."],
  zcheck: ["Check the dots in every Z-slice", "Scroll through the slices of the original stack and see which dots are counted: the circles blink on and off, so you can see the dot under each one. Below, a plot shows how the number of dots depends on the threshold, and lets you try another threshold.",
    "The circles are the dots that are counted at the threshold under the plot. Coloured circles are inside a cell; dashed grey circles are outside every cell and are not counted for any cell. A dot is found in the flat image of step 2, so it is circled in every slice; tick 'only dots that are sharpest in this slice' to see each dot only near its own depth. The automatic threshold is where the negative control has the allowed number of spots per cell (the dashed line)."],
  results: ["Understand the results", "The app counts the dots in every cell and decides which genes each cell expresses.",
    "'Expected by chance' is how many cells would have both genes if the genes had nothing to do with each other. Bigger cells collect more dots of every gene, so be careful with small differences."],
  final: ["Final HCR image", "The finished picture for each panel: the real HCR image, and a map that shows which cells express one gene and which express several.", ""],
};

async function api(url, body, method) {
  const r = await fetch(url, body === undefined ? {} : { method: method || "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" } });
  const d = await r.json().catch(() => ({ error: "The app does not answer. Is the app's window (where it was started) still open?" }));
  if (!r.ok || d.error) throw new Error(d.error || "Something went wrong.");
  return d;
}
function toast(text, ms = 9000) {
  const t = $("#toast"); t.textContent = text; t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => t.hidden = true, ms);
}
const oops = e => toast(e instanceof TypeError ? "The app does not answer. Is the app's window (where it was started) still open?" : e.message);
const note = ([kind, text, fix]) => `<div class="note ${kind}"><b>${{ good: "Good:", warn: "Check:", bad: "Problem:", info: "Found:", alert: "Alert:" }[kind]}</b>${esc(text)}${
  fix ? `<br><button data-fix="${esc(JSON.stringify(fix))}">Try threshold ${fix.threshold} with ${fix.need} dots needed</button>` : ""}</div>`;
function table(rows) {
  if (!rows.length) return "";
  const keys = Object.keys(rows[0]);
  return `<div class="table-wrap"><table><tr>${keys.map(k => `<th>${esc(k)}</th>`).join("")}</tr>${rows.map(r =>
    `<tr>${keys.map(k => `<td class="${typeof r[k] === "number" ? "num" : ""}">${r[k] == null ? "-" : esc(r[k])}</td>`).join("")}</tr>`).join("")}</table></div>`;
}

// ------------------------------------------------------------------ choose images
async function pickFolder(button, start, title, chosen) {   // the computer's own folder window
  const b = $(button); b.disabled = true;
  toast("Choose the folder in the window that opened. It may be behind the browser.", 6000);
  try {
    const d = await api("/api/pick", { folder: start, title });
    if (d.folder) chosen(d.folder);             // Cancel keeps the folder as it was
  } catch (e) { oops(e); }
  b.disabled = false;
}
const pickImages = () => pickFolder("#browseBtn", $("#folder").value, "Choose the folder with your images", f => { $("#folder").value = f; scan(); });
function setOut(folder) {                       // remembered in this browser for the next time
  OUT = folder.trim();
  try { localStorage.setItem("hcr_out", OUT); } catch (e) { /* the app also works without it */ }
}
async function scan(adding) {                   // adding = true: keep the files that are already in the list
  const b = $("#scanBtn"); b.disabled = true; $("#scanMsg").textContent = "Looking for images...";
  try {
    const d = await api("/api/scan", { folder: adding || $("#folder").value });
    const known = new Set(adding ? FILES.map(f => f.file + f.size_mb) : []);
    FILES = [...(adding ? FILES : []), ...d.files.filter(f => !known.has(f.file + f.size_mb))];
    $("#scanMsg").innerHTML = d.problems.map(p => note(["bad", "This file was skipped. " + p])).join("") +
      (FILES.length ? `<p><b>${FILES.length} file(s) found.</b> Check each file:</p>
        <ul class="hint"><li><b>Panel:</b> one slide or probe set. Files with the same panel name are treated as images of the same slide, and stitched if they overlap.</li>
        <li><b>Negative control:</b> a slide without probes. The app uses it to choose the dot thresholds.</li>
        <li><b>Channels:</b> set one to Nuclei (DAPI). Set each probe to Gene and type its name.</li></ul>`
        : "<p>No .nd2 or .tif files are in this folder. Choose another one.</p>");
    drawFiles();
  } catch (e) { $("#scanMsg").textContent = ""; oops(e); }
  b.disabled = false;
}
function drawFiles() {
  drawMeta();
  $("#files").innerHTML = FILES.map((f, i) => `<div class="file ${f.use ? "" : "unused"}" data-i="${i}">
    <div class="file-top">
      <label><input type="checkbox" data-k="use" ${f.use ? "checked" : ""}> <b>${esc(f.file)}</b><br>
        <span class="hint">${f.positions} image(s), ${f.z} Z-slices, ${f.channels.length} channels, ${f.size_mb} MB</span></label>
      <label>Panel name<input type="text" data-k="panel" value="${esc(f.panel)}"></label>
      <label>Pixel size (µm)<input type="number" step="0.0001" min="0.01" data-k="px" value="${(+f.px).toFixed(4)}" style="width:110px;display:block"></label>
      <label><input type="checkbox" data-k="control" ${f.control ? "checked" : ""}> Negative control</label>
    </div>
    ${f.calibrated ? "" : note(["warn", "This file does not say how big a pixel is. Type the correct pixel size, or all sizes in µm will be wrong."])}
    ${f.guessed ? note(["warn", "This file does not say which dye is in which channel. The gene names come from the file name, in the usual order: the first channel is DAPI, then the dyes from short to long wavelength (488, 546, 594, 647). Please check that each channel has the right gene."]) : ""}
    <div class="channels">${f.channels.map((c, j) => `<div class="channel" data-c="${j}"><b>${esc(c.name)}</b>
      <div class="row"><select data-k="role" aria-label="What is in ${esc(c.name)}">${[["gene", "Gene"], ["nuclei", "Nuclei (DAPI)"], ["membrane", "Cell surface (WGA)"], ["ignore", "Do not use"]]
        .map(([v, t]) => `<option value="${v}" ${c.role === v ? "selected" : ""}>${t}</option>`).join("")}</select>
      <input type="color" data-k="color" value="${c.color}" aria-label="Colour"></div>
      <div class="row"><input type="text" data-k="label" value="${esc(c.label)}" aria-label="Gene name" ${c.role === "gene" ? "" : "hidden"}></div></div>`).join("")}</div></div>`).join("");
  $("#runRow").hidden = !FILES.length;
}
$("#files").addEventListener("change", e => {
  const el = e.target, k = el.dataset.k, f = FILES[el.closest(".file").dataset.i], ch = el.closest(".channel");
  const v = el.type === "checkbox" ? el.checked : el.type === "number" ? (+el.value || f.px) : el.value;
  (ch ? f.channels[ch.dataset.c] : f)[k] = v;
  if (k === "role" || k === "use") drawFiles(); else drawMeta();
});
async function upload(list) {
  const files = [...list].filter(f => /\.(nd2|tiff?)$/i.test(f.name));
  if (!files.length) return toast("Please choose .nd2, .tif or .tiff files.");
  const batch = upload.batch ??= new Date().toISOString().slice(0, 19).replace(/\D/g, "-");   // one folder until the page is refreshed
  busy(true);
  try {
    let folder;
    for (const [n, f] of files.entries()) folder = await new Promise((ok, no) => {
      const x = new XMLHttpRequest();
      x.open("PUT", `/api/upload?batch=${batch}&name=${encodeURIComponent(f.name)}`);
      x.upload.onprogress = e => progress((n + e.loaded / e.total) / files.length, `Copying ${f.name}`);
      x.onload = () => x.status === 200 ? ok(JSON.parse(x.response).folder) : no(new Error("The file could not be copied."));
      x.onerror = () => no(new Error("The file could not be copied."));
      x.send(f);
    });
    busy(false); await scan(folder);
  } catch (e) { busy(false); oops(e); }
}

// ------------------------------------------------------------------ microscope settings
function drawMeta() {
  const F = FILES.filter(f => f.use && f.meta);
  $("#meta").hidden = !F.length; drawNav();
  if (!F.length) return;
  const head = F.map(f => esc(f.panel) + (F.filter(g => g.panel === f.panel).length > 1 ? `<br><span class="hint">${esc(f.file)}</span>` : ""));
  const val = v => v == null ? '<span class="hint">not saved</span>' : esc(v);
  const channel = (f, name) => f.meta.channels.find(c => c.name === name) || {};
  const names = [...new Set(F.flatMap(f => f.meta.channels.map(c => c.name)))];
  const first = (n, k) => F.map(f => channel(f, n)[k]).find(v => v != null);
  const used = n => [...new Set(F.filter(f => !f.control).flatMap(f => f.channels.filter(c => c.name === n)).map(c => c.role === "gene" ? c.label : { nuclei: "nuclei", membrane: "cell surface", ignore: "not used" }[c.role]))].join(" / ");

  // Is everything the same on all slides? Otherwise the negative control is not a fair comparison.
  const differs = (get) => { const v = F.map(get).filter(x => x != null); return new Set(v).size > 1; };
  const bad = SETUP.meta.filter(([k]) => ["z", "zstep", "px", "objective", "mode", "camera", "binning", "bits", "zoom"].includes(k) && differs(f => f.meta.values[k])).map(m => m[1]);
  for (const n of names) {
    if (differs(f => channel(f, n).exposure)) bad.push("exposure of " + n);
    if (differs(f => channel(f, n).filter)) bad.push("filter of " + n);
  }
  const known = names.every(n => F.every(f => channel(f, n).exposure != null));
  const check = F.length < 2 ? "" : bad.length
    ? note(["warn", `These settings are not the same in all files: ${bad.join(", ")}. Brightness and dot counts may then not be comparable, and the threshold from the negative control may be wrong.`])
    : known ? note(["good", "All files were imaged with the same Z-stack, objective, camera, filters and exposure times, so they can be compared."])
    : note(["info", "The settings that are saved are the same in all files, but some, such as exposure time, are not saved. Check them in your notes."]);

  const rows = SETUP.meta.filter(([k]) => F.some(f => f.meta.values[k] != null));
  $("#metaBody").innerHTML = check + `<div class="table-wrap"><table><tr><th>Setting</th>${head.map(h => `<th>${h}</th>`).join("")}<th>What it means</th></tr>${rows.map(([k, name, what]) =>
    `<tr><td><b>${esc(name)}</b></td>${F.map(f => `<td>${val(f.meta.values[k])}</td>`).join("")}<td class="hint">${esc(what)}</td></tr>`).join("")}</table></div>
    <h3 style="margin-top:1.4rem">Colours (channels)</h3>
    <div class="table-wrap"><table><tr><th>Channel</th><th>Used for</th><th>Filter</th><th>Emission</th><th>Smallest visible detail</th>${head.map(h => `<th>Exposure: ${h}</th>`).join("")}</tr>${names.map(n =>
    `<tr><td><b>${esc(n)}</b></td><td>${esc(used(n) || "-")}</td>${["filter", "emission", "detail"].map(k => `<td>${val(first(n, k))}</td>`).join("")}${F.map(f => `<td>${val(channel(f, n).exposure)}</td>`).join("")}</tr>`).join("")}</table></div>
    <p class="hint"><b>Emission:</b> the colour of the light that was recorded. <b>Exposure:</b> how long the camera collected light; longer = brighter, but more bleaching and glow.
    <b>Smallest visible detail:</b> calculated from the emission and the NA (0.61 x emission / NA). One RNA dot cannot look smaller than this.</p>
    <p class="hint">The app does not show the lamp power and the camera gain, because it did not find them in a readable form. Write them down when you image.</p>`;
}

// ------------------------------------------------------------------ run
function busy(on, stoppable = false) {          // stoppable: an analysis (saving cannot be stopped)
  $("#busy").hidden = !on; if (on) progress(0, "Starting");
  const b = $("#stopBtn"); b.hidden = !(on && stoppable); b.disabled = false; b.textContent = "Stop the analysis";
}
async function stopRun() {
  const b = $("#stopBtn"); b.disabled = true; b.textContent = "Stopping...";
  try { await api("/api/stop", {}); } catch (e) { oops(e); }
}
function stopped() {                            // the old results were partly replaced, so none are shown
  STATE = null; $("#steps").hidden = true; drawNav(); pending(); busy(false);
  toast("The analysis was stopped. Your image files were not changed. Press Run the analysis to start again.", 15000);
}
function progress(x, text) { $("#busyBar").style.width = 100 * x + "%"; $("#busyText").textContent = text; }
async function status() {                        // wait until the server is finished
  for (;;) {
    const s = await (await fetch("/api/status")).json();
    if (!s.running) { if (s.error) throw new Error(s.error); return s; }
    progress(s.progress, s.text); await new Promise(r => setTimeout(r, 500));
  }
}
const here = () => [...document.querySelectorAll("#steps > section")].filter(s => s.getBoundingClientRect().top < innerHeight / 2).pop()?.id || "stitch";   // the step on the screen
function whatChanged(before) {                  // how did the number of positive cells change?
  const old = Object.fromEntries((before?.tables.results || []).map(r => [r.Panel + ", " + r.Gene, r["% positive"]]));
  const d = STATE.tables.results.map(r => [r.Panel + ", " + r.Gene, r["% positive"]]).filter(([k, v]) => k in old && old[k] !== v);
  return "All steps were updated. " + (d.length ? "Positive cells: " + d.map(([k, v]) => `${k}: ${old[k]}% → ${v}%`).join("; ") + "." : "The number of positive cells did not change.");
}
async function run(files, goTo) {
  const before = files ? null : STATE;
  busy(true, true);
  try {
    await api("/api/run", { files, params: VALUES });
    if ((await status()).stopped) return stopped();
    STATE = await api("/api/state"); USED = structuredClone(VALUES);
    drawSteps(); pending(); busy(false);
    if (goTo) $("#" + goTo).scrollIntoView();
    const alerts = STATE.notes.dots.filter(n => n[0] === "alert").length;
    const news = before ? whatChanged(before) + " " : "";
    if (news && !alerts) toast(news, 15000);
    if (alerts) toast(`${news}Alert: for ${alerts === 1 ? "one gene" : alerts + " genes"}, real dots are probably treated as background. See the red box in step 4.`, 20000);
  } catch (e) { busy(false); oops(e); }
}

// ------------------------------------------------------------------ settings
function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
function pending() {                            // the bar at the bottom: every change, in any step, that is not calculated yet
  const names = STATE ? SETUP.params.filter(p => !same(VALUES[p.id], USED[p.id])).map(p => p.name) : [];
  if (STATE) for (const [own, what] of [["thresholds", "threshold"], ["min_dots_gene", "dots needed"]])
    for (const g of STATE.genes) if (VALUES[own][g.key] !== USED[own]?.[g.key]) names.push(`${what} of ${g.panel} ${g.gene}`);
  $("#pending").hidden = !names.length;
  $("#pendingText").innerHTML = `<b>Not calculated yet:</b> ${esc(names.join(", "))}. The results on this page are still from the old settings.`;
}
function control(p) {
  const v = VALUES[p.id];
  const help = `<p>${esc(p.what)}</p>` + (p.up ? p.kind === "bool" ? `<p>${esc(p.up)}<br>${esc(p.down)}</p>` : `<p><b>Higher:</b> ${esc(p.up)}<br><b>Lower:</b> ${esc(p.down)}</p>` : "");
  const name = `${esc(p.name)} ${p.threshold ? '<span class="tag">threshold</span>' : ""}`;
  if (p.kind === "bool") return `<div class="setting"><label class="top"><span>${name}</span><input type="checkbox" data-p="${p.id}" ${v ? "checked" : ""}></label>${help}</div>`;
  if (p.kind === "choice") return `<div class="setting"><label class="top" for="p-${p.id}">${name}</label><select id="p-${p.id}" data-p="${p.id}">${p.options.map(([a, t]) =>
    `<option value="${a}" ${v === a ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>${help}</div>`;
  if (p.kind === "gene") {
    const by = {};
    STATE.genes.filter(g => !g.control).forEach(g => (by[g.channel] ??= new Set()).add(g.gene));
    return `<div class="setting"><label class="top" for="p-${p.id}">${name}</label><select id="p-${p.id}" data-p="${p.id}"><option value="auto">All except the first colour</option>${
      Object.entries(by).map(([c, n]) => `<option value="${c}" ${v === c ? "selected" : ""}>${esc([...n].join(" / "))}</option>`).join("")}</select>${help}</div>`;
  }
  const at = `min="${p.lo}" max="${p.hi}" step="${p.inc}" value="${v}" data-p="${p.id}" aria-label="${esc(p.name)}"`;
  return `<div class="setting"><div class="top"><span>${name}</span><span class="val"><input type="number" ${at}> ${esc(p.unit)}</span></div>
    ${p.kind === "range" ? `<input type="range" ${at}>` : ""}${help}<p>Default: ${p.default} ${esc(p.unit)}</p></div>`;
}
function geneSettings(step) {
  const own = step === "dots" || step === "zcheck" ? "thresholds" : step === "results" ? "min_dots_gene" : null;
  if (!own) return "";
  const dots = own === "thresholds";
  const rows = STATE.genes.filter(g => !g.control).map(g => `<label for="g-${esc(g.key)}"><span class="dot" style="background:${g.color}"></span>${esc(g.panel)}: ${esc(g.gene)}</label>
    <input type="number" min="1" step="1" id="g-${esc(g.key)}" data-g="${esc(g.key)}" data-own="${own}" placeholder="${dots ? Math.round(g.auto) : VALUES.min_dots}" value="${VALUES[own][g.key] ?? ""}">`).join("");
  return `<div class="setting"><div class="top"><span>${dots ? "Dot threshold for each gene" : "Dots needed, for each gene"} <span class="tag">threshold</span></span></div>
    <p>${dots ? "The grey number was chosen automatically. Type your own number to replace it, or leave it empty." : "Leave empty to use the number below."}</p>
    ${dots ? "<p><b>Higher:</b> fewer circles; only the strongest dots count.<br><b>Lower:</b> more circles; weak dots count too, but also more background.</p>" : ""}
    <div class="gene-set">${rows}</div></div>`;
}
function settingsBox(step) {
  const list = SETUP.params.filter(p => p.step === step || p.also.includes(step));
  const manual = VALUES.z_mode === "manual";
  const hide = p => step === "z" && ((p.id === "z_coverage" && manual) || (/^z_(first|last)$/.test(p.id) && !manual)) || (p.id === "noise_k" && STATE.genes.some(g => g.control)) ||
    (/^pair_(count|gene|shift)$/.test(p.id) && !VALUES.pair_on) || (p.id === "edge_max" && !VALUES.edge_on);
  return `<h3>Change settings</h3><p class="hint">Change as many values as you like, in any step. Then press Reload all results once: every picture, table and result is updated.</p>` +
    geneSettings(step) + list.filter(p => !hide(p)).map(control).join("") +
    `<div class="go"><button data-reload="${step}">Reload all results</button><button class="plain" data-reset="${step}">Back to default</button></div>`;
}
document.addEventListener("input", e => {
  const el = e.target;
  if (el.dataset.p) {
    const p = SETUP.params.find(q => q.id === el.dataset.p);
    if (el.type !== "checkbox" && p.kind !== "choice" && p.kind !== "gene" && el.value === "") return;
    VALUES[p.id] = el.type === "checkbox" ? el.checked : p.kind === "choice" || p.kind === "gene" ? el.value : +el.value;
    document.querySelectorAll(`[data-p="${p.id}"]`).forEach(o => { if (o !== el) o.type === "checkbox" ? o.checked = el.checked : o.value = el.value; });
    if (p.id === "z_mode") $("#z .settings").innerHTML = settingsBox("z");
    if (/^(pair|edge)_on$/.test(p.id)) { const b = $("#dots .settings"), y = b.scrollTop; b.innerHTML = settingsBox("dots"); b.scrollTop = y; }
  } else if (el.dataset.g) {
    if (el.value === "") delete VALUES[el.dataset.own][el.dataset.g]; else VALUES[el.dataset.own][el.dataset.g] = +el.value;
    document.querySelectorAll(`[data-g="${CSS.escape(el.dataset.g)}"][data-own="${el.dataset.own}"]`).forEach(o => { if (o !== el) o.value = el.value; });
    if (el.dataset.own === "thresholds") { $("#dots .settings")?.classList.toggle("changed", !same(VALUES, USED)); zDraw(); }
  } else return;
  const box = el.closest(".settings") || $(/^(pair|edge)_on$/.test(el.dataset.p) ? "#dots .settings" : "#z .settings"); box.classList.toggle("changed", !same(VALUES, USED)); pending();
});
document.addEventListener("click", e => {
  const d = e.target.dataset || {};
  if (d.reload !== undefined) run(undefined, d.reload || here());
  if (d.undo) { Object.assign(VALUES, structuredClone(USED)); SETUP.steps.forEach(([id]) => { const b = $(`#${id} .settings`); b.innerHTML = settingsBox(id); b.classList.remove("changed"); }); pending(); }
  if (d.fix) { const f = JSON.parse(d.fix); VALUES.thresholds[f.key] = f.threshold; VALUES.min_dots_gene[f.key] = f.need; run(undefined, "dots"); }
  if (d.reset) {
    SETUP.params.filter(p => p.step === d.reset).forEach(p => VALUES[p.id] = p.default);
    if (d.reset === "dots" || d.reset === "zcheck") VALUES.thresholds = {};
    if (d.reset === "results") VALUES.min_dots_gene = {};
    run(undefined, d.reset);
  }
  if (e.target.matches("figure img") || e.target.matches("#cImg")) { const b = $("#big img"); b.classList.remove("full"); b.src = e.target.src; $("#big").hidden = false; }
  else if (e.target.matches("#big img")) {        // second click: every pixel of the picture, at the place that was clicked
    const b = e.target, box = $("#big"), r = b.getBoundingClientRect(), fx = (e.clientX - r.left) / r.width, fy = (e.clientY - r.top) / r.height;
    b.classList.toggle("full");
    box.scrollLeft = b.offsetLeft + fx * b.offsetWidth - box.clientWidth / 2; box.scrollTop = b.offsetTop + fy * b.offsetHeight - box.clientHeight / 2;
  } else if (e.target.closest("#big")) $("#big").hidden = true;
});
document.addEventListener("keydown", e => { if (e.key === "Escape") $("#big").hidden = true; });

// ------------------------------------------------------------------ the steps
function drawSteps() {
  const url = (f, more = "") => `/api/fig?v=${STATE.version}&id=${encodeURIComponent(f.id)}${more}`;
  $("#steps").innerHTML = SETUP.steps.map(([id], n) => {
    const [title, what, more] = INTRO[id];
    const figs = STATE.figures.filter(f => f.step === id).map(f => `<figure><div class="fig-top"><h3>${esc(f.title)}</h3><span class="saves">
      ${["png", "pdf", "svg"].map(x => `<a class="btn plain" href="${url(f, "&save=1&fmt=" + x)}" download>Save ${x.toUpperCase()}</a>`).join("")}</span></div>
      <figcaption>${esc(f.caption)}</figcaption><img loading="lazy" src="${url(f)}" alt="${esc(f.title)}"></figure>`).join("");
    const T = STATE.tables;
    const tabs = { stitch: T.stitch, dots: T.dots }[id];
    return `<section class="card" id="${id}"><div class="card-head"><h2>Step ${n + 1}. ${title}</h2><svg class="deco ${n % 2 ? "small" : ""}"><use href="#${["fish", "hairpin", "cell"][n % 3]}"/></svg></div>
      <p class="lead">${what}</p>${more ? `<details><summary>How does it work?</summary><p class="lead">${more}</p></details>` : ""}
      <div class="body"><div>${STATE.notes[id].map(note).join("")}${id === "final" ? viewerHtml() : ""}${id === "zcheck" ? zcheckHtml() : ""}${id === "results" ? "<h3 style='margin-top:1rem'>Summary for each gene</h3>" + table(T.results) : ""}${figs}
      ${id === "results" ? `<h3 style="margin-top:1.4rem">Are two genes in the same cells more often than by chance?</h3>${table(T.together)}
        <p class="hint"><b>Z gap:</b> how far apart in depth the dots of the two genes are. For every cell with both genes, the app takes the middle slice of the dots of A and of B, and counts the slices between them. "Usual" is the middle value of all these cells. A large gap <b>can</b> mean that two cells lie on top of each other, but one thick cell can also have a gap. A small gap does not prove that it is one cell. "Clearly different depths" means a gap of at least 3 slices that is unlikely to be luck (rank test, p below 0.01). With only a few dots the test cannot tell, so "not clear" does not mean "same depth". Dots in the first or last slice may really lie outside the stack, and then the true gap is larger. The gap does not change any result.</p>
        ${T.gaps.length ? `<details><summary>Show the Z gap of every cell with two genes (${T.gaps.length})</summary><p class="hint">The largest gap is first. A cell with three genes has one row for each pair. The close-ups above show the cell number in their last picture.</p>${table(T.gaps)}</details>` : ""}` : ""}
      ${id === "results" ? corrHtml() : ""}
      ${id === "results" && T.span?.length ? `<h3 style="margin-top:1.4rem">How many dots are there, and how many Z-slices do they span?</h3><p class="hint">For information only: this does not change which dots count. A slice belongs to a dot if the dot has at least half of its highest LoG score there. Dots at the very top or bottom of the stack are cut off, so their height cannot be measured. If the negative control has the same numbers as your gene, the height cannot tell real dots from false ones.</p>${table(T.span)}` : ""}
      ${tabs && tabs.length ? `<details><summary>Show the numbers</summary>${table(tabs)}</details>` : ""}
      ${id === "dots" && T.checks?.length ? `<details><summary>Threshold check: every threshold that was tested</summary><p class="hint">A good threshold gives many positive cells in your slide and almost none in the control.</p>${table(T.checks)}</details>` : ""}
      ${id === "dots" && T.doubles.length ? `<h3 style="margin-top:1.4rem">Double-colour spots</h3>${table(T.doubles)}` : ""}
      ${id === "final" ? `<div class="export"><svg><use href="#fish"/></svg><div class="grow"><b>Save everything</b><br><span class="hint">All figures as PNG images, an Excel file with every cell, and the settings you used.</span></div>
        <a class="btn plain" href="/api/excel">Only the Excel file</a><button id="exportBtn">Save all results</button>
        <div class="where"><label class="grow">Save in this folder<input id="outFolder" type="text" spellcheck="false" value="${esc(OUT)}"></label>
        <button id="outBrowse" class="plain">Browse</button><button id="outReset" class="plain">Use the app's own folder</button></div>
        <p class="hint">Every time, the app makes a new folder in there with the date and time, so nothing is overwritten.</p></div>` : ""}</div>
      <aside class="settings">${settingsBox(id)}</aside></div></section>`;
  }).join("");
  $("#steps").hidden = false; drawNav(); viewer(); zcheck(); corr();
  $("#outFolder").oninput = e => setOut(e.target.value);
  $("#outBrowse").onclick = () => pickFolder("#outBrowse", OUT || SETUP.results, "Choose where to save the results",
    f => { setOut(f); $("#outFolder").value = f; });
  $("#outReset").onclick = () => { setOut(SETUP.results); $("#outFolder").value = OUT; };
  $("#exportBtn").onclick = async () => {
    busy(true);
    const done = api("/api/export", { folder: OUT });
    const t = setInterval(() => fetch("/api/status").then(r => r.json()).then(s => s.running && progress(s.progress, s.text)).catch(() => {}), 700);
    try { const d = await done; toast("Saved in: " + d.folder, 20000); } catch (e) { oops(e); }
    clearInterval(t); busy(false);
  };
}
function drawNav() {
  $("#nav").innerHTML = `<a href="#setup">Images</a><a href="#meta" class="${$("#meta").hidden ? "off" : ""}">Microscope settings</a>` + SETUP.steps.map(([id, t], n) => `<a href="#${id}" class="${STATE ? "" : "off"}">${n + 1}. ${t}</a>`).join("") + `<a href="#guide">App settings explained</a>`;
}

// ------------------------------------------------------------------ interactive viewer
function viewerHtml() {
  return `<h3 style="margin-top:1rem">Explore the image yourself</h3><p class="hint">Scroll to zoom, drag to move. Move the mouse over a cell to see its genes. Tick a box to show or hide a layer.</p>
    <div class="tools"><select id="vArea" aria-label="Area">${STATE.regions.map(r => `<option value="${r.i}">${esc(r.name)}</option>`).join("")}</select><span id="vLayers"></span>
    <button class="plain" id="vFit">Show all</button></div><div class="view" id="view"><div class="stack" id="stack"></div><div class="tip" id="tip" hidden></div></div>`;
}
// ------------------------------------------------------------------ step 5: the Z-stack and the dot threshold
const Z = { area: 0, gene: null, z: null, data: null, asked: 0 };
function zcheckHtml() {
  const box = (id, text, on) => `<label><input type="checkbox" id="${id}" ${on ? "checked" : ""}> ${text}</label>`;
  return `<div class="zc">
    <div class="row zc-pick"><label>Area <select id="zArea"></select></label><label>Gene <select id="zGene"></select></label></div>
    <div class="zc-view" id="zView"><div id="zWrap"><img id="zImg" alt="One slice of the Z-stack"><svg id="zDots" preserveAspectRatio="none"></svg></div></div>
    <div class="zc-slider"><button class="plain" id="zDown" aria-label="Slice down">&minus;</button>
      <input id="zSlider" type="range" min="1" step="1" aria-label="Z-slice"><button class="plain" id="zUp" aria-label="Slice up">+</button>
      <span>Slice <b id="zNum"></b></span></div>
    <p class="hint" id="zUsed"></p>
    <div class="row zc-opts">${box("zShow", "circles", true)}${box("zBlink", "blink the circles", true)}${box("zNear", "only dots that are sharpest in this slice (&plusmn;1)", false)}${box("zNuc", "nuclei in blue", false)}
      <label>Zoom <input type="range" id="zZoom" min="1" max="8" step="0.5" value="1"></label>
      <label>Brightness <input type="range" id="zBright" min="0.5" max="4" step="0.1" value="1"></label></div>
    <h3 style="margin-top:1.2rem">Dot threshold</h3>
    <p class="hint">How many dots per cell are counted at each threshold. <b>Click or drag on the plot</b> to try another threshold: the circles and the numbers change at once.
      The circled point is the automatic threshold. Press <b>Reload all results</b> to use the new threshold everywhere.</p>
    <div class="zc-plot"><svg id="zPlot" viewBox="0 0 640 322" role="img" aria-label="Dots per cell at each threshold"></svg></div>
    <div class="row zc-thr"><label>Threshold <input type="number" id="zThr" min="0" step="0.1"></label>
      <button class="plain" id="zAuto">Use the automatic threshold</button><span class="hint" id="zHow"></span></div>
    <div id="zCount"></div><div id="zWhy" class="zc-why"></div></div>`;
}
const zThreshold = () => VALUES.thresholds[Z.data.key] ?? Z.data.auto;
function setThreshold(key, value) {             // from the plot, the box under it, or the boxes in step 4
  if (value === null) delete VALUES.thresholds[key]; else VALUES.thresholds[key] = value;
  document.querySelectorAll(`[data-g="${CSS.escape(key)}"][data-own="thresholds"]`).forEach(el => el.value = value ?? "");
  for (const id of ["dots", "zcheck"]) $(`#${id} .settings`)?.classList.toggle("changed", !same(VALUES, USED));
  pending(); zDraw();
}
function zcheck() {
  if (!$("#zArea")) return;
  if (!STATE.regions[Z.area]) Z.area = 0;
  $("#zArea").innerHTML = STATE.regions.map(r => `<option value="${r.i}" ${r.i === Z.area ? "selected" : ""}>${esc(r.name)}</option>`).join("");
  const genes = () => STATE.regions[Z.area].channels.filter(c => c.role === "gene");
  const fillGenes = () => {
    if (!genes().some(c => c.id === Z.gene)) Z.gene = genes()[0]?.id ?? null;
    $("#zGene").innerHTML = genes().map(c => `<option value="${c.id}" ${c.id === Z.gene ? "selected" : ""}>${esc(c.label)}</option>`).join("");
  };
  $("#zArea").onchange = e => { Z.area = +e.target.value; Z.z = null; fillGenes(); zLoad(); };
  $("#zGene").onchange = e => { Z.gene = e.target.value; zLoad(); };
  $("#zSlider").oninput = e => zSlice(+e.target.value);
  $("#zDown").onclick = () => zSlice(Z.z - 1); $("#zUp").onclick = () => zSlice(Z.z + 1);
  $("#zView").addEventListener("wheel", e => { if (!e.ctrlKey && !e.shiftKey) { e.preventDefault(); zSlice(Z.z + (e.deltaY > 0 ? 1 : -1)); } }, { passive: false });
  for (const id of ["zShow", "zBlink", "zNear"]) $("#" + id).onchange = zDraw;
  $("#zNuc").onchange = () => zSlice(Z.z);
  $("#zZoom").oninput = e => { $("#zWrap").style.width = 100 * e.target.value + "%"; $("#zImg").classList.toggle("pixels", e.target.value >= 3); };
  $("#zBright").oninput = e => $("#zImg").style.filter = `brightness(${e.target.value})`;
  $("#zThr").onchange = e => { const v = parseFloat(e.target.value); if (v > 0) setThreshold(Z.data.key, v); };
  $("#zAuto").onclick = () => setThreshold(Z.data.key, null);
  zPlotEvents(); fillGenes(); zLoad();
}
async function zLoad() {
  if (Z.gene === null) return;
  const me = ++Z.asked;
  try {
    const d = await api(`/api/zcheck?v=${STATE.version}&region=${Z.area}&channel=${Z.gene}`);
    if (me !== Z.asked) return;
    Z.data = d;
    $("#zSlider").max = d.slices; $("#zDots").setAttribute("viewBox", `0 0 ${d.w} ${d.h}`);
    $("#zUsed").textContent = `${d.slices} slices. The flat image of step 2 uses ${d.used.map(([a, b]) => a === b ? `slice ${a}` : `slices ${a} to ${b}`).join(", ")}.` +
      (d.scale > 1 ? ` This area is large, so it is shown ${d.scale} times smaller; each pixel shows the brightest of ${d.scale} x ${d.scale}.` : "");
    zSlice(Z.z && Z.z <= d.slices ? Z.z : Math.round((d.used[0][0] + d.used[0][1]) / 2));
  } catch (e) { oops(e); }
}
function zSlice(z) {
  const d = Z.data; if (!d) return;
  Z.z = Math.min(Math.max(z, 1), d.slices);
  $("#zSlider").value = Z.z; $("#zNum").textContent = `${Z.z} of ${d.slices}`;
  const src = k => `/api/zslice?v=${STATE.version}&region=${Z.area}&channel=${Z.gene}&z=${k - 1}&nuclei=${$("#zNuc").checked ? 1 : 0}`;
  $("#zImg").src = src(Z.z);
  for (const k of [Z.z - 1, Z.z + 1]) if (k >= 1 && k <= d.slices) new Image().src = src(k);    // the next slices are ready sooner
  zDraw();
}
function zCounted() {                           // the dots that are counted at the threshold on the page
  const d = Z.data, t = zThreshold(), D = d.dots, out = [];
  for (let i = 0; i < D.h.length; i++) if (D.h[i] > t && !(d.removing && D.glow[i])) out.push(i);
  return out;
}
function zDraw() {
  const d = Z.data; if (!d || !$("#zDots")) return;
  const D = d.dots, t = zThreshold(), counted = zCounted(), r = 5;
  const near = $("#zNear").checked, ring = i => `M${D.x[i] - r},${D.y[i]}a${r},${r} 0 1,0 ${2 * r},0a${r},${r} 0 1,0 ${-2 * r},0`;
  const show = counted.filter(i => !near || !D.s[i] || Math.abs(D.s[i] - Z.z) <= 1);
  const svg = $("#zDots");
  svg.classList.toggle("blink", $("#zBlink").checked); svg.style.display = $("#zShow").checked ? "" : "none";
  svg.innerHTML = `<path d="${show.filter(i => D.cell[i] > 0).map(ring).join("")}" stroke="${d.color}" />` +
    `<path d="${show.filter(i => D.cell[i] <= 0).map(ring).join("")}" stroke="#c8d2dc" stroke-dasharray="2 2" />`;
  // the numbers at this threshold
  const per = new Map(); for (const i of counted) if (D.cell[i] > 0) per.set(D.cell[i], (per.get(D.cell[i]) || 0) + 1);
  const cells = d.cells.length, pos = d.cells.filter(c => (per.get(c) || 0) >= d.need).length, inside = counted.filter(i => D.cell[i] > 0).length;
  const mine = VALUES.thresholds[d.key] !== undefined;
  $("#zThr").value = Math.round(t * 10) / 10;
  $("#zHow").textContent = mine ? `Your threshold. The automatic one is ${d.auto.toFixed(1)} (from the ${d.how}).` : `Automatic, from the ${d.how}.`;
  $("#zCount").innerHTML = note(["info", `${d.area}, ${d.gene}, threshold ${t.toFixed(1)}${mine ? " (yours)" : " (automatic)"}: ${counted.length} dots are counted (${inside} inside cells, ${counted.length - inside} outside, dashed grey circles). ` +
    `${pos} of ${cells} cells have at least ${d.need} dots and are positive (${cells ? Math.round(100 * pos / cells) : 0}%).` +
    (near ? ` Circles shown in this slice: ${show.length}.` : "") +
    (Math.abs(t - d.threshold) > 1e-6 ? ` Not calculated yet: the results below still use ${d.threshold.toFixed(1)}. Press Reload all results.` : "")]);
  zPlot(); zExplain(d);
}
function zExplain(d) {                          // how the threshold of this gene is chosen, with this gene's numbers
  const S = STATE.settings, control = d.curve.lines.length > 1 ? d.curve.lines[1] : d.control ? d.curve.lines[0] : null;
  const allowed = control ? Math.floor(S.nc_dots * control.cells) : 0, f = v => v.toFixed(1);
  const auto = d.how.startsWith("negative") || d.how === "your value" && control
    ? `<p><b>2. The automatic threshold comes from the negative control.</b> The control was imaged with the same dye but has no probe, so every spot in it is background.
        The app takes the spots inside the cells of the control and sorts them from strong to weak. The control has ${control.cells} cells, and <i>False dots allowed in the negative control</i>
        is ${S.nc_dots} per cell, so ${allowed} spots may pass. The threshold is the strength of spot number ${allowed + 1}: only the ${allowed} strongest control spots are above it.
        On the plot this is where the grey line crosses the dashed line (the lower circle). The same threshold is then used for ${esc(d.gene)} in ${d.control ? "this control" : "your slide"}, because it has the same dye.
        If the control has ${allowed} spots or fewer, the threshold is 3 x the noise instead.</p>`
    : `<p><b>2. There is no negative control for this dye</b>, so the automatic threshold is <i>Threshold when there is no negative control</i> (${S.noise_k}) x the noise of ${esc(d.gene)}.
        This is only a guess: check the circles by eye.</p>`;
  $("#zWhy").innerHTML = `<h3>How the threshold is chosen</h3>
    <p><b>1. Candidate spots.</b> The LoG filter runs on the flat image of step 2 (on each image before stitching, so a seam can never look like a dot).
      Every pixel that is the strongest in its 5 x 5 pixel neighbourhood, and stronger than 3 x the noise, is a candidate spot. Its strength is the LoG value: the x-axis of the plot.
      The noise is the typical random variation of the LoG image inside the cells (a robust standard deviation: 1.4826 x the median distance from the median), so a few bright dots do not change it.
      ${S.edge_on ? "Because <i>Ignore the edges of bright blobs</i> is on, candidates next to a stronger bright object are removed first." : ""}</p>
    ${auto}
    ${d.how === "your value" ? `<p><b>You typed your own threshold (${f(d.threshold)})</b> in the last run. It replaces the automatic one (${f(d.auto)}) for this gene only.</p>` : ""}
    <p><b>3. Counting.</b> A candidate stronger than the threshold is a dot.${S.af_on ? ` A dot at the same place as a dot of another gene colour (within ${S.af_radius} pixels) is glowing debris and is removed, because a real HCR dot has one colour.` : ""}
      A cell is positive for ${esc(d.gene)} if it has at least ${d.need} dots.</p>
    <p><b>4. Checking.</b> After every run, step 4 tests lower thresholds and shows a red alert if real dots are probably being treated as background.
      Here you can test any threshold yourself: click on the plot, look at the circles in several slices, and compare with the negative control.</p>`;
}
const ZP = { L: 58, R: 14, T: 14, B: 64, W: 640, H: 322 };
function zAxes() {
  const c = Z.data.curve, t = c.t, ymax = Math.max(1, ...c.lines.flatMap(l => l.y)) * 1.5, ymin = 0.01;
  const lx0 = Math.log(t[0]), lx1 = Math.log(t[t.length - 1]), ly0 = Math.log(ymin), ly1 = Math.log(ymax);
  const X = v => ZP.L + (Math.log(v) - lx0) / (lx1 - lx0) * (ZP.W - ZP.L - ZP.R);
  const Y = v => ZP.H - ZP.B - (Math.log(Math.max(v, ymin)) - ly0) / (ly1 - ly0) * (ZP.H - ZP.T - ZP.B);
  const inv = px => Math.exp(lx0 + (px - ZP.L) / (ZP.W - ZP.L - ZP.R) * (lx1 - lx0));
  return { X, Y, inv, ymin, ymax, t };
}
function zPlot() {
  const d = Z.data, c = d.curve, { X, Y, ymin, ymax, t } = zAxes(), now = zThreshold();
  const ticks = (lo, hi) => { const o = []; for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) for (const m of [1, 2, 5]) { const v = m * 10 ** e; if (v >= lo && v <= hi) o.push(v); } return o; };
  const fmt = v => v >= 1 ? String(+v.toFixed(0)) : String(+v.toPrecision(1));
  let g = `<rect x="${ZP.L}" y="${ZP.T}" width="${ZP.W - ZP.L - ZP.R}" height="${ZP.H - ZP.T - ZP.B}" class="zp-bg"/>`;
  for (const v of ticks(t[0], t[t.length - 1])) g += `<line x1="${X(v)}" x2="${X(v)}" y1="${ZP.T}" y2="${ZP.H - ZP.B}" class="zp-grid"/><text x="${X(v)}" y="${ZP.H - ZP.B + 15}" text-anchor="middle">${fmt(v)}</text>`;
  for (let e = Math.ceil(Math.log10(ymin)), v = 10 ** e; v <= ymax; e++, v = 10 ** e) g += `<line x1="${ZP.L}" x2="${ZP.W - ZP.R}" y1="${Y(v)}" y2="${Y(v)}" class="zp-grid"/><text x="${ZP.L - 6}" y="${Y(v) + 4}" text-anchor="end">${fmt(v)}</text>`;
  g += `<text x="${(ZP.L + ZP.W - ZP.R) / 2}" y="${ZP.H - ZP.B + 32}" text-anchor="middle" class="zp-label">Dot threshold (LoG strength)</text>`;
  g += `<text transform="translate(14 ${(ZP.T + ZP.H - ZP.B) / 2}) rotate(-90)" text-anchor="middle" class="zp-label">Dots per cell</text>`;
  if (c.allowed) g += `<line x1="${ZP.L}" x2="${ZP.W - ZP.R}" y1="${Y(c.allowed)}" y2="${Y(c.allowed)}" class="zp-allowed"/><text x="${ZP.W - ZP.R - 4}" y="${Y(c.allowed) - 5}" text-anchor="end" class="zp-small">allowed in the control: ${c.allowed} per cell</text>`;
  c.lines.forEach((l, k) => {
    g += `<polyline points="${t.map((v, i) => `${X(v).toFixed(1)},${Y(l.y[i]).toFixed(1)}`).join(" ")}" fill="none" stroke="${l.color}" stroke-width="2.2"/>`;
    const lx = ZP.L + k * 290, ly = ZP.H - 8;     // the legend, under the plot
    g += `<line x1="${lx}" x2="${lx + 18}" y1="${ly - 4}" y2="${ly - 4}" stroke="${l.color}" stroke-width="3"/><text x="${lx + 23}" y="${ly}" class="zp-small">${esc(l.name)}</text>`;
  });
  for (const l of c.lines) g += `<circle cx="${X(c.auto)}" cy="${Y(l.at_auto)}" r="8" class="zp-auto"/>`;     // the automatic threshold
  g += `<text x="${X(c.auto) + 11}" y="${Y(Math.max(...c.lines.map(l => l.at_auto))) - 8}" class="zp-small zp-strong">automatic ${c.auto.toFixed(1)}</text>`;
  const x = X(Math.min(Math.max(now, t[0]), t[t.length - 1]));
  g += `<line x1="${x}" x2="${x}" y1="${ZP.T}" y2="${ZP.H - ZP.B}" stroke="${d.color}" stroke-width="2"/><text x="${x + 4}" y="${ZP.H - ZP.B - 6}" class="zp-small zp-strong">now ${now.toFixed(1)}</text>`;
  $("#zPlot").innerHTML = g;
}
function zPlotEvents() {
  const svg = $("#zPlot"); let down = false;
  const pick = e => {
    const b = svg.getBoundingClientRect(), px = (e.clientX - b.left) * ZP.W / b.width;
    if (px < ZP.L || px > ZP.W - ZP.R) return;
    const v = zAxes().inv(px); setThreshold(Z.data.key, Math.round(v * 10) / 10);
  };
  svg.onpointerdown = e => { if (!Z.data) return; down = true; svg.setPointerCapture(e.pointerId); pick(e); };
  svg.onpointermove = e => { if (down) pick(e); };
  svg.onpointerup = svg.onpointercancel = () => { down = false; };
}
// ------------------------------------------------------------------ step 6: Spearman correlation of two genes
const C = { panel: null, a: null, b: null, which: "both", area: null, asked: 0 };
function corrHtml() {
  return `<h3 style="margin-top:1.4rem">Do two genes go up and down together? (Spearman correlation)</h3>
    <p class="hint">Each point is a cell: its dots of gene A and of gene B. Bigger points are several cells with the same numbers. Spearman's &rho; compares the ranks:
      +1 means more A always comes with more B, &minus;1 means more A comes with less B, 0 means no link. Choosing only cells positive for both genes leaves out the cells without one of them, so &rho; is then about the amount of each gene, not about whether the genes are present.</p>
    <div class="row corr-pick"><label>Panel <select id="cPanel"></select></label><label>Gene A <select id="cA"></select></label><label>Gene B <select id="cB"></select></label>
      <label>Cells <select id="cWhich"><option value="both">positive for both genes</option><option value="either">positive for A or B</option><option value="all">all cells</option></select></label>
      <label>Picture of <select id="cArea"></select></label></div>
    <div class="corr"><div><svg id="cPlot" viewBox="0 0 420 380" role="img" aria-label="Dots of gene A and gene B in each cell"></svg><div id="cStat"></div></div>
      <figure class="corr-img"><img id="cImg" alt="The chosen cells, outlined by what they express"><figcaption id="cLegend"></figcaption></figure></div>`;
}
function corr() {
  if (!$("#cPanel")) return;
  const panels = [...new Set(STATE.genes.filter(g => !g.control).map(g => g.panel))].filter(p => STATE.genes.filter(g => g.panel === p).length > 1);
  if (!panels.length) { $("#cPanel").closest(".row").outerHTML = note(["info", "This needs a panel with at least two genes."]); $(".corr").hidden = true; return; }
  if (!panels.includes(C.panel)) C.panel = panels[0];
  const genes = () => STATE.genes.filter(g => g.panel === C.panel).map(g => g.gene);
  const fill = () => {
    const G = genes();
    if (!G.includes(C.a)) C.a = G[0];
    if (!G.includes(C.b) || C.b === C.a) C.b = G.find(x => x !== C.a);
    $("#cA").innerHTML = G.map(x => `<option ${x === C.a ? "selected" : ""}>${esc(x)}</option>`).join("");
    $("#cB").innerHTML = G.filter(x => x !== C.a).map(x => `<option ${x === C.b ? "selected" : ""}>${esc(x)}</option>`).join("");
  };
  $("#cPanel").innerHTML = panels.map(p => `<option ${p === C.panel ? "selected" : ""}>${esc(p)}</option>`).join("");
  $("#cWhich").value = C.which;
  $("#cPanel").onchange = e => { C.panel = e.target.value; C.area = null; fill(); corrLoad(); };
  $("#cA").onchange = e => { C.a = e.target.value; fill(); corrLoad(); };
  $("#cB").onchange = e => { C.b = e.target.value; corrLoad(); };
  $("#cWhich").onchange = e => { C.which = e.target.value; corrLoad(); };
  $("#cArea").onchange = e => { C.area = +e.target.value; corrImage(); };
  fill(); corrLoad();
}
async function corrLoad() {
  const me = ++C.asked;
  try {
    const d = await api(`/api/corr?v=${STATE.version}&panel=${encodeURIComponent(C.panel)}&a=${encodeURIComponent(C.a)}&b=${encodeURIComponent(C.b)}&which=${C.which}`);
    if (me !== C.asked) return;
    C.data = d;
    if (!d.areas.some(r => r.i === C.area)) C.area = d.areas[0]?.i ?? null;
    $("#cArea").innerHTML = d.areas.map(r => `<option value="${r.i}" ${r.i === C.area ? "selected" : ""}>${esc(r.name)}</option>`).join("");
    corrPlot(d); corrImage();
    const p = d.p === null ? "" : d.p < 0.001 ? "p < 0.001" : `p = ${d.p.toFixed(3)}`;
    $("#cStat").innerHTML = d.rho === null ? note(["warn", d.why]) :
      note(["info", `Spearman's ρ = ${d.rho.toFixed(2)} (${p}), from ${d.n} of ${d.cells} cells (${d.which_text}). ` +
        `A cell is positive with at least ${d.need_a} dots of ${d.a} or ${d.need_b} dots of ${d.b}.` + (d.n < 10 ? " With so few cells, the value is very uncertain." : "")]);
  } catch (e) { oops(e); }
}
function corrImage() {
  if (C.area === null || !C.data) return;
  const d = C.data, sw = c => `<span class="dot" style="background:${c};box-shadow:0 0 0 1px #8c99a6"></span>`;
  $("#cImg").src = `/api/corrimg?v=${STATE.version}&region=${C.area}&a=${encodeURIComponent(d.a)}&b=${encodeURIComponent(d.b)}&which=${d.which}`;
  $("#cLegend").innerHTML = `${esc(d.a)} and ${esc(d.b)} together, nuclei dim blue. Outlines show the chosen cells: ${sw("#fff")}both genes ${sw(d.color_a)}only ${esc(d.a)} ${sw(d.color_b)}only ${esc(d.b)}` +
    (d.which === "all" ? ` ${sw("#8c99a6")}neither` : "") + ". Click the picture to see it bigger.";
}
function corrPlot(d) {
  const L = 52, R = 14, T = 14, B = 44, W = 420, H = 380;
  const mx = Math.max(1, ...d.points.map(q => q.x)), my = Math.max(1, ...d.points.map(q => q.y));
  const X = v => L + v / (mx * 1.08) * (W - L - R), Y = v => H - B - v / (my * 1.08) * (H - T - B);
  const step = m => { const raw = m / 5, e = 10 ** Math.floor(Math.log10(raw)); return [1, 2, 5, 10].map(k => k * e).find(k => k >= raw); };
  const col = { both: "#ffffff", a: d.color_a, b: d.color_b, none: "#8c99a6" };
  let g = `<rect x="${L}" y="${T}" width="${W - L - R}" height="${H - T - B}" class="cp-bg"/>`;
  for (let v = 0; v <= mx * 1.08; v += step(mx)) g += `<line x1="${X(v)}" x2="${X(v)}" y1="${T}" y2="${H - B}" class="cp-grid"/><text x="${X(v)}" y="${H - B + 15}" text-anchor="middle">${v}</text>`;
  for (let v = 0; v <= my * 1.08; v += step(my)) g += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" class="cp-grid"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${v}</text>`;
  g += `<line x1="${X(d.need_a)}" x2="${X(d.need_a)}" y1="${T}" y2="${H - B}" class="cp-need"/><line x1="${L}" x2="${W - R}" y1="${Y(d.need_b)}" y2="${Y(d.need_b)}" class="cp-need"/>`;
  for (const q of d.points) g += `<circle cx="${X(q.x)}" cy="${Y(q.y)}" r="${3.5 + 3 * Math.sqrt(q.n - 1)}" fill="${col[q.kind]}" class="cp-pt"><title>${q.n} cell(s): ${q.x} dots ${esc(d.a)}, ${q.y} dots ${esc(d.b)}</title></circle>`;
  g += `<text x="${(L + W - R) / 2}" y="${H - 8}" text-anchor="middle" class="cp-label">Dots of ${esc(d.a)} per cell</text>`;
  g += `<text transform="translate(14 ${(T + H - B) / 2}) rotate(-90)" text-anchor="middle" class="cp-label">Dots of ${esc(d.b)} per cell</text>`;
  if (d.rho !== null) g += `<text x="${L + 8}" y="${T + 18}" class="cp-label cp-in">&#961; = ${d.rho.toFixed(2)}, n = ${d.n}</text>`;
  $("#cPlot").innerHTML = g;
}
function viewer() {
  const view = $("#view"), stack = $("#stack"), tip = $("#tip");
  let R, s = 1, x = 0, y = 0, drag = null, wait, asked = 0;
  const place = () => { stack.style.transform = `translate(${x}px,${y}px) scale(${s})`; stack.classList.toggle("pixels", s >= 3); };
  const fit = () => { s = Math.min(view.clientWidth / R.w, view.clientHeight / R.h); x = (view.clientWidth - R.w * s) / 2; y = (view.clientHeight - R.h * s) / 2; place(); };
  const layers = () => {
    const on = [...document.querySelectorAll("#vLayers input:checked")].map(i => i.value);
    for (const im of stack.querySelectorAll("img")) im.hidden = !on.includes(im.dataset.l);
    const apart = on.includes("apart");
    for (const l of on) if (l !== "apart" && ![...stack.children].some(i => i.dataset.l === l)) {
      const im = new Image(R.w, R.h); im.dataset.l = l; im.alt = ""; im.src = `/api/layer?v=${STATE.version}&region=${R.i}&name=${l}`; stack.append(im);
    }
    for (const c of R.channels) {                 // double-colour spots: one colour can be moved aside
      const im = [...stack.children].find(i => i.dataset.l === c.id);
      if (im && c.move) { im.style.top = (apart ? c.move[0] : 0) + "px"; im.style.left = (apart ? c.move[1] : 0) + "px"; }
    }
  };
  const open = () => {
    R = STATE.regions[$("#vArea").value]; stack.innerHTML = ""; stack.style.width = R.w + "px"; stack.style.height = R.h + "px";
    const box = (v, t, c, on) => `<label><input type="checkbox" value="${v}" ${on ? "checked" : ""}> ${c ? `<span class="dot" style="background:${c}"></span>` : ""}${esc(t)}</label> `;
    $("#vLayers").innerHTML = R.channels.map(c => box(c.id, c.label, c.color, c.role !== "membrane")).join("") + box("dots", "counted dots", "", false) + box("outline", "cell outlines", "", true) + box("map", "cell map", "", false) +
      (R.channels.some(c => c.move) ? box("apart", "move colours apart", "", false) : "");
    $("#vLayers").onchange = layers; layers(); fit();
  };
  view.addEventListener("wheel", e => {
    e.preventDefault(); const b = view.getBoundingClientRect(), mx = e.clientX - b.left, my = e.clientY - b.top, k = Math.exp(-e.deltaY * 0.0015), n = Math.min(Math.max(s * k, 0.1), 12);
    x = mx - (mx - x) * n / s; y = my - (my - y) * n / s; s = n; place();
  }, { passive: false });
  view.onpointerdown = e => { drag = [e.clientX - x, e.clientY - y]; view.setPointerCapture(e.pointerId); view.classList.add("drag"); };
  view.onpointerup = view.onpointercancel = () => { drag = null; view.classList.remove("drag"); };
  view.onpointerleave = () => { clearTimeout(wait); asked++; tip.hidden = true; };
  view.onpointermove = e => {
    if (drag) { x = e.clientX - drag[0]; y = e.clientY - drag[1]; return place(); }
    const b = view.getBoundingClientRect(), px = (e.clientX - b.left - x) / s, py = (e.clientY - b.top - y) / s;
    clearTimeout(wait);
    wait = setTimeout(async () => {
      const me = ++asked, c = await api(`/api/cell?region=${R.i}&x=${px}&y=${py}`).catch(() => ({ cell: 0 }));
      if (me !== asked) return;
      tip.hidden = !c.cell;
      if (c.cell) tip.innerHTML = `<b>Cell ${c.cell}</b>: ${c.clump ? "a clump" + (c.counted ? "" : ", not counted") : c.expresses === "none" ? "no gene" : "expresses " + esc(c.expresses)}<br>` +
        Object.entries(c.dots).map(([g, n]) => `${esc(g)}: ${n} dots`).join(", ") + `<br>Nucleus: ${c.nucleus} µm²`;
    }, 60);
  };
  $("#vArea").onchange = open; $("#vFit").onclick = fit; open();
}

// ------------------------------------------------------------------ start
function drawGuide() {
  $("#guideBody").innerHTML = SETUP.steps.map(([id, t], n) => !SETUP.params.some(p => p.step === id) ? "" : `<details><summary>Step ${n + 1}. ${t}</summary><div class="table-wrap"><table>
    <tr><th>Setting</th><th>Default</th><th>What it does</th><th>If you raise it</th><th>If you lower it</th></tr>${SETUP.params.filter(p => p.step === id).map(p => {
    const d = p.kind === "bool" ? (p.default ? "on" : "off") : p.kind === "gene" ? "all except the first colour" : p.kind === "choice" ? p.options.find(o => o[0] === p.default)[1] : `${p.default} ${p.unit}`;
    return `<tr><td><b>${esc(p.name)}</b> ${p.threshold ? '<span class="tag">threshold</span>' : ""}</td><td>${esc(d)}</td><td>${esc(p.what)}</td><td>${esc(p.up)}</td><td>${esc(p.down)}</td></tr>`;
  }).join("")}</table></div></details>`).join("");
}
(async () => {
  try {
    SETUP = await api("/api/setup");
    VALUES = Object.fromEntries(SETUP.params.map(p => [p.id, p.default])); VALUES.thresholds = {}; VALUES.min_dots_gene = {};
    OUT = SETUP.results;
    try { OUT = localStorage.getItem("hcr_out") || OUT; } catch (e) { /* the app also works without it */ }
    if (/[\\/]app[\\/]results[\\/]?$/i.test(OUT)) setOut(SETUP.results);     // the app's own folder before it moved into HCR_FISH_app
    $("#folder").value = SETUP.folder; drawNav(); drawGuide();
    if (SETUP.old !== false) $("#scanMsg").insertAdjacentHTML("beforebegin", note(["bad", "The app was updated, but the old version is still running. Close the app's window, then start the app again (Start_HCR_App_Windows.bat on Windows, Start_HCR_App_Mac_Linux.command on a Mac or Linux)."]));
    $("#browseBtn").onclick = pickImages;
    $("#scanBtn").onclick = () => scan();
    $("#folder").onkeydown = e => { if (e.key === "Enter") scan(); };
    $("#stopBtn").onclick = stopRun;
    $("#runBtn").onclick = () => {             // your own thresholds are kept for genes that are still in the list
      const keys = new Set(FILES.filter(f => f.use).flatMap(f => f.channels.filter(c => c.role === "gene").map(c => `${f.panel}|${c.label}`)));
      for (const own of ["thresholds", "min_dots_gene"]) for (const k of Object.keys(VALUES[own])) if (!keys.has(k)) delete VALUES[own][k];
      run(FILES, "meta");
    };
    $("#pick").onchange = e => upload(e.target.files);
    const d = $("#drop");
    d.ondragover = e => { e.preventDefault(); d.classList.add("over"); };
    d.ondragleave = () => d.classList.remove("over");
    d.ondrop = e => { e.preventDefault(); d.classList.remove("over"); upload(e.dataTransfer.files); };
    let s = await (await fetch("/api/status")).json();             // the page was refreshed: show the results again
    if (s.running) { busy(true, s.stoppable); s = await status(); busy(false); }
    if (s.ready) { STATE = await api("/api/state"); FILES = STATE.files; drawFiles(); Object.assign(VALUES, structuredClone(STATE.settings)); USED = structuredClone(VALUES); drawSteps(); pending(); }
  } catch (e) { busy(false); oops(e); }
})();
// Show a short message until a picture has arrived ("load" does not bubble, so it is caught on the way down).
document.addEventListener("load", e => e.target.matches?.("figure img") && e.target.closest("figure").classList.add("ready"), true);
document.addEventListener("error", e => e.target.matches?.("figure img") && e.target.closest("figure").classList.add("failed"), true);
