// The study section's own writes, kept in this browser so that a reload does not lose them. Nothing is sent
// anywhere. One localStorage entry holds a log of the writes in order, each the name of one of the page's fixed
// write statements (study.js) and its parameters, never a statement, and says which copy of the course it was
// made against. It is replayed after the tab's copy of the store has been counted as built, into a copy of that
// course only, with every parameter's shape checked first. A log that cannot be read, or cannot be replayed
// whole, is removed, and the store is the one as built.
//
// What this tab has written is also held in memory, to be put back if Relate has to rebuild its store:
// engine.js does that after an error that leaves the store locked. Under `serve` the store is read-only, so
// nothing is written and nothing is kept.

const KEY = "studymapper:answers";
const FAILED = "studymapper:answers-not-restored";   // carried over the one reload a failed replay takes
const MAX_WRITES = 500;
const MAX_CHARS = 200_000;
// how engine.js's error ends when the writes made to the store are gone, and what is true once they are back
const GONE = /is being rebuilt; anything written to it on this visit is gone\.$/;
const BACK = "was rebuilt; what you wrote in the study section has been put back, and anything else written to it on this visit is gone.";

const SHAPES = {
  id: (v) => typeof v === "string" && /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}$/.test(v),
  ms: (v) => Number.isSafeInteger(v) && v >= 0 && v < 8.64e15,    // a time a Date can hold
  flag: (v) => typeof v === "boolean",
  text: (v) => typeof v === "string" && v.length > 0 && v.length <= 4000,
  positions: (v) => Array.isArray(v) && v.length > 0 && v.length <= 20 && v.every((n) => Number.isSafeInteger(n) && n >= 0),
};

const NOTES = {
  unreadable: "The answers kept in this browser could not be read, so they were removed.",
  other: "The answers kept in this browser were made with another copy of the course, so they were removed.",
  failed: "The answers kept in this browser could not be restored, so they were removed.",
};

let table = {};          // study.js's writes by name: {q, params, key, needs, makes}
let storage = null;      // window.localStorage, where it can be used
let relate = "";         // Relate's version
let course = null;       // a promise of the identity of the course this page was built with, once asked for
let applied = [];        // what this tab's store holds beyond the store as built: {name, params, ms}
let mode = "none";       // "none": the page writes nothing; "on": writes are kept; "off": no more will be
let note = "";           // why a kept log was removed

// An entry this page can have made: one of its writes, with exactly that write's parameters.
function fits(entry) {
  if (!entry || !Object.hasOwn(table, entry.name)) return false;
  const shape = table[entry.name].params;
  const params = Object.entries(entry.params ?? {});
  return params.length === Object.keys(shape).length
    && params.every(([key, value]) => Object.hasOwn(shape, key) && SHAPES[shape[key]](value));
}

// The log a string holds, or null: not JSON, not a log, too big, or an entry that does not fit.
export function read(raw) {
  try {
    if (raw.length > MAX_CHARS) return null;
    const log = JSON.parse(raw);
    if (log.v !== 1 || typeof log.course !== "string" || !Array.isArray(log.writes) || log.writes.length > MAX_WRITES) return null;
    return log.writes.every(fits) ? log : null;
  } catch {
    return null;
  }
}

// Which copy of the course a log belongs to: Relate's version and a hash (FNV-1a) of the export the page
// rebuilds the store from. The export is the same from build to build while the course and Relate are.
async function courseId() {
  const res = await fetch("data/store.json");
  if (!res.ok) throw new Error(`could not load data/store.json (${res.status})`);
  const text = await res.text();
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) hash = Math.imul(hash ^ text.charCodeAt(i), 0x01000193);
  return `${relate} ${text.length} ${(hash >>> 0).toString(16)}`;
}

// asked for once; after a failure, asked for again
const identity = () => (course ??= courseId().catch((error) => { course = null; throw error; }));

// Did a write make what it says it makes? The statement returns how many times it wrote. Where the engine also
// passes on Relate's own count of what was created (`stats`), that must agree: one node, or each tick's link.
export function wrote(name, params, { rows, stats }) {
  const { makes } = table[name];
  const n = makes ? makes(params) : 1;
  return rows[0]?.made === n && (!stats || (makes ? stats.relationships_created : stats.nodes_created) === n);
}

// Run writes on a store, in order, waiting for each.
async function replay(run, writes) {
  for (const entry of writes) {
    const answer = await run(table[entry.name].q, entry.params);
    if (!wrote(entry.name, entry.params, answer)) throw new Error(`a kept ${entry.name} wrote nothing`);
    entry.ms = answer.ms;
  }
}

// Load the page again, and read nothing more from this copy of the store, which may hold part of the writes.
async function startAgain(error) {
  console.warn("The answers kept in this browser could not be put back.", error);
  location.reload();
  await new Promise(() => {});
}

// engine.js rebuilds the store in a new worker after an error that locks it, and says what was written is gone.
// This tab's writes are put back before that error is passed on, and it then says what is true. Queries are sent
// one at a time (Relate runs them so anyway), so that none reads the new store before the writes are back.
function watch(engine) {
  const run = engine.run;
  let last = Promise.resolve();
  engine.run = (cypher, params) => {
    const turn = last.then(async () => {
      try {
        return await run(cypher, params);
      } catch (error) {
        if (applied.length && GONE.test(error.message)) {
          // should that fail, the new page replays the log on the store as built, or removes it
          await replay(run, applied).catch(startAgain);
          error.message = error.message.replace(GONE, BACK);
        }
        throw error;
      }
    });
    last = turn.catch(() => {});
    return turn;
  };
}

function drop(why) {
  storage.removeItem(KEY);
  note = why;
}

// app.js, once the store is built, counted as built and read: put the kept writes back before any section
// reads it. It never throws.
export async function restore(app, writes) {
  table = writes;
  if (app.engine.kind !== "wasm") return;
  relate = app.engine.relate;
  const run = app.engine.run;
  watch(app.engine);
  try {
    if (sessionStorage.getItem(FAILED)) note = NOTES.failed;
    sessionStorage.removeItem(FAILED);
  } catch { /* storage is off: said below */ }
  mode = "on";
  let log = null;
  try {
    storage = window.localStorage;
    const raw = storage.getItem(KEY);
    if (raw !== null) {
      const found = read(raw);
      if (!found) drop(NOTES.unreadable);
      else if (found.course !== await identity()) drop(NOTES.other);
      else log = found;
    }
    storage.setItem(`${KEY}-test`, "1");     // a full disk, or some private windows, read and will not write
    storage.removeItem(`${KEY}-test`);
    identity().catch(() => {});              // asked for now, so that the first answer does not wait for it
  } catch (error) {
    console.warn("Answers will not be kept in this browser.", error);
    mode = "off";
  }
  if (!log) return;
  try {
    await replay(run, log.writes);
    applied = log.writes;
  } catch (error) {
    try {
      storage.removeItem(KEY);
      sessionStorage.setItem(FAILED, "1");   // for the line on the new page
    } catch { /* the new page finds the log again, or nothing */ }
    await startAgain(error);
  }
}

// An entry, after whatever it hangs on that the log does not hold: another tab may have had the log forgotten.
function withNeeds(entry, writes) {
  const first = Object.entries(table[entry.name].needs ?? {}).flatMap(([name, param]) => {
    const made = (e) => e.name === name && e.params[table[name].key] === entry.params[param];
    const mine = !writes.some(made) && applied.find(made);
    return mine ? withNeeds(mine, writes) : [];
  });
  return [...first, { name: entry.name, params: entry.params }];
}

// study.js, after a write the store made: hold it, and add it to the browser's log.
export async function add(name, params, ms) {
  applied.push({ name, params, ms });
  if (mode !== "on") return;
  try {
    const id = await identity();
    const raw = storage.getItem(KEY);
    let log = raw === null ? null : read(raw);
    if (!log || log.course !== id) log = { v: 1, course: id, writes: [] };
    log.writes.push(...withNeeds({ name, params }, log.writes));
    const text = JSON.stringify(log);
    if (!read(text)) throw new Error("the log is full, or would not read back");
    storage.setItem(KEY, text);
  } catch (error) {
    console.warn("Answers will not be kept in this browser.", error);
    mode = "off";
  }
}

// "Forget them": remove the log and load the page again, whose store is then the one as built.
export function forget() {
  try { storage?.removeItem(KEY); } catch { /* nothing there can be removed */ }
  location.reload();
}

// The writes this browser's log holds now.
export function stored() {
  try { return read(storage?.getItem(KEY) ?? "")?.writes ?? []; } catch { return []; }
}

export const written = () => applied;              // what this tab's store holds beyond the store as built
export const state = () => ({ mode, note });
