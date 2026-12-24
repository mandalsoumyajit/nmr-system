"use strict";
/* The two line drawings: the pulse sequence (from webui/sequence.py) and the cables of the tuning measurement. */

const Draw = (() => {
  const NS = "http://www.w3.org/2000/svg";
  const s = (tag, a, text) => { const e = document.createElementNS(NS, tag); for (const k in a || {}) e.setAttribute(k, a[k]); if (text != null) e.textContent = text; return e; };
  const label = (x, y, t, c = "", anchor = "middle") => s("text", { x, y, class: c, "text-anchor": anchor }, t);

  /* ---- the sequence.  Not to scale: a pulse, a gap, an echo and a loop each have their own width */
  const RF = 74, RX = 142, WIDE = { pulse: 30, echo: 54 };
  const letters = t => t.length * 6.4;
  function width(i) {
    if (i.k === "loop") return i.items.reduce((w, q) => w + width(q), 34);
    if (i.k === "pulse") return Math.max(WIDE.pulse, letters(i.sub) - 14);
    return i.k === "gap" ? Math.max(46, letters(i.label) + 14, letters(i.sub) + 10) : WIDE.echo;
  }
  function item(g, i, x) {
    const w = width(i), mid = x + w / 2;
    if (i.k === "pulse") {
      const h = i.tall ? 46 : 28, half = i.tall ? 8 : 6;
      g.append(s("rect", { x: mid - half, y: RF - h, width: 2 * half, height: h, rx: 1.5, class: i.swept ? "swept" : "rf" }));
      g.append(label(mid, RF - h - 6, i.label, "strong"));
      g.append(label(mid, RF + 16, i.sub, i.swept ? "hot" : ""));
      if (i.phase) g.append(label(mid, RF + 31, i.phase));
    } else if (i.k === "gap") {
      if (i.label) {
        const c = i.swept ? "arrow hot" : "arrow";
        g.append(s("path", { d: `M${x + 5} ${RF - 9}H${x + w - 5}m-4 -3l4 3l-4 3M${x + 9} ${RF - 12}l-4 3l4 3`, class: c }));
        g.append(label(mid, RF - 15, i.label, i.swept ? "hot" : ""));
      }
      if (i.sub) g.append(label(mid, i.label ? RF + 16 : RF - 10, i.sub, i.swept ? "hot" : ""));
    } else if (i.k === "echo") {
      let d = "";
      for (let k = 0; k <= 60; k++) { const u = k / 30 - 1; d += `${k ? "L" : "M"}${(x + 4 + k * (w - 8) / 60).toFixed(1)} ${(RF - 16 * Math.exp(-6 * u * u) * Math.cos(16 * u)).toFixed(1)}`; }
      g.append(s("path", { d, class: "echo" }), label(mid, RF - 24, i.label));
      g.append(s("rect", { x: x + 9, y: RX - 15, width: w - 18, height: 15, class: "adc" }));
    } else {
      const top = 8, b = RX + 8, r = x + w;
      g.append(s("path", { d: `M${x + 11} ${top}h-7V${b}h7M${r - 11} ${top}h7V${b}h-7`, class: "bracket" }));
      g.append(label(r + 1, b + 12, "\u00d7 " + i.n, "strong count", "start"));
      let at = x + 17;
      for (const q of i.items) at = item(g, q, at);
    }
    return x + w;
  }
  function sequence(d) {
    const x0 = 62, inner = d.items.reduce((w, i) => w + width(i) + (i.k === "loop" ? 26 : 0), 0), W = x0 + inner + 24;
    const g = s("svg", { viewBox: `0 0 ${W} 182`, width: W, height: 182, class: "sequence", role: "img", "aria-label": "Pulse sequence, not to scale" });
    g.append(label(4, RF + 4, "RF pulses", "", "start"), label(4, RX - 3, "Receive", "", "start"));
    g.append(s("path", { d: `M${x0} ${RF}H${W - 8}M${x0} ${RX}H${W - 8}`, class: "base" }));
    let x = x0 + 4;
    for (const i of d.items) x = item(g, i, x) + (i.k === "loop" ? 26 : 0);
    const text = d.repeat.join(" \u00d7 ");
    const box = el("div", { class: "card" }, el("div", { class: "top" }, el("h3", {}, "Sequence"), el("span", { class: "soft" }, `all of it \u00d7 ${text}`)),
      el("div", { class: "scroll", tabindex: 0 }, g),
      el("div", { class: "soft" }, `Not to scale. tE = ${d.te}. Frequency: ${d.frequency}. Square brackets repeat what is inside.`));
    if (d.phases.length) box.append(el("details", {}, el("summary", {}, `Phase cycle: ${d.phases.length} scan${d.phases.length > 1 ? "s" : ""}`), el("table", { class: "phases" },
      el("tr", {}, ...["scan", "\u03c61 (90\u00b0)", "\u03c62 (180\u00b0)", "receiver"].map(t => el("th", {}, t))), ...d.phases.map((p, k) => el("tr", {}, el("td", {}, k + 1), ...p.map(t => el("td", {}, t)))))));
    return box;
  }

  /* ---- the cables.  what: "short", "open", "50", "probe" (on the tuning T), or "normal" */
  function cables(what) {
    const t = what !== "normal", g = s("svg", { viewBox: "0 0 800 372", class: "cables", role: "img", "aria-label": t ? "Cables for tuning, with " + what + " on the tuning T" : "Cables for measuring" });
    const box = (x, y, w, h, name, sub) => g.append(s("rect", { x, y, width: w, height: h, rx: 10, class: "unit" }), label(x + w / 2, y + 24, name, "strong"), ...(sub ? [label(x + w / 2, y + 41, sub)] : []));
    const port = (x, y, name, side, empty) => g.append(s("circle", { cx: x, cy: y, r: 6, class: empty ? "port empty" : "port" }), label(x + (side === "l" ? 13 : -13), y + 4, name + (empty ? " (empty)" : ""), "", side === "l" ? "start" : "end"));
    const wire = (d, c) => g.append(s("path", { d, class: "wire " + c }));
    /* wires first, so that the boxes and ports lie on top */
    wire("M150 108H310", "flat"); wire("M470 86H630", "tx"); wire("M470 180H630", "flat");
    if (t) {
      wire("M150 190C230 190 250 290 382 290", "w1"); wire("M150 236C200 236 200 352 330 352C385 352 400 345 400 308", "ch1");
      if (what === "probe") wire("M418 290C560 290 540 133 630 133", "rx"); else wire("M418 290H548", "rx");
    } else { wire("M150 190C230 190 230 143 310 143", "w1"); wire("M150 236C250 236 230 180 310 180", "ch1"); wire("M470 133H630", "rx"); }
    box(20, 40, 130, 230, "AD3", "with adapter"); box(310, 40, 160, 170, "AFE board"); box(630, 40, 150, 200, "Probe");
    port(150, 108, "header", "r"); port(310, 108, "header", "l"); port(150, 190, "W1", "r"); port(150, 236, "CH1", "r");
    port(310, 143, "W1", "l", t); port(310, 180, "CH1", "l", t);
    port(470, 86, "TX+, TX\u2212", "r"); port(470, 133, "RX", "r", t); port(470, 180, "ribbon", "r");
    port(630, 86, "TX+, TX\u2212", "l"); port(630, 133, "RX", "l", t && what !== "probe"); port(630, 180, "ribbon", "l");
    const trim = what === "probe";
    g.append(s("circle", { cx: 705, cy: 212, r: 10, class: trim ? "trim on" : "trim" }), s("path", { d: "M699 218l12 -12", class: "arrow" }), label(722, 216, "TUNE", trim ? "strong" : "", "start"));
    if (t) {
      g.append(s("path", { d: "M382 281h36v18h-36zM391 299h18v9h-18z", class: "tee" }), label(400, 270, "SMA T", "strong"));
      g.append(label(20, 292, "50 \u03a9 feed-through off CH1", "hot", "start"));
      if (what !== "probe") {
        const n = { short: "SMA short", open: "nothing", 50: "50 \u03a9 load" }[what];
        g.append(s("circle", { cx: 554, cy: 290, r: 6, class: "port" }));
        if (what !== "open") g.append(s("rect", { x: 560, y: 278, width: 52, height: 24, rx: 4, class: "load" }), label(586, 294, what === "short" ? "0 \u03a9" : "50 \u03a9", "onload"));
        g.append(label(what === "open" ? 570 : 620, 294, n, "strong", "start"), label(554, 322, "the RX cable's free end, off the probe"));
      } else g.append(label(510, 306, "RX cable, back on the probe", "", "start"));
    } else g.append(s("rect", { x: 158, y: 226, width: 48, height: 20, rx: 4, class: "load" }), label(182, 240, "50 \u03a9", "onload"), label(158, 262, "feed-through", "", "start"));
    return g;
  }
  return { sequence, cables };
})();
