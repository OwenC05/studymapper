// Where the page's queries run. config.json says which:
//   "wasm":   Relate's WebAssembly build, in this tab, in a worker (relate-worker.js). The worker rebuilds
//             the store in memory from data/store.json, the statements `python -m studymapper build-site`
//             exported from store/example, and compares counts with that store's: rows written, nodes,
//             relationships, links by status and rules. Counts only, not values. A copy whose counts differ
//             is rebuilt once; if they still differ, startEngine throws a CopyError and the page runs no
//             query on it.
//   "python": the Python process that served the page (`python -m studymapper serve`), with store/example
//             open read-only; each query is sent to /api/run.
// Either way run(cypher, params) answers {columns, rows, ms}, or throws a QueryError with Relate's message.
// say(text) is told how the loading is going.

export class QueryError extends Error {}
export class CopyError extends Error {}

async function json(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`could not load ${url} (${res.status})`);
  return res.json();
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

function wasm(config, say) {
  say("Loading Relate, compiled to WebAssembly, into this tab…");
  const worker = new Worker(new URL("relate-worker.js", import.meta.url), { type: "module" });
  const asked = new Map();   // the queries sent and not yet answered, by number
  let sent = 0;
  let stopped = null;        // why the worker will answer nothing more
  // Queries run one at a time, in the order they are asked.
  const run = (cypher, params = {}) => new Promise((resolve, reject) => {
    if (stopped) { reject(stopped); return; }
    asked.set(++sent, { resolve, reject });
    worker.postMessage({ id: sent, cypher, params: JSON.stringify(params) });
  });
  const answered = ({ id, refused, failed, ...answer }) => {
    const query = asked.get(id);
    asked.delete(id);
    if (refused !== undefined) query.reject(new QueryError(refused));
    else if (failed !== undefined) query.reject(new Error(failed));
    else query.resolve(answer);
  };
  return new Promise((resolve, reject) => {
    const stop = (error) => {
      stopped = error;
      worker.terminate();
      for (const query of asked.values()) query.reject(error);
      asked.clear();
      reject(error);
    };
    worker.onerror = (event) => stop(new Error(event.message || "Relate's worker did not load"));
    worker.onmessage = ({ data }) => {
      if (data.id) answered(data);
      else if (data.done) say(`Rebuilding the example store in this tab: ${data.done} of ${data.of}…`);
      else if (data.again) {
        console.warn(`The copy of the store differs (${data.again.join("; ")}). Rebuilding it once more.`);
        say("This tab's copy of the store did not match the one it was built from. Rebuilding it…");
      } else if (data.ready) resolve({ kind: "wasm", relate: config.relate, store: config.store, ...data.ready, run });
      else if (data.differs) stop(new CopyError(data.differs));
      else stop(new Error(data.failed));
    };
  });
}
