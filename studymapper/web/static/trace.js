// The trace: Sam's last wrong answer, traced back along the prerequisite links to the concept Sam's own
// answers point to. Every panel is a named query, and the trace is one of them, shown under the graph.
import { app, run, h, put, raw, $, day, msText, word, Word, lowerFirst, KIND, quote, conceptName, cypherLines, paramsHTML,
  openInConsole, whereShort, reducedMotion, zoomControls, splitHeader } from "./util.js";
import { colours, FONT, makeGraph, lines } from "./graph.js";
import { announce } from "./announce.js";

const T = { asOf: 0, excluded: [], rows: [], top: null, selected: null, question: null, run: null, cy: null, token: 0,
  unseen: false,     // unseen: the graph has not been on screen yet, so its chain waits to be lit
  asked: 0, askedEvidence: 0,     // the number of the newest trace and evidence requests: older replies are dropped
  cutAt: -1e9 };                  // when a link was last cut, or its answer drawn (performance.now())
const CUT_PAUSE = 400;            // ms in which a second click on a cut button is taken for a double click
const NEED = 3, CLEAR = 2;   // the trace's $need and $clear, as run here and as the words below give them
const VERDICT = {
  suspect: ["Suspected", `at least ${word(NEED)} more answers against it than for it`],
  unclear: ["Unclear", "some answers, not enough either way"],
  untested: ["No answers yet", "nothing Sam answered touches it"],
  cleared: ["Ruled out", `${word(CLEAR)} or more right answers since anything counted against it`],
};
const ORDER = ["suspect", "unclear", "untested", "cleared"];

// ----- the evidence in words, as the query counts it -----
// The record splits three ways: `passes` and `fails` are answers to the concept's own questions, and `hits` are
// wrong choices on other questions that show a misunderstanding about it.
const against = (r) => r.fails + r.hits;
function split(r) {
  const own = r.passes + r.fails;
  const parts = [own ? `${r.fails} of ${own} on it wrong` : "no answers on its own questions"];
  if (r.hits) parts.push(`${r.hits} other ${r.hits === 1 ? "mistake points" : "mistakes point"} to it`);
  return parts;
}
// `downstream` is wrong answers less right ones on the concepts that need this one, one or two links on.
// Half of it is added to the score to rank the rows, so it can decide which suspect is named first.
const later = (n, answers = false) => `${Math.abs(n)} more ${n > 0 ? "wrong" : "right"}${
  answers ? (Math.abs(n) === 1 ? " answer" : " answers") : ""} than ${n > 0 ? "right" : "wrong"}`;
function ranking(r) {
  const base = `${against(r)} against less ${r.passes} for`;
  if (!r.downstream) return `Ranked at ${r.score}: ${base}. The concepts that need it add nothing either way.`;
  return `Ranked at ${r.score + r.downstream / 2}: ${base}, ${r.downstream > 0 ? "plus" : "less"} half of the ${later(r.downstream, true)} on the concepts that need it, one or two links on.`;
}

// The tree reads left to right, a column for each number of links back. Every concept is a labelled box,
// as tall as its label needs: the label is measured in the page's own font before anything is placed.
// The columns stand far enough apart for a lit link to carry its word, "needs". Under 640 px the boxes are
// narrower and closer, so a chain of three fits a phone at a size that reads; there the links carry no word.
const PHONE = matchMedia("(max-width: 639px)");
const SIZES = { wide: { W: 168, PAD_X: 10, GAP_X: 56 }, phone: { W: 108, PAD_X: 6, GAP_X: 16 } };
let { W, PAD_X, GAP_X } = PHONE.matches ? SIZES.phone : SIZES.wide;
// The key is open beside the graph; a phone folds it under its word, so the graph keeps the room.
const foldKey = () => { if ($("t-key")) $("t-key").open = !PHONE.matches; };
foldKey();
const PAD_Y = 7, FS = 12.5, LH = 1.3, GAP_IN = 8, GAP_FAMILY = 18;
// A mark before the name says the verdict again without colour: ✓ ruled out, ? suspected.
const MARK = { cleared: "✓ ", suspect: "? " };
const labelOf = (r) => `${MARK[r.verdict] || ""}${r.name}`;
const bold = (r) => r.hops === 0 || r.verdict === "suspect";
const heightOf = (r) => Math.round(2 * PAD_Y + FS * LH * lines(labelOf(r), W - 2 * PAD_X, FS, bold(r) ? 500 : 400));

function style() {
  const c = colours();
  return [
    { selector: "node", style: {
      shape: "round-rectangle", "corner-radius": 9, width: W, height: "data(h)", "background-color": c.white,
      "border-width": 1, "border-color": c.line, label: "data(label)", "font-family": FONT, "font-size": FS,
      "line-height": LH, color: c.ink, "text-wrap": "wrap", "text-max-width": W - 2 * PAD_X,
      "text-valign": "center", "text-halign": "center" } },
    { selector: "node.unclear", style: { "border-color": c.rule } },
    { selector: "node.untested", style: { "border-style": "dashed", color: c.mutedText } },
    { selector: "node.cleared", style: { "background-color": c.fill, "border-width": 0, color: c.muted } },
    { selector: "node.suspect", style: {
      "background-color": c.tint, "border-color": c.accent, "border-width": 1.5, color: c.accent, "font-weight": 500 } },
    { selector: "node.lit", style: { "border-color": c.accent, "border-width": 1.5 } },
    { selector: "node.start", style: { "background-color": c.ink, "border-color": c.ink, color: c.white, "font-weight": 500 } },
    { selector: "node.top", style: { "background-color": c.accent, "border-color": c.accent, color: c.white } },
    { selector: "node.focus", style: { "outline-width": 2, "outline-color": c.ink, "outline-offset": 3, "outline-opacity": 1 } },
    // a concept under the pointer looks pressable
    { selector: "node.hover", style: { "underlay-color": c.ink, "underlay-opacity": 0.08, "underlay-padding": 5, "underlay-shape": "round-rectangle" } },
    { selector: "edge", style: {
      width: 1.2, "line-color": c.line, "curve-style": "round-taxi", "taxi-direction": "rightward",
      "taxi-turn": `${GAP_X / 2}px`, "taxi-turn-min-distance": 6, "taxi-radius": 6, "target-arrow-shape": "triangle",
      "target-arrow-color": c.line, "arrow-scale": 0.7 } },
    // the chain to the picked concept reads as a path: each of its links says "needs", and the rest steps back
    { selector: "edge.lit", style: {
      width: 3, "line-color": c.accent, "target-arrow-color": c.accent, "arrow-scale": 0.9, "z-index": 10,
      label: PHONE.matches ? "" : "needs", "font-family": FONT, "font-size": 12, "font-weight": 600, color: c.accent,
      "text-background-color": c.white, "text-background-opacity": 1, "text-background-padding": 3,
      "text-background-shape": "round-rectangle" } },
    { selector: ".off", style: { opacity: 0.3 } },
    // the link whose card is open
    { selector: "edge.picked", style: { width: 3, "line-color": c.ink, "target-arrow-color": c.ink, opacity: 1, "z-index": 11 } },
  ];
}

export async function start() {
  T.asOf = app.asOf;
  T.question = (await run("question", { question: app.last.question })).rows[0];
  renderQuestion();
  renderControls();
  wire();
  // The chain is lit link by link the first time the graph is on screen, not while it waits below the hero.
  T.unseen = !reducedMotion() && "IntersectionObserver" in window;
  await retrace(true);
  PHONE.addEventListener("change", () => {
    ({ W, PAD_X, GAP_X } = PHONE.matches ? SIZES.phone : SIZES.wide);
    foldKey();
    if (!T.cy) return;
    T.cy.style(style());
    draw(false);
  });
  if (!T.unseen) return;
  const steps = Array.from({ length: 21 }, (_, i) => i / 20);
  new IntersectionObserver(([e], io) => {
    // most of the graph in view, or, where the pane is taller than the screen, much of the screen
    const tall = e.rootBounds ? e.rootBounds.height : window.innerHeight;
    if (e.intersectionRatio < 0.6 && e.intersectionRect.height < 0.4 * tall) return;
    io.disconnect();
    if (!T.unseen) return;
    T.unseen = false;
    light(true);
  }, { threshold: steps }).observe($("t-graph"));
}

// `change` is set when a link has just been cut or put back: the verdict then says what it pointed to before,
// the concepts that stay move to their new places, and the page comes back to the verdict.
// `keep` is set when the same query is run again: the picked concept stays picked.
async function retrace(animate = false, change = false, keep = false) {
  const before = change ? { name: T.top ? T.top.name : null } : null;
  hideLink();
  // Replies can come back out of order (the Python server answers each request on its own). Each request
  // takes a number and a copy of its parameters; a reply that is no longer the newest asked for is dropped,
  // so the verdict, the list, the graph, the link card and the query card always show the same, latest trace.
  // An evidence reply still on its way belongs to the trace this one replaces, and is dropped with it.
  const mine = ++T.asked;
  T.askedEvidence += 1;
  const params = { student: app.sam.id, attempt: app.last.attempt, asOf: T.asOf, excluded: [...T.excluded], need: NEED, clear: CLEAR };
  let reply;
  try {
    reply = await run("trace", params);
  } catch (error) {
    if (mine === T.asked) put($("t-verdict"), h`<p class="sm-failed">The trace did not run: ${error.message}</p>`);
    return false;
  }
  if (mine !== T.asked) return false;
  hideLink();   // a link picked while this reply was on its way belongs to the rows it replaces
  T.run = reply;
  T.rows = T.run.rows;
  T.top = T.rows.find((r) => r.verdict === "suspect") || null;
  window.dispatchEvent(new CustomEvent("studymapper:trace", { detail: reply }));   // the first screen's picture reads it (hero.js)
  if (!keep || !T.rows.some((r) => r.id === T.selected)) T.selected = (T.top || T.rows.find((r) => r.hops === 0) || T.rows[0] || {}).id || null;
  if (!keep) renderPicked(false);
  $("f-ms").textContent = `${msText(T.run.ms)} ms`;
  renderVerdict(before);
  renderCandidates();
  renderCuts();
  draw(animate || change, change);
  if (change) { T.cutAt = performance.now(); showChange(); }   // the new cut button is on the page from now
  renderQuery();
  await renderEvidence();
  return true;
}

// A link can be cut from the evidence card, a screen below the trace: bring what the cut changed back into
// view, and leave the keyboard on the control that undoes it (or, once it is undone, the one that cuts again).
const UNDER_BAR = 88;
function showChange() {
  const verdict = $("t-verdict"), whole = verdict.closest(".sm-trace"), pane = verdict.closest(".sm-pane--side");
  const behavior = reducedMotion() ? "auto" : "smooth";
  // beside the graph the verdict sits in a pane that scrolls: bring it to the pane's top
  if (pane && pane.scrollHeight > pane.clientHeight) pane.scrollTo({ top: Math.max(0, verdict.offsetTop - 14), behavior });
  const stacked = matchMedia("(max-width: 1023px)").matches;
  const target = !stacked && whole.offsetHeight <= window.innerHeight - UNDER_BAR ? whole : verdict;
  const box = target.getBoundingClientRect();
  if (box.top < UNDER_BAR || box.bottom > window.innerHeight) target.scrollIntoView({ block: target === whole ? "center" : "start", behavior });
  const back = [...$("t-cuts").querySelectorAll("button[data-restore]")].pop();
  (back || verdict.querySelector("button[data-cut]") || verdict).focus({ preventScroll: true });
}

function select(id) {
  T.unseen = false;
  T.selected = id;
  hideLink();
  for (const b of $("t-candidates").querySelectorAll("button[data-id]")) {
    b.setAttribute("aria-pressed", String(b.dataset.id === id));
    if (b.dataset.id === id && b.closest("details")) b.closest("details").open = true;
  }
  renderPicked();
  // a screen reader is told the line renderPicked() draws, and not the whole evidence card
  const r = T.rows.find((x) => x.id === id);
  if (r) announce(`${r.name}: ${VERDICT[r.verdict][0]}, ${r.passes} for, ${against(r)} against`);
  light(false);
  frame(true);
  renderEvidence();
}

// Under 1024 px the evidence is a screen below the graph, so a tap on a concept would seem to do nothing:
// this line over the graph names what was picked and leads down to it. The stylesheet hides it on wider screens.
function renderPicked(show = true) {
  const r = show ? T.rows.find((x) => x.id === T.selected) : null;
  put($("t-picked"), r ? h`<span><b>${r.name}</b>: ${VERDICT[r.verdict][0]}, ${r.passes} for, ${against(r)} against</span> <a class="sm-link" href="#t-evidence">See why ↓</a>` : "");
}

// "Run it again" runs the same query on the same answers: the card keeps its place, the keyboard stays on
// the button, and the new timing is marked and said.
async function rerun() {
  const card = $("t-query");
  const main = card.querySelector(".sm-code-main"), top = main ? main.scrollTop : 0;
  const head = card.querySelector(".sm-header"), open = Boolean(head && head.open);
  if (!(await retrace(false, false, true))) return;   // a newer trace was asked for meanwhile: the card is its
  if (open && card.querySelector(".sm-header")) card.querySelector(".sm-header").open = true;
  if (card.querySelector(".sm-code-main")) card.querySelector(".sm-code-main").scrollTop = top;
  if ($("t-rerun")) $("t-rerun").focus({ preventScroll: true });
  for (const t of document.querySelectorAll("#t-query .sm-timing, #t-verdict .sm-timing")) t.classList.add("is-new");
  setTimeout(() => { if ($("t-copied") && T.run) $("t-copied").textContent = `Ran again in ${msText(T.run.ms)} ms`; }, 60);
}

// ----- the answer, the verdict and the controls -----

function renderQuestion() {
  const q = T.question, a = app.last, sam = app.sam.name;
  const chosen = q.options.find((o) => o.id === a.option);
  const right = q.options.find((o) => o.correct);
  const others = q.options.filter((o) => o !== chosen && o !== right);
  // Kept short so the verdict under it is on screen: the right answer and the reasons are one click away.
  put($("t-question"), h`
    <p class="sm-label">${sam}'s last wrong answer, ${day(a.atMs)}</p>
    <p class="stem">${q.stem}</p>
    ${chosen ? h`<div class="sm-answer sm-answer--sam"><span class="mk" aria-hidden="true">✗</span><div><b>${sam} chose</b> ${chosen.text}
      ${chosen.aboutName ? h`<p class="belief">A misunderstanding about ${chosen.aboutName}</p>` : ""}</div></div>` : ""}
    <details class="sm-more"><summary>The right answer, and why</summary>
      ${right ? h`<div class="sm-answer sm-answer--right"><span class="mk" aria-hidden="true">✓</span><div><b>Right</b> ${right.text}</div></div>` : ""}
      <p>${q.reason}</p>${q.quote ? quote(q.quote, q.passageId) : ""}
      ${chosen && chosen.misconception ? h`<p class="belief">${sam}'s choice is the answer of a student who ${lowerFirst(chosen.misconception).replace(/\.$/, "")}.</p>` : ""}
      ${others.map((o) => h`<p class="belief">Also offered: ${o.text}</p>`)}</details>`);
}

// `before` is what the verdict named before a link was cut or put back ({name}, null when it named none).
function renderVerdict(before = null) {
  const node = $("t-verdict");
  const start = T.rows.find((r) => r.hops === 0);
  const from = start ? start.name : "the question's concept";
  const top = T.top, sam = app.sam;
  const found = h`<p class="verdict-found"><code>trace.cypher</code>, <span class="sm-timing">${msText(T.run.ms)} ms</span>, ${whereShort()}</p>`;
  const now = top ? top.name : null;
  const moved = Boolean(before) && before.name !== now;
  const was = !before ? ""
    : h`<p class="verdict-was">${moved ? `Before the change it pointed to ${before.name || "no concept"}.` : "The change did not move the verdict."}</p>`;
  // With a link left out, the planted gap may be out of the walk's reach: the link was what led to it.
  const cuts = T.excluded.length;
  const unreached = cuts && !T.rows.some((r) => r.id === sam.gap)
    ? h`<p class="verdict-check nomatch"><span>With ${cuts === 1 ? "that link" : "those links"} cut, the trace can no longer reach ${conceptName(sam.gap)}, the planted gap. The ${cuts === 1 ? "link" : "links"} carried the diagnosis.</span></p>`
    : null;
  // Sam's answers here are the script's: what a visitor answers in the study section is counted there, not here.
  const scope = h`<p class="verdict-found">Counts ${sam.name}'s scripted answers only. Yours are counted under Study.</p>`;
  node.classList.toggle("none", !top);
  if (!top) {
    put(node, h`<p class="verdict-lead">Traced back from ${from}</p>
      <h3 class="verdict-name${moved ? " is-new" : ""}">${cuts ? "No suspect" : "No suspect yet"}</h3>
      ${was}
      <p class="verdict-why">No concept the trace reached is suspected${T.asOf < app.asOf ? `, counting up to ${day(T.asOf)}` : ""}. A suspect has at least ${word(NEED)} more answers against it than for it, and fewer than ${word(CLEAR)} right answers since the last one against it.</p>
      ${unreached || ""}${found}${scope}`);
    return;
  }
  const lead = top.hops === 0
    ? `${sam.name}'s answers point to the question's own concept`
    : `${Word(top.hops)} ${top.hops === 1 ? "link" : "links"} back, ${sam.name}'s answers point to`;
  const planted = top.id === sam.gap
    ? h`<p class="verdict-check"><span aria-hidden="true">✓</span><span>The gap the script planted. The trace is not told which it is.</span></p>`
    : unreached || h`<p class="verdict-check nomatch"><span>The script planted a different gap: ${conceptName(sam.gap)}.</span></p>`;
  // The chain in words, for whoever cannot read it off the graph: a screen reader, or a phone that shows part of it.
  const path = top.hops ? h`<ol class="sm-path" aria-label="From the question to ${top.name}">${top.chain.map((id, i) =>
    h`<li>${i ? "which needs " : "The question tests "}<b>${conceptName(id)}</b></li>`)}</ol>` : "";
  // The proof that the links decide the answer, where the answer is: leave out the chain's last link and trace again.
  const last = top.links[top.links.length - 1];
  const cut = last ? h`<p class="verdict-cut"><button type="button" class="sm-btn sm-btn--quiet" data-cut="${last.from}>${last.to}">Cut the last link and trace again</button></p>` : "";
  // The evidence, split as the query counts it; what builds on the concept is said when it adds to the case.
  const why = [...split(top), ...(top.downstream > 0 ? [`${later(top.downstream)} on what builds on it`] : [])];
  const said = why.length > 1 ? `${why.slice(0, -1).join(", ")}${why.length > 2 ? "," : ""} and ${why[why.length - 1]}` : why[0];
  put(node, h`<p class="verdict-lead">${lead}</p>
    <h3 class="verdict-name${moved ? " is-new" : ""}">${top.name}</h3>
    ${was}
    ${path}
    ${cut}
    <p class="verdict-why">${said[0].toUpperCase()}${said.slice(1)}.</p>
    ${planted}
    <p class="verdict-next">A lead to check, not a verdict. <a class="sm-link" href="#study">Check it with a question</a></p>
    ${top.hops ? h`<p class="verdict-next"><a class="sm-link" href="#t-evidence">The book's words for each link ↓</a></p>` : ""}
    ${found}${scope}`);
}

function asOfText(i) {
  const s = app.sessions[i - 1], all = app.sessions[app.sessions.length - 1].upTo;
  return i === app.sessions.length ? `${day(s.end)}, all ${all}` : `${day(s.end)}, ${s.upTo} of ${all}`;
}

// Over the graph, where its effect shows: drag back a session and the trace reruns on the answers to then.
function renderControls() {
  const n = app.sessions.length;
  put($("t-controls"), h`<label for="t-asof">Count ${app.sam.name}'s answers up to</label>
    <input id="t-asof" type="range" min="1" max="${n}" step="1" value="${n}" aria-describedby="t-asof-out">
    <output id="t-asof-out" for="t-asof">${asOfText(n)}</output>`);
}

function renderCandidates() {
  const groups = ORDER.map((v) => [v, T.rows.filter((r) => r.verdict === v)]).filter(([, rs]) => rs.length);
  // what orders the suspects, said where there is more than one to order: the first is the one the verdict names
  const ranked = (v, rs) => (v === "suspect" && rs.length > 1 ? "; ranked by that margin plus half the margin on what builds on each" : "");
  // for a screen reader, where a concept sits in the tree: how far back, and which concept needs it
  const place = (r) => (r.hops ? `, ${r.hops} ${r.hops === 1 ? "link" : "links"} back, needed by ${conceptName(r.chain[r.chain.length - 2])}` : "");
  const list = (rs) => h`<ul>${rs.map((r) => h`<li><button type="button" class="cand" data-id="${r.id}" aria-pressed="${String(r.id === T.selected)}">
    <span>${r.name}${r.hops === 0 ? " (the question's)" : ""}<span class="sr-only">${place(r)}</span></span>
    <span class="tally">${r.passes} for, ${against(r)} against</span></button></li>`)}</ul>`;
  const head = (v, rs) => h`<h4>${VERDICT[v][0]} <span class="count">(${rs.length})</span> <span class="note">${VERDICT[v][1]}${ranked(v, rs)}</span></h4>`;
  // the ruled-out concepts are the many and the least in question: folded away unless the picked one is among them
  const fold = (v, rs) => v === "cleared" && groups.length > 1 && rs.length > 3;
  put($("t-candidates"), h`<h3>Every concept the trace reached <span class="count">(${T.rows.length})</span></h3>
    <p class="cands-how"><b>For</b>: right answers to its questions. <b>Against</b>: wrong answers to them, and wrong choices on other questions that show a misunderstanding about it.</p>
    ${groups.map(([v, rs]) => (fold(v, rs)
      ? h`<details class="cands-more"${rs.some((r) => r.id === T.selected) ? raw(" open") : ""}><summary>${head(v, rs)}</summary>${list(rs)}</details>`
      : h`${head(v, rs)}${list(rs)}`))}`);
}

function renderCuts() {
  put($("t-cuts"), T.excluded.length ? h`${T.excluded.map((c) => {
    const [a, b] = c.split(">");
    return h`<span class="cut">Left out: ${conceptName(a)} needs ${conceptName(b)} <button type="button" class="sm-go" data-restore="${c}">Put it back</button></span>`;
  })}` : "");
}

// ----- the graph -----

// Each concept's chain is a shortest one, and the chains share their beginnings, so together they make a
// tree rooted at the question's concept: the walk the query kept.
function elements() {
  const ids = new Set(T.rows.map((r) => r.id));
  const nodes = T.rows.map((r) => ({
    group: "nodes", data: { id: r.id, label: labelOf(r), h: heightOf(r) },
    classes: [r.verdict, r.hops === 0 ? "start" : "", T.top && r.id === T.top.id ? "top" : ""].join(" ").trim(),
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

// Columns by links back. In each column a concept's children sit together, in their parent's order,
// suspects first; each family is placed as near its parent's height as the families above and below
// allow (an isotonic fit: families keep their order and never overlap), so the column stays compact
// and no two families' connectors share a stretch of line.
const KEEP = { suspect: 0, unclear: 1, untested: 2, cleared: 3 };
function layout() {
  const rows = new Map(T.rows.map((r) => [r.id, r]));
  const kids = new Map(T.rows.map((r) => [r.id, []]));
  for (const r of T.rows) {
    const p = r.chain.length > 1 ? r.chain[r.chain.length - 2] : null;
    if (p && kids.has(p)) kids.get(p).push(r.id);
  }
  for (const list of kids.values()) {
    list.sort((a, b) => {
      const x = rows.get(a), y = rows.get(b);
      return KEEP[x.verdict] - KEEP[y.verdict] || y.score - x.score || x.name.localeCompare(y.name);
    });
  }
  const root = (T.rows.find((r) => r.hops === 0) || T.rows[0]).id;
  const ht = new Map(T.rows.map((r) => [r.id, heightOf(r)]));
  const pos = new Map([[root, { x: W / 2, y: 0 }]]);
  let column = [root];
  for (let d = 1; column.length; d++) {
    const families = column.filter((p) => kids.get(p).length).map((p) => {
      const ids = kids.get(p);
      const size = ids.reduce((t, id) => t + ht.get(id), 0) + GAP_IN * (ids.length - 1);
      return { ids, size, want: pos.get(p).y - size / 2, weight: ids.length };
    });
    // pool adjacent violators on the tops, each shifted by what the families above it take up
    let before = 0;
    const pools = [];
    for (const f of families) {
      f.shift = before;
      before += f.size + GAP_FAMILY;
      pools.push({ members: [f], sum: (f.want - f.shift) * f.weight, weight: f.weight });
      while (pools.length > 1) {
        const [a, b] = pools.slice(-2);
        if (a.sum / a.weight <= b.sum / b.weight) break;
        pools.splice(-2, 2, { members: [...a.members, ...b.members], sum: a.sum + b.sum, weight: a.weight + b.weight });
      }
    }
    for (const pool of pools) {
      const s = pool.sum / pool.weight;
      for (const f of pool.members) {
        let y = s + f.shift;
        for (const id of f.ids) { pos.set(id, { x: d * (W + GAP_X) + W / 2, y: y + ht.get(id) / 2 }); y += ht.get(id) + GAP_IN; }
      }
    }
    column = families.flatMap((f) => f.ids);
  }
  // anything the chains do not reach from the root (there should be none) goes under its column
  for (const r of T.rows) {
    if (pos.has(r.id)) continue;
    const below = Math.max(0, ...[...pos.values()].map((p) => p.y)) + 60;
    pos.set(r.id, { x: r.hops * (W + GAP_X) + W / 2, y: below });
  }
  return pos;
}

function draw(animate, change = false) {
  const els = elements();
  // after a cut or a put back, the concepts still reached slide from where they were to where they go
  const from = change && T.cy && !reducedMotion() ? new Map(T.cy.nodes().map((n) => [n.id(), { ...n.position() }])) : null;
  if (!T.cy) {
    const container = $("t-graph");
    T.cy = makeGraph({ container, elements: els, style: style(), maxZoom: 1.4 });
    T.cy.on("tap", "node", (e) => select(e.target.id()));
    T.cy.on("tap", "edge", (e) => showLink(e.target.id(), e.renderedPosition ? e.renderedPosition.x : 0));
    T.cy.on("tap", (e) => { if (e.target === T.cy) hideLink(); });
    T.cy.on("mouseover", "edge", () => { container.style.cursor = "pointer"; });
    T.cy.on("mouseout", "edge", () => { container.style.cursor = ""; });
    T.cy.on("mouseover", "node", (e) => { container.style.cursor = "pointer"; e.target.addClass("hover"); });
    T.cy.on("mouseout", "node", (e) => { container.style.cursor = ""; e.target.removeClass("hover"); });
    zoomControls(container.parentElement, T.cy, () => frame(true, true));
    new ResizeObserver(() => { T.cy.resize(); frame(false); }).observe(container);
  } else {
    T.cy.elements().remove();
    T.cy.add(els);
  }
  T.cy.nodes().panify();   // a drag that starts on a concept moves the graph, as one on the background does
  const positions = layout();
  T.cy.layout({ name: "preset", positions: (node) => positions.get(node.id()), fit: false, animate: false }).run();
  frame(Boolean(from));
  if (from) {
    T.cy.nodes().forEach((n) => {
      const was = from.get(n.id());
      if (!was) return;
      const to = { ...n.position() };
      n.position(was);
      n.animate({ position: to }, { duration: 300, easing: "ease-in-out-cubic" });
    });
  }
  light(animate);
}

// Show the whole tree if its labels can be read at that size. If not, zoom in until they can, keep the chain
// to the picked concept in view, and show as much of the rest as fits around it; a drag moves the rest in.
const readable = () => (PHONE.matches ? 0.9 : 1);
function frame(animate, whole = false) {
  const cy = T.cy;
  if (!cy || cy.elements().empty()) return;
  const w = cy.width(), ht = cy.height();
  // In a closed row the graph's box has no size, and there is nothing to fit to. When the row opens the box
  // takes its size, the ResizeObserver in draw() hears it, and the graph is measured and fitted then.
  if (!w || !ht) return;
  // keep clear of what sits over the graph: the time control on top, the key and the zoom buttons below
  const pane = $("t-graph").parentElement;
  const over = (sel) => {
    const el = pane.querySelector(sel);
    return el && getComputedStyle(el).position === "absolute" ? el.offsetHeight + 24 : 20;
  };
  const side = PHONE.matches ? 8 : 20, READABLE = readable();
  const pad = { l: side, r: side, t: over(".sm-overlay-top"), b: Math.max(over(".sm-legend"), over(".sm-zoom")) };
  const vw = w - pad.l - pad.r, vh = ht - pad.t - pad.b;
  const all = cy.elements().boundingBox();
  const fit = Math.min(vw / all.w, vh / all.h);
  const row = T.rows.find((r) => r.id === T.selected);
  let zoom, x, y;
  if (whole || fit >= READABLE || !row) {
    zoom = Math.min(fit, 1.1);
    x = all.x1 + all.w / 2;
    y = all.y1 + all.h / 2;
  } else {
    zoom = READABLE;
    const chain = cy.collection(row.chain.map((id) => cy.getElementById(id))).boundingBox();
    const keep = (center, lo, hi, half) => (hi - lo > 2 * half ? (lo + hi) / 2 : Math.min(Math.max(center, hi - half), lo + half));
    // a chain wider than the view (a phone) keeps its far end in view: the picked concept and the links into it
    const half = vw / 2 / zoom;
    x = chain.w > 2 * half ? chain.x2 - half : keep(all.x1 + all.w / 2, chain.x1, chain.x2, half);
    y = keep(all.y1 + all.h / 2, chain.y1, chain.y2, vh / 2 / zoom);
  }
  const to = { zoom, pan: { x: pad.l + vw / 2 - zoom * x, y: pad.t + vh / 2 - zoom * y } };
  if (animate && !reducedMotion()) cy.animate(to, { duration: 300, easing: "ease-in-out-cubic" });
  else cy.viewport(to);
}

// The chain to the picked concept, lit one link at a time the first time it is drawn.
function light(animate) {
  const cy = T.cy;
  if (!cy) return;
  const token = ++T.token;
  cy.elements().removeClass("lit focus off");
  if (T.unseen) return;
  const row = T.rows.find((r) => r.id === T.selected);
  if (!row) return;
  const steps = [];
  row.links.forEach((l, i) => {
    steps.push(cy.getElementById(`${l.from}>${l.to}`));
    steps.push(cy.getElementById(row.chain[i + 1]));
  });
  // everything off the chain steps back, so the chain reads as the answer; the question's own concept has no chain
  if (steps.length) cy.elements().difference(cy.collection(steps).union(cy.getElementById(row.chain[0]))).addClass("off");
  const finish = () => cy.getElementById(row.id).addClass("focus");
  if (!animate || reducedMotion()) {
    steps.forEach((e) => e.addClass("lit"));
    finish();
    return;
  }
  steps.forEach((e, i) => setTimeout(() => { if (token === T.token) e.addClass("lit"); }, 140 * i + 240));
  setTimeout(() => { if (token === T.token) finish(); }, 140 * steps.length + 320);
}

// ----- a link, picked in the graph -----

// A click on an arrow shows the link behind it: the relationship as the store holds it, the book's words for
// it, whether a check judged it, and the control that traces again without it. The evidence card lists the
// same for each link of the picked chain, where a keyboard reaches it. `x` is where on the graph the click
// fell: the card takes the other side, so the link stays in sight.
function showLink(id, x = 0) {
  const l = T.rows.flatMap((r) => r.links).find((x) => `${x.from}>${x.to}` === id);
  const box = $("t-link");
  if (!l || !box) return;
  T.cy.edges().removeClass("picked");
  T.cy.getElementById(id).addClass("picked");
  put(box, h`<p class="sm-linkcard__rel"><code>(${conceptName(l.from)})-[:REQUIRES]-&gt;(${conceptName(l.to)})</code></p>
    <p class="link-line"><b>${conceptName(l.from)}</b> needs <b>${conceptName(l.to)}</b> <span class="kind">(${KIND[l.kind] || l.kind})</span></p>
    ${CHECKED[l.origin] ? h`<p class="link-check link-check--${l.origin}">${CHECKED[l.origin]}</p>` : ""}
    ${quote(l.quote, l.passageId)}
    <p class="sm-actions"><button type="button" class="sm-btn sm-btn--quiet" data-cut="${id}">Trace again without this link</button><button type="button" class="sm-go" data-close>Close</button></p>`);
  box.classList.toggle("at-left", x > T.cy.width() / 2);
  box.hidden = false;
  document.addEventListener("keydown", escapeLink);
}
// Escape closes the card wherever the keyboard is: a card opened with the mouse leaves focus on the graph.
const escapeLink = (e) => { if (e.key === "Escape") hideLink(); };
function hideLink() {
  const box = $("t-link");
  document.removeEventListener("keydown", escapeLink);
  if (!box || box.hidden) return;
  box.hidden = true;
  put(box, "");
  if (T.cy) T.cy.edges().removeClass("picked");
}

// ----- the evidence -----

// What the store records of each link on the chain: `reviewed` is one the checks in data/review/ drew and
// judged (a link judged wrong is not followed, so it is never here), `extracted` is one no check drew.
const CHECKED = { reviewed: "Judged right in a check by Claude models, not by a person", extracted: "Not yet checked" };

async function renderEvidence() {
  const node = $("t-evidence");
  const r = T.rows.find((x) => x.id === T.selected);
  if (!r) { put(node, ""); return; }
  // as for the trace: the newest evidence asked for is the one shown, whatever order the replies come in
  const mine = ++T.askedEvidence;
  const ev = await run("evidence", { student: app.sam.id, concept: r.id, asOf: T.asOf });
  if (mine !== T.askedEvidence || T.selected !== r.id) return;
  const sam = app.sam.name;
  // The counts behind the verdict, in the query's own terms: the split, what has come since, and, for a
  // suspect, what its place among the suspects owes to the concepts that need it.
  const touched = r.passes + against(r) > 0;
  const counts = `${split(r).join("; ")}${r.since > 0 && against(r) > 0 ? `; ${r.since} right since the last one against it` : ""}.`;
  const facts = !touched ? "" : h`<p class="ev-split">${counts[0].toUpperCase()}${counts.slice(1)}${
    r.verdict === "suspect" ? ` ${ranking(r)}`
      : r.downstream ? ` On the concepts that need it, one or two links on, ${sam} has ${later(r.downstream, true)}: that orders the list and does not change this verdict.` : ""}</p>`;
  put(node, h`<h3>${r.name}</h3>
    <p class="chip v-${r.verdict}">${VERDICT[r.verdict][0]}: ${r.passes} for, ${against(r)} against</p>
    ${facts}
    ${r.hops === 0 ? h`<h4>The concept the question tests</h4>` : h`
      <h4>How the trace got here</h4>
      <ol class="sm-chain">${r.links.map((l) => h`<li>
        <p class="link-line"><b>${conceptName(l.from)}</b> needs <b>${conceptName(l.to)}</b> <span class="kind">(${KIND[l.kind] || l.kind})</span></p>
        ${CHECKED[l.origin] ? h`<p class="link-check link-check--${l.origin}">${CHECKED[l.origin]}</p>` : ""}
        ${quote(l.quote, l.passageId)}
        <button type="button" class="sm-btn sm-btn--quiet" data-cut="${l.from}>${l.to}">Trace again without this link</button></li>`)}</ol>`}
    <h4>What ${sam}'s answers say about it</h4>
    ${ev.rows.length ? h`<ul class="sm-record">${ev.rows.map(record)}</ul>`
      : h`<p class="muted">None of ${sam}'s answers${T.asOf < app.asOf ? ` up to ${day(T.asOf)}` : ""} touch it.</p>`}
    <p class="sm-tally"><code>evidence.cypher</code> found these in ${msText(ev.ms)} ms.</p>`);
}

function record(x) {
  const right = x.correct;
  const head = x.kind === "answer" ? `${day(x.atMs)}, a question on it` : `${day(x.atMs)}, a question on ${x.testsName}`;
  return h`<li class="${right ? "for" : "against"}"><span class="mark" role="img" aria-label="${right ? "right" : "wrong"}">${right ? "✓" : "✗"}</span><div>
    <p class="when">${head}</p><p>${x.stem}</p>
    ${right ? "" : h`<p class="chose">Chose: ${x.chose}</p>`}
    ${!right && x.kind === "elsewhere" && x.misconception ? h`<p class="belief">Misunderstanding: ${lowerFirst(x.misconception)}</p>` : ""}</div></li>`;
}

// ----- the query -----

// The card opens on the query's code: the comment the file starts with says what it does, and waits one
// click away. Copy takes the whole file, comment and all.
function renderQuery() {
  const r = T.run, sam = app.sam.name;
  const [header, code] = splitHeader(r.text);
  put($("t-query"), h`<h3>The query behind the trace</h3>
    <p><code>trace.cypher</code> ran in <span class="sm-timing">${msText(r.ms)} ms</span>, ${whereShort()}. It walks back from the question's concept along the prerequisite links in use, at most four, keeps one shortest chain to each concept it reaches, and counts ${sam}'s answers on each, and on the concepts that need it.</p>
    <p class="sm-actions"><button type="button" class="sm-btn" id="t-rerun">Run it again</button><button type="button" class="sm-btn sm-btn--quiet" id="t-open">Open it in the console</button><button type="button" class="sm-btn sm-btn--quiet" id="t-copy">Copy the query</button><span class="sr-only" role="status" id="t-copied"></span></p>
    ${header ? h`<details class="sm-more sm-header"><summary>What the query does, in its own comment</summary>
      <pre class="sm-cypher sm-cypher--wrap" tabindex="0" role="group" aria-label="The comment trace.cypher starts with"><code>${cypherLines(header.trimEnd())}</code></pre></details>` : ""}
    <pre class="sm-cypher sm-cypher--wrap sm-code-main" tabindex="0" role="group" aria-label="trace.cypher, from its first MATCH"><code>${cypherLines(code.trimEnd())}</code></pre>
    <p class="sm-params" aria-label="Its parameters">${paramsHTML(r.params)}</p>`);
  renderCore(code.trimEnd());
}

// The two parts of the query that decide the answer, as [first, last] line indexes: the walk back (the UNWIND
// COLLECT subquery that holds ALL SHORTEST, to the line that closes its brace) and the verdict (the CASE that
// ends AS verdict). Found by their text, with comments and quoted text left out of the search. null if either
// is not there, or they are not in that order.
function coreCuts(all) {
  const bare = (line) => line.replace(/'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"/g, "").replace(/\/\/.*$/, "");
  let from = all.findIndex((l) => /\bALL SHORTEST\b/.test(bare(l)));
  while (from >= 0 && !/^\s*UNWIND\s+COLLECT\s*\{/.test(bare(all[from]))) from -= 1;
  if (from < 0) return null;
  let to = from, depth = 0;
  for (; to < all.length; to += 1) {
    for (const c of bare(all[to])) depth += c === "{" ? 1 : c === "}" ? -1 : 0;
    if (depth <= 0) break;
  }
  const end = all.findIndex((l, i) => i > to && /\bEND\s+AS\s+verdict\b/.test(bare(l)));
  let start = end;
  while (start > to && !/\bCASE\b/.test(bare(all[start]))) start -= 1;
  return to < all.length && end >= 0 && start > to ? [[from, to], [start, end]] : null;
}

// The "one Cypher query" screen leads with those two parts, cut from the file the trace has just run, so the
// screen and the query cannot drift apart. Between them a line in the page's own type, not the code's, says
// which lines are left out. A query that no longer has both parts is shown from its start, down to the end of
// its ALL SHORTEST pattern, so a changed query never leaves the box empty.
function renderCore(code) {
  const box = $("st-figure"), pre = $("st-core");
  if (!box || !pre) return;
  const all = code.split("\n"), cuts = coreCuts(all);
  const part = (from, to) => h`<code>${cypherLines(all.slice(from, to + 1).join("\n"))}</code>`;
  if (cuts) {
    const [[a, b], [c, d]] = cuts, out = c - b - 1;   // out: the lines between the two parts
    const gap = out > 1 ? `Lines ${b + 2} to ${c} are left out here` : `Line ${b + 2} is left out here`;
    put(pre, h`${part(a, b)}${out > 0 ? h`<span class="sm-core__gap">${gap}</span>` : ""}${part(c, d)}`);
    pre.setAttribute("aria-label", "Two parts of trace.cypher: the walk back and the verdict");
    $("st-lines").textContent = `Lines ${a + 1} to ${b + 1} and ${c + 1} to ${d + 1} of the query's ${all.length}, after its opening comment: the walk back and the verdict.`;
  } else {
    const at = all.findIndex((l) => l.includes("ALL SHORTEST"));
    let end = at + 1;
    while (at >= 0 && end < all.length && /^\s/.test(all[end])) end += 1;   // the lines the pattern runs on to
    if (at < 0) end = Math.min(all.length, 5);
    put(pre, part(0, end - 1));
    pre.setAttribute("aria-label", "The start of trace.cypher");
    $("st-lines").textContent = `The first ${end} of the query's ${all.length} lines, after its opening comment.`;
  }
  box.hidden = false;
}

async function copyQuery(button) {
  let done = true;
  try { await navigator.clipboard.writeText(T.run.text); } catch (error) { done = false; }
  const said = done ? "Copied" : "Could not copy: select the text";
  button.textContent = said;
  if ($("t-copied")) $("t-copied").textContent = done ? "trace.cypher copied" : said;
  setTimeout(() => { if (button.isConnected) button.textContent = "Copy the query"; }, 1800);
}

function wire() {
  $("t-candidates").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-id]");
    if (b) select(b.dataset.id);
  });
  // a link is cut beside the verdict (its chain's last) or on the evidence card (any link of the picked chain)
  // A cut draws a new "Cut the last link" button where the old one was, so the second click of a double click
  // would cut a second link: a click within 400 ms of the last cut, or of its answer being drawn, is ignored.
  const cut = (e) => {
    const b = e.target.closest("button[data-cut]");
    if (!b || T.excluded.includes(b.dataset.cut) || performance.now() - T.cutAt < CUT_PAUSE) return;
    T.cutAt = performance.now();
    T.excluded.push(b.dataset.cut);
    retrace(false, true);
  };
  $("t-verdict").addEventListener("click", cut);
  $("t-evidence").addEventListener("click", cut);
  $("t-link").addEventListener("click", (e) => { if (e.target.closest("[data-close]")) hideLink(); else cut(e); });
  $("t-cuts").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-restore]");
    if (b) { T.excluded = T.excluded.filter((c) => c !== b.dataset.restore); retrace(false, true); }
  });
  // A link cut on the first screen (hero.js), as the reader opens this trace from it: the same links are left
  // out here, counting the same answers, so the full trace names what the picture named; "Put it back" is here.
  window.addEventListener("studymapper:cut", (e) => {
    const { excluded, asOf } = e.detail || {};
    if (!Array.isArray(excluded)) return;
    const at = app.sessions.findIndex((s) => s.end === asOf);
    const moved = at >= 0 && asOf !== T.asOf;
    if (!moved && excluded.join("|") === T.excluded.join("|")) return;
    if (moved) {
      T.asOf = asOf;
      $("t-asof").value = String(at + 1);
      $("t-asof-out").textContent = asOfText(at + 1);
    }
    T.excluded = [...excluded];
    retrace(false, true);
  });
  $("t-controls").addEventListener("input", (e) => {
    if (e.target.id === "t-asof") $("t-asof-out").textContent = asOfText(Number(e.target.value));
  });
  $("t-controls").addEventListener("change", (e) => {
    if (e.target.id !== "t-asof") return;
    const i = Number(e.target.value);
    $("t-asof-out").textContent = asOfText(i);  // a keyboard step fires change alone
    T.asOf = app.sessions[i - 1].end;
    retrace();
  });
  $("t-query").addEventListener("click", (e) => {
    if (e.target.id === "t-rerun") rerun();
    if (e.target.id === "t-open") openInConsole("trace", T.run.params);
    if (e.target.id === "t-copy") copyQuery(e.target);
  });
}
