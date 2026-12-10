// The first screen's picture: the trace of Sam's last wrong answer, played once as a short piece of motion and
// then left standing. It starts from data/hero.json, the rows trace.cypher gave when the page was built
// (`python -m studymapper build-site` writes it; under `serve` there is no such file, and the picture waits
// for Relate, which is ready at once there). When Relate is ready, trace.js runs the same query and says so
// ("studymapper:trace"): the receipt then gives that run's own count and time, and if its first suspect or
// its chain is not the file's, the run is what is drawn and window.__studymapper.heroDiffers says how.
// From then on one button asks Relate one more thing: the same trace without the chain's last link.
// Where the trace starts (Sam's wrong answer, its day, what Sam chose and the question's concept) is in
// index.html from the first paint, in the place the play leaves it, and a test pins those words to the store;
// draw() writes them again from the rows. No other concept, count or evidence line is written here or there.
import { app, $, day, msText, reducedMotion, run } from "./util.js";

const FILE = "data/hero.json";
const PHONE = matchMedia("(max-width: 639px)");
// Sizes the layout reads: the most room between two concepts in a row and between two rows, a quiet dot,
// how much taller a row gap on the chain is, and the least lengths of a lit link that has room for its word
// on it, and beside it.
const SIZES = { wide: { gap: 50, unit: 84, dot: 10, edge: 6, lit: 1.5, word: 24, side: 16 }, phone: { gap: 28, unit: 44, dot: 7, edge: 4, lit: 1.8, word: 999, side: 16 } };

const H = { art: null, graph: null, start: null, rows: null, meta: null, m: null, live: null, seen: false, played: false, timer: 0, total: 0,
  params: null,   // the parameters of the run in this tab, once there has been one
  whole: null,    // while the chain's last link is cut: the trace with every link, to put back
  link: null,     // that link, as the trace view names a cut ("from>to")
  handed: null,   // the links the full trace was last told to leave out from here (null: never)
  finished: false,   // a play has run to its end: Replay is offered from then on
  busy: false, cutAt: -1e9 };
const CUT_PAUSE = 400;   // ms in which a second click on the cut button is taken for a double click (as in trace.js)

// ----- the rows as a tree -----
// Every row's chain is one shortest chain, and the chains share their beginnings (trace.js draws the same
// tree). Rows are the levels of that tree by links back. In each family the chain's own child sits in the
// middle and the others go to either side, the larger first, so the chain runs straight down the picture.
function model(rows) {
  const by = new Map(rows.map((r) => [r.id, r]));
  const start = rows.find((r) => r.hops === 0) || rows[0];
  const top = rows.find((r) => r.verdict === "suspect") || null;
  const chain = top ? top.chain.filter((id) => by.has(id)) : [start.id];
  const on = new Set(chain);
  const kids = new Map(rows.map((r) => [r.id, []]));
  const parent = new Map();
  for (const r of rows) {
    const p = r.chain.length > 1 ? r.chain[r.chain.length - 2] : null;
    if (p && kids.has(p) && r.id !== start.id) { kids.get(p).push(r.id); parent.set(r.id, p); }
  }
  const size = new Map();
  const count = (id) => { let n = 1; for (const k of kids.get(id)) n += count(k); size.set(id, n); return n; };
  count(start.id);
  for (const [id, list] of kids) {
    const mid = list.find((k) => on.has(k) && on.has(id));
    const rest = list.filter((k) => k !== mid).sort((a, b) => (size.get(b) || 1) - (size.get(a) || 1) || by.get(a).name.localeCompare(by.get(b).name));
    const left = [], right = [];
    let l = 0, r = 0;
    for (const k of rest) { if (l <= r) { left.push(k); l += size.get(k) || 1; } else { right.push(k); r += size.get(k) || 1; } }
    kids.set(id, [...left, ...(mid ? [mid] : []), ...right.reverse()]);
  }
  const levels = [[start.id]], placed = new Set([start.id]);
  for (let row = levels[0]; row.length;) {
    row = row.flatMap((id) => kids.get(id));
    for (const id of row) placed.add(id);
    if (row.length) levels.push(row);
  }
  for (const r of rows) {   // anything the chains do not reach from the start (there should be none)
    if (placed.has(r.id)) continue;
    (levels[r.hops] = levels[r.hops] || []).push(r.id);
  }
  return { by, start, top, chain, on, parent, levels: levels.filter(Boolean) };
}

// What the trace view says of a suspect's own record (split() in trace.js): the same words, from the same counts.
function evidence(r) {
  const own = r.passes + r.fails;
  const parts = [own ? `${r.fails} of ${own} on it wrong` : "no answers on its own questions"];
  if (r.hits) parts.push(`${r.hits} other ${r.hits === 1 ? "mistake points" : "mistakes point"} to it`);
  return parts.join(", ");
}

// ----- drawing -----
const el = (cls, text) => {
  const node = document.createElement("div");
  node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
};
const wait = (node, ms) => { node.style.setProperty("--d", `${Math.round(ms)}ms`); return node; };

// Build the picture's elements and give each the moment it appears. Places come after, from the frame's size.
function draw() {
  const m = H.m = model(H.rows);
  const { by, start, top, chain, on, parent, levels } = m;
  const graph = H.graph;
  for (const node of [...graph.children]) if (node !== H.start) node.remove();
  m.nodes = new Map();   // id -> its dot, or its labelled box on the chain
  m.under = new Map();   // id -> the dot under a chain concept's box
  m.edges = [];          // [element, from id, to id]
  m.lit = [];            // [line, word, from id, to id]

  // 1. the concept the wrong answer was on, and what was chosen: on the page from the first paint, not played
  $("hero-said").textContent = `${H.meta.name}'s wrong answer, ${day(H.meta.atMs)}`;
  if (H.meta.chose) $("hero-chose").textContent = `“${H.meta.chose}”`;

  // 2. the walk: a ring of concepts for each link back, each drawn out from the one that needs it
  const WALK = 340, RING = 260, STEP = 18;   // with the chain and the verdict after it, a little over four seconds in all
  let walked = WALK;
  levels.forEach((row, k) => {
    row.forEach((id, i) => {
      const at = k ? WALK + RING * (k - 1) + STEP * i : 0;
      walked = Math.max(walked, at + 300);
      if (parent.has(id)) {
        const line = wait(el("sm-he"), at);
        m.edges.push([line, parent.get(id), id]);
        graph.append(line);
      }
      if (k) {   // a concept on the chain is a dot too, until its box lands on it
        const dot = wait(el(`sm-hd sm-hd--${by.get(id).verdict}`), at + 90);
        (on.has(id) ? m.under : m.nodes).set(id, dot);
        graph.append(dot);
      }
    });
  });

  // 3. the chain to the first suspect, lit link by link, each link saying "needs"
  const links = chain.length - 1;
  const CHAIN = walked + 160, LINK = links ? Math.min(650, 1600 / links) : 0;
  chain.forEach((id, i) => {
    const r = by.get(id);
    const kind = top && id === top.id ? "top" : i === 0 ? "start" : r.verdict === "suspect" ? "suspect" : "on";
    if (i === 0) {   // the box that is already there
      const first = $("hero-topic");
      first.className = `sm-hp sm-hp--${kind}`;
      first.textContent = r.name;
      m.nodes.set(id, first);
      return;
    }
    const box = el(`sm-hp sm-hp--${kind}`, r.name);
    wait(box, CHAIN + LINK * (i - 1) + 280);
    m.nodes.set(id, box);
    if (i) {
      const line = wait(el("sm-hl"), CHAIN + LINK * (i - 1));
      const word = wait(el("sm-ht", "needs"), CHAIN + LINK * (i - 1) + 220);
      m.lit.push([line, word, chain[i - 1], id]);
      graph.append(line, word);
    }
    graph.append(box);
  });

  // 4. the verdict, and 5. its receipt, in the card under the graph
  const VERDICT = CHAIN + LINK * links + (links ? 140 : 320);
  const verdict = $("hero-verdict");
  verdict.textContent = "";
  const line = (cls, text, ms, id) => {
    const p = document.createElement("p");
    p.className = cls;
    if (id) p.id = id;
    p.textContent = text;
    verdict.append(wait(p, ms));
  };
  if (top) {
    line("sm-hero__kicker", H.whole ? "Likely gap, link cut" : "Likely gap", VERDICT + 60);
    line("sm-hero__name", top.name, VERDICT + 110, "hero-name");
    line("sm-hero__why", evidence(top), VERDICT + 230, "hero-why");
  } else {
    line("sm-hero__kicker", `Traced back from ${start.name}`, VERDICT + 60);
    line("sm-hero__name", "No suspect", VERDICT + 110, "hero-name");
    line("sm-hero__why", "No concept the trace reached is suspected.", VERDICT + 230, "hero-why");
  }
  wait($("hero-card"), VERDICT);
  wait($("hero-ran"), VERDICT + 480);
  wait($("hero-where"), VERDICT + 560);
  H.total = VERDICT + 560 + 420;

  const chose = H.meta.chose ? ` (“${H.meta.chose}”)` : "";
  $("hero-open").setAttribute("aria-label", top && links
    ? `${H.meta.name}'s wrong answer on ${start.name}${chose}, traced back to ${top.name}. Open the full trace`
    : `The trace of ${H.meta.name}'s wrong answer on ${start.name}${chose}. Open the full trace`);
  receipt();
  control();
  place();
}

// Where everything stands, from the frame's size now. Rows run down the picture, one for each link back; the
// chain's concepts stand in the middle of their rows, and a row gap the chain crosses is taller, for its word.
// The first row is the question's concept, which the page lays out itself at the top, under its caption and
// what was chosen: the rows under it are placed from where it is.
function place() {
  const m = H.m;
  if (!m) return;
  const S = PHONE.matches ? SIZES.phone : SIZES.wide;
  const W = H.graph.clientWidth, Ht = H.graph.clientHeight;
  if (!W || !Ht) return;
  const { levels, chain, on } = m;
  const box = new Map(chain.map((id) => [id, [m.nodes.get(id).offsetWidth, m.nodes.get(id).offsetHeight]]));
  const wide = (id) => (box.has(id) ? box.get(id)[0] : S.dot);
  const tall = (id) => (box.has(id) ? box.get(id)[1] : S.dot);
  const links = chain.length - 1;

  const gaps = levels.slice(1).map((_, k) => (k < links ? S.lit : 1));
  const head = m.nodes.get(levels[0][0]);
  const first = H.start.offsetTop + head.offsetTop + head.offsetHeight / 2;
  const last = Math.max(...levels[levels.length - 1].map(tall)) / 2 + 3;
  const parts = gaps.reduce((t, g) => t + g, 0);
  const unit = parts ? Math.min(S.unit, (Ht - first - last) / parts) : 0;
  const ys = [first];
  for (const g of gaps) ys.push(ys[ys.length - 1] + g * unit);

  const at = new Map();
  const cx = W / 2;
  levels.forEach((row, k) => {
    const mid = row.findIndex((id) => on.has(id));
    if (mid < 0) {
      const sum = row.reduce((t, id) => t + wide(id), 0);
      const gap = row.length > 1 ? Math.max(1, Math.min(S.gap, (W - 2 * S.edge - sum) / (row.length - 1))) : 0;
      let x = (W - sum - gap * (row.length - 1)) / 2;
      for (const id of row) { at.set(id, [x + wide(id) / 2, ys[k]]); x += wide(id) + gap; }
      return;
    }
    const w = wide(row[mid]);
    at.set(row[mid], [cx, ys[k]]);
    const side = (list, dir) => {
      const room = W / 2 - w / 2 - S.edge;
      const sum = list.reduce((t, id) => t + wide(id), 0);
      const gap = list.length ? Math.max(1, Math.min(S.gap, (room - sum) / list.length)) : 0;
      let x = cx + dir * (w / 2);
      for (const id of list) { x += dir * (gap + wide(id) / 2); at.set(id, [x, ys[k]]); x += dir * (wide(id) / 2); }
    };
    side(row.slice(0, mid).reverse(), -1);
    side(row.slice(mid + 1), 1);
  });

  const px = (n) => `${Math.round(n * 10) / 10}px`;
  const put = (node, x, y) => { node.style.left = px(x); node.style.top = px(y); };
  const span = (node, x1, y1, x2, y2) => {
    put(node, x1, y1);
    node.style.width = px(Math.hypot(x2 - x1, y2 - y1));
    node.style.rotate = `${Math.round(Math.atan2(y2 - y1, x2 - x1) * 1800 / Math.PI) / 10}deg`;
  };
  for (const [id, node] of [...m.nodes, ...m.under]) if (at.has(id) && node !== head) put(node, ...at.get(id));
  for (const [node, a, b] of m.edges) if (at.has(a) && at.has(b)) span(node, ...at.get(a), ...at.get(b));
  let room = Infinity;
  for (const [line, word, a, b] of m.lit) {
    const [x1, y1] = at.get(a), [x2, y2] = at.get(b);
    // from under the box above to just over the box below
    const dy = y2 - y1 || 1, t1 = tall(a) / 2 / dy, t2 = 1 - (tall(b) / 2 + 3) / dy;
    const p = (t) => [x1 + (x2 - x1) * t, y1 + dy * t];
    span(line, ...p(t1), ...p(t2));
    put(word, ...p((t1 + t2) / 2));
    room = Math.min(room, dy * (t2 - t1));
  }
  H.graph.classList.toggle("is-beside", room < S.word);   // a short link: its word stands beside it, not on it
  H.graph.classList.toggle("is-tight", room < S.side);    // no room for the word between two boxes
}

// ----- the receipt -----
// One line of real numbers, and one line saying where they came from: the file while Relate starts (with the
// page's own loading words, which say() in app.js writes to every .sm-wait), then this visit's own run.
function receipt() {
  if (!H.rows) return;
  const n = H.rows.length, things = n === 1 ? "concept" : "concepts";
  const ran = $("hero-ran"), where = $("hero-where");
  const count = document.createElement("b");
  count.id = "hero-count";
  count.textContent = String(n);
  if (!H.live) {
    ran.replaceChildren(count, ` ${things} weighed by one Cypher query.`);
    $("hero-from").textContent = "From the store in the repository.";
    return;
  }
  const time = document.createElement("span");
  time.className = "sm-timing";
  time.textContent = `${msText(H.live.ms)} ms`;
  ran.replaceChildren(count, ` ${things} weighed in `, time, " by one Cypher query.");
  where.textContent = app.engine && app.engine.kind !== "wasm"
    ? "Just run by Relate in Python on this machine." : "Just run by Relate in this tab.";
  where.dataset.live = "yes";
}

// ----- playing -----
function state(name) { H.art.dataset.play = name; }

// Once, when the picture is in view; again on Replay, from the start, whatever was running.
function play() {
  clearTimeout(H.timer);
  H.played = true;
  $("hero-receipt").classList.remove("is-fresh");   // or its lines would come in a second time when the play ends
  if (reducedMotion()) { finish(); return; }
  state("wait");
  void H.art.offsetWidth;   // the animations start over
  state("run");
  if (!performance.getEntriesByName("studymapper-hero").length) performance.mark("studymapper-hero");
  H.timer = setTimeout(finish, H.total + 80);
}

// The picture is finished: Replay is offered from the end of the first play on (with reduced motion, never).
function finish() {
  clearTimeout(H.timer);
  state("done");
  H.finished = true;
  $("hero-replay").hidden = reducedMotion();
}

function show() {
  draw();
  if (H.seen || reducedMotion()) play();
}

// The run in this tab. The same trace as the file's, as a rule: then only the receipt changes. If it differs,
// it is what is true of this store, so it is drawn, and a different suspect or chain is flagged for the check.
const sameRows = (a, b) => a.length === b.length && a.every((r, i) => r.id === b[i].id && r.verdict === b[i].verdict
  && r.chain.join(">") === b[i].chain.join(">") && r.passes === b[i].passes && r.fails === b[i].fails && r.hits === b[i].hits);
const named = (rows) => { const top = rows.find((r) => r.verdict === "suspect"); return top ? top.chain.join(" > ") : "no suspect"; };

function ranHere(reply) {
  const p = reply && reply.params;
  if (H.params || !p || !reply.rows || !reply.rows.length || (p.excluded && p.excluded.length) || p.asOf !== app.asOf) return;
  H.params = p;
  H.live = { ms: reply.ms };
  if (H.rows && sameRows(H.rows, reply.rows)) {
    H.rows = reply.rows;   // the same trace, with its links
    receipt();
    control();
  } else {
    if (H.rows && named(H.rows) !== named(reply.rows) && window.__studymapper) {
      window.__studymapper.heroDiffers = { file: named(H.rows), here: named(reply.rows) };
    }
    const first = !H.rows;
    H.rows = reply.rows;
    H.meta = { name: app.sam.name, atMs: app.last.atMs, chose: app.last.chose };
    if (first) show(); else { draw(); if (H.played) finish(); }
  }
  if (H.art.dataset.play === "done" && !reducedMotion()) {   // the receipt has just changed in front of the reader
    const lines = $("hero-receipt");
    lines.classList.remove("is-fresh");
    void lines.offsetWidth;
    lines.classList.add("is-fresh");
  }
}

// ----- cutting the chain's last link -----
// The proof that the links decide the answer, on the first screen: the same trace without the chain's last link,
// run when asked for (the trace view's "Cut the last link and trace again" asks the same, with the same
// parameters). The picture plays what comes back; "Put it back" shows the whole trace again. It is
// offered once Relate has run the trace here, and it leaves the trace view as it was.
// The button names the link it cuts by the concept at its end, and while it is pointed at or focused that link
// is marked in the picture. A cut made here goes with the reader into the full trace: a press on the picture
// tells the trace view to leave the same link out (trace.js, "studymapper:cut"), and to put it back once it
// is put back here. The trace view keeps its own "Put it back", and the picture follows it (putBackThere).
const suspect = (rows) => rows.find((r) => r.verdict === "suspect") || null;
const lastLink = (top) => {
  const last = top.links && top.links[top.links.length - 1];
  return last ? `${last.from}>${last.to}` : top.chain.slice(-2).join(">");
};

function control() {
  const button = $("hero-cut");
  const top = H.rows ? suspect(H.rows) : null;
  button.hidden = !H.params || !(H.whole || (top && top.chain.length > 1));
  if (H.whole) { button.textContent = "Put it back"; return; }
  if (!top) return;
  const more = document.createElement("span");   // a phone's card has room for the words before it
  more.textContent = " and trace again";
  button.replaceChildren(`Cut the link to ${top.name}`, more);
  mark(button.matches(":hover, :focus-visible"));   // the link was just drawn again under a button still pointed at
}

function mark(on) {
  const lit = H.m && H.m.lit[H.m.lit.length - 1];
  if (!lit) return;
  const shown = on && !H.whole && !H.busy;
  lit[0].classList.toggle("is-marked", shown);
  lit[1].classList.toggle("is-marked", shown);
}

function hand() {
  const excluded = H.whole ? [H.link] : [];
  if (!H.whole && !H.handed) return;   // nothing cut here yet: the full trace opens as it is
  H.handed = excluded;
  window.dispatchEvent(new CustomEvent("studymapper:cut", { detail: { excluded, asOf: H.params.asOf } }));
}

// The whole trace again, as the picture had it before its cut.
function putBack() {
  ({ rows: H.rows, live: H.live } = H.whole);
  H.whole = null;
  H.link = null;
  draw();
  play();
}

// The link cut here was handed to the full trace (hand), and the reader has put it back there, with the trace
// view's own "Put it back". The picture puts it back too: left as it was, the first screen would go on naming
// the gap of a cut that the full trace no longer has. Nothing is owed to the trace view after that, so the next
// press on the picture opens the full trace as it is.
function putBackThere(reply) {
  const p = reply && reply.params;
  if (!H.whole || !H.handed || !H.handed.length || H.busy || !p || !H.params || p.asOf !== H.params.asOf) return;
  if ((p.excluded || []).includes(H.link)) return;   // still cut there
  H.handed = null;
  putBack();
}

async function cut() {
  // The button says the opposite once it has been pressed, in the same place: a double click's second click
  // must not undo the first (the trace view's cut button waits as long).
  if (H.busy || !H.params || !H.rows || performance.now() - H.cutAt < CUT_PAUSE) return;
  H.cutAt = performance.now();
  if (H.whole) {
    putBack();
    return;
  }
  const top = suspect(H.rows);
  if (!top || top.chain.length < 2) return;
  const link = lastLink(top);
  H.busy = true;
  mark(false);
  try {
    const reply = await run("trace", { ...H.params, excluded: [link] });
    if (!reply.rows || !reply.rows.length) return;
    H.whole = { rows: H.rows, live: H.live };
    H.link = link;
    H.rows = reply.rows;
    H.live = { ms: reply.ms };
    H.cutAt = performance.now();   // the button changes now
    draw();
    play();
  } catch (error) {
    console.error(error);   // the picture stays as it was
  } finally {
    H.busy = false;
  }
}

export function start() {
  H.art = $("hero-art");
  H.graph = $("hero-graph");
  if (!H.art || !H.graph) return;
  window.addEventListener("studymapper:trace", (e) => { ranHere(e.detail); putBackThere(e.detail); });
  H.start = $("hero-start");
  $("hero-replay").addEventListener("click", () => { if (H.m) play(); });
  const button = $("hero-cut");
  button.addEventListener("click", cut);
  for (const [type, on] of [["pointerenter", true], ["pointerleave", false], ["focus", true], ["blur", false]]) {
    button.addEventListener(type, () => mark(on));
  }
  $("hero-open").addEventListener("click", (e) => {
    // The cut button is narrower once it reads "Put it back", and this link lies under where it was. So the
    // second click of a double click on the button lands here, if the trace has answered by then. That is not
    // a press on the picture: it opens nothing and hands nothing over (rows.js leaves a prevented click alone).
    if (performance.now() - H.cutAt < CUT_PAUSE) { e.preventDefault(); return; }
    if (H.params) hand();
  });
  new ResizeObserver(place).observe(H.graph);
  PHONE.addEventListener("change", place);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(place);   // the boxes were measured in a fallback font
  if ("IntersectionObserver" in window) {
    new IntersectionObserver((entries, io) => {
      if (!entries.some((e) => e.isIntersecting)) return;
      io.disconnect();
      H.seen = true;
      if (H.m && !H.played) play();
    }, { threshold: 0.35 }).observe(H.art);
  } else H.seen = true;
  fetch(FILE).then((res) => (res.ok ? res.json() : null)).catch(() => null).then((file) => {
    if (H.rows) return;                       // Relate was ready first
    if (!file || !Array.isArray(file.rows) || !file.rows.length) { state("none"); return; }   // no file: wait for Relate
    H.rows = file.rows;
    H.meta = { name: file.student.name, atMs: file.answer.atMs, chose: file.answer.chose };
    show();
  });
}
