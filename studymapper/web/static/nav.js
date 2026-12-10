// Two things the whole page needs.
//
// The phone menu covers the page, so while it is open the page behind it is inert (Tab and a screen reader stay in
// the menu) and focus starts on the menu's first link. The kit's system.js opens and closes it by the class
// .is-open on the header; this follows that class, so the kit's files stay as they are. Escape already gives focus
// back to the menu button.
const nav = document.querySelector(".nav");
const behind = [document.querySelector("main"), document.getElementById("contact")];
let open = false;

new MutationObserver(() => {
  const now = nav.classList.contains("is-open");
  if (now === open) return;   // the observer also hears every other change of class
  open = now;
  for (const part of behind) part.inert = open;
  if (open) nav.querySelector(".nav__link").focus({ preventScroll: true });
}).observe(nav, { attributes: true, attributeFilter: ["class"] });

// A pane keeps the wheel to itself while it has something to scroll. One with nothing to scroll is marked, so
// page.css can let the wheel through to the page (Edge would otherwise hold it there). Marked as the pointer
// arrives, and again on the wheel, for a pane whose content changed under a still pointer.
function markStill(event) {
  for (let el = event.target; el instanceof Element; el = el.parentElement) {
    if (el.matches(".sm-frame > .app__pane, .sm-card--scroll")) {
      el.toggleAttribute("data-still", el.scrollHeight <= el.clientHeight + 1);
    }
  }
}
addEventListener("pointerover", markStill, { passive: true });
addEventListener("wheel", markStill, { passive: true });
