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
// section must be written into the tab's store, read back by the page's own query, and still be there after a
// reload until it is forgotten. Exits 1 on any difference, page error or timeout.
//
// The page's main flow is short: the hero, #you, #map, #statement and #closer. The other six sections are rows of
// #closer, closed until asked for. A panel in a row is driven the way a visitor reaches it: by a click on its
// row (openRow below) or by its address, never by a script that unhides it.
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");

const [modulesDir, site, answersFile, ...given] = process.argv.slice(2);
// engine=page, after the browsers, opens the page with ?engine=page: Relate on the page's own thread, no worker.
const ownThread = given.includes("engine=page");
const wanted = given.filter((a) => a !== "engine=page");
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
// The main flow's sections in order (the hero has no id), and the rows of "Look closer" in theirs.
const FLOW = ["hero", "you", "map", "statement", "closer"];
const ROWS = ["trace", "study", "made", "checks", "query", "faq"];
const rowHead = (id) => `.sm-row__head[aria-controls="${id}"]`;
// Open a row as a visitor does, with a click on its heading; one already open is left as it is.
const openRow = async (p, id) => {
  if ((await p.getAttribute(rowHead(id), "aria-expanded")) !== "true") await p.click(rowHead(id));
  await p.waitForSelector(`#${id}`, { state: "visible", timeout: 30000 });
};
// An error's first line and, when a wait ran out, what it was waiting for.
const told = (e) => {
  const lines = String((e && e.message) || e).split("\n");
  const waiting = lines.find((l) => /waiting for /.test(l));
  return lines[0] + (waiting ? ` (${waiting.trim().replace(/^-\s*/, "")})` : "");
};
// Which rows are open, and what the address says.
const rowsOpen = (p) => p.evaluate((ids) => ids.filter((id) => {
  const section = document.getElementById(id), head = document.querySelector(`.sm-row__head[aria-controls="${id}"]`);
  return !section.hidden && section.getClientRects().length > 0 && head.getAttribute("aria-expanded") === "true";
}), ROWS);
// Is the thing a selector names at the top of the screen, under the bar: where an address or a link lands?
const landedOn = (p, selector) => p.waitForFunction((s) => {
  const top = document.querySelector(s).getBoundingClientRect().top;
  return top >= 0 && top < innerHeight / 2;
}, selector, { timeout: 15000 }).then(() => true, () => false);

(async () => {
  let failed = false, fails = 0;
  const fail = (text) => { failed = true; fails += 1; console.log(`    FAILED: ${text}`); };
  if (!live) await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = (live ? site.replace(/\/?$/, "/") : `http://127.0.0.1:${server.address().port}/`)
    + (ownThread ? "?engine=page" : "");
  for (const key of browsers) {
    const [label, type, opts] = TARGETS[key] || [];
    if (!label) { console.log(`unknown browser: ${key}`); failed = true; continue; }
    let browser;
    // What the browser itself did, with times, printed when a run goes wrong: which page crashed or closed, whether
    // the browser went away, console errors, failed requests and Relate's worker coming and going.
    const events = [], died = new Set(), before = fails;
    let broke = false;
    const watch = (p, name) => {
      const since = Date.now();   // just before its goto
      const note = (text) => events.push(`+${Date.now() - since} ms after goto, ${name}: ${text}`);
      p.on("crash", () => { died.add(`${name} crashed`); note("crashed"); });
      p.on("close", () => { died.add(`${name} closed`); note("closed"); });
      p.on("console", (m) => { if (m.type() === "error") note(`console error: ${m.text().slice(0, 300)}`); });
      p.on("pageerror", (e) => note(`page error: ${String(e).slice(0, 300)}`));
      p.on("requestfailed", (r) => note(`request failed: ${r.url()} ${r.failure()?.errorText || ""}`));
      p.on("worker", (w) => { note("worker started"); w.on("close", () => note("worker closed")); });
    };
    try {
      browser = await type().launch({ headless: true, ...opts });
      const launched = Date.now();
      browser.on("disconnected", () => {
        died.add("the browser disconnected");
        events.push(`+${Date.now() - launched} ms after launch, the browser disconnected`);
      });
      const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
      watch(page, "the page");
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
      if (page.workers().length !== (ownThread ? 0 : 1)) fail(`${page.workers().length} workers are running`);
      else if (ownThread) console.log("    Relate runs on the page's own thread: no worker was started");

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

      // The trace runs as the page loads, in its closed row: the hero and #statement read its result.
      await page.waitForSelector("#t-verdict .verdict-name", { state: "attached", timeout: 30000 });
      const verdict = (await page.textContent("#t-verdict .verdict-name")).trim();
      if (verdict === expected.verdict) console.log(`    the trace names ${verdict}, the gap the script planted`);
      else fail(`the trace names ${verdict}, not ${expected.verdict}`);

      // The query screen leads with the walk. Its box holds two cuts of trace.cypher as the site serves it: the
      // walk back, from "UNWIND COLLECT {" to the line that closes it, and the verdict's CASE. Between them one
      // line, in the page's type and outside the code, says which lines are left out. At this size, 1440 by 900,
      // the box shows all of it with nothing to scroll, and the section is one screen.
      {
        const code = fs.readFileSync(path.join(site, "queries", "trace.cypher"), "utf8").replace(/\r/g, "")
          .replace(/^(?:\s*\/\/[^\n]*\n)+/, "").trimEnd().split("\n");   // after its opening comment, as the page counts
        const a = code.indexOf("UNWIND COLLECT {"), b = code.findIndex((l, i) => i > a && /\} AS path$/.test(l));
        const d = code.findIndex((l, i) => i > b && /END AS verdict$/.test(l));
        let c = d;
        while (c > b && !/^\s*CASE WHEN /.test(code[c])) c -= 1;
        await page.waitForSelector("#st-figure:not([hidden])", { state: "attached", timeout: 30000 });
        const core = await page.evaluate(() => {
          const pre = document.getElementById("st-core"), section = document.getElementById("statement");
          return {
            text: pre.textContent, label: pre.getAttribute("aria-label"), lines: document.getElementById("st-lines").textContent,
            codes: [...pre.querySelectorAll("code")].map((block) => [...block.querySelectorAll(".ln")]
              .map((l) => (" ".repeat(Number(l.style.getPropertyValue("--i"))) + l.textContent).trimEnd())),
            gaps: [...pre.querySelectorAll(".sm-core__gap")].map((g) => ({ text: g.textContent, code: Boolean(g.closest("code")),
              type: getComputedStyle(g).fontFamily === getComputedStyle(pre).fontFamily })),
            scroll: pre.scrollHeight, client: pre.clientHeight, section: Math.round(section.getBoundingClientRect().height),
            width: innerWidth, height: innerHeight,
            acts: [...document.querySelectorAll("#st-figure .btn-row > *")].map((e) => e.textContent.trim()),
          };
        });
        const before = fails;
        if (!(a >= 0 && b > a && c > b && d >= c)) fail("this check no longer finds the walk back and the verdict in trace.cypher: read the query, then the check");
        if (!core.text.includes("ALL SHORTEST") || !core.text.includes("AS verdict")) fail("the query screen's box does not hold both ALL SHORTEST and AS verdict");
        if (JSON.stringify(core.codes) !== JSON.stringify([code.slice(a, b + 1), code.slice(c, d + 1)]))
          fail(`the query screen's box does not hold the walk back and the verdict as trace.cypher has them: it holds ${JSON.stringify(core.codes).slice(0, 300)}`);
        if (core.gaps.length !== 1 || core.gaps[0].text !== `Lines ${b + 2} to ${c} are left out here` || core.gaps[0].code || core.gaps[0].type)
          fail(`between the two cuts the box should say once, outside the code and not in its type, "Lines ${b + 2} to ${c} are left out here": it has ${JSON.stringify(core.gaps)}`);
        const told = `Lines ${a + 1} to ${b + 1} and ${c + 1} to ${d + 1} of the query's ${code.length}, after its opening comment: the walk back and the verdict.`;
        if (core.lines !== told) fail(`a screen reader is told “${core.lines}” about the box, and the file gives “${told}”`);
        if (core.label !== "Two parts of trace.cypher: the walk back and the verdict") fail(`the box is labelled “${core.label}”`);
        if (core.acts.join(" | ") !== "Open it in the console | Read all of it") fail(`under the box the ways on are “${core.acts.join(" | ")}”`);
        if (core.width !== 1440 || core.height !== 900) fail(`this check measures the box at 1440 by 900, and the page is ${core.width} by ${core.height}`);
        if (core.scroll > core.client) fail(`at 1440 by 900 the query screen's box scrolls: its lines are ${core.scroll}px tall in a box of ${core.client}px`);
        // One screen is asked of the page as every visitor gets it, with Relate in a worker. With ?engine=page,
        // which only the address can ask for, the engine line also says "on the page's own thread" and runs to
        // one more line: the height is printed, not judged.
        if (ownThread) console.log(`    with Relate on the page's own thread the query screen is ${core.section}px tall at 1440 by 900 (its engine line is longer there); one screen is asked of the worker's page`);
        else if (core.section > core.height) fail(`at 1440 by 900 the query screen is ${core.section}px tall, more than the screen`);
        if (fails === before) console.log(`    the query screen leads with the walk back and the verdict (lines ${a + 1} to ${b + 1} and ${c + 1} to ${d + 1} of ${code.length}), ${core.scroll}px in a box of ${core.client}px with nothing to scroll`);

        // A query that has lost one of the two parts is shown from its start, down to the end of the walk's
        // pattern, as the box did before: it is never left empty. Here the verdict's END and AS are put on two
        // lines, which changes no answer and takes away the text the cut is found by.
        const changed = await browser.newPage({ viewport: { width: 1440, height: 900 } });
        changed.on("pageerror", (e) => notes.push(String(e).slice(0, 300)));
        try {
          await changed.route("**/queries/trace.cypher", async (route) => {
            const got = await route.fetch();
            await route.fulfill({ response: got, body: (await got.text()).replace("END AS verdict", "END\n    AS verdict") });
          });
          await changed.goto(base);
          await changed.waitForSelector("#st-figure:not([hidden])", { state: "attached", timeout: 120000 });
          const old = await changed.evaluate(() => {
            const pre = document.getElementById("st-core");
            return { lines: [...pre.querySelectorAll(".ln")].map((l) => (" ".repeat(Number(l.style.getPropertyValue("--i"))) + l.textContent).trimEnd()),
              gaps: pre.querySelectorAll(".sm-core__gap").length, label: pre.getAttribute("aria-label"), told: document.getElementById("st-lines").textContent };
          });
          const wanted = `The first ${b + 1} of the query's ${code.length + 1} lines, after its opening comment.`;
          if (JSON.stringify(old.lines) !== JSON.stringify(code.slice(0, b + 1)) || old.gaps || old.label !== "The start of trace.cypher" || old.told !== wanted)
            fail(`with a query whose verdict is not found, the box should show its first ${b + 1} lines and say “${wanted}”: it shows ${old.lines.length} lines from “${old.lines[0]}”, with ${old.gaps} lines between, labelled “${old.label}”, and says “${old.told}”`);
          else console.log(`    a query whose verdict is not found is shown from its start: ${old.lines.length} lines, down to the end of the walk`);
        } catch (e) {
          fail(`the page with a changed query did not run through: ${String((e && e.message) || e).split("\n")[0]}`);
        }
        await changed.close();
        await page.bringToFront();   // the page with the changed query is gone
      }

      // The short page. The main flow is the hero, #you, #map, #statement and #closer, in that order and no
      // other; the six detail sections are the rows of #closer, in theirs, each closed as the page loads, with
      // nothing in it for the eye or the keyboard; and of the six only the trace has started.
      const shape = await page.evaluate(() => ({
        flow: [...document.querySelectorAll("main > *")].map((s) => (s.tagName === "SECTION" ? s.id || (s.classList.contains("hero") ? "hero" : "?") : s.tagName)),
        rows: [...document.querySelectorAll("#closer .sm-row")].map((row) => {
          const head = row.querySelector(":scope > .sm-row__head"), section = row.querySelector(":scope > section");
          return { id: section.id, controls: head.getAttribute("aria-controls"), expanded: head.getAttribute("aria-expanded"),
            closed: section.hidden && section.getClientRects().length === 0, button: head.tagName === "BUTTON" && head.offsetHeight >= 44,
            said: head.querySelector(".sm-row__title").textContent.trim() };
        }),
        begun: { study: Boolean(document.querySelector("#s-stage .sm-option")), made: Boolean(document.querySelector("#made-store td.num")),
          checks: Boolean(document.querySelector("#checks-bench table")), query: Boolean(document.querySelector("#c-result table")) },
        hash: location.hash,
      }));
      const rowsRight = shape.rows.length === ROWS.length && shape.rows.every((r, i) => r.id === ROWS[i] && r.controls === r.id
        && r.expanded === "false" && r.closed && r.button && r.said);
      const none = Object.entries(shape.begun).filter(([, drawn]) => drawn).map(([id]) => id);
      if (shape.flow.join() === FLOW.join() && rowsRight && !none.length && !shape.hash) {
        console.log(`    the main flow is ${FLOW.join(", ")}; the six rows of #closer (${shape.rows.map((r) => r.said).join(", ")}) are closed as it loads, and of them only the trace has run`);
      } else fail(`the short page: the main flow is ${shape.flow.join()}; started while closed: ${none.join() || "none"}; the address is "${shape.hash}"; rows ${JSON.stringify(shape.rows)}`);

      // The trace's graph was drawn while its row was closed, in a box of no size. A click on the row opens it:
      // the graph must then have a size, the chain to the verdict must be lit, link by link, and all of the chain
      // must lie inside the graph's box, at a zoom its labels can be read at. The click does not move the page.
      try {
        const was = await page.evaluate((head) => {
          const el = document.getElementById("t-graph"), cy = el._cyreg && el._cyreg.cy;
          document.querySelector(head).scrollIntoView({ block: "center" });
          return { w: cy ? cy.width() : -1, h: cy ? cy.height() : -1, y: scrollY, entries: history.length };
        }, rowHead("trace"));
        await openRow(page, "trace");
        const graph = await page.waitForFunction(() => {
          const el = document.getElementById("t-graph"), cy = el._cyreg && el._cyreg.cy;
          if (!cy) return null;
          const box = el.getBoundingClientRect(), lit = cy.elements(".lit"), focus = cy.nodes(".focus");
          if (focus.empty() || cy.animated()) return null;      // the chain is still being lit, or the view still moving
          const b = lit.union(focus).union(cy.nodes(".start")).renderedBoundingBox();
          return { w: Math.round(box.width), h: Math.round(box.height), cw: cy.width(), ch: cy.height(), zoom: cy.zoom(),
            links: lit.edges().length, focus: focus.id(), inside: b.x1 >= 0 && b.y1 >= 0 && b.x2 <= box.width && b.y2 <= box.height };
        }, null, { timeout: 15000 }).then((h) => h.jsonValue(), () => null);
        const now = await page.evaluate(() => ({ y: scrollY, hash: location.hash, entries: history.length }));
        const top = (await page.evaluate(([n, p]) => window.__studymapper.run(n, p), ["trace", expected.params])).find((r) => r.verdict === "suspect");
        if (!graph) fail("the trace's graph: with its row open, no chain was lit in it");
        else if (graph.w > 300 && graph.h > 300 && graph.cw === graph.w && graph.ch === graph.h && graph.zoom >= 0.5
          && graph.links === top.hops && graph.focus === top.id && graph.inside) {
          console.log(`    the trace's row opened on a click: its graph, ${was.w} by ${was.h} while closed, is ${graph.w} by ${graph.h} and shows the chain's ${graph.links} links to ${verdict}, all inside it at zoom ${graph.zoom.toFixed(2)}`);
        } else fail(`the trace's graph after its row opened: ${JSON.stringify(graph)}; the chain has ${top.hops} links to ${top.id}`);
        if (was.w !== 0 || was.h !== 0) fail(`the trace's graph had a size, ${was.w} by ${was.h}, while its row was closed`);
        if (now.y === was.y && now.hash === "#trace" && now.entries === was.entries) console.log("    the click left the page where it was, and put #trace in the address with no new history entry");
        else fail(`opening the trace's row by a click: the page moved from ${was.y} to ${now.y}, the address is "${now.hash}", history went from ${was.entries} to ${now.entries} entries`);
      } catch (e) {
        fail(`opening the trace's row: ${e.message.split("\n")[0]}`);
      }

      // The verdict gives its chain in words. Cutting the chain's last link moves the verdict and says what it
      // pointed to before; putting the link back brings the planted gap back.
      const chain = await page.$$eval("#t-verdict .sm-path li b", (bs) => bs.map((b) => b.textContent.trim()));
      if (chain.length >= 2 && chain[chain.length - 1] === expected.verdict) console.log(`    its chain in words: ${chain.join(", which needs ")}`);
      else fail(`the verdict's chain does not end at ${expected.verdict}: ${JSON.stringify(chain)}`);

      // The first screen's picture (hero.js). It is drawn from data/hero.json, made when the page was built, before
      // Relate is ready. Once the trace has run in the tab the picture must name the trace view's first suspect
      // and chain, give the evidence in the trace view's words, show every concept the trace reached, count the
      // trace's rows and say it was run here; and the file must not have differed. Replay plays it again, from
      // the start even in the middle of a run. With reduced motion the finished picture is there at once. With a
      // file that names another suspect, the tab's run is what is drawn, and the page says the two differed.
      try {
        const wrong = [];
        const check = (ok, text) => { if (!ok) wrong.push(text); };
        const flat = (value) => (value || "").replace(/\s+/g, " ").trim();
        const shown = (on) => on.evaluate(() => {
          const text = (id) => (document.getElementById(id)?.textContent || "").replace(/\s+/g, " ").trim();
          const art = document.getElementById("hero-art");
          return {
            name: text("hero-name"), why: text("hero-why"), count: text("hero-count"), ran: text("hero-ran"), where: text("hero-where"),
            chain: [...document.querySelectorAll("#hero-graph .sm-hp")].map((b) => b.textContent.trim()),
            words: [...document.querySelectorAll("#hero-graph .sm-ht")].map((b) => b.textContent.trim()),
            dots: document.querySelectorAll("#hero-graph .sm-hd").length,
            play: art.dataset.play,
            moving: art.getAnimations({ subtree: true }).filter((a) => a.playState === "running").length,
            replay: !document.getElementById("hero-replay").hidden,
            cut: document.getElementById("hero-cut").hidden ? "" : document.getElementById("hero-cut").textContent.trim(),
            kicker: (document.querySelector("#hero-verdict .sm-hero__kicker")?.textContent || "").trim(),
            link: document.getElementById("hero-open").getAttribute("href"),
            differs: (window.__studymapper && window.__studymapper.heroDiffers) || null,
          };
        });
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.waitForSelector('#hero-where[data-live="yes"]', { state: "attached", timeout: 30000 });
        await page.waitForSelector('#hero-art[data-play="done"]', { timeout: 30000 });
        const rows = await page.evaluate(([n, p]) => window.__studymapper.run(n, p), ["trace", expected.params]);
        const said = flat(await page.textContent("#t-verdict .verdict-why"));
        const listed = await page.$$eval("#t-candidates button[data-id]", (bs) => bs.length);
        const hero = await shown(page);
        check(hero.name === verdict && hero.name === expected.verdict, `it names ${hero.name}; the trace view names ${verdict}`);
        check(hero.chain.join(" > ") === chain.join(" > "), `its chain is ${hero.chain.join(" > ")}; the trace view's is ${chain.join(" > ")}`);
        check(hero.words.length === chain.length - 1 && hero.words.every((w) => w === "needs"), `its links say ${JSON.stringify(hero.words)}`);
        check(hero.why.length > 0 && said.toLowerCase().startsWith(hero.why.toLowerCase()), `its evidence is “${hero.why}”; the trace view says “${said}”`);
        check(hero.count === String(rows.length) && rows.length === listed, `it counts ${hero.count} concepts; the trace has ${rows.length} rows and lists ${listed}`);
        check(hero.dots === rows.length - 1, `it draws ${hero.dots} concepts besides the question's; the trace reached ${rows.length - 1}`);
        check(/^\d+ concepts? weighed in [\d.]+ ms by one Cypher query\.$/.test(hero.ran) && hero.where === "Just run by Relate in this tab.",
          `after Relate is ready its receipt says “${hero.ran} ${hero.where}”`);
        check(hero.differs === null, `the file and the tab's run differed: ${JSON.stringify(hero.differs)}`);
        check(hero.link === "#trace", `the picture leads to ${hero.link}, not to #trace`);

        await page.click("#hero-replay");
        await page.waitForSelector('#hero-art[data-play="run"]', { timeout: 5000 });
        await page.waitForTimeout(900);
        const mid = await shown(page);
        await page.click("#hero-replay");                 // in the middle of a run: from the start again
        const again = await page.evaluate(() => Math.max(0, ...document.getElementById("hero-art")
          .getAnimations({ subtree: true }).map((a) => Number(a.currentTime) || 0)));
        check(mid.play === "run" && mid.moving > 0 && again < 600, `Replay: ${mid.moving} animations were running; pressed again, the furthest was at ${Math.round(again)} ms`);
        await page.waitForSelector('#hero-art[data-play="done"]', { timeout: 15000 });
        const after = await shown(page);
        check(after.name === hero.name && after.count === hero.count && after.moving === 0, `after Replay it reads ${after.name}, ${after.count}, with ${after.moving} animations still running`);

        // Its one question of Relate: the trace again without the chain's last link. The picture then shows what
        // trace.cypher gives with that link left out, and the trace view is left as it was; the link put back,
        // the picture is the first one again.
        const top = rows.find((r) => r.verdict === "suspect"), link = top.links[top.links.length - 1];
        const without = await page.evaluate(([n, p]) => window.__studymapper.run(n, p), ["trace", { ...expected.params, excluded: [`${link.from}>${link.to}`] }]);
        const next = without.find((r) => r.verdict === "suspect") || { name: "No suspect", chain: [without[0].id] };
        const names = next.chain.map((id) => without.find((r) => r.id === id).name);
        check(hero.cut === `Cut the link to ${expected.verdict} and trace again`, `once Relate has run the trace its button reads “${hero.cut}”`);
        await page.dblclick("#hero-cut");   // a double click cuts once: its second click does not put the link back
        await page.waitForFunction((was) => (document.getElementById("hero-name")?.textContent || was) !== was, hero.name, { timeout: 30000 });
        await page.waitForSelector('#hero-art[data-play="done"]', { timeout: 15000 });
        const cut = await shown(page);
        check(cut.name === next.name && cut.chain.join(" > ") === names.join(" > ") && cut.count === String(without.length) && cut.dots === without.length - 1,
          `with the last link cut it shows ${cut.name} by ${cut.chain.join(" > ")} among ${cut.count}; the query gives ${next.name} by ${names.join(" > ")} among ${without.length}`);
        check(cut.kicker === "Likely gap, link cut" && cut.cut === "Put it back" && cut.where === "Just run by Relate in this tab.",
          `with the last link cut it says “${cut.kicker}”, “${cut.cut}”, “${cut.where}”`);
        check((await page.textContent("#t-verdict .verdict-name")).trim() === verdict, "the first screen's cut moved the trace view's verdict");
        await page.click("#hero-cut");
        await page.waitForFunction((name) => document.getElementById("hero-name")?.textContent === name, hero.name, { timeout: 30000 });
        await page.waitForSelector('#hero-art[data-play="done"]', { timeout: 15000 });
        const back = await shown(page);
        check(back.chain.join(" > ") === hero.chain.join(" > ") && back.count === hero.count && back.cut === hero.cut && back.kicker === "Likely gap" && back.ran === hero.ran,
          `with the link put back it shows ${back.name} by ${back.chain.join(" > ")}, “${back.kicker}”, “${back.ran}”`);

        // A double click at a person's speed: by its second click the trace has answered, the button reads "Put it
        // back" and is narrower, and the click lands where the button was, on the picture's link. It must not
        // open the full trace, move the page or hand the cut over. (The double click above is 12 ms apart, so
        // both of its clicks land on the button.)
        await page.waitForTimeout(450);   // past the pause after the press above
        const spot = await page.evaluate(() => { const r = document.getElementById("hero-cut").getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
        const place = () => page.evaluate(() => ({ hash: location.hash, y: Math.round(scrollY), open: document.querySelector('.sm-row__head[aria-controls="trace"]').getAttribute("aria-expanded"),
          cuts: document.querySelectorAll("#t-cuts button[data-restore]").length, trace: (document.querySelector("#t-verdict .verdict-name")?.textContent || "").trim() }));
        const stood = await place();
        await page.mouse.click(spot.x, spot.y);
        await page.waitForFunction(() => document.getElementById("hero-cut").textContent.trim() === "Put it back", null, { timeout: 30000 });
        const under = await page.evaluate(([x, y]) => (document.elementFromPoint(x, y) || {}).id || "", [spot.x, spot.y]);
        await page.mouse.click(spot.x, spot.y);
        await page.waitForTimeout(500);
        const second = await shown(page), stands = await place();
        check(second.name === next.name && second.cut === "Put it back" && JSON.stringify(stands) === JSON.stringify(stood),
          `a second click where the cut button was (now on #${under}) left the first screen on ${second.name}, “${second.cut}”, and the page at ${JSON.stringify(stands)}; before it, ${JSON.stringify(stood)}`);
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.waitForTimeout(450);
        await page.click("#hero-cut");   // put it back
        await page.waitForFunction((name) => document.getElementById("hero-name")?.textContent === name, hero.name, { timeout: 30000 });
        await page.waitForSelector('#hero-art[data-play="done"]', { timeout: 15000 });

        const apart = async (options, route, then) => {
          const other = await browser.newPage({ viewport: { width: 1440, height: 900 }, ...options });
          other.on("pageerror", (e) => notes.push(String(e).slice(0, 300)));
          if (route) await other.route("**/data/hero.json", route);
          await other.goto(base);
          await then(other);
          await other.close();
        };
        let early = "";
        await apart({ reducedMotion: "reduce" }, null, async (still) => {
          await still.waitForSelector("#hero-name", { state: "attached", timeout: 30000 });
          const first = await shown(still);
          early = first.where;
          check(first.name === hero.name && first.play === "done" && first.moving === 0 && !first.replay && first.chain.join(" > ") === hero.chain.join(" > "),
            `with reduced motion the picture is first seen as ${JSON.stringify(first)}`);
        });
        let forged = "";
        await apart({}, async (route) => {
          const reply = await route.fetch();
          const file = await reply.json();
          file.rows[0] = { ...file.rows[0], verdict: "unclear" };   // the file no longer names its first suspect
          forged = (file.rows.find((r) => r.verdict === "suspect") || { name: "no suspect" }).name;
          await route.fulfill({ response: reply, json: file });
        }, async (other) => {
          await other.waitForFunction(() => window.__studymapper && (window.__studymapper.ready || window.__studymapper.error), null, { timeout: 120000 });
          await other.waitForSelector('#hero-where[data-live="yes"]', { state: "attached", timeout: 30000 });
          const now = await shown(other);
          check(forged !== hero.name && now.name === hero.name && now.chain.join(" > ") === hero.chain.join(" > ") && now.differs !== null,
            `a file naming ${forged}: the picture names ${now.name} and the page's flag is ${JSON.stringify(now.differs)}`);
        });
        await page.bringToFront();   // the two pages above are gone: this one is the one in view again

        if (wrong.length) wrong.forEach((text) => fail(`the first screen: ${text}`));
        else {
          console.log(`    the first screen's picture names ${hero.name}, with the trace view's chain and evidence (${hero.why}), and counts its ${hero.count} rows; ${flat(`${hero.ran} ${hero.where}`)}`);
          console.log(`    Replay plays it again, from the start in mid-run; with reduced motion it is finished at once (${early || "Relate was already ready"}); a file naming ${forged} is replaced by the tab's run and flagged`);
          console.log(`    with the chain's last link cut the picture shows ${next.name} among ${without.length}, as the query does, and the trace view is not moved; the link put back, it shows ${hero.name} again`);
        }
      } catch (e) {
        fail(`the first screen's picture did not run through: ${String((e && e.message) || e).split("\n")[0]}`);
      }

      // The first screen's first ten seconds (round 4, part 4). Before hero.js has run, the picture already says
      // where the trace starts (Sam's wrong answer, its concept), and Replay is not offered until a play has
      // finished. The cut button names the link it cuts and marks it while focused. A link cut on the first
      // screen is still cut in the full trace opened from the picture, which then names the picture's concept
      // among as many; its own "Put it back" brings the whole trace back, and the trace view is left whole.
      try {
        const wrong = [];
        const check = (ok, text) => { if (!ok) wrong.push(text); };
        const early = await browser.newPage({ viewport: { width: 1440, height: 900 } });
        early.on("pageerror", (e) => notes.push(String(e).slice(0, 300)));
        await early.route("**/hero.js", async (route) => { await new Promise((r) => setTimeout(r, 2000)); await route.continue(); });
        await early.goto(base, { waitUntil: "commit" });
        await early.waitForSelector("#hero-topic", { timeout: 30000 });
        const first = await early.evaluate(() => ({
          topic: document.getElementById("hero-topic").textContent.trim(), said: document.getElementById("hero-said").textContent.trim(),
          shown: getComputedStyle(document.getElementById("hero-start")).opacity, play: document.getElementById("hero-art").dataset.play,
          replay: !document.getElementById("hero-replay").hidden }));
        check(first.topic === chain[0] && /wrong answer/.test(first.said) && first.shown === "1" && first.play === "wait" && !first.replay,
          `before hero.js has run the picture shows ${JSON.stringify(first)}; the trace starts from ${chain[0]}`);
        await early.waitForSelector('#hero-art[data-play="run"]', { timeout: 60000 });
        const running = await early.evaluate(() => !document.getElementById("hero-replay").hidden);
        await early.waitForSelector('#hero-art[data-play="done"]', { timeout: 30000 });
        const ended = await early.evaluate(() => !document.getElementById("hero-replay").hidden);
        check(!running && ended, `Replay is offered ${running ? "while the play runs" : ""}${ended ? "" : "not even once it has finished"}`);
        await early.close();
        await page.bringToFront();

        await page.evaluate(() => window.scrollTo(0, 0));
        await page.waitForSelector('#hero-art[data-play="done"]', { timeout: 30000 });
        const was = (await page.textContent("#hero-name")).trim();
        await page.evaluate(() => document.getElementById("hero-cut").blur());   // the block above left the focus on it
        await page.focus("#hero-cut");
        const marked = await page.evaluate(() => [...document.querySelectorAll("#hero-graph .is-marked")].map((n) => n.className));
        await page.evaluate(() => document.getElementById("hero-cut").blur());
        check(marked.length === 2 && marked.some((c) => c.includes("sm-hl")) && marked.some((c) => c.includes("sm-ht")),
          `while the cut button has the focus the picture marks ${JSON.stringify(marked)}`);
        await page.click("#hero-cut");
        await page.waitForFunction((w) => (document.getElementById("hero-name")?.textContent || w) !== w, was, { timeout: 30000 });
        await page.waitForSelector('#hero-art[data-play="done"]', { timeout: 15000 });
        const pic = await page.evaluate(() => ({ name: document.getElementById("hero-name").textContent.trim(), count: document.getElementById("hero-count").textContent.trim() }));
        await page.click("#hero-open");
        await page.waitForSelector("#t-cuts button[data-restore]", { timeout: 30000 });
        await page.waitForFunction((n) => (document.querySelector("#t-verdict .verdict-name")?.textContent || "").trim() === n, pic.name, { timeout: 30000 }).catch(() => {});
        const full = await page.evaluate(() => ({ name: (document.querySelector("#t-verdict .verdict-name")?.textContent || "").trim(),
          count: document.querySelectorAll("#t-candidates button[data-id]").length, cuts: document.querySelectorAll("#t-cuts button[data-restore]").length }));
        check(full.name === pic.name && String(full.count) === pic.count && full.cuts === 1,
          `cut on the first screen, the picture names ${pic.name} among ${pic.count}; the full trace opened from it names ${full.name} among ${full.count}, with ${full.cuts} link left out`);
        await page.click("#t-cuts button[data-restore]");
        await page.waitForFunction((n) => !document.querySelector("#t-cuts button[data-restore]")
          && (document.querySelector("#t-verdict .verdict-name")?.textContent || "").trim() === n, was, { timeout: 30000 });
        await page.evaluate(() => window.scrollTo(0, 0));
        // Put back in the full trace, the link is back on the first screen too, with no press there: the picture
        // is not left naming the gap of a cut that the full trace no longer has, and its button offers the cut again.
        const followed = await page.waitForFunction((n) => document.getElementById("hero-name")?.textContent === n, was, { timeout: 15000 }).then(() => true, () => false);
        await page.waitForSelector('#hero-art[data-play="done"]', { timeout: 15000 }).catch(() => {});
        const top = await page.evaluate(() => ({ name: document.getElementById("hero-name").textContent.trim(), count: document.getElementById("hero-count").textContent.trim(),
          kicker: (document.querySelector("#hero-verdict .sm-hero__kicker")?.textContent || "").trim(), cut: document.getElementById("hero-cut").textContent.trim() }));
        check(followed && top.kicker === "Likely gap" && top.cut === `Cut the link to ${was} and trace again`,
          `the link was put back in the full trace, which names ${was}; the first screen still says “${top.kicker}: ${top.name}” among ${top.count}, with the button “${top.cut}”`);
        if (!followed) {   // leave the page as it was for the blocks after this one
          await page.click("#hero-cut");
          await page.waitForFunction((n) => document.getElementById("hero-name")?.textContent === n, was, { timeout: 30000 });
          await page.waitForSelector('#hero-art[data-play="done"]', { timeout: 15000 });
        }
        // nothing is owed to the trace view after that: the picture opens the full trace as it is, still whole
        await page.click("#hero-open");
        await page.waitForTimeout(600);
        const whole = await page.evaluate(() => ({ name: (document.querySelector("#t-verdict .verdict-name")?.textContent || "").trim(), cuts: document.querySelectorAll("#t-cuts button[data-restore]").length }));
        check(whole.name === was && whole.cuts === 0, `opened from the picture again, the full trace names ${whole.name} with ${whole.cuts} link left out; nothing is cut on the first screen`);
        await page.evaluate(() => window.scrollTo(0, 0));
        if (wrong.length) wrong.forEach((text) => fail(`the first ten seconds: ${text}`));
        else {
          console.log(`    before hero.js has run the picture shows ${chain[0]}, and Replay comes once the play has finished; the cut button marks its link`);
          console.log(`    cut on the first screen, the full trace opened from the picture names ${full.name} among ${full.count}, as the picture did; its "Put it back" names ${was} again, there and on the first screen`);
        }
      } catch (e) {
        fail(`the first ten seconds did not run through: ${String((e && e.message) || e).split("\n")[0]}`);
      }

      try {
        await openRow(page, "trace");
        await page.click("#t-verdict button[data-cut]");
        await page.waitForSelector("#t-verdict .verdict-was", { timeout: 30000 });
        // A double click: its second click lands on the new cut button, drawn where the old one was. It is
        // clicked here the moment it is drawn, and must cut nothing more.
        await page.evaluate(() => { document.querySelector("#t-verdict button[data-cut]").click(); });
        await page.waitForTimeout(700);
        const cuts = await page.$$eval("#t-cuts button[data-restore]", (bs) => bs.length);
        if (cuts === 1) console.log("    a second click on the cut button, as in a double click, cuts nothing more: one link is left out");
        else fail(`a double click on the cut button left ${cuts} links out, not one`);
        const after = (await page.textContent("#t-verdict .verdict-name")).trim();
        const was = (await page.textContent("#t-verdict .verdict-was")).trim();
        if (after !== expected.verdict && was.includes(expected.verdict)) console.log(`    with that chain's last link cut it names ${after}, and says it pointed to ${expected.verdict}`);
        else fail(`after a cut the verdict reads "${after}" and "${was}"`);
        await page.click("#t-cuts button[data-restore]");
        await page.waitForFunction((name) => {
          const n = document.querySelector("#t-verdict .verdict-name");
          return n && n.textContent.trim() === name && !document.querySelector("#t-cuts button[data-restore]");
        }, expected.verdict, { timeout: 30000 });
        console.log(`    with the link put back it names ${expected.verdict} again`);
      } catch (e) {
        fail(`cutting a link and putting it back: ${e.message.split("\n")[0]}`);
      }

      // A link's card, opened from the graph with the keyboard's focus elsewhere, closes on Escape.
      try {
        await openRow(page, "trace");
        const opened = await page.evaluate(() => {
          const reg = document.getElementById("t-graph")._cyreg;   // Cytoscape's own note of its instance
          if (!reg || !reg.cy || reg.cy.edges().empty()) return null;
          reg.cy.edges()[0].emit("tap");
          return !document.getElementById("t-link").hidden;
        });
        if (opened === null) console.log("    NOTE: the graph's instance was not found, so the link card's Escape was not checked");
        else {
          await page.keyboard.press("Escape");
          const closed = await page.evaluate(() => document.getElementById("t-link").hidden);
          if (opened && closed) console.log("    a link's card opened from the graph closes on Escape");
          else fail(`a link's card: opened ${opened}, closed by Escape ${closed}`);
        }
      } catch (e) {
        fail(`the link card and Escape: ${e.message.split("\n")[0]}`);
      }

      // An older reply must not replace a newer one. Hold the trace's reply for the first session, ask for the
      // last session and let it show, then let the first go: the verdict and the slider stay the last session's.
      try {
        await openRow(page, "trace");
        await page.evaluate(async () => {
          // the page's own copy of util.js, by the address the page loaded it from
          const loaded = performance.getEntriesByType("resource").map((e) => e.name).find((n) => /\/util\.js(\?|$)/.test(n));
          const { app } = await import(loaded || new URL("util.js", document.baseURI).href);
          const engine = app.engine, real = engine.run;
          const first = app.sessions[0].end;
          window.__held = null;
          window.__unhold = () => { engine.run = real; };
          engine.run = function (text, params) {
            const reply = real.call(engine, text, params);
            if (window.__held || !params || params.asOf !== first || params.need === undefined) return reply;
            return new Promise((resolve, reject) => { window.__held = () => reply.then(resolve, reject); });
          };
        });
        const slide = (i) => page.evaluate((v) => {
          const s = document.getElementById("t-asof");
          s.value = String(v);
          s.dispatchEvent(new Event("input", { bubbles: true }));
          s.dispatchEvent(new Event("change", { bubbles: true }));
        }, i);
        const last = await page.evaluate(() => Number(document.getElementById("t-asof").max));
        await page.evaluate(() => { document.querySelector("#t-verdict .verdict-name").dataset.old = "1"; });
        await slide(1);
        await page.waitForFunction(() => typeof window.__held === "function", null, { timeout: 30000 });
        await slide(last);
        // the last session's reply is on the page once the verdict has been drawn again
        await page.waitForFunction(() => { const n = document.querySelector("#t-verdict .verdict-name"); return n && !n.dataset.old; }, null, { timeout: 30000 });
        await page.evaluate(() => { window.__held(); });
        await page.waitForTimeout(800);
        const shown = await page.evaluate(() => ({
          verdict: document.querySelector("#t-verdict .verdict-name").textContent.trim(),
          slider: document.getElementById("t-asof-out").textContent.trim(),
          evidence: (document.querySelector("#t-evidence h3") || { textContent: "" }).textContent.trim(),
        }));
        await page.evaluate(() => { window.__unhold(); });
        if (shown.verdict === expected.verdict && shown.evidence === expected.verdict && /\ball\b/.test(shown.slider)) {
          console.log(`    a held reply for the first session, let go after the last session's, changes nothing: ${shown.verdict}, ${shown.slider}`);
        } else {
          fail(`an older reply replaced a newer one: the slider says "${shown.slider}", the verdict "${shown.verdict}", the evidence "${shown.evidence}"`);
        }
      } catch (e) {
        fail(`holding an older trace reply: ${e.message.split("\n")[0]}`);
      }

      // The map is in the main flow. How it was made and the console are in rows: the address opens each row,
      // and the section starts then.
      for (const [view, selector] of VIEWS) {
        await page.evaluate((v) => { location.hash = v; }, view);
        try {
          await page.waitForSelector(selector, { timeout: 30000 });
          console.log(`    #${view} drew${ROWS.includes(view) ? ", its row opened by its address" : ""}`);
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
        // what announce() told a screen reader, in #sr-say
        const said = async (words, where) => {
          const heard = await page.waitForFunction((w) => document.querySelector("#sr-say").textContent === w, words, { timeout: 5000 }).then(() => true, () => false);
          check(heard, `${where}: a screen reader is told “${await page.textContent("#sr-say")}”, not “${words}”`);
        };

        // the trace: a pick tells a screen reader the line drawn over the graph, and not the evidence card
        await openRow(page, "trace");
        await page.click('#t-candidates button[data-id]:not([aria-pressed="true"]):visible');
        await said((await page.textContent("#t-picked span")).trim(), "#trace: picking a concept");
        check(!(await page.getAttribute("#t-evidence", "aria-live")), "#trace: the whole evidence card is still read out on every pick");

        await page.evaluate(() => { location.hash = "map"; });
        await page.fill("#m-search", "no such concept");
        await page.press("#m-search", "Enter");
        await saying("No concept matches “no such concept”");
        await page.fill("#m-search", "heap");
        await page.press("#m-search", "Enter");
        await saying("1 of ");
        // The panel is drawn one query after the search's line, and a pick ends by telling a screen reader the
        // concept's name and counts. Read sooner, the heading is still the concept shown before the search; when
        // that concept is also the second match, the wait below for the heading to change could never end.
        await page.waitForFunction(() => {
          const title = document.querySelector("#m-detail h3"), told = document.querySelector("#sr-say").textContent;
          return title && told.startsWith(`${title.textContent}: needs `);
        }, null, { timeout: 30000 });
        const [firstMatch] = await texts("#m-detail h3");
        await page.press("#m-search", "Enter");
        await saying("2 of ");
        await page.waitForFunction((was) => document.querySelector("#m-detail h3").textContent !== was, firstMatch, { timeout: 30000 });
        // a screen reader is told one line, the picked concept's name and the panel's two counts, and not the panel
        const [picked] = await texts("#m-detail h3");
        const counts = (await texts("#m-detail h4 .count")).map((c) => c.replace(/[()]/g, ""));
        const pickSaid = `${picked}: needs ${counts[0]}, needed by ${counts[1]}`;
        await said(pickSaid, "#map: picking a concept");
        check(!(await page.getAttribute("#m-detail", "aria-live")), "#map: the whole panel is still read out on every pick");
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
        // a click on a link in the graph picks the concept it starts from and opens that link's words in the panel
        await page.fill("#m-search", picked);
        await page.press("#m-search", "Enter");
        await page.waitForFunction((name) => document.querySelector("#m-detail h3").textContent === name, picked, { timeout: 30000 });
        await page.waitForTimeout(600);
        // The framing is animated, and one move can wait behind another. A link's place is read only once the
        // picture has stood still for two looks: read sooner, the click falls beside the link, on a module's box.
        await page.waitForFunction(() => {
          const cy = document.querySelector("#m-graph")._cyreg.cy;
          const now = JSON.stringify([cy.zoom(), cy.pan()]);
          const still = !cy.animated() && window.__mapStill === now;
          window.__mapStill = now;
          return still;
        }, null, { timeout: 30000, polling: 400 });
        const link = await page.evaluate(() => {
          const el = document.querySelector("#m-graph"), cy = el._cyreg.cy, box = el.getBoundingClientRect();
          const focus = cy.nodes(".focus").id();
          const seen = (p) => p.x > 20 && p.y > 20 && p.x < box.width - 20 && p.y < box.height - 20;
          const top = (p) => { const hit = document.elementFromPoint(box.left + p.x, box.top + p.y); return Boolean(hit && el.contains(hit)); };
          // and it is a link Cytoscape itself finds at its midpoint, not one that runs under a box there
          const own = (x) => { const m = x.midpoint(), hit = cy.renderer().findNearestElement(m.x, m.y, true, false); return Boolean(hit) && hit.id() === x.id(); };
          const e = cy.edges(".active").filter((x) => x.source().id() !== focus && seen(x.renderedMidpoint()) && top(x.renderedMidpoint()) && own(x))[0];
          if (!e) return null;
          const p = e.renderedMidpoint();
          return { x: box.left + p.x, y: box.top + p.y, from: e.source().data("name"), to: e.target().id(), toName: e.target().data("name") };
        });
        check(Boolean(link), "#map: no link in view to click");
        if (link) {
          await page.mouse.move(link.x, link.y);
          await page.mouse.click(link.x, link.y);
          const opened = await page.waitForFunction((l) => document.querySelector("#m-detail h3")?.textContent === l.from
            && [...document.querySelectorAll("#m-detail [data-link]")].some((li) => li.dataset.link === l.to && li.querySelector("details")?.open),
            link, { timeout: 30000 }).then(() => true, () => false);
          check(opened, `#map: a click on the link from ${link.from} to ${link.toName} did not open its words in the panel`);
          await said(`${link.from} needs ${link.toName}: the book's words are open in the panel`, "#map: clicking a link");
        }

        await page.evaluate(() => { location.hash = "query"; });
        await page.fill("#c-cypher", "MATCH (c:Concept {id: $concept}) RETURN c AS node, c.name AS name");
        await page.fill("#c-params", JSON.stringify({ concept: expected.params.concept }));
        await page.click("#c-run");
        await page.waitForSelector('#c-result th:text-is("node")', { timeout: 30000 });
        const heads = await texts("#c-result th");
        const name = (await texts("#c-result tbody td"))[0];
        const summary = (await texts("#c-result td details summary"))[0];
        check(heads.join() === "name,node" && summary === `(:Concept "${name}")`, `#query: a node is drawn as ${heads.join()} | ${summary}`);
        // a screen reader is told the result's first line, the rows and the time, or the error
        const rowsLine = await page.textContent("#c-result .summary-line");
        check(/^1 row in [\d.,]+ ms/.test(rowsLine), `#query: the result's first line is “${rowsLine}”`);
        await said(rowsLine, "#query: after a run");
        await page.fill("#c-cypher", "MATCH (c RETURN c");
        await page.click("#c-run");
        await page.waitForSelector("#c-result .error", { timeout: 30000 });
        check((await page.textContent("#c-result .error")).startsWith("Relate refused it"), "#query: a broken query is not said to be refused");
        await said(await page.textContent("#c-result .error"), "#query: after a query Relate refused");
        check(!(await page.getAttribute("#c-result", "aria-live")), "#query: the whole result is still read out on every run");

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

        // The console names its store and each shaded quote can reveal its own hover label.
        for (const selector of ["#row-query-line", "#query .sm-head p"]) {
          check((await page.innerText(selector)).includes("store in this tab"), `${selector}: the store's location is missing`);
        }
        check((await page.innerText("#engine")).includes("queries from the trace, map, study loop and console"),
          "#engine: the panels that query Relate are missing");
        const quotes = page.locator("#made-passage mark[role=button]");
        const label = page.locator("#made-label");
        const first = quotes.first(), second = quotes.nth(1);
        for (const [quote, key] of [[first, "Enter"], [second, "Space"]]) {
          await quote.press(key);
          const fits = await label.evaluate((el) => el.clientHeight >= parseFloat(getComputedStyle(el).lineHeight));
          check(fits && await label.textContent() === await quote.getAttribute("title"),
            `#made: ${key} did not show the quotation's label`);
        }
        await first.click({ position: { x: 4, y: 4 } });
        check(await label.textContent() === await first.getAttribute("title"), "#made: a click did not show the quotation's label");

        if (wrong.length) wrong.forEach(fail);
        else console.log("    the map's search and colours, the console's cells and errors, and the checks and made figures agree with their sources");
      } catch (e) {
        fail(`the map, console, checks or made panels did not run through: ${String((e && e.message) || e).split("\n")[0]}`);
      }

      // Relate runs in a worker: while the console works through a query of a few seconds, the page still draws.
      await openRow(page, "query");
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
      if (ownThread && frames >= 0) console.log("    the slow query ran; on the page's own thread it holds the page, so drawing is not checked");
      else if (frames >= 5) console.log(`    the page drew ${frames} frames while the console ran a slow query`);
      else fail(`the page did not go on drawing while the console ran a slow query (${frames} frames)`);

      // A query nested past a worker's stack locks Relate's store. The page must still answer the next one.
      const typed = async (cypher) => {
        await openRow(page, "query");   // the console's row, whichever block asks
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

      // The rows of "Look closer", on a page of its own so that each is opened cold. An address opens its row and
      // starts its section, as the page loads and on every later change, a second change to another row
      // included, and so does the address of something inside a row. A link into a row opens it and lands there.
      // "Open it in the console" opens the console's row with the trace's query in it. A click opens a row
      // where it stands and a second closes it; Enter and Space do the same. Several stay open at once. A row
      // closed and opened again holds what was typed in it. And a row that opens or closes above the screen
      // does not move what is on the screen.
      try {
        const rows = await browser.newPage({ viewport: { width: 1440, height: 900 } });
        rows.on("pageerror", (e) => notes.push(String(e).slice(0, 300)));
        watch(rows, "the page for the rows");
        const wrong = [];
        const check = (ok, text) => { if (!ok) wrong.push(text); return ok; };
        const shown = (selector) => rows.waitForSelector(selector, { state: "visible", timeout: 30000 }).then(() => true, () => false);
        const go = (hash) => rows.evaluate((h) => { location.hash = h; }, hash);
        const at = () => rows.evaluate(() => location.hash);
        await rows.goto(`${base}#study`);
        await rows.waitForFunction(() => window.__studymapper && (window.__studymapper.ready || window.__studymapper.error), null, { timeout: 120000 });
        check(await shown("#s-stage .sm-option"), "loaded at #study, the study section did not start");
        check((await rowsOpen(rows)).join() === "study", `loaded at #study, the open rows are ${(await rowsOpen(rows)).join() || "none"}`);
        check(await landedOn(rows, rowHead("study")), "loaded at #study, the page is not at its row");
        await go("#checks");
        check(await shown("#checks-bench table"), "the address changed to #checks, and the checks did not draw");
        check(await landedOn(rows, rowHead("checks")), "the address changed to #checks, and the page is not at its row");
        await go("#t-evidence");
        check(await shown("#t-evidence h3"), "the address changed to #t-evidence, inside the trace's row, and the row did not open");
        check(await landedOn(rows, "#t-evidence"), "the address changed to #t-evidence, and the page is not there");
        check((await rowsOpen(rows)).join() === "trace,study,checks", `after three addresses the open rows are ${(await rowsOpen(rows)).join()}`);
        // a link in the main flow, into a row that is open: the page goes to the place the link names
        await rows.click('#statement a[href="#t-query"]');
        check(await landedOn(rows, "#t-query") && (await at()) === "#t-query", `"Read all of it" left the page at "${await at()}"`);
        // the button beside it: the console's row opens, holding the trace's query and its parameters
        await rows.click("#st-open");
        check(await shown("#c-result table"), '"Open it in the console" did not open the console and run the query');
        const loaded = await rows.evaluate(() => ({ cypher: document.getElementById("c-cypher").value, params: document.getElementById("c-params").value }));
        check(loaded.cypher.includes("ALL SHORTEST") && loaded.params.includes(expected.params.attempt) && (await at()) === "#query"
          && await landedOn(rows, rowHead("query")), `"Open it in the console" loaded ${loaded.cypher.length} characters with ${loaded.params.slice(0, 80)}, at "${await at()}"`);
        // a link into a closed row: the footer's, to how the map was made
        await rows.click('footer a[href="#made"]');
        check(await shown("#made-store td.num") && await landedOn(rows, rowHead("made")), "the footer's link to #made did not open its row, start its section and land on it");
        // a click closes a row and opens it, with the address following and no history entry added
        const entries = await rows.evaluate(() => history.length);
        await rows.click(rowHead("made"));
        const closed = { open: await rowsOpen(rows), hash: await at(), hidden: await rows.isHidden("#made-body") };
        check(!closed.open.includes("made") && closed.hidden && closed.hash === "#closer", `a click on an open row left ${JSON.stringify(closed)}`);
        await rows.click(rowHead("faq"));
        check(await shown("#faq .faq__item") && (await at()) === "#faq", `a click on the questions' row left the address at "${await at()}"`);
        check((await rows.evaluate(() => history.length)) === entries, "clicks on rows added history entries");
        // the keyboard: Enter and Space on a row's heading
        await rows.focus(rowHead("faq"));
        await rows.keyboard.press("Enter");
        const byEnter = !(await rowsOpen(rows)).includes("faq");
        await rows.keyboard.press("Space");
        check(byEnter && (await rowsOpen(rows)).includes("faq"), "Enter did not close the questions' row, or Space did not open it again");
        // what was typed in a row is there when the row is closed and opened again
        await rows.fill("#c-cypher", "RETURN 1 AS kept");
        await rows.click(rowHead("query"));
        const gone = await rows.isHidden("#c-cypher");
        await rows.click(rowHead("query"));
        check(gone && (await rows.inputValue("#c-cypher")) === "RETURN 1 AS kept" && await rows.isVisible("#c-result table"),
          "the console's row, closed and opened again, lost what was typed or its last result");
        // a row closed and then opened from below it, with the footer on screen: the footer stays where it is
        const still = await rows.evaluate(async (head) => {
          const foot = document.querySelector("footer.closing");
          foot.scrollIntoView({ block: "start" });
          const frame = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
          await frame();
          const moves = [];
          for (let i = 0; i < 2; i++) {
            const was = foot.getBoundingClientRect().top;
            document.querySelector(head).click();
            await frame();
            moves.push(Math.round(foot.getBoundingClientRect().top - was));
          }
          return moves;
        }, rowHead("trace"));
        check(still.every((by) => Math.abs(by) <= 1), `closing and opening the trace's row above the screen moved the page by ${still.join(" and ")} px`);
        if (wrong.length) wrong.forEach((text) => fail(`the rows: ${text}`));
        else console.log(`    the rows open by address (at load, on a change, on a second change, and for an id inside one), by a link, by a click and by the keyboard; they close keeping what was typed; ${(await rowsOpen(rows)).length} are open at once; and one changing above the screen moves nothing`);
        rows.removeAllListeners("close");   // the script closes this one itself
        await rows.close();
      } catch (e) {
        fail(`the rows did not run through: ${String((e && e.message) || e).split("\n")[0]}`);
      }
      await page.bringToFront();   // the rows' page is gone: this one is the one in view again

      // The self-check, with the faults above (only a page served from here can be given one). Lost once, the
      // first copy is thrown away and the second used. A link short every time, no answer is shown and each panel
      // that needs Relate says why, with a way to try again; the checks need no Relate.
      for (const kind of live ? [] : ["lose", "short"]) {
        fault = kind;
        // The page with the fault has 30 s to say ready or error. If it says neither, the log gets what it shows
        // and what it was still fetching, the page is closed and a fresh one is tried, once. So one stall is seen
        // in the log and costs half a minute, and a second one fails the run. (The page waits on its worker with
        // no time limit: a fetch or a start in the worker that never settles leaves it saying neither.)
        let faulty = null;
        for (let attempt = 1; attempt <= 2 && !faulty; attempt += 1) {
          const tried = await browser.newPage({ viewport: { width: 1440, height: 900 } });
          const fetching = new Set();
          tried.on("request", (r) => fetching.add(r.url()));
          for (const over of ["requestfinished", "requestfailed"]) tried.on(over, (r) => fetching.delete(r.url()));
          tried.on("pageerror", (e) => notes.push(String(e).slice(0, 300)));
          watch(tried, `the page with the "${kind}" fault${attempt > 1 ? ", second try" : ""}`);
          await tried.goto(base);
          const started = await tried.waitForFunction(() => window.__studymapper && (window.__studymapper.ready || window.__studymapper.error),
            null, { timeout: 30000 }).then(() => true, () => false);
          if (started) { faulty = tried; break; }
          const shows = await Promise.race([
            tried.evaluate(() => ({
              engine: (document.getElementById("engine")?.textContent || "").replace(/\s+/g, " ").trim(),
              state: window.__studymapper === undefined ? "undefined" : JSON.stringify(window.__studymapper),
            })),
            new Promise((r) => setTimeout(() => r({ engine: "(the page did not answer in 5 s)", state: "not read" }), 5000)),
          ]).catch((e) => ({ engine: "(not read)", state: `not read: ${told(e)}` }));
          const open = [...fetching].map((u) => new URL(u).pathname).join(", ") || "nothing it had asked for from the page";
          console.log(`    the page with the "${kind}" fault said neither ready nor error in 30 s (try ${attempt} of 2): #engine reads “${shows.engine}”, window.__studymapper is ${shows.state}, and it was still fetching ${open}`);
          tried.removeAllListeners("close");   // the script closes this one itself
          await tried.close();
        }
        if (!faulty) {
          fail(`the page with the "${kind}" fault did not start: twice it said neither ready nor error in 30 s`);
          fault = null;
          continue;
        }
        if (kind === "lose") {
          const copy = await faulty.evaluate(() => window.__studymapper.checked);
          const shown = await faulty.textContent("#engine");
          if (copy?.first.length && shown.includes(`${said}; a first copy differed and was thrown away`)) {
            console.log(`    a link lost once: the copy was thrown away and rebuilt (${copy.first[0]})`);
          } else fail(`a link lost once was not caught: ${JSON.stringify(copy)}; the page says: ${shown}`);
        } else {
          await openRow(faulty, "checks");   // the checks need no Relate: their row draws when it is opened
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
        faulty.removeAllListeners("close");   // the script closes this one itself
        await faulty.close();
        fault = null;
      }
      await page.bringToFront();   // so are the pages with a fault

      // The study section. A wrong first answer is not given the right one; each answer is written into the tab's
      // copy of the store as an Attempt of Sam's, the explanation as a node on the session and the concept as it
      // is compared, then the points ticked; the way on stays on screen; the first question's worked answer
      // follows the second answer; what the page says before and after a round is what the same queries say; and
      // once a concept is ruled out, the question the trace started from can be answered again.
      await page.evaluate(() => { location.hash = "study"; });
      try {
        const student = expected.params.student;
        const ask = (name, params) => page.evaluate(([n, p]) => window.__studymapper.run(n, p), [name, params]);
        const check = (ok, text) => { if (!ok) fail(`#study: ${text}`); return ok; };
        const flat = (value) => value.replace(/\s+/g, " ").trim();
        const text = async (selector) => flat(await page.innerText(selector));
        const VERDICT = { suspect: "Suspected", unclear: "Unclear", untested: "No answers yet", cleared: "Ruled out" };
        // a trace row's counts, as the page words them
        const evidence = (row) => {
          const own = row.passes + row.fails;
          const on = own ? `${row.fails} of ${own} on it wrong` : "none on it answered";
          const other = row.hits ? `${row.hits} other ${row.hits === 1 ? "mistake points" : "mistakes point"} to it` : "no other mistake points to it";
          return `${on}, ${other}`;
        };
        // a ruled-out column's counts begin with what ruled it out
        const column = (row) => {
          if (row.verdict !== "cleared" || !row.since) return evidence(row);
          const own = row.passes + row.fails - row.since;
          const before = own ? `${row.fails} of ${own} on it wrong` : "none on it answered";
          return `last ${row.since} right; before that, ${before}, ${row.hits} other ${row.hits === 1 ? "mistake" : "mistakes"}`;
        };
        const seen = new Set();                            // questions answered in this visit
        // the question on screen, as question.cypher reads it (an option's id is its question's and a letter);
        // the options are shuffled, so one is found by its id and never by its place
        const onScreen = async () => {
          await page.waitForSelector("#s-stage .sm-option", { timeout: 30000 });
          const id = await page.getAttribute("#s-stage .sm-option", "data-option");
          return (await ask("question", { question: id.replace(/-[a-z]+$/, "") }))[0];
        };
        const order = () => page.$$eval("#s-stage .sm-option", (els) => els.map((e) => e.dataset.option).join());
        // is the way on inside the stage, with nothing to scroll for it?
        const onStage = (selector) => page.evaluate((s) => {
          const e = document.querySelector(s), stage = document.getElementById("s-stage");
          if (!e) return false;
          const a = e.getBoundingClientRect(), b = stage.getBoundingClientRect();
          return a.height > 0 && a.top >= b.top - 1 && a.bottom <= b.bottom + 1;
        }, selector);
        const answer = async (right) => {
          const q = await onScreen();
          const less = Boolean(await page.$("#s-stage .sm-less"));
          check(less === (seen.has(q.id) || q.id === missed), `${q.id} ${less ? "is called seen and was not" : "was answered before and does not say so"}`);
          if (seen.has(q.id)) check(!/another question|different/i.test(await text("#s-body .sm-label")), `${q.id} is asked again and called a new one`);
          await page.waitForTimeout(450);                  // an option takes no click this soon after it is drawn
          await page.click(`#s-stage button[data-option="${q.options.find((o) => o.correct === right).id}"]`);
          await page.waitForSelector("#s-stage [data-next]", { timeout: 30000 });
          await page.waitForSelector("#s-log li", { state: "visible", timeout: 30000 });
          seen.add(q.id);
          check(await page.evaluate(() => document.activeElement.classList.contains("sm-feedback")), "the focus is not on the feedback after an answer");
          check(await onStage("#s-stage [data-next]"), "Next is out of view after an answer");
          return q;
        };
        const next = () => page.click("#s-stage [data-next]");
        const step = (n) => page.click(`#s-steps button[data-step="${n}"]`);
        // after the second answer: step 5's two columns against the trace run here with the same parameters
        const traced = async (was) => {
          await next();
          await page.waitForSelector("#s-stage .sm-compare", { timeout: 30000 });
          const asOf = (await ask("answers", { student }))[0].atMs;
          const rows = await ask("trace", { ...expected.params, asOf });
          const now = rows.find((r) => r.id === was.id);
          check((await text("#s-body .sm-label")) === was.name, `step 5 does not name ${was.name}`);
          for (const [side, row] of [["before", was], ["now", now]]) {
            const verdict = (await text(`#s-stage [data-col="${side}"] [data-verdict]`)).replace(/^✓ ?/, "");
            const counts = await text(`#s-stage [data-col="${side}"] [data-evidence]`);
            check(verdict === VERDICT[row.verdict] && counts === column(row),
              `step 5, ${side}: ${verdict}, ${counts}; the trace says ${VERDICT[row.verdict]}, ${column(row)}`);
          }
          const change = await text("#s-stage .sm-change");
          check(now.since !== undefined || !/since your last|stays suspected/.test(change),
            `step 5 states a rule this trace does not count by: ${change}`);
          return { now, suspect: rows.find((r) => r.verdict === "suspect") };
        };

        const start = (await ask("trace", expected.params)).find((r) => r.verdict === "suspect");
        const before = await ask("answers", { student });
        const missed = before.find((a) => a.attempt === expected.params.attempt).question;
        await onScreen();
        const lead = await text("#s-body .sm-label");
        check(lead.includes(start.name) && lead.includes(evidence(start)), `step 1 does not name the first suspect with its counts: ${lead}`);
        const laidOut = await order();
        // Sam's answers are put on the map before the answer is written: the map must then read them again by
        // itself. Pressed in the DOM, so that the page does not scroll away from the study stage.
        await page.evaluate(() => document.querySelector('[data-overlay="sam"]').click());
        await page.waitForSelector("#m-overlay-note .sm-legend__ready", { state: "attached", timeout: 30000 });
        const keyBefore = flat(await page.textContent("#m-overlay-note"));
        // a mark on the key as it stands: a key drawn again no longer carries it, whatever its counts
        await page.evaluate(() => { document.querySelector("#m-overlay-note").firstElementChild.dataset.before = "1"; });
        const first = await answer(false);
        const after = await ask("answers", { student });
        const newest = after[0] || {};
        if (check(after.length === before.length + 1 && /^sam-visit-/.test(newest.attempt) && Number.isInteger(newest.atMs),
          `${before.length} answers before, ${after.length} after; the newest is ${JSON.stringify(newest).slice(0, 200)}`)) {
          console.log(`    #study wrote an answer, and answers.cypher reads it back (${after.length} answers now)`);
        }
        // the map's key, with its button not pressed again, against the scores the store gives now
        const scores = await ask("mastery", { student, asOf: 8640000000000000 });
        const bandOf = (m) => (m.answered === 0 ? "none" : m.score >= 0.6 ? "shown" : m.score >= 0.35 ? "shaky" : "weak");
        const keyNow = [["✗ Weak", "weak"], ["~ Shaky", "shaky"], ["✓ Shown", "shown"]].map(([name, b]) => `${name} (${scores.filter((m) => bandOf(m) === b).length})`);
        const redrawn = await page.waitForFunction((want) => { const key = document.querySelector("#m-overlay-note"); return !key.querySelector("[data-before]") && want.every((w) => key.textContent.includes(w)); },
          keyNow, { timeout: 15000 }).then(() => true, () => false);
        const keyAfter = flat(await page.textContent("#m-overlay-note"));
        const stale = Boolean(await page.$("#m-overlay-note [data-before]"));
        if (check(redrawn, `with Sam's answers on the map, its key ${stale ? "was not drawn again" : `says “${keyAfter.slice(0, 60)}”`} after an answer; the store says ${keyNow.join(", ")}`)) {
          console.log(`    the map's key followed the answer with no button pressed: ${keyNow.join(", ")}${keyAfter === keyBefore ? " (the same counts as before the answer)" : ` (before: ${keyBefore.slice(0, 44)})`}`);
        }
        await page.evaluate(() => document.querySelector('[data-overlay="modules"]').click());
        const marks = await page.$$eval("#s-stage .sm-option em", (els) => els.map((e) => e.textContent));
        check(marks.join("|") === "Your answer, wrong" && !(await page.$("#s-stage .sm-option.is-right"))
          && !(await text("#s-feedback")).includes(flat(first.reason)), `a wrong first answer was given the right one before the second (${marks})`);

        await next();                                      // the passage
        const concept = (await ask("concept", { concept: start.id }))[0];
        const under = (await page.$$eval("#s-stage .sm-text u", (els) => els.map((e) => e.textContent))).join("");
        check(under.replace(/\s/g, "") === concept.quote.replace(/\s/g, ""), `the passage underlines "${under.slice(0, 80)}", not the map's quote`);
        await next();                                      // explain it back
        const off = () => page.$eval("#s-stage [data-compare]", (b) => b.disabled);
        const emptyOff = await off();
        await page.fill("#s-explain", "No value is smaller");
        const shortOff = await off();
        await page.fill("#s-explain", "No value is smaller than its parent's.");
        check(emptyOff && shortOff && !(await off()), "Compare does not wait for five words");
        await page.click("#s-stage [data-compare]");
        await page.waitForSelector("#s-compare input[data-point]", { timeout: 30000 });
        await page.waitForTimeout(600);                    // the stage's smooth scroll to the points
        await page.check("#s-stage input[data-point]");
        await step(1);
        await step(2);
        check((await page.inputValue("#s-explain")) === "No value is smaller than its parent's."
          && await page.isChecked("#s-stage input[data-point]"), "stepping back lost the explanation or its ticks");
        await page.click("#s-stage [data-save]");

        const second = await answer(true);
        const held = await text("#s-feedback .sm-feedback--held");
        check(held.includes(flat(first.reason)) && second.id !== first.id, "the first question's reason does not follow the second answer");
        await step(0);
        check(Boolean(await page.$("#s-stage .sm-option.is-right")), "step 1 still hides its right answer after the second");
        check((await order()) === laidOut, "stepping back reshuffled step 1's options");
        await step(3);

        // the explanation, read back from the tab's store through the page's console
        await openRow(page, "query");
        await page.fill("#c-cypher", "MATCH (:Student {id: 'sam'})-[:HAD]->(:Session)-[:WROTE]->(e:Explanation)-[:EXPLAINS]->(c:Concept)\n" +
          "RETURN c.id AS explained, e.text AS words, COUNT { (e)-[:COVERS]->(:Point) } AS covered");
        await page.fill("#c-params", "{}");
        await page.click("#c-run");
        await page.waitForSelector('#c-result th:text-is("explained")', { timeout: 30000 });
        const cells = await page.$$eval("#c-result tbody td", (els) => els.map((e) => e.textContent));
        if (check(cells.join("|") === `${start.id}|No value is smaller than its parent's.|1`, `the explanation read back as ${cells.join("|")}`)) {
          console.log("    #study wrote the explanation, on its session and concept, with the point ticked");
        }

        let round = await traced(start);
        // step 5, then step 1 before the trace is back (both clicks in one task): the late trace must not draw
        await step(0);
        await page.evaluate(() => {
          document.querySelector('#s-steps button[data-step="4"]').click();
          document.querySelector('#s-steps button[data-step="0"]').click();
        });
        await page.waitForTimeout(1500);
        check(Boolean(await page.$("#s-stage .sm-option")) && !(await page.$("#s-stage .sm-compare")), "a late trace drew over the step moved to");
        await step(4);
        await page.waitForSelector("#s-stage .sm-compare", { timeout: 30000 });
        // further rounds on what the trace puts first, until it rules a concept out or three have been run
        for (let n = 2; n <= 3 && round.now.verdict !== "cleared"; n++) {
          const target = round.suspect || round.now;
          // A double click: its second click lands on the question just drawn, and must not answer it. That click
          // is sent inside the page, 120 ms after an option is on it: by then the work that drew the question
          // is over (study.js drops every click until it is), and the 400 ms in which a click is taken for a
          // double click's second have not passed. page.click first waits for the option to hold still, and on
          // a slow machine that wait alone outlasted the 400 ms: the click came as an ordinary one, and rightly
          // answered. If the page itself stalls past 300 ms the click is not sent, and the round says so.
          const had = (await ask("answers", { student })).length;
          const second = await page.evaluate(() => new Promise((done) => {
            const stage = document.getElementById("s-stage");
            const seen = new MutationObserver(() => {
              if (!stage.querySelector(".sm-option:not(:disabled)")) return;
              seen.disconnect();
              const drawn = performance.now();
              setTimeout(() => {
                const after = Math.round(performance.now() - drawn), option = stage.querySelector(".sm-option:not(:disabled)");
                const sent = Boolean(option) && after < 300;
                if (sent) option.click();
                done({ after, sent });
              }, 120);
            });
            seen.observe(stage, { childList: true, subtree: true, attributes: true });
            setTimeout(() => { seen.disconnect(); done(null); }, 30000);
            stage.querySelector("[data-again]").click();
          }));
          await page.waitForTimeout(600);
          check(Boolean(second), "no question was drawn within 30 s of asking for another round");
          if (second && !second.sent) console.log(`    round ${n}: the page was busy for ${second.after} ms after drawing its question, too long for a double click's second click, so none was sent`);
          check((await ask("answers", { student })).length === had && !(await page.$("#s-stage .sm-option.is-chosen")),
            `a double click on the way to a question answered it (its second click came ${second ? second.after : "?"} ms after the question was drawn)`);
          await page.waitForSelector("#s-stage .sm-option:not(:disabled)", { timeout: 30000 });
          const opening = await text("#s-body .sm-label");
          check(opening.includes(target.name) && opening.includes(evidence(target)), `round ${n}'s first step quotes old counts: ${opening}`);
          await answer(true);
          await next();
          await next();
          await page.click("#s-stage [data-skip]");        // nothing typed: the points are shown, nothing is written
          check(!(await page.$("#s-stage [data-save]")), "skipping an explanation still has one to save");
          await next();
          await answer(true);
          round = await traced(target);
        }

        const again = await page.$("#s-stage [data-again]");
        const retry = await page.$("#s-stage [data-retry]");
        check(Boolean(retry) === (round.now.verdict === "cleared"), "the missed question is offered exactly when a concept is ruled out");
        if (round.now.verdict === "cleared") {
          if (round.suspect) check((await again.innerText()).includes(round.suspect.name), "the next suspect is not offered once the first is ruled out");
          const count = (await ask("answers", { student })).length;
          await retry.click();
          await page.waitForSelector("#s-stage .sm-option:not(:disabled)", { timeout: 30000 });
          const q = await onScreen();
          check(q.id === missed, `the retry asks ${q.id}, not the question Sam missed (${missed})`);
          // missed again: what follows must not read as ruled out, and the question can be tried once more
          await answer(false);
          await next();
          await page.waitForSelector("#s-stage [data-retry]", { timeout: 30000 });
          const still = await text("#s-body");
          check(still.includes("Still missed.") && !/Ruled out|Looks fine/i.test(still), `a wrong retry ends on: ${still.slice(0, 200)}`);
          await page.click("#s-stage [data-retry]");
          await page.waitForSelector("#s-stage .sm-option:not(:disabled)", { timeout: 30000 });
          await answer(true);
          const rows = await ask("answers", { student });
          check(rows.length === count + 2 && rows[0].question === missed, "the retried answers were not written");
          await next();
          await page.waitForSelector("#s-stage .sm-outcome", { timeout: 30000 });
          check((await text("#s-body")).includes("got it right this time") && !(await page.$("#s-stage [data-retry]")), "a right retry shows nothing of it");
          console.log(`    #study: ${round.now.name} is ruled out, the missed question was answered again`
            + `${round.suspect ? `, and the trace suspects ${round.suspect.name}` : ""}`);
        } else {
          // Two right answers since the last one against a concept rule it out, and these rounds give more.
          check(false, `after three rounds of right answers the trace says ${round.now.name} is ${round.now.verdict}, not ruled out`);
        }
      } catch (e) {
        fail(`#study did not run through: ${String((e && e.message) || e).split("\n")[0]}`);
      }

      // The study section's writes are kept in this browser (keep.js). After Relate rebuilds its store, and after
      // a reload, the tab holds the same ones; "Forget them" gives the store as built; and a log that cannot be
      // used, whole, is removed. Each load below rebuilds the store.
      let at = "";   // where the step has got to, for the line that says it did not run through
      try {
        const student = expected.params.student, built = expected.results.answers.length;
        const KEY = "studymapper:answers";
        const check = (ok, text) => { if (!ok) fail(`kept answers: ${text}`); return ok; };
        at = "before the first reload";
        // Whatever loads the page again: nothing is read until the document that comes of it is ready. The old
        // document is marked first and the wait is for one without the mark, so a read cannot land on the old one
        // as it goes, or on a new one that has not started.
        const fresh = async (act, on = page) => {
          await on.evaluate(() => { window.__before = true; });
          await act();
          await on.waitForFunction(() => !window.__before && window.__studymapper && (window.__studymapper.ready || window.__studymapper.error),
            null, { timeout: 120000 });
        };
        const ask = (name, params, on = page) => on.evaluate(([n, p]) => window.__studymapper.run(n, p), [name, params]);
        const count = async (on = page) => (await ask("answers", { student }, on)).length;
        // what the page's queries read of the answers, however late: what the trace, the scores and the map count
        const holds = async () => canon([await ask("answers", { student }), await ask("mastery", { student, asOf: 8640000000000000 })]);
        const study = async (on = page) => {
          await on.waitForFunction(() => window.__studymapper && (window.__studymapper.ready || window.__studymapper.error),
            null, { timeout: 120000 });
          await openRow(on, "study");   // by a click, unless the address it was loaded with (#study) has opened it
          await on.waitForSelector("#s-stage .sm-option", { timeout: 60000 });
        };
        const line = (on = page) => on.evaluate(() => {
          const p = document.getElementById("s-kept");
          return p.hidden ? "" : p.innerText.replace(/\s+/g, " ").trim();
        });
        const listed = () => page.$$eval("#s-log li code", (els) => els.map((e) => e.textContent));
        const stored = () => page.evaluate((k) => localStorage.getItem(k), KEY);
        const answerOne = async (on = page) => {
          await on.waitForSelector("#s-stage .sm-option:not(:disabled)", { timeout: 30000 });
          await on.waitForTimeout(450);
          await on.click("#s-stage .sm-option:not(:disabled)");
          await on.waitForSelector("#s-stage [data-next]", { timeout: 30000 });
          await on.waitForSelector("#s-log li", { state: "visible", timeout: 30000 });
        };

        const answers = await count();
        const was = { holds: await holds(), listed: await listed(), line: await line(), top: await page.textContent("#t-verdict .verdict-name") };
        check(was.line === `${answers - built} answers and 1 explanation of yours are kept in this browser. Forget them`,
          `with ${answers - built} answers and an explanation written, the line says "${was.line}"`);
        const nested = await typed(`RETURN ${"(".repeat(480)}1${")".repeat(480)} AS x`);
        if (/Relate could not go on/.test(nested)) {
          check(/has been put back/.test(nested) && (await holds()) === was.holds, `after a rebuild of the store: ${nested.replace(/\s+/g, " ").slice(0, 240)}`);
          console.log("    kept answers: put back when Relate rebuilt its store in the tab");
        } else console.log("    (this browser ran the deeply nested query, so there was no rebuild to put answers back after)");

        at = "after the reload";
        await fresh(() => page.reload());
        await study();
        check((await holds()) === was.holds, "after a reload the answers, or the scores from them, read differently");
        check((await page.textContent("#t-verdict .verdict-name")) === was.top, "the full trace counts kept answers");
        check(canon(await listed()) === canon(was.listed), `after a reload the writes listed are ${(await listed()).length}, not the ${was.listed.length} made`);
        check((await line()) === was.line, `after a reload the line says "${await line()}"`);
        await answerOne();
        check((await count()) === answers + 1 && (await line()).startsWith(`${answers - built + 1} answers`), "an answer after a reload was not written and kept");
        const log = JSON.parse(await stored());

        at = "after “Forget them”, which loads the page again";
        await fresh(() => page.click("#s-kept [data-forget]"));
        await study();
        check((await count()) === built && (await stored()) === null && !(await line()),
          `"Forget them" left ${await count()} answers of the store's ${built}, and the line "${await line()}"`);

        // what keep.js will not take from storage, without a load apiece
        at = "reading logs with keep.js";
        const read = await page.evaluate(async (good) => {
          const keep = await import("./keep.js");
          const [session, answer] = good.writes;
          const but = (writes) => JSON.stringify({ ...good, writes });
          const bad = ["{", "null", "7", JSON.stringify({ ...good, v: 2 }), but(Array(501).fill(session)),
            JSON.stringify({ ...good, course: "x".repeat(200001) }), but([{ ...session, name: "constructor" }]),
            but([{ ...session, name: "drop" }]), but([{ ...session, params: { ...session.params, startMs: "1" } }]),
            but([{ ...session, params: { ...session.params, extra: 1 } }]), but([{ name: "session", params: null }]),
            but([{ ...answer, params: { ...answer.params, question: "x'}) DETACH DELETE n //" } }])];
          return { good: Boolean(keep.read(JSON.stringify(good))), bad: bad.map((raw) => keep.read(raw) === null) };
        }, log);
        check(read.good && read.bad.every(Boolean), `keep.js reads logs as ${JSON.stringify(read)}`);

        // Pages of their own, each with its own storage, side by side to save time. `seed` runs before the page's
        // scripts; a log is put there once, so that a page loading itself again finds what keep.js left.
        // A failure on one of them says which page it was on, and the page is closed whatever happened.
        const apart = async (what, seed, arg, then) => {
          const other = await browser.newPage({ viewport: { width: 1440, height: 900 } });
          other.on("pageerror", (e) => notes.push(String(e).slice(0, 300)));
          try {
            await other.addInitScript(seed, arg);
            await other.goto(base);
            await then(other);
          } catch (e) {
            throw new Error(`on the page for ${what}: ${told(e)}`);
          } finally {
            await other.close().catch(() => {});
          }
        };
        const dropped = (what, raw, says, loads = 1) => apart(what, ([key, value]) => {
          if (!sessionStorage.getItem("seeded")) localStorage.setItem(key, value);
          sessionStorage.setItem("seeded", "yes");
        }, [KEY, raw], async (other) => {
          if (loads > 1) await other.waitForEvent("load", { timeout: 120000 });
          await study(other);
          const now = { answers: await count(other), stored: await other.evaluate((k) => localStorage.getItem(k), KEY),
            line: await line(other), button: Boolean(await other.$("#s-kept button")) };
          check(now.answers === built && now.stored === null && says.test(now.line) && !now.button, `${what}: ${JSON.stringify(now)}`);
        });
        const [session, answer] = log.writes;
        at = "on the four pages with their own storage";
        // All four are waited for, also when one has failed: none is left running under the steps after this one.
        const pages = await Promise.allSettled([
          dropped("a log that is not JSON", "{not a log", /could not be read, so they were removed\.$/),
          dropped("a log made against another copy of the course", JSON.stringify({ ...log, course: "another course" }),
            /another copy of the course, so they were removed\.$/),
          // its third write finds nothing to write to: none of it may stay, and the page loads once more
          dropped("a log that will not replay", JSON.stringify({ ...log, writes: [session, answer,
            { name: "answer", params: { ...answer.params, id: "x-1", question: "no-such-question" } }] }),
          /could not be restored, so they were removed\.$/, 2),
          // storage blocked, as in some private windows: the page works, and says answers last until a reload. With
          // `__break` set, the worker's next query comes back as one that locked the store (a rebuild in any browser).
          apart("storage that is blocked", () => {
            Object.defineProperty(window, "localStorage", { get() { throw new DOMException("blocked", "SecurityError"); } });
            const Real = window.Worker;
            window.Worker = class extends Real {
              postMessage(message) {
                if (!window.__break || !message.cypher) { super.postMessage(message); return; }
                window.__break = false;
                setTimeout(() => this.onmessage({ data: { id: message.id, broke: "A fault put in by the check" } }));
              }
            };
          }, null, async (shut) => {
            await study(shut);
            const quiet = await line(shut);
            await answerOne(shut);
            const after = { answers: await count(shut), line: await line(shut), button: Boolean(await shut.$("#s-kept button")) };
            check(after.answers === built + 1 && quiet === after.line && /last until a reload\.$/.test(after.line) && !after.button,
              `with storage blocked: "${quiet}", then ${JSON.stringify(after)}`);
            if (!shut.workers().length) return;        // ?engine=page: no worker, so no rebuild
            const why = await shut.evaluate((s) => {
              window.__break = true;
              return window.__studymapper.run("answers", { student: s }).then(() => "", (e) => e.message);
            }, student);
            const back = await count(shut);
            for (const act of ["[data-next]", "[data-next]", "[data-skip]", "[data-next]"]) await shut.click(`#s-stage ${act}`);
            await answerOne(shut);
            const then = { answers: await count(shut), listed: await shut.$$eval("#s-log li code", (els) => els.filter((e) => e.textContent.startsWith("(:Attempt")).length) };
            check(/has been put back/.test(why) && back === built + 1 && then.answers === built + 2 && then.listed === 2,
              `after a rebuild: "${why}", ${back} answers, then ${JSON.stringify(then)} of the store's ${built} and two more`);
          }),
        ]);
        const broken = pages.filter((p) => p.status === "rejected");
        if (broken.length) throw new Error(broken.map((p) => String((p.reason && p.reason.message) || p.reason)).join("; and "));
        console.log("    kept answers: there after a reload, forgotten on request, dropped when unusable, and left out where storage is blocked");
      } catch (e) {
        fail(`kept answers did not run through, ${at}: ${told(e)}`);
      }
      await page.bringToFront();   // the pages with their own storage are gone

      // The benchmark card also shows the second student model, the result that flatters the trace least, with
      // the figures of the file the page reads. The card's row may be closed until its address is opened.
      try {
        await page.evaluate(() => { location.hash = "checks"; });
        await page.waitForSelector("#checks-bench table", { state: "visible", timeout: 30000 });
        const second = (await page.evaluate(async () => (await fetch("data/benchmark/results.json")).json())).secondModel;
        const pair = (run) => [run.methods.trace.found.count, run.methods.mostMistakesByMisunderstanding.found.count];
        const [walk, count] = pair(second.main), [held, heldCount] = pair(second.heldBack);
        const way = walk < count ? "fewer gaps than" : walk > count ? "more gaps than" : "as many gaps as";
        const wanted = `On ${second.main.students} students from a second model, written by a different AI coding tool from a brief that held only `
          + `the course data and the task, the trace found ${way} the count of misunderstandings (${walk} against ${count}; ${held} against ${heldCount} on a held-back seed).`;
        const shown = (await page.innerText("#checks-bench")).replace(/\s+/g, " ");
        if (!shown.includes(wanted)) fail(`#checks: the second student model's result is not shown with the file's figures (${walk} against ${count}; ${held} against ${heldCount})`);
        else console.log(`    #checks: the second student model's result is on the card, ${walk} against ${count} and ${held} against ${heldCount}, as in the file`);
      } catch (e) {
        fail(`#checks: the second student model's result did not show: ${String((e && e.message) || e).split("\n")[0]}`);
      }

      // Find your own gap. The first topic on offer is picked, and the questions are answered as a student who
      // lacks exactly one concept in its reach would: wrong on that concept and on whatever needs it, right on the
      // rest. The result must name that concept, having asked fewer questions than there are concepts in reach;
      // the focus must go to the feedback and then to the next question; and the tab's store must hold the
      // visitor's answers, as a student of their own and not as Sam's.
      await page.evaluate(() => { location.hash = "you"; });
      try {
        const ask = (name, params) => page.evaluate(([n, p]) => window.__studymapper.run(n, p), [name, params]);
        const check = (ok, text) => { if (!ok) fail(`#you: ${text}`); return ok; };
        const flat = (value) => value.replace(/\s+/g, " ").trim();
        // With the study loop: one answer is given there first, so this browser keeps an answer of Sam's while the
        // visitor's search runs. The search must count only the visitor's own; after a reload the kept answer must
        // be back and the visitor's gone, as the section says they will be. The study loop's row may be closed
        // until its address is opened.
        await page.evaluate(() => { location.hash = "study"; });
        await page.waitForSelector("#s-stage .sm-option:not(:disabled)", { state: "visible", timeout: 30000 });
        await page.waitForTimeout(450);
        await page.click("#s-stage .sm-option:not(:disabled)");
        await page.waitForSelector("#s-stage [data-next]", { timeout: 30000 });
        const sams = (await ask("answers", { student: expected.params.student })).length;
        check(sams === expected.results.answers.length + 1, `before the search Sam has ${sams} answers, not the store's and one kept`);
        await page.evaluate(() => { location.hash = "you"; });
        await page.waitForSelector("#y-stage .fg-topics [data-topic]", { timeout: 30000 });
        const offered = await page.$$eval("#y-stage .fg-topics [data-topic]", (els) => els.length);
        check(offered >= 6 && offered <= 8, `${offered} topics are offered, not six to eight`);
        const target = await page.getAttribute("#y-stage .fg-topics [data-topic]", "data-topic");
        // the topic's reach, and what needs what in it, from the map's links in use
        const needs = new Map();
        for (const l of (await ask("map", {}))[0].links) if (l.status === "active") needs.set(l.from, [...(needs.get(l.from) || []), l.to]);
        const hops = new Map([[target, 0]]);
        for (let edge = [target], d = 1; d <= 4; d++) {
          const next = [];
          for (const c of edge) for (const n of needs.get(c) || []) if (!hops.has(n)) { hops.set(n, d); next.push(n); }
          edge = next;
        }
        const under = (c) => {             // c, and everything in reach that c needs
          const seen = new Set([c]);
          for (const list = [c]; list.length;) for (const n of needs.get(list.pop()) || []) if (hops.has(n) && !seen.has(n)) { seen.add(n); list.push(n); }
          return seen;
        };
        const far = Math.max(...hops.values());
        const gap = [...hops].filter(([, d]) => d === far).map(([id]) => id).sort()[0];   // the farthest back, first by id
        const said = flat(await page.innerText(`#y-stage [data-topic="${target}"] em`));
        check(said === `rests on ${hops.size - 1} earlier ideas`, `the topic says “${said}”, and the map's links give ${hops.size - 1}`);

        await page.click(`#y-stage [data-topic="${target}"]`);
        let asked = 0;
        for (; asked <= hops.size; asked++) {
          await page.waitForSelector("#y-stage .sm-option[data-option]:not(:disabled), #y-result", { timeout: 30000 });
          if (await page.$("#y-result")) break;
          check(await page.evaluate(() => document.activeElement.classList.contains("stem")), "the focus is not on the question as it arrives");
          const id = await page.getAttribute("#y-stage .sm-option[data-option]", "data-option");
          const q = (await ask("question", { question: id.replace(/-[a-z]+$/, "") }))[0];
          const right = !under(q.concept).has(gap);
          const before = Number(flat(await page.innerText("#y-state")).match(/(\d+) still possible/)[1]);
          await page.waitForTimeout(450);                 // the quiz takes no press within 400 ms of a redraw
          await page.click(`#y-stage button[data-option="${q.options.find((o) => o.correct === right).id}"]`);
          await page.waitForSelector("#y-stage [data-next]", { timeout: 30000 });
          check(await page.evaluate(() => document.activeElement.classList.contains("sm-feedback")),"the focus is not on the feedback after an answer");
          const after = Number(flat(await page.innerText("#y-state")).match(/(\d+) still possible/)[1]);
          // a right answer rules out its own concept at least; a wrong one keeps its concept among the possible
          check(right ? after < before : after <= before && after >= 1, `a ${right ? "right" : "wrong"} answer on ${q.concept} left ${after} possible of ${before}`);
          check(Boolean(await page.$("#y-side details.fg-query .sm-cypher")), "the query that picked the question is not shown");
          // Nothing of the answered question is cut: the frame does not scroll it, and the question, the options,
          // the feedback and the way on are all between the page's bar and the foot of the screen.
          await page.waitForTimeout(600);                 // the page may be gliding the stage into view
          const seen = await page.evaluate(() => {
            const stage = document.getElementById("y-stage"), body = document.getElementById("y-body");
            const top = body.firstElementChild.getBoundingClientRect().top, foot = body.querySelector("[data-next]").getBoundingClientRect().bottom;
            return { scrolled: stage.scrollTop, hidden: stage.scrollHeight - stage.clientHeight, top: Math.round(top), foot: Math.round(foot),
              bar: Math.round(document.querySelector("header.nav").getBoundingClientRect().bottom), screen: innerHeight };
          });
          check(seen.scrolled === 0 && seen.hidden <= 1 && seen.top >= seen.bar && seen.foot <= seen.screen,
            `after an answer on ${q.concept} the question is not all in view: ${JSON.stringify(seen)}`);
          await page.click("#y-stage [data-next]");
        }
        await page.waitForSelector("#y-result", { timeout: 30000 });
        check(await page.evaluate(() => document.activeElement.id === "y-result"), "the focus is not on the result as it arrives");
        const named = flat(await page.innerText("#y-gap"));
        const wanted = (await ask("concept", { concept: gap }))[0].name;
        const student = await page.getAttribute("#y-stage", "data-student");
        const rows = await ask("answers", { student });
        const found = await ask("find_gap_result", { student, target });
        check(/^you-[a-z0-9]{8}$/.test(student || ""), `the visitor's id is ${student}`);
        check(rows.length === asked && rows.every((r) => r.session === `${student}-visit` && Number.isInteger(r.atMs)),
          `${asked} questions were answered, and the store holds ${rows.length} answers of ${student}`);
        check((await ask("answers", { student: expected.params.student })).length === sams, "an answer was written as Sam's");
        check(found.length > 0 && found[0].id === gap && found[0].asked === asked, `find_gap_result says ${JSON.stringify(found[0] || null).slice(0, 160)}`);
        check((await page.$$eval("#y-stage .sm-chain .sm-quote blockquote", (els) => els.length)) === far, `the chain does not quote the book on each of its ${far} links`);
        check(flat(await page.innerText("#y-count")).startsWith(`Asked ${asked} of ${hops.size}`), "the result does not say how many were asked of how many");
        // Beside a named gap the panel says what the query's rows say is left: the ideas it names and any under
        // them that no question is left on. Never "0 still possible" next to the gap.
        const left = found.length ? found.length + found[0].open : 0;
        const line = flat(await page.innerText("#y-state")), last = flat(await page.innerText("#y-side .fg-log li:last-child"));
        check(line.includes(`${left} left`) && !/still possible/.test(line) && last.endsWith(`then ${left}`) && left >= 1,
          `beside the result the panel says “${line}” and its last answer “${last}”, and the query's rows leave ${left}`);
        check((await page.$$eval("#y-side .fg-mark.is-gap", (els) => els.length)) === found.length, "the marks do not show the named gap");
        if (check(named === wanted && asked < hops.size, `the result names ${named} after ${asked} questions; the student lacked ${wanted}, with ${hops.size} concepts in reach`)) {
          console.log(`    #you: a student lacking ${wanted} was found in ${asked} questions, with ${hops.size} concepts in reach, and the store holds the ${rows.length} answers as ${student}`);
        }
        await page.reload();
        await page.waitForFunction(() => window.__studymapper && (window.__studymapper.ready || window.__studymapper.error), null, { timeout: 120000 });
        await page.evaluate(() => { location.hash = "you"; });
        await page.waitForSelector("#y-stage .fg-topics [data-topic]", { timeout: 60000 });
        const kept = (await ask("answers", { student: expected.params.student })).length;
        const gone = (await ask("answers", { student })).length;
        const rest = (await ask("find_gap_next", { student, target })).length + (await ask("find_gap_result", { student, target })).length;
        if (check(kept === sams && gone === 0 && rest === 0 && !(await page.getAttribute("#y-stage", "data-student")),
          `after a reload: ${kept} answers of Sam's (${sams} before it), ${gone} of the visitor's, ${rest} rows from the two queries for the visitor`)) {
          console.log(`    #you beside the study loop: after a reload Sam's kept answer is back (${kept} answers), and the visitor's ${rows.length} are gone`);
        }
      } catch (e) {
        fail(`#you did not run through: ${String((e && e.message) || e).split("\n")[0]}`);
      }

      // The end of "Find your own gap" leads with what to do. Every answer wrong on the first topic ends on a
      // named gap. As the result arrives, its name, its one sentence of what it is and the way to its passage are
      // in view without the stage scrolling, and come before the chain. The chain shows names only; the book's
      // words on each link are in one disclosure, closed, and open with one click. "Asked n of m" is the count
      // alone. "Start again" is the quiet button and comes last.
      try {
        const ask = (name, params) => page.evaluate(([n, p]) => window.__studymapper.run(n, p), [name, params]);
        const check = (ok, text) => { if (!ok) fail(`#you, the result: ${text}`); return ok; };
        await page.evaluate(() => { location.hash = "you"; });
        if (await page.$("#y-result")) await page.click("#y-stage [data-again]");
        await page.waitForSelector("#y-stage .fg-topics [data-topic]", { timeout: 30000 });
        await page.waitForTimeout(450);
        const target = await page.getAttribute("#y-stage .fg-topics [data-topic]", "data-topic");
        await page.click(`#y-stage [data-topic="${target}"]`);
        for (let i = 0; i < 40; i++) {
          await page.waitForSelector("#y-stage .sm-option[data-option]:not(:disabled), #y-result", { timeout: 30000 });
          if (await page.$("#y-result")) break;
          const id = await page.getAttribute("#y-stage .sm-option[data-option]", "data-option");
          const q = (await ask("question", { question: id.replace(/-[a-z]+$/, "") }))[0];
          await page.waitForTimeout(450);
          await page.click(`#y-stage button[data-option="${q.options.find((o) => !o.correct).id}"]`);
          await page.waitForSelector("#y-stage [data-next]", { timeout: 30000 });
          await page.click("#y-stage [data-next]");
        }
        await page.waitForSelector("#y-result", { timeout: 30000 });
        await page.waitForTimeout(700);                   // the page may be gliding the result into view
        const student = await page.getAttribute("#y-stage", "data-student");
        const found = await ask("find_gap_result", { student, target });
        const seen = await page.evaluate(() => {
          const stage = document.getElementById("y-stage"), s = stage.getBoundingClientRect();
          const top = Math.max(s.top, document.querySelector("header.nav").getBoundingClientRect().bottom);
          const bottom = Math.min(s.bottom, innerHeight);
          const parts = ["#y-result", ".fg-def", ".fg-read > summary", ".fg-path", ".fg-words", ".sm-next [data-again]"]
            .map((sel) => document.querySelector(`#y-body ${sel}`));
          const box = (el) => el && el.getBoundingClientRect();
          const inView = (el) => Boolean(el) && box(el).top >= top - 0.5 && box(el).bottom <= bottom + 0.5;
          const words = parts[4], again = parts[5], buttons = [...document.querySelectorAll("#y-body button, #y-body summary")];
          return {
            missing: parts.map((el, i) => (el ? "" : String(i))).join(""),
            inOrder: parts.every((el, i) => !el || i === 0 || Boolean(parts[i - 1] && parts[i - 1].compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)),
            lead: parts.slice(0, 3).map(inView), scrolled: stage.scrollTop,
            count: document.getElementById("y-count").textContent.replace(/\s+/g, " ").trim(),
            pathQuotes: parts[3] ? parts[3].querySelectorAll("blockquote").length : -1,
            closed: Boolean(words) && !words.open, label: words ? words.querySelector("summary").textContent.trim() : "",
            quotes: words ? words.querySelectorAll(".sm-chain .sm-quote blockquote").length : 0,
            quiet: Boolean(again) && again.classList.contains("sm-btn--quiet"), last: buttons[buttons.length - 1] === again,
            main: Boolean(parts[2]) && parts[2].classList.contains("sm-btn") && !parts[2].classList.contains("sm-btn--quiet"),
          };
        });
        const links = found.length ? found[0].links.length : 0;
        check(!seen.missing && seen.inOrder, `the result is not name, what it is, the way to read it, the chain, the book's words, then "Start again" (missing: ${seen.missing || "none"})`);
        check(seen.lead.every(Boolean) && seen.scrolled === 0, `as the result arrives, the name, what it is and the way to read it are not all in view: ${JSON.stringify(seen.lead)}, the stage scrolled ${seen.scrolled}`);
        check(/^Asked \d+ of \d+$/.test(seen.count), `the count says “${seen.count}”, not the count alone`);
        check(seen.pathQuotes === 0 && seen.closed && seen.label === "The book's words on each link" && links > 0 && seen.quotes === links,
          `the chain's quotations are not in one closed disclosure labelled as asked: ${JSON.stringify(seen)}, ${links} links`);
        check(seen.main && seen.quiet && seen.last, `the reading is not the main button, or "Start again" is not the quiet one and last: ${JSON.stringify(seen)}`);
        await page.click("#y-body .fg-words > summary");
        const shown = await page.$$eval("#y-body .fg-words .sm-chain blockquote", (els) => els.filter((el) => el.getClientRects().length > 0).length);
        if (check(shown === links, `one click shows ${shown} of the ${links} quotations`)) {
          console.log(`    #you, the result: ${found[0].name} with what it is and the way to read it in view, then the chain of ${links} links; one click shows the book's words on each`);
        }
        await page.click("#y-stage [data-again]");
      } catch (e) {
        fail(`#you, the result did not run through: ${String((e && e.message) || e).split("\n")[0]}`);
      }

      // Leave an unfamiliar question on a phone, pick a different topic and double-click its last option.
      const quizViewport = page.viewportSize();
      try {
        await page.setViewportSize({ width: 390, height: 844 });
        const topics = page.locator("#y-stage .fg-topics button[data-topic]");
        const choices = await topics.evaluateAll((buttons) => buttons.map((b) => ({
          id: b.dataset.topic, name: b.querySelector("span").innerText,
          label: b.innerText.replace(/\s+/g, " ").trim(), count: b.querySelector("em").innerText.match(/\b\d+\b/)[0],
        })));
        if (choices.length !== 8) throw Error("expected eight topic buttons, found " + choices.length);
        for (const { label, count } of choices) {
          const copies = label.match(/\b\d+\b/g).filter((n) => n === count).length;
          const named = page.getByRole("button", { name: label, exact: true });
          if (copies !== 1 || await named.count() !== 1) throw Error("the count must appear once in the visible and accessible name of " + label);
        }
        await page.waitForTimeout(450);   // a deliberate press after the preceding action redrew the stage
        await topics.nth(0).click();
        const change = page.getByRole("button", { name: "Choose another topic", exact: true });
        await change.waitFor();
        const firstStudent = await page.getAttribute("#y-stage", "data-student");
        await page.waitForTimeout(450);
        await change.click();
        const back = await topics.evaluateAll((buttons) => buttons.map((b) => b.dataset.topic));
        const focused = await page.evaluate(() => document.activeElement.matches('#y-stage [data-topic="?"]'));
        if (!focused || canon(back) !== canon(choices.map((t) => t.id))) throw Error("returning must restore all eight topics and focus Pick one for me");

        await page.waitForTimeout(450);
        await topics.nth(1).click();
        const last = page.locator("#y-stage button[data-option]").last();
        await last.waitFor();
        const student = await page.getAttribute("#y-stage", "data-student");
        await page.waitForTimeout(450);
        await last.dblclick();
        await page.waitForSelector("#y-stage [data-next]");
        const answers = (id) => page.evaluate((s) => window.__studymapper.run("answers", { student: s }), id);
        if ((await page.innerText("#y-side h3")) !== choices[1].name || student === firstStudent ||
            (await answers(firstStudent)).length !== 0 || (await answers(student)).length !== 1 ||
            !(await page.$("#y-feedback .sm-feedback"))) throw Error("the double click must leave one answer and its feedback on the new topic");
        console.log("    #you: all eight topics give their counts once; switching before answering restores focus, and a double click records one answer on the new topic");
      } catch (e) {
        fail("changing quiz topics: " + told(e));
      } finally {
        await page.setViewportSize(quizViewport);
      }

      // Press `first` on the quiz's stage; once `then` is there, press it too, inside the pause, as a double click
      // would. If the page itself stalls past 300 ms the second press is not sent, and the log says so.
      const pressTwice = async (first, then, what) => {
        const second = await page.evaluate(([a, b]) => new Promise((done) => {
          const stage = document.getElementById("y-stage");
          const seen = new MutationObserver(() => {
            if (!stage.querySelector(b)) return;
            seen.disconnect();
            const drawn = performance.now();
            setTimeout(() => {
              const after = Math.round(performance.now() - drawn), target = stage.querySelector(b);
              const sent = Boolean(target) && after < 300;
              if (sent) target.click();
              done({ after, sent });
            }, 120);
          });
          seen.observe(stage, { childList: true, subtree: true, attributes: true });
          setTimeout(() => { seen.disconnect(); done(null); }, 30000);
          stage.querySelector(a).click();
        }), [first, then]);
        await page.waitForTimeout(600);
        if (!second) fail(`#you, a double click: nothing was drawn within 30 s of ${what}`);
        if (second && !second.sent) console.log(`    #you: the page was busy for ${second.after} ms after ${what}, so no second click was sent`);
        return second ? second.after : "?";
      };

      // A double click that redraws the stage lands its second click on what was just drawn, and nothing must come
      // of it. As in the study loop, that click is sent inside the page, 120 ms after the redraw: on an option after
      // a topic and after "Next question", and on a topic after "Start again" on a result.
      try {
        const ask = (name, params) => page.evaluate(([n, p]) => window.__studymapper.run(n, p), [name, params]);
        const check = (ok, text) => { if (!ok) fail(`#you, a double click: ${text}`); return ok; };
        await page.evaluate(() => { location.hash = "you"; });
        // the step before may leave a question answered: "Choose another topic" goes back to the topics
        if (!(await page.$("#y-stage .fg-topics"))) { await page.waitForTimeout(450); await page.click("#y-stage [data-again]"); }
        await page.waitForSelector("#y-stage .fg-topics [data-topic]", { timeout: 30000 });
        await page.waitForTimeout(450);
        const option = ".sm-option[data-option]:not(:disabled)";
        const written = async () => (await ask("answers", { student: await page.getAttribute("#y-stage", "data-student") })).length;
        const wrong = async () => {
          const id = await page.getAttribute(`#y-stage ${option}`, "data-option");
          const q = (await ask("question", { question: id.replace(/-[a-z]+$/, "") }))[0];
          await page.click(`#y-stage button[data-option="${q.options.find((o) => !o.correct).id}"]`);
          await page.waitForSelector("#y-stage [data-next]", { timeout: 30000 });
        };
        let after = await pressTwice(".fg-topics [data-topic]", option, "picking a topic");
        check((await written()) === 0 && !(await page.$("#y-stage .sm-option.is-chosen")), `on a topic, it answered the question (${after} ms after it was drawn)`);
        await wrong();
        after = await pressTwice("[data-next]", option, "“Next question”");
        check((await written()) === 1 && !(await page.$("#y-stage .sm-option.is-chosen")), `on “Next question”, it answered the question (${after} ms after it was drawn)`);
        for (let i = 0; i < 40 && !(await page.$("#y-result")); i++) {
          await wrong();
          await page.click("#y-stage [data-next]");
          await page.waitForSelector(`#y-stage ${option}, #y-result`, { timeout: 30000 });
          await page.waitForTimeout(450);
        }
        after = await pressTwice("[data-again]", ".fg-topics [data-topic]", "“Start again”");
        check(Boolean(await page.$("#y-stage .fg-topics")) && !(await page.getAttribute("#y-stage", "data-student")),
          `on “Start again”, it picked a topic (${after} ms after the topics were drawn)`);
        console.log("    #you: a second click inside the pause answered no question and picked no topic");
      } catch (e) {
        fail(`#you, a double click did not run through: ${String((e && e.message) || e).split("\n")[0]}`);
      }

      // "Check this idea". Every answer wrong on the first topic names a gap, and the result offers one fresh question
      // on it, second to the reading and again at the passage's end, in view on a desktop and on a phone. The answer
      // is written like any other and the page goes where the two queries' rows point: wrong, the same gap with the
      // count one higher; right, the feedback says where the answers stop now and how many are left, ideas open
      // again where a wrong answer stands further up, and with none left standing the search can end at "No gap
      // shown". With all three of a concept's questions answered no check is offered.
      try {
        const ask = (name, params) => page.evaluate(([n, p]) => window.__studymapper.run(n, p), [name, params]);
        const check = (ok, text) => { if (!ok) fail(`#you, the check: ${text}`); return ok; };
        const flat = async (sel) => ((await page.$(sel)) ? (await page.innerText(sel)).replace(/\s+/g, " ").trim() : "");
        const option = ".sm-option[data-option]:not(:disabled)";
        await page.evaluate(() => { location.hash = "you"; });
        await page.waitForSelector("#y-stage .fg-topics [data-topic]", { timeout: 30000 });
        const target = await page.getAttribute("#y-stage .fg-topics [data-topic]", "data-topic");
        const student = () => page.getAttribute("#y-stage", "data-student");
        const answers = async () => ask("answers", { student: await student() });
        const queries = async () => {
          const params = { student: await student(), target };
          const next = await ask("find_gap_next", params), result = await ask("find_gap_result", params);
          return { next, result, left: (next.length ? next[0].open : result.length ? result[0].open : 0) + result.length };
        };
        const press = async (sel) => { await page.waitForTimeout(450); await page.click(sel); };
        const asking = () => page.waitForSelector(`#y-stage ${option}`, { timeout: 30000 });
        const shown = async () => {
          const id = await page.getAttribute(`#y-stage ${option}`, "data-option");
          return (await ask("question", { question: id.replace(/-[a-z]+$/, "") }))[0];
        };
        const answer = async (right) => {
          await asking();
          const q = await shown();
          await press(`#y-stage button[data-option="${q.options.find((o) => o.correct === right).id}"]`);
          await page.waitForSelector("#y-stage [data-next]", { timeout: 30000 });
        };
        const next = async () => {
          await press("#y-stage [data-next]");
          await page.waitForSelector(`#y-stage ${option}, #y-result`, { timeout: 30000 });
        };
        const toResult = async (right) => { for (let i = 0; i < 40 && !(await page.$("#y-result")); i++) { await answer(right); await next(); } };
        const begin = async () => {
          if (await page.$("#y-result")) await press("#y-stage [data-again]");
          await press(`#y-stage [data-topic="${target}"]`);
          await asking();
        };
        // the name, what it is, the reading and the check, all on the screen with nothing scrolled inside the stage
        const inView = async (size) => {
          await page.waitForTimeout(700);                   // the page may be gliding the result into view
          const seen = await page.evaluate(() => {
            const stage = document.getElementById("y-stage"), bar = document.querySelector("header.nav").getBoundingClientRect().bottom;
            const parts = ["#y-result", ".fg-def", ".fg-read > summary", ".fg-check"].map((s) => document.querySelector(`#y-body ${s}`));
            return { scrolled: stage.scrollTop, parts: parts.map((el) => Boolean(el) && el.getBoundingClientRect().top >= bar - 0.5
              && el.getBoundingClientRect().bottom <= Math.min(innerHeight, stage.getBoundingClientRect().bottom) + 0.5) };
          });
          check(seen.scrolled === 0 && seen.parts.every(Boolean), `at ${size} the name, what it is, the reading and the check are not all in view: ${JSON.stringify(seen)}`);
        };

        await begin();
        await toResult(false);
        await inView("1440 by 900");
        const first = (await queries()).result[0];
        const order = await page.evaluate(() => {
          const read = document.querySelector("#y-body .fg-read > summary"), beside = document.querySelector("#y-body .fg-check");
          const end = document.querySelector("#y-body .fg-read > button[data-check]");
          return { after: Boolean(read.compareDocumentPosition(beside) & Node.DOCUMENT_POSITION_FOLLOWING),
            quiet: beside.classList.contains("sm-btn--quiet") && !read.classList.contains("sm-btn--quiet"),
            words: [beside, end].map((b) => b && b.textContent.trim()) };
        });
        check(order.after && order.quiet && order.words.every((w) => w === "Check this idea"), `the check is not the second, quieter button: ${JSON.stringify(order)}`);
        await page.click("#y-body .fg-read > summary");
        check(await page.isVisible("#y-body .fg-read > button[data-check]") && await page.isVisible("#y-body .fg-check"),
          "with the reading open the check is not offered at the end of the passage as well");

        // a double click on the check: its second click lands on the question drawn, and must not answer it
        const before = await answers();
        const after = await pressTwice("[data-check]", ".sm-option[data-option]:not(:disabled)", "“Check this idea”");
        check((await answers()).length === before.length && !(await page.$("#y-stage .sm-option.is-chosen")), `a double click on it answered the question (${after} ms after it was drawn)`);
        const q = await shown();
        check(q.concept === first.id && !before.some((a) => a.question === q.id), `the check asks ${q.id}, not a fresh question on ${first.id}`);
        check((await flat("#y-body > .sm-label")) === `A fresh question on ${first.name}, after the reading.`, `its label says “${await flat("#y-body > .sm-label")}”`);
        const side = await flat("#y-side");
        check(side.includes("Asked to see whether your answers still stop at this idea.") && !/rules out/.test(side.split("How it works")[0]),
          "beside it the panel does not say why it is asked, or still counts what a right answer rules out");

        await answer(false);
        let now = await queries();
        check((await answers()).length === before.length + 1, "the check's answer was not written");
        check((await flat("#y-feedback .sm-feedback p")) === `Not this one. ${first.name} is marked as missed. ${now.left} left.`
          && (await flat("#y-stage [data-next]")) === "See the result", `after a wrong check: “${await flat("#y-feedback .sm-feedback p")}”`);
        await page.setViewportSize({ width: 390, height: 844 });
        await next();
        await inView("390 by 844");
        await page.setViewportSize({ width: 1440, height: 900 });
        check(now.result[0].id === first.id && (await flat("#y-gap")) === first.name
          && (await flat("#y-count")) === `Asked ${before.length + 1} of ${first.reach}`, `after a wrong check the result says ${await flat("#y-gap")}, “${await flat("#y-count")}”`);
        // the third and last question on it, wrong again: then no check is left to offer
        await press("#y-body .fg-check");
        await answer(false);
        await next();
        check(!(await page.$("#y-body [data-check]")) && (await flat("#y-gap")) === first.name, "with all three questions answered a check is still offered");

        // checks answered right, until one opens ideas again
        await begin();
        await toResult(false);
        let opened = 0;
        for (let i = 0; i < 12 && !opened && (await page.$("#y-body .fg-check")); i++) {
          const gap = (await queries()).result[0], had = Number((await flat("#y-state")).match(/(\d+) left/)[1]);
          await press("#y-body .fg-check");
          await answer(true);
          now = await queries();
          const says = `Right. ${gap.name} is ruled out now. ${now.result.length ? `Your answers now stop at ${now.result[0].name}.` : "No wrong answer still stands."} ${now.left ? `${now.left} left.` : "Nothing is left."}`;
          check((await flat("#y-feedback .sm-feedback p")) === says, `after a right check: “${await flat("#y-feedback .sm-feedback p")}”, and the rows give “${says}”`);
          check((await flat("#y-side .fg-log li:last-child")).endsWith(`then ${now.left}`) && (await page.$$eval("#y-side .fg-mark.is-open", (els) => els.length)) === now.left,
            "after a right check the log or the marks do not follow the rows");
          check((await flat("#y-stage [data-next]")) === (now.next.length ? "Next question" : "See the result"), "after a right check the way on does not follow the rows");
          if (now.left > had) opened = now.left;
          await next();
          if (opened) {
            await toResult(false);
            const end = (await queries()).result;
            check(end.length > 0 && (await flat("#y-gap")) === end[0].name, `the search carried on and ended at ${await flat("#y-gap")}`);
          }
        }
        check(opened > 0, "no right check opened ideas again");

        // one wrong answer and the rest right, then its check right: nothing wrong stands, and the end says so truly
        await begin();
        await answer(false);
        await next();
        await toResult(true);
        const missed = (await queries()).result[0];
        await press("#y-body .fg-check");
        await answer(true);
        now = await queries();
        check(now.result.length === 0 && (await flat("#y-feedback .sm-feedback p")) === `Right. ${missed.name} is ruled out now. No wrong answer still stands. ${now.left ? `${now.left} left.` : "Nothing is left."}`,
          `after the only wrong answer is checked right: “${await flat("#y-feedback .sm-feedback p")}”`);
        await next();
        await toResult(true);
        const ending = await flat("#y-body .fg-def");
        check(ending.startsWith(`You missed ${missed.name} at first and answered it right after the reading, and your latest answers rule out all `)
          && ending.endsWith("since a right answer can be a lucky guess."), `the end says “${ending}”`);
        await press("#y-stage [data-again]");
        console.log(`    #you, the check: a fresh question on ${first.name}; wrong keeps it, right moves where the answers stop and opens ${opened} ideas; "No gap shown" says what was missed`);
      } catch (e) {
        fail(`#you, the check did not run through: ${String((e && e.message) || e).split("\n")[0]}`);
      }
      if (notes.length) fail(notes.join("\n      "));
    } catch (e) {
      failed = true;
      broke = true;
      console.log(`${label}: FAILED TO RUN: ${String((e && e.message) || e).split("\n")[0]}`);
    } finally {
      // No retry: a retry would hide a real crash. Say what the browser did instead.
      if (broke || fails > before) {
        await new Promise((r) => setTimeout(r, 2000));   // a crash or disconnect may still be on its way
        console.log(`    what the browser did: ${died.size ? [...died].join(", ") : "no crash, close or disconnect was reported"}`);
        for (const event of events) console.log(`      ${event}`);
      }
      if (browser) await browser.close();
    }
  }
  if (!live) server.close();
  process.exitCode = failed ? 1 : 0;
})();
