// The console: any Cypher, run where the page's own queries run. The examples include every named query
// the other sections use, and a few that show more of what Relate does.
import { app, h, put, $, queryText, msText, whereShort } from "./util.js";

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

let list = [];

export async function start() {
  list = examples();
  put($("c-examples"), h`<h3>Try one</h3><ul>${list.map((x, i) => h`<li><button type="button" data-example="${i}">${x.title}<small>${x.note}</small></button></li>`)}</ul>`);
  $("c-examples").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-example]");
    if (b) load(list[Number(b.dataset.example)], b);
  });
  $("c-run").addEventListener("click", runTyped);
  for (const id of ["c-cypher", "c-params"]) {
    $(id).addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); runTyped(); } });
  }
  $("c-note").textContent = app.engine.kind === "wasm"
    ? "A write changes only this tab's copy, until you reload."
    : "The store is open read-only, so Relate refuses writes.";
  if (app.pending) shown(); else await load(list[0], $("c-examples").querySelector("button[data-example]"));
}

export function shown() {
  if (!app.pending) return;
  const { name, params } = app.pending;
  app.pending = null;
  const i = list.findIndex((x) => x.name === name);
  load({ name, params }, i >= 0 ? $("c-examples").querySelector(`button[data-example="${i}"]`) : null);
}

async function load(example, button = null) {
  for (const b of $("c-examples").querySelectorAll("button[data-example]")) {
    if (b === button) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current");
  }
  $("c-cypher").value = example.name ? await queryText(example.name) : example.cypher;
  // one line, a space after each comma and colon, so it wraps between parameters and not inside them
  $("c-params").value = JSON.stringify(example.params || {}, null, 1).replace(/\n\s*/g, " ");
  await runTyped();
}

async function runTyped() {
  const cypher = $("c-cypher").value;
  let params;
  try {
    params = JSON.parse($("c-params").value.trim() || "{}");
  } catch (error) {
    put($("c-result"), h`<p class="error">The parameters are not valid JSON: ${error.message}</p>`);
    return;
  }
  put($("c-result"), h`<p class="summary-line">Running…</p>`);
  try {
    renderResult(await app.engine.run(cypher, params));
  } catch (error) {
    put($("c-result"), h`<p class="error">Relate refused it: ${error.message}</p>`);
  }
}

// A list of plain values stays on one line; a map, or a list of maps, is laid out one key per line.
const flat = (v) => v === null || typeof v !== "object";
function json(v) {
  if (Array.isArray(v) && v.every(flat)) return JSON.stringify(v).replace(/","/g, '", "');
  if (Array.isArray(v)) return `[\n${v.map((x) => ` ${json(x).replace(/\n/g, "\n ")}`).join(",\n")}\n]`;
  return JSON.stringify(v, null, 1);
}

function cell(v) {
  if (v === null || v === undefined) return h`<td class="null">null</td>`;
  if (typeof v === "object") return h`<td class="json">${json(v)}</td>`;
  return h`<td>${String(v)}</td>`;
}

function renderResult(res) {
  const rows = res.rows.slice(0, 500);
  const more = res.rows.length > rows.length ? ` Showing the first ${rows.length}.` : "";
  put($("c-result"), h`<p class="summary-line">${res.rows.length} ${res.rows.length === 1 ? "row" : "rows"} in ${msText(res.ms)} ms, ${whereShort()}.${more}</p>
    ${res.columns.length ? h`<table><thead><tr>${res.columns.map((c) => h`<th scope="col">${c}</th>`)}</tr></thead>
      <tbody>${rows.map((r) => h`<tr>${res.columns.map((c) => cell(r[c]))}</tr>`)}</tbody></table>` : ""}`);
}
