/**
 * Keyboard focus must land where the user can see it.
 *
 * The page scrolls smoothly (`html { scroll-behavior: smooth }`), and the
 * browser honours that when it brings a newly focused element into view. The
 * scroll then takes about a second, and for that whole second the focused
 * control is off-screen — a keyboard user tabs on and the focus disappears.
 *
 * Anchor navigation still scrolls smoothly; only the browser's own
 * scroll-into-view on focus is made instant. We do that scroll ourselves,
 * before the browser's default one runs, so the control is already in place
 * when the default has nothing left to travel.
 */
export function installFocusScroll() {
  document.addEventListener(
    'focusin',
    (event) => {
      const el = event.target;
      if (!(el instanceof HTMLElement)) return;

      const rect = el.getBoundingClientRect();
      const viewportHeight = window.innerHeight;
      const outside =
        rect.top < 0 ||
        rect.bottom > viewportHeight ||
        rect.left < 0 ||
        rect.right > window.innerWidth;
      if (!outside) return;

      // 'instant' overrides the page's smooth scrolling.
      el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
    },
    { capture: true },
  );
}
