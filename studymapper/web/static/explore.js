// The second view: the whole map, one column per module in course order. Picking a concept lights what
// it rests on and shows everything the store holds about it; Sam's answers can colour it instead.
import { app, run, h, put, $, msText, KIND, quote, conceptName, BOOK, reducedMotion, openInConsole } from "./util.js";
import { C, FONT, makeGraph } from "./graph.js";

const M = { cy: null, selected: null, overlay: "modules", mastery: null, ready: null };
const COL = 226, ROW = 54;
const NEAR = { min: 0.8, max: 1.15 };  // the zoom when a concept is picked: near enough to read the labels
const RELATION = {
  PART_OF: "is part of", KIND_OF: "is a kind of", EXAMPLE_OF: "is an example of", CONTRASTS_WITH: "contrasts with",
  ANALYSED_WITH: "is analysed with", LEADS_TO: "leads to", RELATED_TO: "is related to",
};
const SHOWN = 0.6, SHAKY = 0.35;  // mastery scores: shown, shaky, not shown

const STYLE = [
  { selector: "node.module", style: {
    shape: "round-rectangle", "background-opacity": 0, "border-width": 0, padding: 12, label: "data(label)",
    "font-family": FONT, "font-size": 14, "font-weight": 700, color: C.ink, "text-valign": "top", "text-halign": "center",
    "text-wrap": "wrap", "text-max-width": 204, "text-margin-y": -6, "line-height": 1.25 } },
  { selector: "node.concept", style: {
    shape: "round-rectangle", width: 184, height: 42, "background-color": C.sheet, "border-width": 1,
    "border-color": C.rule, label: "data(label)", "font-family": FONT, "font-size": 13, color: C.ink,
    "text-wrap": "wrap", "text-max-width": 170, "text-valign": "center", "text-halign": "center", "min-zoomed-font-size": 7 } },
  { selector: "edge", style: {
    width: 1, "line-color": C.rule, opacity: 0.28, "curve-style": "bezier", "target-arrow-shape": "triangle",
    "target-arrow-color": C.rule, "arrow-scale": 0.6 } },
  { selector: "edge.within", style: {
    "curve-style": "unbundled-bezier", "control-point-distances": "data(arc)", "control-point-weights": 0.5 } },
  { selector: "edge.rejected", style: { "line-style": "dashed", "line-color": C.pen, "target-arrow-color": C.pen, opacity: 0.35 } },
  { selector: "node.concept.m-shown", style: { "background-color": "#DCEFE3", "border-color": C.tick } },
  { selector: "node.concept.m-shaky", style: { "background-color": "#FFF3BF", "border-color": "#C9A800" } },
  { selector: "node.concept.m-weak", style: { "background-color": "#F7DCDF", "border-color": C.pen } },
  { selector: "node.concept.m-none", style: { "border-style": "dashed", color: C.muted } },
  { selector: ".faded", style: { opacity: 0.12 } },
  { selector: "node.concept.far", style: { "border-color": C.ink } },
  { selector: "edge.far", style: { opacity: 0.55, "line-color": C.ink, "target-arrow-color": C.ink } },
  { selector: "node.concept.near", style: { "border-color": C.ink, "border-width": 1.5, "underlay-color": C.highlighter, "underlay-opacity": 1, "underlay-padding": 4 } },
  { selector: "edge.lit", style: {
    opacity: 1, width: 2, "line-color": C.ink, "target-arrow-color": C.ink, "underlay-color": C.highlighter,
    "underlay-opacity": 1, "underlay-padding": 4, "z-index": 10 } },
  { selector: "node.concept.dep", style: { "border-color": C.muted, "border-style": "dotted", "border-width": 1.5 } },
  { selector: "edge.dep", style: { opacity: 0.7, "line-color": C.muted, "target-arrow-color": C.muted, "line-style": "dotted" } },
  { selector: "node.concept.focus", style: { "background-color": C.ink, color: "#FFFFFF", "border-color": C.ink, "font-weight": 700 } },
];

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
  const mods = modules();
  const row = new Map();
  const els = [];
  mods.forEach((m, col) => {
    const name = moduleName(m);
    els.push({ group: "nodes", data: { id: `module:${m.id}`, label: `${name.title}\n${name.source}` }, classes: "module" });
    m.concepts.forEach((c, i) => {
      row.set(c.id, i);
      els.push({ group: "nodes", data: { id: c.id, label: c.name, parent: `module:${m.id}` }, position: { x: col * COL, y: i * ROW }, classes: "concept" });
    });
  });
  const moduleOf = new Map(app.map.concepts.map((c) => [c.id, c.module]));
  for (const l of app.links) {
    const within = moduleOf.get(l.from) === moduleOf.get(l.to);
    const span = Math.abs((row.get(l.from) || 0) - (row.get(l.to) || 0));
    els.push({ group: "edges", data: { id: `${l.from}>${l.to}`, source: l.from, target: l.to, arc: 30 + 14 * span },
      classes: [l.status, within ? "within" : "across"].join(" ") });
  }
  M.cy = makeGraph({ container: $("m-graph"), elements: els, style: STYLE, layout: { name: "preset", fit: true, padding: 30 } });
  M.cy.on("tap", "node.concept", (e) => select(e.target.id()));
  M.cy.on("tap", (e) => { if (e.target === M.cy) clear(); });
  renderIndex(mods);
  wire();
  renderOverlayNote();
  // Open on the concept the trace points to, near enough to read; the whole map is a button away.
  select(app.sam.gap, false);
}

export function shown() {
  if (M.cy) { M.cy.resize(); if (!M.selected) M.cy.fit(undefined, 30); }
}

function renderIndex(mods) {
  put($("m-names"), app.map.concepts.map((c) => h`<option value="${c.name}"></option>`));
  put($("m-index"), mods.map((m) => {
    const name = moduleName(m);
    return h`<h4>${name.title} <span class="count">(${name.source})</span></h4>
      <ul>${m.concepts.map((c) => h`<li><button type="button" data-go="${c.id}" aria-pressed="false">${c.name}</button></li>`)}</ul>`;
  }));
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

// Frame a picked concept with what it needs directly and what needs it, near enough to read the labels. If
// they do not all fit at that distance, the picked concept stays in view and the frame leans towards the rest.
function frame(node, eles, animate) {
  const cy = M.cy, w = cy.width(), ht = cy.height(), pad = 40;
  let bb = eles.boundingBox();
  // Near the top of the map, take in the headings of the columns in view, so none is cut in half.
  const heads = cy.nodes(".module").filter((m) => { const b = m.boundingBox(); return b.x2 > bb.x1 && b.x1 < bb.x2; });
  if (heads.nonempty() && bb.y1 - heads.boundingBox().y2 < 3 * ROW) bb = eles.union(heads).boundingBox();
  const fit = Math.min((w - 2 * pad) / bb.w, (ht - 2 * pad) / bb.h);
  const zoom = Math.max(NEAR.min, Math.min(NEAR.max, fit));
  const p = node.position();
  const room = (half, size) => Math.max(0, half / zoom - size);
  const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);
  const x = clamp(bb.x1 + bb.w / 2, p.x - room(w / 2 - pad, 100), p.x + room(w / 2 - pad, 100));
  const y = clamp(bb.y1 + bb.h / 2, p.y - room(ht / 2 - pad, 30), p.y + room(ht / 2 - pad, 30));
  const to = { zoom, pan: { x: w / 2 - zoom * x, y: ht / 2 - zoom * y } };
  if (animate && !reducedMotion()) cy.animate(to, { duration: 450 }); else cy.viewport(to);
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
  frame(node, node.union(direct.targets()).union(dependents.sources()), animate);
  for (const b of $("m-index").querySelectorAll("button[data-go]")) b.setAttribute("aria-pressed", String(b.dataset.go === id));
  const n = all.nodes.length;
  $("m-caption").textContent = `${conceptName(id)} rests on ${n} earlier ${n === 1 ? "concept" : "concepts"}. Highlighted, the ones it needs directly; outlined in ink, the ones those need in turn; dotted, the concepts that need it.`;
  $("m-whole").hidden = false;
  renderDetail(id);
}

function clear() {
  M.selected = null;
  M.cy.elements().removeClass("focus near far lit dep faded");
  for (const b of $("m-index").querySelectorAll("button[data-go]")) b.setAttribute("aria-pressed", "false");
  $("m-caption").textContent = `The whole map: ${app.map.concepts.length} concepts, a column for each module in course order. An arrow points from a concept to one it needs. Pick a concept to light up what it rests on.`;
  $("m-whole").hidden = true;
  M.cy.animate({ fit: { eles: M.cy.elements(), padding: 30 } }, { duration: reducedMotion() ? 0 : 300 });
}

function relationLine(c, r, outgoing) {
  const verb = RELATION[r.type] || r.type.toLowerCase().replace(/_/g, " ");
  const words = r.quote ? h`<details><summary class="muted">The words that show it</summary>${quote(r.quote, r.passageId)}</details>` : "";
  return outgoing
    ? h`<li>${c.name} ${verb} <button type="button" class="quiet" data-go="${r.id}">${r.name}</button>${words}</li>`
    : h`<li><button type="button" class="quiet" data-go="${r.id}">${r.name}</button> ${verb} ${c.name}${words}</li>`;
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
    <p class="muted">Introduced in ${BOOK[c.book] || c.book}, ${module}, in these words:</p>
    ${quote(c.quote, c.passageId)}
    <h4>It needs <span class="count">(${active.length})</span></h4>
    ${active.length ? h`<ul class="links">${active.map((r) => h`<li>
        <button type="button" class="quiet" data-go="${r.id}">${r.name}</button> <span class="muted">(${KIND[r.kind] || r.kind}${r.origin === "reviewed" ? "; checked and judged right" : ""})</span>
        <details><summary class="muted">The words that show it</summary>${quote(r.quote, r.passageId)}</details></li>`)}</ul>`
      : h`<p class="muted">Nothing earlier in the course: chains of needs end here.</p>`}
    ${rejected.length ? h`<p class="muted">The check judged ${rejected.length === 1 ? "one more link" : `${rejected.length} more links`} wrong, kept in the store and not followed: ${rejected.map((r) => r.name).join(", ")}.</p>` : ""}
    <h4>Needed by <span class="count">(${neededBy.length})</span></h4>
    ${neededBy.length ? h`<p class="inline-list">${neededBy.map((r, i) => h`${i ? ", " : ""}<button type="button" class="quiet" data-go="${r.id}">${r.name}</button>`)}</p>`
      : h`<p class="muted">Nothing later in the course.</p>`}
    ${c.relatesTo.length || c.relatedFrom.length ? h`<h4>Other relations</h4><ul class="links">${c.relatesTo.map((r) => relationLine(c, r, true))}${c.relatedFrom.map((r) => relationLine(c, r, false))}</ul>` : ""}
    ${c.points.length ? h`<h4>Key points</h4><ul class="points">${c.points.map((p) => h`<li>${p.text}</li>`)}</ul>` : ""}
    ${c.questions.length ? h`<h4>Questions on it</h4><ol class="points">${c.questions.map((q) => h`<li>${q.stem}</li>`)}</ol>` : ""}
    <p class="tallyline"><code>concept.cypher</code>, ${msText(res.ms)} ms. <button type="button" class="quiet" data-console="${id}">Open it in the console</button></p>`);
}

async function overlay(kind) {
  M.overlay = kind;
  for (const b of document.querySelectorAll("[data-overlay]")) b.setAttribute("aria-pressed", String(b.dataset.overlay === kind));
  const concepts = M.cy.nodes(".concept");
  concepts.removeClass("m-shown m-shaky m-weak m-none");
  if (kind === "sam") {
    if (!M.mastery) {
      const asOf = 8640000000000000;  // every answer
      const [mastery, ready] = await Promise.all([run("mastery", { student: app.sam.id, asOf }), run("ready_next", { student: app.sam.id, asOf })]);
      M.mastery = mastery;
      M.ready = ready;
    }
    M.cy.batch(() => {
      for (const m of M.mastery.rows) {
        const cls = m.answered === 0 ? "m-none" : m.score >= SHOWN ? "m-shown" : m.score >= SHAKY ? "m-shaky" : "m-weak";
        M.cy.getElementById(m.concept).addClass(cls);
      }
    });
  }
  renderOverlayNote();
}

function renderOverlayNote() {
  if (M.overlay !== "sam" || !M.mastery) {
    put($("m-overlay-note"), h`<p>Columns are the course's modules, in the order it teaches them.</p>`);
    return;
  }
  const count = (f) => M.mastery.rows.filter(f).length;
  const sam = app.sam.name;
  put($("m-overlay-note"), h`<p>${sam}'s score on each concept moves 40% of the way to each new answer, right or wrong, worked out by <code>mastery.cypher</code> when it is read; nothing but the answers is stored.</p>
    <div class="swatches">
      <span class="swatch" style="background:#DCEFE3;border-color:${C.tick}"></span><span>shown, score ${SHOWN} or more (${count((m) => m.answered && m.score >= SHOWN)})</span>
      <span class="swatch" style="background:#FFF3BF;border-color:#C9A800"></span><span>shaky (${count((m) => m.answered && m.score >= SHAKY && m.score < SHOWN)})</span>
      <span class="swatch" style="background:#F7DCDF;border-color:${C.pen}"></span><span>not shown (${count((m) => m.answered && m.score < SHAKY)})</span>
      <span class="swatch" style="border-style:dashed"></span><span>no answers (${count((m) => !m.answered)})</span>
    </div>
    <h4>Ready to learn next</h4>
    <p class="muted">Not yet shown, while everything it needs is (its last two answers right): <code>ready_next.cypher</code>.</p>
    <ul class="ready">${M.ready.rows.map((r) => h`<li><button type="button" class="quiet" data-go="${r.concept}">${r.name}</button></li>`)}</ul>`);
}

function wire() {
  const go = (e) => {
    const b = e.target.closest("[data-go]");
    if (b) { select(b.dataset.go); return; }
    const k = e.target.closest("[data-console]");
    if (k) openInConsole("concept", { concept: k.dataset.console });
  };
  $("m-index").addEventListener("click", go);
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
