"use strict";
/* Draws what webui/views.py describes: points with error bars, lines, dashed marks, a heat map, a Smith chart. */

function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, "");
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  e.append(...kids.filter(k => k != null && k !== false));
  return e;
}

const Chart = (() => {
  const NS = "http://www.w3.org/2000/svg", H = 290, L = 58, R = 16, T = 12, B = 44;
  const color = { 1: "var(--s1)", 2: "var(--s2)", 3: "var(--s3)", fit: "var(--fit)", muted: "var(--muted)" };
  const svg = (tag, a, text) => {
    const e = document.createElementNS(NS, tag);
    for (const k in a) e.setAttribute(k, a[k]);
    if (text != null) e.textContent = text;
    return e;
  };
  const show = v => v == null ? "" : String(+(+v).toPrecision(5)).replace("-", "\u2212");

  function ticks(lo, hi, n) {
    const raw = (hi - lo) / n, p = 10 ** Math.floor(Math.log10(raw)), m = raw / p;
    const step = p * (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10), out = [];
    for (let k = Math.ceil(lo / step - 1e-9); k * step <= hi + step * 1e-9; k++) out.push(+(k * step).toPrecision(12));
    return out;
  }
  function logTicks(lo, hi, most = 8) {
    const all = [];
    for (let d = Math.floor(Math.log10(lo)); d <= Math.ceil(Math.log10(hi)); d++) for (const m of [1, 2, 5]) all.push(+(m * 10 ** d).toPrecision(3));
    const t = all.filter(v => v >= lo * 0.999 && v <= hi * 1.001);
    return t.length > most ? t.filter(v => /^[0.]*1[0.]*$/.test(String(v))) : t;
  }
  const scale = (lo, hi, a, b, log) => log
    ? v => a + (Math.log(v) - Math.log(lo)) / (Math.log(hi) - Math.log(lo)) * (b - a)
    : v => a + (v - lo) / (hi - lo) * (b - a);

  function range(p) {
    const xs = [], ys = [];
    for (const s of p.series) s.x.forEach((x, i) => {
      if (x == null || s.y[i] == null || (p.xlog && x <= 0)) return;
      const e = s.err && s.err[i] || 0;
      xs.push(x); ys.push(s.y[i] - e, s.y[i] + e);
    });
    if (!xs.length) return null;
    for (const v of p.vlines || []) xs.push(v.x);
    let [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    if (p.ylim) [y0, y1] = p.ylim;
    else {                                          /* zero stays in view when the data come near it */
      if (y0 > 0 && y0 < 0.6 * y1) y0 = 0;
      const pad = (y1 - y0 || Math.abs(y1) || 1) * 0.07;
      y1 += pad; if (y0 !== 0) y0 -= pad;
    }
    if (x0 === x1) { x0 -= Math.abs(x0) * 0.01 || 1; x1 += Math.abs(x1) * 0.01 || 1; }
    else if (p.xlog) { const f = (x1 / x0) ** 0.03; x0 /= f; x1 *= f; }
    else { const w = (x1 - x0) * 0.025; x0 -= w; x1 += w; }
    return [x0, x1, y0, y1];
  }

  function axes(g, W, X, Y, tx, ty, p, h = H) {
    for (const v of ty) {
      g.append(svg("line", { x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: v === 0 ? "var(--soft)" : "var(--grid)" }));
      g.append(svg("text", { x: L - 7, y: Y(v) + 4, "text-anchor": "end" }, show(v)));
    }
    let last = -99;
    for (const v of tx) {
      if (X(v) - last < 36) continue;
      last = X(v);
      g.append(svg("line", { x1: X(v), x2: X(v), y1: h - B, y2: h - B + 4, stroke: "var(--soft)" }));
      g.append(svg("text", { x: X(v), y: h - B + 17, "text-anchor": "middle" }, show(v)));
    }
    g.append(svg("text", { x: (L + W - R) / 2, y: h - 6, "text-anchor": "middle" }, p.xlabel));
    g.append(svg("text", { transform: `translate(13 ${(T + h - B) / 2}) rotate(-90)`, "text-anchor": "middle" }, p.ylabel));
  }

  function lines(box, p, W) {
    const r = range(p), g = svg("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": p.title });
    if (!r) { g.append(svg("text", { x: W / 2, y: H / 2, "text-anchor": "middle" }, "no data yet")); return g; }
    const X = scale(r[0], r[1], L, W - R, p.xlog), Y = scale(r[2], r[3], H - B, T);
    axes(g, W, X, Y, p.xlog ? logTicks(r[0], r[1]) : ticks(r[0], r[1], Math.max(3, W / 110)), ticks(r[2], r[3], 5), p);
    (p.vlines || []).forEach((v, i) => {
      const x = X(v.x), right = x > W * 0.7;
      g.append(svg("line", { x1: x, x2: x, y1: T, y2: H - B, stroke: "var(--soft)", "stroke-width": 1.5, "stroke-dasharray": "5 4" }));
      g.append(svg("text", { class: "ref", x: x + (right ? -6 : 6), y: H - B - 8 - 15 * i, "text-anchor": right ? "end" : "start" }, v.label));
    });
    const hits = [];
    for (const s of p.series) {
      const c = color[s.color], pts = s.x.map((x, i) => [x, s.y[i], s.err && s.err[i]]).filter(q => q[0] != null && q[1] != null && (!p.xlog || q[0] > 0));
      for (const q of pts) hits.push([X(q[0]), Y(q[1]), s, ...q]);
      if (s.kind === "line") {
        g.append(svg("path", { d: pts.map((q, i) => (i ? "L" : "M") + X(q[0]).toFixed(1) + " " + Y(q[1]).toFixed(1)).join(""), fill: "none", stroke: c, "stroke-width": 2, "stroke-linejoin": "round" }));
      } else {
        const big = pts.length < 60;
        if (big) for (const q of pts) if (q[2]) g.append(svg("line", { x1: X(q[0]), x2: X(q[0]), y1: Y(q[1] - q[2]), y2: Y(q[1] + q[2]), stroke: c, "stroke-width": 1.5 }));
        for (const q of pts) g.append(svg("circle", { cx: X(q[0]).toFixed(1), cy: Y(q[1]).toFixed(1), r: !big ? 2 : s.color === "muted" ? 7 : 4.5, fill: c, ...(big ? { stroke: "var(--surface)", "stroke-width": 1.5 } : {}) }));
      }
    }
    const ring = svg("circle", { r: 6, fill: "none", stroke: "var(--text)", "stroke-width": 1.5, visibility: "hidden" }), tip = el("div", { class: "tip", hidden: true });
    g.append(ring); box.append(tip);
    g.addEventListener("pointermove", ev => {
      const q = g.getBoundingClientRect(), mx = (ev.clientX - q.left) * W / q.width, my = (ev.clientY - q.top) * H / q.height;
      let best = null, d = 1600;
      for (const h of hits) { const e = (h[0] - mx) ** 2 + (h[1] - my) ** 2; if (e < d) { d = e; best = h; } }
      tip.hidden = !best; ring.setAttribute("visibility", best ? "visible" : "hidden");
      if (!best) return;
      ring.setAttribute("cx", best[0]); ring.setAttribute("cy", best[1]);
      tip.replaceChildren(el("b", {}, show(best[4]) + (best[5] ? " \u00b1 " + (+best[5]).toPrecision(2) : "")), el("div", { class: "soft" }, best[2].name), el("div", { class: "soft" }, p.xlabel.split(";")[0] + ": " + show(best[3])));
      place(tip, box, g, best[0] / W, best[1] / H);
    });
    g.addEventListener("pointerleave", () => { tip.hidden = true; ring.setAttribute("visibility", "hidden"); });
    return g;
  }
  function place(tip, box, g, fx, fy) {
    const b = box.getBoundingClientRect(), q = g.getBoundingClientRect(), x = q.left - b.left + fx * q.width;
    tip.style.left = Math.max(4, x + tip.offsetWidth + 20 > b.width ? x - tip.offsetWidth - 12 : x + 12) + "px";
    tip.style.top = Math.max(4, q.top - b.top + fy * q.height - 24) + "px";
  }

  /* How a map is looked at.  Shape and size hold for every map; the axes for every map with the same title, so samples can be compared. */
  const SHAPES = [["equal", "equal decades"], ["square", "square"], ["wide", "full width"]], SIZES = [["300", "small"], ["440", "medium"], ["640", "large"]];
  const look = (() => {
    let kept = {};
    try { kept = JSON.parse(localStorage.getItem("maps")) || {}; } catch { /* private window */ }
    return { shape: "equal", size: "440", ...kept, axes: { ...kept.axes } };
  })();
  const keep = () => { try { localStorage.setItem("maps", JSON.stringify(look)); } catch { /* private window */ } };

  /* The limits to draw and what is wrong with the ones asked for, which are then left alone. */
  function limits(v, grid, k) {
    const auto = [grid[0], grid.at(-1)], log = v[k + "log"] !== false, lo = v[k + 0] ?? auto[0], hi = v[k + 1] ?? auto[1];
    const bad = !(lo < hi) ? "the first limit must be below the second" : log && lo <= 0 ? "a logarithmic axis must start above 0" : "";
    return { log, lo: bad ? auto[0] : lo, hi: bad ? auto[1] : hi, bad };
  }
  /* For every pixel: which two grid points it lies between, and how far along (in the logarithm, as the grid is spaced). */
  function between(grid, n, at) {
    const out = [];
    for (let q = 0, i = 0; q < n; q++) {
      const v = at(q + 0.5);
      if (v < grid[0] * (1 - 1e-9) || v > grid.at(-1) * (1 + 1e-9)) { out.push(null); continue; }
      i = 0; while (i < grid.length - 2 && grid[i + 1] < v) i++;
      out.push([i, Math.max(0, Math.min(1, Math.log(v / grid[i]) / Math.log(grid[i + 1] / grid[i])))]);
    }
    return out;
  }
  const inverse = (a, n, flip) => q => { const f = flip ? 1 - q / n : q / n; return a.log ? a.lo * (a.hi / a.lo) ** f : a.lo + f * (a.hi - a.lo); };

  function heatView(box, p, W) {
    const v = look.axes[p.title] || {}, ax = limits(v, p.x, "x"), ay = limits(v, p.y, "y"), room = W - L - R, side = +look.size;
    const dx = Math.log10(ax.hi / ax.lo), dy = Math.log10(ay.hi / ay.lo);
    let pw = Math.min(side, room), ph = pw;                          /* square, also when a decade means nothing */
    if (look.shape === "wide") { pw = room; ph = side; }
    else if (look.shape === "equal" && ax.log && ay.log) { const k = Math.min(side / Math.max(dx, dy), room / dx); pw = Math.max(90, k * dx); ph = Math.max(90, k * dy); }
    pw = Math.round(pw); ph = Math.round(ph);
    const w = L + pw + R, h = T + ph + B, g = svg("svg", { viewBox: `0 0 ${w} ${h}`, width: w, height: h, class: "map", role: "img", "aria-label": p.title });
    const X = scale(ax.lo, ax.hi, L, L + pw, ax.log), Y = scale(ay.lo, ay.hi, T + ph, T, ay.log);
    const c = document.createElement("canvas"); c.width = pw; c.height = ph;
    const ctx = c.getContext("2d"), im = ctx.createImageData(pw, ph), dark = matchMedia("(prefers-color-scheme: dark)").matches;
    const stops = dark ? [[25, 25, 25], [28, 84, 148], [205, 228, 253]] : [[255, 255, 255], [90, 160, 235], [14, 61, 126]];
    const cols = between(p.x, pw, inverse(ax, pw)), rows = between(p.y, ph, inverse(ay, ph, true));
    rows.forEach((r, j) => r && cols.forEach((q, i) => {
      if (!q) return;
      const a = p.z[r[0]], b = p.z[r[0] + 1], z = (a[q[0]] * (1 - q[1]) + a[q[0] + 1] * q[1]) * (1 - r[1]) + (b[q[0]] * (1 - q[1]) + b[q[0] + 1] * q[1]) * r[1];
      const u = Math.max(0, Math.min(1, z)) * 2, k = u < 1 ? 0 : 1, o = 4 * (j * pw + i);
      for (let s = 0; s < 3; s++) im.data[o + s] = stops[k][s] + (stops[k + 1][s] - stops[k][s]) * (u - k);
      im.data[o + 3] = 255;
    }));
    ctx.putImageData(im, 0, 0);
    g.append(svg("rect", { x: L, y: T, width: pw, height: ph, fill: "var(--page)" }), svg("image", { href: c.toDataURL(), x: L, y: T, width: pw, height: ph }));
    const marksOn = (a, most) => { const t = a.log ? logTicks(a.lo, a.hi, most) : []; return t.length > 1 ? t : ticks(a.lo, a.hi, Math.min(5, most)); };
    axes(g, w, X, Y, marksOn(ax, pw / 40), marksOn(ay, ph / 24), p, h);
    g.append(svg("rect", { x: L, y: T, width: pw, height: ph, fill: "none", stroke: "var(--line)" }));
    if (!cols.some(q => q) || !rows.some(q => q)) g.append(svg("text", { class: "ref", x: L + pw / 2, y: T + ph / 2, "text-anchor": "middle" }, "the map lies outside these axes"));
    for (const m of p.marks) {
      if (m.x < ax.lo || m.x > ax.hi || m.y < ay.lo || m.y > ay.hi) continue;
      const x = X(m.x), y = Y(m.y), left = x > L + pw * 0.55, low = y > T + ph - 26;
      g.append(svg("path", { d: `M${x - 7} ${y}h14M${x} ${y - 7}v14`, stroke: "var(--s2)", "stroke-width": 2 }));
      g.append(svg("text", { class: "ref", x: x + (left ? -10 : 10), y: y + (low ? -10 : 18), "text-anchor": left ? "end" : "start" }, m.label));
    }
    const tip = el("div", { class: "tip", hidden: true });
    g.addEventListener("pointermove", ev => {
      const q = g.getBoundingClientRect(), i = Math.floor((ev.clientX - q.left) * w / q.width - L), j = Math.floor((ev.clientY - q.top) * h / q.height - T), a = cols[i], b = rows[j];
      tip.hidden = !a || !b;
      if (tip.hidden) return;
      const m = a[0] + Math.round(a[1]), n = b[0] + Math.round(b[1]);
      tip.replaceChildren(el("b", {}, Math.round(p.z[n][m] * 100) + " % of the peak"), el("div", { class: "soft" }, `${p.xlabel}: ${show((+p.x[m]).toPrecision(3))}`), el("div", { class: "soft" }, `${p.ylabel}: ${show((+p.y[n]).toPrecision(3))}`));
      place(tip, box, g, (ev.clientX - q.left) / q.width, (ev.clientY - q.top) / q.height);
    });
    g.addEventListener("pointerleave", () => { tip.hidden = true; });
    box.replaceChildren(g, tip, ...[[p.xlabel, ax], [p.ylabel, ay]].filter(q => q[1].bad).map(q => el("div", { class: "msg bad", role: "alert" }, `\u2716 ${q[0]}: ${q[1].bad}. Its full range is shown instead.`)));
    const off = (a, v) => v < a.lo * 0.999 || v > a.hi * 1.001;
    if (p.z.some((r, j) => r.some((z, i) => z > 0.05 && (off(ax, p.x[i]) || off(ay, p.y[j]))))) box.append(el("div", { class: "soft" }, "Part of the signal lies outside these axes. Press Whole map to see all of it."));
    const past = (a, q) => a.lo < q[0] * 0.99 || a.hi > q.at(-1) * 1.01, span = (q, t) => `${t} ${show((+q[0]).toPrecision(3))} to ${show((+q.at(-1)).toPrecision(3))}`;
    const out = [past(ax, p.x) && span(p.x, p.xlabel), past(ay, p.y) && span(p.y, p.ylabel)].filter(q => q);
    if (out.length) box.append(el("div", { class: "soft" }, `The map was calculated for ${out.join(" and ")}. Beyond that it is left empty.`));
  }

  /* The controls stay as they are while the picture under them is drawn again, so typing is not interrupted. */
  function heat(p, W) {
    const view = el("div", { class: "mapview" }), again = () => { keep(); heatView(view, p, W); }, fields = [];
    const choose = (name, list, now, set) => el("select", { "aria-label": name, onchange: ev => { set(ev.target.value); again(); } }, ...list.map(([k, t]) => el("option", { value: k, selected: k === now }, t)));
    const mine = () => look.axes[p.title] = look.axes[p.title] || {};
    const shown = () => fields.forEach(f => f());
    const axis = (k, label, grid) => {
      const box = n => {
        const e = el("input", { type: "number", step: "any", "aria-label": `${label}, ${n ? "to" : "from"}`, onchange: () => { if (e.value === "") delete mine()[k + n]; else mine()[k + n] = +e.value; again(); shown(); } });
        fields.push(() => { e.value = (look.axes[p.title] || {})[k + n] ?? +(+(n ? grid.at(-1) : grid[0])).toPrecision(3); });
        return e;
      };
      const kind = choose(label + ", scale", [["log", "log"], ["lin", "linear"]], "log", v => { mine()[k + "log"] = v === "log"; });
      fields.push(() => { kind.value = (look.axes[p.title] || {})[k + "log"] === false ? "lin" : "log"; });
      return el("div", { class: "inline" }, el("span", {}, label), box(0), "to", box(1), kind);
    };
    const bar = el("div", { class: "mapbar" },
      el("div", { class: "inline" }, el("span", {}, "Shape"), choose("Shape", SHAPES, look.shape, v => { look.shape = v; }), choose("Size", SIZES, look.size, v => { look.size = v; })),
      axis("x", p.xlabel, p.x), axis("y", p.ylabel, p.y),
      el("button", { type: "button", title: "Whole map, logarithmic axes", onclick: () => { delete look.axes[p.title]; again(); shown(); } }, "Whole map"));
    shown(); heatView(view, p, W);
    return [bar, view];
  }

  function smith(box, p, W) {
    const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": p.title }), r = H / 2 - 16, cx = W / 2, cy = H / 2;
    const id = "clip-" + p.id, clip = svg("clipPath", { id });
    clip.append(svg("circle", { cx, cy, r })); g.append(clip);
    const net = svg("g", { "clip-path": `url(#${id})`, fill: "none", stroke: "var(--line)" });
    for (const z of [0.2, 0.5, 1, 2, 5]) {                       /* constant resistance, then constant reactance */
      net.append(svg("circle", { cx: cx + r * z / (1 + z), cy, r: r / (1 + z) }));
      for (const q of [1, -1]) net.append(svg("circle", { cx: cx + r, cy: cy - q * r / z, r: r / z }));
    }
    g.append(net, svg("circle", { cx, cy, r, fill: "none", stroke: "var(--soft)" }), svg("path", { d: `M${cx - r} ${cy}H${cx + r}`, stroke: "var(--line)" }));
    const pts = p.re.map((x, i) => [cx + r * x, cy - r * p.im[i], p.f[i]]);
    g.append(svg("path", { d: pts.map((q, i) => (i ? "L" : "M") + q[0].toFixed(1) + " " + q[1].toFixed(1)).join(""), fill: "none", stroke: "var(--s1)", "stroke-width": 2 }));
    const mx = cx + r * p.mark.re, my = cy - r * p.mark.im, left = mx > cx;
    g.append(svg("circle", { cx: mx, cy: my, r: 6, fill: "var(--s2)", stroke: "var(--surface)", "stroke-width": 2 }), svg("text", { class: "ref", x: mx + (left ? -11 : 11), y: my - 9, "text-anchor": left ? "end" : "start" }, `${p.mark.f.toFixed(2)} MHz`));
    g.append(svg("circle", { cx, cy, r: 3, fill: "var(--soft)" }));
    const tip = el("div", { class: "tip", hidden: true }); box.append(tip);
    g.addEventListener("pointermove", ev => {
      const q = g.getBoundingClientRect(), x = (ev.clientX - q.left) * W / q.width, y = (ev.clientY - q.top) * H / q.height;
      let best = 0, d = 1e9; pts.forEach((t, i) => { const e = (t[0] - x) ** 2 + (t[1] - y) ** 2; if (e < d) { d = e; best = i; } });
      tip.hidden = d > 1600; if (tip.hidden) return;
      const a = p.re[best], b = p.im[best], n = (1 - a) ** 2 + b * b, R = 50 * (1 - a * a - b * b) / n, Q = 100 * b / n;
      tip.replaceChildren(el("b", {}, `${R.toFixed(0)} ${Q < 0 ? "\u2212" : "+"} j${Math.abs(Q).toFixed(0)} \u03a9`), el("div", { class: "soft" }, `${p.f[best].toFixed(3)} MHz`));
      place(tip, box, g, pts[best][0] / W, pts[best][1] / H);
    });
    g.addEventListener("pointerleave", () => { tip.hidden = true; });
    return g;
  }

  function table(p) {
    const box = el("div", { class: "table", tabindex: 0 });
    for (const s of p.series) box.append(el("table", {}, el("tr", {}, el("th", {}, p.xlabel), el("th", {}, s.name), s.err ? el("th", {}, "error") : null),
      ...s.x.map((x, i) => el("tr", {}, el("td", {}, show(x)), el("td", {}, show(s.y[i])), s.err ? el("td", {}, show(s.err[i])) : null))));
    return box;
  }

  const asTable = new Set();
  function draw(box, p) {
    const W = Math.max(300, box.clientWidth - 26), flat = p.kind !== "heat" && p.kind !== "smith", on = asTable.has(p.id) && flat;
    box.replaceChildren(el("div", { class: "top" }, el("h3", {}, p.title), !flat ? null
      : el("button", { class: "push", type: "button", "aria-pressed": on, onclick: () => { on ? asTable.delete(p.id) : asTable.add(p.id); draw(box, p); } }, on ? "Plot" : "Table")));
    box.append(...on ? [table(p)] : p.kind === "heat" ? heat(p, W) : [ p.kind === "smith" ? smith(box, p, W) : lines(box, p, W)]);
    if (!on && p.series && p.series.length > 1) box.append(el("div", { class: "legend" }, ...p.series.map(s =>
      el("span", {}, el("i", s.kind === "line" ? { style: "border-color:" + color[s.color] } : { class: "p", style: "background:" + color[s.color] }), s.name))));
    if (p.note) box.append(el("div", { class: "soft" }, p.note));
  }

  /* Keeps one box per plot, so a live update does not make the page jump. */
  function all(host, plots) {
    const ids = plots.map(p => p.id).join();
    if (host.dataset.ids !== ids) {
      host.dataset.ids = ids;
      host.classList.toggle("two", plots.length === 2);
      host.replaceChildren(...plots.map((p, i) => el("div", { class: "plot" + (i === 0 && plots.length !== 2 ? " first" : "") })));
    }
    host._plots = plots;
    plots.forEach((p, i) => draw(host.children[i], p));
  }
  let timer;
  const redraw = () => { clearTimeout(timer); timer = setTimeout(() => document.querySelectorAll(".plots").forEach(h => h._plots && h.offsetWidth && all(h, h._plots)), 120); };
  addEventListener("resize", redraw);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", redraw);
  return { all, redraw };
})();
