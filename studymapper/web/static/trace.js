// The first view: Sam's last wrong answer, traced back along the prerequisite links to the idea Sam's
// own answers point to. Every panel is a named query, and the trace is one of them, shown under it.
import { app, run, h, put, $, day, msText, plural, Word, lowerFirst, KIND, quote, conceptName, cypherHTML,
  openInConsole, whereShort, reducedMotion } from "./util.js";
import { C, FONT, TICK, makeGraph } from "./graph.js";

const T = {
  student: null, last: null, total: 0, sessions: [], asOf: 0, excluded: [],
  rows: [], top: null, selected: null, question: null, run: null, cy: null, token: 0,
};
const VERDICT = {
  suspect: ["Suspected", "at least two answers against, and more against than for"],
  unclear: ["Unclear", "some answers, not enough either way"],
  untested: ["No answers yet", "nothing Sam answered touches it"],
  cleared: ["Ruled out", "two or more right answers, none against"],
};
const ORDER = ["suspect", "unclear", "untested", "cleared"];

// Concepts the answers rule out are small ticked dots, named when lit, picked or pointed at; the others are
// labelled boxes. That keeps the boxes large enough to read in the middle column.
const DOT = 14, BOX = 136;
const boxHeight = (name) => 14 + 16 * Math.ceil(name.length / 16);
const STYLE = [
  { selector: "node", style: {
    shape: "round-rectangle", width: BOX, height: "data(h)", "background-color": C.sheet, "border-width": 1,
    "border-color": C.rule, label: "data(label)", "font-family": FONT, "font-size": 13, color: C.ink,
    "text-wrap": "wrap", "text-max-width": BOX - 12, "text-valign": "center", "text-halign": "center" } },
  { selector: "node.unclear", style: { "border-color": C.ink } },
  { selector: "node.untested", style: { "border-style": "dashed", color: C.muted } },
  { selector: "node.cleared", style: {
    shape: "ellipse", width: DOT, height: DOT, label: "", "background-color": C.sheet, "border-color": C.tick,
    "border-width": 1.2, "background-image": TICK, "background-width": 10, "background-height": 10,
    "background-fit": "none", "background-clip": "none" } },
  { selector: "node.cleared.lit, node.cleared.focus, node.cleared.hover", style: {
    label: "data(label)", "text-valign": "bottom", "text-halign": "center", "text-margin-y": 5, "font-size": 11.5,
    color: C.ink, "text-max-width": 130, "text-background-color": C.sheet, "text-background-opacity": 0.9,
    "text-background-padding": 2, "z-index": 20 } },
  { selector: "node.suspect", style: { "border-color": C.pen, "border-width": 1.5 } },
  { selector: "node.start", style: { "background-color": C.ink, "border-color": C.ink, color: "#FFFFFF", "font-weight": 700 } },
  { selector: "node.lit", style: { "underlay-color": C.highlighter, "underlay-opacity": 1, "underlay-padding": 5 } },
  { selector: "node.focus", style: { "border-width": 2.5, "border-color": C.ink } },
  { selector: "node.cleared.focus", style: { "border-color": C.tick } },
  { selector: "node.circled", style: { "outline-width": 2.5, "outline-color": C.pen, "outline-offset": 5, "outline-opacity": 1 } },
  { selector: "edge", style: {
    width: 1, "line-color": C.rule, "curve-style": "taxi", "taxi-direction": "downward", "taxi-turn": 16,
    "taxi-turn-min-distance": 4, "target-arrow-shape": "triangle", "target-arrow-color": C.rule, "arrow-scale": 0.7 } },
  { selector: "edge.lit", style: {
    width: 2, "line-color": C.ink, "target-arrow-color": C.ink, "underlay-color": C.highlighter,
    "underlay-opacity": 1, "underlay-padding": 5, "z-index": 10 } },
];

export async function start() {
  T.student = app.sam.id;
  const answers = await run("answers", { student: T.student });
  T.total = answers.rows.length;
  T.last = answers.rows.find((a) => !a.correct) || answers.rows[0];
  const ends = new Map();
  for (const a of answers.rows) {
    const s = ends.get(a.session) || { id: a.session, end: 0, count: 0 };
    s.end = Math.max(s.end, a.atMs);
    s.count += 1;
    ends.set(a.session, s);
  }
  T.sessions = [...ends.values()].sort((x, y) => x.end - y.end);
  let n = 0;
  for (const s of T.sessions) { n += s.count; s.upTo = n; }
  T.asOf = T.sessions[T.sessions.length - 1].end;
  T.question = (await run("question", { question: T.last.question })).rows[0];
  renderQuestion();
  renderControls();
  wire();
  await retrace(true);
}

export function shown() {
  if (T.cy) { T.cy.resize(); frame(false); }
}

async function retrace(animate = false) {
  const params = { student: T.student, attempt: T.last.attempt, asOf: T.asOf, excluded: T.excluded, need: 2, clear: 2 };
  try {
    T.run = await run("trace", params);
  } catch (error) {
    put($("t-verdict"), h`<p class="waiting" style="color: var(--pen)">The trace did not run: ${error.message}</p>`);
    return;
  }
  T.rows = T.run.rows;
  T.top = T.rows.find((r) => r.verdict === "suspect") || null;
  T.selected = (T.top || T.rows.find((r) => r.hops === 0) || T.rows[0] || {}).id || null;
  renderVerdict();
  renderCandidates();
  renderCuts();
  draw(animate);
  renderQuery();
  await renderEvidence();
}

function select(id) {
  T.selected = id;
  for (const b of $("t-candidates").querySelectorAll("button[data-id]")) b.setAttribute("aria-pressed", String(b.dataset.id === id));
  light(false);
  frame(true);
  renderEvidence();
}

// ----- the answer, the verdict and the controls -----

function renderQuestion() {
  const q = T.question, a = T.last, sam = app.sam.name;
  put($("t-lede"), h`${sam} is an invented student: a script wrote all ${T.total} of ${sam}'s answers. This is the last one ${sam} got wrong, on ${day(a.atMs)}, to a question on <b>${q.conceptName}</b>.`);
  put($("t-question"), h`
    <h2 class="stem">${q.stem}</h2>
    <ol class="options">${q.options.map((o) => option(o, a))}</ol>
    <details class="reason"><summary>Why the right answer is right</summary><p>${q.reason}</p>${q.quote ? quote(q.quote, q.passageId) : ""}</details>`);
}

function option(o, a) {
  const chosen = o.id === a.option;
  return h`<li class="${chosen ? "chosen" : ""} ${o.correct ? "right" : ""}">${o.text}${chosen ? h` <span class="tag tag-pen">${app.sam.name}'s answer</span>` : ""}${o.correct ? h` <span class="tag tag-tick">✓ the right answer</span>` : ""}
    ${chosen && o.misconception ? h`<p class="belief">It is the answer of a student who ${lowerFirst(o.misconception).replace(/\.$/, "")}: a misunderstanding about <b>${o.aboutName}</b>.</p>` : ""}</li>`;
}

function renderVerdict() {
  const node = $("t-verdict");
  const start = T.rows.find((r) => r.hops === 0);
  const from = start ? start.name : "the question's concept";
  const top = T.top, sam = app.sam;
  const found = h`<p class="verdict-found"><code>trace.cypher</code>, one read query, worked this out in ${msText(T.run.ms)} ms, ${whereShort()}, with no model. <button type="button" class="quiet" id="t-see">See the query</button></p>`;
  node.classList.toggle("none", !top);
  if (!top) {
    put(node, h`<p class="verdict-lead">Following the prerequisite links back from ${from}:</p>
      <h2 class="verdict-name">Not enough answers to tell</h2>
      <p class="verdict-why">No concept the trace reached has at least two of ${sam.name}'s answers against it and more against it than for it${T.asOf < T.last.atMs ? `, counting the answers up to ${day(T.asOf)}` : ""}. The script planted one gap in ${sam.name}'s answers, ${conceptName(sam.gap)}.</p>
      ${found}`);
    return;
  }
  const where = top.hops === 0 ? "It is the question's own concept." : `${Word(top.hops)} ${top.hops === 1 ? "link" : "links"} back.`;
  const planted = top.id === sam.gap
    ? h`<p class="verdict-check match"><span aria-hidden="true">✓</span> It is the gap the script planted in ${sam.name}'s answers. The trace is not told which concept that is.</p>`
    : h`<p class="verdict-check nomatch">The script planted a different gap in ${sam.name}'s answers: ${conceptName(sam.gap)}.</p>`;
  put(node, h`<p class="verdict-lead">Following the prerequisite links back from ${from}, ${sam.name}'s own answers point to</p>
    <h2 class="verdict-name"><span>${top.name}</span></h2>
    <p class="verdict-why">${where} Against it: ${plural(top.fails, "wrong answer")} to its own questions, and ${plural(top.hits, "wrong answer")} to other questions that ${top.hits === 1 ? "shows" : "show"} a misunderstanding of it. For it: ${plural(top.passes, "right answer")}.</p>
    ${planted}${found}`);
}

function asOfText(i) {
  const s = T.sessions[i - 1];
  return i === T.sessions.length
    ? `the end: all ${T.total} answers, up to ${day(s.end)}`
    : `the end of session ${i} of ${T.sessions.length}, ${day(s.end)}: ${s.upTo} answers`;
}

function renderControls() {
  const n = T.sessions.length;
  put($("t-controls"), h`
    <div class="asof"><label for="t-asof">Count ${app.sam.name}'s answers up to</label>
      <input id="t-asof" type="range" min="1" max="${n}" step="1" value="${n}">
      <output id="t-asof-out" for="t-asof">${asOfText(n)}</output></div>`);
}

function renderCandidates() {
  const groups = ORDER.map((v) => [v, T.rows.filter((r) => r.verdict === v)]).filter(([, rs]) => rs.length);
  put($("t-candidates"), h`<h3>Every concept the trace reached <span class="count">(${T.rows.length})</span></h3>
    ${groups.map(([v, rs]) => h`<h4>${VERDICT[v][0]} <span class="note">${VERDICT[v][1]}</span></h4>
      <ul class="cands">${rs.map((r) => h`<li><button type="button" class="cand v-${v}" data-id="${r.id}" aria-pressed="${String(r.id === T.selected)}">
        <span class="name">${r.name}${r.hops === 0 ? " (the question's)" : ""}</span>
        <span class="tally">${r.passes} for, ${r.fails + r.hits} against</span></button></li>`)}</ul>`)}`);
}

function renderCuts() {
  put($("t-cuts"), T.excluded.length ? h`Left out of this trace: ${T.excluded.map((c) => {
    const [a, b] = c.split(">");
    return h`<span class="cut">${conceptName(a)} needs ${conceptName(b)} (<button type="button" class="quiet" data-restore="${c}">put it back</button>)</span> `;
  })}` : "");
}

// ----- the graph -----

// Each concept's chain is a shortest one, and the chains share their beginnings, so together they make a
// tree rooted at the question's concept: the walk the query kept.
function elements() {
  const ids = new Set(T.rows.map((r) => r.id));
  const nodes = T.rows.map((r) => ({
    group: "nodes", data: { id: r.id, label: r.name, h: boxHeight(r.name) },
    classes: [r.verdict, r.hops === 0 ? "start" : ""].join(" ").trim(),
  }));
  const edges = new Map();
  for (const r of T.rows) {
    for (const l of r.links) {
      const id = `${l.from}>${l.to}`;
      if (!edges.has(id) && ids.has(l.from) && ids.has(l.to)) edges.set(id, { group: "edges", data: { id, source: l.from, target: l.to } });
    }
  }
  return [...nodes, ...edges.values()];
}

function draw(animate) {
  const els = elements();
  if (!T.cy) {
    T.cy = makeGraph({ container: $("t-graph"), elements: els, style: STYLE, maxZoom: 1.3 });
    T.cy.on("tap", "node", (e) => select(e.target.id()));
    T.cy.on("mouseover", "node", (e) => e.target.addClass("hover"));
    T.cy.on("mouseout", "node", (e) => e.target.removeClass("hover"));
  } else {
    T.cy.elements().remove();
    T.cy.add(els);
  }
  const positions = tree();
  T.cy.layout({ name: "preset", positions: (node) => positions.get(node.id()), fit: false, animate: false }).run();
  frame(false);
  light(animate);
}

// The tree, drawn top down, one row for each number of links back. The chain to the first suspect runs
// straight down the middle, and the other branches go either side of it, whichever side is narrower; under
// any other concept, its branches are centred.
const KEEP = { suspect: 0, unclear: 1, untested: 2, cleared: 3 };
function tree() {
  const rows = new Map(T.rows.map((r) => [r.id, r]));
  const kids = new Map(T.rows.map((r) => [r.id, []]));
  for (const r of T.rows) if (r.chain.length > 1) kids.get(r.chain[r.chain.length - 2]).push(r.id);
  for (const list of kids.values()) list.sort((a, b) => KEEP[rows.get(a).verdict] - KEEP[rows.get(b).verdict] || a.localeCompare(b));
  const root = (T.rows.find((r) => r.hops === 0) || T.rows[0]).id;
  const spine = new Set(T.top ? T.top.chain : [root]);
  const half = (id) => (rows.get(id).verdict === "cleared" ? DOT : BOX) / 2;
  const dot = (id) => rows.get(id).verdict === "cleared" && kids.get(id).length === 0;
  const gap = (a, b) => (dot(a) && dot(b) ? 6 : 16);

  const ext = new Map(), sides = new Map();  // how far each subtree reaches left and right of its concept
  const rowWidth = (ch) => ch.reduce((t, c, i) => t + ext.get(c)[0] + ext.get(c)[1] + (i ? gap(ch[i - 1], c) : 0), 0);
  const measure = (id) => {
    const ch = kids.get(id);
    ch.forEach(measure);
    const on = ch.find((c) => spine.has(c));
    let l, r;
    if (spine.has(id) && on) {
      [l, r] = ext.get(on);
      const left = [], right = [];
      for (const c of ch) {
        if (c === on) continue;
        const w = ext.get(c)[0] + ext.get(c)[1] + 16;
        if (l <= r) { left.push(c); l += w; } else { right.push(c); r += w; }
      }
      sides.set(id, { on, left, right });
    } else {
      l = r = rowWidth(ch) / 2;
    }
    ext.set(id, [Math.max(half(id), l), Math.max(half(id), r)]);
  };
  measure(root);

  const depthH = [];
  for (const r of T.rows) depthH[r.hops] = Math.max(depthH[r.hops] || 0, r.verdict === "cleared" ? DOT : boxHeight(r.name));
  const depthY = [];
  for (let d = 0, y = 0; d < depthH.length; d++) { depthY[d] = y + (depthH[d] || 0) / 2; y += (depthH[d] || 0) + 34; }

  const pos = new Map();
  const place = (id, x) => {
    pos.set(id, { x, y: depthY[rows.get(id).hops] });
    const ch = kids.get(id);
    const s = sides.get(id);
    if (s) {
      place(s.on, x);
      let [l, r] = ext.get(s.on);
      for (const c of s.left) { const [cl, cr] = ext.get(c); place(c, x - l - 16 - cr); l += 16 + cl + cr; }
      for (const c of s.right) { const [cl, cr] = ext.get(c); place(c, x + r + 16 + cl); r += 16 + cl + cr; }
    } else if (ch.length) {
      let at = x - rowWidth(ch) / 2;
      ch.forEach((c, i) => {
        if (i) at += gap(ch[i - 1], c);
        const [cl, cr] = ext.get(c);
        place(c, at + cl);
        at += cl + cr;
      });
    }
  };
  place(root, 0);
  return pos;
}

// Show the whole tree if its labels can be read at that size. If not, zoom in until they can, keep the chain to
// the picked concept in view, and show as much of the rest as fits around it; the wheel zooms out.
const READABLE = 0.8;
function frame(animate) {
  const cy = T.cy;
  if (!cy || cy.elements().empty()) return;
  const w = cy.width(), ht = cy.height(), pad = 22;
  const all = cy.elements().boundingBox();
  const fit = Math.min((w - 2 * pad) / all.w, (ht - 2 * pad) / all.h);
  const row = T.rows.find((r) => r.id === T.selected);
  let to;
  if (fit >= READABLE || !row) {
    const zoom = Math.min(fit, 1.15);
    to = { zoom, pan: { x: w / 2 - zoom * (all.x1 + all.w / 2), y: ht / 2 - zoom * (all.y1 + all.h / 2) } };
  } else {
    const zoom = READABLE;
    const chain = cy.collection(row.chain.map((id) => cy.getElementById(id))).boundingBox();
    const keep = (center, lo, hi, half) => (hi - lo > 2 * half ? (lo + hi) / 2 : Math.min(Math.max(center, hi - half), lo + half));
    const x = keep(all.x1 + all.w / 2, chain.x1, chain.x2, (w / 2 - pad) / zoom);
    const y = keep(all.y1 + all.h / 2, chain.y1, chain.y2, (ht / 2 - pad) / zoom);
    to = { zoom, pan: { x: w / 2 - zoom * x, y: ht / 2 - zoom * y } };
  }
  if (animate && !reducedMotion()) cy.animate(to, { duration: 350 }); else cy.viewport(to);
}

function light(animate) {
  const cy = T.cy;
  if (!cy) return;
  const token = ++T.token;
  cy.elements().removeClass("lit focus circled");
  const row = T.rows.find((r) => r.id === T.selected);
  if (!row) return;
  const steps = [cy.getElementById(row.chain[0])];
  row.links.forEach((l, i) => {
    steps.push(cy.getElementById(`${l.from}>${l.to}`));
    steps.push(cy.getElementById(row.chain[i + 1]));
  });
  const finish = () => {
    cy.getElementById(row.id).addClass("focus");
    if (T.top) cy.getElementById(T.top.id).addClass("circled");
  };
  if (!animate || reducedMotion()) {
    steps.forEach((e) => e.addClass("lit"));
    finish();
    return;
  }
  steps.forEach((e, i) => setTimeout(() => { if (token === T.token) e.addClass("lit"); }, 160 * i + 200));
  setTimeout(() => { if (token === T.token) finish(); }, 160 * steps.length + 360);
}

// ----- the evidence -----

async function renderEvidence() {
  const node = $("t-evidence");
  const r = T.rows.find((x) => x.id === T.selected);
  if (!r) { put(node, ""); return; }
  const ev = await run("evidence", { student: T.student, concept: r.id, asOf: T.asOf });
  if (T.selected !== r.id) return;
  const sam = app.sam.name;
  put(node, h`<h3>${r.name}</h3>
    <p class="chip v-${r.verdict}">${VERDICT[r.verdict][0]}: ${r.passes} for, ${r.fails + r.hits} against</p>
    ${r.hops === 0 ? h`<p>The concept the question tests.</p>` : h`
      <h4>How the trace got here</h4>
      <ol class="chain">${r.links.map((l) => h`<li>
        <p class="link-line"><b>${conceptName(l.from)}</b> needs <b>${conceptName(l.to)}</b> <span class="kind">(${KIND[l.kind] || l.kind})</span></p>
        ${quote(l.quote, l.passageId)}
        <button type="button" class="quiet" data-cut="${l.from}>${l.to}">Trace again without this link</button></li>`)}</ol>`}
    <h4>What ${sam}'s answers say about it</h4>
    ${ev.rows.length ? h`<ul class="record">${ev.rows.map(record)}</ul>`
      : h`<p class="muted">None of ${sam}'s answers${T.asOf < T.last.atMs ? ` up to ${day(T.asOf)}` : ""} touch it.</p>`}
    <p class="tallyline"><code>evidence.cypher</code> found these in ${msText(ev.ms)} ms.</p>`);
}

function record(x) {
  const right = x.correct;
  const head = x.kind === "answer" ? `${day(x.atMs)}, a question on it` : `${day(x.atMs)}, a question on ${x.testsName}`;
  return h`<li class="${right ? "for" : "against"}"><span class="mark" aria-label="${right ? "right" : "wrong"}">${right ? "✓" : "✗"}</span><div>
    <p class="when">${head}</p><p class="q">${x.stem}</p>
    ${right ? "" : h`<p class="chose">Chose: ${x.chose}</p>`}
    ${!right && x.kind === "elsewhere" && x.misconception ? h`<p class="belief">The answer of a student who ${lowerFirst(x.misconception)}</p>` : ""}</div></li>`;
}

// ----- the query -----

function renderQuery() {
  const r = T.run, sam = app.sam.name;
  const embedded = app.engine.kind === "wasm"
    ? "Relate is embedded, so the same store and the same queries run inside this browser tab, compiled to WebAssembly, with no server behind them."
    : "Relate is embedded: the store is a folder in the repository, opened by this Python process with no server and no account.";
  put($("t-query"), h`<div>
      <h2>The diagnosis is one read query</h2>
      <p><code>trace.cypher</code> ran in <span class="timing">${msText(r.ms)} ms</span>, ${whereShort()}, with no model involved. It starts at the concept the question tests, walks back along the prerequisite links in use, at most four, keeps one shortest chain to each concept it reaches, and counts ${sam}'s answers on each.</p>
      <p class="actions"><button type="button" class="btn btn-ink" id="t-rerun">Run it again</button><button type="button" class="btn" id="t-open">Open it in the console</button></p>
      <p class="muted">The panels beside it come from <code>question.cypher</code>, <code>evidence.cypher</code> and <code>answers.cypher</code>. The console has them all.</p>
      <div class="why"><h3>Why a graph, and why Relate</h3>
        <p>A diagnosis is a walk along links, filtered by one student's answers up to a moment: a path pattern with a few counts on it. ${embedded}</p>
        <p>Relate's constraints refuse a prerequisite link stored without the book's words and the passage they come from, so every step of a trace can show its source.</p></div>
    </div>
    <div><pre class="cypher"><code>${cypherHTML(r.text)}</code></pre>
      <p class="params-head">With these parameters</p><pre class="params"><code>${JSON.stringify(r.params)}</code></pre></div>`);
}

function wire() {
  $("t-candidates").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-id]");
    if (b) select(b.dataset.id);
  });
  $("t-evidence").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-cut]");
    if (b && !T.excluded.includes(b.dataset.cut)) { T.excluded.push(b.dataset.cut); retrace(); }
  });
  $("t-cuts").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-restore]");
    if (b) { T.excluded = T.excluded.filter((c) => c !== b.dataset.restore); retrace(); }
  });
  $("t-controls").addEventListener("input", (e) => {
    if (e.target.id === "t-asof") $("t-asof-out").textContent = asOfText(Number(e.target.value));
  });
  $("t-controls").addEventListener("change", (e) => {
    if (e.target.id === "t-asof") { T.asOf = T.sessions[Number(e.target.value) - 1].end; retrace(); }
  });
  $("t-query").addEventListener("click", (e) => {
    if (e.target.id === "t-rerun") retrace();
    if (e.target.id === "t-open") openInConsole("trace", T.run.params);
  });
  $("t-verdict").addEventListener("click", (e) => {
    if (e.target.id === "t-see") $("t-query").scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" });
  });
}
