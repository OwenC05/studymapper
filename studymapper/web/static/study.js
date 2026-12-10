// The study loop: try a question on the trace's first suspect, read the passage that introduces it, explain
// it back, answer another, trace again, then go on to what the trace suspects now; once a concept is ruled
// out, retry the question the trace started from. Each answer is written into this tab's copy of the store,
// one at a time, with the same graph pattern as queries/write_student.cypher and queries/write_attempts.cypher,
// and the page's named queries read it back. The explanation is written too, as an Explanation node that no
// query of the page counts. The trace section above keeps counting Sam's scripted answers only; this section
// counts the new ones too. keep.js keeps these writes in this browser and puts them back after a reload.
import { app, run, h, put, $, day, msText, plural, word, Word, quote, conceptName, lowerFirst, BOOK, reducedMotion, openInConsole, cypherHTML } from "./util.js";
import * as keep from "./keep.js";

const WRITE_SESSION = "MATCH (s:Student {id: $student})\nCREATE (s)-[:HAD]->(:Session {id: $session, startMs: $startMs})\nRETURN count(*) AS made";
// the option must be one of the question's own
const WRITE_ATTEMPT = "MATCH (se:Session {id: $session})\nMATCH (q:Question {id: $question})-[:HAS_OPTION]->(o:Option {id: $option})\n" +
  "CREATE (se)-[:INCLUDES]->(a:Attempt {id: $id, atMs: $atMs, correct: $correct})-[:ANSWERS]->(q)\nCREATE (a)-[:CHOSE]->(o)\nRETURN count(*) AS made";
// the student's own words in this visit's session, on the concept, saved before the key points are shown
const WRITE_EXPLANATION = "MATCH (se:Session {id: $session}), (c:Concept {id: $concept})\n" +
  "CREATE (se)-[:WROTE]->(:Explanation {id: $id, atMs: $atMs, text: $text})-[:EXPLAINS]->(c)\nRETURN count(*) AS made";
// then the key points the student ticked as covered by them
const WRITE_COVERS = "MATCH (e:Explanation {id: $id})-[:EXPLAINS]->(c:Concept)\n" +
  "MATCH (c)-[:HAS_POINT]->(p:Point) WHERE p.position IN $covered\nCREATE (e)-[:COVERS]->(p)\nRETURN count(*) AS made";

// The four writes by name: what each is given (keep.js checks these shapes before it replays one), what it
// hangs on, how many it must make when not one, and the line that lists it under the stage.
export const WRITES = {
  session: { q: WRITE_SESSION, key: "session", params: { student: "id", session: "id", startMs: "ms" },
    says: (p) => `(:Student {id: "${p.student}"})-[:HAD]->(:Session {id: "${p.session}"})` },
  answer: { q: WRITE_ATTEMPT, needs: { session: "session" },
    params: { session: "id", question: "id", option: "id", id: "id", atMs: "ms", correct: "flag" },
    says: (p) => `(:Attempt {correct: ${p.correct}})-[:ANSWERS]->(:Question {id: "${p.question}"}), ${day(p.atMs)}` },
  explanation: { q: WRITE_EXPLANATION, key: "id", needs: { session: "session" },
    params: { session: "id", concept: "id", id: "id", atMs: "ms", text: "text" },
    says: (p) => `(:Explanation)-[:EXPLAINS]->(:Concept {id: "${p.concept}"})` },
  ticks: { q: WRITE_COVERS, needs: { explanation: "id" }, params: { id: "id", covered: "positions" },
    makes: (p) => p.covered.length,
    says: (p) => `(:Explanation)-[:COVERS]->(:Point), ${count(p.covered.length, "point")} ticked` },
};

const STEPS = [
  ["Try one first", "A question on it"],
  ["Read the passage", "Where the book introduces it"],
  ["Explain it back", "In your own words"],
  ["Answer again", "A second question on it"],
  ["Trace again", "What the answers say now"],
];
const VERDICT = { suspect: "Suspected", unclear: "Unclear", untested: "No answers yet", cleared: "Ruled out" };
const HEADLINE = { suspect: "Still a likely gap.", unclear: "Not sure yet.", untested: "Not sure yet.", cleared: "Looks fine now." };
// What the page says about rules kept in other files; tests/test_page.py holds each to its source.
const SHOWN = 0.6;        // explore.js: the score that reads as shown
const SCORE_STEP = 0.4;   // mastery.cypher: how far each answer moves the score
const READY_LAST = 2;     // ready_next.cypher: how many last answers must be right
const CHECKED = { reviewed: "Judged right in a check by Claude models, not by a person", extracted: "Not yet checked" };
const MIN_WORDS = 5;      // a shorter explanation is not compared

const fmt = (m) => (m && m.answered ? `${m.score.toFixed(2)} of 1` : "none yet");
const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const words = (text) => text.trim().split(/\s+/).filter(Boolean).length;

const S = {
  top: null, concept: null, passage: null, questions: [], step: 0, slot: null, reached: 0, done: new Set(),
  rounds: new Map(), round: 0,             // rounds begun on each concept; this one's number picks its questions
  answers: [], before: null, next: null,   // this round: its answers, what stood before it, what can follow it
  showings: new Map(), seen: new Set(),    // this round's questions as laid out; questions answered, kept ones too
  kept: new Set(),                         // the questions answered before this visit, by the answers kept
  cleared: new Set(), back: false,         // concepts ruled out in this visit; whether this round's was
  explained: "", points: null, ticked: new Set(), explanation: null, revealed: false,
  need: null, clear: null,                 // the trace's parameters, for the sentences about its rule
  missed: null, retried: false,           // the question the trace started from, and whether it was retried
  session: null, clock: 0, writable: true, seq: 0, lastParams: null, busy: false, view: 0,
  drawnAt: 0,                              // when a question was last drawn
};

// Under the frame: what this browser keeps of the section's writes (keep.js), and the way to forget it.
function renderKept() {
  const { mode, note } = keep.state();
  const log = keep.stored();
  const parts = ["answer", "explanation"].map((name) => [log.filter((w) => w.name === name).length, name]).filter(([n]) => n);
  const total = parts.reduce((sum, [n]) => sum + n, 0);
  const have = total ? `${parts.map(([n, name]) => count(n, name)).join(" and ")} of yours ${total === 1 ? "is" : "are"} kept in this browser.` : "";
  const says = mode !== "off" ? have || note
    : have ? `${have} New ones last until a reload.` : "This browser is not letting the page keep your answers, so they last until a reload.";
  const line = $("s-kept");
  line.hidden = mode === "none" || !says;
  put(line, h`${says}${have ? h` <button type="button" class="sm-go" data-forget>Forget ${total === 1 ? "it" : "them"}</button>` : ""}`);
}

// Under the stage: every write this section has made into the tab's store, with the statements it used.
function renderLog() {
  renderKept();
  const log = $("s-log");
  if (!S.writable) {
    put(log, h`<p class="sm-log__head"><b>Written to the store</b> nothing: it is open read-only here</p>`);
    return;
  }
  const writes = keep.written();           // this visit's, and those kept from before it and put back
  const made = ["session", "answer", "explanation"].map((kind) => [writes.filter((w) => w.name === kind).length, kind])
    .filter(([n]) => n).map(([n, kind]) => count(n, kind)).join(", ");
  put(log, h`<p class="sm-log__head"><b>Written to this tab's store</b> ${made || "nothing yet"}${keep.state().mode === "off" ? " (a reload clears it)" : ""}</p>
    ${writes.length
      ? h`<ol class="sm-log__list">${writes.map((w) => h`<li><code>${WRITES[w.name].says(w.params)}</code><span class="sm-timing">${msText(w.ms)} ms</span></li>`)}</ol>`
      : h`<p class="sm-log__empty">Each answer becomes an <code>Attempt</code> node, linked to its question and the option chosen. This section and the map count it; the first screen and <a class="sm-inline-link" href="#trace">the full trace</a> stay on ${app.sam.name}'s ${app.answers.length} scripted answers.</p>`}
    <details class="sm-log__cypher"><summary>The four write statements</summary><pre class="sm-cypher"><code>${[WRITE_SESSION, WRITE_ATTEMPT, WRITE_EXPLANATION, WRITE_COVERS].map((text, i) => h`${i ? "\n\n" : ""}${cypherHTML(text)}`)}</code></pre></details>`);
}

export async function start() {
  const sam = app.sam;
  S.writable = app.engine.kind === "wasm";
  // Answers kept from an earlier visit are in the store again: count them, and time what follows after them.
  const before = keep.written();
  S.clock = Math.max(app.asOf, ...before.map((w) => w.params.atMs ?? 0));
  S.kept = new Set(before.filter((w) => w.name === "answer").map((w) => w.params.question));
  S.seen = new Set(S.kept);
  const asOf = S.clock;
  const params = { student: sam.id, attempt: app.last.attempt, asOf, excluded: [], need: 3, clear: 2 };
  const [trace, mastery, ready] = await Promise.all([
    run("trace", params), run("mastery", { student: sam.id, asOf }), run("ready_next", { student: sam.id, asOf }),
  ]);
  S.need = params.need;
  S.clear = params.clear;
  put($("s-stage"), h`<div id="s-body" class="sm-stage__body"></div><aside id="s-log" class="sm-log" aria-label="Written to this tab's store"></aside>`);
  renderLog();
  $("s-steps").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-step]");
    if (b && !b.disabled && !S.busy) go(Number(b.dataset.step));
  });
  $("s-stage").addEventListener("click", onStage);
  $("s-stage").addEventListener("change", onChange);
  $("s-stage").addEventListener("input", onInput);
  $("s-kept").addEventListener("click", (e) => { if (e.target.closest("button[data-forget]") && !S.busy) keep.forget(); });
  const first = trace.rows.find((r) => r.verdict === "suspect") || trace.rows.find((r) => r.hops === 0);
  await begin(first, { mastery, ready }, false);
}

// A round on one concept, from its row in the trace as the store stands now. What the score and ready_next
// say as the round begins is kept with that row, to set beside what the same queries say when it ends.
async function begin(top, seen, focus = true) {
  const concept = (await run("concept", { concept: top.id })).rows[0];
  const [passage, ...questions] = await Promise.all([
    run("passage", { passage: concept.passageId }), ...concept.questions.map((q) => run("question", { question: q.id })),
  ]);
  // the first round of a visit goes on past the questions answered before it
  S.round = S.rounds.get(top.id) ?? Math.ceil(concept.questions.filter((q) => S.kept.has(q.id)).length / 2);
  S.rounds.set(top.id, S.round + 1);
  Object.assign(S, {
    top, concept, passage: passage.rows[0], questions: questions.map((q) => q.rows[0]), answers: [], showings: new Map(),
    explained: "", points: null, ticked: new Set(), explanation: null, revealed: false, next: null, reached: 0,
  });
  S.before = { mastery: seen.mastery.rows.find((m) => m.concept === top.id), ready: seen.ready.rows };
  S.done.clear();
  S.back = S.cleared.has(top.id);
  go(0, focus);
}

function go(step, focus = true) {
  S.step = step;
  S.slot = null;
  S.view += 1;                             // an answer still on its way belongs to the view that asked for it
  S.reached = Math.max(S.reached, step);
  renderSteps();
  [ask, read, explain, ask, retrace][step](step);
  if (focus) arrive();
}

// A new step starts at its top: the stage's own scroll, and on a phone, where the stage may be as tall as its
// step, the page's.
function arrive() {
  const stage = $("s-stage");
  stage.scrollTop = 0;
  stage.focus({ preventScroll: true });
  const nav = document.querySelector(".nav");
  const over = (nav ? nav.offsetHeight : 0) + 8 - stage.closest(".sm-frame").getBoundingClientRect().top;
  if (over > 0 && matchMedia("(max-width: 639px)").matches) window.scrollBy({ top: -over, behavior: "instant" });
  if (!reducedMotion()) $("s-body").animate([{ opacity: 0 }, { opacity: 1 }], { duration: 180, easing: "cubic-bezier(0.23, 1, 0.32, 1)" });
}

// Bring what has just appeared into view and put the focus on it, so it is read out and Tab goes on from there.
function land(box, focus = box) {
  focus.tabIndex = -1;
  focus.focus({ preventScroll: true });
  box.scrollIntoView({ block: "nearest", behavior: reducedMotion() ? "auto" : "smooth" });
}

function renderSteps() {
  put($("s-steps"), STEPS.map(([title, note], i) => h`<li><button type="button" data-step="${i}"
      class="${S.done.has(i) ? "is-done" : ""}" ${i === S.step ? h`aria-current="step"` : ""} ${i > S.reached ? "disabled" : ""}>
      <b>${title}</b><span>${note}</span></button></li>`));
}

// While something is being written or read (the engine may answer from a Web Worker), the study frame takes no
// second click: the stage's options and buttons are off, and the step rail ignores one, until the first is done.
async function once(work) {
  if (S.busy) return;
  S.busy = true;
  const off = [...document.querySelectorAll("#s-stage button:not(:disabled)")];
  for (const b of off) b.disabled = true;
  try {
    await work();
  } finally {
    S.busy = false;
    for (const b of off) if (b.isConnected) b.disabled = false;
  }
}

// ----- what the trace says, in words -----

// A concept's counts as its trace row gives them: answers to its own questions, then wrong choices elsewhere.
function evidence(row) {
  const own = row.passes + row.fails;
  const on = own ? `${row.fails} of ${own} on it wrong` : "none on it answered";
  const other = row.hits ? `${row.hits} other ${row.hits === 1 ? "mistake points" : "mistakes point"} to it` : "no other mistake points to it";
  return `${on}, ${other}`;
}

// How many more right answers would rule the concept out, when its row says how many there have been since the
// last thing against it (`since`). 0 when the row does not say, or when there have been none, or enough.
const toGo = (row) => (row.since > 0 && row.since < S.clear && row.fails + row.hits > 0 ? S.clear - row.since : 0);

// ----- the questions: steps 1 and 4, and the one the trace started from -----

const questionFor = (slot) => (slot === "retry" ? S.missed : S.questions[(2 * S.round + (slot === 0 ? 0 : 1)) % S.questions.length]);
const answered = (slot) => S.answers.find((a) => a.slot === slot);

function shuffled(options) {
  const list = [...options];
  for (let i = list.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [list[i], list[j]] = [list[j], list[i]];
  }
  return list;
}

// What a slot shows: its question, the options in this showing's order (shuffled, so that a question met again
// is not answered by its letter), and whether it had been answered before. Made once, so that stepping back
// reads as it did.
function showing(slot) {
  if (!S.showings.has(slot)) {
    const q = questionFor(slot);
    S.showings.set(slot, { q, options: shuffled(q.options), seen: S.seen.has(q.id) });
  }
  return S.showings.get(slot);
}

// Step 1's words for what the trace said of the concept as this round began.
function suspicion() {
  const t = S.top, past = Boolean(answered(0));
  const says = t.verdict === "suspect"
    ? h`${past ? "the" : "The"} trace's first suspect ${past ? "was" : "is"} ${S.round && !S.back ? "still " : ""}<b>${t.name}</b>${S.back ? " again, after ruling it out" : ""}`
    : t.verdict === "cleared" ? h`${past ? "the" : "The"} trace ${past ? "had" : "has"} ruled <b>${t.name}</b> out`   // kept answers can have
    : h`${past ? "the" : "The"} trace ${past ? "did" : "does"} not suspect <b>${t.name}</b>, nor rule it out`;
  const task = past ? "" : ` Pick the answer you think is right${S.writable ? `; it's recorded as ${app.sam.name}'s` : ""}.`;
  return h`${past ? "When this round began, " : ""}${says}: ${evidence(t)}.${task}`;
}

function ask(slot) {
  S.slot = slot;
  S.drawnAt = performance.now();
  const { q, options, seen } = showing(slot);
  const a = answered(slot);
  // A wrong first answer is not given the right one: that waits until the student has read and answered again,
  // or asks for it.
  const shown = a && (a.correct || slot !== 0 || S.revealed || Boolean(answered(3)));
  const lead = slot === 0 ? suspicion()
    : slot === 3 ? h`${seen ? "On" : "Another question on"} <b>${S.top.name}</b>${seen ? " again" : ""}, after the passage.`
    : h`The question ${app.sam.name} missed, where the trace starts. It tests <b>${app.last.conceptName}</b>.`;
  // a right answer shows less on a question whose answer has been in front of the student: the one the trace
  // started from, and, once every question on a concept has had its turn, one answered in an earlier round
  const less = q.id === app.last.question ? "The trace section above has its answer, so a right answer here shows less."
    : seen ? `You've seen this one: there are only ${word(S.questions.length)} questions on this concept. A right answer here shows less.` : "";
  put($("s-body"), h`<p class="sm-label">${lead}</p>
    ${less ? h`<p class="sm-hint sm-less">${less}</p>` : ""}
    ${S.writable ? "" : h`<p class="sm-feedback">This page is served from the store opened read-only, so your answers are not written. On the published page they go into the tab's own copy.</p>`}
    <p class="stem">${q.stem}</p>
    <div class="sm-options" role="group" aria-label="The options">${options.map((o, i) => {
      const mine = a && a.option === o.id;
      const state = mine ? (a.correct ? "Your answer, right" : "Your answer, wrong") : shown && o.correct ? "Right answer" : "";
      return h`<button type="button" class="sm-option ${shown && o.correct ? "is-right" : ""} ${mine ? "is-chosen" : ""}"
        data-option="${o.id}" ${a ? "disabled" : ""}><span class="ltr" aria-hidden="true">${"ABCDEF"[i]}</span><span>${o.text}</span>${state ? h`<em>${state}</em>` : ""}</button>`;
    })}</div>
    <div id="s-feedback">${a ? feedback(slot, a) : ""}</div>
    ${a ? onward(slot, a) : ""}`);
}

// What a wrong choice suggests, in the words of the misunderstanding the store ties to it: said of the choice,
// not of the person, and naming the concept it is about when that is not the one the question tests.
function mixup(q, a, subject = "That choice") {
  const chosen = q.options.find((o) => o.id === a.option);
  if (!chosen || !chosen.misconception) return "";
  const text = chosen.misconception.replace(/\.$/, "");
  const believed = text.replace(/^believes\s+(that\s+)?/i, "");
  return h`${subject} fits a mix-up: <i>${believed === text ? lowerFirst(text) : believed}</i>.${chosen.about && chosen.about !== q.concept ? h` It's really about <b>${chosen.aboutName}</b>.` : ""}`;
}

const rightText = (q) => q.options.find((o) => o.correct).text;
const reasoned = (q) => h`<p>${q.reason}</p>${q.quote ? quote(q.quote, q.passageId) : ""}`;

function feedback(slot, a) {
  const { q } = showing(slot);
  const refused = a.error ? h`<p class="sm-hint">The store refused the answer: ${a.error}</p>` : "";
  if (slot === 0 && !a.correct && !S.revealed && !answered(3)) {
    return h`<div class="sm-feedback"><p><b>Not this one.</b> ${mixup(q, a)}</p>
      <p>Read the idea, then try another. This answer is worked through after that. <button type="button" class="sm-go" data-reveal>Show me the answer now</button></p></div>${refused}`;
  }
  // one right answer does not clear a suspect, unless the trace already counted one since the last mistake
  const alone = slot === 0 && S.top.verdict === "suspect" && (S.top.since || 0) + 1 < S.clear;
  const worked = a.correct
    ? h`<div class="sm-feedback right"><p><b>Right.</b> ${q.reason}</p>${q.quote ? quote(q.quote, q.passageId) : ""}${alone ? h`<p>One right answer isn't enough yet.</p>` : ""}</div>`
    : h`<div class="sm-feedback"><p><b>Not this one.</b> ${mixup(q, a)}</p><p>The right answer: ${rightText(q)}</p>${reasoned(q)}</div>`;
  const first = answered(0);
  return h`${worked}${refused}${slot === 3 && first && !first.correct ? held(first) : ""}`;
}

// After the second answer, the first question's worked answer too, if it was missed: its letter as it stood.
function held(first) {
  const { q, options } = showing(0);
  const letter = "ABCDEF"[options.findIndex((o) => o.correct)];
  const why = mixup(q, first, "What you chose there");
  return h`<div class="sm-feedback sm-feedback--held"><p><b>Your first question: the answer was ${letter}.</b> ${q.stem}</p>
    <p>${letter}: ${rightText(q)}</p>${why ? h`<p>${why}</p>` : ""}${reasoned(q)}</div>`;
}

// The way on from an answered question; and, where the trace says this right answer is the one that was still
// wanting, straight to the trace.
function onward(slot, a) {
  const clears = slot === 0 && a.correct && S.top.since !== undefined && S.top.since + 1 >= S.clear;
  const enough = clears && S.top.fails + S.top.hits > 0;
  return h`${enough ? h`<p class="sm-hint">That is ${word(S.top.since + 1)} right since your last mistake: the trace can rule it out now.</p>` : ""}
    <div class="sm-next"><button type="button" class="sm-btn ${clears ? "sm-btn--quiet" : ""}" data-next>${slot === 0 ? "Next: read the passage" : "Next: trace again"}</button>
    ${clears ? h`<button type="button" class="sm-btn" data-jump="4">Trace again now</button>` : ""}</div>`;
}

// The time of a write: now, and never before the one it follows (Relate's rules want a whole number).
const tick = () => { S.clock = Math.max(S.clock + 1000, Date.now()); return S.clock; };

// One of the four writes into the tab's store. Only a write that made what it says is kept (keep.js) and listed.
async function write(name, params) {
  const r = await app.engine.run(WRITES[name].q, params);
  if (!keep.wrote(name, params, r)) throw new Error("it found nothing to write to");
  await keep.add(name, params, r.ms);
}

// This visit's session of Sam's, made with the first thing written in it.
async function openSession() {
  if (S.session) return;
  const session = `sam-visit-${S.clock}`;
  await write("session", { student: app.sam.id, session, startMs: S.clock });
  S.session = session;
}

async function answer(optionId) {
  const slot = S.slot;
  const { q } = showing(slot);
  const o = q.options.find((x) => x.id === optionId);
  const a = { slot, option: o.id, correct: Boolean(o.correct), atMs: tick(), error: null };
  if (S.writable) {
    try {
      await openSession();
      S.seq += 1;
      await write("answer", { session: S.session, question: q.id, option: o.id, id: `${S.session}-${S.seq}`, atMs: a.atMs, correct: a.correct });
      window.dispatchEvent(new CustomEvent("studymapper:wrote", { detail: "answer" }));   // for the map's overlay
    } catch (error) {
      a.error = error.message || String(error);
    }
    renderLog();
  }
  S.answers.push(a);
  S.seen.add(q.id);
  if (slot === "retry") S.retried = a.correct; else S.done.add(slot);
  if (slot === 3) S.reached = Math.max(S.reached, 4);    // both answers in: step 5 is open
  ask(slot);
  renderSteps();
  land($("s-feedback").querySelector(".sm-feedback"));
}

// The question the trace started from, once a concept is ruled out: asked and written like the others.
async function retry() {
  S.missed = (await run("question", { question: app.last.question })).rows[0];
  for (const a of S.answers) if (a.slot === "retry") a.slot = "earlier";     // a retry missed can be tried again
  S.showings.delete("retry");
  S.view += 1;
  ask("retry");
  arrive();
}

// ----- step 2: the passage -----

// The passage's text as paragraphs and code blocks (the source fences its code with ```), with the words the
// map quotes from it underlined where they stand.
function passageHTML(text, said) {
  const blocks = [];
  let open = null, code = false, at = 0;
  for (const line of text.split("\n")) {
    const fence = line.startsWith("```");
    if (fence || (!code && !line.trim())) { open = null; if (fence) code = !code; }
    else if (open) open.end = at + line.length;
    else blocks.push(open = { code, start: at, end: at + line.length });
    at += line.length + 1;
  }
  const from = text.indexOf(said), to = from < 0 ? -1 : from + said.length;
  const lines = ({ start, end }) => {
    const a = Math.max(start, from), b = Math.min(end, to);
    return a < b ? h`${text.slice(start, a)}<u>${text.slice(a, b)}</u>${text.slice(b, end)}` : text.slice(start, end);
  };
  return blocks.map((x) => (x.code ? h`<pre><code>${lines(x)}</code></pre>` : h`<p>${lines(x)}</p>`));
}

function read() {
  const c = S.concept, p = S.passage;
  S.done.add(1);
  put($("s-body"), h`<p class="sm-label">Where <i>${BOOK[c.book] || c.book}</i> introduces it: ${c.heading}</p>
    <h3 class="sm-stage__title">${c.name}</h3>
    <p>${c.summary}</p>
    <div class="sm-text">${passageHTML(p.text, c.quote)}</div>
    <p class="sm-hint">Underlined: the book's words the map keeps for it. This is the book's text (${p.licence}) as plain text, without ${c.book === "ods" ? "its figures and code listings" : "its figures"}.${p.locator ? h` <a class="sm-link" href="${p.locator}" rel="noopener">Read it in the book</a>` : ""}</p>
    <div class="sm-next"><button type="button" class="sm-btn" data-next>Next: explain it back</button></div>`);
  renderSteps();
}

// ----- step 3: explain it back, compare with the key points, and keep both -----

const covered = () => `${S.ticked.size} of ${S.concept.points.length} ticked.`;

function explain() {
  const c = S.concept;
  const link = S.top.links.length ? S.top.links[S.top.links.length - 1] : null;   // the one that leads to it
  const needs = link ? conceptName(link.from) : null;
  const shown = S.points;        // null until asked for; "compared" after an attempt, "skipped" without one
  const kept = S.explanation;    // what Compare saved: {id, ticks} or {error}
  const status = shown === "skipped" ? "Nothing is saved: there is no explanation to keep."
    : `${kept && kept.error ? `The store refused it: ${kept.error}.` : S.writable ? "Saved in this tab's store." : "Not saved: this store is open read-only."} Nobody marks it: the ticks are your own check and don't change the diagnosis.`;
  const points = shown === "skipped"
    ? h`<h4>The key points</h4><ul class="sm-read-points">${c.points.map((x) => h`<li>${x.text}</li>`)}</ul>`
    : h`<h4>Tick each point your explanation covers</h4>
      <ul class="sm-points">${c.points.map((x) => h`<li><label><input type="checkbox" data-point="${x.position}" ${S.ticked.has(x.position) ? "checked" : ""} ${kept && kept.ticks ? "disabled" : ""}><span>${x.text}</span></label></li>`)}</ul>`;
  const why = link ? h`<div class="sm-why"><h4>Why ${needs} needs it</h4>${quote(link.quote, link.passageId)}
    ${CHECKED[link.origin] ? h`<p class="link-check link-check--${link.origin}">${CHECKED[link.origin]}</p>` : ""}</div>` : "";
  const unwritten = kept && kept.id && !kept.ticks;
  put($("s-body"), h`<p class="stem">Without looking back, explain <b>${c.name}</b> in your own words${needs ? h`, and why <b>${needs}</b> needs it` : ""}.</p>
    ${shown === "skipped" ? "" : h`<label class="sm-field-label" for="s-explain">Your explanation</label>
      <textarea id="s-explain" class="sm-explain" rows="4" maxlength="4000" ${shown ? "readonly" : ""}>${S.explained}</textarea>`}
    ${shown
      ? h`<div id="s-compare"><p class="sm-hint sm-status">${status}</p>${points}${why}</div>
        <div class="sm-next"><button type="button" class="sm-btn" ${unwritten ? h`data-save` : h`data-next`}>Next: answer again</button>
          ${shown === "compared" ? h`<span class="sm-hint" id="s-covered" aria-live="polite">${S.ticked.size ? covered() : ""}</span>` : ""}</div>`
      : h`<p class="sm-hint">${Word(MIN_WORDS)} words or more to compare. ${!S.writable ? "Nothing is saved: this store is open read-only." : keep.state().mode === "on" ? "Comparing saves it in this tab's store and keeps it in this browser." : "Comparing saves it in this tab's store; a reload clears it."}</p>
        <div class="sm-next"><button type="button" class="sm-btn" data-compare ${words(S.explained) < MIN_WORDS ? "disabled" : ""}>Compare with the key points</button>
          <button type="button" class="sm-go" data-skip>I can't explain it yet: show me the points</button></div>`}`);
}

function onInput(e) {
  if (e.target.id !== "s-explain") return;
  S.explained = e.target.value;
  const b = $("s-body").querySelector("[data-compare]");
  if (b) b.disabled = words(S.explained) < MIN_WORDS;
}

function onChange(e) {
  if (!e.target.matches("input[data-point]")) return;
  const position = Number(e.target.dataset.point);
  if (e.target.checked) S.ticked.add(position); else S.ticked.delete(position);
  $("s-covered").textContent = covered();
}

function showPoints(how) {
  S.points = how;
  explain();
  land($("s-compare"), $("s-compare").querySelector(".sm-status"));
}

// Compare: what was written is kept first, before the points are on screen.
async function compare() {
  const text = S.explained.trim();
  if (words(text) < MIN_WORDS) return;
  if (S.writable) {
    try {
      const atMs = tick();
      await openSession();
      S.seq += 1;
      const id = `${S.session}-${S.seq}`;
      await write("explanation", { session: S.session, concept: S.concept.id, id, atMs, text });
      S.explanation = { id, ticks: false };
    } catch (error) {
      S.explanation = { error: error.message || String(error) };
    }
    renderLog();
  }
  S.done.add(2);
  renderSteps();
  showPoints("compared");
}

// Leaving step 3 by its button: the ticked points join the explanation Compare saved.
async function keepTicks() {
  const ticked = [...S.ticked].sort((a, b) => a - b);
  if (ticked.length) {
    try {
      await write("ticks", { id: S.explanation.id, covered: ticked });
      S.explanation.ticks = true;
      renderLog();
    } catch (error) {
      S.explanation = { error: error.message || String(error) };
      renderLog();
      explain();
      return;
    }
  }
  go(3);
}

// ----- step 5: the same queries, counting the new answers -----

async function retrace() {
  const view = S.view;
  const sam = app.sam;
  put($("s-body"), h`<p class="sm-wait">Running the trace, the score and what is ready next…</p>`);
  const asOf = S.clock;
  const params = { student: sam.id, attempt: app.last.attempt, asOf, excluded: [], need: 3, clear: 2 };
  const [trace, mastery, ready] = await Promise.all([
    run("trace", params), run("mastery", { student: sam.id, asOf }), run("ready_next", { student: sam.id, asOf }),
  ]);
  if (view !== S.view) return;
  S.done.add(4);
  renderSteps();
  S.lastParams = params;
  const retried = S.answers[S.answers.length - 1];
  if (retried && retried.slot === "retry" && !retried.error) {
    afterRetry(retried, trace.rows, { mastery, ready });
    return;
  }
  const was = S.top, now = trace.rows.find((r) => r.id === was.id) || was;
  if (now.verdict === "cleared") S.cleared.add(was.id);
  const had = new Set(S.before.ready.map((r) => r.concept));
  const fresh = ready.rows.filter((r) => !had.has(r.concept));
  const suspect = trace.rows.find((r) => r.verdict === "suspect") || null;
  // What can follow: the trace's first suspect; with none, this concept again unless it is ruled out.
  S.next = { top: suspect || (now.verdict === "cleared" ? null : now), mastery, ready };
  const mine = S.answers.filter((a) => !a.error);
  const right = mine.filter((a) => a.correct).length;
  const counting = S.writable ? `Counting this round's ${count(mine.length, "answer")} as ${sam.name}'s, ${right} right.` : "No new answers are counted: this store is read-only.";
  const head = now.verdict === "suspect" && was.verdict !== "suspect" ? "A likely gap now." : HEADLINE[now.verdict];
  const again = !S.next.top ? "" : S.next.top.id !== was.id ? `Next: ${S.next.top.name}`
    : now.verdict === "suspect" && !toGo(now) ? "Try again" : "One more question";
  const missed = now.verdict === "cleared" && !S.retried;
  const column = (title, row, key) => h`<div class="sm-node sm-node--${row.verdict}" data-col="${key}"><dt>${title}</dt>
    <dd data-verdict>${row.verdict === "cleared" ? h`<span aria-hidden="true">✓ </span>` : ""}${VERDICT[row.verdict]}</dd>
    <dd data-evidence>${row.verdict === "cleared" && row.since ? sinceCleared(row) : evidence(row)}</dd></div>`;
  put($("s-body"), h`<p class="sm-label">${was.name}</p>
    <div class="sm-outcome"><h3 class="sm-stage__title">${head}</h3><span class="sm-tag sm-node--${now.verdict}">${VERDICT[now.verdict]}</span></div>
    <p class="sm-change">${explainChange(now, suspect)}</p>
    <dl class="sm-compare">${column("At the start of this round", was, "before")}${column("Now", now, "now")}</dl>
    <details class="sm-how"><summary>How this is worked out</summary>
      <p>${counting} ${sam.name}'s score on ${was.name}: ${fmt(mastery.rows.find((m) => m.concept === was.id))} now, ${fmt(S.before.mastery)} at the start.</p>
      <p>The score runs from 0 to 1 and moves ${SCORE_STEP * 100}% of the way to each new answer on the concept's own questions; ${SHOWN} or more reads as shown. Ready to learn next uses a different test: the concept's last ${word(READY_LAST)} answers were not both right, and everything it needs has its last ${word(READY_LAST)} right.</p>
      <p>Newly ready to learn: ${fresh.length ? fresh.map((r) => r.name).join(", ") : "nothing"} (${ready.rows.length} ready in all; at the start, ${S.before.ready.length}).</p>
      <p>The trace counts for a concept the right answers to its questions, and against it the wrong answers to them and wrong choices on other questions that show a misunderstanding about it.</p>
      <p class="sm-timing"><code>trace.cypher</code> ${msText(trace.ms)} ms, <code>mastery.cypher</code> ${msText(mastery.ms)} ms, <code>ready_next.cypher</code> ${msText(ready.ms)} ms.</p>
    </details>
    <div class="sm-next">${again ? h`<button type="button" class="sm-btn" data-again>${again}</button>` : ""}
      ${missed ? h`<button type="button" class="sm-btn ${again ? "sm-btn--quiet" : ""}" data-retry>Now retry the question ${sam.name} missed</button>` : ""}
      <button type="button" class="sm-btn sm-btn--quiet" data-console>Open this trace in the console</button></div>`);
}

// The sentence under the headline, following the verdicts the query gave. The rule itself (what keeps a concept
// suspected, what rules it out) is said only where the query returns `since`, which that rule counts, and its
// numbers are the $need and $clear the query was given.
function explainChange(now, suspect) {
  if (!S.writable) return "Nothing changed: the store this page reads is open read-only.";
  const other = suspect && suspect.id !== now.id ? ` The trace's first suspect is now ${suspect.name}.` : "";
  const none = ` The trace suspects nothing else behind the question ${app.sam.name} missed.`;
  if (now.verdict === "cleared") {
    const last = S.answers.filter((a) => a.slot === 0 || a.slot === 3).slice(-S.clear);
    const known = last.length === S.clear && last.every((a) => a.correct && S.showings.get(a.slot).seen);
    return `Your last ${plural(S.clear, "answer")} on it were right, and nothing since points to it. ${Word(S.clear)} right answers straight after reading can be memory or luck, and this page has no later check: try it again another day.${known ? " Those were questions you had seen." : ""}${other || `${none}${S.retried ? " That is the end of this loop." : ""}`}`;
  }
  const left = toGo(now);
  if (left) {
    return `${Word(now.since)} right ${now.since === 1 ? "answer" : "answers"} since your last mistake on it. ${Word(left)} more ${left === 1 ? "clears" : "clear"} it.${other}`;
  }
  if (now.verdict === "suspect") {
    const rule = now.since === undefined ? "" : ` A concept stays suspected while at least ${word(S.need)} more answers are against it than for it, until ${word(S.clear)} right ones follow the last against it.`;
    const repeats = S.questions.every((q) => S.seen.has(q.id)) ? ` You've now seen all ${word(S.questions.length)} questions on it, so another round repeats them.` : "";
    return `${other ? "" : "Read the passage once more."}${rule}${repeats}${other}`.trim();
  }
  return `The trace neither suspects ${now.name} nor rules it out.${other || none}`;
}

// A cleared concept's counts, with what cleared it first: the right answers since the last one against it.
function sinceCleared(row) {
  const own = row.passes + row.fails - row.since;
  const before = own ? `${row.fails} of ${own} on it wrong` : "none on it answered";
  return `last ${row.since} right; before that, ${before}, ${row.hits} other ${row.hits === 1 ? "mistake" : "mistakes"}`;
}

// After the retry of the question the trace started from: how it went, and where the trace points now. A wrong
// choice is followed by the first suspect, or by the concept the choice is about, never by "ruled out".
function afterRetry(a, rows, seen) {
  const sam = app.sam, chosen = S.missed.options.find((o) => o.id === a.option);
  const about = chosen.about || S.missed.concept;
  const suspect = rows.find((r) => r.verdict === "suspect") || null;
  const row = a.correct ? null : rows.find((r) => r.id === about && r.verdict !== "cleared");
  S.next = { ...seen, top: suspect || row || null };
  const happened = a.correct ? `You answered the question ${sam.name} missed, and got it right this time.`
    : chosen.about ? `That choice points to ${conceptName(about)}.` : `That question tests ${conceptName(about)}.`;
  const next = suspect ? ` The trace's first suspect is now ${suspect.name}.`
    : S.next.top ? "" : ` The trace suspects nothing else behind the question ${sam.name} missed.${a.correct ? " That is the end of this loop." : ""}`;
  put($("s-body"), h`<p class="sm-label">The question ${sam.name} missed</p>
    <div class="sm-outcome"><h3 class="sm-stage__title">${a.correct ? "Right this time." : "Still missed."}</h3></div>
    <p class="sm-change">${happened}${next}</p>
    <div class="sm-next">${S.next.top ? h`<button type="button" class="sm-btn" data-again>Next: ${S.next.top.name}</button>` : ""}
      ${a.correct ? "" : h`<button type="button" class="sm-btn ${S.next.top ? "sm-btn--quiet" : ""}" data-retry>Retry the question ${sam.name} missed</button>`}
      <button type="button" class="sm-btn sm-btn--quiet" data-console>Open this trace in the console</button></div>`);
}

// ----- clicks on the stage -----

function onStage(e) {
  const b = e.target.closest("button");
  if (!b || b.disabled || S.busy) return;
  const d = b.dataset;
  // The second click of a double click that drew a question lands on one of its options: it is not an answer.
  if (d.option) { if (performance.now() - S.drawnAt >= 400) once(() => answer(d.option)); }
  else if (d.next !== undefined) go(Math.min(S.step + 1, STEPS.length - 1));
  else if (d.jump) go(Number(d.jump));
  else if (d.compare !== undefined) once(compare);
  else if (d.skip !== undefined) showPoints("skipped");
  else if (d.save !== undefined) once(keepTicks);
  else if (d.reveal !== undefined) {
    S.revealed = true;
    ask(0);
    land($("s-feedback").querySelector(".sm-feedback"));
  } else if (d.again !== undefined) once(() => begin(S.next.top, S.next));
  else if (d.retry !== undefined) once(retry);
  else if (d.console !== undefined && S.lastParams) openInConsole("trace", S.lastParams);
}
