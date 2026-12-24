"use strict";
const $ = id => document.getElementById(id);
const S = { exps: [], maps: false, exp: null, values: {}, seen: -1, run: null, inst: null, ok: false, runId: null, offset: 0, endShown: null };

async function get(path) { const r = await fetch(path); const j = await r.json(); if (!r.ok) throw new Error(j.error); return j; }
async function post(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-NMR-UI": "1" }, body: JSON.stringify(body || {}) });
  const j = await r.json(); if (!r.ok) throw new Error(j.error); return j;
}
const clock = s => { s = Math.max(0, Math.round(s)); return s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${Math.floor(s / 3600)} h ${Math.floor(s % 3600 / 60)} min`; };
const store = { get(k) { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } }, set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private window */ } } };

/* ---------------------------------------------------------------- the form */
function pickExperiment(key) {
  S.exp = S.exps.find(e => e.key === key) || S.exps[0];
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
    if (f.help) input.setAttribute("aria-describedby", id + "-help");
    const row = el("div", { class: "field" + (f.options.length ? " pick" : "") }, el("label", { for: id }, f.label), input,
      f.options.length ? null : el("span", { class: "unit" }, f.unit), f.help ? el("span", { class: "help", id: id + "-help" }, f.help) : null);
    row.dataset.key = f.key;
    boxes[f.more].append(row);
  }
  $("more").hidden = !boxes.true.children.length;
  visible(); check();
}
function visible() {
  for (const f of S.exp.fields) if (f.when) document.querySelector(`[data-key="${f.key}"]`).hidden = S.values[f.when[0]] !== f.when[1];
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
  if (S.ok) out.push(el("div", { class: "time" }, "Takes about ", el("b", {}, clock(c.seconds)), `: ${c.scans} scans` + (c.points > 1 ? ` over ${c.points} points` : "")));
  for (const p of c.problems) out.push(el("div", { class: "msg bad" }, "\u2716 " + p));
  if (c.warnings.length) out.push(el("details", {}, el("summary", {}, `${c.warnings.length} remark${c.warnings.length > 1 ? "s" : ""}`), ...c.warnings.map(w => el("div", { class: "msg warn" }, "\u26a0 " + w))));
  $("plan").replaceChildren(...out);
  buttons();
}
function buttons() { $("start").disabled = !S.ok || !S.inst || S.inst.busy; }

async function start(confirmed) {
  try {
    await post("/api/start", { experiment: S.exp.key, values: S.values, name: $("name").value, note: $("note").value, confirmed });
    poll();
  } catch (e) { $("plan").append(el("div", { class: "msg bad", role: "alert" }, "\u2716 " + e.message)); }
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
  const st = i.busy ? ["on", i.stopping ? "stopping" : "running: " + i.job] : i.state === "error" ? ["bad", "problem"] : i.safe === true ? ["good", "safe, not transmitting"] : ["", "not checked yet"];
  const parts = [el("span", {}, el("i", { class: "dot " + st[0] }), st[1])];
  if (i.vplus_v != null) parts.push(el("span", { title: "Read at " + new Date(i.at * 1000).toLocaleTimeString() + ". The supplies are on only during a run." }, el("span", { class: "k" }, i.busy ? "Supplies " : "Supplies, last read "), volts(i.vplus_v) + " / " + volts(i.vminus_v)));
  parts.push(el("span", {}, el("span", { class: "k" }, "Room "), i.room ? `${i.room.temperature_c.toFixed(1)} \u00b0C` + (i.room.age_s > 120 ? ` (${clock(i.room.age_s)} ago)` : "") : "no sensor heard"));
  const key = JSON.stringify([st, i.vplus_v, i.vminus_v, i.at, i.room && [i.room.temperature_c, Math.round(i.room.age_s / 60)], i.busy, i.message]);
  if (key !== S.statusKey) {
    S.statusKey = key;
    $("status").replaceChildren(...parts, el("button", { type: "button", disabled: i.busy, title: i.hardware ? "Opens the AD3, reads it and closes it. Nothing is transmitted." : "Reads the simulated instrument", onclick: () => post("/api/instrument").then(poll, poll) }, "Check"));
  }
  buttons();
}

/* ---------------------------------------------------------------- the live run */
function numbers(list) {
  return list && list.length ? el("div", { class: "numbers" }, ...list.map(n => el("div", { class: n.main ? "main" : "", title: n.help || null }, el("span", {}, n.label), el("b", {}, (n.text + " " + n.unit).trim())))) : null;
}
function live() {
  const r = S.run, host = $("live"), trouble = S.inst && S.inst.state === "error" ? S.inst.message : "";
  if (!r || r.state === "none") {
    host.replaceChildren(...(trouble ? [el("div", { class: "msg bad", role: "alert" }, "\u2716 " + trouble)] : []), el("div", { class: "empty" }, "Choose an experiment and press Start. The plots appear here as the scans come in."));
    return;
  }
  if (!host.querySelector(".plots")) host.replaceChildren(el("div", { class: "card", id: "head" }), el("div", { class: "plots" }));
  const on = r.state === "running", gone = (on ? Date.now() / 1000 + S.offset : r.ended) - r.started;
  const fast = S.inst.speed, share = r.scans ? Math.min(1, r.scans_done / r.scans) : 0;
  const left = !on || !r.scans_done ? null : gone / r.scans_done * Math.max(0, r.scans - r.scans_done);
  const word = { running: S.inst.stopping ? "Stopping" : "Running", done: "Done", stopped: "Stopped", failed: "Failed" }[r.state];
  const head = [el("div", { class: "top" }, el("h2", {}, r.title), el("span", { class: "tag" }, word), r.simulated ? el("span", { class: "tag sim" }, "simulated") : null,
    on ? el("button", { type: "button", class: "stop push", disabled: S.inst.stopping, onclick: ev => { ev.target.disabled = true; post("/api/stop").then(poll, poll); } }, "Stop")
      : r.id ? el("button", { type: "button", class: "push", onclick: () => { openRun(r.id); tab("past"); } }, "Open saved run") : null)];
  if (on) head.push(el("div", { class: "bar", role: "progressbar", "aria-valuenow": Math.round(share * 100), "aria-valuemin": 0, "aria-valuemax": 100 }, el("i", { style: `width:${share * 100}%` })),
    el("div", { class: "soft" }, `scan ${Math.min(r.scans_done + 1, Math.max(r.scans, r.scans_done))} of ${r.scans}, ${clock(gone)} so far, ` + (left == null ? `about ${clock(fast ? r.seconds / fast : r.seconds)} in all` : `about ${clock(left)} left`)));
  if (r.message) head.push(el("div", { class: "msg " + (r.state === "failed" ? "bad" : "warn"), role: "alert" }, r.message));
  head.push(numbers(r.numbers));
  for (const n of r.notes) head.push(el("div", { class: "msg" }, n));
  if (r.files.length) head.push(el("div", { class: "soft", style: "margin-top:8px" }, "Saved: " + r.files.join(", ")));
  $("head").replaceChildren(...head.filter(Boolean));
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
    instrument(s.instrument);
    const fresh = !s.run.unchanged;
    if (fresh) { S.run = s.run; S.seen = s.run.version; }
    live();
    if (fresh && S.run.state !== "none") {
      Chart.all($("live").querySelector(".plots"), S.run.plots);
      if (S.run.state !== "running" && S.endShown !== S.run.version) { S.endShown = S.run.version; list(); }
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
async function openRun(id) {
  S.runId = id; rows();
  const host = $("run");
  host.replaceChildren(el("div", { class: "empty" }, "Reading\u2026"));
  let r;
  try { r = await get("/api/run?id=" + encodeURIComponent(id)); } catch (e) { host.replaceChildren(el("div", { class: "msg bad" }, e.message)); return; }
  if (S.runId !== id) return;
  const file = f => `/api/file?id=${encodeURIComponent(id)}&name=${encodeURIComponent(f)}`, png = r.files.find(f => f.endsWith(".png"));
  const card = el("div", { class: "card" }, el("div", { class: "top" }, el("h2", {}, `${r.test}: ${r.name}`), el("span", { class: "tag" }, r.date), WHERE[r.where] ? el("span", { class: "tag" + (r.where === "simulated" ? " sim" : "") }, WHERE[r.where]) : null,
    r.status && r.status !== "done" ? el("span", { class: "tag" }, r.status) : null));
  const n = numbers(r.numbers); if (n) card.append(n);
  if (r.note) card.append(el("div", { class: "msg" }, r.note));
  for (const t of r.notes || []) card.append(el("div", { class: "msg" }, t));
  if (r.settings) {
    const e = S.exps.find(e => e.key === r.experiment || e.title === String(r.title || "").replace("SIMULATED ", "")), fs = e ? e.fields.filter(f => !f.when || r.settings[f.when[0]] === f.when[1]) : [];
    card.append(el("details", { style: "margin-top:10px" }, el("summary", {}, "Settings"), el("div", { class: "settings" }, ...fs.map(f => {
      const o = f.options.find(o => o[0] === r.settings[f.key]); return el("div", {}, el("span", {}, f.label + " "), o ? o[1] : `${r.settings[f.key]} ${f.unit}`);
    }), r.room_temperature ? el("div", {}, el("span", {}, "Room "), `${r.room_temperature.mean_c.toFixed(1)} \u00b0C`) : null)));
  }
  card.append(el("div", { class: "files", style: "margin-top:10px" }, el("span", { class: "soft" }, "Download"), ...r.files.map(f => el("a", { href: file(f) + "&save=1", download: f }, f))));
  const plots = el("div", { class: "plots" }), extra = el("div", { class: "plots" });
  host.replaceChildren(card, plots);
  if (r.mappable) {
    const line = el("div", { class: "card" }), go = el("button", { type: "button", onclick: () => map(id, line, extra, true) }, "Make the T1-T2 map");
    line.append(S.maps ? go : el("span", { class: "soft" }, "A T1-T2 map of this run needs the MR Spin Dynamics package (see docs/Web_UI.md)."));
    host.append(line, extra);
    if (S.maps) map(id, line, extra, false);
  }
  if (r.plots.length) Chart.all(plots, r.plots);
  if (png && r.where === "bringup") {
    const img = el("img", { alt: `Saved picture of ${r.name}`, src: file(png) });
    host.append(r.plots.length ? el("details", { class: "card" }, el("summary", {}, "Picture saved by the bring-up script"), img) : el("div", { class: "card" }, img));
  }
}
async function map(id, line, host, begin) {
  if (begin) { try { await post("/api/map", { id }); } catch (e) { line.replaceChildren(e.message); return; } }
  const m = await get("/api/map?id=" + encodeURIComponent(id));
  if (S.runId !== id) return;
  if (m.state === "working") { line.replaceChildren("Working out the T1-T2 map\u2026"); setTimeout(() => map(id, line, host, false), 700); }
  else if (m.state === "failed") line.replaceChildren(el("div", { class: "msg bad" }, "No map: " + m.message));
  else if (m.state === "done") { line.replaceChildren(el("h3", {}, "T1-T2 map"), numbers(m.numbers), ...m.notes.map(t => el("div", { class: "msg" }, t))); Chart.all(host, m.plots); }
}

/* ---------------------------------------------------------------- start */
function tab(name) {
  for (const t of ["measure", "past"]) { $(t).hidden = t !== name; $("tab-" + t).setAttribute("aria-selected", t === name); }
  if (location.hash !== "#" + name) history.replaceState(null, "", "#" + name);
  if (name === "past" && !S.runId && S.runs && S.runs.length) openRun(S.runs[0].id);
  Chart.redraw();
}
async function main() {
  $("tab-measure").onclick = () => tab("measure"); $("tab-past").onclick = () => tab("past");
  $("experiment").onchange = ev => pickExperiment(ev.target.value);
  $("reset").onclick = () => { store.set("values-" + S.exp.key, {}); pickExperiment(S.exp.key); };
  $("where").onchange = rows; $("search").oninput = rows;
  $("setup").onsubmit = ev => {
    ev.preventDefault();
    if ($("start").disabled) return;
    if (!S.inst.hardware) return void start(false);
    $("confirm-text").textContent = `${S.exp.title}: ${S.plan.scans} scans, about ${clock(S.plan.seconds)}. It transmits into the probe. No other program may be using the AD3.`;
    $("confirm").showModal();
  };
  $("confirm-yes").onclick = () => { $("confirm").close(); start(true); }; $("confirm-no").onclick = () => $("confirm").close();
  try { const x = await get("/api/experiments"); S.exps = x.experiments; S.maps = x.maps; } catch { $("lost").hidden = false; setTimeout(main, 2000); return; }
  $("experiment").replaceChildren(...S.exps.map(e => el("option", { value: e.key }, e.title)));
  pickExperiment(store.get("experiment"));
  await poll(); await list();
  tab(location.hash === "#past" ? "past" : "measure");
}
main();
