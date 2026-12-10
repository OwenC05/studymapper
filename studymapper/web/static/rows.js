// "Look closer": six rows, each holding one of the page's detail sections, closed until it is asked for.
//
// A row opens on a press of its heading, on a link or an address that points at its section or at anything
// inside it (#study, #t-query), and when another part of the page asks for it (app.js, for the console).
// Several rows can be open at once: closing one because another opened would move the page under the reader.
// A closed section is only hidden, never emptied, so an answer given or a query typed in it is still there.
// app.js starts a section the first time its row opens (whenOpened), and the trace at once.

const heads = [...document.querySelectorAll(".sm-row__head")];
const sectionOf = (head) => document.getElementById(head.getAttribute("aria-controls"));
const headOf = (section) => heads.find((head) => head.getAttribute("aria-controls") === section.id);
let opened = () => {};

// What an id names, if it is a row's section or something inside one.
function inRow(id) {
  const el = id ? document.getElementById(id) : null;
  const section = el ? el.closest(".sm-row > section") : null;
  return section ? { el, section } : null;
}
export const isRow = (id) => { const at = inRow(id); return Boolean(at && at.el === at.section); };
export const openRows = () => heads.map(sectionOf).filter((section) => !section.hidden).map((section) => section.id);

// Open or close a row. One that changes above the screen must not move what is being read: the thing in the
// middle of the screen is put back where it was (a browser that anchors the scroll itself has left nothing to do).
function set(section, open) {
  if (section.hidden === !open) return;
  const head = headOf(section);
  const above = head.getBoundingClientRect().bottom < 0;
  const held = above ? document.elementFromPoint(innerWidth / 2, innerHeight / 2) : null;
  const was = held ? held.getBoundingClientRect().top : 0;
  section.hidden = !open;
  head.setAttribute("aria-expanded", String(open));
  head.parentElement.classList.toggle("is-open", open);
  if (held) {
    const by = held.getBoundingClientRect().top - was;
    if (by) window.scrollBy({ top: by, behavior: "instant" });
  }
  if (open) opened(section.id);
}

// Where an address or a link last sent the reader. A section draws after its row opens, and what it draws can
// push that place down the page: once the section `id` has drawn, landed(id) goes there again, unless the
// reader has moved the page since (a key, a wheel, a touch, or the page standing anywhere but where it was put).
let target = null, put = 0;
for (const type of ["wheel", "touchmove", "keydown", "pointerdown"]) {
  addEventListener(type, () => { target = null; }, { passive: true, capture: true });
}
addEventListener("scroll", () => { if (target && Math.abs(scrollY - put) > 2) target = null; }, { passive: true });
function go() {
  if (!target || !target.isConnected) return;
  // a row's section is reached by its row, so that the heading over it is on screen too
  const to = target.matches(".sm-row > section") ? target.parentElement : target;
  to.scrollIntoView({ block: "start", behavior: "instant" });
  put = scrollY;
}
export function landed(id) {
  const at = target ? target.closest(".sm-row > section") : null;
  if (at && at.id === id) go();
}

// Open the row an id is in, and bring what the id names into view. False when the id is in no row.
export function openRow(id) {
  const at = inRow(id);
  if (!at) return false;
  set(at.section, true);
  target = at.el;
  go();
  return true;
}

function idIn(hash) {
  try { return decodeURIComponent(hash.replace(/^#/, "")); } catch { return ""; }
}

// A press on a row: open or close it where it stands. Its id goes into the address in place of the one there,
// so the address can be copied and Back still leaves the page.
for (const head of heads) {
  head.addEventListener("click", () => {
    const section = sectionOf(head);
    const open = section.hidden;
    set(section, open);
    const at = inRow(idIn(location.hash));
    if (open) history.replaceState(null, "", `#${section.id}`);
    else if (at && at.section === section) history.replaceState(null, "", "#closer");
  });
}

// A link to a row, or into one: the row is opened before the browser follows the link, so it has somewhere
// to land even when the address does not change. Links the scripts draw later (the trace's "Check it with a
// question") are caught here too.
document.addEventListener("click", (e) => {
  const link = e.target instanceof Element ? e.target.closest('a[href^="#"]') : null;
  if (!link || e.defaultPrevented) return;
  const at = inRow(idIn(link.getAttribute("href")));
  if (at) set(at.section, true);
});

// An address: as the page loads, and whenever it changes.
const fromAddress = () => { openRow(idIn(location.hash)); };
addEventListener("hashchange", fromAddress);

// app.js says what to do when a row opens; rows that an address opened before it said so are told now.
export function whenOpened(fn) {
  opened = fn;
  for (const id of openRows()) fn(id);
}

fromAddress();
