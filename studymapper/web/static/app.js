// The page: start Relate, load what every view needs, and show the view the address asks for.
import { app, fetchJSON, run, put, h, $, msText } from "./util.js";
import { startEngine } from "./engine.js";
import * as trace from "./trace.js";
import * as explore from "./explore.js";
import * as made from "./made.js";
import * as consoleView from "./console.js";

const VIEWS = { trace, map: explore, made, query: consoleView };
const started = new Map();
let ready = false;

const viewName = () => { const v = location.hash.slice(1); return VIEWS[v] ? v : "trace"; };

function show() {
  const name = viewName();
  for (const s of document.querySelectorAll("main > .view")) s.hidden = s.dataset.view !== name;
  for (const a of document.querySelectorAll("nav a")) {
    if (a.dataset.view === name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  if (!ready) return;
  const view = VIEWS[name];
  if (!started.has(name)) started.set(name, view.start().catch((error) => failed(name, error)));
  else if (view.shown) view.shown();
}

function failed(name, error) {
  console.error(error);
  const section = document.querySelector(`main > .view[data-view="${name}"]`);
  const box = document.createElement("p");
  box.className = "waiting";
  box.style.color = "var(--pen)";
  box.style.padding = "1rem 1.5rem";
  box.textContent = `This view could not load: ${error.message || error}`;
  section.prepend(box);
}

function engineLine() {
  const e = app.engine;
  if (e.kind === "wasm") {
    return h`<b>Relate ${e.relate}</b> is running in this tab, compiled to WebAssembly. It rebuilt the example store in memory from ${e.steps} statements in ${msText(e.loadMs)} ms, and every panel below is a query on it.`;
  }
  return h`<b>Relate ${e.relate}</b> is embedded in the Python process that serves this page, with <code>${e.store}</code> open read-only, and every panel below is a query on it.`;
}

async function fontsLoaded() {
  if (!document.fonts) return;
  const loads = ['400 12px "Atkinson Hyperlegible Next"', '700 12px "Atkinson Hyperlegible Next"'].map((f) => document.fonts.load(f));
  await Promise.race([Promise.all(loads), new Promise((r) => setTimeout(r, 2000))]);
}

async function main() {
  window.addEventListener("hashchange", show);
  show();
  const status = $("engine");
  try {
    app.engine = await startEngine((text) => { status.textContent = text; });
    const [sam, passages, map] = await Promise.all([fetchJSON("data/sam.json"), run("passages"), run("map"), fontsLoaded()]);
    app.sam = sam;
    for (const p of passages.rows) app.passages.set(p.id, p);
    app.map = map.rows[0];
    for (const c of app.map.concepts) app.concepts.set(c.id, c);
    app.links = app.map.links;
  } catch (error) {
    console.error(error);
    status.classList.add("failed");
    put(status, h`Relate could not start here: ${error.message || error}. The same page runs on your own computer with <code>uv run --locked python -m studymapper serve</code>.`);
    window.__studymapper = { error: String(error && error.message || error) };
    return;
  }
  put(status, engineLine());
  ready = true;
  // For the browser check in CI: run any of the page's queries here, by name.
  window.__studymapper = { ready: true, engine: app.engine.kind, run: async (name, params) => (await run(name, params)).rows };
  show();
}

main();
