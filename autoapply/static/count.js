/* Numbers count up on arrival, the house way (design standard, Harun 2026-11-21; redesign 2026-12-09).
   Markup: <dd data-count="7" aria-label="7 of 10"><span class="cnt">7</span> ...</dd>
   - about 700 ms on the kit's enter curve (--mk-ease-enter, cubic-bezier(0.16, 1, 0.3, 1));
   - the final number's width is reserved first, so the row never shifts;
   - the accessible label is the final value (the aria-label on the element); the moving digits are hidden from it;
   - only on the first visit of a session (html.intro), never under reduced motion (the device or the app setting). */
(() => {
  const h = document.documentElement;
  const reduced = h.dataset.motion === "reduced" ||
    (h.dataset.motion !== "full" && window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
  if (reduced || !h.classList.contains("intro")) return;
  // cubic-bezier(0.16, 1, 0.3, 1) solved for y at x: a few Newton steps on x(t), then y(t).
  const bez = (x) => {
    const cx = 3 * 0.16, bx = 3 * (0.3 - 0.16) - cx, ax = 1 - cx - bx;
    const cy = 3 * 1, by = 3 * (1 - 1) - cy, ay = 1 - cy - by;
    let t = x;
    for (let i = 0; i < 6; i++) {
      const fx = ((ax * t + bx) * t + cx) * t - x, d = (3 * ax * t + 2 * bx) * t + cx;
      if (Math.abs(d) < 1e-6) break;
      t -= fx / d;
    }
    return ((ay * t + by) * t + cy) * t;
  };
  const run = () => document.querySelectorAll("[data-count] .cnt").forEach((el) => {
    const end = parseInt(el.closest("[data-count]").dataset.count, 10);
    if (!(end > 0)) return;
    el.setAttribute("aria-hidden", "true");
    el.style.display = "inline-block";
    el.style.minWidth = el.getBoundingClientRect().width + "px";  // the final number's width, held
    const t0 = performance.now(), dur = 700;
    const step = (now) => {
      const p = Math.min(1, (now - t0) / dur);
      el.textContent = String(Math.round(end * bez(p)));
      if (p < 1) requestAnimationFrame(step);
    };
    el.textContent = "0";
    requestAnimationFrame(step);
  });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run); else run();
})();
