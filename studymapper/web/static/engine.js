// Where the page's queries run. config.json says which:
//   "wasm":   Relate's WebAssembly build, in this tab. The store is rebuilt in memory from data/store.json,
//             the statements `python -m studymapper build-site` exported from store/example.
//   "python": the Python process that served the page (`python -m studymapper serve`), with store/example
//             open read-only; each query is sent to /api/run.
// Either way run(cypher, params) answers {columns, rows, ms}, or throws a QueryError with Relate's message.

export class QueryError extends Error {}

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

async function wasm(config, say) {
  say("Loading Relate, compiled to WebAssembly, into this tab…");
  const relate = await import("./relate/relate.js");
  await relate.default({ module_or_path: new URL("relate/relate_bg.wasm", document.baseURI) });
  const db = new relate.RelateDb();
  say("Rebuilding the example store in this tab's memory…");
  const store = await json("data/store.json");
  const started = performance.now();
  for (const step of store.steps) {
    const envelope = JSON.parse(db.execute(step.q, step.p ? JSON.stringify(step.p) : null));
    if (envelope.error) throw new Error(`the store did not rebuild: ${errorText(envelope.error)}`);
  }
  const loadMs = performance.now() - started;
  return {
    kind: "wasm",
    relate: config.relate,
    store: config.store,
    loadMs,
    steps: store.steps.length,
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
