// Where the page's queries run. config.json says which:
//   "wasm":   Relate's WebAssembly build, in this tab, in a worker (relate-worker.js). The worker rebuilds
//             the store in memory from data/store.json, the statements `python -m studymapper build-site`
//             exported from store/example, and compares counts with that store's: rows written, nodes,
//             relationships, links by status and rules. Counts only, not values. A copy whose counts differ
//             is rebuilt once; if they still differ, startEngine throws a CopyError and the page runs no
//             query on it. With ?engine=page in the address, all of that runs on the page's own thread instead.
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

// Where Relate runs when the address does not say. Every browser gets the worker. If one browser's worker proves
// at fault, this is the one line to change, for example by testing navigator.userAgent for Safari.
const byDefault = () => "worker";

// "worker" or "page": ?engine=page or ?engine=worker says which, and the tab keeps that for the visit.
function thread() {
  let asked = new URLSearchParams(location.search).get("engine");
  try {
    if (asked) sessionStorage.setItem("engine", asked);
    else asked = sessionStorage.getItem("engine");
  } catch { /* storage is off: the address alone decides */ }
  return (asked || byDefault()) === "page" ? "page" : "worker";
}

export async function startEngine(say) {
  const config = await json("config.json");
  if (config.engine === "python") return python(config);
  say("Loading Relate, compiled to WebAssembly, into this tab…");
  return thread() === "page" ? onPage(config, say) : inWorker(config, say);
}

// What relate-worker.js's `open` tells while it loads, in the page's words.
function heard(told, say) {
  if (told.done) say(`Rebuilding the example store in this tab: ${told.done} of ${told.of}…`);
  else {
    console.warn(`The copy of the store differs (${told.again.join("; ")}). Rebuilding it once more.`);
    say("This tab's copy of the store did not match the one it was built from. Rebuilding it…");
  }
}

// On the page's own thread, with the worker's code: the way back if a browser's worker fails. A slow query holds
// the page until it ends.
async function onPage(config, say) {
  const { open, answer } = await import("./relate-worker.js");
  const { db, ready, differs } = await open(async (told) => {
    heard(told, say);
    await new Promise((r) => setTimeout(r));   // let the line be drawn
  });
  if (differs !== undefined) throw new CopyError(differs);
  const run = async (cypher, params = {}) => {
    const { id, refused, failed, broke, ...got } = answer(db, { cypher, params: JSON.stringify(params) });
    if (refused !== undefined) throw new QueryError(refused);
    if (broke !== undefined) throw new QueryError(`${broke}. Relate could not go on: reload the page to ask more.`);
    if (failed !== undefined) throw new Error(failed);
    return got;
  };
  return { kind: "wasm", thread: "page", relate: config.relate, store: config.store, ...ready, run };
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

function inWorker(config, say) {
  const asked = new Map();   // the queries asked and not yet answered, by number, in the order asked
  let sent = 0;
  let worker = null;         // null while a worker is still rebuilding the store
  let stopped = null;        // why nothing more will be answered
  // Queries run one at a time, in the order they are asked.
  const run = (cypher, params = {}) => new Promise((resolve, reject) => {
    if (stopped) { reject(stopped); return; }
    const message = { id: ++sent, cypher, params: JSON.stringify(params) };
    asked.set(message.id, { message, resolve, reject });
    worker?.postMessage(message);
  });
  // A new worker, with its own rebuilt copy of the store; resolves once it takes queries.
  const start = (say) => new Promise((resolve, reject) => {
    const next = new Worker(new URL("relate-worker.js", import.meta.url), { type: "module" });
    const stop = (error) => {
      stopped = error;
      next.terminate();
      for (const query of asked.values()) query.reject(error);
      asked.clear();
      reject(error);
    };
    next.onerror = (event) => stop(new Error(event.message || "Relate's worker did not load"));
    next.onmessage = ({ data }) => {
      if (data.id) answered(data);
      else if (data.done || data.again) heard(data, say);
      else if (data.ready) {
        worker = next;
        for (const { message } of asked.values()) worker.postMessage(message);
        resolve(data.ready);
      } else if (data.differs) stop(new CopyError(data.differs));
      else stop(new Error(data.failed));
    };
  });
  const answered = ({ id, refused, failed, broke, ...answer }) => {
    const query = asked.get(id);
    asked.delete(id);
    if (broke !== undefined) {
      // That store answers nothing more. Drop its worker and rebuild in a new one, which takes what is waiting.
      worker.onmessage = null;
      worker.terminate();
      worker = null;
      start(() => {}).catch((error) => console.error(error));
      query.reject(new QueryError(`${broke}. Relate could not go on, so this tab's copy of the store is being `
        + "rebuilt; anything written to it on this visit is gone."));
    } else if (refused !== undefined) query.reject(new QueryError(refused));
    else if (failed !== undefined) query.reject(new Error(failed));
    else query.resolve(answer);
  };
  return start(say).then((ready) => ({ kind: "wasm", thread: "worker", relate: config.relate, store: config.store, ...ready, run }));
}
