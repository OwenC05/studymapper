// The console: any Cypher, run where the page's own queries run. The examples include every named query
// the other sections use, and a few that show more of what Relate does.
import { app, h, put, $, queryText, msText, whereShort, splitHeader, reducedMotion } from "./util.js";
import { announce } from "./announce.js";

function examples() {
  const sam = app.sam.name, student = app.sam.id, asOf = app.asOf;
  return [
    { title: `The trace of ${sam}'s last wrong answer`, note: "trace.cypher, the diagnosis", name: "trace",
      params: { student, attempt: app.last.attempt, asOf, excluded: [], need: 3, clear: 2 } },
    { title: `What ${sam}'s answers say about one concept`, note: "evidence.cypher", name: "evidence",
      params: { student, concept: "heap-property", asOf } },
    { title: `${sam}'s score on each concept`, note: "mastery.cypher, worked out as it reads the answers", name: "mastery",
      params: { student, asOf } },
    { title: `What ${sam} is ready to learn next`, note: "ready_next.cypher", name: "ready_next", params: { student, asOf } },
    { title: "Everything that rests on the heap property", note: "a path pattern of any length",
      cypher: "MATCH (c:Concept)-[:REQUIRES {status: 'active'}]->+(:Concept {id: $id})\nRETURN DISTINCT c.name AS concept, c.position AS position\nORDER BY position",
      params: { id: "heap-property" } },
    { title: "The concepts most needed by others", note: "a count over links",
      cypher: "MATCH (c:Concept)<-[:REQUIRES {status: 'active'}]-(later:Concept)\nRETURN c.name AS concept, count(later) AS neededBy\nORDER BY neededBy DESC, concept\nLIMIT 10",
      params: {} },
    { title: "Wrong answers that point to an earlier idea", note: "a misunderstanding about another concept",
      cypher: "MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(a:Attempt {correct: false})\n      -[:ANSWERS]->(:Question)-[:TESTS]->(tested:Concept),\n      (a)-[:CHOSE]->(:Option)-[:SHOWS]->(m:Misconception)-[:ABOUT]->(about:Concept)\nWHERE about <> tested\nRETURN tested.name AS questionOn, about.name AS pointsTo, m.text AS belief\nORDER BY a.atMs",
      params: { student } },
    { title: "Search the course text", note: "Relate's full-text index on passages",
      cypher: "CALL db.index.fulltext.queryNodes('passage_text', $words) YIELD node, score\nRETURN node.heading AS passage, score\nLIMIT 5",
      params: { words: "priority queue" } },
    { title: "Links the check rejected", note: "kept in the store, never followed",
      cypher: "MATCH (a:Concept)-[r:REQUIRES {status: 'rejected'}]->(b:Concept)\nRETURN a.name AS concept, b.name AS needs, r.quote AS words\nORDER BY concept",
      params: {} },
    { title: "What the store holds", note: "labels.cypher, every kind of node", name: "labels", params: {} },
    { title: "The rules Relate keeps on the store", note: "constraints.cypher", name: "constraints", params: {} },
    // In the tab the store takes writes, so a rule is what refuses one. `serve` opens it read-only, and there
    // a write the rules allow is refused too (one that breaks a rule gets that rule's error first).
    app.engine.kind === "wasm"
      ? { title: "Try a write the rules refuse", note: "a concept with no id",
          cypher: "CREATE (:Concept {name: 'A concept with no id'})", params: {} }
      : { title: "Try a write on the read-only store", note: "one the rules allow, refused all the same",
          cypher: "CREATE (:Concept {id: 'a-new-concept', name: 'A new concept'})", params: {} },
  ];
}

// The rules and the refused write come right after the trace, so they are in view without scrolling the list.
function rulesNext([first, ...rest]) {
  const isRule = (x) => x.name === "constraints" || (x.cypher || "").startsWith("CREATE ");
  return [first, ...rest.filter(isRule), ...rest.filter((x) => !isRule(x))];
}

let list = [];
let latest = 0;       // the run whose answer may be shown
let copied = 0;

export async function start() {
  list = rulesNext(examples());
  put($("c-examples"), h`<h3>Try one</h3><ul>${list.map((x, i) => h`<li><button type="button" data-example="${i}">${x.title}<small>${x.note}</small></button></li>`)}</ul>`);
  $("c-examples").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-example]");
    if (b) load(list[Number(b.dataset.example)], b, "tap");
  });
  $("c-run").addEventListener("click", () => runTyped(true));
  $("c-copy").addEventListener("click", copy);
  for (const id of ["c-cypher", "c-params"]) {
    $(id).addEventListener("keydown", (e) => {
      if (e.key !== "Enter" || !(e.ctrlKey || e.metaKey)) return;
      e.preventDefault();
      if (!$("c-run").disabled) runTyped(true);
    });
    // once edited, the box is no longer the example
    $(id).addEventListener("input", () => mark(null));
  }
  $("c-cypher").addEventListener("input", () => { $("c-about").hidden = true; });
  $("c-note").textContent = app.engine.kind === "wasm"
    ? "Writes stay in this tab until you reload."
    : "The store is read-only: writes are refused.";
  if (app.pending) shown(); else await load(list[0], $("c-examples").querySelector("button[data-example]"));
}

export function shown() {
  if (!app.pending) return;
  const { name, params } = app.pending;
  app.pending = null;
  const i = list.findIndex((x) => x.name === name);
  load({ name, params }, i >= 0 ? $("c-examples").querySelector(`button[data-example="${i}"]`) : null, "open");
}

function mark(button) {
  for (const b of $("c-examples").querySelectorAll("button[data-example]")) {
    if (b === button) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current");
  }
}

// how: "tap" on an example, "open" from another section, or nothing as the page loads
async function load(example, button = null, how = "") {
  mark(button);
  // the code first; the file's own comments wait behind "What this query does"
  const [header, code] = splitHeader(example.name ? await queryText(example.name) : example.cypher);
  const box = $("c-cypher");
  box.value = code;
  $("c-about").hidden = !header;
  $("c-about").open = false;
  $("c-about").querySelector("p").textContent = header.replace(/\r/g, "").replace(/^\s*\/\/ ?/gm, "").trim();
  // one line, a space after each comma and colon, so it wraps between parameters and not inside them
  $("c-params").value = JSON.stringify(example.params || {}, null, 1).replace(/\n\s*/g, " ");
  box.setSelectionRange(0, 0);
  box.scrollTop = box.scrollLeft = 0;
  // opened from another section: the keyboard goes where the query is (on touch, not into a field)
  if (how === "open") $(matchMedia("(pointer: coarse)").matches ? "c-result" : "c-cypher").focus({ preventScroll: true });
  await runTyped(how === "tap", how !== "");
}

// byHand: a press on Run or an example, which the result should answer where it can be seen.
// say: a visitor asked for this run, so a screen reader is told how it ended; the run as the page loads is not said
async function runTyped(byHand = false, say = byHand) {
  const turn = ++latest;
  const cypher = $("c-cypher").value;
  const button = $("c-run");
  let params;
  try {
    params = JSON.parse($("c-params").value.trim() || "{}");
  } catch (error) {
    button.disabled = false;
    answered(h`<p class="error">The parameters are not valid JSON: ${error.message}</p>`, byHand, say);
    return;
  }
  const hadFocus = document.activeElement === button;
  button.disabled = true;
  const slow = setTimeout(() => {
    put($("c-result"), h`<p class="summary-line">Running…</p>`);
    if (say) announce($("c-result").textContent);
  }, 150);
  // let the greyed button paint first: Relate in this tab may hold this thread while it works
  await new Promise((r) => setTimeout(r, 30));
  let content;
  try {
    content = table(await app.engine.run(cypher, params));
  } catch (error) {
    content = h`<p class="error">Relate refused it: ${error.message}</p>`;
  }
  clearTimeout(slow);
  if (turn !== latest) return;
  button.disabled = false;
  if (hadFocus && document.activeElement === document.body) button.focus({ preventScroll: true });
  answered(content, byHand, say);
}

function answered(content, byHand, say) {
  const result = $("c-result");
  put(result, content);
  result.scrollTop = result.scrollLeft = 0;
  // the panel's own first line: how many rows and how long, or the error
  if (say) announce(result.firstElementChild.textContent);
  if (!byHand) return;
  result.firstElementChild.classList.add("is-new");
  reveal(result);
}

// Under 1280 the result can sit past the fold: bring it up, moving the page and none of the panes.
function reveal(el) {
  if (!matchMedia("(max-width: 1279px)").matches) return;
  const box = el.getBoundingClientRect();
  const top = document.querySelector(".nav").getBoundingClientRect().bottom + 8;
  const by = box.top < top ? box.top - top : Math.max(0, Math.min(box.bottom - innerHeight, box.top - top));
  if (by) window.scrollBy({ top: by, behavior: reducedMotion() ? "auto" : "smooth" });
}

async function copy() {
  const button = $("c-copy");
  try {
    await navigator.clipboard.writeText($("c-cypher").value);
    button.textContent = "Copied";
  } catch {
    $("c-cypher").select();       // no clipboard here: leave it selected for the keys
    button.textContent = "Selected: copy it";
  }
  clearTimeout(copied);
  copied = setTimeout(() => { button.textContent = "Copy the query"; }, 1600);
}

// ----- the result -----
// A node, a link and a path are shaped one way by Relate in the tab and another by the Python client
// behind `serve`; both are read here.
const flat = (v) => v === null || typeof v !== "object";
const isNode = (v) => !flat(v) && Array.isArray(v.labels) && !flat(v.properties);
const isLink = (v) => !flat(v) && typeof v.type === "string" && "start_node" in v;

function asPath(v) {
  if (Array.isArray(v)) {
    const alternates = v.length > 2 && v.length % 2 === 1 && v.every((x, i) => (i % 2 ? isLink(x) : isNode(x)));
    return alternates ? { nodes: v.filter((x, i) => !(i % 2)), links: v.filter((x, i) => i % 2) } : null;
  }
  return Array.isArray(v.nodes) && Array.isArray(v.relationships) && v.nodes.every(isNode)
    ? { nodes: v.nodes, links: v.relationships } : null;
}

const cut = (s) => (s.length > 36 ? `${s.slice(0, 35)}…` : s);
const keys = (map) => { const k = Object.keys(map); return `{${k.slice(0, 3).join(", ")}${k.length > 3 ? ", …" : ""}}`; };
function nodeText(node) {
  const p = node.properties;
  const name = p.name ?? p.title ?? p.heading ?? p.stem ?? p.text ?? p.id;
  return `(:${node.labels.join(":")}${name === undefined ? "" : ` "${cut(String(name))}"`})`;
}

// One line that says what a nested value is, in Cypher's own shapes.
function gist(v) {
  if (isNode(v)) return nodeText(v);
  if (isLink(v)) return `(…)-[:${v.type}]->(…)`;
  const path = asPath(v);
  if (path) {
    const [first, last] = [path.nodes[0], path.nodes[path.nodes.length - 1]];
    if (path.links.length !== 1) return `${nodeText(first)} … ${path.links.length} links … ${nodeText(last)}`;
    const forward = path.links[0].start_node === first.id;
    return `${nodeText(first)}${forward ? "" : "<"}-[:${path.links[0].type}]-${forward ? ">" : ""}${nodeText(last)}`;
  }
  if (!Array.isArray(v)) return keys(v);
  const more = v.length > 1 ? `, and ${v.length - 1} more` : "";
  if (v.every(isNode)) return `[${nodeText(v[0])}${more}]`;
  if (v.every(isLink)) return `[(…)-[:${v[0].type}]->(…)${more}]`;
  if (v.every((x) => !flat(x) && !Array.isArray(x))) return `[${v.length > 1 ? `${v.length} × ` : ""}${keys(v[0])}]`;
  return `[${v.length} values]`;
}

const oneLine = (list) => JSON.stringify(list).replace(/","/g, '", "');
const opened = (summary, v) => h`<details><summary>${summary}</summary><pre>${JSON.stringify(v, null, 1)}</pre></details>`;

function cell(v) {
  if (v === null || v === undefined) return h`<td class="null">null</td>`;
  if (typeof v !== "object") return h`<td>${String(v)}</td>`;
  // a list of plain values is shown as it is, on one line, and opens when it runs long
  if (Array.isArray(v) && v.every(flat)) {
    const line = oneLine(v);
    return h`<td class="list">${line.length > 28 ? opened(line, v) : line}</td>`;
  }
  return h`<td class="json">${opened(gist(v), v)}</td>`;
}

// Plain values first, so the answer is not pushed off to the side by a column of lists. The trace's name and
// verdict lead.
function ordered(res) {
  const nested = new Set(res.columns.filter((c) => res.rows.some((r) => !flat(r[c] ?? null))));
  const lead = res.columns.includes("verdict") ? ["name", "verdict"] : [];
  const rank = (c) => (nested.has(c) ? lead.length + 1 : lead.includes(c) ? lead.indexOf(c) : lead.length);
  return [...res.columns].sort((a, b) => rank(a) - rank(b));
}

function table(res) {
  const rows = res.rows.slice(0, 500);
  const more = res.rows.length > rows.length ? ` Showing the first ${rows.length}.` : "";
  const columns = ordered(res);
  return h`<p class="summary-line">${res.rows.length} ${res.rows.length === 1 ? "row" : "rows"} in ${msText(res.ms)} ms, ${whereShort()}.${more}</p>
    ${columns.length ? h`<table aria-label="Query result"><thead><tr>${columns.map((c) => h`<th scope="col">${c}</th>`)}</tr></thead>
      <tbody>${rows.map((r) => h`<tr>${columns.map((c) => cell(r[c]))}</tr>`)}</tbody></table>` : ""}`;
}
