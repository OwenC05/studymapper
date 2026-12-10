// How the links and the trace were checked: the model reviews in data/review/ and the benchmark in
// data/benchmark/results.json, both written by the repository's own commands. Nothing here needs Relate.
import { h, put, $, fetchJSON, pct, Word } from "./util.js";

// A count, its 95% Wilson interval as a band, and the share itself as a tick.
function bar(x, ink = false) {
  const [low, high] = x.wilson95;
  return h`<span class="sm-bar${ink ? " sm-bar--ink" : ""}" aria-hidden="true"><i style="left:${100 * low}%;right:${100 - 100 * high}%"></i><b style="left:calc(${100 * x.count / x.of}% - 1.5px)"></b></span>`;
}
const share = (x) => h`${x.count} of ${x.of}, ${pct(x.count / x.of)}`;
const band = (x) => `${pct(x.wilson95[0])} to ${pct(x.wilson95[1])}`;
const counted = (r) => ({ count: r.right, of: r.right + r.wrong, wilson95: r.wilson95 });

// the flex row sits inside the cell, so the cell keeps its place in the table's row
function row(what, x, ink = false) {
  return h`<tr><td>${what}</td><td class="num">${share(x)}</td><td><span class="sm-bar-cell">${bar(x, ink)}<span class="sm-band">${band(x)}</span></span></td></tr>`;
}

// The benchmark's added cases, the two-gap one first, and its methods in plain words.
const CASES = {
  twoGaps: "Two gaps: name the one behind the question",
  noLabels: "No labels on the wrong options",
  randomOptions: "Wrong options picked at random",
};
const METHODS = {
  mostMistakes: "most wrong answers, by concept tested",
  mostMistakesByMisunderstanding: "most wrong answers, by misunderstanding shown",
  searchTop: "a text search alone",
  searchWithRecord: "text search, then most wrong answers",
  evidenceNoLinks: "the trace's counts on every concept, no links",
  evidenceEarlier: "the trace's counts on earlier concepts, no links",
};

// A lead that the figures do not hold up: each share lies inside the other's 95% interval. Said from the
// two counts and their intervals, so it goes when the benchmark's figures no longer say it.
function level(a, b) {
  const inside = (x, y) => y.wilson95 && x.count / x.of >= y.wilson95[0] && x.count / x.of <= y.wilson95[1];
  const lead = Math.abs(a.count - b.count);
  if (!lead || !inside(a, b) || !inside(b, a)) return "";
  return `. About level: a lead of ${lead} ${lead === 1 ? "student" : "students"}, and the 95% intervals overlap (${band(a)} and ${band(b)})`;
}

// One case as a row: what the trace found, and the best any other method did on the same students.
function caseRow(methods, label) {
  const { trace, ...others } = methods;
  const most = Math.max(...Object.values(others).map((m) => m.found.count));
  const [first, ...tied] = Object.keys(others).filter((k) => others[k].found.count === most);
  return h`<tr><td>${label}</td><td class="num">${trace.found.count}</td><td><b>${most}</b>, ${METHODS[first] || first}${tied.length ? ` (${tied.length} more tie)` : ""}${level(trace.found, others[first].found)}</td></tr>`;
}

// The trace against counting misunderstandings, worked out from the two figures. A lead is never shown bare:
// where it comes from and how its rule was chosen follow it.
function againstTheCount(walk, count) {
  const adds = "the walk adds the chain and the book's words for each link.";
  if (walk === count) return `That count finds as many; ${adds}`;
  if (walk < count) return `That count finds ${count - walk} more than the trace does; ${adds}`;
  return h`The trace finds ${walk - count} more ${walk - count === 1 ? "gap" : "gaps"} than that count. <span class="sm-caveat">Read that lead with care: it comes from how the trace ranks suspects, a rule chosen after the first run, and every invented student here is scripted in the way that ranking rewards. <a class="sm-link" href="https://github.com/OwenC05/studymapper/blob/main/docs/benchmark.md#how-the-rule-was-chosen">Where the lead comes from</a></span>`;
}

export async function start() {
  const [first, second, recall, bench] = await Promise.all([
    fetchJSON("data/review/links-1.json"), fetchJSON("data/review/links-2.json"),
    fetchJSON("data/review/recall-1.json"), fetchJSON("data/benchmark/results.json"),
  ]);
  const r = recall.result, dropped = counted(second.droppedResult);
  put($("checks-links"), h`<h3>The links, judged by three models</h3>
    <p class="lede">Opus 5.5, Sonnet 5.5 and Fable 5.2 each judged random samples of the links against the passage they come from, without seeing one another's verdicts; the majority decides. After the first check the prompt was made stricter and the map made again.</p>
    <table class="sm-table"><thead><tr><th scope="col">Sample</th><th scope="col">Judged right</th><th scope="col">95% interval</th></tr></thead><tbody>
      ${row("First prompt", counted(first.result), true)}
      ${row("Stricter prompt", counted(second.result))}
      ${row("Links the stricter prompt dropped", counted(second.droppedResult), true)}
    </tbody></table>
    <p class="sm-note-line">The third row is not a failure rate. Of the ${dropped.of} sampled links that the stricter prompt dropped, the models judged ${dropped.of - dropped.count} wrong and ${dropped.count} right: most of what it dropped was wrong.</p>
    <p class="sm-note-line">For ${recall.concepts.length} concepts drawn at random, the same models listed what each needs first, without seeing the map. Of the ${r.reference} needs at least two agreed on, the map links ${r.linked} directly and reaches ${r.reached} along its links in use.</p>
    <p class="sm-note-line">These are models' checks, not a person's, and a Claude model also proposed the links, so the figures may flatter the map. Every vote and reason is in <code>data/review/</code>.</p>`);

  const t = bench.trace, b = bench.baselines, none = bench.declines.noGap.trace, cut = bench.controls.linkCut.onlyRoute;
  const added = Object.entries(CASES).filter(([name]) => bench.cases?.[name]);
  put($("checks-bench"), h`<h3>The trace, run on ${bench.headline.of} invented students</h3>
    <p class="lede">Sam's script gave each a gap two or three links before its last wrong answer, and did not tell the trace. Found means the trace's first suspect is that gap.</p>
    <table class="sm-table"><thead><tr><th scope="col">Method</th><th scope="col">Found the gap</th><th scope="col">95% interval</th></tr></thead><tbody>
      ${row("The trace", t.found)}
      ${row("Most wrong answers, by concept tested", b.mostMistakes, true)}
      ${row("Text search, then most wrong answers", b.searchWithRecord, true)}
      ${row("Most wrong answers, by misunderstanding shown", b.mostMistakesByMisunderstanding, true)}
    </tbody></table>
    <p class="sm-verdict-line">${againstTheCount(t.found.count, b.mostMistakesByMisunderstanding.count)}</p>
    ${added.length ? h`<table class="sm-table sm-table--cases">
      <caption>${Word(added.length)} more cases, designed after the first result to test the links. Found, of ${bench.headline.of}:</caption>
      <thead><tr><th scope="col">Case</th><th scope="col">Trace</th><th scope="col">Best other method</th></tr></thead>
      <tbody>${added.map(([name, label]) => caseRow(bench.cases[name].methods, label))}</tbody></table>` : ""}
    <p class="sm-note-line">With no gap planted, the right result is to suspect nothing: the trace did so for ${none.declined.count} of ${none.declined.of} and wrongly suspected a concept for ${none.accused.count}. Where only one route led to the gap, cutting a link on it changed the result for ${cut.diagnosisChanged.count === cut.cuts ? `all ${cut.cuts}` : `${cut.diagnosisChanged.count} of ${cut.cuts}`} students.</p>
    ${[bench.secondModel].filter(Boolean).map((s) => {
      // The second student model, in the README's words for it. Which way the comparison goes is read from
      // the two figures, on the benchmark's seed and on the held-back one.
      const pair = (run) => [run.methods.trace.found.count, run.methods.mostMistakesByMisunderstanding.found.count];
      const [walk, count] = pair(s.main), [held, heldCount] = pair(s.heldBack);
      const found = walk < count ? "fewer gaps than" : walk > count ? "more gaps than" : "as many gaps as";
      return h`<p class="sm-note-line" id="checks-second">On ${s.main.students} students from a second model, written by a different AI coding tool from a brief that held only the course data and the task, the trace found ${found} the count of misunderstandings (${walk} against ${count}; ${held} against ${heldCount} on a held-back seed). <a class="sm-link" href="https://github.com/OwenC05/studymapper/blob/main/docs/benchmark.md#a-second-student-model-written-separately">The second model</a></p>`;
    })}
    <p class="sm-note-line">The students are made from the map the trace reads, so these figures are for answers built around planted gaps, not for real students. <a class="sm-link" href="https://github.com/OwenC05/studymapper#how-well-it-finds-a-gap">The full benchmark</a></p>`);
}
