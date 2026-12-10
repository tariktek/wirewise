import { useEffect, useRef, useState } from 'react';
import type { AgentNode, AgentProgress, LogLine, Phase, Result } from '../api/types';
import { fallbackAnchors, renderDesk } from '../scene/renderStill';
import type { Anchors } from '../scene/renderStill';
import { createOverlay } from '../scene/overlay';
import { animate, ease } from '../scene/tween';
import { createOscilloscope } from '../scene/oscilloscope';
import { logText, useI18n } from '../i18n';

/** Scale `layers` so the monitor's screen (`to`, device pixels) fills the window, or back to the
 *  desk view (`to` null) over `ms`: the camera move done as a zoom, by the compositor alone. */
function zoomLayers(layers: (HTMLElement | null)[], to: Anchors | null, ms: number) {
  let transform = '';
  if (to) {
    const r = devicePixelRatio, xs = to.screen.map(p => p[0] / r), ys = to.screen.map(p => p[1] / r);
    const scale = Math.max(innerWidth / (Math.max(...xs) - Math.min(...xs)), innerHeight / (Math.max(...ys) - Math.min(...ys))) * 1.04;
    const cx = (Math.max(...xs) + Math.min(...xs)) / 2, cy = (Math.max(...ys) + Math.min(...ys)) / 2;
    transform = `translate(${innerWidth / 2 - cx * scale}px, ${innerHeight / 2 - cy * scale}px) scale(${scale})`;
  }
  for (const el of layers) if (el) { el.style.transformOrigin = '0 0'; el.style.transition = ms ? `transform ${ms}ms cubic-bezier(.65,0,.35,1)` : ''; el.style.transform = transform; }
}

/** How the desk is shown: the 3D scene, the 2D still (no WebGL), or none (narrow screens). */
export type DeskMode = '3d' | '2d' | 'none';
/** The landing page: on the monitor (`shown`), pulling back to the desk (`leaving`), gone (`done`). */
export type IntroState = 'shown' | 'leaving' | 'done';

export function DeskScene({ logs, result, phase, agent, completed, nodes, onPrinted, onOpen, intro, onMode, onArrived }: { logs: LogLine[]; result: Result | null; phase: Phase; agent: AgentProgress | null; completed: string[]; nodes: Record<string, AgentNode>; onPrinted: () => void; onOpen: () => void; intro: IntroState; onMode: (mode: DeskMode) => void; onArrived: () => void }) {
  const { L } = useI18n();
  const canvas = useRef<HTMLCanvasElement>(null), fx = useRef<HTMLCanvasElement>(null), scopeFx = useRef<HTMLCanvasElement>(null), backdrop = useRef<HTMLDivElement>(null), shot = useRef<HTMLCanvasElement>(null);
  const overlay = useRef<ReturnType<typeof createOverlay>>();
  const labels = useRef(L.desk.scene); labels.current = L.desk.scene;
  const setDeskLabels = useRef<(next: typeof L.desk.scene) => void>();
  const [loading, setLoading] = useState(true), [fallback, setFallback] = useState(false), [mode, setMode] = useState<DeskMode | null>(null);
  const introRef = useRef(intro); introRef.current = intro;
  const flyIn = useRef<((done: () => void) => void) | null>(null);
  const scopeRef = useRef<ReturnType<typeof createOscilloscope>>();
  useEffect(() => {
    const drawing = createOverlay(fx.current!); overlay.current = drawing;
    const scope = createOscilloscope(scopeFx.current!, () => [...document.querySelectorAll('.stage > .win')]); scopeRef.current = scope;
    scope.setPaused(introRef.current !== 'done');
    let dispose = () => {}, cancelled = false, started = false;
    const desktop = matchMedia('(min-width: 980px)');
    const start = () => {
      if (cancelled || started) return;
      if (!desktop.matches) { setLoading(false); setMode('none'); return; }
      started = true;
      const place = (anchors: Anchors) => { drawing.setAnchors(anchors); scope.setAnchors(anchors); };
      try {
        // While the landing page is up, the camera starts on the monitor's screen, under it.
        const desk = renderDesk(canvas.current!, place, labels.current, introRef.current !== 'done', shot.current!);
        // A GPU too slow for the move: the desk view kept at start is zoomed out from the screen.
        const layers = [shot.current, fx.current, scopeFx.current];
        let zoomTimer: ReturnType<typeof setTimeout> | undefined;
        const slow = (done: () => void, to: Anchors) => {
          zoomLayers(layers, to, 0);
          requestAnimationFrame(() => requestAnimationFrame(() => { zoomLayers(layers, null, 2000); zoomTimer = setTimeout(() => { zoomLayers(layers, null, 0); done(); }, 2000); }));
        };
        dispose = () => { clearTimeout(zoomTimer); zoomLayers(layers, null, 0); desk.dispose(); };
        setDeskLabels.current = desk.setLabels; flyIn.current = done => desk.flyIn(done, slow); setFallback(false); setMode('3d');
      }
      catch {
        setFallback(true); setMode('2d'); flyIn.current = null;
        // The captured still keeps the live monitor, scope and printer paper on top of it.
        try {
          const anchors = fallbackAnchors(labels.current);
          // Without WebGL the camera move is a zoom: the still and its overlays start scaled so the
          // monitor's screen fills the window, and ease back to the desk view.
          const layers = () => [backdrop.current, fx.current, scopeFx.current];
          let zoomed = introRef.current !== 'done', flight: ReturnType<typeof setTimeout> | undefined;
          const zoom = (to: Anchors | null, ms: number) => zoomLayers(layers(), to, ms);
          const placeAll = () => { const now = anchors(); place(now); zoom(zoomed ? now : null, 0); };
          let timer: ReturnType<typeof setTimeout>;
          const resize = () => { clearTimeout(timer); timer = setTimeout(placeAll, 200); };
          placeAll(); window.addEventListener('resize', resize);
          flyIn.current = done => {
            if (!zoomed) { done(); return; }
            zoomed = false;
            const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
            zoom(null, reduced ? 0 : 2200); flight = setTimeout(done, reduced ? 0 : 2200);
          };
          dispose = () => { clearTimeout(timer); clearTimeout(flight); window.removeEventListener('resize', resize); zoom(null, 0); };
        } catch { /* the still alone */ }
      }
      setLoading(false);
    };
    // Let fonts load, but never hold the interface behind a blocked font request.
    const timer = setTimeout(start, 1200);
    document.fonts.ready.then(() => { clearTimeout(timer); if (canvas.current?.dataset.renderCount) return; start(); });
    const mediaChange = () => { if (desktop.matches) start(); else { dispose(); dispose = () => {}; setDeskLabels.current = undefined; flyIn.current = null; started = false; setMode('none'); drawing.setAnchors(null); scope.setAnchors(null); } };
    desktop.addEventListener('change', mediaChange);
    return () => { cancelled = true; clearTimeout(timer); desktop.removeEventListener('change', mediaChange); dispose(); drawing.dispose(); scope.dispose(); overlay.current = undefined; scopeRef.current = undefined; };
  }, []);
  useEffect(() => { if (mode) onMode(mode); }, [mode, onMode]);
  useEffect(() => { overlay.current?.setBooting(intro !== 'done'); scopeRef.current?.setPaused(intro !== 'done'); }, [intro]);
  // Pull back once the landing page has faded (its fade and this wait are both 400 ms).
  useEffect(() => {
    if (intro !== 'leaving' || !mode) return;
    const timer = setTimeout(() => { if (flyIn.current) flyIn.current(onArrived); else onArrived(); }, 400);
    return () => clearTimeout(timer);
  }, [intro, mode, onArrived]);
  useEffect(() => { overlay.current?.setStrings(L); }, [L]);
  // The laptop and the 3D printer screens are part of the scene: one new render when the language changes.
  useEffect(() => { setDeskLabels.current?.(L.desk.scene); }, [L]);
  useEffect(() => { overlay.current?.setLogs(logs.map(line => ({ text: logText(L, line), level: line.level }))); }, [logs, L]);
  useEffect(() => { overlay.current?.setRun({ phase, agent, completed, nodes }); }, [phase, agent, completed, nodes]);
  useEffect(() => { overlay.current?.setResult(result); }, [result]);
  useEffect(() => {
    if (phase === 'printing' && result) return animate(2600, k => overlay.current?.setPaper(ease(k)), onPrinted);
    overlay.current?.setPaper(phase === 'ready' ? 1 : 0);
  }, [phase, result, onPrinted]);
  return <>
    <div className="desk-background" ref={backdrop} aria-hidden="true" />
    <canvas id="scene" ref={canvas} aria-hidden="true" style={{ visibility: fallback ? 'hidden' : undefined }} />
    <canvas id="sceneShot" ref={shot} aria-hidden="true" hidden />
    <canvas id="scopeFx" ref={scopeFx} aria-hidden="true" />
    <canvas id="fx" ref={fx} aria-hidden="true" onClick={event => { if (phase === 'ready' && overlay.current?.hit(event.clientX, event.clientY)) onOpen(); }} onPointerMove={event => { event.currentTarget.style.cursor = overlay.current?.hit(event.clientX, event.clientY) ? 'pointer' : 'default'; }} />
    <div className="vignette" />
    {loading && intro === 'done' && <div id="loading" role="status">{L.desk.loading}</div>}
    {fallback && <span className="fallback-label">{L.desk.fallback}</span>}
  </>;
}
