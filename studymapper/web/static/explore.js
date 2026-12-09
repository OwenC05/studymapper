// The map: every concept, one column per module in course order. Picking a concept lights what it rests on
// and shows everything the store holds about it; Sam's answers can colour it instead.
import { app, run, h, put, $, msText, KIND, quote, conceptName, BOOK, reducedMotion, openInConsole, zoomControls } from "./util.js";
import { colours, FONT, makeGraph } from "./graph.js";

const M = { cy: null, selected: null, overlay: "modules", mastery: null, ready: null, mods: [], restsOn: 0 };
const COL = 226, ROW = 54, NODE_W = 184, MOD_W = NODE_W + 24;
const ZOOM = { min: 0.72, max: 0.95 };   // near enough to read a label, never so near a column fills the pane
const RELATION = {
  PART_OF: "is part of", KIND_OF: "is a kind of", EXAMPLE_OF: "is an example of", CONTRASTS_WITH: "contrasts with",
  ANALYSED_WITH: "is analysed with", LEADS_TO: "leads to", RELATED_TO: "is related to",
};
const SHOWN = 0.6, SHAKY = 0.35;  // mastery scores: shown, shaky, not shown

function style() {
  const c = colours();
  return [
    { selector: "node.module", style: {
      shape: "round-rectangle", "background-opacity": 0, "border-width": 0, padding: 12, label: "data(label)",
      "font-family": FONT, "font-size": 14, "font-weight": 500, color: c.ink, "text-valign": "top", "text-halign": "center",
      "text-wrap": "wrap", "text-max-width": MOD_W - 8, "text-margin-y": -6, "line-height": 1.3 } },
    { selector: "node.concept", style: {
      shape: "round-rectangle", "corner-radius": 9, width: NODE_W, height: 42, "background-color": c.white, "border-width": 1,
      "border-color": c.line, label: "data(label)", "font-family": FONT, "font-size": 13, color: c.ink, "line-height": 1.25,
      "text-wrap": "wrap", "text-max-width": NODE_W - 16, "text-valign": "center", "text-halign": "center", "min-zoomed-font-size": 7 } },
    { selector: "edge", style: {
      width: 1, "line-color": c.line, opacity: 0.4, "curve-style": "bezier", "target-arrow-shape": "triangle",
      "target-arrow-color": c.line, "arrow-scale": 0.6 } },
    { selector: "edge.within", style: {
      "curve-style": "unbundled-bezier", "control-point-distances": "data(arc)", "control-point-weights": 0.5 } },
    { selector: "edge.rejected", style: { "line-style": "dashed", "line-color": c.muted, "target-arrow-color": c.muted, opacity: 0.35 } },
    // Sam's answers: the same marks as the trace (suspected in the accent, ruled out in grey with a tick)
    { selector: "node.concept.m-weak", style: { "background-color": c.tint2, color: c.accent, "font-weight": 500 } },
    { selector: "node.concept.m-shaky", style: { "background-color": c.tint } },
    { selector: "node.concept.m-shown", style: { "background-color": c.fill, "border-width": 0, color: c.muted } },
    { selector: "node.concept.m-none", style: { "border-style": "dashed", color: c.mutedText } },
    // a picked concept: what it needs directly, what those need in turn, and what needs it
    { selector: ".faded", style: { opacity: 0.14 } },
    { selector: "node.concept.far", style: { "border-color": c.accent, "border-width": 1 } },
    { selector: "edge.far", style: { opacity: 0.6, "line-color": c.accent, "target-arrow-color": c.accent } },
    { selector: "node.concept.near", style: { "border-color": c.accent, "border-width": 2 } },
    { selector: "edge.lit", style: { opacity: 1, width: 2, "line-color": c.accent, "target-arrow-color": c.accent, "z-index": 10 } },
    { selector: "node.concept.dep", style: { "border-color": c.muted, "border-style": "dotted", "border-width": 1.5 } },
    { selector: "edge.dep", style: { opacity: 0.7, "line-color": c.muted, "target-arrow-color": c.muted, "line-style": "dotted" } },
    { selector: "node.concept.focus", style: {
      "background-color": c.ink, color: c.white, "border-color": c.ink, "border-width": 1, "border-style": "solid", "font-weight": 500 } },
  ];
}

function modules() {
  const byId = new Map();
  for (const c of app.map.concepts) {
    if (!byId.has(c.module)) byId.set(c.module, { id: c.module, title: c.moduleTitle, position: c.modulePosition, book: c.book, concepts: [] });
    byId.get(c.module).concepts.push(c);
  }
  for (const m of byId.values()) m.concepts.sort((a, b) => a.position - b.position);
  return [...byId.values()].sort((a, b) => a.position - b.position);
}

function moduleName(m) {
  const match = /^(\d+)\.\s*(.*)$/.exec(m.title);
  const title = (match ? match[2] : m.title).replace(/\s*\(selected sections\)$/, "");
  return { title, source: `${BOOK[m.book] || m.book}${match ? `, ch. ${match[1]}` : ""}` };
}

export async function start() {
  M.mods = modules();
  const row = new Map();
  const els = [];
  M.mods.forEach((m, col) => {
    const name = moduleName(m);
    els.push({ group: "nodes", data: { id: `module:${m.id}`, label: `${name.title}\n${name.source}` }, classes: "module" });
    m.concepts.forEach((c, i) => {
      row.set(c.id, i);
      els.push({ group: "nodes", data: { id: c.id, label: c.name, name: c.name, parent: `module:${m.id}` }, position: { x: col * COL, y: i * ROW }, classes: "concept" });
    });
  });
  const moduleOf = new Map(app.map.concepts.map((c) => [c.id, c.module]));
  for (const l of app.links) {
    const within = moduleOf.get(l.from) === moduleOf.get(l.to);
    const span = Math.abs((row.get(l.from) || 0) - (row.get(l.to) || 0));
    els.push({ group: "edges", data: { id: `${l.from}>${l.to}`, source: l.from, target: l.to, arc: 30 + 14 * span },
      classes: [l.status, within ? "within" : "across"].join(" ") });
  }
  const container = $("m-graph");
  M.cy = makeGraph({ container, elements: els, style: style(), layout: { name: "preset", fit: true, padding: 30 } });
  M.cy.on("tap", "node.concept", (e) => select(e.target.id()));
  M.cy.on("tap", (e) => { if (e.target === M.cy) clear(); });
  M.cy.on("mouseover", "node.concept", () => { container.style.cursor = "pointer"; });
  M.cy.on("mouseout", "node.concept", () => { container.style.cursor = ""; });
  zoomControls(container.parentElement, M.cy, () => (M.selected ? frameSelected(true) : whole(true)));
  new ResizeObserver(() => { M.cy.resize(); if (M.selected) frameSelected(false); else whole(false); }).observe(container);
  put($("m-names"), app.map.concepts.map((c) => h`<option value="${c.name}"></option>`));
  wire();
  renderNote();
  // Open on the concept the script planted as Sam's gap, near enough to read; the whole map is a button away.
  select(app.sam.gap, false);
}

// ----- framing: whole module columns, never half of one at an edge -----

function frame(node, eles, animate) {
  const cy = M.cy, w = cy.width(), pad = 22;
  const ht = cy.height() - below();
  const lastCol = M.mods.length - 1;
  const colOf = (x) => Math.max(0, Math.min(lastCol, Math.round(x / COL)));
  const cols = eles.nodes(".concept").map((n) => colOf(n.position().x));
  const fc = colOf(node.position().x);
  const fitting = (z) => Math.max(1, Math.floor(((w - 2 * pad) / z - MOD_W) / COL) + 1);
  const most = fitting(ZOOM.min), least = fitting(ZOOM.max);
  let c0 = Math.min(fc, ...cols), c1 = Math.max(fc, ...cols);
  if (c1 - c0 + 1 > most) {
    // the window of columns that keeps the picked one and holds the most of the rest
    let best = null;
    for (let s = Math.max(0, fc - most + 1); s <= Math.min(fc, lastCol - most + 1); s++) {
      const n = cols.filter((c) => c >= s && c < s + most).length;
      const off = Math.abs(s + (most - 1) / 2 - fc);
      if (!best || n > best.n || (n === best.n && off < best.off)) best = { s, n, off };
    }
    if (best) { c0 = best.s; c1 = best.s + most - 1; }
  }
  while (c1 - c0 + 1 < least && (c0 > 0 || c1 < lastCol)) {
    if (c1 < lastCol && (c0 === 0 || c1 - fc <= fc - c0)) c1 += 1; else c0 -= 1;
  }
  const zoom = Math.min(ZOOM.max, (w - 2 * pad) / ((c1 - c0) * COL + MOD_W));
  const x = ((c0 + c1) / 2) * COL;
  // up and down: what matters, with the module headings when it starts near the top, and the picked
  // concept always in view
  let bb = eles.boundingBox();
  const heads = cy.nodes(".module").filter((m) => { const c = colOf(m.position().x); return c >= c0 && c <= c1; });
  const nearTop = heads.nonempty() && bb.y1 < 4 * ROW;
  if (nearTop) bb = eles.union(heads).boundingBox();
  const half = (ht / 2 - pad) / zoom;
  const p = node.position();
  let y = bb.h > 2 * half && nearTop ? bb.y1 + half : bb.y1 + bb.h / 2;
  y = Math.min(Math.max(y, p.y - half + 40), p.y + half - 40);
  const to = { zoom, pan: { x: w / 2 - zoom * x, y: ht / 2 - zoom * y } };
  if (animate && !reducedMotion()) cy.animate(to, { duration: 320, easing: "ease-in-out-cubic" }); else cy.viewport(to);
}

// How much of the pane's foot the key and the zoom buttons cover, when they sit over the graph (on a phone
// they sit under it, in the flow, and cover nothing).
function below() {
  const pane = $("m-graph").parentElement;
  return Math.max(0, ...[".sm-legend", ".sm-zoom"].map((s) => {
    const el = pane.querySelector(s);
    return el && getComputedStyle(el).position === "absolute" ? el.offsetHeight + 12 : 0;
  }));
}

// The whole map, above the key and the zoom buttons.
function whole(animate) {
  const cy = M.cy, pad = 24, bb = cy.elements().boundingBox();
  const w = cy.width(), ht = cy.height() - below();
  const zoom = Math.min((w - 2 * pad) / bb.w, (ht - 2 * pad) / bb.h);
  const to = { zoom, pan: { x: w / 2 - zoom * (bb.x1 + bb.w / 2), y: ht / 2 - zoom * (bb.y1 + bb.h / 2) } };
  if (animate && !reducedMotion()) cy.animate(to, { duration: 300, easing: "ease-in-out-cubic" }); else cy.viewport(to);
}

function restsOn(node) {
  let nodes = M.cy.collection(), edges = M.cy.collection();
  const seen = new Set([node.id()]);
  let frontier = [node];
  while (frontier.length) {
    const next = [];
    for (const n of frontier) {
      for (const e of n.outgoers("edge.active")) {
        edges = edges.union(e);
        const t = e.target();
        if (!seen.has(t.id())) { seen.add(t.id()); nodes = nodes.union(t); next.push(t); }
      }
    }
    frontier = next;
  }
  return { nodes, edges };
}

function frameSelected(animate) {
  const node = M.cy.getElementById(M.selected);
  const direct = node.outgoers("edge.active");
  const dependents = node.incomers("edge.active");
  frame(node, node.union(direct.targets()).union(dependents.sources()), animate);
}

function select(id, animate = true) {
  const cy = M.cy, node = cy.getElementById(id);
  if (node.empty()) return;
  M.selected = id;
  const all = restsOn(node);
  const direct = node.outgoers("edge.active");
  const dependents = node.incomers("edge.active");
  cy.batch(() => {
    cy.elements().removeClass("focus near far lit dep faded");
    all.nodes.addClass("far");
    all.edges.addClass("far");
    direct.addClass("lit");
    direct.targets().addClass("near");
    dependents.addClass("dep");
    dependents.sources().addClass("dep");
    node.addClass("focus");
    const keep = node.union(all.nodes).union(all.edges).union(dependents).union(dependents.sources()).union(cy.nodes(".module"));
    cy.elements().not(keep).addClass("faded");
  });
  $("m-whole").hidden = false;
  M.restsOn = all.nodes.length;
  renderNote();
  frameSelected(animate);
  renderDetail(id);
}

function clear() {
  M.selected = null;
  M.cy.elements().removeClass("focus near far lit dep faded");
  $("m-whole").hidden = true;
  whole(true);
  renderNote();
  put($("m-detail"), h`<h3>The whole map</h3><p class="summary">${app.map.concepts.length} concepts, a column for each module in course order. An arrow points from a concept to one it needs. Pick one to light up what it rests on.</p>`);
}

// ----- the picked concept -----

function relationLine(c, r, outgoing) {
  const verb = RELATION[r.type] || r.type.toLowerCase().replace(/_/g, " ");
  const words = r.quote ? h`<details><summary>The words that show it</summary>${quote(r.quote, r.passageId)}</details>` : "";
  return outgoing
    ? h`<li>${c.name} ${verb} <button type="button" class="sm-go" data-go="${r.id}">${r.name}</button>${words}</li>`
    : h`<li><button type="button" class="sm-go" data-go="${r.id}">${r.name}</button> ${verb} ${c.name}${words}</li>`;
}

async function renderDetail(id) {
  const res = await run("concept", { concept: id });
  if (M.selected !== id) return;
  const c = res.rows[0];
  const active = c.requires.filter((r) => r.status === "active");
  const rejected = c.requires.filter((r) => r.status !== "active");
  const neededBy = c.requiredBy.filter((r) => r.status === "active");
  const module = c.module.replace(/^\d+\.\s*/, "").replace(/\s*\(selected sections\)$/, "");
  put($("m-detail"), h`<h3>${c.name}</h3>
    <p class="summary">${c.summary}</p>
    <p class="muted">Introduced in <i>${BOOK[c.book] || c.book}</i>, ${module}, in these words:</p>
    ${quote(c.quote, c.passageId)}
    <h4>It needs <span class="count">(${active.length})</span></h4>
    ${active.length ? h`<ul class="sm-links">${active.map((r) => h`<li>
        <button type="button" class="sm-go" data-go="${r.id}">${r.name}</button> <span class="muted-inline">(${KIND[r.kind] || r.kind}${r.origin === "reviewed" ? "; checked and judged right" : ""})</span>
        <details><summary>The words that show it</summary>${quote(r.quote, r.passageId)}</details></li>`)}</ul>`
      : h`<p class="muted">Nothing earlier in the course: chains of needs end here.</p>`}
    ${rejected.length ? h`<p class="muted">The check judged ${rejected.length === 1 ? "one more link" : `${rejected.length} more links`} wrong, kept in the store and not followed: ${rejected.map((r) => r.name).join(", ")}.</p>` : ""}
    <h4>Needed by <span class="count">(${neededBy.length})</span></h4>
    ${neededBy.length ? h`<p class="sm-inline">${neededBy.map((r, i) => h`${i ? h`<span class="sm-sep">, </span>` : ""}<button type="button" class="sm-go" data-go="${r.id}">${r.name}</button>`)}</p>`
      : h`<p class="muted">Nothing later in the course.</p>`}
    ${c.relatesTo.length || c.relatedFrom.length ? h`<h4>Other relations</h4><ul class="sm-links">${c.relatesTo.map((r) => relationLine(c, r, true))}${c.relatedFrom.map((r) => relationLine(c, r, false))}</ul>` : ""}
    ${c.points.length ? h`<h4>Key points</h4><ul class="sm-bullets">${c.points.map((p) => h`<li>${p.text}</li>`)}</ul>` : ""}
    ${c.questions.length ? h`<h4>Questions on it</h4><ol class="sm-bullets sm-bullets--num">${c.questions.map((q) => h`<li>${q.stem}</li>`)}</ol>` : ""}
    <p class="sm-tally"><code>concept.cypher</code>, ${msText(res.ms)} ms. <button type="button" class="sm-go" data-console="${id}">Open it in the console</button></p>`);
  $("m-detail").scrollTop = 0;
}

// ----- the key, and Sam's answers on the map -----

async function overlay(kind) {
  M.overlay = kind;
  for (const b of document.querySelectorAll("[data-overlay]")) b.setAttribute("aria-pressed", String(b.dataset.overlay === kind));
  const concepts = M.cy.nodes(".concept");
  M.cy.batch(() => {
    concepts.removeClass("m-shown m-shaky m-weak m-none");
    concepts.forEach((n) => n.data("label", n.data("name")));
  });
  if (kind === "sam") {
    // every answer up to now, including any the study section wrote
    const asOf = 8640000000000000;
    const [mastery, ready] = await Promise.all([run("mastery", { student: app.sam.id, asOf }), run("ready_next", { student: app.sam.id, asOf })]);
    M.mastery = mastery;
    M.ready = ready;
    M.cy.batch(() => {
      for (const m of M.mastery.rows) {
        const cls = m.answered === 0 ? "m-none" : m.score >= SHOWN ? "m-shown" : m.score >= SHAKY ? "m-shaky" : "m-weak";
        const n = M.cy.getElementById(m.concept);
        n.addClass(cls);
        if (cls === "m-shown") n.data("label", `✓ ${n.data("name")}`);
      }
    });
  }
  renderNote();
  // the key changed height: frame again so nothing sits under it
  if (M.selected) frameSelected(true);
}

const key = (css, text) => h`<li><span class="sm-swatch" style="${css}" aria-hidden="true"></span>${text}</li>`;

// One strip under the graph, as in the trace: what the marks mean, with Sam's answers the counts of each.
function renderNote() {
  const c = colours();
  if (M.overlay !== "sam" || !M.mastery) {
    put($("m-overlay-note"), M.selected ? h`
        ${key(`background:${c.ink};border-color:${c.ink}`, conceptName(M.selected))}
        ${key(`border:2px solid ${c.accent}`, "What it needs")}
        ${key(`border-color:${c.accent}`, `What those need in turn (${M.restsOn} in all)`)}
        ${key(`border:1.5px dotted ${c.muted}`, "What needs it")}`
      : h`<li>A column for each module, in the order the course teaches them</li>`);
    return;
  }
  const count = (f) => M.mastery.rows.filter(f).length;
  const ready = M.ready.rows;
  put($("m-overlay-note"), h`
    ${key(`background:${c.tint2};border-color:${c.line}`, `Not shown (${count((m) => m.answered && m.score < SHAKY)})`)}
    ${key(`background:${c.tint};border-color:${c.line}`, `Shaky (${count((m) => m.answered && m.score >= SHAKY && m.score < SHOWN)})`)}
    ${key(`background:${c.fill};border-color:${c.fill}`, `✓ Shown (${count((m) => m.answered && m.score >= SHOWN)})`)}
    ${key("border-style:dashed", `No answers (${count((m) => !m.answered)})`)}
    <li class="sm-legend__ready">Ready next: ${ready.length ? ready.slice(0, 3).map((r, i) => h`${i ? ", " : ""}<button type="button" class="sm-go" data-go="${r.concept}">${r.name}</button>`) : "nothing yet"}${ready.length > 3 ? `, and ${ready.length - 3} more` : ""}</li>`);
}

function wire() {
  const go = (e) => {
    const b = e.target.closest("[data-go]");
    if (b) { select(b.dataset.go); return; }
    const k = e.target.closest("[data-console]");
    if (k) openInConsole("concept", { concept: k.dataset.console });
  };
  $("m-detail").addEventListener("click", go);
  $("m-overlay-note").addEventListener("click", go);
  for (const b of document.querySelectorAll("[data-overlay]")) b.addEventListener("click", () => overlay(b.dataset.overlay));
  $("m-whole").addEventListener("click", clear);
  const search = $("m-search");
  const find = () => {
    const text = search.value.trim().toLowerCase();
    if (!text) return;
    const exact = app.map.concepts.find((c) => c.name.toLowerCase() === text);
    const match = exact || app.map.concepts.find((c) => c.name.toLowerCase().includes(text));
    if (match) select(match.id);
  };
  search.addEventListener("change", find);
  search.addEventListener("keydown", (e) => { if (e.key === "Enter") find(); });
}
