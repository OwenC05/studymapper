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
