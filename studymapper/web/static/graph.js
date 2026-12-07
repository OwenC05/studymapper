// Drawing settings the two graphs share. Cytoscape.js is loaded by index.html; each view places its own
// nodes (the map in module columns, the trace as a tree), so no layout extension is needed.

export const C = {
  paper: "#F7F9FC", sheet: "#FDFEFF", ink: "#1C2B46", muted: "#5D6B80", rule: "#9AA6B8", faint: "#C3CCD8",
  highlighter: "#FFE24D", pen: "#C92A3A", tick: "#1F7A4D",
};
export const FONT = '"Atkinson Hyperlegible Next", "Segoe UI", system-ui, sans-serif';

// A small green tick, drawn at the left of a concept that Sam's answers rule out.
export const TICK = "data:image/svg+xml," + encodeURIComponent(
  "<svg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 12 12'>" +
  "<path d='M2 6.5l2.6 2.6L10 3.4' fill='none' stroke='#1F7A4D' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/></svg>");

export function makeGraph(options) {
  return window.cytoscape({
    minZoom: 0.15, maxZoom: 2.5, boxSelectionEnabled: false, autoungrabify: true, ...options,
  });
}
