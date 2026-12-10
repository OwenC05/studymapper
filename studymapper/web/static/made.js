// How the store was filled: the figures counted from the store as the page loads, one passage with every
// quote the map takes from it marked, and what the store holds.
import { run, h, put, $, raw, esc, msText, BOOK, openInConsole } from "./util.js";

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
    html += esc(text.slice(pos, r.start)) + `<mark role="button" tabindex="0" aria-controls="made-label" title="${esc(r.labels.join("\n"))}">${esc(text.slice(r.start, r.end))}</mark>`;
    pos = r.end;
  }
  return raw(html + esc(text.slice(pos)));
}

export async function start() {
  const [counts, labels, types, rules, passage] = await Promise.all([
    run("counts"), run("labels"), run("types"), run("constraints"), run("passage", { passage: "ods-10.1" }),
  ]);
  const c = counts.rows[0];
  const n = Object.fromEntries(labels.rows.map((r) => [r.label, r.count]));
  const figure = (x) => x.toLocaleString("en-GB");
  for (const el of document.querySelectorAll("#made [data-count]")) if (c[el.dataset.count] !== undefined) el.textContent = figure(c[el.dataset.count]);
  for (const el of document.querySelectorAll("#made [data-label]")) if (n[el.dataset.label] !== undefined) el.textContent = figure(n[el.dataset.label]);

  const p = passage.rows[0];
  const quotes = [
    ...p.introduces.map((q) => ({ quote: q.quote, label: `introduces ${q.concept}` })),
    ...p.links.map((q) => ({ quote: q.quote, label: `${q.from} needs ${q.to}${q.status === "active" ? "" : " (rejected)"}` })),
  ];
  put($("made-passage"), h`<h3>${p.heading}</h3>
    <div class="text" tabindex="0" aria-label="The passage's text, with the quotes the map keeps marked">${marked(p.text, quotes)}</div>
    <output id="made-label" style="flex: none; max-height: 6em; overflow: auto; white-space: pre-line"></output>
    <p class="uses">From <i>${BOOK[p.book] || p.book}</i> (<a href="${p.locator}" rel="noopener">the original page</a>). The map keeps ${p.introduces.length} concepts and ${p.links.length} prerequisite links from it. Select a shaded quote to see which concept or link it backs. Read by <code>passage.cypher</code> in ${msText(passage.ms)} ms.</p>`);
  const label = $("made-label");
  for (const quote of $("made-passage").querySelectorAll("mark")) {
    quote.addEventListener("click", () => {
      label.classList.add("sm-feedback");
      label.textContent = quote.title;
      label.scrollTop = 0;
    });
    quote.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      quote.click();
    });
  }

  put($("made-store"), h`<h3>What the store holds</h3>
    <table class="sm-store"><caption class="sr-only">Nodes in the store, by label</caption><tbody>
      ${labels.rows.map((x) => h`<tr><td>${x.label}</td><td class="num">${figure(x.count)}</td></tr>`)}</tbody></table>
    <p class="sm-note-line">Joined by ${types.rows.length} kinds of relationship. Relate keeps ${rules.rows.length} rules on them: every node has a key no other of its kind shares, every prerequisite link carries its quote and passage, and an answer's time is a whole number. <button type="button" class="sm-go" id="made-rules">See the rules in the console</button></p>`);
  $("made-rules").addEventListener("click", () => openInConsole("constraints", {}));
}
