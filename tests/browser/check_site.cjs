// Does the page work in a browser, with Relate compiled to WebAssembly, and do its queries give the
// Python client's exact answers?
//
// Usage: node tests/browser/check_site.cjs <node_modules dir> <site dir or URL> <page answers json> [browser ...]
//   browsers: webkit, firefox, chromium, chrome, msedge (default: webkit)
//
// <site dir> is what `python -m studymapper build-site` made; it is served on 127.0.0.1. A URL, such as
// https://owenc05.github.io/studymapper/, checks the published page instead. <page answers json> is what
// page_answers.py printed. Once Relate has rebuilt the store in the tab, the page must have counted its copy
// and found Python's totals, and its trace frame must have shown the rebuild's progress; every page query is
// run by name with the Python run's parameters and its rows compared; the trace must name the gap the script
// planted; the map, how it was made and the console must draw; the page must go on drawing while the console
// runs a slow query; a site folder's page must catch a fault put into Relate; and an answer given in the study
// section must be written into the tab's store and read back by the page's own query. Exits 1 on any
// difference, page error or timeout.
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
// Two faults for the page's self-check, put into what is served:
//   "lose"   at the end of relate.js: the first write of the prerequisite links drops a row without an error;
//   "short"  data/store.json with one link taken out, so every statement writes what it was given and only the
//            counts can tell.
let fault = null;
const LOSE = `
const __execute = RelateDb.prototype.execute;
let __lost = false;
RelateDb.prototype.execute = function (query, params) {
  if (!__lost && params && query.includes("[:REQUIRES")) {
    __lost = true;
    const given = JSON.parse(params);
    params = JSON.stringify({ ...given, rows: given.rows.slice(1) });
  }
  return __execute.call(this, query, params);
};
`;
function served(pathname, data) {
  if (fault === "lose" && pathname === "/relate/relate.js") return Buffer.concat([data, Buffer.from(LOSE)]);
  if (fault === "short" && pathname === "/data/store.json") {
    const store = JSON.parse(data);
    store.steps.find((step) => step.of === "REQUIRES").p.rows.pop();
    return Buffer.from(JSON.stringify(store));
  }
  return data;
}
const server = http.createServer((req, res) => {
  const url = new URL(req.url, "http://localhost");
  let file = path.resolve(root, "." + decodeURIComponent(url.pathname));
  if (url.pathname.endsWith("/")) file = path.join(file, "index.html");
  if (file !== root && !file.startsWith(root + path.sep)) { res.writeHead(403); res.end(); return; }
  fs.readFile(file, (err, data) => {
    if (err) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream" });
    res.end(served(url.pathname, data));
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
      // what the trace frame says while Relate loads
      await page.addInitScript(() => {
        window.__waits = [];
        new MutationObserver(() => {
          const said = document.querySelector("#t-question .sm-wait")?.textContent;
          if (said && said !== window.__waits[window.__waits.length - 1]) window.__waits.push(said);
        }).observe(document, { subtree: true, childList: true });
      });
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
      const waits = await page.evaluate(() => window.__waits);
      const progress = waits.filter((w) => /^Rebuilding the example store in this tab: \d+ of \d+…$/.test(w));
      if (progress.length) console.log(`    the trace frame showed the rebuild's progress (${progress.length} times)`);
      else fail(`the trace frame never showed the rebuild's progress: ${JSON.stringify(waits)}`);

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

      // Relate runs in a worker: while the console works through a query of a few seconds, the page still draws.
      await page.fill("#c-cypher", "MATCH (a:Option), (b:Option) RETURN count(*) AS pairs");
      await page.fill("#c-params", "{}");
      const frames = await page.evaluate(() => new Promise((done) => {
        let n = 0;
        const tick = () => {
          if (document.querySelector("#c-result th")?.textContent === "pairs") done(n);
          else if (document.querySelector("#c-result .error") || n > 7200) done(-1);
          else { n += 1; requestAnimationFrame(tick); }
        };
        document.getElementById("c-result").textContent = "";   // an earlier error must not read as this one's
        document.getElementById("c-run").click();
        requestAnimationFrame(tick);
      }));
      if (frames >= 5) console.log(`    the page drew ${frames} frames while the console ran a slow query`);
      else fail(`the page did not go on drawing while the console ran a slow query (${frames} frames)`);

      // A query nested past a worker's stack locks Relate's store. The page must still answer the next one.
      const typed = async (cypher) => {
        await page.fill("#c-cypher", cypher);
        await page.evaluate(() => {
          document.getElementById("c-result").textContent = "";
          document.getElementById("c-run").click();
        });
        await page.waitForSelector("#c-result th, #c-result .error", { timeout: 60000 });
        return page.textContent("#c-result");
      };
      await typed(`RETURN ${"(".repeat(480)}1${")".repeat(480)} AS x`);
      const after = await typed("MATCH (c:Concept) RETURN count(*) AS still");
      if (/still\s*\d+/.test(after)) console.log("    after a query nested too deeply to run, the console still answers");
      else fail(`after a deeply nested query the console no longer answers: ${after.replace(/\s+/g, " ").slice(0, 160)}`);

      // The self-check, with the faults above (only a page served from here can be given one). Lost once, the
      // first copy is thrown away and the second used. A link short every time, no answer is shown and each panel
      // that needs Relate says why, with a way to try again; the checks need no Relate.
      for (const kind of live ? [] : ["lose", "short"]) {
        fault = kind;
        const faulty = await browser.newPage({ viewport: { width: 1440, height: 900 } });
        faulty.on("pageerror", (e) => notes.push(String(e).slice(0, 300)));
        await faulty.goto(base);
        await faulty.waitForFunction(() => window.__studymapper && (window.__studymapper.ready || window.__studymapper.error),
          null, { timeout: 120000 });
        if (kind === "lose") {
          const copy = await faulty.evaluate(() => window.__studymapper.checked);
          const shown = await faulty.textContent("#engine");
          if (copy?.first.length && shown.includes(`${said}; a first copy differed and was thrown away`)) {
            console.log(`    a link lost once: the copy was thrown away and rebuilt (${copy.first[0]})`);
          } else fail(`a link lost once was not caught: ${JSON.stringify(copy)}; the page says: ${shown}`);
        } else {
          await faulty.waitForSelector("#checks-bench table", { timeout: 30000 });
          const state = await faulty.evaluate(() => ({
            ready: Boolean(window.__studymapper.ready),
            why: window.__studymapper.error || "",
            silent: [".sm-trace", ".sm-study", ".sm-map", ".sm-console", "#made-passage", "#made-store"]
              .filter((frame) => !document.querySelector(`${frame} [data-retry]`)),
            answered: Boolean(document.querySelector("#t-verdict .verdict-name, #m-detail h3, #c-result table")),
            checks: /could not start|did not match/.test(document.getElementById("checks").textContent),
          }));
          const counted = /REQUIRES[^;]*: \d+, not \d+/.test(state.why);
          if (!state.ready && counted && !state.silent.length && !state.answered && !state.checks) {
            console.log(`    a store.json one link short: refused on the counts (${state.why}); no answer shown, and every live panel says why and offers to try again`);
          } else fail(`a store.json one link short: ${JSON.stringify(state)}`);
        }
        await faulty.close();
        fault = null;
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
