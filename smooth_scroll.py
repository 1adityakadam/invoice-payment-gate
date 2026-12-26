"""Smooth scrolling for the Streamlit page.

In-page links glide, and mouse wheel steps are eased. Trackpads are already smooth, so they are left alone, as are
scrolling tables, text boxes and dialogs. Nothing changes for people who ask their system to reduce motion.
"""
import streamlit as st

_SCRIPT = """
<style>
@media (prefers-reduced-motion: no-preference) { [data-testid="stMain"] {scroll-behavior: smooth;} }
</style>
<script>
(() => {
  if (window.__smoothScroll) return;
  window.__smoothScroll = true;
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  let box = null, goal = 0, pos = 0, frame = 0, last = 0;

  const stop = () => { cancelAnimationFrame(frame); frame = 0; };

  // The closest element that can still scroll in this direction.
  const scroller = (el, dy) => {
    for (; el && el !== document.body && el !== document.documentElement; el = el.parentElement) {
      if (el.scrollHeight <= el.clientHeight + 1) continue;
      if (!/(auto|scroll)/.test(getComputedStyle(el).overflowY)) continue;
      if (dy < 0 ? el.scrollTop > 0 : el.scrollTop + el.clientHeight < el.scrollHeight - 1) return el;
    }
    return null;
  };

  // A mouse wheel reports lines, or steps of 120. A trackpad reports fine pixel values.
  const isWheel = (e) => e.deltaMode !== 0 ||
    (!!e.wheelDeltaY && e.wheelDeltaY % 120 === 0 && e.wheelDeltaY !== -3 * e.deltaY);

  const step = (now) => {
    if (Math.abs(box.scrollTop - pos) > 2) return stop();   // something else moved the page
    const ease = 1 - Math.pow(0.86, Math.min(now - last, 64) / 16.7);
    last = now;
    let next = pos + (goal - pos) * ease;
    if (Math.abs(goal - next) < 0.6) next = goal;
    box.scrollTo({top: next, behavior: "instant"});
    pos = box.scrollTop;
    if (next === goal) return stop();
    frame = requestAnimationFrame(step);
  };

  document.addEventListener("wheel", (e) => {
    if (calm.matches || e.defaultPrevented || e.ctrlKey || e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
    if (!isWheel(e)) return stop();
    const el = scroller(e.target, e.deltaY);
    if (!el || el.dataset.testid !== "stMain") return;   // nested areas scroll as usual
    e.preventDefault();
    if (!frame || box !== el) { box = el; goal = pos = el.scrollTop; }
    const delta = e.deltaMode === 1 ? e.deltaY * 40 : e.deltaY;
    goal = Math.max(0, Math.min(goal + delta, el.scrollHeight - el.clientHeight));
    if (!frame) { last = performance.now(); frame = requestAnimationFrame(step); }
  }, {passive: false});

  ["mousedown", "keydown", "touchstart"].forEach((type) => document.addEventListener(type, stop, {passive: true}));
})();
</script>
"""


def enable():
    """Call once per run. The script installs itself only once per browser tab."""
    st.html(_SCRIPT, unsafe_allow_javascript=True)
