import { useEffect, useRef, useState } from 'react';
import type { AgentNode, AgentProgress, LogLine, Phase, Result } from '../api/types';
import { fallbackAnchors, renderDesk } from '../scene/renderStill';
import { createOverlay } from '../scene/overlay';
import { animate, ease } from '../scene/tween';
import { createOscilloscope } from '../scene/oscilloscope';
import { logText, useI18n } from '../i18n';

export function DeskScene({ logs, result, phase, agent, completed, nodes, onPrinted, onOpen }: { logs: LogLine[]; result: Result | null; phase: Phase; agent: AgentProgress | null; completed: string[]; nodes: Record<string, AgentNode>; onPrinted: () => void; onOpen: () => void }) {
  const { L } = useI18n();
  const canvas = useRef<HTMLCanvasElement>(null), fx = useRef<HTMLCanvasElement>(null), scopeFx = useRef<HTMLCanvasElement>(null);
  const overlay = useRef<ReturnType<typeof createOverlay>>();
  const labels = useRef(L.desk.scene); labels.current = L.desk.scene;
  const setDeskLabels = useRef<(next: typeof L.desk.scene) => void>();
  const [loading, setLoading] = useState(true), [fallback, setFallback] = useState(false);
  useEffect(() => {
    const drawing = createOverlay(fx.current!); overlay.current = drawing;
    const scope = createOscilloscope(scopeFx.current!, () => [...document.querySelectorAll('.stage > .win')]);
    let dispose = () => {}, cancelled = false, started = false;
    const desktop = matchMedia('(min-width: 980px)');
    const start = () => {
      if (cancelled || started || !desktop.matches) { setLoading(false); return; }
      started = true;
      const place = (anchors: ReturnType<ReturnType<typeof fallbackAnchors>>) => { drawing.setAnchors(anchors); scope.setAnchors(anchors); };
      try { const desk = renderDesk(canvas.current!, place, labels.current); dispose = desk.dispose; setDeskLabels.current = desk.setLabels; setFallback(false); }
      catch {
        setFallback(true);
        // The captured still keeps the live monitor, scope and printer paper on top of it.
        try {
          const anchors = fallbackAnchors(labels.current);
          let timer: ReturnType<typeof setTimeout>;
          const resize = () => { clearTimeout(timer); timer = setTimeout(() => place(anchors()), 200); };
          place(anchors()); window.addEventListener('resize', resize);
          dispose = () => { clearTimeout(timer); window.removeEventListener('resize', resize); };
        } catch { /* the still alone */ }
      }
      setLoading(false);
    };
    // Let fonts load, but never hold the interface behind a blocked font request.
    const timer = setTimeout(start, 1200);
    document.fonts.ready.then(() => { clearTimeout(timer); if (canvas.current?.dataset.renderCount) return; start(); });
    const mediaChange = () => { if (desktop.matches) start(); else { dispose(); dispose = () => {}; setDeskLabels.current = undefined; started = false; drawing.setAnchors(null); scope.setAnchors(null); } };
    desktop.addEventListener('change', mediaChange);
    return () => { cancelled = true; clearTimeout(timer); desktop.removeEventListener('change', mediaChange); dispose(); drawing.dispose(); scope.dispose(); overlay.current = undefined; };
  }, []);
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
    <div className="desk-background" aria-hidden="true" />
    <canvas id="scene" ref={canvas} aria-hidden="true" style={{ visibility: fallback ? 'hidden' : undefined }} />
    <canvas id="scopeFx" ref={scopeFx} aria-hidden="true" />
    <canvas id="fx" ref={fx} aria-hidden="true" onClick={event => { if (phase === 'ready' && overlay.current?.hit(event.clientX, event.clientY)) onOpen(); }} onPointerMove={event => { event.currentTarget.style.cursor = overlay.current?.hit(event.clientX, event.clientY) ? 'pointer' : 'default'; }} />
    <div className="vignette" />
    {loading && <div id="loading" role="status">{L.desk.loading}</div>}
    {fallback && <span className="fallback-label">{L.desk.fallback}</span>}
  </>;
}
