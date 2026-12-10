// The page: start Relate, load what every section needs, then start each section as it comes near the
// screen (or as its address is opened), so the first screen is not kept waiting by the last. A section in a
// row of "Look closer" starts when its row first opens (rows.js); the trace starts at once, because the
// hero and the screen that shows its query read its result.
import { app, fetchJSON, run, put, h, $, msText } from "./util.js";
import { openRow, whenOpened, isRow, landed } from "./rows.js";
import { startEngine, CopyError } from "./engine.js";
import * as trace from "./trace.js";
import * as study from "./study.js";
import * as findgap from "./findgap.js";
import * as explore from "./explore.js";
import * as made from "./made.js";
import * as checks from "./checks.js";
import * as consoleView from "./console.js";
import * as hero from "./hero.js";
import { restore } from "./keep.js";

const SECTIONS = { trace, study, you: findgap, map: explore, made, checks, query: consoleView };
const NEEDS_NO_ENGINE = new Set(["checks"]);   // reads data/ only
const started = new Map();
let ready = false;

function ensure(name) {
  const section = SECTIONS[name];
  if (!section || started.has(name)) return started.get(name);
  if (!ready && !NEEDS_NO_ENGINE.has(name)) return null;
  $(`${name}-wait`)?.remove();   // the line the map or the console was given below
  // landed(): an address that opened this section's row goes to its place again, now that the section is drawn
  const p = section.start().catch((error) => failed(name, error)).then(() => landed(name));
  started.set(name, p);
  return p;
}

function failed(name, error) {
  console.error(error);
  const box = document.createElement("p");
  box.className = "sm-failed";
  box.setAttribute("role", "alert");
  box.textContent = `This part of the page could not load: ${error && error.message ? error.message : error}`;
  // where something in the section still waits, say it there; otherwise under its frame
  const [first, ...rest] = document.querySelectorAll(`#${name} .sm-wait`);
  if (first) {
    first.replaceWith(box);
    for (const w of rest) w.textContent = "Not shown.";
    return;
  }
  const where = document.querySelector(`#${name} .sm-frame`) || document.querySelector(`#${name} .sm-head`);
  if (where) where.after(box);
}

// ----- while Relate starts, and if it does not -----

// The map and the console draw nothing until Relate is ready: give each a line to say so in, taken out
// again as the section starts.
for (const [name, where] of [["map", "#map .sm-pane--graph"], ["query", "#query .sm-editor"]]) {
  const line = document.createElement("p");
  line.className = "sm-wait";
  line.id = `${name}-wait`;
  line.textContent = "Starting Relate in this tab…";
  document.querySelector(where).prepend(line);
}

// Everything that waits on Relate. The checks read data/ only, so they are never told about it.
const waiting = () => [...document.querySelectorAll(".sm-wait")].filter((w) => !w.closest("#checks"));

function say(text) {
  $("engine").textContent = text;
  for (const w of waiting()) {
    w.setAttribute("aria-live", "off");   // the line in #engine is the one read out
    w.textContent = text;
  }
}

const SERVE = h`The same page runs on your own computer with <code>uv run <span class="sm-nw">--locked</span> python -m studymapper serve</code>.`;

// Relate did not start, or its copy of the store was wrong: every panel that needs it says so, with the
// reason and a button to try again.
function down(error) {
  console.error(error);
  const why = error.message || String(error);
  const wrongCopy = error instanceof CopyError;
  const status = $("engine");
  status.classList.add("failed");
  put(status, h`<span class="sm-failed" style="display:block">${wrongCopy
    ? h`This tab's copy of the store does not match the one it was built from, twice over (${why}), so the page shows no answers from it. Reload to try again.`
    : h`Relate could not start here: ${why}.`} ${SERVE}</span>`);
  const title = wrongCopy ? "Not shown: this tab's copy of the store did not match." : "Relate could not start in this tab.";
  for (const [i, w] of waiting().entries()) {
    const box = document.createElement("div");
    box.className = "sm-wait";
    box.style.color = "var(--p-ink)";
    if (i === 0) box.setAttribute("role", "alert");
    put(box, h`<p class="sm-failed" style="overflow-wrap:anywhere"><b>${title}</b> ${why}</p>
      <p style="margin:12px 0"><button type="button" class="sm-btn" data-retry>Try again</button></p>
      <p class="sm-hint">${SERVE}</p>`);
    w.replaceWith(box);
  }
  document.addEventListener("click", (e) => { if (e.target.closest("[data-retry]")) location.reload(); });
  for (const id of ["f-ms", "f-steps"]) $(id).textContent = "not run";
}

// ----- the screen that says the trace is one query -----

// Its middle figure is the trace's own: the concepts it reached, counted from the list the trace section
// draws, so it follows a link left out or an earlier date. All three read as facts, not headlines.
function reachedFigure() {
  const figure = $("f-steps");
  figure.previousElementSibling.textContent = "Concepts this trace reached";
  figure.textContent = "…";
  const list = $("t-candidates");
  new MutationObserver(() => {
    const n = list.querySelectorAll("button[data-id]").length;
    if (n) figure.textContent = String(n);
  }).observe(list, { childList: true, subtree: true });
}
reachedFigure();

// A time of a second or more reads better in seconds.
const took = (ms) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${msText(ms)} ms`);

// Once Relate is ready: what runs the page, and, quietly, that its copy's counts were checked.
function engineLine() {
  const e = app.engine;
  const queries = "answering queries from the trace, map, study loop and console";
  if (e.kind === "wasm") {
    const n = (x) => x.toLocaleString("en-GB");
    const c = e.checked;
    const again = c.first.length ? "; a first copy differed and was thrown away" : "";
    return h`No model runs in it. Relate ${e.relate}, compiled to WebAssembly, runs in this tab${e.thread === "page" ? " on the page's own thread" : ""}, ${queries}.
      <span style="display:block;margin-top:12px;font-size:var(--t-small);color:var(--muted)">Store rebuilt here in ${took(e.loadMs)} (checked: ${n(c.nodes)} nodes and ${n(c.relationships)} relationships, as built${again}).</span>`;
  }
  return h`No model runs in it. Relate ${e.relate} is embedded in the Python process that serves this page, with <code>${e.store}</code> open read-only, ${queries}.`;
}

function facts() {
  const e = app.engine;
  $("f-relate").textContent = e.relate;
  for (const location of document.querySelectorAll("[data-console-location]")) {
    if (e.kind !== "wasm") location.textContent = " that Python opens read-only";
    location.hidden = false;
  }
  if (e.kind !== "wasm") {
    $("f-relate").previousElementSibling.textContent = "Relate, embedded in Python";
    $("f-ms").previousElementSibling.textContent = "The trace, timed in Python";
    // the hero says where Relate runs, and under `serve` that is not the browser
    $("hero-proof").textContent = $("hero-proof").textContent.replace("No server and no model: Relate runs in this tab", "No model: Relate runs in Python on this machine");
  }
}

async function fontsLoaded() {
  if (!document.fonts) return;
  const loads = ['400 12px "Onest"', '500 12px "Onest"'].map((f) => document.fonts.load(f));
  await Promise.race([Promise.all(loads), new Promise((r) => setTimeout(r, 2000))]);
}

// Sam's answers as the script wrote them: the trace starts from the last wrong one and counts the answers
// up to the last one; answers the study section adds later never move these.
function baseline(rows) {
  app.answers = rows;
  app.last = rows.find((a) => !a.correct) || rows[0];
  const ends = new Map();
  for (const a of rows) {
    const s = ends.get(a.session) || { id: a.session, end: 0, count: 0 };
    s.end = Math.max(s.end, a.atMs);
    s.count += 1;
    ends.set(a.session, s);
  }
  app.sessions = [...ends.values()].sort((x, y) => x.end - y.end);
  let n = 0;
  for (const s of app.sessions) { n += s.count; s.upTo = n; }
  app.asOf = app.sessions[app.sessions.length - 1].end;
}

// A section in the main flow starts as it nears the screen, or as its address is opened. One in a row is
// never near the screen while its row is closed: it starts when the row opens, and the rows already open
// (an address opened one as the page loaded) start now.
function watch() {
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) if (e.isIntersecting) { ensure(e.target.id); io.unobserve(e.target); }
  }, { rootMargin: "0px 0px 60% 0px" });
  for (const id of Object.keys(SECTIONS)) if ($(id) && !isRow(id)) io.observe($(id));
  const fromHash = () => { const id = location.hash.slice(1); if (!isRow(id)) ensure(id); };
  window.addEventListener("hashchange", fromHash);
  fromHash();
  whenOpened(ensure);   // again: this time the rows already open are started
}

// openInConsole() in util.js: the console's row opens and comes into view (thousands of pixels: a jump, not a
// glide), and the console loads the query: as it starts, or, if it has started, now.
window.addEventListener("studymapper:open", () => {
  const begun = started.has("query");
  openRow("query");
  if (begun) consoleView.shown();
  history.replaceState(null, "", "#query");
});

// "Open it in the console", under the query's first lines: the trace's own button does it, with the parameters
// the trace last ran with. The button is on the page once the trace has drawn, which is when this one shows.
$("st-open").addEventListener("click", () => $("t-open")?.click());

async function main() {
  // A row can be opened before Relate is ready. The checks read data/ only and draw at once; the others wait
  // (ensure() starts nothing that needs Relate until it is ready) and start from watch().
  whenOpened(ensure);
  try {
    app.engine = await startEngine(say);
    say("Reading the course and Sam's answers from the store…");
    const [sam, passages, map] = await Promise.all([fetchJSON("data/sam.json"), run("passages"), run("map"), fontsLoaded()]);
    app.sam = sam;
    for (const p of passages.rows) app.passages.set(p.id, p);
    app.map = map.rows[0];
    for (const c of app.map.concepts) app.concepts.set(c.id, c);
    app.links = app.map.links;
    baseline((await run("answers", { student: sam.id })).rows);
    await restore(app, study.WRITES);       // after the record is read: the trace above stays on it
  } catch (error) {
    down(error);
    window.__studymapper = { error: String((error && error.message) || error) };
    return;
  }
  put($("engine"), engineLine());
  facts();
  ready = true;
  // For the browser check in CI: run any of the page's queries here, by name.
  window.__studymapper = { ready: true, engine: app.engine.kind, checked: app.engine.checked, run: async (name, params) => (await run(name, params)).rows };
  ensure("trace");
  watch();
}

hero.start();   // the first screen's picture plays from data/hero.json at once; it does not wait for Relate
main();
