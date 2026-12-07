// What the views share: the engine, the named queries in queries/, and small helpers that keep every
// string from the store escaped when it goes into the page.

export const app = {
  engine: null,
  sam: null,              // data/sam.json: how the invented student was made
  passages: new Map(),    // passage id -> {heading, locator, book}
  concepts: new Map(),    // concept id -> {name, module, ...} from map.cypher
  links: [],              // every prerequisite link, from map.cypher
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

// Run queries/<name>.cypher; the answer keeps the query's text and parameters, so a view can show them.
export async function run(name, params = {}) {
  const text = await queryText(name);
  const answer = await app.engine.run(text, params);
  return { ...answer, name, text, params };
}

export function openInConsole(name, params) {
  app.pending = { name, params };
  location.hash = "query";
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
export function cypherHTML(text) {
  const re = /(\/\/[^\n]*)|('(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*")|(\$[A-Za-z_]\w*)|([A-Za-z_]\w*)/g;
  let html = "", last = 0, m;
  while ((m = re.exec(text))) {
    html += out(text.slice(last, m.index));
    if (m[1]) html += `<span class="c-comment">${out(m[1])}</span>`;
    else if (m[2]) html += `<span class="c-string">${out(m[2])}</span>`;
    else if (m[3]) html += `<span class="c-param">${out(m[3])}</span>`;
    else if (KEYWORDS.has(m[4]) ) html += `<span class="c-key">${m[4]}</span>`;
    else html += out(m[4]);
    last = re.lastIndex;
  }
  return raw(html + out(text.slice(last)));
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
export const KIND = { uses: "uses it", assumes: "assumes it is known" };
export function conceptName(id) { const c = app.concepts.get(id); return c ? c.name : id; }
export const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// A quote from the course, with where it comes from.
export function quote(text, passageId) {
  const p = app.passages.get(passageId);
  const where = p ? h`<i>${BOOK[p.book] || p.book}</i>, ${p.heading}` : passageId;
  return h`<figure class="book"><blockquote><span class="said">${text}</span></blockquote>
    <figcaption>${p && p.locator ? h`<a href="${p.locator}" rel="noopener">${where}</a>` : where}</figcaption></figure>`;
}

// Where the queries run, in a sentence.
export function whereShort() {
  return app.engine.kind === "wasm" ? "by Relate in this tab" : "by Relate in the Python process that serves this page";
}
