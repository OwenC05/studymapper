// Does StudyMapper's study view (studymapper/assistant_ui/study.html) work as an MCP App in a real browser?
//
// Usage: node tools/check_mcp_app.cjs <node_modules dir> [pictures dir] [--results FILE] [--channel NAME]
//
// <node_modules dir> holds playwright (1.65.2, as CI pins it); it is not in the repo. The browser is the installed
// Edge (--channel msedge, the default), or another Playwright channel. The results are real: the script runs the
// scripted rehearsal (python -m studymapper rehearse's own code, through `uv run --locked`) against a temporary
// copy of store/example and keeps every tool's full result, unless --results names a file it kept before.
//
// It serves tools/mcp_app_host.html, a stand-in host, and the view with a host's strict Content-Security-Policy,
// on 127.0.0.1. The stand-in loads the view in a sandboxed iframe, answers ui/initialize with a light or dark
// hostContext, sends each result, and records what the view says. The checks: the view starts as the
// specification says and sends only its methods; it reports its height and the frame follows; a question card at
// 640 px is under 360 px tall; a click on B sends "B" to the chat with ui/message, marks B and disables the
// buttons, then says what to do whether the host sent B, put it in the message box or dropped it, never that it
// was sent; a press on a button that came under a still pointer sends nothing and takes no focus, while one after
// the mouse moves onto it sends; a refused message says "Type B in the chat."; a letter key chooses too, but only
// while a button has the focus; a wrong answer shows only
// "Wrong" with the rest closed, then the next question; the gap draws the chain from the topic back to Heap
// property with a quote on each link, and "Teach me this" sends its sentence; progress shows the search and what
// the graph says now; every card ends with the result's first line; what the view cannot read is shown as plain
// text; it answers ping and ui/resource-teardown with {}; nothing is wider than 380 px; and the browser asks for
// nothing but the two pages. Exits 1 on any failed check, page error or console error.
//
// With [pictures dir], it saves eight pictures there: each of a question (the dark one after a refused click), a
// wrong answer with the next question, the gap and progress, once light and once dark, at 640 and 380 px.
"use strict";
const http = require("node:http");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawnSync } = require("node:child_process");

const argv = process.argv.slice(2);
function option(name) {
  const at = argv.indexOf(name);
  if (at < 0) return null;
  const value = argv[at + 1];
  argv.splice(at, 2);
  return value;
}
const resultsFile = option("--results");
const channel = option("--channel") || "msedge";
const serverDir = option("--server");  // another clone whose server to run, such as the server builder's branch
const [modulesDir, picturesDir] = argv;
if (!modulesDir) {
  console.error("Usage: node tools/check_mcp_app.cjs <node_modules dir> [pictures dir] [--results FILE] [--channel NAME]");
  process.exit(2);
}
const pw = require(path.resolve(modulesDir, "playwright"));
const REPO = path.resolve(__dirname, "..");
const VIEW = path.join(REPO, "studymapper", "assistant_ui", "study.html");
const HOST = path.join(__dirname, "mcp_app_host.html");
// What a strict host allows a view: its own inline script and style, and nothing from anywhere.
const CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; " +
  "font-src data:; connect-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'";
const VIEW_METHODS = ["ui/initialize", "ui/notifications/initialized", "ui/notifications/size-changed", "ui/message"];

// ---- the results: the rehearsal's own calls, recorded in full ----
const RECORD = `
import io, json, sys
from contextlib import redirect_stdout
sys.path.insert(0, sys.argv[1])
import studymapper.rehearse as r
calls = []
call = r.Client.call
def recorded(self, tool, arguments=None):
    failed, text = call(self, tool, arguments)
    calls.append({"tool": tool, "arguments": arguments or {}, "isError": failed, "text": text})
    return failed, text
r.Client.call = recorded
UI = {"extensions": {"io.modelcontextprotocol/ui": {"mimeTypes": ["text/html;profile=mcp-app"]}}}
resource = {}
def initialize(self, version="2025-06-18"):
    # as a host that draws MCP Apps connects: it declares the extension, and reads the view if one is offered
    reply = self.request("initialize", {"protocolVersion": version, "capabilities": UI,
                                        "clientInfo": {"name": "studymapper-app-check", "version": "1"}})
    self.notify("notifications/initialized")
    if "resources" in reply.get("result", {}).get("capabilities", {}) and not resource:
        listed = self.request("resources/list", {}).get("result", {})
        read = self.request("resources/read", {"uri": "ui://studymapper/study"}).get("result", {})
        tools = self.request("tools/list", {}).get("result", {}).get("tools", [])
        resource.update({"list": listed, "read": read,
                         "toolsWithView": [t["name"] for t in tools if t.get("_meta", {}).get("ui")]})
    return reply
r.Client.initialize = initialize
search = r._search
def search_then_gap(client, student, target, text):
    text = search(client, student, target, text)
    client.call("gap", {"target": target})
    return text
r._search = search_then_gap
with redirect_stdout(io.StringIO()):
    status = r.rehearse()
with open(sys.argv[2], "w", encoding="utf-8") as out:
    json.dump({"status": status, "calls": calls, "resource": resource}, out, ensure_ascii=False, indent=1)
`;
function recordRehearsal() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "studymapper-app-"));
  const script = path.join(dir, "record.py");
  const out = path.join(dir, "results.json");
  fs.writeFileSync(script, RECORD);
  console.log("Running the scripted rehearsal against the real server, to record its results ...");
  const clone = path.resolve(serverDir || REPO);
  const run = spawnSync("uv", ["run", "--locked", "python", script, clone, out],
    { cwd: clone, encoding: "utf8", timeout: 300000, windowsHide: true, env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" } });
  if (run.status !== 0 || !fs.existsSync(out)) {
    console.error(run.stderr || run.error || "The rehearsal did not run.");
    process.exit(2);
  }
  return out;
}
const recorded = JSON.parse(fs.readFileSync(resultsFile || recordRehearsal(), "utf8"));
const calls = recorded.calls;
if (recorded.status !== 0) console.warn(`The rehearsal ended with status ${recorded.status}; going on with its results.`);
function find(test, what) {
  const found = calls.find(test);
  if (!found) { console.error(`No ${what} in the recorded results.`); process.exit(2); }
  return found;
}
const has = (text, line) => text.split("\n").includes(line);
const RESULTS = {
  question: find((c) => c.tool === "next_question" && /^Question id: /m.test(c.text), "first question"),
  wrongNext: find((c) => c.tool === "answer" && has(c.text, "Recorded: wrong") && /^Question id: /m.test(c.text),
    "wrong answer followed by the next question"),
  gapAnswer: find((c) => c.tool === "answer" && has(c.text, "Search over.") && /^Likely gap: Heap property /m.test(c.text),
    "answer that ends the search on Heap property"),
  gap: find((c) => c.tool === "gap" && /^Likely gap: Heap property /m.test(c.text), "gap on Heap property"),
  check: find((c) => c.tool === "answer" && !c.arguments.target && has(c.text, "Recorded: right"),
    "answer outside a search"),
  progressNone: find((c) => c.tool === "progress" && /^No answers from /m.test(c.text), "progress with no answers"),
  progress: calls.filter((c) => c.tool === "progress" && /^Search: /m.test(c.text)).pop(),
  noneLeft: calls.find((c) => (c.tool === "gap" || c.tool === "answer") && has(c.text, "Likely gap: none left")),
};
if (!RESULTS.progress) { console.error("No progress with a search in the recorded results."); process.exit(2); }

// ---- the two pages, served as a host serves them ----
const server = http.createServer((req, res) => {
  const url = new URL(req.url, "http://127.0.0.1");
  if (url.pathname === "/" || url.pathname === "/host") {
    res.writeHead(200, { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" });
    res.end(fs.readFileSync(HOST));
  } else if (url.pathname === "/study.html") {
    res.writeHead(200, { "content-type": "text/html; charset=utf-8", "cache-control": "no-store",
      "content-security-policy": CSP });
    res.end(fs.readFileSync(VIEW));
  } else if (url.pathname === "/favicon.ico") {
    res.writeHead(204);
    res.end();
  } else {
    res.writeHead(404, { "content-type": "text/plain" });
    res.end("not here");
  }
});

const failures = [];
function check(ok, what) {
  if (ok) console.log(`  ok    ${what}`);
  else { console.log(`  FAIL  ${what}`); failures.push(what); }
}

async function main() {
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await pw.chromium.launch({ channel });
  const context = await browser.newContext({ deviceScaleFactor: 2 });
  const page = await context.newPage();
  const asked = [];
  const problems = [];
  page.on("request", (req) => asked.push(new URL(req.url()).pathname + (req.url().startsWith(base) ? "" : ` (${req.url()})`)));
  page.on("pageerror", (err) => problems.push(`page error: ${err.message}`));
  page.on("console", (msg) => { if (msg.type() === "error") problems.push(`console error: ${msg.text()}`); });
  await page.goto(`${base}/host`);
  const frame = page.frameLocator("#frame-box iframe");

  // Show one result in a fresh view; wait until it is drawn and the frame has taken its reported height.
  async function show(name, given) {
    const shown = { tool: given.tool, args: given.arguments, text: given.text, isError: given.isError, ...given.extra };
    await page.setViewportSize({ width: shown.width + 48, height: 1400 });
    const from = await page.evaluate(() => window.hostLog.length);
    await page.evaluate((s) => window.show(s), shown);
    await frame.locator('#card[aria-busy="false"]').waitFor({ timeout: 10000 });
    await page.waitForFunction((from) => {
      const sizes = window.hostLog.slice(from).filter((e) => e.method === "ui/notifications/size-changed");
      const frameEl = document.querySelector("#frame-box iframe");
      return sizes.length && frameEl && Math.abs(frameEl.clientHeight - sizes[sizes.length - 1].params.height) < 1.5;
    }, from, { timeout: 10000 });
    await page.waitForTimeout(250);  // the fade
    const log = await page.evaluate((from) => window.hostLog.slice(from), from);
    const sizes = log.filter((e) => e.method === "ui/notifications/size-changed");
    return { name, log, height: sizes[sizes.length - 1].params.height };
  }
  const inView = (fn, arg) => page.frames().find((f) => f.url().endsWith("/study.html")).evaluate(fn, arg);
  const messagesSince = (from) => page.evaluate((from) =>
    window.hostLog.slice(from).filter((e) => e.method === "ui/message").map((e) => e.params), from);
  async function picture(file) {
    if (!picturesDir) return;
    fs.mkdirSync(picturesDir, { recursive: true });
    await page.locator("#chat").screenshot({ path: path.join(picturesDir, file) });
    console.log(`        picture: ${path.join(picturesDir, file)}`);
  }
  const firstLine = (text) => text.split("\n")[0];

  const L640 = { theme: "light", width: 640 }, D640 = { theme: "dark", width: 640 };
  const L380 = { theme: "light", width: 380 }, D380 = { theme: "dark", width: 380 };

  // 1. A question.
  console.log("A question (next_question), light, 640 px");
  let s = await show("question", { ...RESULTS.question, extra: L640 });
  const init = s.log.find((e) => e.method === "ui/initialize");
  check(init && init.params && init.params.protocolVersion === "2026-01-26" && typeof init.params.appCapabilities === "object"
    && init.params.appInfo && init.params.appInfo.name, "the view starts with ui/initialize: protocolVersion, appCapabilities, appInfo");
  const order = s.log.filter((e) => e.from === "view").map((e) => e.method || `response ${e.response}`);
  check(order[0] === "ui/initialize" && order.indexOf("ui/notifications/initialized") > 0,
    "then ui/notifications/initialized, after the host's answer");
  check(s.height <= 360, `the question card is ${s.height} px tall at 640 px wide (under 360)`);
  const q = await inView(() => ({
    on: document.querySelector(".eyebrow").textContent,
    stem: document.querySelector(".stem").textContent,
    letters: [...document.querySelectorAll("button.option")].map((b) => b.getAttribute("data-letter")),
    ran: document.querySelector("footer.ran p").textContent,
    live: document.getElementById("card").getAttribute("aria-live"),
  }));
  check(q.on === "On: BinaryHeap", `it says "${q.on}"`);
  check(q.stem.startsWith("A BinaryHeap holds the array"), "the question's words");
  check(q.letters.join("") === "ABCD", "four buttons, A to D");
  check(q.ran === firstLine(RESULTS.question.text), "the card ends with the result's first line");
  check(q.live === "polite", "the result is in an aria-live region");
  await picture("1-question-light-640.png");
  const before = (await page.evaluate(() => window.hostLog.length));
  await frame.locator('button.option[data-letter="B"]').click();
  await frame.locator(".sent", { hasText: "If B is in your message box" }).waitFor({ timeout: 5000 });
  const said = await inView(() => document.querySelector(".question .sent").textContent);
  check(said === "If B is in your message box, send it to answer. If it is not there or in the chat, type B.",
    `after the host's {} it says what to do whether the host sent, staged or dropped it (${said})`);
  const sent = await messagesSince(before);
  check(sent.length === 1 && sent[0].role === "user" && Array.isArray(sent[0].content) && sent[0].content[0].type === "text"
    && sent[0].content[0].text === "B", `a click on B sends "B" with ui/message (${JSON.stringify(sent)})`);
  const after = await inView(() => [...document.querySelectorAll("button.option")].map((b) => [b.disabled, b.classList.contains("chosen")]));
  check(after.every(([d]) => d) && after.map(([, c]) => c).join() === "false,true,false,false", "B is marked and every button disabled");

  console.log("A press on a button that came under a still pointer, as when the chat scrolls on while Claude replies");
  const bBox = await frame.locator('button.option[data-letter="B"]').boundingBox();
  s = await show("question-under-pointer", { ...RESULTS.question, extra: L640 });  // the pointer still rests on B
  const stillFrom = await page.evaluate(() => window.hostLog.length);
  await page.mouse.down();
  await page.mouse.up();
  await page.waitForTimeout(300);
  const still = await inView(() => ({
    pressed: [...document.querySelectorAll("button.option")].filter((b) => b.disabled || b.classList.contains("chosen")).length,
    status: document.querySelector(".question .sent").textContent,
    focus: document.activeElement ? document.activeElement.tagName : "",
  }));
  check((await messagesSince(stillFrom)).length === 0 && still.pressed === 0 && still.status === "" && still.focus !== "BUTTON",
    `it sends nothing, marks nothing, says nothing and B does not take the focus (${JSON.stringify(still)})`);
  await page.keyboard.press("Enter");
  check((await messagesSince(stillFrom)).length === 0, "nor does a later Enter press B");
  await page.mouse.move(bBox.x + bBox.width / 2 + 4, bBox.y + bBox.height / 2 + 2);
  await page.mouse.down();
  await page.mouse.up();
  await frame.locator(".sent", { hasText: "If B is in your message box" }).waitFor({ timeout: 5000 });
  const aimedSent = await messagesSince(stillFrom);
  check(aimedSent.length === 1 && aimedSent[0].content[0].text === "B", "once the mouse moves onto B, a press sends B");

  console.log("The same question, the host refusing the message, dark, 380 px");
  s = await show("question-refused", { ...RESULTS.question, extra: { ...D380, refuse: true } });
  await frame.locator('button.option[data-letter="B"]').click();
  await frame.locator(".sent", { hasText: "Type B in the chat." }).waitFor({ timeout: 5000 });
  check(true, 'a refused message says "Type B in the chat."');
  await page.waitForTimeout(150);
  await picture("2-question-refused-dark-380.png");
  const wide = async () => inView(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);
  check(await wide(), "nothing is wider than 380 px");

  console.log("A letter key chooses, as a click does");
  s = await show("question-keys", { ...RESULTS.question, extra: L640 });
  const keyFrom = await page.evaluate(() => window.hostLog.length);
  await frame.locator(".stem").click();
  await page.keyboard.press("d");
  await page.waitForTimeout(150);
  check((await messagesSince(keyFrom)).length === 0
    && (await inView(() => document.querySelectorAll("button.option:disabled").length)) === 0,
    "a letter typed while the card, not a button, has the focus chooses nothing");
  await frame.locator('button.option[data-letter="A"]').focus();
  const focused = await inView(() => document.activeElement && document.activeElement.matches(":focus-visible, button.option"));
  check(focused, "a button takes the keyboard's focus");
  await page.keyboard.press("c");
  await frame.locator(".sent", { hasText: "If C is in your message box" }).waitFor({ timeout: 5000 });
  const keyed = await messagesSince(keyFrom);
  check(keyed.length === 1 && keyed[0].content[0].text === "C", 'the key C sends "C"');
  await page.evaluate(() => window.tellView("ui/notifications/host-context-changed", { theme: "dark" }));
  await page.waitForTimeout(100);
  const themed = await inView(() => [document.documentElement.getAttribute("data-theme"),
    getComputedStyle(document.body).backgroundColor]);
  check(themed[0] === "dark" && themed[1] === "rgb(38, 38, 36)",
    `it takes a new theme from ui/notifications/host-context-changed (${themed.join(", ")})`);
  const ping = await page.evaluate(() => window.askView("ping"));
  check(ping.result && Object.keys(ping.result).length === 0 && !ping.error, "it answers ping with {}");
  const teardown = await page.evaluate(() => window.askView("ui/resource-teardown", { reason: "check" }));
  check(teardown.result && Object.keys(teardown.result).length === 0 && !teardown.error, "it answers ui/resource-teardown with {}");

  // 2. A wrong answer, then the next question.
  console.log("A wrong answer with the next question (answer with a target), light, 380 px");
  s = await show("wrong-next", { ...RESULTS.wrongNext, extra: L380 });
  const w = await inView(() => ({
    verdict: document.querySelector(".verdict").textContent,
    open: [...document.querySelectorAll(".answer details")].map((d) => d.open),
    shownRight: !!document.querySelector(".shown-answer"),
    on: document.querySelector(".question .eyebrow").textContent,
    ran: [...document.querySelectorAll("footer.ran p")].map((p) => p.textContent),
  }));
  check(/Wrong/.test(w.verdict) && w.open.length === 1 && !w.open[0] && !w.shownRight,
    `during a search only "Wrong" shows, the rest closed (${w.verdict})`);
  check(w.on === "On: Resizing the backing array", `then the next question (${w.on})`);
  check(w.ran[0] === firstLine(RESULTS.wrongNext.text) && w.ran.length === 2, "the card ends with the result's first line, then the next one's");
  check(await wide(), "nothing is wider than 380 px");
  await picture("3-wrong-then-next-light-380.png");
  s = await show("wrong-next-dark", { ...RESULTS.wrongNext, extra: D640 });
  await picture("4-wrong-then-next-dark-640.png");

  // 3. The gap.
  console.log("The search ends: the gap and its chain (answer), light, 640 px");
  s = await show("gap-answer", { ...RESULTS.gapAnswer, extra: L640 });
  const readGap = () => inView(() => ({
    nodes: [...document.querySelectorAll(".chain .node .name")].map((n) => n.textContent),
    gapNode: (document.querySelector(".chain .node.gap .name") || {}).textContent,
    links: [...document.querySelectorAll(".chain .link")].map((l) => ({
      how: l.querySelector(".how").textContent, check: l.querySelector(".check").textContent, quote: !!l.querySelector("blockquote q"),
    })),
    notes: [...document.querySelectorAll(".gap .notes")].map((n) => n.textContent),
    read: (document.querySelector(".readnext .where") || {}).textContent,
    teach: (document.querySelector(".readnext button") || {}).textContent,
  }));
  let g = await readGap();
  check(g.nodes.join(" > ") === "Dijkstra running time with a binary heap > BinaryHeap > Heap property",
    `the chain, from the topic back to the gap (${g.nodes.join(" > ")})`);
  check(g.gapNode === "Heap property", "the gap is marked");
  check(g.links.length === 2 && g.links.every((l) => /\((uses it|assumes it is known)\)/.test(l.how) && l.quote
    && l.check.includes("A model drew this link from the book; the link check's sample did not include it.")),
    "each link says how it is needed, whether it was checked, and quotes the book");
  check(g.notes.includes("Questions asked: 6. Concepts in reach: 31."), "Questions asked: 6. Concepts in reach: 31.");
  check(/Read next/.test(g.read) && /10\.1 BinaryHeap: An Implicit Binary Tree/.test(g.read) && /Open Data Structures/.test(g.read),
    `read next: the book and the section (${g.read})`);
  await picture("5-gap-light-640.png");
  const teachFrom = await page.evaluate(() => window.hostLog.length);
  await frame.locator(".readnext button").click();
  await frame.locator(".gap .sent", { hasText: "If your request is in your message box" }).waitFor({ timeout: 5000 });
  const teachSaid = await inView(() => document.querySelector(".gap .sent").textContent);
  check(teachSaid === "If your request is in your message box, send it. If it is not there or in the chat, type: "
    + "Teach me Heap property from the book, then let me explain it back.",
    `after "Teach me this" it says what to do, not that the chat was asked (${teachSaid})`);
  const taught = await messagesSince(teachFrom);
  check(g.teach === "Teach me this" && taught.length === 1
    && taught[0].content[0].text === "Teach me Heap property from the book, then let me explain it back.",
    `"Teach me this" sends "${taught.length ? taught[0].content[0].text : ""}"`);
  console.log("The gap (gap), dark, 380 px");
  s = await show("gap", { ...RESULTS.gap, extra: D380 });
  g = await readGap();
  check(g.nodes.join(" > ") === "Dijkstra running time with a binary heap > BinaryHeap > Heap property" && g.gapNode === "Heap property",
    "gap draws the same chain");
  check(await wide(), "nothing is wider than 380 px");
  await picture("6-gap-dark-380.png");
  if (RESULTS.noneLeft) {
    s = await show("none-left", { ...RESULTS.noneLeft, extra: L640 });
    const none = await inView(() => (document.querySelector(".gap h2") || {}).textContent);
    check(none === "None left", `a search with no gap left says so (${none})`);
  }

  // 4. Progress.
  console.log("Progress in a later chat, light, 380 px");
  s = await show("progress", { ...RESULTS.progress, extra: L380 });
  const p = await inView(() => ({
    searches: [...document.querySelectorAll(".searches li")].map((li) => li.textContent),
    heads: [...document.querySelectorAll(".progress h3")].map((h) => h.textContent),
    ran: document.querySelector("footer.ran p").textContent,
  }));
  check(p.searches.length === 1 && /Dijkstra running time with a binary heap/.test(p.searches[0]) && /no gap left/.test(p.searches[0]),
    `each earlier search, with what the graph says now (${p.searches[0]})`);
  check(p.heads.join(",") === "Shown,Ready next", "then what is shown and what is ready next");
  check(p.ran === firstLine(RESULTS.progress.text), "the card ends with the result's first line");
  check(await wide(), "nothing is wider than 380 px");
  await picture("7-progress-light-380.png");
  s = await show("progress-dark", { ...RESULTS.progress, extra: D640 });
  await picture("8-progress-dark-640.png");
  s = await show("progress-none", { ...RESULTS.progressNone, extra: L640 });
  const none = await inView(() => document.querySelector(".progress h2").textContent);
  check(none === "No answers yet", '"No answers yet" when there are none');

  // 5. An answer outside a search, and what the view cannot read.
  console.log("An answer outside a search; a cancelled call; results the view cannot read");
  s = await show("check", { ...RESULTS.check, extra: L640 });
  const c = await inView(() => ({ verdict: document.querySelector(".verdict").textContent,
    right: (document.querySelector(".shown-answer") || {}).textContent }));
  check(/Right/.test(c.verdict) && /^Right answer: /.test(c.right || ""), "outside a search the right answer shows too");
  const odd = "Relate ran something.cypher in 3 ms.\nA line this view has no card for.";
  s = await show("odd", { tool: "gap", arguments: {}, text: odd, extra: L640 });
  check((await inView(() => (document.querySelector("pre.plain") || {}).textContent)) === odd, "what it cannot read is shown as plain text");
  const failed = "There is no concept with the id 'no-such-concept'. Call find_concept with the student's words to get its id.";
  s = await show("error", { tool: "next_question", arguments: {}, text: failed, isError: true, extra: L640 });
  check((await inView(() => (document.querySelector("pre.plain") || {}).textContent)) === failed, "an error result is shown as plain text");
  s = await show("cancelled", { tool: "next_question", arguments: {}, text: "", extra: { ...L640, cancel: "user action" } });
  check(/cancelled: user action/.test(await inView(() => document.getElementById("card").textContent)), "a cancelled call says so");

  // What the server serves, when the recorded run had a server that offers the view.
  const served = recorded.resource && recorded.resource.read && recorded.resource.read.contents;
  if (served) {
    console.log("The server's resource (ui://studymapper/study)");
    const one = served[0] || {};
    check(served.length === 1 && one.uri === "ui://studymapper/study" && one.mimeType === "text/html;profile=mcp-app",
      `resources/read gives the view as text/html;profile=mcp-app (${one.mimeType})`);
    check(one.text === fs.readFileSync(path.join(path.resolve(serverDir || REPO), "studymapper", "assistant_ui", "study.html"), "utf8"),
      "byte for byte the file the server read");
    check(one._meta && one._meta.ui && one._meta.ui.prefersBorder === true, "with _meta.ui.prefersBorder true");
    const withView = recorded.resource.toolsWithView.slice().sort().join(", ");
    check(withView === "answer, gap, next_question, progress, question_on", `the tools that show it: ${withView}`);
  } else {
    console.log("The server that gave these results offers no view (no resources capability): run with --server on a clone that does.");
  }

  // Everything the view said, everything the browser asked for.
  const all = await page.evaluate(() => window.hostLog.filter((e) => e.from === "view" && e.method).map((e) => e.method));
  const unknown = [...new Set(all.filter((m) => !VIEW_METHODS.includes(m)))];
  check(unknown.length === 0, `the view sends only ${VIEW_METHODS.join(", ")}${unknown.length ? ` (also ${unknown.join(", ")})` : ""}`);
  const other = [...new Set(asked.filter((a) => !["/host", "/study.html", "/favicon.ico"].includes(a)))];
  check(other.length === 0, `the browser asked for nothing but the two pages${other.length ? ` (also ${other.join(", ")})` : ""}`);
  check(problems.length === 0, `no page or console errors${problems.length ? `: ${problems.join(" | ")}` : ""}`);
  await browser.close();
}

main().then(() => {
  server.close();
  console.log(failures.length ? `${failures.length} check(s) failed.` : "Every check passed.");
  process.exit(failures.length ? 1 : 0);
}).catch((err) => {
  server.close();
  console.error(err);
  process.exit(1);
});
