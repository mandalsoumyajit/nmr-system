"use strict";
const $ = id => document.getElementById(id);
const S = { exps: [], exp: null, values: {}, seen: -1, run: null, inst: null, ok: false, runId: null, offset: 0, endShown: null, at: "measure", by: {}, step: 0, tuning: null, ana: null, picked: [], kind: "t1t2" };
const HOST = { measure: "live", tune: "tune-live", check: "check-live" };

async function get(path) { const r = await fetch(path); const j = await r.json(); if (!r.ok) throw new Error(j.error); return j; }
async function post(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-NMR-UI": "1" }, body: JSON.stringify(body || {}) });
  const j = await r.json(); if (!r.ok) throw new Error(j.error); return j;
}
const clock = s => { s = Math.max(0, Math.round(s)); return s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${Math.floor(s / 3600)} h ${Math.floor(s % 3600 / 60)} min`; };
const store = { get(k) { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } }, set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private window */ } } };

/* ---------------------------------------------------------------- the form */
function pickExperiment(key) {
  S.exp = S.exps.find(e => e.key === key && e.place === "measure") || S.exps[0];
  $("experiment").value = S.exp.key;
  $("summary").textContent = S.exp.summary;
  S.values = Object.fromEntries(S.exp.fields.map(f => [f.key, f.default]));
  const kept = store.get("values-" + S.exp.key) || {};
  for (const k in kept) if (k in S.values) S.values[k] = kept[k];
  store.set("experiment", S.exp.key);
  form();
}
function form() {
  const boxes = { false: $("fields"), true: $("more-fields") };
  for (const b of Object.values(boxes)) b.replaceChildren();
  for (const f of S.exp.fields) {
    const id = "f-" + f.key, set = ev => { S.values[f.key] = ev.target.value; store.set("values-" + S.exp.key, S.values); visible(); check(); };
    const input = f.options.length
      ? el("select", { id, onchange: set }, ...f.options.map(([v, t]) => el("option", { value: v, selected: v === S.values[f.key] }, t)))
      : el("input", { id, type: "number", step: "any", min: f.lo, max: f.hi, value: S.values[f.key], oninput: set, title: `${f.lo} to ${f.hi} ${f.unit}` });
    if (f.options.length && !f.options.some(o => o[0] === S.values[f.key])) S.values[f.key] = f.default;
    if (f.help) input.setAttribute("aria-describedby", id + "-help");
    const row = el("div", { class: "field" + (f.options.length ? " pick" : "") + (f.options.some(o => o[1].length > 26) ? " long" : "") }, el("label", { for: id }, f.label), input,
      f.options.length ? null : el("span", { class: "unit" }, f.unit), f.help ? el("span", { class: "help", id: id + "-help" }, f.help) : null);
    row.dataset.key = f.key;
    boxes[f.more].append(row);
  }
  $("more").hidden = !boxes.true.children.length;
  visible(); check();
}
/* Whether a setting applies: the one it hangs on has the value it needs, and applies itself. */
const applies = (fields, values, f) => !f.when || values[f.when[0]] === f.when[1] && applies(fields, values, fields.find(g => g.key === f.when[0]));
function visible() {
  for (const f of S.exp.fields) if (f.when) document.querySelector(`[data-key="${f.key}"]`).hidden = !applies(S.exp.fields, S.values, f);
}
let checking;
function check() { S.ok = false; buttons(); clearTimeout(checking); checking = setTimeout(checkNow, 250); }
async function checkNow() {
  const asked = JSON.stringify([S.exp.key, S.values]);
  let c;
  try { c = await post("/api/check", { experiment: S.exp.key, values: S.values }); } catch (e) { c = { problems: [e.message], warnings: [] }; }
  if (asked !== JSON.stringify([S.exp.key, S.values])) return;
  S.ok = !c.problems.length;
  S.plan = c;
  const out = [];
  if (S.ok) out.push(el("div", { class: "time" }, "Takes about ", el("b", {}, clock(c.seconds)), `: ${c.scans} ${S.exp.unit}` + (c.points > 1 ? ` over ${c.points} points` : "")));
  if (c.using) out.push(el("div", { class: "msg" }, c.using));
  for (const p of c.problems) out.push(el("div", { class: "msg bad" }, "\u2716 " + p));
  if (c.warnings.length) out.push(el("details", {}, el("summary", {}, `${c.warnings.length} remark${c.warnings.length > 1 ? "s" : ""}`), ...c.warnings.map(w => el("div", { class: "msg warn" }, "\u26a0 " + w))));
  $("plan").replaceChildren(...out);
  if (c.sequence) $("sequence").replaceChildren(Draw.sequence(c.sequence)); else if (S.drawn !== S.exp.key) $("sequence").replaceChildren();
  S.drawn = S.exp.key;
  buttons();
}
function buttons() {
  const i = S.inst, r = S.run;
  $("start").disabled = !S.ok || !i || i.busy; $("check-go").disabled = !i || i.busy;
  $("stop").disabled = !i || !i.busy || i.stopping;
  $("restart").disabled = !i || !r || r.state === "none" || i.stopping || S.restarting || i.busy && r.state !== "running";
}
const complain = (host, e) => host.append(el("div", { class: "msg bad", role: "alert" }, "\u2716 " + e.message));
async function start(run, host) {                    /* asks first when something real is transmitted */
  if (run.sample === undefined) run.sample = $("sample").value;
  const e = S.exps.find(q => q.key === run.experiment);
  if (S.inst.hardware && e.transmits && !run.confirmed) {
    const tune = run.experiment === "s11";
    if (!await sure(tune ? "It plays a 0.1 V test signal into the probe. No other program may be using the AD3."
      : `${e.title}${run.plan ? `: ${run.plan.scans} scans, about ${clock(run.plan.seconds)}` : ""}. It transmits into the probe. No other program may be using the AD3.` + sampleLine(run.sample))) return;
    run.confirmed = true;
  }
  try { await post("/api/start", run); poll(); } catch (x) { complain(host, x); }
}
const sampleLine = s => "\n\n" + (s.trim() ? "Sample: " + (s.trim().length > 200 ? s.trim().slice(0, 200) + "\u2026" : s.trim()) : "No sample details are filled in.");
function sure(text) {
  $("confirm-text").textContent = text; $("confirm").showModal();
  return new Promise(done => { $("confirm").onclose = () => done($("confirm").returnValue === "yes"); $("confirm").returnValue = ""; });
}
const wait = ms => new Promise(done => setTimeout(done, ms));
async function restart() {
  const r = S.run, host = $(HOST[r.place]), run = { experiment: r.key, values: r.values, name: r.name, note: r.note, sample: r.sample || "", plan: { scans: r.scans, seconds: r.seconds } };
  if (S.inst.hardware && S.exps.find(q => q.key === r.key).transmits) {
    if (!await sure(`Stops ${r.state === "running" ? "this run" : "nothing"} and starts ${r.title} again with the same settings. It transmits into the probe.`.replace("Stops nothing and starts", "Starts") + sampleLine(run.sample))) return;
    run.confirmed = true;
  }
  S.restarting = true; buttons();
  try {
    if (S.inst.busy) await post("/api/stop");
    for (let k = 0; k < 150; k++) { const s = await get("/api/state?seen=-1"); if (!s.instrument.busy) break; await wait(200); }
    tab(r.place);
    await start(run, host);
  } catch (e) { complain(host, e); }
  S.restarting = false; buttons();
}

/* ---------------------------------------------------------------- the instrument */
const volts = v => v == null ? "?" : (v < 0 ? "\u2212" : "+") + Math.abs(v).toFixed(2) + " V";
function instrument(i) {
  const first = !S.inst; S.inst = i;
  if (first) {
    $("mode").hidden = false;
    if (i.hardware) { $("mode").className = "real"; $("mode").append(el("b", {}, "REAL INSTRUMENT"), "Starting a run transmits into the probe."); }
    else {
      const speed = el("select", { id: "speed", onchange: ev => post("/api/speed", { speed: ev.target.value }) },
        ...[["1", "real time"], ["20", "20\u00d7 faster"], ["0", "no waiting"]].map(([v, t]) => el("option", { value: v, selected: +v === i.speed }, t)));
      $("mode").append(el("b", {}, "SIMULATED"), "No hardware is used. The signals are made up from the numbers measured on tap water.", el("label", {}, "Waiting times", speed));
    }
  }
  const share = i.busy && S.run && S.run.state === "running" && S.run.scans ? ` ${Math.round(100 * Math.min(1, S.run.scans_done / S.run.scans))} %` : "";
  const st = i.busy ? ["on", i.stopping ? "stopping" : `running${share}: ${i.job}`] : i.state === "error" ? ["bad", "problem"] : i.safe === true ? ["good", "safe, not transmitting"] : ["", "not used yet"];
  const parts = [el("span", { title: st[1] }, el("i", { class: "dot " + st[0] }), st[1])];
  if (i.vplus_v != null) parts.push(el("span", { title: "Read at " + new Date(i.at * 1000).toLocaleTimeString() + ". The supplies are on only during a run." }, el("span", { class: "k" }, "Supplies "), volts(i.vplus_v).replace(" V", "") + " / " + volts(i.vminus_v)));
  parts.push(el("span", {}, el("span", { class: "k" }, "Room "), i.room ? `${i.room.temperature_c.toFixed(1)} \u00b0C` + (i.room.age_s > 120 ? ` (${clock(i.room.age_s)} ago)` : "") : "no sensor heard"));
  const key = JSON.stringify([st, i.vplus_v, i.vminus_v, i.at, i.room && [i.room.temperature_c, Math.round(i.room.age_s / 60)], i.busy, i.message]);
  if (key !== S.statusKey) {
    S.statusKey = key;
    $("status").replaceChildren(...parts);
  }
  buttons();
}

/* ---------------------------------------------------------------- the live run */
function numbers(list) {
  return list && list.length ? el("div", { class: "numbers" }, ...list.map(n => el("div", { class: n.main ? "main" : "", title: n.help || null }, el("span", {}, n.label), el("b", {}, (n.text + " " + n.unit).trim())))) : null;
}
const EMPTY = { measure: "Choose an experiment and press Start. The plots appear here as the scans come in.", tune: "", check: "No check yet since this page was opened." };
function savePanel(id, formats, folder) {
  if (!formats || !formats.length) return null;
  return el("div", { style: "margin-top:12px" }, el("h3", {}, "Save data"), el("div", { class: "save" }, ...formats.map(f => el("a", { href: `/api/export?id=${encodeURIComponent(id)}&format=${f.key}`, download: "" }, f.name, el("small", {}, f.use)))),
    el("div", { class: "soft", style: "margin-top:6px" }, "Every file holds the data with units, the settings and the results. Also kept in ", el("code", {}, folder)));
}
const STATES = { good: ["\u2714", "good"], warn: ["\u26a0", "look at it"], bad: ["\u2716", "problem"], info: ["\u2022", ""] };
function checksTable(rows) {
  const groups = [...new Set(rows.map(r => r.group))], out = [];
  for (const g of groups) {
    out.push(el("tr", { class: "group" }, el("td", { colspan: 4 }, g)));
    for (const r of rows.filter(q => q.group === g)) out.push(el("tr", {}, el("td", { class: "state " + r.state }, el("i", { "aria-hidden": "true" }, STATES[r.state][0]), STATES[r.state][1]),
      el("td", {}, r.name), el("td", {}, r.value, r.advice ? el("div", { class: "msg " + r.state }, r.advice) : null), el("td", { class: "soft" }, r.expected)));
  }
  return el("div", { class: "card scroll" }, el("table", { class: "checks" }, el("tr", {}, ...["", "What", "Found", "Expected"].map(t => el("th", {}, t))), ...out));
}
function live() {
  const trouble = S.inst && S.inst.state === "error" ? S.inst.message : "";
  for (const place in HOST) {
    const r = S.by[place], host = $(HOST[place]);
    if (r) { liveRun(host, r); continue; }
    if (host.dataset.empty === trouble) continue;
    host.dataset.empty = trouble;
    host.replaceChildren(...(trouble ? [el("div", { class: "msg bad", role: "alert" }, "\u2716 " + trouble)] : []), ...(EMPTY[place] ? [el("div", { class: "empty" }, EMPTY[place])] : []));
  }
}
function liveRun(host, r) {
  if (!host.querySelector(".plots")) host.replaceChildren(el("div", { class: "card head" }), el("div", { class: "table-host" }), el("div", { class: "plots" }));
  const on = r.state === "running" && r === S.run, gone = (on ? Date.now() / 1000 + S.offset : r.ended || r.started) - r.started;
  const fast = S.inst.speed, share = r.scans ? Math.min(1, r.scans_done / r.scans) : 0;
  const left = !on || !r.scans_done || !r.scans ? null : gone / r.scans_done * Math.max(0, r.scans - r.scans_done);
  const word = { running: S.inst.stopping ? "Stopping" : "Running", done: "Done", stopped: "Stopped", failed: "Failed" }[r.state], one = r.unit.replace(/s$/, "");
  const key = JSON.stringify([r.version, word, Math.round(gone)]);
  if (host.dataset.key === key) return;
  host.dataset.key = key;
  const head = [el("div", { class: "top" }, el("h2", {}, r.title), el("span", { class: "tag" }, word), r.simulated ? el("span", { class: "tag sim" }, "simulated") : null,
    !on && r.id ? el("button", { type: "button", class: "push", onclick: () => { openRun(r.id); tab("past"); } }, "Open saved run") : null)];
  if (on && r.scans) head.push(el("div", { class: "bar", role: "progressbar", "aria-valuenow": Math.round(share * 100), "aria-valuemin": 0, "aria-valuemax": 100 }, el("i", { style: `width:${share * 100}%` })),
    el("div", { class: "soft" }, `${one} ${Math.min(r.scans_done + 1, Math.max(r.scans, r.scans_done))} of ${r.scans}, ${clock(gone)} so far, ` + (left == null ? `about ${clock(fast ? r.seconds / fast : r.seconds)} in all` : `about ${clock(left)} left`)));
  else if (on) head.push(el("div", { class: "soft" }, (r.unit === "sweeps" ? `${r.scans_done} sweeps, ` : "") + clock(gone) + (r.unit === "sweeps" ? ". Press Stop when it is tuned." : " so far")));
  if (r.message) head.push(el("div", { class: "msg " + (r.state === "failed" ? "bad" : "warn"), role: "alert" }, r.message));
  head.push(numbers(r.numbers));
  for (const n of r.notes) head.push(el("div", { class: "msg" }, n));
  if (!on && r.id) head.push(savePanel(r.id, r.formats, r.folder));
  host.querySelector(".head").replaceChildren(...head.filter(Boolean));
  host.querySelector(".table-host").replaceChildren(...(r.checks && r.checks.length ? [checksTable(r.checks)] : []));
}
let polling = false, next;
async function poll() {
  clearTimeout(next);
  if (polling) { next = setTimeout(poll, 100); return; }
  polling = true;
  try {
    const s = await get("/api/state?seen=" + S.seen);
    $("lost").hidden = true;
    S.offset = s.now - Date.now() / 1000;
    if (!s.run.unchanged && s.run.version < S.seen) S.seen = -1;
    const fresh = !s.run.unchanged;
    if (fresh) { S.run = s.run; S.seen = s.run.version; if (S.run.state !== "none") S.by[S.run.place] = S.run; }
    instrument(s.instrument);
    live(); tuning(s.tuning); analysisState(s.analysis);
    if (fresh && S.run.state !== "none") {
      Chart.all($(HOST[S.run.place]).querySelector(".plots"), S.run.plots);
      if (S.run.state !== "running" && S.endShown !== S.run.version) { S.endShown = S.run.version; list(); check(); }
    }
  } catch (e) { if (e instanceof TypeError) { $("lost").hidden = false; S.seen = -1; } else console.error(e); }
  polling = false;
  next = setTimeout(poll, S.inst && S.inst.busy ? 400 : 1500);
}

/* ---------------------------------------------------------------- past runs */
const WHERE = { simulated: "simulated", bringup: "bring-up" };
async function list() { S.runs = await get("/api/runs"); rows(); }
function rows() {
  const w = $("where").value, q = $("search").value.toLowerCase(), out = [];
  let day = null;
  for (const r of S.runs || []) {
    if (w && r.where !== w || q && !`${r.date} ${r.test} ${r.name}`.toLowerCase().includes(q)) continue;
    if (r.date !== day) out.push(el("h3", {}, day = r.date));
    out.push(el("button", { type: "button", title: r.name, "aria-current": r.id === S.runId, onclick: () => openRun(r.id) }, el("span", {}, `${r.test}: ${r.name}`), WHERE[r.where] ? el("span", { class: "tag" + (r.where === "simulated" ? " sim" : "") }, WHERE[r.where]) : null));
  }
  $("rows").replaceChildren(...(out.length ? out : [el("p", { class: "soft" }, "No runs here yet.")]));
}
async function openRun(id) { S.runId = id; rows(); showRun($("run"), id, () => S.runId === id); }
async function showRun(host, id, still) {
  host.replaceChildren(el("div", { class: "empty" }, "Reading\u2026"));
  let r;
  try { r = await get("/api/run?id=" + encodeURIComponent(id)); } catch (e) { host.replaceChildren(el("div", { class: "msg bad" }, e.message)); return; }
  if (!still()) return;
  const file = f => `/api/file?id=${encodeURIComponent(id)}&name=${encodeURIComponent(f)}`, png = r.files.find(f => f.endsWith(".png"));
  const card = el("div", { class: "card" }, el("div", { class: "top" }, el("h2", {}, `${r.test}: ${r.name}`), el("span", { class: "tag" }, r.date), WHERE[r.where] ? el("span", { class: "tag" + (r.where === "simulated" ? " sim" : "") }, WHERE[r.where]) : null,
    r.status && r.status !== "done" ? el("span", { class: "tag" }, r.status) : null));
  const n = numbers(r.numbers); if (n) card.append(n);
  if (r.sample) card.append(el("div", { class: "msg" }, el("b", {}, "Sample"), el("div", { class: "lines" }, r.sample)));
  if (r.note) card.append(el("div", { class: "msg" }, r.note));
  for (const t of r.notes || []) card.append(el("div", { class: "msg" }, t));
  if (r.can.length) card.append(el("div", { class: "inline", style: "margin-top:12px" }, el("span", { class: "soft" }, "Analyse this run:"), ...r.can.map(k => el("button", { type: "button", onclick: () => { S.kind = k; S.picked = [id]; tab("analysis"); } }, KINDS[k].title))));
  const save = savePanel(id, r.formats, r.folder); if (save) card.append(save);
  if (r.settings) {
    const e = S.exps.find(e => e.key === r.experiment || e.title === String(r.title || "").replace("SIMULATED ", "")), known = e ? e.fields.filter(f => f.key in r.settings && applies(e.fields, r.settings, f)) : [];
    const rowsOf = e ? known.map(f => { const o = f.options.find(o => o[0] === r.settings[f.key]); return [f.label, o ? o[1] : `${r.settings[f.key]} ${f.unit}`]; })
      : Object.entries(r.settings).map(([k, v]) => [ANA[k] ? ANA[k][0] : k, `${v}${ANA[k] ? " " + ANA[k][2] : ""}`]);
    if (r.room_temperature) rowsOf.push(["Room", `${r.room_temperature.mean_c.toFixed(1)} \u00b0C`]);
    if (rowsOf.length) card.append(el("details", { style: "margin-top:10px" }, el("summary", {}, "Settings"), el("div", { class: "settings" }, ...rowsOf.map(([k, v]) => el("div", {}, el("span", {}, k + " "), v)))));
  }
  card.append(el("details", { style: "margin-top:6px" }, el("summary", {}, `Original files (${r.files.length})`), el("div", { class: "files", style: "margin-top:6px" }, ...r.files.map(f => el("a", { href: file(f) + "&save=1", download: f }, f)))));
  const plots = el("div", { class: "plots" });
  host.replaceChildren(card, ...(r.checks ? [checksTable(r.checks)] : []), plots);
  if (r.plots.length) Chart.all(plots, r.plots);
  if (png && r.where === "bringup") {
    const img = el("img", { alt: `Saved picture of ${r.name}`, src: file(png) });
    host.append(r.plots.length ? el("details", { class: "card" }, el("summary", {}, "Picture saved by the bring-up script"), img) : el("div", { class: "card" }, img));
  }
}

/* ---------------------------------------------------------------- analysis */
const KINDS = {
  t1t2: { title: "T1-T2 map", text: "Every combination of T1 and T2 in the sample. Needs a T1 run with two passes or more. Takes about 20 s.", fields: [] },
  gradient: { title: "Diffusion 1: gradient, from a known sample", text: "A diffusion run on water, or another sample whose D is known, gives the magnet's gradient and its spread. Never use a sample whose D you want to find.", fields: ["known", "temp_c", "known_d"] },
  diffusion: { title: "Diffusion 2: one coefficient D", text: "A diffusion run on any sample, read with a gradient measured before, gives one D for the whole sample.", fields: ["gradient", "temp_c"] },
  dt2: { title: "Diffusion 3: D-T2 map", text: "For samples with a range of D, such as oils: how much of the signal has which D and which T2. Takes about 20 s.", fields: ["gradient", "temp_c"] },
  stored: { title: "2D map of a saved dataset", text: "T1-T2, D-T2 or T2-T2 datasets saved by nmr_ad3.twod. D-T2 with pulsed gradients needs the gradient coils, which are not connected yet.", fields: [] },
};
const D_UNIT = "\u00d7 10\u207b\u2079 m\u00b2/s", KNOWN = [["water", "tap or pure water"], ["other", "another sample with a known D"]];
const ANA = { g: ["Gradient (median)", 2.32, "T/m"], g_err: ["Its error", 0.04, "T/m"], spread: ["Its spread (rms of ln G)", 0.71, ""], temp_c: ["Temperature", 20, "\u00b0C"], runs: ["Runs", "", ""],
  known: ["Known sample", "water", ""], known_d: ["Its D", 2, D_UNIT], gradient: ["Gradient", "", ""], gradient_from: ["Gradient from", "", ""] };
async function analysisPage() {
  if (!S.ana) S.ana = await get("/api/analysis");
  const a = S.ana, k = KINDS[S.kind], runs = a.runs[S.kind], kept = store.get("analysis") || {}, blocked = a.needs.includes(S.kind) && !a.maps;
  S.picked = S.picked.filter(id => runs.some(r => r.id === id));
  const values = Object.fromEntries(k.fields.map(f => [f, kept[f] ?? ANA[f][1]])), needs = k.fields.includes("gradient"), row = {};
  /* a real run is read with a real gradient, a simulated one with a simulated one */
  const known = () => a.gradients.filter(g => g.simulated === (runs.find(r => r.id === S.picked[0]) || {}).where?.startsWith("simulated"));
  if (needs) values.gradient = S.gradient || "";
  const ready = () => {
    const have = needs && S.picked.length ? known() : null, none = have && !have.length;
    go.disabled = blocked || !S.picked.length || S.working || none;
    if (row.known) { row.temp_c.hidden = values.known !== "water"; row.known_d.hidden = values.known !== "other"; }
    if (!needs) return;
    if (have && !have.some(g => g.id === values.gradient)) values.gradient = "";
    row.gradient.hidden = !have || none;
    row.gradient.querySelector("select").replaceChildren(el("option", { value: "" }, "the newest with the same pulses"), ...(have || []).map(g =>
      el("option", { value: g.id, selected: g.id === values.gradient }, `${g.g.toFixed(2)} \u00b1 ${g.g_err.toFixed(2)} T/m, ${g.name}, ${g.date.slice(0, 10)} (${g.known}` + (g.pulses ? `, 90\u00b0 ${show3(g.pulses[0])} \u00b5s)` : ")"))));
    missing.hidden = !none;
  };
  const show3 = q => String(+(+q).toPrecision(3)), missing = el("div", { class: "msg bad", hidden: true }, "\u2716 Measure the gradient first: on the Measure page, run Diffusion with 1, the gradient, on water or another sample whose D is known.");
  const field = f => {
    const id = "a-" + f, keep = ev => { values[f] = ev.target.value; if (f === "gradient") S.gradient = values[f]; else store.set("analysis", { ...(store.get("analysis") || {}), [f]: values[f] }); if (f === "known") ready(); };
    const pick = f === "known" || f === "gradient";
    return row[f] = el("div", { class: "field" + (pick ? " pick long" : "") }, el("label", { for: id }, ANA[f][0]), pick
      ? el("select", { id, onchange: keep }, ...(f === "known" ? KNOWN : []).map(([v, t]) => el("option", { value: v, selected: v === values[f] }, t)))
      : el("input", { id, type: "number", step: "any", value: values[f], oninput: keep }), pick ? null : el("span", { class: "unit" }, ANA[f][2]));
  };
  const go = el("button", { type: "submit", class: "primary" }, "Analyse");
  const list = el("div", { class: "choose", role: "group", "aria-label": "Runs" }, ...runs.map(r => el("label", {}, el("input", { type: S.kind === "stored" ? "radio" : "checkbox", name: "run", checked: S.picked.includes(r.id), onchange: ev => {
    S.picked = S.kind === "stored" ? [r.id] : ev.target.checked ? [...S.picked, r.id] : S.picked.filter(q => q !== r.id); ready();
  } }), el("span", {}, `${r.date}  ${r.name}`), WHERE[r.where] ? el("span", { class: "tag" + (r.where === "simulated" ? " sim" : "") }, WHERE[r.where]) : null)));
  $("ana").replaceChildren(
    el("label", { class: "field wide" }, el("span", {}, "Analysis"), el("select", { id: "ana-kind", onchange: ev => { S.kind = ev.target.value; analysisPage(); } }, ...Object.entries(KINDS).map(([q, v]) => el("option", { value: q, selected: q === S.kind }, v.title)))),
    el("p", { class: "soft" }, k.text),
    ...(blocked ? [el("div", { class: "msg warn" }, "\u26a0 2D maps need the MR Spin Dynamics package, which was not found. Set SPIN_DYNAMICS_SRC to its PythonSpinDynamics/src folder and start this program again (docs/Web_UI.md).")] : []),
    el("h3", {}, "Runs"), runs.length ? list : el("p", { class: "soft" }, "No saved run fits this analysis yet."),
    ...(S.kind === "stored" || !runs.length ? [] : [el("p", { class: "help" }, "Tick several only if they are the same measurement, continued: they are put together.")]),
    missing, ...k.fields.map(field),
    el("div", { class: "buttons" }, go), el("div", { id: "ana-say", "aria-live": "polite" }));
  $("ana").onsubmit = async ev => {
    ev.preventDefault(); S.working = true; ready(); S.anaShown = null; $("ana-say").replaceChildren(el("div", { class: "msg" }, "Working\u2026"));
    try { await post("/api/analyse", { kind: S.kind, runs: S.picked, values }); poll(); } catch (e) { S.working = false; ready(); $("ana-say").replaceChildren(); complain($("ana-say"), e); }
  };
  ready();
  if (!$("result").children.length) $("result").replaceChildren(el("div", { class: "empty" }, "Choose an analysis and a run. The result appears here and is saved with the other runs."));
}
function analysisState(a) {
  const key = a.state === "done" ? a.id : a.state + (a.message || "");
  if (a.state === "none" || S.anaShown === key) return;
  const first = S.anaShown === undefined;
  S.anaShown = key; S.working = a.state === "working";
  if (a.state === "working") return;
  if (S.at === "analysis") analysisPage();
  if (a.state === "failed") { if (!first && $("ana-say")) $("ana-say").replaceChildren(el("div", { class: "msg bad", role: "alert" }, "\u2716 " + a.message)); return; }
  const got = a.kind === "gradient" && a.record.spread;
  showRun($("result"), a.id, () => S.anaShown === key).then(() => {
    if (got) $("result").firstChild.append(el("div", { style: "margin-top:12px" }, el("button", { type: "button", onclick: () => {
      S.gradient = a.id; S.kind = "diffusion"; S.picked = []; analysisPage();
    } }, "Use this gradient for a sample")));
  });
  list();
}

/* ---------------------------------------------------------------- tuning the probe */
const STEPS = ["1. Move the cables", "2. Calibrate", "3. Tune", "4. Put the cables back"];
const LOADS = [["short", "Short", "Screw the SMA short on the RX cable's free end."], ["open", "Open", "Take it off again. Leave nothing on the end."], ["50", "50 \u03a9", "Screw the 50 \u03a9 load on the same end."]];
function tuning(t) {
  const first = !S.tuning; S.tuning = t;
  if (first) S.step = t.cables !== "tune" ? 0 : t.cal ? 2 : 1;
  const on = S.run && S.run.key === "s11" && S.run.state === "running", key = JSON.stringify([S.step, t.cables, t.measuring, t.error, t.loads, t.cal, S.inst.busy, on]);
  if (key === S.tuneKey) return;
  S.tuneKey = key;
  $("steps").replaceChildren(...STEPS.map((n, i) => el("button", { type: "button", "aria-current": i === S.step ? "step" : null, onclick: () => step(i) }, n)));
  const next = LOADS.find(([k]) => !t.loads[k] || t.loads[k].warning), now = t.measuring || (next ? next[0] : "50");
  let left, right;
  const say = el("div", {});
  if (S.step === 0) {
    right = Draw.cables("open");
    left = [el("h2", {}, "Move the cables"), el("ol", {}, ...["Switch the AFE's \u00b112 V off.", "Take the RX cable off the AFE and off the probe. One end goes on an SMA T.",
      "Take the W1 cable off the AFE and put it on the T. W1's jumper stays at 50 \u03a9.", "Take the CH1 cable off the AFE and put it on the T. Take the 50 \u03a9 feed-through off CH1.",
      "Leave the ribbon connected, and switch the \u00b112 V on again."].map(x => el("li", {}, x))),
      el("p", { class: "soft" }, "You need an SMA T, an SMA short, a 50 \u03a9 load and a non-metallic trimmer tool."), el("button", { type: "button", class: "primary", onclick: () => step(1) }, "Done, next")];
  } else if (S.step === 1) {
    right = Draw.cables(now);
    const c = S.calib = S.calib || { f_mhz: 17.46, span_mhz: 4 };
    left = [el("h2", {}, "Calibrate"), el("div", { class: "inline" }, el("label", { for: "cal-f" }, "Centre"), el("input", { id: "cal-f", type: "number", step: "any", value: c.f_mhz, oninput: ev => { c.f_mhz = ev.target.value; } }), "MHz",
      el("label", { for: "cal-s" }, "Span"), el("select", { id: "cal-s", onchange: ev => { c.span_mhz = ev.target.value; } }, ...t.spans.map(v => el("option", { value: v, selected: +c.span_mhz === v }, `${v} MHz`)))),
      el("div", { class: "loads" }, ...LOADS.map(([k, n, how]) => {
        const got = t.loads[k];
        return el("div", { class: k === now ? "now" : "" }, el("div", { class: "top" }, el("b", {}, n), got ? el("span", { class: "state " + (got.warning ? "warn" : "good") }, el("i", {}, got.warning ? "\u26a0" : "\u2714"), got.warning ? "check it" : "measured") : null,
          el("button", { type: "button", class: "push" + (k === now && !t.cal ? " primary" : ""), disabled: S.inst.busy, onclick: () => load(k, say) }, t.measuring === k ? "Measuring\u2026" : got ? "Again" : "Measure")),
          el("div", { class: "soft" }, how), got && got.warning ? el("div", { class: "msg warn" }, got.warning) : null);
      })), t.error ? el("div", { class: "msg bad" }, "\u2716 " + t.error) : null,
      t.cal ? el("div", { class: "msg" }, `\u2714 Calibrated at ${new Date(t.cal.at * 1000).toLocaleTimeString()}, ${t.cal.from_mhz.toFixed(2)} to ${t.cal.to_mhz.toFixed(2)} MHz.` + (t.cal.worst > 0.05 ? " The two sweeps differ: tighten the connectors and do it again." : "")) : null,
      el("div", { class: "buttons", style: "margin-top:8px" }, el("button", { type: "button", class: t.cal ? "primary" : "", disabled: !t.cal, onclick: () => step(2) }, "Next"))];
  } else if (S.step === 2) {
    right = Draw.cables("probe");
    const goal = S.goal = S.goal || { f_mhz: 17.46 };
    left = [el("h2", {}, "Tune"), el("ol", {}, el("li", {}, "Take the 50 \u03a9 load off and put the RX cable back on the probe."), el("li", {}, "Press Start and turn the trimmer marked TUNE until the dip is on the dashed line."), el("li", {}, "Take the tool away and look again: the tool itself moves the dip by about 100 kHz.")),
      el("div", { class: "inline" }, el("label", { for: "goal" }, "Target"), el("input", { id: "goal", type: "number", step: "any", value: goal.f_mhz, oninput: ev => { goal.f_mhz = ev.target.value; } }), "MHz",
        el("button", { type: "button", class: "primary", disabled: S.inst.busy || !t.cal, onclick: () => start({ experiment: "s11", values: goal }, say) }, "Start"), el("button", { type: "button", class: "stop", disabled: !on, onclick: stop }, "Stop")),
      t.cal ? null : el("div", { class: "msg warn" }, "\u26a0 Calibrate first (step 2)."),
      t.trimmer == null ? null : el("div", { class: "msg" }, el("label", { class: "inline" }, "Simulated trimmer", el("input", { type: "range", min: 0, max: 1, step: 0.01, value: t.trimmer, oninput: ev => post("/api/trimmer", { turn: +ev.target.value }) })), el("div", { class: "soft" }, "Right is more capacitance, and a lower dip.")),
      el("div", { class: "buttons", style: "margin-top:10px" }, el("button", { type: "button", onclick: () => step(3) }, "Tuned, next"))];
  } else {
    right = Draw.cables("normal");
    left = [el("h2", {}, "Put the cables back"), el("ol", {}, ...["Switch the AFE's \u00b112 V off.", "W1 cable: from the T back to the AFE's W1.", "CH1 cable: back to the AFE's CH1. Put the 50 \u03a9 feed-through back on CH1.", "RX cable: from the T back to the AFE's RX. The other end stays on the probe.", "Switch the \u00b112 V on again."].map(x => el("li", {}, x))),
      t.cables === "tune" ? el("div", { class: "msg warn" }, "\u26a0 Experiments stay locked until you say the cables are back.") : el("div", { class: "msg" }, "\u2714 The cables are set for measuring."),
      el("div", { class: "buttons", style: "margin-top:8px" }, el("button", { type: "button", class: "primary", disabled: t.cables !== "tune" || S.inst.busy, onclick: () => post("/api/cables").then(() => { poll(); check(); }, e => complain(say, e)) }, "The cables are back"))];
  }
  $("guide").replaceChildren(el("div", { class: "guide" + (on ? " solo" : "") }, el("div", {}, ...left.filter(Boolean), say), on ? "" : el("div", { class: "scroll" }, right)));
  $("tune-live").hidden = S.step !== 2;
}
function step(i) { S.step = i; tuning(S.tuning); Chart.redraw(); }
async function load(k, say) {
  let confirmed = false;
  if (S.inst.hardware) { if (!await sure("It plays a 0.1 V test signal through the cables. No other program may be using the AD3.")) return; confirmed = true; }
  try { await post("/api/load", { load: k, values: S.calib, confirmed }); poll(); check(); } catch (e) { complain(say, e); }
}
const stop = () => { $("stop").disabled = true; return post("/api/stop").then(poll, poll); };

/* ---------------------------------------------------------------- start */
const TABS = ["measure", "tune", "check", "analysis", "past"];
function tab(name) {
  S.at = name;
  for (const t of TABS) { $(t).hidden = t !== name; $("tab-" + t).setAttribute("aria-selected", t === name); }
  if (location.hash !== "#" + name) history.replaceState(null, "", "#" + name);
  if (name === "past" && !S.runId && S.runs && S.runs.length) openRun(S.runs[0].id);
  if (name === "analysis") { S.ana = null; analysisPage(); }
  Chart.redraw();
}
async function main() {
  for (const t of TABS) $("tab-" + t).onclick = () => tab(t);
  $("stop").onclick = stop; $("restart").onclick = restart;
  $("check-go").onclick = () => start({ experiment: "check", values: {} }, $("check-live"));
  $("experiment").onchange = ev => pickExperiment(ev.target.value);
  $("reset").onclick = () => { store.set("values-" + S.exp.key, {}); pickExperiment(S.exp.key); };
  $("sample").value = store.get("sample") || ""; $("sample").oninput = () => store.set("sample", $("sample").value);
  $("where").onchange = rows; $("search").oninput = rows;
  $("setup").onsubmit = ev => {
    ev.preventDefault();
    if (!$("start").disabled) start({ experiment: S.exp.key, values: S.values, name: $("name").value, note: $("note").value, plan: S.plan }, $("plan"));
  };
  $("confirm-yes").onclick = () => $("confirm").close("yes"); $("confirm-no").onclick = () => $("confirm").close("");
  try { const x = await get("/api/experiments"); S.exps = x.experiments; } catch { $("lost").hidden = false; setTimeout(main, 2000); return; }
  const menu = S.exps.filter(e => e.place === "measure");
  $("experiment").replaceChildren(...[...new Set(menu.map(e => e.group))].map(g => el("optgroup", { label: g }, ...menu.filter(e => e.group === g).map(e => el("option", { value: e.key }, e.title)))));
  pickExperiment(store.get("experiment"));
  await poll(); await list();
  tab(TABS.includes(location.hash.slice(1)) ? location.hash.slice(1) : "measure");
}
main();
