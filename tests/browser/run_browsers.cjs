// Does Relate's browser build give the Python client's exact answers?
//
// Usage: node tests/browser/run_browsers.cjs <node_modules dir> <python answers json> [browser ...]
//   browsers: webkit, firefox, chromium, chrome, msedge (default: webkit)
//
// <node_modules dir> holds `playwright` and `@relate/relate-wasm`. The page folder is put
// together in work/browser-page/ from the package, page.html and case.json, served on
// 127.0.0.1, and opened twice in each browser: once with the .wasm file sent as
// application/wasm, and once with a generic content type, as some static hosts send it.
// Exits 1 unless every run gives the same rows as Python for every query.
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");

const [modulesDir, answersFile, ...wanted] = process.argv.slice(2);
const browsers = wanted.length ? wanted : ["webkit"];
const here = __dirname;
const pw = require(path.resolve(modulesDir, "playwright"));
const expected = JSON.parse(fs.readFileSync(answersFile, "utf8")).results;

const root = path.resolve(here, "..", "..", "work", "browser-page");
fs.rmSync(root, { recursive: true, force: true });
fs.cpSync(path.resolve(modulesDir, "@relate", "relate-wasm"), root, { recursive: true });
fs.copyFileSync(path.join(here, "page.html"), path.join(root, "index.html"));
fs.copyFileSync(path.join(here, "case.json"), path.join(root, "case.json"));

const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".json": "application/json", ".wasm": "application/wasm" };
const server = http.createServer((req, res) => {
  const url = new URL(req.url, "http://localhost");
  const file = path.resolve(root, "." + decodeURIComponent(url.pathname));
  if (!file.startsWith(root + path.sep)) { res.writeHead(403); res.end(); return; }
  fs.readFile(file, (err, data) => {
    if (err) { res.writeHead(404); res.end(); return; }
    let type = TYPES[path.extname(file)] || "application/octet-stream";
    if (url.searchParams.get("wrongMime") === "1" && path.extname(file) === ".wasm") type = "application/octet-stream";
    res.writeHead(200, { "Content-Type": type });
    res.end(data);
  });
});
const canon = (x) => JSON.stringify(x);
const TARGETS = {
  webkit: ["WebKit (Safari's engine)", () => pw.webkit, {}],
  firefox: ["Firefox", () => pw.firefox, {}],
  chromium: ["Chromium", () => pw.chromium, {}],
  chrome: ["Chrome (installed)", () => pw.chromium, { channel: "chrome" }],
  msedge: ["Edge (installed)", () => pw.chromium, { channel: "msedge" }],
};

(async () => {
  let failed = false;
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${server.address().port}/index.html`;
  for (const key of browsers) {
    const [label, type, opts] = TARGETS[key] || [];
    if (!label) { console.log(`unknown browser: ${key}`); failed = true; continue; }
    let browser;
    try {
      browser = await type().launch({ headless: true, ...opts });
      const version = browser.version();
      for (const variant of ["", "?wrongMime=1"]) {
        const page = await browser.newPage();
        const notes = [];
        page.on("pageerror", (e) => notes.push("pageerror: " + String(e).slice(0, 200)));
        const t0 = Date.now();
        await page.goto(base + variant);
        await page.waitForFunction(() => window.__result !== undefined, null, { timeout: 120000 });
        const r = await page.evaluate(() => window.__result);
        const ms = Date.now() - t0;
        await page.close();
        const tag = variant ? " [.wasm sent as application/octet-stream]" : "";
        if (r.error) { console.log(`${label} ${version}${tag}: ERROR ${r.error}`); failed = true; continue; }
        const names = Object.keys(expected);
        const same = names.filter((n) => canon(r.results[n]) === canon(expected[n]));
        if (same.length !== names.length) failed = true;
        console.log(`${label} ${version}${tag}: ${r.engine}; ${same.length} of ${names.length} query results identical to Python; ${ms} ms` + (notes.length ? `\n    ${notes.join(" | ")}` : ""));
        for (const n of names) if (!same.includes(n)) console.log(`    DIFFERENT: ${n}\n      browser: ${canon(r.results[n]).slice(0, 300)}\n      python:  ${canon(expected[n]).slice(0, 300)}`);
      }
    } catch (e) {
      failed = true;
      console.log(`${label}: FAILED TO RUN: ${String((e && e.message) || e).split("\n")[0]}`);
    } finally {
      if (browser) await browser.close();
    }
  }
  server.close();
  process.exitCode = failed ? 1 : 0;
})();
