// What a screen reader is told when a panel changes: one short sentence in #sr-say (index.html), not the panel.
// The line is emptied first and written a moment later, so the same words said twice are read twice, and of several
// calls at once only the last is read.
let pending = 0;

export function announce(text) {
  const line = document.getElementById("sr-say");
  if (!line) return;
  clearTimeout(pending);
  line.textContent = "";
  pending = setTimeout(() => { line.textContent = text; }, 100);
}
