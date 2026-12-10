import type { Anchors } from './renderStill';
import { drawQuad } from './quad';

/** Animate only the scope's small 2D display. The WebGL workbench remains a still.
 *  `blockers` are the glass panels: when they cover the scope it shows one still frame, because a
 *  moving picture behind a blurred panel makes the browser redo the blur on every frame. */
export function createOscilloscope(canvas: HTMLCanvasElement, blockers: () => Element[] = () => []) {
  const ctx = canvas.getContext('2d')!;
  const screen = document.createElement('canvas'); screen.width = 640; screen.height = 400;
  const g = screen.getContext('2d')!;
  const grid = document.createElement('canvas'); grid.width = 640; grid.height = 400;
  const bg = grid.getContext('2d')!;
  bg.fillStyle = '#071019'; bg.fillRect(0, 0, 640, 400); bg.strokeStyle = '#18324a'; bg.lineWidth = 2;
  for (let x = 0; x <= 640; x += 64) { bg.beginPath(); bg.moveTo(x, 40); bg.lineTo(x, 400); bg.stroke(); }
  for (let y = 40; y <= 400; y += 45) { bg.beginPath(); bg.moveTo(0, y); bg.lineTo(640, y); bg.stroke(); }
  let points: Anchors['scope'] | null = null, timer: ReturnType<typeof setInterval> | undefined;
  let bounds = { x: 0, y: 0, w: 0, h: 0 }, frames = 0, lastPhase = -1, paused = false;
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const desktop = matchMedia('(min-width: 980px)');
  // Covered when panels hide at least 60% of the scope's box (panels never overlap each other).
  const covered = () => {
    const r = devicePixelRatio, x0 = bounds.x / r, y0 = bounds.y / r, x1 = (bounds.x + bounds.w) / r, y1 = (bounds.y + bounds.h) / r;
    const area = (x1 - x0) * (y1 - y0); if (area <= 0) return false;
    let hidden = 0;
    for (const el of blockers()) { const b = el.getBoundingClientRect(); hidden += Math.max(0, Math.min(x1, b.right) - Math.max(x0, b.left)) * Math.max(0, Math.min(y1, b.bottom) - Math.max(y0, b.top)); }
    return hidden / area >= 0.6;
  };
  const draw = () => {
    if (!points || document.hidden || !desktop.matches) return;
    const phase = motion.matches ? 0 : performance.now() * 0.0016;
    g.drawImage(grid, 0, 0);
    // The phosphor glow is a wide faint stroke under the trace: canvas shadowBlur on every frame is
    // a Gaussian blur, too slow for integrated graphics at 20 frames a second.
    const trace = (color: string, points: (x: number) => number, step: number) => {
      g.beginPath();
      for (let x = 0; x <= 640; x += step) { const y = points(x); x ? g.lineTo(x, y) : g.moveTo(x, y); }
      g.strokeStyle = color; g.globalAlpha = 0.22; g.lineWidth = 14; g.stroke();
      g.globalAlpha = 1; g.lineWidth = 4; g.stroke();
    };
    g.lineJoin = 'round';
    trace('#ffd23f', x => 150 + Math.sin(x / 640 * Math.PI * 6 + phase) * 60, 4);
    trace('#4ee6ff', x => Math.sin(x / 640 * Math.PI * 8 + phase * 0.7) >= 0 ? 280 : 340, 2);
    g.fillStyle = '#0d1b28'; g.fillRect(0, 0, 640, 36);
    g.font = '600 22px "JetBrains Mono", monospace';
    g.fillStyle = '#ffd23f'; g.fillText('CH1 2V', 14, 26); g.fillStyle = '#4ee6ff'; g.fillText('CH2 5V', 140, 26);
    g.fillStyle = '#c9d6e8'; g.fillText('1ms DEMO', 448, 26);
    ctx.resetTransform(); ctx.clearRect(bounds.x, bounds.y, bounds.w, bounds.h);
    drawQuad(ctx, screen, 640, 400, points);
    lastPhase = phase; canvas.dataset.frameCount = String(++frames); canvas.dataset.wavePhase = phase.toFixed(3);
  };
  // `force`: the canvas was resized and must be drawn again even if the still wave is already shown.
  const sync = (force = false) => {
    clearInterval(timer); timer = undefined;
    if (!points || document.hidden || !desktop.matches) return;
    const still = motion.matches || paused || covered();
    canvas.dataset.covered = String(still && !motion.matches);
    if (force || !motion.matches || lastPhase !== 0) draw();
    // Each tick re-reads the media query: a late `change` event must not keep the wave moving.
    if (!still) timer = setInterval(() => { if (motion.matches) { clearInterval(timer); timer = undefined; draw(); } else draw(); }, 50);
  };
  const onChange = () => sync();
  document.addEventListener('visibilitychange', onChange); motion.addEventListener('change', onChange); desktop.addEventListener('change', onChange);
  // A panel that opens, closes or grows can cover or uncover the scope.
  const panels = new ResizeObserver(onChange); for (const el of blockers()) panels.observe(el);
  return {
    setAnchors(anchors: Anchors | null) {
      points = anchors?.scope ?? null;
      const w = Math.round(innerWidth * devicePixelRatio), h = Math.round(innerHeight * devicePixelRatio);
      // The same size (the camera moving): clear the old picture instead of reallocating the canvas.
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; } else { ctx.resetTransform(); ctx.clearRect(bounds.x, bounds.y, bounds.w, bounds.h); }
      if (points) { const xs = points.map(p => p[0]), ys = points.map(p => p[1]); bounds = { x: Math.min(...xs) - 2, y: Math.min(...ys) - 2, w: Math.max(...xs) - Math.min(...xs) + 4, h: Math.max(...ys) - Math.min(...ys) + 4 }; }
      sync(true);
    },
    /** Hold one still frame, e.g. while the landing page covers the desk. */
    setPaused(value: boolean) { if (value !== paused) { paused = value; sync(); } },
    dispose() { clearInterval(timer); panels.disconnect(); document.removeEventListener('visibilitychange', onChange); motion.removeEventListener('change', onChange); desktop.removeEventListener('change', onChange); ctx.resetTransform(); ctx.clearRect(0, 0, canvas.width, canvas.height); },
  };
}
