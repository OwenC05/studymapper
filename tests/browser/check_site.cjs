// Does the page work in a browser, with Relate compiled to WebAssembly, and do its queries give the
// Python client's exact answers?
//
// Usage: node tests/browser/check_site.cjs <node_modules dir> <site dir or URL> <page answers json> [browser ...]
//   browsers: webkit, firefox, chromium, chrome, msedge (default: webkit)
//
// <site dir> is what `python -m studymapper build-site` made; it is served on 127.0.0.1. A URL, such as
// https://owenc05.github.io/studymapper/, checks the published page instead. <page answers json> is what
// page_answers.py printed. Once Relate has rebuilt the store in the tab, the page must have counted its copy
// and found Python's totals; every page query is run by name with the Python run's parameters and its rows
// compared; the trace must name the gap the script planted;
// the map, how it was made and the console must draw; and an answer given in the study section must be
// written into the tab's store and read back by the page's own query. Exits 1 on any difference, page
// error or timeout.
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");

const [modulesDir, site, answersFile, ...wanted] = process.argv.slice(2);
const browsers = wanted.length ? wanted : ["webkit"];
const pw = require(path.resolve(modulesDir, "playwright"));
const live = /^https?:\/\//.test(site);
const root = path.resolve(live ? "." : site);
const expected = JSON.parse(fs.readFileSync(answersFile, "utf8"));

const TYPES = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".wasm": "application/wasm", ".woff2": "font/woff2", ".cypher": "text/plain; charset=utf-8", ".txt": "text/plain",
};
const server = http.createServer((req, res) => {
  const url = new URL(req.url, "http://localhost");
  let file = path.resolve(root, "." + decodeURIComponent(url.pathname));
  if (url.pathname.endsWith("/")) file = path.join(file, "index.html");
  if (file !== root && !file.startsWith(root + path.sep)) { res.writeHead(403); res.end(); return; }
  fs.readFile(file, (err, data) => {
    if (err) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream" });
    res.end(data);
  });
});

// Maps compare whatever order their keys come in.
const canon = (x) => JSON.stringify(x, (key, value) => (value && typeof value === "object" && !Array.isArray(value)
  ? Object.fromEntries(Object.keys(value).sort().map((k) => [k, value[k]])) : value));
const TARGETS = {
  webkit: ["WebKit (Safari's engine)", () => pw.webkit, {}],
  firefox: ["Firefox", () => pw.firefox, {}],
  chromium: ["Chromium", () => pw.chromium, {}],
  chrome: ["Chrome (installed)", () => pw.chromium, { channel: "chrome" }],
  msedge: ["Edge (installed)", () => pw.chromium, { channel: "msedge" }],
};
const VIEWS = [["map", "#m-detail h3"], ["made", "#made-body .steps"], ["query", "#c-result table"]];

(async () => {
  let failed = false;
  const fail = (text) => { failed = true; console.log(`    FAILED: ${text}`); };
  if (!live) await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = live ? site.replace(/\/?$/, "/") : `http://127.0.0.1:${server.address().port}/`;
  for (const key of browsers) {
    const [label, type, opts] = TARGETS[key] || [];
    if (!label) { console.log(`unknown browser: ${key}`); failed = true; continue; }
    let browser;
    try {
      browser = await type().launch({ headless: true, ...opts });
      const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
      const notes = [];
      page.on("pageerror", (e) => notes.push(String(e).slice(0, 300)));
      page.on("response", (r) => { if (r.status() >= 400) notes.push(`${r.status()} ${r.url()}`); });
      const t0 = Date.now();
      await page.goto(base);
      await page.waitForFunction(() => window.__studymapper && (window.__studymapper.ready || window.__studymapper.error),
        null, { timeout: 120000 });
      const state = await page.evaluate(() => ({ error: window.__studymapper.error, engine: window.__studymapper.engine,
        checked: window.__studymapper.checked }));
      console.log(`${label} ${browser.version()}: ${state.error ? "Relate did not start" : `ready in ${Date.now() - t0} ms, engine ${state.engine}`}`);
      if (state.error) { fail(state.error); continue; }

      // The page counts its copy of the store as it loads it: its totals must be Python's, and it must say so.
      const total = (name) => expected.results[name].reduce((sum, row) => sum + row.count, 0);
      const said = `checked: ${total("labels").toLocaleString("en-GB")} nodes and ${total("types").toLocaleString("en-GB")} relationships, as built`;
      const line = await page.textContent("#engine");
      const c = state.checked;
      if (c && c.nodes === total("labels") && c.relationships === total("types") && line.includes(said)) {
        console.log(`    ${said}, in ${Math.round(c.ms)} ms`);
        if (c.first.length) console.log(`    NOTE: a first copy differed and was rebuilt: ${c.first.join("; ")}`);
      } else {
        fail(`the tab's copy was not checked: ${JSON.stringify(c)}; the page says: ${line}`);
      }

      const names = Object.keys(expected.results);
      let same = 0;
      for (const name of names) {
        const rows = await page.evaluate(([n, p]) => window.__studymapper.run(n, p), [name, expected.params]);
        if (canon(rows) === canon(expected.results[name])) same += 1;
        else fail(`${name} differs\n      browser: ${canon(rows).slice(0, 300)}\n      python:  ${canon(expected.results[name]).slice(0, 300)}`);
      }
      console.log(`    ${same} of ${names.length} page queries give the same rows as Python`);

      await page.waitForSelector("#t-verdict .verdict-name", { timeout: 30000 });
      const verdict = (await page.textContent("#t-verdict .verdict-name")).trim();
      if (verdict === expected.verdict) console.log(`    the trace names ${verdict}, the gap the script planted`);
      else fail(`the trace names ${verdict}, not ${expected.verdict}`);

      for (const [view, selector] of VIEWS) {
        await page.evaluate((v) => { location.hash = v; }, view);
        try {
          await page.waitForSelector(selector, { timeout: 30000 });
          console.log(`    #${view} drew`);
        } catch (e) {
          fail(`#${view} did not draw ${selector}`);
        }
      }

      // The panels beside the trace, before the study section writes anything: the map's search and Sam's colours,
      // the console's cells and errors, and the figures of the checks cards and of how the map was made, each
      // against the query or the file it comes from.
      try {
        const ask = (name, params) => page.evaluate(([n, p]) => window.__studymapper.run(n, p), [name, params]);
        const wrong = [];
        const check = (ok, text) => { if (!ok) wrong.push(text); };
        const text = async (selector) => (await page.innerText(selector)).replace(/\s+/g, " ").trim();
        const texts = (selector) => page.$$eval(selector, (els) => els.map((e) => e.textContent.trim()));
        const saying = (start) => page.waitForFunction((s) => document.querySelector("#m-miss").textContent.startsWith(s), start, { timeout: 30000 });

        await page.evaluate(() => { location.hash = "map"; });
        await page.fill("#m-search", "no such concept");
        await page.press("#m-search", "Enter");
        await saying("No concept matches “no such concept”");
        await page.fill("#m-search", "heap");
        await page.press("#m-search", "Enter");
        await saying("1 of ");
        const [firstMatch] = await texts("#m-detail h3");
        await page.press("#m-search", "Enter");
        await saying("2 of ");
        await page.waitForFunction((was) => document.querySelector("#m-detail h3").textContent !== was, firstMatch, { timeout: 30000 });
        await page.click('[data-overlay="sam"]');
        await page.waitForSelector("#m-overlay-note .sm-legend__ready", { timeout: 30000 });
        const mastery = await ask("mastery", { student: expected.params.student, asOf: 8640000000000000 });
        const bands = mastery.map((m) => (m.answered === 0 ? "none" : m.score >= 0.6 ? "shown" : m.score >= 0.35 ? "shaky" : "weak"));
        const legend = await text("#m-overlay-note");
        for (const [mark, band, name] of [["✗ ", "weak", "Weak"], ["~ ", "shaky", "Shaky"], ["✓ ", "shown", "Shown"]]) {
          const said = `${mark}${name} (${bands.filter((b) => b === band).length})`;
          check(legend.includes(said), `#map: the key does not say ${said}: ${legend}`);
        }
        await page.waitForSelector("#m-standing b", { timeout: 30000 });
        await page.click('[data-overlay="modules"]');
        await page.focus("#m-detail .sm-links .sm-go");
        await page.keyboard.press("Enter");
        await page.waitForFunction(() => document.activeElement?.matches("#m-detail h3"), null, { timeout: 30000 });
        await page.focus("#m-whole");
        await page.keyboard.press("Enter");
        await page.waitForFunction(() => document.activeElement?.id === "m-search", null, { timeout: 30000 });

        await page.evaluate(() => { location.hash = "query"; });
        await page.fill("#c-cypher", "MATCH (c:Concept {id: $concept}) RETURN c AS node, c.name AS name");
        await page.fill("#c-params", JSON.stringify({ concept: expected.params.concept }));
        await page.click("#c-run");
        await page.waitForSelector('#c-result th:text-is("node")', { timeout: 30000 });
        const heads = await texts("#c-result th");
        const name = (await texts("#c-result tbody td"))[0];
        const summary = (await texts("#c-result td details summary"))[0];
        check(heads.join() === "name,node" && summary === `(:Concept "${name}")`, `#query: a node is drawn as ${heads.join()} | ${summary}`);
        await page.fill("#c-cypher", "MATCH (c RETURN c");
        await page.click("#c-run");
        await page.waitForSelector("#c-result .error", { timeout: 30000 });
        check((await page.textContent("#c-result .error")).startsWith("Relate refused it"), "#query: a broken query is not said to be refused");

        await page.evaluate(() => { location.hash = "checks"; });
        await page.waitForSelector("#checks-bench table", { timeout: 30000 });
        const bench = await page.evaluate(async () => (await fetch("data/benchmark/results.json")).json());
        const card = await text("#checks-bench");
        const found = bench.trace.found;
        check(card.includes(`${found.count} of ${found.of}, `), "#checks: the trace's figure is not the file's");
        // a lead over the count of misunderstandings is never shown without its caveat, and nothing else carries one
        const lead = found.count - bench.baselines.mostMistakesByMisunderstanding.count;
        const caveat = await page.isVisible("#checks-bench .sm-caveat");
        check(caveat === lead > 0 && (!caveat || card.includes(`${lead} more ${lead === 1 ? "gap" : "gaps"} than that count. Read that lead with care`)),
          `#checks: the trace's lead over the count is ${lead}, and the caveat is ${caveat ? "shown" : "not shown"}`);
        const cases = await texts("#checks-bench .sm-table--cases td.num");
        const filed = ["twoGaps", "noLabels", "randomOptions"].map((k) => String(bench.cases[k].methods.trace.found.count));
        check(cases.join() === filed.join(), `#checks: the added cases show ${cases.join()}, the file has ${filed.join()}`);

        await page.evaluate(() => { location.hash = "made"; });
        await page.waitForSelector("#made-store td.num", { timeout: 30000 });
        const held = (await ask("labels", {})).map((r) => r.count.toLocaleString("en-GB"));
        check((await texts("#made-store td.num")).join(" ") === held.join(" "), "#made: the store's counts are not labels.cypher's");

        if (wrong.length) wrong.forEach(fail);
        else console.log("    the map's search and colours, the console's cells and errors, and the checks and made figures agree with their sources");
      } catch (e) {
        fail(`the map, console, checks or made panels did not run through: ${String((e && e.message) || e).split("\n")[0]}`);
      }

      // The study section. A wrong first answer is not given the right one; each answer is written into the tab's
      // copy of the store as an Attempt of Sam's, and the explanation as a node on the session and the concept;
      // the first question's worked answer follows the second answer; and what the page says before and after a
      // round is what the same queries say.
      await page.evaluate(() => { location.hash = "study"; });
      try {
        const student = expected.params.student;
        const ask = (name, params) => page.evaluate(([n, p]) => window.__studymapper.run(n, p), [name, params]);
        const check = (ok, text) => { if (!ok) fail(`#study: ${text}`); return ok; };
        const text = async (selector) => (await page.innerText(selector)).replace(/\s+/g, " ").trim();
        // the question on screen, as question.cypher reads it (an option's id is its question's and a letter)
        const onScreen = async () => {
          await page.waitForSelector("#s-stage .sm-option", { timeout: 30000 });
          const id = await page.getAttribute("#s-stage .sm-option", "data-option");
          return (await ask("question", { question: id.replace(/-[a-z]+$/, "") }))[0];
        };
        const answer = async (right) => {
          const q = await onScreen();
          await page.click(`#s-stage button[data-option="${q.options.find((o) => o.correct === right).id}"]`);
          await page.waitForSelector("#s-feedback [data-next]", { timeout: 30000 });
          return q;
        };
        const next = () => page.click("#s-stage [data-next]");
        // after the second answer: step 5's figures against the trace run here with the same parameters
        const traced = async (concept) => {
          await next();
          await page.waitForSelector("#s-stage .sm-compare", { timeout: 30000 });
          const asOf = (await ask("answers", { student }))[0].atMs;
          const rows = await ask("trace", { ...expected.params, asOf });
          const now = rows.find((r) => r.id === concept);
          const shown = await page.$$eval("#s-stage .sm-compare dd", (els) => els.map((e) => e.firstChild.textContent.trim()));
          const verdict = { suspect: "Suspected", unclear: "Unclear", untested: "No answers yet", cleared: "Ruled out" }[now.verdict];
          check(shown[0] === verdict && shown[1] === `${now.passes} for, ${now.fails + now.hits} against`,
            `step 5 shows ${shown[0]}, ${shown[1]}; the trace says ${verdict}, ${now.passes} for, ${now.fails + now.hits} against`);
          return { now, suspect: rows.find((r) => r.verdict === "suspect") };
        };

        const start = (await ask("trace", expected.params)).find((r) => r.verdict === "suspect");
        await onScreen();
        check((await text("#s-body .sm-label")).includes(start.name), "step 1 does not name the trace's first suspect");
        const before = await ask("answers", { student });
        const first = await answer(false);
        const after = await ask("answers", { student });
        const newest = after[0] || {};
        if (check(after.length === before.length + 1 && /^sam-visit-/.test(newest.attempt) && Number.isInteger(newest.atMs),
          `${before.length} answers before, ${after.length} after; the newest is ${JSON.stringify(newest).slice(0, 200)}`)) {
          console.log(`    #study wrote an answer, and answers.cypher reads it back (${after.length} answers now)`);
        }
        const wrong = await text("#s-feedback");
        check(!(await page.$("#s-stage .sm-option.is-right")) && !wrong.includes(first.reason.replace(/\s+/g, " ")),
          "a wrong first answer was given the right one before the second");

        await next();                                    // the passage
        await next();                                    // explain it back
        await page.fill("#s-explain", "No value is smaller than its parent's.");
        await page.click("#s-stage [data-compare]");
        await page.check("#s-stage input[data-point]");
        await page.click("#s-stage [data-save]");
        const second = await answer(true);
        const held = await text("#s-feedback .sm-feedback--held");
        check(held.includes(first.reason.replace(/\s+/g, " ")) && second.id !== first.id,
          "the first question's reason does not follow the second answer");
        await page.click('#s-steps button[data-step="0"]');
        check(Boolean(await page.$("#s-stage .sm-option.is-right")), "step 1 still hides its right answer after the second");
        await page.click('#s-steps button[data-step="3"]');

        // the explanation, read back from the tab's store through the page's console
        await page.fill("#c-cypher", "MATCH (:Student {id: 'sam'})-[:HAD]->(:Session)-[:WROTE]->(e:Explanation)-[:EXPLAINS]->(c:Concept)\n" +
          "RETURN c.id AS explained, e.text AS words, COUNT { (e)-[:COVERS]->(:Point) } AS covered");
        await page.fill("#c-params", "{}");
        await page.click("#c-run");
        await page.waitForSelector('#c-result th:text-is("explained")', { timeout: 30000 });
        const cells = await page.$$eval("#c-result tbody td", (els) => els.map((e) => e.textContent));
        if (check(cells.join("|") === `${start.id}|No value is smaller than its parent's.|1`, `the explanation read back as ${cells.join("|")}`)) {
          console.log("    #study wrote the explanation, on its session and concept, with the point ticked");
        }

        let round = await traced(start.id);
        // a second round, on what the trace puts first now (here the same concept), whose counts step 1 must quote
        const target = round.suspect || round.now;
        await page.click("#s-stage [data-again]");
        await answer(true);
        const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
        const counted = (n) => `${WORDS[n] ?? n} ${n === 1 ? "answer" : "answers"}`;
        const lead = await text("#s-body .sm-label");
        check(lead.includes(`${counted(target.fails + target.hits)} of Sam's against it, ${counted(target.passes)} for it`),
          `round two's first step quotes old counts: ${lead}`);
        await next();
        await next();
        await page.click("#s-stage [data-compare]");
        await page.click("#s-stage [data-save]");         // nothing typed or ticked: nothing to write
        await answer(true);
        round = await traced(target.id);
        const again = await page.$("#s-stage [data-again]");
        if (round.now.verdict === "cleared" && round.suspect) {
          check((await again.innerText()).includes(round.suspect.name), "the next suspect is not offered once the first is ruled out");
          await again.click();
          await page.waitForFunction((name) => document.querySelector("#s-body .sm-label b")?.textContent === name,
            round.suspect.name, { timeout: 30000 });
          console.log(`    #study: ${start.name} is ruled out, and the loop goes on to ${round.suspect.name}`);
        } else {
          console.log(`    #study: after three right answers the trace says ${start.name} is ${round.now.verdict}, and so does the page`);
        }
      } catch (e) {
        fail(`#study did not run through: ${String((e && e.message) || e).split("\n")[0]}`);
      }
      if (notes.length) fail(notes.join("\n      "));
    } catch (e) {
      failed = true;
      console.log(`${label}: FAILED TO RUN: ${String((e && e.message) || e).split("\n")[0]}`);
    } finally {
      if (browser) await browser.close();
    }
  }
  if (!live) server.close();
  process.exitCode = failed ? 1 : 0;
})();
