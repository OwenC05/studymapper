// Relate in a worker, so that neither rebuilding the store nor a slow query freezes the page. engine.js
// starts it and puts the page's queries to it, one message each.
//
// As it starts, it rebuilds the store in memory from data/store.json, the statements
// `python -m studymapper build-site` exported from store/example, and compares the copy's counts with that
// store's (counts only, not values). A copy whose counts differ is rebuilt once; if they still differ the worker
// says so and answers no query.

function errorText(error) {
  if (typeof error === "string") return error;
  if (error && error.message) return error.code ? `${error.code}: ${error.message}` : error.message;
  return JSON.stringify(error);
}

async function json(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`could not load ${url} (${res.status})`);
  return res.json();
}

// One statement of the rebuild, or of the count that follows it.
function must(db, cypher, params) {
  const envelope = JSON.parse(db.execute(cypher, params ? JSON.stringify(params) : null));
  if (envelope.error) throw new Error(`the store did not rebuild: ${errorText(envelope.error)}`);
  return envelope.rows || [];
}

// A new in-memory store, built from the export's statements and then counted as build-site counted
// store/example. `differs` says which counts are not as they were there, and is empty when all are.
function rebuild(relate, store) {
  const db = new relate.RelateDb();
  const differs = [];
  const of = store.steps.length;
  const started = performance.now();
  let said = -Infinity;
  for (const [i, step] of store.steps.entries()) {
    const rows = must(db, step.q, step.p);
    // A row whose MATCH finds nothing is dropped without an error, so each data statement says what it made.
    if (step.p && rows[0]?.made !== step.p.rows.length) {
      differs.push(`a statement wrote ${rows[0]?.made} of its ${step.p.rows.length} ${step.of}`);
    }
    // how far it has got, a few times a second
    if (i + 1 === of || performance.now() - said > 100) {
      said = performance.now();
      postMessage({ done: i + 1, of });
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

// One of the page's queries: {columns, rows, ms} with Relate's own stats, notifications and plan, or what Relate
// refused it with. `broke` is for an error that
// leaves the store locked, so that it answers nothing more: running out of stack on a very deeply nested query
// does that, and the stack in a worker can be shorter than the page's.
function answer(db, { id, cypher, params }) {
  try {
    const t = performance.now();
    const envelope = JSON.parse(db.execute(cypher, params));
    const ms = performance.now() - t;
    if (envelope.error) return { id, refused: errorText(envelope.error) };
    const rows = envelope.rows || [];
    const { stats, notifications, plan } = envelope;
    return { id, columns: envelope.columns || (rows[0] ? Object.keys(rows[0]) : []), rows, ms, stats, notifications, plan };
  } catch (error) {
    try {
      db.execute("RETURN 1", null);
    } catch {
      return { id, broke: errorText(error) };
    }
    return { id, failed: errorText(error) };
  }
}

async function start() {
  // the store, Relate's WebAssembly and the module that loads it are asked for at once, so they arrive together
  const fetched = json("data/store.json");
  const wasm = fetch("relate/relate_bg.wasm");
  fetched.catch(() => {});   // each is reported where it is awaited
  wasm.catch(() => {});
  const relate = await import("./relate/relate.js");
  await relate.default({ module_or_path: wasm });
  const store = await fetched;
  let copy = rebuild(relate, store);
  const first = copy.differs;
  if (first.length) {
    postMessage({ again: first });
    copy.db.free();
    copy = rebuild(relate, store);
    if (copy.differs.length) {
      postMessage({ differs: copy.differs.join("; ") });
      return;
    }
  }
  const { db, totals } = copy;
  self.onmessage = ({ data }) => postMessage(answer(db, data));
  postMessage({
    ready: {
      loadMs: copy.loadMs,
      steps: store.steps.length,
      // What was counted and found as built; `first` is what a first copy got wrong, if one did.
      checked: { nodes: totals.nodes, relationships: totals.relationships, ms: copy.checkMs, first },
    },
  });
}

start().catch((error) => postMessage({ failed: errorText(error) }));
