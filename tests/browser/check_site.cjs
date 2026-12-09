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

      // The study section writes the answer as an Attempt of Sam's, in the tab's copy of the store.
      await page.evaluate(() => { location.hash = "study"; });
      try {
        const student = expected.params.student;
        await page.waitForSelector("#s-stage .sm-option", { timeout: 30000 });
        const before = await page.evaluate((s) => window.__studymapper.run("answers", { student: s }), student);
        await page.click("#s-stage .sm-option");
        await page.waitForSelector("#s-log .sm-log__list li", { timeout: 30000 });
        const after = await page.evaluate((s) => window.__studymapper.run("answers", { student: s }), student);
        const newest = after[0] || {};
        if (after.length === before.length + 1 && /^sam-visit-/.test(newest.attempt) && Number.isInteger(newest.atMs)) {
          console.log(`    #study wrote an answer, and answers.cypher reads it back (${after.length} answers now)`);
        } else {
          fail(`#study: ${before.length} answers before, ${after.length} after; the newest is ${JSON.stringify(newest).slice(0, 200)}`);
        }
      } catch (e) {
        fail(`#study did not write an answer: ${String((e && e.message) || e).split("\n")[0]}`);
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
