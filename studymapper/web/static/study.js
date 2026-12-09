// The study loop: answer as Sam on the concept the trace suspects, read the passage that introduces it,
// explain it back, answer again, trace again, then go on to what the trace suspects now. Each answer is
// written into this tab's copy of the store, one at a time, with the same graph pattern as
// queries/write_student.cypher and queries/write_attempts.cypher, and the page's named queries read it back.
// The explanation is written too, as an Explanation node that no query of the page counts.
// The trace section above keeps counting Sam's scripted answers only; this section counts the new ones too.
import { app, run, h, put, $, day, msText, plural, word, Word, quote, conceptName, lowerFirst, BOOK, reducedMotion, openInConsole, cypherHTML } from "./util.js";

const WRITE_SESSION = "MATCH (s:Student {id: $student})\nCREATE (s)-[:HAD]->(:Session {id: $session, startMs: $startMs})";
const WRITE_ATTEMPT = "MATCH (se:Session {id: $session}), (q:Question {id: $question}), (o:Option {id: $option})\n" +
  "CREATE (se)-[:INCLUDES]->(a:Attempt {id: $id, atMs: $atMs, correct: $correct})-[:ANSWERS]->(q)\nCREATE (a)-[:CHOSE]->(o)";
// the student's own words in this visit's session, on the concept, and the key points they ticked
const WRITE_EXPLANATION = "MATCH (se:Session {id: $session}), (c:Concept {id: $concept})\n" +
  "CREATE (se)-[:WROTE]->(e:Explanation {id: $id, atMs: $atMs, text: $text})-[:EXPLAINS]->(c)\n" +
  "WITH e, c\nMATCH (c)-[:HAS_POINT]->(p:Point) WHERE p.position IN $covered\nCREATE (e)-[:COVERS]->(p)";

const STEPS = [
  ["Check the suspicion", "A question on it"],
  ["Read the passage", "Where the book introduces it"],
  ["Explain it back", "In your own words"],
  ["Answer again", "A different question on it"],
  ["Trace again", "What the answers say now"],
];
const VERDICT = { suspect: "Suspected", unclear: "Unclear", untested: "No answers yet", cleared: "Ruled out" };
const fmt = (m) => (m && m.answered ? m.score.toFixed(2) : "none");
const against = (row) => row.fails + row.hits;

const S = {
  top: null, concept: null, questions: [], step: 0, reached: 0, done: new Set(),
  rounds: new Map(), round: 0,             // rounds begun on each concept; this one's number picks its questions
  answers: [], before: null, next: null,   // this round: its answers, what stood before it, what can follow it
  explained: "", ticked: new Set(), explanation: null, revealed: false, clear: 0,
  session: null, clock: 0, writable: true, seq: 0, lastParams: null, writes: [],
};

// Under the stage: every write this section has made into the tab's store, with the statements it used.
function renderLog() {
  const log = $("s-log");
  if (!S.writable) {
    put(log, h`<p class="sm-log__head"><b>Written to the store</b> nothing: it is open read-only here</p>`);
    return;
  }
  put(log, h`<p class="sm-log__head"><b>Written to this tab's store</b> ${S.writes.length ? plural(S.writes.length, "write") : "nothing yet"}</p>
    ${S.writes.length
      ? h`<ol class="sm-log__list">${S.writes.map((w) => h`<li><code>${w.text}</code><span class="sm-timing">${msText(w.ms)} ms</span></li>`)}</ol>`
      : h`<p class="sm-log__empty">Each answer becomes an <code>Attempt</code> node, linked to its question and the option chosen. This section and the map count it; the trace at the top stays on ${app.sam.name}'s ${app.answers.length} scripted answers.</p>`}
    <details class="sm-log__cypher"><summary>The three write statements</summary><pre class="sm-cypher"><code>${cypherHTML(WRITE_SESSION)}\n\n${cypherHTML(WRITE_ATTEMPT)}\n\n${cypherHTML(WRITE_EXPLANATION)}</code></pre></details>`);
}

export async function start() {
  const sam = app.sam;
  S.writable = app.engine.kind === "wasm";
  const params = { student: sam.id, attempt: app.last.attempt, asOf: app.asOf, excluded: [], need: 3, clear: 2 };
  const [trace, mastery, ready] = await Promise.all([
    run("trace", params), run("mastery", { student: sam.id, asOf: app.asOf }), run("ready_next", { student: sam.id, asOf: app.asOf }),
  ]);
  S.clock = app.asOf;
  S.clear = params.clear;
  put($("s-stage"), h`<div id="s-body" class="sm-stage__body"></div><aside id="s-log" class="sm-log" aria-label="Written to this tab's store"></aside>`);
  renderLog();
  $("s-steps").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-step]");
    if (b && !b.disabled) go(Number(b.dataset.step));
  });
  $("s-stage").addEventListener("click", onStage);
  $("s-stage").addEventListener("change", onChange);
  const first = trace.rows.find((r) => r.verdict === "suspect") || trace.rows.find((r) => r.hops === 0);
  await begin(first, { mastery, ready }, false);
}

// A round on one concept, from its row in the trace as the store stands now. What the score and ready_next
// say as the round begins is kept with that row, to set beside what the same queries say when it ends.
async function begin(top, seen, focus = true) {
  const concept = (await run("concept", { concept: top.id })).rows[0];
  const questions = await Promise.all(concept.questions.map(async (q) => (await run("question", { question: q.id })).rows[0]));
  S.round = S.rounds.get(top.id) || 0;
  S.rounds.set(top.id, S.round + 1);
  Object.assign(S, { top, concept, questions, answers: [], explained: "", ticked: new Set(), explanation: null, revealed: false, next: null, reached: 0 });
  S.before = { mastery: seen.mastery.rows.find((m) => m.concept === top.id), ready: seen.ready.rows };
  S.done.clear();
  go(0, focus);
}

function go(step, focus = true) {
  S.step = step;
  S.reached = Math.max(S.reached, step);
  renderSteps();
  [ask, read, explain, ask, retrace][step](step);
  if (focus) {
    const stage = $("s-stage");
    stage.scrollTop = 0;
    stage.focus({ preventScroll: true });
  }
}

function renderSteps() {
  put($("s-steps"), STEPS.map(([title, note], i) => h`<li><button type="button" data-step="${i}"
      class="${S.done.has(i) ? "is-done" : ""}" ${i === S.step ? h`aria-current="step"` : ""} ${i > S.reached ? "disabled" : ""}>
      <b>${title}</b><span>${note}</span></button></li>`));
}

const nextButton = (label) => h`<p class="sm-next"><button type="button" class="sm-btn" data-next>${label}</button></p>`;

// ----- steps 1 and 4: a question on the suspected concept; each round on it takes the next two of its questions -----

const questionFor = (step) => S.questions[(2 * S.round + (step === 0 ? 0 : 1)) % S.questions.length];
const answered = (step) => S.answers.find((a) => a.step === step);

// Step 1's words for what the trace said of the concept as this round began.
function suspicion() {
  const t = S.top, past = Boolean(answered(0));
  const says = t.verdict === "suspect"
    ? h`${past ? "the" : "The"} trace ${S.round ? "still " : ""}${past ? "suspected" : "suspects"} <b>${t.name}</b>`
    : h`${past ? "the" : "The"} trace ${past ? "did" : "does"} not suspect <b>${t.name}</b>, nor rule it out`;
  return h`${past ? "When this round began, " : ""}${says}: ${plural(against(t), "answer")} of ${app.sam.name}'s against it, ${plural(t.passes, "answer")} for it.${past ? "" : ` Answer as ${app.sam.name} would now.`}`;
}

function ask(step) {
  const q = questionFor(step);
  const a = answered(step);
  // A wrong first answer is not given the right one: that waits until the student has read and answered again,
  // or asks for it.
  const shown = a && (a.correct || step === 3 || S.revealed || Boolean(answered(3)));
  const lead = step === 0 ? suspicion() : h`A different question on <b>${S.top.name}</b>, after reading and explaining it.`;
  put($("s-body"), h`<p class="sm-label">${lead}</p>
    ${S.writable ? "" : h`<p class="sm-feedback">This page is served from the store opened read-only, so your answers are not written. On the published page they go into the tab's own copy.</p>`}
    <p class="stem">${q.stem}</p>
    <div class="sm-options" role="group" aria-label="The options">${[...q.options].sort((x, y) => x.position - y.position).map((o, i) => h`
      <button type="button" class="sm-option ${shown && o.correct ? "is-right" : ""} ${a && a.option === o.id ? "is-chosen" : ""}"
        data-option="${o.id}" ${a ? "disabled" : ""}><span class="ltr" aria-hidden="true">${"ABCDEF"[i]}</span><span>${o.text}</span></button>`)}</div>
    <div id="s-feedback" aria-live="polite">${a ? feedback(q, a, step) : ""}</div>`);
}

// What a wrong choice suggests, in the words of the misunderstanding the store ties to it.
function belief(q, a, subject = "It is") {
  const chosen = q.options.find((o) => o.id === a.option);
  return chosen && chosen.misconception
    ? h`${subject} the answer of a student who ${lowerFirst(chosen.misconception).replace(/\.$/, "")}: a misunderstanding about ${chosen.aboutName}.` : "";
}

const rightText = (q) => q.options.find((o) => o.correct).text;
const rightLetter = (q) => "ABCDEF"[[...q.options].sort((x, y) => x.position - y.position).findIndex((o) => o.correct)];
const reasoned = (q) => h`<p>${q.reason}</p>${q.quote ? quote(q.quote, q.passageId) : ""}`;

function feedback(q, a, step) {
  const next = nextButton(step === 0 ? "Next: read the passage" : "Next: trace again");
  const stored = a.error
    ? h`<p class="sm-hint">The store refused the answer: ${a.error}</p>`
    : S.writable ? h`<p class="sm-hint">Written to this tab's store as an answer of ${app.sam.name}'s, ${day(a.atMs)}, in ${msText(a.ms)} ms.</p>` : "";
  if (step === 0 && !a.correct && !S.revealed && !answered(3)) {
    return h`<div class="sm-feedback"><p><b>Not this one.</b> ${belief(q, a)}</p>
      <p>Read where the book introduces ${S.concept.name}, then try a different question on it. This one is worked through after that. <button type="button" class="sm-go" data-reveal>Show me the answer now</button></p></div>${stored}${next}`;
  }
  // one right answer does not clear a suspect, unless the trace already counted one since the last mistake
  const alone = step === 0 && S.top.verdict === "suspect" && (S.top.since || 0) + 1 < S.clear;
  const worked = a.correct
    ? h`<div class="sm-feedback right"><p><b>Right.</b> ${q.reason}</p>${q.quote ? quote(q.quote, q.passageId) : ""}${alone ? h`<p>One right answer is not enough yet.</p>` : ""}</div>`
    : h`<div class="sm-feedback"><p><b>Not this one.</b> ${belief(q, a)}</p><p>The right answer: ${rightText(q)}</p>${reasoned(q)}</div>`;
  // after the second answer, the first question's worked answer too, if it was missed
  const first = answered(0);
  const q0 = step === 3 && first && !first.correct ? questionFor(0) : null;
  const why = q0 ? belief(q0, first, "What you chose there is") : "";
  const held = q0 ? h`<div class="sm-feedback sm-feedback--held"><p><b>Your first question.</b> ${q0.stem}</p>
    ${why ? h`<p>${why}</p>` : ""}<p>The answer was ${rightLetter(q0)}: ${rightText(q0)}</p>${reasoned(q0)}</div>` : "";
  return h`${worked}${stored}${held}${next}`;
}

// The time of a write: now, and never before the one it follows (Relate's rules want a whole number).
const tick = () => { S.clock = Math.max(S.clock + 1000, Date.now()); return S.clock; };

// This visit's session of Sam's, made with the first thing written in it.
async function openSession() {
  if (S.session) return;
  const session = `sam-visit-${S.clock}`;
  const r = await app.engine.run(WRITE_SESSION, { student: app.sam.id, session, startMs: S.clock });
  S.session = session;
  S.writes.push({ text: `(:Student {id: "${app.sam.id}"})-[:HAD]->(:Session {id: "${session}"})`, ms: r.ms });
}

async function answer(optionId) {
  const step = S.step;
  const q = questionFor(step);
  const o = q.options.find((x) => x.id === optionId);
  const a = { step, option: o.id, correct: Boolean(o.correct), atMs: tick(), ms: 0, error: null };
  if (S.writable) {
    try {
      const t = performance.now();
      await openSession();
      S.seq += 1;
      const r = await app.engine.run(WRITE_ATTEMPT, { session: S.session, question: q.id, option: o.id, id: `${S.session}-${S.seq}`, atMs: a.atMs, correct: a.correct });
      S.writes.push({ text: `(:Attempt {correct: ${a.correct}})-[:ANSWERS]->(:Question {id: "${q.id}"})`, ms: r.ms });
      a.ms = performance.now() - t;
    } catch (error) {
      a.error = error.message || String(error);
    }
    renderLog();
  }
  S.answers.push(a);
  S.done.add(step);
  ask(step);
  renderSteps();
  const fb = $("s-feedback");
  if (fb) fb.scrollIntoView({ block: "nearest", behavior: reducedMotion() ? "auto" : "smooth" });
}

// ----- step 2: the passage -----

function read() {
  const c = S.concept;
  const p = app.passages.get(c.passageId);
  S.done.add(1);
  put($("s-body"), h`<p class="sm-label">Where <i>${BOOK[c.book] || c.book}</i> introduces it: ${c.heading}</p>
    <h3 class="sm-stage__title">${c.name}</h3>
    <p>${c.summary}</p>
    ${quote(c.quote, c.passageId)}
    ${c.points.length ? h`<h4>The key points</h4><ul class="sm-read-points">${c.points.map((x) => h`<li>${x.text}</li>`)}</ul>` : ""}
    <p class="sm-next"><button type="button" class="sm-btn" data-next>Next: explain it back</button>
      ${p && p.locator ? h`<a class="sm-link" href="${p.locator}" rel="noopener">Read the whole section in the book</a>` : ""}</p>`);
  renderSteps();
}

// ----- step 3: explain it back, compare with the key points, and keep both -----

const covered = () => (S.ticked.size === S.concept.points.length ? "All of them." : `${S.ticked.size} of ${S.concept.points.length}. The passage is one step back.`);

function explain() {
  const c = S.concept;
  const needs = S.top.chain.length > 1 ? conceptName(S.top.chain[S.top.chain.length - 2]) : null;
  const saved = S.explanation;             // written once a round, then shown as it was written
  const done = saved || !S.writable;
  put($("s-body"), h`<p class="sm-label">Without looking back, explain <b>${c.name}</b> in your own words${needs ? h`, and why <b>${needs}</b> needs it` : ""}.</p>
    <p class="sm-own">This is your own check: you tick the points yourself, and neither the trace nor the score counts it.</p>
    <label class="sm-field-label" for="s-explain">${S.writable
      ? "Your explanation. It goes into this tab's store with the points you tick; a reload clears it."
      : "Your explanation. This page is served from the store opened read-only, so it is not written."}</label>
    <textarea id="s-explain" class="sm-explain" rows="4" ${saved ? "readonly" : ""}>${S.explained}</textarea>
    ${saved ? "" : h`<p class="sm-next"><button type="button" class="sm-btn" data-compare>Compare with the key points</button></p>`}
    <div id="s-compare" ${S.done.has(2) ? "" : "hidden"}>
      <p class="sm-label">Tick each point your explanation covers.</p>
      <ul class="sm-points">${c.points.map((x) => h`<li><label><input type="checkbox" data-point="${x.position}" ${S.ticked.has(x.position) ? "checked" : ""} ${saved ? "disabled" : ""}><span>${x.text}</span></label></li>`)}</ul>
      ${saved ? h`<p class="sm-hint">${saved.error ? `The store refused it: ${saved.error}` : "Written to this tab's store."}</p>` : ""}
      <p class="sm-next"><button type="button" class="sm-btn" ${done ? h`data-next` : h`data-save`}>${done ? "Next: answer again" : "Save it, then answer again"}</button><span class="sm-hint" id="s-covered" aria-live="polite">${S.ticked.size ? covered() : ""}</span></p>
    </div>`);
}

function onChange(e) {
  if (e.target.id === "s-explain") { S.explained = e.target.value; return; }
  if (!e.target.matches("input[data-point]")) return;
  const position = Number(e.target.dataset.point);
  if (e.target.checked) S.ticked.add(position); else S.ticked.delete(position);
  $("s-covered").textContent = covered();
}

async function save() {
  if (S.explanation) return;
  S.explained = $("s-explain").value;
  const text = S.explained.trim(), points = [...S.ticked].sort((a, b) => a - b);
  if (!text && !points.length) { go(3); return; }   // nothing to keep
  S.explanation = {};
  try {
    const atMs = tick();
    await openSession();
    S.seq += 1;
    const r = await app.engine.run(WRITE_EXPLANATION, { session: S.session, concept: S.concept.id, id: `${S.session}-${S.seq}`, atMs, text, covered: points });
    S.writes.push({ text: `(:Explanation)-[:EXPLAINS]->(:Concept {id: "${S.concept.id}"}), -[:COVERS]-> ${plural(points.length, "point")}`, ms: r.ms });
    renderLog();
    go(3);
  } catch (error) {
    S.explanation = { error: error.message || String(error) };
    renderLog();
    explain();
  }
}

// ----- step 5: the same queries, counting the new answers -----

async function retrace() {
  const sam = app.sam;
  put($("s-body"), h`<p class="sm-wait">Running the trace, the score and what is ready next…</p>`);
  const asOf = S.clock;
  const params = { student: sam.id, attempt: app.last.attempt, asOf, excluded: [], need: 3, clear: 2 };
  const [trace, mastery, ready] = await Promise.all([
    run("trace", params), run("mastery", { student: sam.id, asOf }), run("ready_next", { student: sam.id, asOf }),
  ]);
  S.done.add(4);
  renderSteps();
  const was = S.top, now = trace.rows.find((r) => r.id === was.id) || was;
  const had = new Set(S.before.ready.map((r) => r.concept));
  const fresh = ready.rows.filter((r) => !had.has(r.concept));
  const suspect = trace.rows.find((r) => r.verdict === "suspect") || null;
  // What can follow: the trace's first suspect; with none, this concept again unless it is ruled out.
  S.next = { top: suspect || (now.verdict === "cleared" ? null : now), mastery, ready };
  S.lastParams = params;
  const mine = S.answers.filter((a) => !a.error);
  const right = mine.filter((a) => a.correct).length;
  const how = right === mine.length ? (mine.length === 2 ? "both right" : "all right") : `${right ? word(right) : "none"} right`;
  const counting = S.writable ? `counting this round's ${plural(mine.length, "answer")} as ${sam.name}'s, ${how}` : "with no new answers: this store is read-only";
  put($("s-body"), h`<p class="sm-label">The page's own queries again, ${counting}. Each figure is set against the one from before this round.</p>
    <dl class="sm-compare">
      <div><dt>The trace's verdict on ${was.name}</dt><dd>${VERDICT[now.verdict]}<small>before, ${VERDICT[was.verdict].toLowerCase()}</small></dd></div>
      <div><dt>${sam.name}'s answers for and against it</dt><dd>${now.passes} for, ${against(now)} against<small>before, ${was.passes} for, ${against(was)} against</small></dd></div>
      <div><dt>${sam.name}'s score on it</dt><dd>${fmt(mastery.rows.find((m) => m.concept === was.id))}<small>before, ${fmt(S.before.mastery)}</small></dd></div>
      <div><dt>Newly ready to learn</dt><dd class="${fresh.length ? "is-names" : ""}">${fresh.length ? fresh.map((r) => r.name).join(", ") : "Nothing new"}<small>${plural(ready.rows.length, "concept")} ready in all; before, ${S.before.ready.length}</small></dd></div>
    </dl>
    <p class="sm-change">${explainChange(now, suspect)}</p>
    <p class="sm-hint"><code>trace.cypher</code> ${msText(trace.ms)} ms, <code>mastery.cypher</code> ${msText(mastery.ms)} ms, <code>ready_next.cypher</code> ${msText(ready.ms)} ms. The score moves 40% of the way to each new answer on the concept's own questions; the trace also counts wrong choices on other questions that show a misunderstanding of it. A concept is ready to learn when everything it needs has its last two answers right and it does not yet.</p>
    <p class="sm-next">${S.next.top ? h`<button type="button" class="sm-btn" data-again>${S.next.top.id === was.id ? "Go round again" : `Next: ${S.next.top.name}`}</button>` : ""}
      <button type="button" class="sm-btn sm-btn--quiet" data-console>Open this trace in the console</button></p>`);
}

// What the two sets of figures mean, following the verdicts the query gave. `since`, the right answers on the
// concept's own questions after the last thing counted against it, is said only where the query returns it.
function explainChange(now, suspect) {
  const name = S.top.name, clear = S.clear;
  if (!S.writable) return "Nothing changed: the store this page reads is open read-only.";
  const other = suspect && suspect.id !== now.id ? ` The trace's first suspect is now ${suspect.name}.` : "";
  const none = " It suspects nothing else on the way back from this answer.";
  if (now.verdict === "cleared") {
    return `${name} is ruled out: its last ${word(clear)} answers on its own questions were right, and nothing since points to it. ${Word(clear)} right answers can still be luck.${other || none}`;
  }
  if (now.verdict === "suspect") {
    const way = now.since > 0 && now.since < clear
      ? `${Word(now.since)} right ${now.since === 1 ? "answer" : "answers"} since the last mistake on it. ${Word(clear - now.since)} more ${clear - now.since === 1 ? "clears" : "clear"} it.`
      : `Read the passage once more: ${word(clear)} right answers on its own questions, with nothing counted against it since, would rule it out.`;
    return `The trace still suspects ${name}. ${way}${other}`;
  }
  return `The trace no longer suspects ${name}, but has not ruled it out.${other || none}`;
}

// ----- clicks on the stage -----

function onStage(e) {
  const o = e.target.closest("button[data-option]");
  if (o && !o.disabled) { answer(o.dataset.option); return; }
  if (e.target.closest("button[data-next]")) { go(Math.min(S.step + 1, STEPS.length - 1)); return; }
  if (e.target.closest("button[data-save]")) { save(); return; }
  if (e.target.closest("button[data-reveal]")) {
    S.revealed = true;
    ask(0);
    $("s-feedback").querySelector("[data-next]").focus({ preventScroll: true });
    return;
  }
  if (e.target.closest("button[data-compare]")) {
    S.explained = $("s-explain").value;
    $("s-compare").hidden = false;
    S.done.add(2);
    renderSteps();
    const first = $("s-compare").querySelector("input");
    if (first) first.focus();
    return;
  }
  const again = e.target.closest("button[data-again]");
  if (again && S.next && S.next.top) {
    again.disabled = true;
    begin(S.next.top, S.next);
    return;
  }
  if (e.target.closest("button[data-console]") && S.lastParams) openInConsole("trace", S.lastParams);
}
