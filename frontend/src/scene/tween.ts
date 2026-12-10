export const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
export const ease = (k: number) => 1 - Math.pow(1 - k, 3);

/** A finite animation; no requestAnimationFrame survives completion or cancellation. */
export function animate(ms: number, frame: (progress: number) => void, complete?: () => void) {
  if (reducedMotion()) { frame(1); complete?.(); return () => {}; }
  let id = 0;
  const start = performance.now();
  function tick(now: number) {
    const k = Math.min(1, (now - start) / ms);
    frame(k);
    if (k < 1) id = requestAnimationFrame(tick); else complete?.();
  }
  id = requestAnimationFrame(tick);
  return () => cancelAnimationFrame(id);
}
