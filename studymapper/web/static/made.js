// The third view: how the store was filled, in order, with the figures counted from the store as the page
// loads and the checks read from data/review/.
import { app, run, h, put, $, raw, esc, fetchJSON, msText, BOOK, openInConsole } from "./util.js";

// Rounded as Python rounds (a tie goes to the even number), so the page quotes the README's figures:
// 74 of 80 is 92.5%, shown as 92%.
const pct = (x) => {
  const v = 100 * x, f = Math.floor(v);
  return `${v - f === 0.5 && f % 2 === 0 ? f : Math.round(v)}%`;
};

// The quotes the map takes from one passage, marked in its text.
function marked(text, quotes) {
  const ranges = [];
  for (const q of quotes) {
    let start = text.indexOf(q.quote), end = start + q.quote.length;
    if (start < 0) {
      const pattern = q.quote.trim().replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\s+/g, "\\s+");
      const m = new RegExp(pattern).exec(text);
      if (!m) continue;
      start = m.index;
      end = m.index + m[0].length;
    }
    ranges.push({ start, end, labels: [q.label] });
  }
  ranges.sort((a, b) => a.start - b.start);
  const merged = [];
  for (const r of ranges) {
    const last = merged[merged.length - 1];
    if (last && r.start <= last.end) { last.end = Math.max(last.end, r.end); last.labels.push(...r.labels); } else merged.push(r);
  }
  let html = "", pos = 0;
  for (const r of merged) {
    html += esc(text.slice(pos, r.start)) + `<mark title="${esc(r.labels.join("\n"))}">${esc(text.slice(r.start, r.end))}</mark>`;
    pos = r.end;
  }
  return raw(html + esc(text.slice(pos)));
}

function interval(result) {
  const [low, high] = result.wilson95;
  const n = result.right + result.wrong;
  return h`<span class="bar" aria-hidden="true"><i style="left:${100 * low}%;right:${100 - 100 * high}%"></i><b style="left:calc(${100 * result.right / n}% - 1px)"></b></span>`;
}

function checkRow(what, result) {
  const n = result.right + result.wrong;
  return h`<tr><td>${what}</td><td class="num">${result.right} of ${n}</td><td class="num">${pct(result.right / n)}</td>
    <td class="num">${pct(result.wilson95[0])} to ${pct(result.wilson95[1])}${interval(result)}</td></tr>`;
}

export async function start() {
  const [counts, labels, types, rules, passage, first, second, recall] = await Promise.all([
    run("counts"), run("labels"), run("types"), run("constraints"), run("passage", { passage: "ods-10.1" }),
    fetchJSON("data/review/links-1.json"), fetchJSON("data/review/links-2.json"), fetchJSON("data/review/recall-1.json"),
  ]);
  const c = counts.rows[0];
  const n = Object.fromEntries(labels.rows.map((r) => [r.label, r.count]));
  const p = passage.rows[0];
  const quotes = [
    ...p.introduces.map((q) => ({ quote: q.quote, label: `introduces ${q.concept}` })),
    ...p.links.map((q) => ({ quote: q.quote, label: `${q.from} needs ${q.to}${q.status === "active" ? "" : " (rejected)"}` })),
  ];
  const sam = app.sam;
  const r = recall.result;
  const rejectedNote = c.rejectedLinks === 1 ? "The one link" : `The ${c.rejectedLinks} links`;
  put($("made-body"), h`
    <p class="intro">Everything on these pages is in one Relate store: the course text, the map made from it, the questions, and one invented student's answers. This is how each part got there. The figures are counted from the store as the page loads (<code>counts.cypher</code>, ${msText(counts.ms)} ms).</p>
    <ol class="steps">
      <li><div><h2>Cut two open textbooks into passages</h2><div class="body"><div>
        <p>Chapters on lists, trees, heaps and graphs from <i>Open Data Structures</i> by Pat Morin, then graph search, depth-first search and shortest paths from <i>Algorithms</i> by Jeff Erickson: one passage per section, each keeping a link to the page it came from.</p></div>
        <div class="figures"><p class="figure-num">${c.modules}<small>modules</small></p><p class="figure-num">${c.passages}<small>passages</small></p></div></div></div></li>

      <li><div><h2>Name the concepts each passage introduces</h2><div class="body"><div>
        <p>Claude (<code>claude-opus-5-5</code>) read each module and named the concepts it introduces, each with the words that introduce it. Code kept a concept only when those words are in the passage, word for word.</p>
        <p>Below is one passage, with every quote the map takes from it marked. Hover over a mark to see what it supports.</p></div>
        <div class="figures"><p class="figure-num">${c.concepts}<small>concepts</small></p></div></div>
        <div class="passage"><h3>${p.heading}</h3>
          <div class="text">${marked(p.text, quotes)}</div>
          <p class="uses">${BOOK[p.book]}, <a href="${p.locator}" rel="noopener">the original page</a>. From this passage the map takes ${p.introduces.length} concepts and ${p.links.length} prerequisite links (<code>passage.cypher</code>).</p></div></div></li>

      <li><div><h2>Link each concept to the earlier ones it needs</h2><div class="body"><div>
        <p>For each concept, the model chose the earlier concepts a student must understand first, each with the sentence that shows it. Code refused a link to a later concept and a link whose words are not in the passage. Relate's constraints refuse a link stored without its quote and the passage it comes from.</p>
        <p>A separate step named the other relations between concepts (part of, a kind of, an example of, contrasts with…). The trace back does not follow them.</p></div>
        <div class="figures"><p class="figure-num">${c.activeLinks}<small>prerequisite links in use</small></p><p class="figure-num">${c.relations}<small>other relations</small></p></div></div></div></li>

      <li><div><h2>Check the links</h2><div class="body"><div>
        <p>Three Claude models (Opus 5.5, Sonnet 5.5 and Fable 5.2) judged random samples of the links against one written rule, each without seeing the others' verdicts; the majority decides. After the first check the prompt was made stricter, and the map made again.</p>
        <table class="checks"><thead><tr><th scope="col">Sample</th><th scope="col">Judged right</th><th scope="col"></th><th scope="col">95% interval</th></tr></thead><tbody>
          ${checkRow("First prompt", first.result)}
          ${checkRow("Stricter prompt", second.result)}
          ${checkRow("Links the stricter prompt dropped", second.droppedResult)}
        </tbody></table>
        <p>For ${recall.concepts.length} concepts drawn at random, the same models listed, without seeing the map, what each needs first. Of the ${r.reference} needs at least two agreed on, the map links ${r.linked} directly and reaches ${r.reached} along its links in use, as the trace does.</p>
        <p class="caveat">These are models' checks, not a person's, and a Claude model also proposed the links, so the figures may flatter the map. ${rejectedNote} judged wrong stay in the store, marked rejected, and the trace does not follow them. Every vote and reason is in <code>data/review/</code>.</p></div>
        <div class="figures"><p class="figure-num">${c.rejectedLinks}<small>links rejected</small></p></div></div></div></li>

      <li><div><h2>Write questions whose wrong answers mean something</h2><div class="body"><div>
        <p>For each concept, the model wrote three questions from its passages. Each wrong option is the answer of a student with one particular misunderstanding, stored with the concept it is about: the concept tested, or an earlier one it builds on. That tie lets a wrong answer to one question count against another concept.</p>
        <p>The answers are recorded in the repository (about $9 of model time), so the store rebuilds with no key.</p></div>
        <div class="figures"><p class="figure-num">${n.Question || 0}<small>questions</small></p><p class="figure-num">${n.Misconception || 0}<small>misunderstandings</small></p><p class="figure-num">${n.Point || 0}<small>key points</small></p></div></div></div></li>

      <li><div><h2>Invent a student</h2><div class="body"><div>
        <p>${sam.name} is made by a seeded script, <code>studymapper/student.py</code>. It answers as a student who never understood one concept would: right ${pct(sam.chanceRight.known)} of the time elsewhere, right ${pct(sam.chanceRight.gap)} of the time on that concept and less often just after it, and, when wrong, usually picking an answer that shows a misunderstanding of it. Then one last scripted wrong answer, the one the first view traces. The trace is not told which concept was planted.</p></div>
        <div class="figures"><p class="figure-num">${n.Attempt || 0}<small>answers</small></p><p class="figure-num">${n.Session || 0}<small>sessions</small></p></div></div></div></li>

      <li><div><h2>Trace a wrong answer back</h2><div class="body"><div>
        <p>One read query, <code>trace.cypher</code>, walks back from the question's concept along the links in use and counts the student's answers on each concept it reaches. No model takes part. <a href="#trace">See it on the first view</a>, or <button type="button" class="quiet" id="made-trace">open it in the console</button>.</p></div></div></div></li>
    </ol>

    <h2 style="margin-top:2.4rem">What the store holds</h2>
    <div class="body" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(18rem,1fr));gap:2rem;margin-top:0.8rem">
      <div><h3 style="font-size:var(--s0);margin-bottom:0.3rem">Nodes</h3>
        <table class="schema-table"><tbody>${labels.rows.map((x) => h`<tr><td>${x.label}</td><td class="num">${x.count}</td></tr>`)}</tbody></table></div>
      <div><h3 style="font-size:var(--s0);margin-bottom:0.3rem">Relationships</h3>
        <table class="schema-table"><tbody>${types.rows.map((x) => h`<tr><td>(${x.from})-[${x.type}]->(${x.to})</td><td class="num">${x.count}</td></tr>`)}</tbody></table></div>
      <div><h3 style="font-size:var(--s0);margin-bottom:0.3rem">Rules Relate keeps <span class="count">(${rules.rows.length})</span></h3>
        <p class="muted" style="font-size:var(--s-1)">Every node has a key no other node of its kind shares; every prerequisite link, key point and relation carries its quote and passage; an answer's time is a whole number. Relate refuses a write that breaks one.</p>
        <details><summary class="muted">All ${rules.rows.length}</summary><ul class="rules" style="list-style:none;padding:0;font-size:var(--s-1)">${rules.rows.map((x) => h`<li><code>${x.name}</code>: ${x.type.toLowerCase().replace(/_/g, " ")} on ${(x.labelsOrTypes || []).join(", ")}.${(x.properties || []).join(", ")}</li>`)}</ul></details></div>
    </div>`);
  $("made-trace").addEventListener("click", async () => {
    const answers = await run("answers", { student: sam.id });
    const last = answers.rows.find((a) => !a.correct);
    openInConsole("trace", { student: sam.id, attempt: last.attempt, asOf: answers.rows[0].atMs, excluded: [], need: 2, clear: 2 });
  });
}
