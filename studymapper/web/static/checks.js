// How the links and the trace were checked: the model reviews in data/review/ and the benchmark in
// data/benchmark/results.json, both written by the repository's own commands. Nothing here needs Relate.
import { h, put, $, fetchJSON, pct } from "./util.js";

// A count, its 95% Wilson interval as a band, and the share itself as a tick.
function bar(x, ink = false) {
  const [low, high] = x.wilson95;
  return h`<span class="sm-bar${ink ? " sm-bar--ink" : ""}" aria-hidden="true"><i style="left:${100 * low}%;right:${100 - 100 * high}%"></i><b style="left:calc(${100 * x.count / x.of}% - 1.5px)"></b></span>`;
}
const share = (x) => h`${x.count} of ${x.of}, ${pct(x.count / x.of)}`;
const band = (x) => `${pct(x.wilson95[0])} to ${pct(x.wilson95[1])}`;
const counted = (r) => ({ count: r.right, of: r.right + r.wrong, wilson95: r.wilson95 });

function row(what, x, ink = false) {
  return h`<tr><td>${what}</td><td class="num">${share(x)}</td><td class="sm-bar-cell">${bar(x, ink)}<span class="sm-band">${band(x)}</span></td></tr>`;
}

export async function start() {
  const [first, second, recall, bench] = await Promise.all([
    fetchJSON("data/review/links-1.json"), fetchJSON("data/review/links-2.json"),
    fetchJSON("data/review/recall-1.json"), fetchJSON("data/benchmark/results.json"),
  ]);
  const r = recall.result;
  put($("checks-links"), h`<h3>The links, judged by three models</h3>
    <p class="lede">Opus 5.5, Sonnet 5.5 and Fable 5.2 each judged random samples of the links against the passage they come from, without seeing one another's verdicts; the majority decides. After the first check the prompt was made stricter and the map made again.</p>
    <table class="sm-table"><thead><tr><th scope="col">Sample</th><th scope="col">Judged right</th><th scope="col">95% interval</th></tr></thead><tbody>
      ${row("First prompt", counted(first.result), true)}
      ${row("Stricter prompt", counted(second.result))}
      ${row("Links the stricter prompt dropped", counted(second.droppedResult), true)}
    </tbody></table>
    <p class="sm-note-line">For ${recall.concepts.length} concepts drawn at random, the same models listed what each needs first, without seeing the map. Of the ${r.reference} needs at least two agreed on, the map links ${r.linked} directly and reaches ${r.reached} along its links in use.</p>
    <p class="sm-note-line">These are models' checks, not a person's, and a Claude model also proposed the links, so the figures may flatter the map. Every vote and reason is in <code>data/review/</code>.</p>`);

  const t = bench.trace, b = bench.baselines, none = bench.declines.noGap.trace, cut = bench.controls.linkCut;
  put($("checks-bench"), h`<h3>The trace, run on ${bench.headline.of} invented students</h3>
    <p class="lede">Each was made by Sam's script with a gap of its own, two or three links before its last wrong answer, and the trace was not told which. It counts as found when the trace's first suspect is the gap.</p>
    <table class="sm-table"><thead><tr><th scope="col">Finds the gap</th><th scope="col">Students</th><th scope="col">95% interval</th></tr></thead><tbody>
      ${row("The trace", t.found)}
      ${row("The concept with the most wrong answers", b.mostMistakes, true)}
      ${row("The same, by the misunderstanding each wrong answer shows", b.mostMistakesByMisunderstanding, true)}
      ${row("A text search on the question, then the record", b.searchWithRecord, true)}
    </tbody></table>
    <p class="sm-note-line">With no gap planted the right answer is to name none: the trace declined for ${none.declined.count} of ${none.declined.of} and accused a concept for ${none.accused.count}. Cutting the one link to the gap changed the diagnosis for all ${cut.onlyRoute.diagnosisChanged.count} of ${cut.onlyRoute.cuts} students where no other route reached it.</p>
    <p class="sm-note-line">The students are made from the map the trace reads, so this is what it does when the answers carry that signature, not an estimate for real students. <a class="sm-link" href="https://github.com/OwenC05/studymapper#how-well-the-trace-finds-a-gap">The full benchmark</a></p>`);
}
