// Where the page's queries run. config.json says which:
//   "wasm":   Relate's WebAssembly build, in this tab. The store is rebuilt in memory from data/store.json,
//             the statements `python -m studymapper build-site` exported from store/example, and then
//             counted against what that store held. A copy that differs is rebuilt once; if it still
//             differs, startEngine throws a CopyError and the page runs no query on it.
//   "python": the Python process that served the page (`python -m studymapper serve`), with store/example
//             open read-only; each query is sent to /api/run.
// Either way run(cypher, params) answers {columns, rows, ms}, or throws a QueryError with Relate's message.

export class QueryError extends Error {}
export class CopyError extends Error {}

async function json(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`could not load ${url} (${res.status})`);
  return res.json();
}

function errorText(error) {
  if (typeof error === "string") return error;
  if (error && error.message) return error.code ? `${error.code}: ${error.message}` : error.message;
  return JSON.stringify(error);
}

export async function startEngine(say) {
  const config = await json("config.json");
  return config.engine === "python" ? python(config) : wasm(config, say);
}

function python(config) {
  return {
    kind: "python",
    relate: config.relate,
    store: config.store,
    async run(cypher, params = {}) {
      const res = await fetch("api/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cypher, params }),
      });
      const body = await res.json();
      if (body.error) throw new QueryError(body.error);
      return body;
    },
  };
}

// One statement of the rebuild, or of the count that follows it.
function must(db, cypher, params) {
  const envelope = JSON.parse(db.execute(cypher, params ? JSON.stringify(params) : null));
  if (envelope.error) throw new Error(`the store did not rebuild: ${errorText(envelope.error)}`);
  return envelope.rows || [];
}

// A new in-memory store, built from the export's statements and then counted as build-site counted
// store/example. `differs` says what is not as it was there, and is empty when the copy is good.
function rebuild(relate, store) {
  const db = new relate.RelateDb();
  const differs = [];
  const started = performance.now();
  for (const step of store.steps) {
    const rows = must(db, step.q, step.p);
    // A row whose MATCH finds nothing is dropped without an error, so each data statement says what it made.
    if (step.p && rows[0]?.made !== step.p.rows.length) {
      differs.push(`a statement wrote ${rows[0]?.made} of its ${step.p.rows.length} ${step.of}`);
    }
  }
  const loadMs = performance.now() - started;
  const totals = {};
  for (const check of store.checks) {
    const here = Object.fromEntries(must(db, check.q).map((r) => [r.name, r.count]));
    for (const name of new Set([...Object.keys(check.counts), ...Object.keys(here)])) {
      if (here[name] !== check.counts[name]) differs.push(`${name}: ${here[name] || 0}, not ${check.counts[name] || 0}`);
    }
    totals[check.what] = Object.values(here).reduce((sum, n) => sum + n, 0);
  }
  return { db, differs, totals, loadMs, checkMs: performance.now() - started - loadMs };
}

async function wasm(config, say) {
  say("Loading Relate, compiled to WebAssembly, into this tab…");
  const relate = await import("./relate/relate.js");
  await relate.default({ module_or_path: new URL("relate/relate_bg.wasm", document.baseURI) });
  say("Rebuilding the example store in this tab's memory…");
  const store = await json("data/store.json");
  let copy = rebuild(relate, store);
  const first = copy.differs;
  if (first.length) {
    console.warn(`The copy of the store differs (${first.join("; ")}). Rebuilding it once more.`);
    say("This tab's copy of the store did not match the one it was built from. Rebuilding it…");
    copy.db.free();
    copy = rebuild(relate, store);
    if (copy.differs.length) throw new CopyError(copy.differs.join("; "));
  }
  const { db } = copy;
  return {
    kind: "wasm",
    relate: config.relate,
    store: config.store,
    loadMs: copy.loadMs,
    steps: store.steps.length,
    // What was counted and found as built; `first` is what a first copy got wrong, if one did.
    checked: { nodes: copy.totals.nodes, relationships: copy.totals.relationships, ms: copy.checkMs, first },
    async run(cypher, params = {}) {
      const t = performance.now();
      const envelope = JSON.parse(db.execute(cypher, JSON.stringify(params)));
      const ms = performance.now() - t;
      if (envelope.error) throw new QueryError(errorText(envelope.error));
      const rows = envelope.rows || [];
      const columns = envelope.columns || (rows[0] ? Object.keys(rows[0]) : []);
      return { columns, rows, ms };
    },
  };
}
