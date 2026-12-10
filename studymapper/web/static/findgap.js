// Find your own gap: a visitor picks a topic and answers as themselves. One Cypher statement,
// queries/find_gap_next.cypher, picks each question from the prerequisite links and the visitor's answers so
// far, so that a right answer rules out as near to half of what is left as the graph allows. Each answer is
// written into this tab's copy of the store as the visitor's own Attempt, never Sam's, with the same graph
// pattern as the study loop's. When no question is left, queries/find_gap_result.cypher names the likely gap
// and the chain of links back to it, each with the book's words.
import { app, run, h, put, $, msText, quote, conceptName, KIND, BOOK, reducedMotion, cypherLines, paramsHTML } from "./util.js";

// The two statements that do the choosing, by their names in queries/.
const NEXT = "find_gap_next", RESULT = "find_gap_result";

// The topics on offer: asked of the graph, never listed here.
const TOPICS = "// The topics on offer: the concepts that have a question, by how many earlier ideas each rests on\n" +
  "// within four prerequisite links in use.\n" +
  "MATCH (t:Concept) WHERE EXISTS { (:Question)-[:TESTS]->(t) }\n" +
  "MATCH ANY SHORTEST (t)((a:Concept)-[:REQUIRES {status: 'active'}]->(b:Concept)){1,4}(e:Concept)\n" +
  "WITH t, count(DISTINCT e) AS rests\n" +
  "RETURN t.id AS id, t.name AS name, rests\nORDER BY rests DESC, t.position LIMIT 8";
// The visitor: made as a topic is picked, because the query that picks the first question reads its Student.
const WRITE_STUDENT = "CREATE (:Student {id: $student, name: $name})";
// This visit's session, made with the first answer.
const WRITE_SESSION = "MATCH (s:Student {id: $student})\nCREATE (s)-[:HAD]->(:Session {id: $session, startMs: $startMs})";
// One answer: the option is matched through its question, so an option of another question writes nothing.
const WRITE_ATTEMPT = "MATCH (se:Session {id: $session})\nMATCH (q:Question {id: $question})-[:HAS_OPTION]->(o:Option {id: $option})\n" +
  "CREATE (se)-[:INCLUDES]->(a:Attempt {id: $id, atMs: $atMs, correct: $correct})-[:ANSWERS]->(q)\nCREATE (a)-[:CHOSE]->(o)\nRETURN count(*) AS made";
// If Relate has to rebuild this tab's store after an error, only the study section's writes are put back
// (keep.js): the visitor and their answers are gone, and the next answer finds no session to hang on.
const LOST = "This tab's store was rebuilt after an error, and your answers here went with it.";

const PUBLISHED = "https://owenc05.github.io/studymapper/#you";
const HONEST = "A quick check, not an exam. One right answer rules out everything that idea rests on, and a right answer can be a lucky guess.";
const MADE = "The questions and the map were written by a model from two open textbooks.";
// What the store records of a link, in the trace's words (trace.js).
const CHECKED = { reviewed: "Judged right in a check by Claude models, not by a person", extracted: "Not yet checked" };

const F = {
  writable: true, topics: [], topic: null, busy: false,
  student: null, session: null, seq: 0, clock: 0,   // the visitor; the session comes with the first answer
  reach: 0, open: 0,                                 // concepts in reach of the topic; those the gap can still be
  next: null, row: null, q: null, options: [],       // the query's answer, its first row, that row's question
  answer: null, after: null, result: null, log: [],
};

const ideas = (n) => `${n} ${n === 1 ? "idea" : "ideas"}`;
const rand8 = () => Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => "abcdefghijklmnopqrstuvwxyz0123456789"[b % 36]).join("");
const params = () => ({ student: F.student, target: F.topic.id });
const choose = () => run(NEXT, params());
const tick = () => { F.clock = Math.max(F.clock + 1000, Date.now()); return F.clock; };   // Relate wants a whole number

function shuffled(options) {
  const list = [...options];
  for (let i = list.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [list[i], list[j]] = [list[j], list[i]];
  }
  return list;
}

// Put the focus on what has just appeared, so it is read out once and Tab goes on from there.
function land(node) {
  if (!node) return;
  node.tabIndex = -1;
  node.focus({ preventScroll: true });
  node.scrollIntoView({ block: "nearest", behavior: reducedMotion() ? "auto" : "smooth" });
}

// A new question, or the result, starts at the top of the stage.
function arrive(node) {
  $("y-stage").scrollTop = 0;
  land(node);
}

// While something is written or read, the stage takes no second click.
async function once(work) {
  if (F.busy) return;
  F.busy = true;
  const off = [...document.querySelectorAll("#y-stage button:not(:disabled)")];
  for (const b of off) b.disabled = true;
  try {
    await work();
  } catch (error) {
    console.error(error);
    put($("y-body"), h`<p class="sm-failed" role="alert">This could not be worked out: ${error.message || String(error)}</p>
      <div class="sm-next"><button type="button" class="sm-btn" data-again>Start again</button></div>`);
  } finally {
    F.busy = false;
    for (const b of off) if (b.isConnected) b.disabled = false;
  }
}

export async function start() {
  F.writable = app.engine.kind === "wasm";
  put($("y-stage"), h`<div id="y-body" class="sm-stage__body"></div>`);
  if (!F.writable) {
    put($("y-body"), h`<p class="sm-feedback">Under <code>serve</code> the store is open read-only, so no answer can be written and nothing is asked here. <a class="sm-link" href="${PUBLISHED}">Try it on the published page</a></p>`);
    renderSide();
    return;
  }
  F.topics = (await app.engine.run(TOPICS, {})).rows;
  $("y-stage").addEventListener("click", onStage);
  begin(false);
}

// ----- start: the topics -----

function begin(focus) {
  Object.assign(F, { topic: null, student: null, session: null, seq: 0, reach: 0, open: 0, next: null, row: null, q: null,
    options: [], answer: null, after: null, result: null, log: [] });
  delete $("y-stage").dataset.student;
  put($("y-body"), h`<p class="sm-label">Answer as yourself. Nothing here is counted as ${app.sam.name}'s.</p>
    <p class="stem">Which of these do you find hard?</p>
    <div class="sm-options fg-topics" role="group" aria-label="Topics">${F.topics.map((t) => h`<button type="button" class="sm-option" data-topic="${t.id}">
      <span class="ltr" aria-hidden="true">${t.rests}</span><span>${t.name}</span><em>rests on ${t.rests} earlier ${t.rests === 1 ? "idea" : "ideas"}</em></button>`)}</div>
    <div class="sm-next"><button type="button" class="sm-btn sm-btn--quiet" data-topic="?">Pick one for me</button></div>`);
  renderSide();
  if (focus) arrive($("y-body").querySelector(".stem"));
}

async function pick(id) {
  F.topic = id === "?" ? F.topics[Math.floor(Math.random() * F.topics.length)] : F.topics.find((t) => t.id === id);
  F.student = `you-${rand8()}`;
  F.clock = Date.now();
  await app.engine.run(WRITE_STUDENT, { student: F.student, name: "You" });
  $("y-stage").dataset.student = F.student;
  F.next = await choose();
  F.reach = F.next.rows.length ? F.next.rows[0].open : F.topic.rests + 1;   // nothing answered: all of it is open
  F.open = F.reach;
  if (F.next.rows.length) await ask();
  else await finish(await run(RESULT, params()));
}

// ----- ask: the question the query put first -----

async function ask() {
  F.row = F.next.rows[0];
  F.q = (await run("question", { question: F.row.question })).rows[0];
  F.options = shuffled(F.q.options);
  F.answer = null;
  F.after = null;
  renderQuestion();
  renderSide();
  arrive($("y-body").querySelector(".stem"));
}

function renderQuestion() {
  const q = F.q, a = F.answer, row = F.row;
  const where = row.hops === 0 ? "the topic itself" : `${row.hops} ${row.hops === 1 ? "link" : "links"} back from the topic`;
  put($("y-body"), h`<p class="sm-label">Question ${F.log.length + (a && !a.error ? 0 : 1)}, on <b>${row.name}</b>: ${where}.</p>
    <p class="stem">${q.stem}</p>
    <div class="sm-options" role="group" aria-label="The options">${F.options.map((o, i) => {
      const mine = a && a.option === o.id;
      const state = mine ? (a.correct ? "Your answer, right" : "Your answer, wrong") : a && !a.error && o.correct ? "Right answer" : "";
      return h`<button type="button" class="sm-option ${a && !a.error && o.correct ? "is-right" : ""} ${mine ? "is-chosen" : ""}"
        data-option="${o.id}" ${a ? "disabled" : ""}><span class="ltr" aria-hidden="true">${"ABCDEF"[i]}</span><span>${o.text}</span>${state ? h`<em>${state}</em>` : ""}</button>`;
    })}</div>
    <div id="y-feedback">${a ? feedback() : ""}</div>
    ${a ? h`<div class="sm-next"><button type="button" class="sm-btn" ${a.error ? h`data-again` : h`data-next`}>${a.error ? "Start again" : F.after.next.rows.length ? "Next question" : "See the result"}</button></div>` : ""}`);
}

// What the answer ruled out, counted from what the query said was open before it and after it.
function feedback() {
  const a = F.answer, row = F.row, q = F.q;
  if (a.error) return h`<div class="sm-feedback"><p><b>The store refused the answer.</b> ${a.error}</p></div>`;
  const last = F.log[F.log.length - 1];
  const others = Math.max(0, last.before - last.after - 1);   // ruled out besides the concept asked about
  const left = last.after ? `${last.after} left.` : "Nothing is left to check.";
  const says = a.correct
    ? h`<b>Right.</b> That rules out ${row.name}${others ? ` and ${ideas(others)} it rests on` : ""}. ${left}`
    : h`<b>Not this one.</b> ${row.name} is marked as missed${others ? `, which rules out ${ideas(others)} it does not rest on` : ""}. ${left}`;
  return h`<div class="sm-feedback ${a.correct ? "right" : ""}"><p>${says}</p>
    <p>${a.correct ? "" : h`The right answer: ${q.options.find((o) => o.correct).text} `}${q.reason}</p></div>`;
}

async function openSession() {
  if (F.session) return;
  const session = `${F.student}-visit`;
  await app.engine.run(WRITE_SESSION, { student: F.student, session, startMs: F.clock });
  F.session = session;
}

async function answer(optionId) {
  const q = F.q, o = q.options.find((x) => x.id === optionId);
  const a = { option: o.id, correct: Boolean(o.correct), atMs: tick(), error: null };
  let after = { next: F.next, result: null };
  try {
    await openSession();
    F.seq += 1;
    const wrote = await app.engine.run(WRITE_ATTEMPT, { session: F.session, question: q.id, option: o.id, id: `${F.session}-${F.seq}`, atMs: a.atMs, correct: a.correct });
    if (!wrote.rows[0] || wrote.rows[0].made !== 1) throw new Error(LOST);
    const next = await choose();
    after = { next, result: next.rows.length ? null : await run(RESULT, params()) };
  } catch (error) {
    a.error = error.message || String(error);
  }
  if (!a.error) {
    const { next, result } = after;
    const open = next.rows.length ? next.rows[0].open : result.rows.length ? result.rows[0].open : 0;
    F.log.push({ name: F.row.name, correct: a.correct, before: F.open, after: open });
    F.open = open;
  }
  F.after = after;
  F.answer = a;
  renderQuestion();
  renderSide();
  land($("y-feedback").querySelector(".sm-feedback"));
}

async function advance() {
  if (F.after.next.rows.length) {
    F.next = F.after.next;
    await ask();
  } else await finish(F.after.result);
}

// ----- result: the likely gap, the chain back to it and the passage to read; or no gap -----

// A passage's text as paragraphs and code blocks (the source fences its code with ```).
function passageHTML(text) {
  return text.split("```").map((part, i) => (i % 2
    ? h`<pre><code>${part.replace(/^[^\n]*\n/, "").trimEnd()}</code></pre>`
    : part.split(/\n\s*\n/).filter((p) => p.trim()).map((p) => h`<p>${p.trim()}</p>`)));
}

async function finish(result) {
  F.result = result;
  F.row = null;
  const t = F.topic, gap = result.rows[0], asked = F.log.length;
  const kept = h`<p class="sm-hint">Your answers are in this tab's store, as <code>(:Student {id: "${F.student}"})</code>, and are gone on reload.</p>`;
  if (!gap) {
    put($("y-body"), h`<p class="sm-label">Asked ${asked} of ${F.reach}: ${asked} ${asked === 1 ? "question" : "questions"}, where one on every idea in reach would be ${F.reach}.</p>
      <h3 class="sm-stage__title" id="y-result">No gap shown on the way to <span id="y-gap">${t.name}</span></h3>
      <p>Every answer was right, and together they rule out all ${ideas(F.reach)}. That shows no gap; it does not prove there is none, since a right answer can be a lucky guess.</p>
      ${kept}
      <div class="sm-next"><button type="button" class="sm-btn" data-harder>Try a harder one</button>
        <button type="button" class="sm-btn sm-btn--quiet" data-again>Start again</button></div>`);
  } else {
    const concept = (await run("concept", { concept: gap.id })).rows[0];
    const passage = (await run("passage", { passage: concept.passageId })).rows[0];
    const also = result.rows.slice(1).map((r) => r.name);
    put($("y-body"), h`<p class="sm-label">Asked ${gap.asked} of ${gap.reach}: ${gap.asked} ${gap.asked === 1 ? "question" : "questions"}, where one on every idea in reach would be ${gap.reach}.</p>
      <h3 class="sm-stage__title" id="y-result">Your likely gap: <span id="y-gap">${gap.name}</span></h3>
      <p>${concept.summary}</p>
      ${also.length ? h`<p class="sm-hint">The answers also stop at: ${also.join(", ")}.</p>` : ""}
      ${gap.open ? h`<p class="sm-hint">${ideas(gap.open)} under it could not be asked about: no question is left on them.</p>` : ""}
      ${gap.links.length ? h`<h4>From ${t.name} back to it, in the book's words</h4>
        <ol class="sm-chain">${gap.links.map((l) => h`<li>
          <p class="link-line"><b>${conceptName(l.from)}</b> needs <b>${conceptName(l.to)}</b> <span class="kind">(${KIND[l.kind] || l.kind})</span></p>
          ${CHECKED[l.origin] ? h`<p class="link-check link-check--${l.origin}">${CHECKED[l.origin]}</p>` : ""}
          ${quote(l.quote, l.passageId)}</li>`)}</ol>`
        : h`<p class="sm-hint">It is the topic itself: no link back is needed.</p>`}
      <h4>The passage to read</h4>
      <p><i>${BOOK[passage.book] || passage.book}</i>, ${passage.heading}${passage.locator ? h`. <a class="sm-link" href="${passage.locator}" rel="noopener">Read it in the book</a>` : ""}</p>
      ${quote(concept.quote, concept.passageId)}
      <details class="sm-how"><summary>Read the passage here</summary><div class="sm-text">${passageHTML(passage.text)}</div>
        <p>The book's text (${passage.licence}) as plain text, without its figures.</p></details>
      ${kept}
      <div class="sm-next"><button type="button" class="sm-btn" data-again>Start again</button></div>`);
  }
  renderSide();
  arrive($("y-result"));
}

// A topic that rests on more than this one; with none, another of the list.
async function harder() {
  const t = F.topic;
  const more = F.topics.filter((x) => x.rests > t.rests).sort((x, y) => x.rests - y.rests)[0];
  const other = more || F.topics.find((x) => x.id !== t.id) || t;
  begin(false);
  await pick(other.id);
}

// ----- beside the stage: what is left, in the graph's terms, and the query that chose -----

function sight(summary, answer, open) {
  return h`<details class="sm-log__cypher fg-query" ${open ? "open" : ""}><summary>${summary}</summary>
    <pre class="sm-cypher sm-cypher--wrap" tabindex="0" aria-label="${answer.name}.cypher"><code>${cypherLines(answer.text)}</code></pre>
    <p class="sm-params" aria-label="Its parameters">${paramsHTML(answer.params)}</p>
    <p class="sm-hint"><code>${answer.name}.cypher</code> answered in ${msText(answer.ms)} ms, in this tab.</p></details>`;
}

function renderSide() {
  const side = $("y-side"), t = F.topic;
  const wasOpen = Boolean(side.querySelector("details.fg-query")?.open);
  const honest = h`<p class="sm-hint">${HONEST}</p><p class="sm-hint">${MADE} <a class="sm-link" href="#made">How it was made</a></p>`;
  if (!t) {
    put(side, h`<h3>How it looks for a gap</h3>
      <p>A topic rests on earlier ideas: everything it needs within four prerequisite links. The gap can be any of them, or the topic itself.</p>
      ${F.writable ? h`<p>One Cypher query picks each question so that a right answer rules out about half of what is left. Each answer is written to this tab's store, and the query reads it back.</p>` : ""}
      ${honest}`);
    return;
  }
  const gap = F.result && F.result.rows[0];
  const marks = Array.from({ length: F.reach }, (_, i) => h`<i class="fg-mark ${i < F.open ? "is-open" : gap && i === F.open ? "is-gap" : ""}"></i>`);
  const row = F.row, picked = row && !F.answer;
  put(side, h`<p class="sm-label">${F.result ? "Looked for a gap on the way to" : "Looking for a gap on the way to"}</p>
    <h3>${t.name}</h3>
    <p id="y-state"><b>${ideas(F.reach)} in reach:</b> this one and the ${F.reach - 1} it rests on. <b>${F.open} still possible.</b></p>
    <p class="fg-marks" role="img" aria-label="${F.open} of ${F.reach} still possible">${marks}</p>
    ${picked ? h`<p class="sm-hint">This question is on ${row.name} because a right answer rules out ${row.below} of the ${row.open} still possible: the most even split there is.</p>` : ""}
    ${F.log.length ? h`<ol class="fg-log">${F.log.map((x) => h`<li><b>${x.name}</b> ${x.correct ? "right" : "wrong"}: ${x.before} possible, then ${x.after}</li>`)}</ol>` : ""}
    ${honest}
    ${F.result ? sight("The query that named the result", F.result, wasOpen) : F.next ? sight("The query that picked this question", F.next, wasOpen) : ""}`);
}

// ----- clicks on the stage -----

function onStage(e) {
  const b = e.target.closest("button");
  if (!b || b.disabled || F.busy) return;
  const d = b.dataset;
  if (d.topic) once(() => pick(d.topic));
  else if (d.option) once(() => answer(d.option));
  else if (d.next !== undefined) once(advance);
  else if (d.harder !== undefined) once(harder);
  else if (d.again !== undefined) begin(true);
}
