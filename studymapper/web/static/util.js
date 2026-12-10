// What the sections share: the engine, the named queries in queries/, and small helpers that keep every
// string from the store escaped when it goes into the page.

export const app = {
  engine: null,
  sam: null,              // data/sam.json: how the invented student was made
  passages: new Map(),    // passage id -> {heading, locator, book}
  concepts: new Map(),    // concept id -> {name, module, ...} from map.cypher
  links: [],              // every prerequisite link, from map.cypher
  // Sam's scripted answers, read once as the page starts, before the study section can add any:
  answers: [],            // newest first, from answers.cypher
  last: null,             // the last wrong one: the answer the trace starts from
  sessions: [],           // {id, end, count, upTo}, in order
  asOf: 0,                // the time of Sam's last scripted answer
  pending: null,          // a query to open in the console: {name, params}
};

export async function fetchJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`could not load ${url} (${res.status})`);
  return res.json();
}

const texts = new Map();
export function queryText(name) {
  if (!texts.has(name)) {
    texts.set(name, fetch(`queries/${name}.cypher`).then((res) => {
      if (!res.ok) throw new Error(`could not load queries/${name}.cypher (${res.status})`);
      return res.text();
    }));
  }
  return texts.get(name);
}

// Run queries/<name>.cypher; the answer keeps the query's text and parameters, so a section can show them.
export async function run(name, params = {}) {
  const text = await queryText(name);
  const answer = await app.engine.run(text, params);
  return { ...answer, name, text, params };
}

// Load a query into the console and bring the console into view (app.js does both).
export function openInConsole(name, params) {
  app.pending = { name, params };
  window.dispatchEvent(new CustomEvent("studymapper:open", { detail: "query" }));
}

// ----- HTML -----
const RAW = Symbol("raw");
export const raw = (s) => ({ [RAW]: String(s) });
function out(v) {
  if (v === null || v === undefined || v === false) return "";
  if (Array.isArray(v)) return v.map(out).join("");
  if (typeof v === "object" && RAW in v) return v[RAW];
  return String(v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}
export function h(strings, ...values) {
  let s = strings[0];
  for (let i = 0; i < values.length; i++) s += out(values[i]) + strings[i + 1];
  return raw(s);
}
export function put(node, content) { node.innerHTML = out(content); }
export const esc = (s) => out(s);
export const $ = (id) => document.getElementById(id);

// ----- Cypher, lightly marked up -----
const KEYWORDS = new Set(("MATCH OPTIONAL WHERE WITH RETURN ORDER BY DESC ASC LIMIT SKIP UNWIND AS AND OR XOR NOT " +
  "IN IS NULL CASE WHEN THEN ELSE END COUNT COLLECT ANY ALL SHORTEST DISTINCT CREATE MERGE SET DELETE DETACH " +
  "REMOVE CALL YIELD SHOW CONSTRAINTS INDEXES EXISTS TRUE FALSE STARTS ENDS CONTAINS").split(" "));
// A colon and a name is a node label or a relationship type where it opens a ( or a [, follows the variable
// that does, or follows another label: (s:Student), [:HAD], (:A:B). After a map's key, {id: 1}, it is not.
const LABEL_BEFORE = /(?:[(\[|]\s*(?:[A-Za-z_]\w*)?|:[A-Za-z_]\w*)$/;
export function cypherHTML(text) {
  const re = /(\/\/[^\n]*)|('(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*")|(\$[A-Za-z_]\w*)|(:[A-Za-z_]\w*)|([A-Za-z_]\w*)/g;
  let html = "", last = 0, m;
  while ((m = re.exec(text))) {
    html += out(text.slice(last, m.index));
    if (m[1]) html += `<span class="c-comment">${out(m[1])}</span>`;
    else if (m[2]) html += `<span class="c-string">${out(m[2])}</span>`;
    else if (m[3]) html += `<span class="c-param">${out(m[3])}</span>`;
    else if (m[4]) html += LABEL_BEFORE.test(text.slice(0, m.index)) ? `:<span class="c-label">${out(m[4].slice(1))}</span>` : out(m[4]);
    else if (KEYWORDS.has(m[5])) html += `<span class="c-key">${m[5]}</span>`;
    else html += out(m[5]);
    last = re.lastIndex;
  }
  return raw(html + out(text.slice(last)));
}

// The same, one block per line, each carrying its indent, so a long line wraps under its own start.
export function cypherLines(text) {
  return raw(text.split("\n").map((line) => {
    const indent = line.length - line.trimStart().length;
    return `<span class="ln" style="--i:${indent}">${cypherHTML(line.trimStart())[RAW]}</span>`;
  }).join(""));
}

// A query's parameters as Cypher names them: $name and its value.
export function paramsHTML(params) {
  return h`${Object.entries(params).map(([k, v]) => h`<span class="p"><b>$${k}</b> ${JSON.stringify(v)}</span>`)}`;
}

// ----- words -----
const DAY = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
export const day = (t) => DAY.format(new Date(t));
export const msText = (x) => (x < 10 ? x.toFixed(1) : String(Math.round(x)));
const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
export const word = (n) => (n >= 0 && n < WORDS.length ? WORDS[n] : String(n));
export const plural = (n, one, many = `${one}s`) => `${word(n)} ${n === 1 ? one : many}`;
export const Word = (n) => { const w = word(n); return w[0].toUpperCase() + w.slice(1); };
export const lowerFirst = (s) => (s ? s[0].toLowerCase() + s.slice(1) : s);
export const BOOK = { ods: "Open Data Structures", erickson: "Algorithms" };
export const KIND = { uses: "the text uses it", assumes: "the text assumes it" };
export function conceptName(id) { const c = app.concepts.get(id); return c ? c.name : id; }
export const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// Rounded as Python rounds (a tie goes to the even number), so the page quotes the README's figures:
// 74 of 80 is 92.5%, shown as 92%.
export const pct = (x) => {
  const v = 100 * x, f = Math.floor(v);
  return `${v - f === 0.5 && f % 2 === 0 ? f : Math.round(v)}%`;
};

// A quote from the course, with where it comes from.
export function quote(text, passageId) {
  const p = app.passages.get(passageId);
  const where = p ? h`<i>${BOOK[p.book] || p.book}</i>, ${p.heading}` : passageId;
  return h`<figure class="sm-quote"><blockquote>${text}</blockquote>
    <figcaption>${p && p.locator ? h`<a href="${p.locator}" rel="noopener">${where}</a>` : where}</figcaption></figure>`;
}

// Where the queries run, in a few words.
export function whereShort() {
  return app.engine.kind === "wasm" ? "by Relate in this tab" : "by Relate in the Python process that serves this page";
}

// The zoom buttons a graph pane carries: the wheel scrolls the page, never the graph.
export function zoomControls(pane, cy, fit) {
  const box = document.createElement("div");
  box.className = "sm-zoom";
  box.setAttribute("role", "group");
  box.setAttribute("aria-label", "Zoom the graph");
  box.innerHTML = `<button type="button" data-z="in" aria-label="Zoom in">+</button>`
    + `<button type="button" data-z="out" aria-label="Zoom out">−</button>`
    + `<button type="button" data-z="fit">Fit</button>`;
  box.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-z]");
    if (!b) return;
    if (b.dataset.z === "fit") { fit(); return; }
    const level = cy.zoom() * (b.dataset.z === "in" ? 1.25 : 0.8);
    const at = { x: cy.width() / 2, y: cy.height() / 2 };
    if (reducedMotion()) cy.zoom({ level, renderedPosition: at });
    else cy.animate({ zoom: { level, renderedPosition: at } }, { duration: 180, easing: "ease-out-cubic" });
  });
  pane.appendChild(box);
}

// The query's leading comment lines, and the code after them.
export const splitHeader = (t) => { const m = t.match(/^(?:\s*\/\/[^\n]*\n)+/); return m ? [m[0], t.slice(m[0].length)] : ["", t]; };
