import type { Anchors, Point } from './renderStill';

/** Animate only the scope's small 2D display. The WebGL workbench remains a still. */
export function createOscilloscope(canvas: HTMLCanvasElement) {
  const ctx = canvas.getContext('2d')!;
  const screen = document.createElement('canvas'); screen.width = 640; screen.height = 400;
  const g = screen.getContext('2d')!;
  const grid = document.createElement('canvas'); grid.width = 640; grid.height = 400;
  const bg = grid.getContext('2d')!;
  bg.fillStyle = '#071019'; bg.fillRect(0, 0, 640, 400); bg.strokeStyle = '#18324a'; bg.lineWidth = 2;
  for (let x = 0; x <= 640; x += 64) { bg.beginPath(); bg.moveTo(x, 40); bg.lineTo(x, 400); bg.stroke(); }
  for (let y = 40; y <= 400; y += 45) { bg.beginPath(); bg.moveTo(0, y); bg.lineTo(640, y); bg.stroke(); }
  let points: Anchors['scope'] | null = null, timer: ReturnType<typeof setInterval> | undefined;
  let bounds = { x: 0, y: 0, w: 0, h: 0 }, frames = 0, lastPhase = -1;
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const desktop = matchMedia('(min-width: 980px)');
  const mix = (a: Point, b: Point, k: number): Point => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k];
  const draw = () => {
    if (!points || document.hidden || !desktop.matches) return;
    const phase = motion.matches ? 0 : performance.now() * 0.0016;
    g.drawImage(grid, 0, 0);
    g.lineWidth = 4; g.strokeStyle = '#ffd23f'; g.shadowColor = '#ffd23f'; g.shadowBlur = 12; g.beginPath();
    for (let x = 0; x <= 640; x += 4) { const y = 150 + Math.sin(x / 640 * Math.PI * 6 + phase) * 60; x ? g.lineTo(x, y) : g.moveTo(x, y); } g.stroke();
    g.strokeStyle = '#4ee6ff'; g.shadowColor = '#4ee6ff'; g.beginPath();
    for (let x = 0; x <= 640; x += 2) { const y = Math.sin(x / 640 * Math.PI * 8 + phase * 0.7) >= 0 ? 280 : 340; x ? g.lineTo(x, y) : g.moveTo(x, y); } g.stroke();
    g.shadowBlur = 0; g.fillStyle = '#0d1b28'; g.fillRect(0, 0, 640, 36);
    g.font = '600 22px "JetBrains Mono", monospace';
    g.fillStyle = '#ffd23f'; g.fillText('CH1 2V', 14, 26); g.fillStyle = '#4ee6ff'; g.fillText('CH2 5V', 140, 26);
    g.fillStyle = '#c9d6e8'; g.fillText('1ms DEMO', 448, 26);
    ctx.resetTransform(); ctx.clearRect(bounds.x, bounds.y, bounds.w, bounds.h);
    const [tl, tr, bl, br] = points;
    ctx.save(); ctx.beginPath(); ctx.moveTo(...tl); ctx.lineTo(...tr); ctx.lineTo(...br); ctx.lineTo(...bl); ctx.closePath(); ctx.clip();
    // Narrow affine strips preserve the screen's perspective and stay inside its bezel.
    for (let i = 0; i < 16; i++) {
      const a = mix(tl, tr, i / 16), b = mix(tl, tr, (i + 1) / 16), c = mix(bl, br, i / 16);
      ctx.setTransform((b[0] - a[0]) / 40, (b[1] - a[1]) / 40, (c[0] - a[0]) / 400, (c[1] - a[1]) / 400, a[0], a[1]);
      ctx.drawImage(screen, i * 40, 0, 40, 400, 0, 0, 40.2, 400);
    }
    ctx.restore();
    lastPhase = phase; canvas.dataset.frameCount = String(++frames); canvas.dataset.wavePhase = phase.toFixed(3);
  };
  // `force`: the canvas was resized and must be drawn again even if the still wave is already shown.
  const sync = (force = false) => {
    clearInterval(timer); timer = undefined;
    if (!points || document.hidden || !desktop.matches) return;
    if (force || !motion.matches || lastPhase !== 0) draw();
    // Each tick re-reads the media query: a late `change` event must not keep the wave moving.
    if (!motion.matches) timer = setInterval(() => { if (motion.matches) { clearInterval(timer); timer = undefined; draw(); } else draw(); }, 50);
  };
  const onChange = () => sync();
  document.addEventListener('visibilitychange', onChange); motion.addEventListener('change', onChange); desktop.addEventListener('change', onChange);
  return {
    setAnchors(anchors: Anchors | null) {
      points = anchors?.scope ?? null;
      canvas.width = Math.round(innerWidth * devicePixelRatio); canvas.height = Math.round(innerHeight * devicePixelRatio);
      if (points) { const xs = points.map(p => p[0]), ys = points.map(p => p[1]); bounds = { x: Math.min(...xs) - 2, y: Math.min(...ys) - 2, w: Math.max(...xs) - Math.min(...xs) + 4, h: Math.max(...ys) - Math.min(...ys) + 4 }; }
      sync(true);
    },
    dispose() { clearInterval(timer); document.removeEventListener('visibilitychange', onChange); motion.removeEventListener('change', onChange); desktop.removeEventListener('change', onChange); ctx.resetTransform(); ctx.clearRect(0, 0, canvas.width, canvas.height); },
  };
}
