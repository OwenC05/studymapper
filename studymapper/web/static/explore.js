// The map: every concept, one column per module in course order. Picking a concept lights what it rests on
// and shows everything the store holds about it; Sam's answers can colour it instead.
import { app, run, h, put, $, msText, KIND, quote, conceptName, BOOK, reducedMotion, openInConsole, zoomControls } from "./util.js";
import { announce } from "./announce.js";
import { colours, FONT, makeGraph, mix } from "./graph.js";

const M = { cy: null, selected: null, column: 0, overlay: "modules", mastery: null, ready: null, mods: [], restsOn: 0 };
const COL = 226, ROW = 54, NODE_W = 184, MOD_W = NODE_W + 24;
const ZOOM = { min: 0.72, max: 0.95 };   // near enough to read a label, never so near a column fills the pane
const OVERVIEW = 0.55;                   // further out than this the names are not drawn
const PHONE_ZOOM = 0.4;                  // and a phone goes no further out than this
const RELATION = {
  PART_OF: "is part of", KIND_OF: "is a kind of", EXAMPLE_OF: "is an example of", CONTRASTS_WITH: "contrasts with",
  ANALYSED_WITH: "is analysed with", LEADS_TO: "leads to", RELATED_TO: "is related to",
};
// who has judged a link, as the trace words it
const checked = (link) => (link.origin === "reviewed" ? "Judged right in a check by Claude models, not by a person" : "Not yet checked");
const SHOWN = 0.6, SHAKY = 0.35;  // mastery scores: shown, shaky, weak
const MARK = { weak: "✗", shaky: "~", shown: "✓" };
// Sam's three states, told apart by colour and by mark (CIEDE2000 22 or more between any two, colour-blind
// or not), each box edged where its fill is too pale to be seen. LINE is 3.2 to 1 on white.
const SHAKY_FILL = "#93a9ef", SHOWN_FILL = "#e4e4e6", LINE = "#8d9098";
const band = (m) => (m.answered === 0 ? "none" : m.score >= SHOWN ? "shown" : m.score >= SHAKY ? "shaky" : "weak");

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
      width: 1, "line-color": LINE, opacity: 1, "curve-style": "bezier", "target-arrow-shape": "triangle",
      "target-arrow-color": LINE, "arrow-scale": 0.6 } },
    { selector: "edge.within", style: {
      "curve-style": "unbundled-bezier", "control-point-distances": "data(arc)", "control-point-weights": 0.5 } },
    { selector: "edge.rejected", style: { "line-style": "dashed", "line-color": c.muted, "target-arrow-color": c.muted, opacity: 0.35 } },
    // far out, with no names, the boxes are filled and edged so that the shape of the course shows
    { selector: "node.concept.overview", style: { "background-color": mix(c.ink, c.white, 0.15), "border-width": 2.5, "border-color": LINE } },
    { selector: "edge.overview", style: { width: 1.5, opacity: 0.6 } },
    // Sam's answers, declared after the overview so that their colours hold far out too
    { selector: "node.concept.m-weak", style: { label: "data(weak)", "background-color": c.accent, "border-color": c.accent, color: c.white, "font-weight": 500 } },
    { selector: "node.concept.m-shaky", style: { label: "data(shaky)", "background-color": SHAKY_FILL, "border-color": c.accent } },
    { selector: "node.concept.m-shown", style: { label: "data(shown)", "background-color": SHOWN_FILL, "border-color": LINE, color: "#4a4a4a" } },
    { selector: "node.concept.m-none", style: { "background-color": c.white, "border-color": LINE, "border-style": "dashed", color: c.mutedText } },
    // a picked concept: what it needs directly, what those need in turn, and what needs it. The rest step back
    // but their names can still be read
    { selector: "edge.faded", style: { opacity: 0.14 } },
    { selector: "node.concept.faded", style: { "background-opacity": 0.25, "border-opacity": 0.2, color: "#767676" } },
    { selector: "node.concept.m-weak.faded, node.concept.m-shaky.faded", style: { color: "#4a4a4a" } },
    { selector: "node.concept.far", style: { "border-color": c.accent, "border-width": 1 } },
    { selector: "edge.far", style: { opacity: 0.8, "line-color": c.accent, "target-arrow-color": c.accent } },
    { selector: "node.concept.near", style: { "border-color": c.accent, "border-width": 2 } },
    { selector: "edge.lit", style: { opacity: 1, width: 2, "line-color": c.accent, "target-arrow-color": c.accent, "z-index": 10 } },
    { selector: "node.concept.m-weak.near, node.concept.m-weak.far", style: { "border-color": c.ink } },   // blue on blue would not show
    { selector: "node.concept.dep", style: { "border-color": c.muted, "border-style": "dotted", "border-width": 1.5 } },
    { selector: "edge.dep", style: { opacity: 0.9, "line-color": c.muted, "target-arrow-color": c.muted, "line-style": "dotted" } },
    { selector: "node.concept.focus", style: {
      "background-color": c.ink, color: c.white, "border-color": c.ink, "border-width": 1, "border-style": "solid", "font-weight": 500 } },
    { selector: "node.concept.hover", style: { "underlay-color": c.ink, "underlay-opacity": 0.08, "underlay-padding": 5 } },
    // a link can be clicked too: under the mouse it is shaded, and the one picked is drawn heavier
    { selector: "edge.hover", style: { "underlay-color": c.ink, "underlay-opacity": 0.14, "underlay-padding": 3 } },
    { selector: "edge.picked", style: { opacity: 1, width: 3.5, "line-color": c.accent, "target-arrow-color": c.accent, "z-index": 11 } },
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
      // the marked names are set once, and the style picks one
      const names = { label: c.name, name: c.name, weak: `${MARK.weak} ${c.name}`, shaky: `${MARK.shaky} ${c.name}`, shown: `${MARK.shown} ${c.name}` };
      els.push({ group: "nodes", data: { id: c.id, ...names, parent: `module:${m.id}` }, position: { x: col * COL, y: i * ROW }, classes: "concept" });
    });
  });
  const moduleOf = new Map(app.map.concepts.map((c) => [c.id, c.module]));
  for (const l of app.links) {
    const within = moduleOf.get(l.from) === moduleOf.get(l.to);
    const span = Math.abs((row.get(l.from) || 0) - (row.get(l.to) || 0));
    const arc = 2 * (NODE_W / 2 + 4 + Math.min(18, 2 * span));   // a link inside a column bows out into the gutter, clear of the names
    els.push({ group: "edges", data: { id: `${l.from}>${l.to}`, source: l.from, target: l.to, arc },
      classes: [l.status, within ? "within" : "across"].join(" ") });
  }
  const container = $("m-graph");
  M.cy = makeGraph({ container, elements: els, style: style(), layout: { name: "preset", fit: true, padding: 30 } });
  M.cy.nodes().panify();     // a drag that starts on a box moves the map, as one beside it does
  M.cy.on("tap", "node.concept", (e) => { $("m-miss").textContent = ""; select(e.target.id()); });
  // a link: its source is picked, and the panel opens the book's words for that link
  M.cy.on("tap", "edge", (e) => { $("m-miss").textContent = ""; select(e.target.source().id(), true, true, e.target.target().id()); });
  M.cy.on("tap", (e) => { if (e.target === M.cy) clear(); });
  hovering(container);
  let small = false;
  const detail = () => {
    const now = M.cy.zoom() < OVERVIEW;
    if (now !== small) { small = now; M.cy.elements().toggleClass("overview", now); }
  };
  M.cy.on("zoom", detail);
  detail();
  zoomControls(container.parentElement, M.cy, () => (M.selected ? frameSelected(true) : whole(true)));
  new ResizeObserver(() => { M.cy.resize(); if (M.selected) frameSelected(false); else whole(false); }).observe(container);
  put($("m-names"), app.map.concepts.map((c) => h`<option value="${c.name}"></option>`));
  $("m-count").textContent = String(app.map.concepts.length);
  wire();
  renderNote();
  // Open on the concept the script planted as Sam's gap, near enough to read; the whole map is a button away.
  select(app.sam.gap, false, false);
}

// A box under the mouse is shaded, and far out, where it carries no name, says its name beside it.
function hovering(container) {
  const tip = document.createElement("div");
  tip.className = "sm-tip";
  tip.hidden = true;
  tip.setAttribute("aria-hidden", "true");
  container.parentElement.appendChild(tip);
  M.cy.on("mouseover", "node.concept", (e) => {
    container.style.cursor = "pointer";
    e.target.addClass("hover");
    if (M.cy.zoom() >= OVERVIEW) return;
    const box = e.target.renderedBoundingBox();
    tip.textContent = e.target.style("label");
    tip.hidden = false;
    const half = tip.offsetWidth / 2;
    const below = box.y1 < tip.offsetHeight + 10;
    tip.classList.toggle("sm-tip--below", below);
    tip.style.left = `${container.offsetLeft + Math.min(Math.max((box.x1 + box.x2) / 2, half + 4), container.clientWidth - half - 4)}px`;
    tip.style.top = `${container.offsetTop + (below ? box.y2 : box.y1)}px`;
  });
  M.cy.on("mouseover", "edge", (e) => { container.style.cursor = "pointer"; e.target.addClass("hover"); });
  const off = () => { container.style.cursor = ""; M.cy.elements(".hover").removeClass("hover"); tip.hidden = true; };
  M.cy.on("mouseout", "node.concept, edge", off);
  container.addEventListener("mouseleave", off);     // a mouse that leaves the pane at once sends no mouseout
  M.cy.on("viewport", () => { tip.hidden = true; });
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
  let zoom = Math.min((w - 2 * pad) / bb.w, (ht - 2 * pad) / bb.h);
  let x = bb.x1 + bb.w / 2, y = bb.y1 + bb.h / 2;
  // On a phone all of it would be specks: stop where the boxes can still be told apart, from the top of the
  // course at the column last looked at, and let a drag move it.
  if (zoom < PHONE_ZOOM && matchMedia("(max-width: 639px)").matches) {
    zoom = PHONE_ZOOM;
    const half = (w / 2 - pad) / zoom;
    x = Math.min(Math.max(M.column, bb.x1 + half), bb.x2 - half);
    y = bb.y1 + (ht / 2 - pad) / zoom;
  }
  const to = { zoom, pan: { x: w / 2 - zoom * x, y: ht / 2 - zoom * y } };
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

// say: a visitor picked it, so a screen reader is told its name and counts; the pick as the map opens is not said
// link: the concept at the far end of a link picked on the graph, whose words the panel then opens
function select(id, animate = true, say = true, link = null) {
  const cy = M.cy, node = cy.getElementById(id);
  if (node.empty()) return;
  // a link in the panel or the key is about to be drawn over: a keyboard goes on from the new concept's name
  const followed = document.activeElement?.closest("#m-detail, #m-overlay-note");
  M.selected = id;
  M.column = node.position().x;
  const all = restsOn(node);
  const direct = node.outgoers("edge.active");
  const dependents = node.incomers("edge.active");
  cy.batch(() => {
    cy.elements().removeClass("focus near far lit dep faded picked");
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
  remeasure();
  $("m-whole").hidden = false;
  M.restsOn = all.nodes.length;
  renderNote();
  frameSelected(animate);
  renderDetail(id).then((words) => {
    const title = followed && $("m-detail").querySelector("h3");
    if (title) { title.tabIndex = -1; title.focus({ preventScroll: true }); }
    const shown = words && link ? showLink(link) : "";
    if (say && words) announce(shown || words);
  });
}

// Opens the book's words for the link from the picked concept to `to`, brings them into view, and gives back
// one line for a screen reader. A link a check judged wrong has no words in the panel: its line is shown.
function showLink(to) {
  const box = $("m-detail"), from = conceptName(M.selected), name = conceptName(to);
  M.cy.getElementById(`${M.selected}>${to}`).addClass("picked");
  const item = [...box.querySelectorAll("[data-link]")].find((el) => el.dataset.link === to);
  const line = item || box.querySelector("[data-rejected]");
  if (!line) return "";
  line.classList.add("is-picked");
  const words = item && item.querySelector("details");
  if (words) words.open = true;
  line.scrollIntoView({ block: "nearest" });
  return item ? `${from} needs ${name}: the book's words are open in the panel`
    : `${from} to ${name}: a check by Claude models, not by a person, judged this link wrong`;
}

function clear() {
  M.selected = null;
  // the box named a concept that is no longer picked: empty it, and let the search forget what it found
  const box = $("m-search");
  if (box.value) { box.value = ""; box.dispatchEvent(new Event("input")); }
  M.cy.elements().removeClass("focus near far lit dep faded picked");
  remeasure();
  $("m-whole").hidden = true;
  whole(true);
  renderNote();
  put($("m-detail"), h`<h3>The whole map</h3><p class="summary">${app.map.concepts.length} concepts, a column for each module in course order. An arrow points from a concept to one it needs. Pick one to light up what it rests on. Search or zoom for names.</p>`);
  announce(`The whole map: ${app.map.concepts.length} concepts`);
}

// ----- the picked concept -----

// Cytoscape 3.35 can keep a label's old width when a class changes its text or weight, and then draws it cut at
// both ends. Dropping the cached bounds before the next frame is drawn makes it measure again.
const remeasure = () => M.cy.nodes(".concept").dirtyBoundingBoxCache();

// Sam's standing on the picked concept in words, while the map is coloured by it.
function showStanding() {
  const el = $("m-standing");
  if (!el) return;
  const m = M.overlay === "sam" && M.mastery && M.mastery.rows.find((x) => x.concept === M.selected);
  if (!m) { put(el, ""); return; }
  const sam = app.sam.name, b = band(m);
  put(el, b === "none" ? `${sam}: no answers on it yet.`
    : h`<b>${sam}: ${MARK[b]} ${b}</b>, score ${m.score.toFixed(2)} of 1 from ${m.answered} ${m.answered === 1 ? "answer" : "answers"}.`);
}

function relationLine(c, r, outgoing) {
  const verb = RELATION[r.type] || r.type.toLowerCase().replace(/_/g, " ");
  const words = r.quote ? h`<details><summary>The book's words</summary>${quote(r.quote, r.passageId)}</details>` : "";
  return outgoing
    ? h`<li>${c.name} ${verb} <button type="button" class="sm-go" data-go="${r.id}">${r.name}</button>${words}</li>`
    : h`<li><button type="button" class="sm-go" data-go="${r.id}">${r.name}</button> ${verb} ${c.name}${words}</li>`;
}

// Draws the picked concept's panel and gives back its one line for a screen reader, from the panel's own counts.
async function renderDetail(id) {
  const res = await run("concept", { concept: id });
  if (M.selected !== id) return "";
  const c = res.rows[0];
  const active = c.requires.filter((r) => r.status === "active");
  const rejected = c.requires.filter((r) => r.status !== "active");
  const neededBy = c.requiredBy.filter((r) => r.status === "active");
  const module = c.module.replace(/^\d+\.\s*/, "").replace(/\s*\(selected sections\)$/, "");
  put($("m-detail"), h`<h3>${c.name}</h3>
    <p class="sm-standing" id="m-standing"></p>
    <p class="summary">${c.summary}</p>
    <p class="muted">Introduced in <i>${BOOK[c.book] || c.book}</i>, ${module}, in these words:</p>
    ${quote(c.quote, c.passageId)}
    <h4>It needs <span class="count">(${active.length})</span></h4>
    ${active.length ? h`<ul class="sm-links">${active.map((r) => h`<li data-link="${r.id}">
        <button type="button" class="sm-go" data-go="${r.id}">${r.name}</button> <span class="muted-inline">(${KIND[r.kind] || r.kind})</span>
        <div class="muted-inline">${checked(r)}</div>
        <details><summary>The book's words</summary>${quote(r.quote, r.passageId)}</details></li>`)}</ul>`
      : h`<p class="muted">Nothing earlier in the course: chains of needs end here.</p>`}
    ${rejected.length ? h`<p class="muted" data-rejected>A check by Claude models, not by a person, judged ${rejected.length === 1 ? "one more link" : `${rejected.length} more links`} wrong, kept in the store and not followed: ${rejected.map((r) => r.name).join(", ")}.</p>` : ""}
    <h4>Needed by <span class="count">(${neededBy.length})</span></h4>
    ${neededBy.length ? h`<p class="sm-inline">${neededBy.map((r, i) => h`${i ? h`<span class="sm-sep">, </span>` : ""}<button type="button" class="sm-go" data-go="${r.id}">${r.name}</button>`)}</p>`
      : h`<p class="muted">Nothing later in the course.</p>`}
    ${c.relatesTo.length || c.relatedFrom.length ? h`<h4>Other relations <span class="count">(the trace ignores these)</span></h4><ul class="sm-links">${c.relatesTo.map((r) => relationLine(c, r, true))}${c.relatedFrom.map((r) => relationLine(c, r, false))}</ul>` : ""}
    ${c.points.length ? h`<h4>Key points</h4><ul class="sm-bullets">${c.points.map((p) => h`<li>${p.text}</li>`)}</ul>` : ""}
    ${c.questions.length ? h`<h4>Questions on it</h4><ol class="sm-bullets sm-bullets--num">${c.questions.map((q) => h`<li>${q.stem}</li>`)}</ol>` : ""}
    <p class="sm-tally"><code>concept.cypher</code>, ${msText(res.ms)} ms. <button type="button" class="sm-go" data-console="${id}">Open it in the console</button></p>`);
  showStanding();
  $("m-detail").scrollTop = 0;
  return `${c.name}: needs ${active.length}, needed by ${neededBy.length}`;
}

// ----- the key, and Sam's answers on the map -----

async function overlay(kind) {
  M.overlay = kind;
  for (const b of document.querySelectorAll("[data-overlay]")) b.setAttribute("aria-pressed", String(b.dataset.overlay === kind));
  M.cy.nodes(".concept").removeClass("m-shown m-shaky m-weak m-none");
  if (kind === "sam") {
    // every answer up to now, including any the study section wrote
    const asOf = 8640000000000000;
    const [mastery, ready] = await Promise.all([run("mastery", { student: app.sam.id, asOf }), run("ready_next", { student: app.sam.id, asOf })]);
    if (M.overlay !== "sam") return;      // switched back while the store was answering
    M.mastery = mastery;
    M.ready = ready;
    M.cy.batch(() => {
      for (const m of M.mastery.rows) M.cy.getElementById(m.concept).addClass(`m-${band(m)}`);
    });
  }
  remeasure();
  renderNote();
  showStanding();
  // the key changed height: frame again so nothing sits under it, unless the reader has zoomed in by hand
  if (M.selected) frameSelected(true); else if (M.cy.zoom() < OVERVIEW) whole(true);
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
  const count = (b) => M.mastery.rows.filter((m) => band(m) === b).length;
  const ready = M.ready.rows;
  put($("m-overlay-note"), h`
    ${key(`background:${c.accent};border-color:${c.accent}`, `${MARK.weak} Weak (${count("weak")})`)}
    ${key(`background:${SHAKY_FILL};border-color:${c.accent}`, `${MARK.shaky} Shaky (${count("shaky")})`)}
    ${key(`background:${SHOWN_FILL};border-color:${LINE}`, `${MARK.shown} Shown (${count("shown")})`)}
    ${key(`border-color:${LINE};border-style:dashed`, `No answers (${count("none")})`)}
    <li class="sm-legend__ready">Score from ${app.sam.name}'s recent answers, 0 to 1: shown from ${SHOWN}, weak under ${SHAKY}.</li>
    <li class="sm-legend__ready">Ready to learn next, by the last two answers, not the score: ${ready.length ? ready.slice(0, 2).map((r, i) => h`${i ? ", " : ""}<button type="button" class="sm-go" data-go="${r.concept}">${r.name}</button>`) : "nothing yet"}${ready.length > 2 ? `, and ${ready.length - 2} more` : ""}</li>`);
}

function wire() {
  const said = $("m-miss");
  const go = (e) => {
    const b = e.target.closest("[data-go]");
    if (b) { said.textContent = ""; select(b.dataset.go); return; }
    const k = e.target.closest("[data-console]");
    if (k) openInConsole("concept", { concept: k.dataset.console });
  };
  $("m-detail").addEventListener("click", go);
  $("m-overlay-note").addEventListener("click", go);
  for (const b of document.querySelectorAll("[data-overlay]")) b.addEventListener("click", () => overlay(b.dataset.overlay));
  // The study loop wrote an answer and says so with this event: Sam's colours and standing are read again.
  window.addEventListener("studymapper:wrote", () => { if (M.overlay === "sam") overlay("sam"); });
  $("m-whole").addEventListener("click", (e) => {
    said.textContent = "";
    clear();
    if (e.detail === 0) $("m-search").focus({ preventScroll: true });   // pressed by key: the button has just gone
  });

  // The search says what it found, and Enter goes on to the next concept that matches.
  const search = $("m-search");
  let found = { text: "", ids: [], at: 0 };
  const find = (next) => {
    const text = search.value.trim().toLowerCase();
    if (text !== found.text) {
      // the exact name first, then names that start with the words, then names that hold them
      const rank = (c) => { const n = c.name.toLowerCase(); return n === text ? 0 : n.startsWith(text) ? 1 : 2; };
      const ids = text ? app.map.concepts.filter((c) => c.name.toLowerCase().includes(text)).sort((a, b) => rank(a) - rank(b)).map((c) => c.id) : [];
      found = { text, ids, at: 0 };
    } else if (next && found.ids.length) {
      found.at = (found.at + 1) % found.ids.length;
    } else {
      return;
    }
    const n = found.ids.length;
    said.textContent = !text ? "" : !n ? `No concept matches “${search.value.trim()}”` : n === 1 ? "1 match" : `${found.at + 1} of ${n}; Enter for the next`;
    if (n) select(found.ids[found.at]);
  };
  search.addEventListener("change", () => find(false));
  search.addEventListener("input", () => { if (!search.value.trim()) find(false); });
  search.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); find(true); } });
}
