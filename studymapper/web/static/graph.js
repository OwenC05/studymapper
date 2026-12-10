// Drawing settings the two graphs share. Cytoscape.js is loaded by index.html; each section places its own
// nodes (the map in module columns, the trace as a tree read left to right), so no layout extension is needed.
// The colours are the page's own (the :root block in index.html), read once and mixed here, because
// Cytoscape draws on a canvas and takes plain colours, not CSS variables.

function token(name, fallback) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return /^#[0-9a-f]{6}$/i.test(v) ? v : fallback;
}
// a over b, t of the way from b to a: mix("#1a4be0", "#ffffff", 0.1) is a pale tint of the accent
export function mix(a, b, t) {
  const p = (x) => [1, 3, 5].map((i) => parseInt(x.slice(i, i + 2), 16));
  const [x, y] = [p(a), p(b)];
  return "#" + x.map((v, i) => Math.round(y[i] + (v - y[i]) * t).toString(16).padStart(2, "0")).join("");
}

let palette = null;
export function colours() {
  if (palette) return palette;
  const ink = token("--p-ink", "#111111"), accent = token("--p-accent", "#1a4be0"), muted = token("--p-muted", "#6b6b6b");
  palette = {
    ink, accent, muted, white: "#ffffff",
    tint: mix(accent, "#ffffff", 0.1),        // a suspect's fill
    tint2: mix(accent, "#ffffff", 0.2),
    fill: mix(ink, "#ffffff", 0.055),         // a ruled-out concept's fill
    // dark enough to be seen against white as a thing with a meaning: at least 3 to 1
    line: mix(ink, "#ffffff", 0.5),           // an edge
    rule: mix(ink, "#ffffff", 0.65),          // an unclear concept's border
    mutedText: mix(ink, "#ffffff", 0.6),
  };
  return palette;
}
export const FONT = '"Onest", system-ui, -apple-system, "Segoe UI", sans-serif';

// A graph on a scrolling page: the wheel scrolls the page, a drag moves the graph, the zoom buttons zoom it.
export function makeGraph(options) {
  return window.cytoscape({
    minZoom: 0.15, maxZoom: 2.5, boxSelectionEnabled: false, autoungrabify: true,
    userZoomingEnabled: false, ...options,
  });
}

// How many lines Cytoscape will wrap a label into at a width, measured with the same font.
let ctx = null;
export function lines(text, maxWidth, size, weight = 400) {
  ctx = ctx || document.createElement("canvas").getContext("2d");
  ctx.font = `${weight} ${size}px ${FONT}`;
  let n = 1, line = "";
  for (const w of text.split(/\s+/)) {
    const next = line ? `${line} ${w}` : w;
    if (line && ctx.measureText(next).width > maxWidth) { n += 1; line = w; } else line = next;
  }
  return n;
}
