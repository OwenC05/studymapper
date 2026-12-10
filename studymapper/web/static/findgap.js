// Find your own gap: a visitor picks a topic and answers as themselves. One Cypher statement,
// queries/find_gap_next.cypher, picks each question from the prerequisite links and the visitor's answers so
// far, so that a right answer rules out as near to half of what is left as the graph allows. Each answer is
// written into this tab's copy of the store as the visitor's own Attempt, never Sam's, with the same graph
// pattern as the study loop's. After each answer queries/find_gap_result.cypher says where the answers stop;
// when no question is left, its first row is the likely gap, with the chain of links back to it, each with
// the book's words.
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
const MADE = "The questions and the map were written by a model from two open textbooks.";
// What the store records of a link, in the trace's words (trace.js).
const CHECKED = { reviewed: "Judged right in a check by Claude models, not by a person", extracted: "Not yet checked" };

const F = {
  writable: true, topics: [], topic: null, busy: false,
  student: null, session: null, seq: 0, clock: 0,   // the visitor; the session comes with the first answer
  reach: 0, left: 0,                                 // concepts in reach of the topic; those the gap can still be
  next: null, row: null, q: null, options: [],       // the query's answer, its first row, that row's question
  answer: null, after: null, result: null, log: [],
};

const ideas = (n) => `${n} ${n === 1 ? "idea" : "ideas"}`;
const rand8 = () => Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => "abcdefghijklmnopqrstuvwxyz0123456789"[b % 36]).join("");
const params = () => ({ student: F.student, target: F.topic.id });
const choose = () => run(NEXT, params());
const tick = () => { F.clock = Math.max(F.clock + 1000, Date.now()); return F.clock; };   // Relate wants a whole number
const frame = () => $("y-stage").parentElement;

// What the gap can still be, counted from the two queries' rows: the concepts still open, and the ones the
// answers stop at. find_gap_result gives a row for each of those and does not count them as open, so a
// search that has named its gap has one idea left, not none.
function leftOf(next, result) {
  const open = next.rows.length ? next.rows[0].open : result.rows.length ? result.rows[0].open : 0;
  return open + result.rows.length;
}

function shuffled(options) {
  const list = [...options];
  for (let i = list.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [list[i], list[j]] = [list[j], list[i]];
  }
  return list;
}

// Bring the step into view without a sliced line. If it is all in view, nothing moves. If not, the stage's
// top goes under the page's bar, which shows all of a step that fits the screen and the head of a new one
// that does not. An answered step too tall for the screen shows its foot, the feedback and the way on, with
// the top of the screen on the first block that leaves the foot in.
function reveal(footFirst) {
  const bar = document.querySelector("header.nav");
  const top = (bar ? bar.getBoundingClientRect().bottom : 0) + 8, bottom = window.innerHeight - 8;
  const box = $("y-stage").getBoundingClientRect();
  let by = 0;
  if (!footFirst || box.height <= bottom - top) {
    if (box.top < top || box.bottom > bottom) by = box.top - top;
  } else {
    const heads = [...$("y-body").children].map((n) => n.getBoundingClientRect().top);
    const head = heads.find((y) => box.bottom - y <= bottom - top);
    by = head === undefined ? box.bottom - bottom : head - top;
  }
  if (Math.abs(by) > 1) window.scrollBy({ top: by, behavior: reducedMotion() ? "auto" : "smooth" });
}

// Put the focus on what has just appeared, so it is read out once and Tab goes on from there.
function land(node, footFirst) {
  if (node) {
    if (!node.matches("button, a[href], summary")) node.tabIndex = -1;
    node.focus({ preventScroll: true });
  }
  reveal(footFirst);
}

// A new question, or the result, starts at the top of the stage.
function arrive(node) {
  $("y-stage").scrollTop = 0;
  land(node, false);
}

// While something is written or read, the stage takes no second click. The button that has the focus is
// left as it is, since a disabled button drops the focus; a second press of it is turned away above.
async function once(work) {
  if (F.busy) return;
  F.busy = true;
  const off = [...document.querySelectorAll("#y-stage button:not(:disabled)")].filter((b) => b !== document.activeElement);
  for (const b of off) b.disabled = true;
  try {
    await work();
  } catch (error) {
    console.error(error);
    put($("y-body"), h`<p class="sm-failed" role="alert">This could not be worked out: ${error.message || String(error)}</p>
      <div class="sm-next"><button type="button" class="sm-btn" data-again>Start again</button></div>`);
    land($("y-body").querySelector(".sm-failed"), false);
  } finally {
    F.busy = false;
    for (const b of off) if (b.isConnected) b.disabled = false;
  }
}

export async function start() {
  F.writable = app.engine.kind === "wasm";
  put($("y-stage"), h`<div id="y-body" class="sm-stage__body"></div>`);
  if (!F.writable) {
    put($("y-body"), h`<p class="sm-feedback">Under <code>serve</code> the store is open read-only, so no answer can be written and nothing is asked here. The same questions are asked in a terminal by <code>uv run --locked python -m studymapper find-gap</code>. Or <a class="sm-link" href="${PUBLISHED}">try it on the published page</a>.</p>`);
    renderSide();
    return;
  }
  F.topics = (await app.engine.run(TOPICS, {})).rows;
  $("y-stage").addEventListener("click", onStage);
  begin(false);
}

// ----- start: the topics -----

function begin(focus) {
  Object.assign(F, { topic: null, student: null, session: null, seq: 0, reach: 0, left: 0, next: null, row: null, q: null,
    options: [], answer: null, after: null, result: null, log: [] });
  delete $("y-stage").dataset.student;
  frame().dataset.state = "start";
  put($("y-body"), h`<div class="fg-first"><button type="button" class="sm-btn sm-btn--accent" data-topic="?">Pick one for me</button>
      <p class="stem">or choose one you find hard</p></div>
    <div class="sm-options fg-topics" role="group" aria-label="Topics">${F.topics.map((t) => h`<button type="button" class="sm-option" data-topic="${t.id}">
      <span>${t.name}</span> <em>rests on ${t.rests} earlier ${t.rests === 1 ? "idea" : "ideas"}</em></button>`)}</div>`);
  renderSide();
  if (focus) arrive($("y-body").querySelector("[data-topic]"));
}

async function pick(id) {
  F.topic = id === "?" ? F.topics[Math.floor(Math.random() * F.topics.length)] : F.topics.find((t) => t.id === id);
  F.student = `you-${rand8()}`;
  F.clock = Date.now();
  await app.engine.run(WRITE_STUDENT, { student: F.student, name: "You" });
  $("y-stage").dataset.student = F.student;
  F.next = await choose();
  F.reach = F.next.rows.length ? F.next.rows[0].open : F.topic.rests + 1;   // nothing answered: all of it is open
  F.left = F.reach;
  if (F.next.rows.length) await ask();
  else await finish(await run(RESULT, params()));
}

// ----- ask: the question the query put first -----

async function ask(row = F.next.rows[0]) {      // checkIdea() brings its own row
  F.row = row;
  F.q = (await run("question", { question: F.row.question })).rows[0];
  F.options = shuffled(F.q.options);
  F.answer = null;
  F.after = null;
  frame().dataset.state = "ask";
  renderQuestion();
  renderSide();
  arrive($("y-body").querySelector(".stem"));
  drawnAt = performance.now();
}

function renderQuestion() {
  const q = F.q, a = F.answer, row = F.row;
  const where = row.hops === 0 ? "the topic itself" : `${row.hops} ${row.hops === 1 ? "link" : "links"} back from the topic`;
  put($("y-body"), h`<p class="sm-label">${row.check ? h`A fresh question on <b>${row.name}</b>.` : h`Question ${F.log.length + (a && !a.error ? 0 : 1)}, on <b>${row.name}</b>: ${where}.`}</p>
    <p class="stem">${q.stem}</p>
    <div class="sm-options ${a ? "is-answered" : ""}" role="group" aria-label="The options">${F.options.map((o, i) => {
      const mine = a && a.option === o.id;
      const state = mine ? (a.correct ? "Your answer, right" : "Your answer, wrong") : a && !a.error && o.correct ? "Right answer" : "";
      return h`<button type="button" class="sm-option ${a && !a.error && o.correct ? "is-right" : ""} ${mine ? "is-chosen" : ""}"
        data-option="${o.id}" ${a ? "disabled" : ""}><span class="ltr" aria-hidden="true">${"ABCDEF"[i]}</span><span>${o.text}</span>${state ? h`<em>${state}</em>` : ""}</button>`;
    })}</div>
    <div id="y-feedback">${a ? feedback() : ""}</div>
    ${a ? h`<div class="sm-next"><button type="button" class="sm-btn" ${a.error ? h`data-again` : h`data-next`}>${a.error ? "Start again" : F.after.next.rows.length ? "Next question" : "See the result"}</button></div>` : ""}
    ${a && a.error ? "" : h`<button type="button" class="fg-change" data-again>Choose another topic</button>`}`);
}

// What the answer ruled out, counted from what the queries said was left before it and after it. A right
// answer rules out its concept and what that rests on. A wrong one keeps its concept, and rules out the rest.
function feedback() {
  const a = F.answer, row = F.row, q = F.q;
  if (a.error) return h`<div class="sm-feedback"><p><b>The store refused the answer.</b> ${a.error}</p></div>`;
  const last = F.log[F.log.length - 1];
  const out = last.before - last.after;
  const left = last.after ? `${last.after} left.` : "Nothing is left.";
  // A right check can open ideas again, so it counts nothing ruled out: it says where the answers stop now.
  const stop = row.check ? F.after.result.rows[0] : null;
  const says = row.check && a.correct
    ? h`<b>Right.</b> ${row.name} is ruled out now. ${stop ? `Your answers now stop at ${stop.name}.` : "No wrong answer still stands."} ${left}`
    : a.correct
    ? h`<b>Right.</b> That rules out ${row.name}${out > 1 ? ` and ${ideas(out - 1)} it rests on` : ""}. ${left}`
    : h`<b>Not this one.</b> ${row.name} is marked as missed${out > 0 ? `, which rules out ${ideas(out)} it does not rest on` : ""}. ${left}`;
  // the right option is marked in its place above; the words are here once more for whoever has it read out
  return h`<div class="sm-feedback ${a.correct ? "right" : ""}"><p>${says}</p>
    <p>${a.correct ? "" : h`<span class="sr-only">The right answer: ${q.options.find((o) => o.correct).text} </span>`}${q.reason}</p></div>`;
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
    after = { next: await choose(), result: await run(RESULT, params()) };
  } catch (error) {
    a.error = error.message || String(error);
  }
  if (!a.error) {
    const left = leftOf(after.next, after.result);
    F.log.push({ name: F.row.name, correct: a.correct, before: F.left, after: left });
    F.left = left;
  }
  F.after = after;
  F.answer = a;
  renderQuestion();
  renderSide();
  land($("y-feedback").querySelector(".sm-feedback"), true);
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

// How few questions it took, under the name: the count alone.
const count = (asked, reach) => h`<p class="fg-count" id="y-count"><b>Asked ${asked} of ${reach}</b></p>`;

// Every ending has one order: what was found, what it means in one sentence, the one thing to do next as
// the main button; then the evidence, folded; then "Start again", quiet and last.
async function finish(result) {
  F.result = result;
  F.row = null;
  F.left = leftOf({ rows: [] }, result);
  const t = F.topic, gap = result.rows[0], asked = F.log.length;
  const kept = h`<p class="sm-hint">Your answers are in this tab's store, as <code>(:Student {id: "${F.student}"})</code>, and are gone on reload.</p>`;
  const again = h`<div class="sm-next"><button type="button" class="sm-btn sm-btn--quiet" data-again>Start again</button></div>`;
  frame().dataset.state = "result";
  if (!gap) {
    // with no gap, an idea missed earlier has been answered right since, in a check
    const missed = [...new Set(F.log.filter((x) => !x.correct).map((x) => x.name))];
    const how = !missed.length ? `Every answer was right, and together they rule out all ${ideas(F.reach)}`
      : `${missed.length === 1 ? `You missed ${missed[0]} at first and got a fresh question on it` : `You missed ${ideas(missed.length)} at first and got a fresh question on each of them`} right, and your latest answers rule out all ${ideas(F.reach)}`;
    put($("y-body"), h`<h3 class="sm-stage__title fg-name fg-name--none" id="y-result">No gap shown on the way to <span id="y-gap">${t.name}</span></h3>
      ${count(asked, F.reach)}
      <p class="fg-def">${how}: that shows no gap, but does not prove there is none, since a right answer can be a lucky guess.</p>
      <div class="fg-go"><button type="button" class="sm-btn" data-harder>Try a harder one</button></div>
      ${kept}
      ${again}`);
  } else {
    const concept = (await run("concept", { concept: gap.id })).rows[0];
    const passage = (await run("passage", { passage: concept.passageId })).rows[0];
    const also = result.rows.slice(1).map((r) => r.name);
    const end = gap.chain.length - 1;
    // the check is offered only while a question on the gap is left: beside the reading, and at the passage's end
    const can = Boolean(await freshQuestion(gap.id));
    const check = (cls) => (can ? h`<button type="button" class="sm-btn sm-btn--quiet ${cls}" data-check>Check this idea</button>` : "");
    // the reading is the main button; the book's words on each link of the chain are one click away
    put($("y-body"), h`<h3 class="sm-stage__title fg-name" id="y-result"><small>Your likely gap</small><span id="y-gap">${gap.name}</span></h3>
      ${count(gap.asked, gap.reach)}
      <p class="fg-def">${concept.summary}</p>
      <div class="fg-go ${can ? "fg-two" : ""}">
      <details class="sm-how fg-read"><summary class="sm-btn">Read the passage here</summary>
        ${quote(concept.quote, concept.passageId)}
        <p><i>${BOOK[passage.book] || passage.book}</i>, ${passage.heading}${passage.locator ? h`. <a class="sm-link" href="${passage.locator}" rel="noopener">Read it in the book</a>` : ""}</p>
        <div class="sm-text">${passageHTML(passage.text)}</div>
        <p>The book's text (${passage.licence}) as plain text, without its figures.</p>${check("")}</details>
      ${check("fg-check")}</div>
      ${gap.links.length ? h`<p class="fg-path">${gap.chain.map((id, i) => h`${i ? h`<i>needs</i>` : ""}<span class="${i === end ? "is-gap" : i ? "" : "is-topic"}">${conceptName(id)}</span>`)}</p>
        <details class="sm-how fg-words"><summary>The book's words on each link</summary>
        <ol class="sm-chain">${gap.links.map((l, i) => h`<li>
          <p class="link-line"><b>${conceptName(l.from)}</b> needs <b class="${i === end - 1 ? "is-gap" : ""}">${conceptName(l.to)}</b> <span class="kind">(${KIND[l.kind] || l.kind})</span></p>
          ${quote(l.quote, l.passageId)}
          ${CHECKED[l.origin] ? h`<p class="link-check link-check--${l.origin}">${CHECKED[l.origin]}</p>` : ""}</li>`)}</ol></details>`
        : h`<p class="sm-hint">It is the topic itself: no link back is needed.</p>`}
      ${also.length ? h`<p class="sm-hint">The answers also stop at: ${also.join(", ")}.</p>` : ""}
      ${gap.open ? h`<p class="sm-hint">${ideas(gap.open)} under it could not be asked about: no question is left on them.</p>` : ""}
      ${kept}
      ${again}`);
  }
  renderSide();
  arrive($("y-result"));
  drawnAt = performance.now();
}

// A topic that rests on more than this one; with none, another of the list.
async function harder() {
  const t = F.topic;
  const more = F.topics.filter((x) => x.rests > t.rests).sort((x, y) => x.rests - y.rests)[0];
  const other = more || F.topics.find((x) => x.id !== t.id) || t;
  begin(false);
  await pick(other.id);
}

// ----- check: one fresh question on the named gap -----

// A question on a concept that this visitor has not answered, read from their own answers in the tab's store.
const FRESH = "MATCH (s:Student {id: $student})\n" +
  "WITH COLLECT { MATCH (s)-[:HAD]->(:Session)-[:INCLUDES]->(:Attempt)-[:ANSWERS]->(q:Question) RETURN q.id } AS answered\n" +
  "MATCH (q:Question)-[:TESTS]->(:Concept {id: $concept})\nWHERE NOT q.id IN answered\n" +
  "RETURN q.id AS question ORDER BY q.id LIMIT 1";

async function freshQuestion(concept) {
  const { rows } = await app.engine.run(FRESH, { student: F.student, concept });
  return rows.length ? rows[0].question : null;
}

// The question screen and the way an answer is written are the quiz's own; the row says it is a check. With
// the result put away, the side panel and the marks read as they do while the search goes on.
async function checkIdea() {
  const gap = F.result.rows[0];
  const question = await freshQuestion(gap.id);
  F.result = null;
  await ask({ id: gap.id, name: gap.name, question, check: true });
}

// ----- beside the stage: what is left, in the graph's terms; the rest is one click away -----

function sight(summary, why, answer, open) {
  return h`<details class="sm-log__cypher fg-query" ${open ? "open" : ""}><summary>${summary}</summary>
    ${why ? h`<p class="sm-hint">${why}</p>` : ""}
    <pre class="sm-cypher sm-cypher--wrap" tabindex="0" aria-label="${answer.name}.cypher"><code>${cypherLines(answer.text)}</code></pre>
    <p class="sm-params" aria-label="Its parameters">${paramsHTML(answer.params)}</p>
    <p class="sm-hint"><code>${answer.name}.cypher</code> answered in ${msText(answer.ms)} ms, in this tab.</p></details>`;
}

// The line that counts what is left. At the result it says which ideas those are.
function state() {
  const reach = `${ideas(F.reach)} in reach`;
  if (!F.result) return h`${reach}, <b>${F.left} still possible</b>`;
  const named = F.result.rows.length, open = named ? F.result.rows[0].open : 0;
  if (!named) return h`${reach}, <b>none left</b>`;
  return h`${reach}, <b>${F.left} left</b>: ${named === 1 ? "the one named" : `the ${named} the answers stop at`}${open ? `, and ${open} under ${named === 1 ? "it" : "them"} with no question left` : ""}`;
}

// One mark for each concept in reach: filled while the gap can still be there, blue for a gap that is named.
function mark(i) {
  const named = F.result ? F.result.rows.length : 0;
  return `fg-mark${i < named ? " is-gap" : i < F.left ? " is-open" : ""}`;
}

// The marks that changed are drawn as they were and then let go, last first, so the row is seen to empty.
function settle(side, before) {
  const marks = [...side.querySelectorAll(".fg-mark")];
  if (reducedMotion() || before.length !== marks.length) return;
  const moved = marks.map((m, i) => ({ m, was: before[i], now: m.className })).filter((x) => x.was !== x.now);
  for (const x of moved) x.m.className = x.was;
  void side.offsetWidth;
  moved.forEach((x, k) => {
    x.m.style.transitionDelay = `${Math.min((moved.length - 1 - k) * 12, 180)}ms`;
    x.m.className = x.now;
  });
}

function renderSide() {
  const side = $("y-side"), t = F.topic;
  const isOpen = (name) => Boolean(side.querySelector(`details.${name}`)?.open);
  const queryOpen = isOpen("fg-query"), moreOpen = isOpen("fg-more");
  const before = [...side.querySelectorAll(".fg-mark")].map((m) => m.className);
  // what was beside the question in full, kept one click away
  const rests = "A topic rests on earlier ideas: everything it needs within four prerequisite links. The gap can be any of them, or the topic itself.";
  const more = (first) => h`<details class="sm-log__cypher fg-more" ${moreOpen ? "open" : ""}><summary>${F.writable ? "How it works, and who wrote the questions" : "Who wrote the questions"}</summary>
    ${first ? h`<p>${first}</p>` : ""}
    ${F.writable ? h`<p>${rests}</p>
      <p>Each answer is written to this tab's store, and the query reads it back. Nothing here is counted as ${app.sam.name}'s.</p>` : ""}
    <p>${MADE} <a class="sm-link" href="#made">How it was made</a></p></details>`;
  if (!t) {
    put(side, h`<h3>How it looks for a gap</h3>
      <p>${F.writable ? "One Cypher query picks each question so that a right answer rules out about half of what is left." : rests}</p>
      ${more("")}`);
    return;
  }
  const row = F.row, picked = row && !F.answer;
  const why = picked ? `This question is on ${row.name} because a right answer rules out ${row.below} of the ${F.left} still possible: the most even split there is.` : "";
  put(side, h`<p class="sm-label">${F.result ? "Looked for a gap on the way to" : "Looking for a gap on the way to"}</p>
    <h3>${t.name}</h3>
    <p id="y-state">${state()}</p>
    <p class="fg-marks" role="img" aria-label="${F.left} of ${F.reach} ${F.result ? "left" : "still possible"}">${Array.from({ length: F.reach }, (_, i) => h`<i class="${mark(i)}"></i>`)}</p>
    ${picked ? h`<p class="sm-hint">${row.check ? "Asked to see whether your answers still stop at this idea." : `A right answer to this one rules out ${row.below} of the ${F.left}.`}</p>` : ""}
    ${F.log.length ? h`<ol class="fg-log">${F.log.map((x) => h`<li><b>${x.name}</b> ${x.correct ? "right" : "wrong"}: ${x.before} possible, then ${x.after}</li>`)}</ol>` : ""}
    ${F.result ? sight("The query that named the result", "", F.result, queryOpen) : F.next && !row?.check ? sight("The query that picked this question", why, F.next, queryOpen) : ""}
    ${more(`${ideas(F.reach)} in reach: ${t.name} and the ${F.reach - 1} it rests on.`)}`);
  settle(side, before);
}

// ----- clicks on the stage -----

// When a press last redrew the stage: with a question, a result or the topics. The second click of a double
// click lands on what has just been drawn there, so a press within 400 ms of it is dropped.
let drawnAt = 0;

function onStage(e) {
  const b = e.target.closest("button");
  // The pause counts from when the click was made, not from when the page takes it: a page still busy after a
  // redraw takes the second click of a double click late. (A browser that stamps clicks by the wall clock falls
  // back to now.)
  const madeAt = Math.min(e.timeStamp, performance.now());
  if (!b || b.disabled || F.busy || madeAt - drawnAt < 400) return;
  const d = b.dataset;
  if (d.topic) once(() => pick(d.topic));
  else if (d.option) once(() => answer(d.option));
  else if (d.next !== undefined) once(advance);
  else if (d.harder !== undefined) once(harder);
  else if (d.check !== undefined) once(checkIdea);
  else if (d.again !== undefined) { begin(true); drawnAt = performance.now(); }
}
