// The page: start Relate, load what every section needs, then start each section as it comes near the
// screen (or as its address is opened), so the first screen is not kept waiting by the last.
import { app, fetchJSON, run, put, h, $, msText, reducedMotion } from "./util.js";
import { startEngine, CopyError } from "./engine.js";
import * as trace from "./trace.js";
import * as study from "./study.js";
import * as explore from "./explore.js";
import * as made from "./made.js";
import * as checks from "./checks.js";
import * as consoleView from "./console.js";

const SECTIONS = { trace, study, map: explore, made, checks, query: consoleView };
const NEEDS_NO_ENGINE = new Set(["checks"]);   // reads data/ only
const started = new Map();
let ready = false;

function ensure(name) {
  const section = SECTIONS[name];
  if (!section || started.has(name)) return started.get(name);
  if (!ready && !NEEDS_NO_ENGINE.has(name)) return null;
  const p = section.start().catch((error) => failed(name, error));
  started.set(name, p);
  return p;
}

function failed(name, error) {
  console.error(error);
  const box = document.createElement("p");
  box.className = "sm-failed";
  box.setAttribute("role", "alert");
  box.textContent = `This part of the page could not load: ${error && error.message ? error.message : error}`;
  const where = document.querySelector(`#${name} .sm-frame`) || document.querySelector(`#${name} .sm-head`);
  if (where) where.after(box);
}

function engineLine() {
  const e = app.engine;
  if (e.kind === "wasm") {
    const n = (x) => x.toLocaleString("en-GB");
    const c = e.checked;
    const again = c.first.length ? "; a first copy differed and was thrown away" : "";
    return h`No model runs in it. Relate ${e.relate}, compiled to WebAssembly, rebuilt the store in this tab from ${e.steps} statements in ${msText(e.loadMs)} ms (checked: ${n(c.nodes)} nodes and ${n(c.relationships)} relationships, as built${again}), and every panel on this page is a query on it.`;
  }
  return h`No model runs in it. Relate ${e.relate} is embedded in the Python process that serves this page, with <code>${e.store}</code> open read-only, and every panel on this page is a query on it.`;
}

function facts() {
  const e = app.engine;
  $("f-relate").textContent = e.relate;
  if (e.kind === "wasm") {
    $("f-steps").textContent = String(e.steps);
  } else {
    $("f-relate").previousElementSibling.textContent = "Relate, embedded in Python";
    $("f-steps").previousElementSibling.textContent = "The store, opened read-only";
    $("f-steps").textContent = String(e.store).split(/[\\/]/).slice(-2).join("/");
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

function watch() {
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) if (e.isIntersecting) { ensure(e.target.id); io.unobserve(e.target); }
  }, { rootMargin: "0px 0px 60% 0px" });
  for (const id of Object.keys(SECTIONS)) if ($(id)) io.observe($(id));
  const fromHash = () => ensure(location.hash.slice(1));
  window.addEventListener("hashchange", fromHash);
  fromHash();
}

// openInConsole() in util.js: the console loads the query, then comes into view.
window.addEventListener("studymapper:open", async () => {
  if (started.has("query")) consoleView.shown(); else await ensure("query");
  $("query").scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" });
  history.replaceState(null, "", "#query");
});

async function main() {
  const status = $("engine");
  ensure("checks");
  try {
    app.engine = await startEngine((text) => { status.textContent = text; });
    const [sam, passages, map] = await Promise.all([fetchJSON("data/sam.json"), run("passages"), run("map"), fontsLoaded()]);
    app.sam = sam;
    for (const p of passages.rows) app.passages.set(p.id, p);
    app.map = map.rows[0];
    for (const c of app.map.concepts) app.concepts.set(c.id, c);
    app.links = app.map.links;
    baseline((await run("answers", { student: sam.id })).rows);
  } catch (error) {
    console.error(error);
    status.classList.add("failed");
    const wrongCopy = error instanceof CopyError;
    const here = h`The same page runs on your own computer with <code>uv run <span class="sm-nw">--locked</span> python -m studymapper serve</code>.`;
    put(status, wrongCopy
      ? h`This tab's copy of the store does not match the one it was built from, twice over (${error.message}), so the page shows no answers from it. Reload to try again. ${here}`
      : h`Relate could not start here: ${error.message || error}. ${here}`);
    for (const w of document.querySelectorAll(".sm-wait")) {
      w.textContent = wrongCopy ? "Not shown: this tab's copy of the store did not match." : "Relate could not start in this tab.";
    }
    window.__studymapper = { error: String((error && error.message) || error) };
    return;
  }
  put(status, engineLine());
  facts();
  ready = true;
  // For the browser check in CI: run any of the page's queries here, by name.
  window.__studymapper = { ready: true, engine: app.engine.kind, checked: app.engine.checked, run: async (name, params) => (await run(name, params)).rows };
  ensure("trace");
  watch();
}

main();
