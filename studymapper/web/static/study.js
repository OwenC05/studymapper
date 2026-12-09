// The study loop: answer as Sam on the concept the trace suspects, read the passage that introduces it,
// explain it back, answer again, then trace again. Each answer is written into this tab's copy of the
// store, with the same statements the store was built with (queries/write_student.cypher and
// queries/write_attempts.cypher, here for one answer at a time), and the page's named queries read it back.
// The trace section above keeps counting Sam's scripted answers only; this section counts the new ones too.
import { app, run, h, put, $, day, msText, plural, word, quote, conceptName, lowerFirst, BOOK, reducedMotion, openInConsole, cypherHTML } from "./util.js";

const WRITE_SESSION = "MATCH (s:Student {id: $student})\nCREATE (s)-[:HAD]->(:Session {id: $session, startMs: $startMs})";
const WRITE_ATTEMPT = "MATCH (se:Session {id: $session}), (q:Question {id: $question}), (o:Option {id: $option})\n" +
  "CREATE (se)-[:INCLUDES]->(a:Attempt {id: $id, atMs: $atMs, correct: $correct})-[:ANSWERS]->(q)\nCREATE (a)-[:CHOSE]->(o)";

const STEPS = [
  ["Check the suspicion", "A question on it"],
  ["Read the passage", "Where the book introduces it"],
  ["Explain it back", "In your own words"],
  ["Answer again", "A different question on it"],
  ["Trace again", "What the answers say now"],
];
const VERDICT = { suspect: "Suspected", unclear: "Unclear", untested: "No answers yet", cleared: "Ruled out" };
const SHOWN = 0.6, SHAKY = 0.35;
const standing = (m) => (!m || m.answered === 0 ? "no answers" : m.score >= SHOWN ? "shown" : m.score >= SHAKY ? "shaky" : "not shown");
const fmt = (m) => (m && m.answered ? m.score.toFixed(2) : "none");

const S = {
  top: null, concept: null, questions: [], step: 0, reached: 0, round: 0, done: new Set(),
  answers: [], session: null, clock: 0, before: null, writable: true, seq: 0, explained: "", lastParams: null, writes: [],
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
      : h`<p class="sm-log__empty">Each answer becomes an <code>Attempt</code> node, linked to its question and the option chosen, and every query on the page counts it from then on.</p>`}
    <details class="sm-log__cypher"><summary>The two write statements</summary><pre class="sm-cypher"><code>${cypherHTML(WRITE_SESSION)}\n\n${cypherHTML(WRITE_ATTEMPT)}</code></pre></details>`);
}

export async function start() {
  const sam = app.sam;
  S.writable = app.engine.kind === "wasm";
  const params = { student: sam.id, attempt: app.last.attempt, asOf: app.asOf, excluded: [], need: 3, clear: 2 };
  const [trace, mastery, ready] = await Promise.all([
    run("trace", params), run("mastery", { student: sam.id, asOf: app.asOf }), run("ready_next", { student: sam.id, asOf: app.asOf }),
  ]);
  S.top = trace.rows.find((r) => r.verdict === "suspect") || trace.rows.find((r) => r.hops === 0);
  S.concept = (await run("concept", { concept: S.top.id })).rows[0];
  S.questions = await Promise.all(S.concept.questions.map(async (q) => (await run("question", { question: q.id })).rows[0]));
  S.before = { row: S.top, mastery: mastery.rows.find((m) => m.concept === S.top.id), ready: ready.rows };
  S.clock = app.asOf;
  put($("s-stage"), h`<div id="s-body" class="sm-stage__body"></div><aside id="s-log" class="sm-log" aria-label="Written to this tab's store"></aside>`);
  renderLog();
  $("s-steps").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-step]");
    if (b && !b.disabled) go(Number(b.dataset.step));
  });
  $("s-stage").addEventListener("click", onStage);
  $("s-stage").addEventListener("change", onChange);
  go(0, false);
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

// ----- steps 1 and 4: a question on the suspected concept; each round takes the next two of its questions -----

const questionFor = (step) => S.questions[(2 * S.round + (step === 0 ? 0 : 1)) % S.questions.length];

function ask(step) {
  const q = questionFor(step);
  const answered = S.answers.find((a) => a.step === step && a.round === S.round);
  const top = S.top, sam = app.sam.name;
  const lead = step === 0
    ? h`The trace suspects <b>${top.name}</b>: ${plural(top.fails + top.hits, "answer")} of ${sam}'s against it, ${plural(top.passes, "answer")} for it. Answer as ${sam} would now.`
    : h`A different question on <b>${top.name}</b>, after reading and explaining it.`;
  put($("s-body"), h`<p class="sm-label">${lead}</p>
    ${S.writable ? "" : h`<p class="sm-feedback">This page is served from the store opened read-only, so your answers are not written. On the published page they go into the tab's own copy.</p>`}
    <p class="stem">${q.stem}</p>
    <div class="sm-options" role="group" aria-label="The options">${[...q.options].sort((a, b) => a.position - b.position).map((o, i) => h`
      <button type="button" class="sm-option ${answered && o.correct ? "is-right" : ""} ${answered && answered.option === o.id ? "is-chosen" : ""}"
        data-option="${o.id}" ${answered ? "disabled" : ""}><span class="ltr" aria-hidden="true">${"ABCDEF"[i]}</span><span>${o.text}</span></button>`)}</div>
    <div id="s-feedback" aria-live="polite">${answered ? feedback(q, answered, step) : ""}</div>`);
}

function feedback(q, a, step) {
  const chosen = q.options.find((o) => o.id === a.option);
  const next = step === 0 ? "Next: read the passage" : "Next: trace again";
  const stored = a.error
    ? h`<p class="sm-hint">The store refused the answer: ${a.error}</p>`
    : S.writable ? h`<p class="sm-hint">Written to this tab's store as an answer of ${app.sam.name}'s, ${day(a.atMs)}, in ${msText(a.ms)} ms.</p>` : "";
  if (a.correct) {
    return h`<div class="sm-feedback right"><p><b>Right.</b> ${q.reason}</p>${q.quote ? quote(q.quote, q.passageId) : ""}</div>${stored}${nextButton(next)}`;
  }
  const belief = chosen && chosen.misconception
    ? h` It is the answer of a student who ${lowerFirst(chosen.misconception).replace(/\.$/, "")}: a misunderstanding about ${chosen.aboutName}.` : "";
  return h`<div class="sm-feedback"><p><b>Not this one.</b>${belief}</p><p>${q.reason}</p>${q.quote ? quote(q.quote, q.passageId) : ""}</div>${stored}${nextButton(next)}`;
}

async function answer(optionId) {
  const step = S.step;
  const q = questionFor(step);
  const o = q.options.find((x) => x.id === optionId);
  // the answer's time: now, and never before the answer it follows (Relate's rules want a whole number)
  S.clock = Math.max(S.clock + 1000, Date.now());
  const a = { round: S.round, step, question: q.id, option: o.id, correct: Boolean(o.correct), atMs: S.clock, ms: 0, error: null };
  if (S.writable) {
    try {
      const t = performance.now();
      if (!S.session) {
        S.session = `sam-visit-${S.clock}`;
        const r = await app.engine.run(WRITE_SESSION, { student: app.sam.id, session: S.session, startMs: S.clock });
        S.writes.push({ text: `(:Student {id: "${app.sam.id}"})-[:HAD]->(:Session {id: "${S.session}"})`, ms: r.ms });
      }
      S.seq += 1;
      a.id = `${S.session}-${S.seq}`;
      const r = await app.engine.run(WRITE_ATTEMPT, { session: S.session, question: q.id, option: o.id, id: a.id, atMs: a.atMs, correct: a.correct });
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

// ----- step 3: explain it back, then compare with the key points -----

function explain() {
  const c = S.concept;
  const needs = S.top.chain.length > 1 ? conceptName(S.top.chain[S.top.chain.length - 2]) : null;
  put($("s-body"), h`<p class="sm-label">Without looking back, explain <b>${c.name}</b> in your own words${needs ? h`, and why <b>${needs}</b> needs it` : ""}.</p>
    <label class="sm-field-label" for="s-explain">Your explanation. It stays in this tab; nothing stores it.</label>
    <textarea id="s-explain" class="sm-explain" rows="4">${S.explained}</textarea>
    <p class="sm-next"><button type="button" class="sm-btn" data-compare>Compare with the key points</button></p>
    <div id="s-compare" hidden>
      <p class="sm-label">Tick each point your explanation covers.</p>
      <ul class="sm-points">${c.points.map((x, i) => h`<li><label><input type="checkbox" data-point="${i}"><span>${x.text}</span></label></li>`)}</ul>
      <p class="sm-next"><button type="button" class="sm-btn" data-next>Next: answer again</button><span class="sm-hint" id="s-covered" aria-live="polite"></span></p>
    </div>`);
}

function onChange(e) {
  if (e.target.id === "s-explain") { S.explained = e.target.value; return; }
  if (!e.target.matches("input[data-point]")) return;
  const boxes = [...$("s-stage").querySelectorAll("input[data-point]")];
  const n = boxes.filter((b) => b.checked).length;
  $("s-covered").textContent = n === boxes.length ? "All of them." : `${n} of ${boxes.length}. The passage is one step back.`;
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
  const was = S.before.row, now = trace.rows.find((r) => r.id === S.top.id) || was;
  const m0 = S.before.mastery, m1 = mastery.rows.find((m) => m.concept === S.top.id);
  const ids0 = new Set(S.before.ready.map((r) => r.concept));
  const fresh = ready.rows.filter((r) => !ids0.has(r.concept));
  const mine = S.answers.filter((a) => !a.error);
  const right = mine.filter((a) => a.correct).length;
  const topNow = trace.rows.find((r) => r.verdict === "suspect");
  const tally = mine.length === 1 ? (right ? "and it was right" : "and it was wrong") : `${right ? word(right) : "none"} of them right`;
  put($("s-body"), h`<p class="sm-label">The page's own queries again, counting ${S.writable ? `your ${plural(mine.length, "answer")} as ${sam.name}'s, ${tally}` : "no new answers: this store is read-only"}.</p>
    <dl class="sm-compare">
      <div><dt>The trace's verdict on ${S.top.name}</dt><dd>${VERDICT[now.verdict]}<small>${now.passes} for, ${now.fails + now.hits} against; before, ${was.passes} for, ${was.fails + was.hits} against</small></dd></div>
      <div><dt>${sam.name}'s score on it</dt><dd>${fmt(m1)}<small>${standing(m1)}; before, ${fmt(m0)}, ${standing(m0)}</small></dd></div>
      <div><dt>Ready to learn next</dt><dd>${ready.rows.length} concepts<small>${fresh.length ? `newly ready: ${fresh.map((r) => r.name).join(", ")}` : `before, ${S.before.ready.length}`}</small></dd></div>
    </dl>
    <p>${explainChange(now, m0, m1, topNow)}</p>
    <p class="sm-hint"><code>trace.cypher</code> ${msText(trace.ms)} ms, <code>mastery.cypher</code> ${msText(mastery.ms)} ms, <code>ready_next.cypher</code> ${msText(ready.ms)} ms. The score moves 40% of the way to each new answer; a concept counts as shown at 0.6, and as ready next when it is not yet shown and everything it needs has its last two answers right.</p>
    <p class="sm-next"><button type="button" class="sm-btn" data-again>Go round again</button>
      <button type="button" class="sm-btn sm-btn--quiet" data-console>Open this trace in the console</button></p>`);
  S.lastParams = params;
}

function explainChange(now, m0, m1, topNow) {
  const name = S.top.name;
  if (!S.writable) return "Nothing changed: the store this page reads is open read-only.";
  const score = `The score, which follows the latest answers, went from ${fmt(m0)} to ${fmt(m1)}${m1 && m1.score >= SHOWN ? ": it now counts the concept as shown" : ""}.`;
  if (now.verdict === "suspect") {
    return `The trace still suspects ${name}. It counts every answer up to now, and a concept stays suspected while the answers against it outnumber those for it: ${now.fails + now.hits} against, ${now.passes} for. ${score}`;
  }
  if (topNow) return `The trace no longer suspects ${name}; it now points to ${topNow.name}. ${score}`;
  return `The trace no longer suspects ${name}, and names nothing else: not enough answers either way. ${score}`;
}

// ----- clicks on the stage -----

function onStage(e) {
  const o = e.target.closest("button[data-option]");
  if (o && !o.disabled) { answer(o.dataset.option); return; }
  if (e.target.closest("button[data-next]")) { go(Math.min(S.step + 1, STEPS.length - 1)); return; }
  if (e.target.closest("button[data-compare]")) {
    S.explained = $("s-explain").value;
    $("s-compare").hidden = false;
    S.done.add(2);
    renderSteps();
    const first = $("s-compare").querySelector("input");
    if (first) first.focus();
    return;
  }
  if (e.target.closest("button[data-again]")) {
    S.round += 1;
    S.done.clear();
    S.reached = 0;
    S.explained = "";
    go(0);
    return;
  }
  if (e.target.closest("button[data-console]") && S.lastParams) openInConsole("trace", S.lastParams);
}
