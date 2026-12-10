import type { AgentNode, AgentProgress, LogLine, Phase, Result } from '../api/types';
import { connections, validationStats } from '../api/types';
import type { Anchors } from './renderStill';
import { boxOf, drawQuad } from './quad';
import type { Box } from './quad';
import { DICTS, nodeName } from '../i18n';
import type { Dict } from '../i18n';

/** A monitor line, already worded in the UI language. */
export type MonitorLine = { text: string; level: LogLine['level'] };

export function createOverlay(canvas: HTMLCanvasElement) {
  const ctx = canvas.getContext('2d')!;
  const term = document.createElement('canvas'); term.width = 1240; term.height = 720;
  const tg = term.getContext('2d')!;
  const paper = document.createElement('canvas'); paper.width = 620; paper.height = 806;
  const pg = paper.getContext('2d')!;
  let anchors: Anchors | null = null, logs: MonitorLine[] = [], L: Dict = DICTS.tr, cursor = true, paperK = 0, result: Result | null = null;
  let phase: Phase = 'idle', agent: AgentProgress | null = null, completed: string[] = [], nodes: Record<string, AgentNode> = {};
  // `dirty`: the terminal's words changed; `paperDirty`: the paper moved or changed.
  let dirty = true, paperDirty = true, moved = false, booting = false, lastSecond = -1;
  // The areas drawn last time. A redraw clears only what changed (and whatever overlaps it), so a
  // cursor blink does not repaint the paper and the paper rising does not repaint the terminal: less
  // of the canvas changes, so less of the blurred glass over it is blurred again.
  let termDrawn: Box | null = null, paperDrawn: Box | null = null;
  const union = (a: Box | null, b: Box | null): Box | null => !a ? b : !b ? a : [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])];
  const meets = (a: Box | null, b: Box | null) => !!a && !!b && a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
  const clear = (box: Box | null) => { if (box) ctx.clearRect(box[0], box[1], box[2] - box[0], box[3] - box[1]); };
  const working = () => ['selecting_parts', 'planning_wiring', 'validating', 'printing'].includes(phase);
  const colors = { info: '#9fb8b3', ok: '#46e3c8', fix: '#46e3c8', warn: '#ffb547' };
  const quad = () => {
    const base = anchors!.paperBase, top = 0.01 + paperK * 0.22;
    return { top, tl: base(-0.1, top), tr: base(0.1, top), bl: base(-0.1, 0), br: base(0.1, 0) };
  };
  // The agents' state, for the header status and as data attributes (browser tests read them).
  const trackFlow = () => {
    canvas.dataset.flowRunning = Object.entries(nodes).filter(([, n]) => n.status === 'running' && !n.skipped).map(([node]) => node).join(' ');
    canvas.dataset.flowRetries = String(Object.values(nodes).reduce((n, node) => n + node.retries, 0));
  };
  const draw = () => {
    // Hidden or unplaced: clear, and draw everything again when shown.
    if (!anchors || document.hidden) { clear(union(termDrawn, paperDrawn)); termDrawn = paperDrawn = null; dirty = paperDirty = true; return; }
    const second = agent && working() ? Math.floor((performance.now() - agent.startedAt) / 1000) : 0;
    canvas.dataset.agentElapsed = String(second);
    const termChanged = dirty || second !== lastSecond;
    if (termChanged) {
    dirty = false; lastSecond = second;
    tg.fillStyle = '#06110f'; tg.fillRect(0, 0, 1240, 720);
    tg.fillStyle = '#0d1a18'; tg.fillRect(0, 0, 1240, 54);
    ['#ff5f57', '#febc2e', '#28c840'].forEach((color, i) => { tg.fillStyle = color; tg.beginPath(); tg.arc(30 + i * 28, 27, 8, 0, 7); tg.fill(); });
    tg.fillStyle = '#7f9c97'; tg.font = '500 24px "JetBrains Mono", monospace'; tg.fillText(L.desk.header, 120, 35);
    // Header status: the agent at work and the time, or what the desk waits for. The log below is the story.
    const elapsed = `${String(Math.floor(second / 60)).padStart(2, '0')}:${String(second % 60).padStart(2, '0')}`;
    const status = booting ? L.desk.booting : working() && phase !== 'printing' && agent ? `${nodeName(L, agent.node)} · ${elapsed}` : L.desk.titles[phase];
    const tone = booting ? '#ffb547' : phase === 'ready' ? '#46e3c8' : phase === 'idle' ? '#7f9c97' : '#ffb547';
    tg.font = '600 24px "JetBrains Mono", monospace'; tg.textAlign = 'right';
    const statusW = Math.min(tg.measureText(status).width, 760);
    tg.fillStyle = tone; tg.fillText(status, 1206, 36, 760);
    if ((booting || phase !== 'idle') && (phase === 'ready' || cursor)) { tg.beginPath(); tg.arc(1206 - statusW - 20, 28, 7, 0, 7); tg.fill(); }
    tg.textAlign = 'left';
    trackFlow();
    // The terminal: the `$ maker run` line stays on top, then the run's newest lines wrapped to the
    // screen, then the cursor.
    tg.font = '400 30px "JetBrains Mono", monospace';
    const wrap = (lines: typeof logs) => {
      const rows: { text: string; color: string }[] = [];
      for (const line of lines) {
        const color = line.text.startsWith('$') ? '#eef3f2' : colors[line.level];
        let text = '';
        for (const word of line.text.split(' ')) { if (tg.measureText(`${text} ${word}`).width > 1172 && text) { rows.push({ text, color }); text = ''; } text += (text ? ' ' : '') + word; }
        if (text) rows.push({ text, color });
      }
      return rows;
    };
    let runAt = -1;
    for (let i = logs.length - 1; i >= 0; i--) if (logs[i].text.startsWith('$')) { runAt = i; break; }
    const head = runAt < 0 ? [] : wrap([logs[runAt]]);
    const shown = [...head, ...wrap(logs.slice(runAt + 1).slice(-14)).slice(head.length - 13)];
    shown.forEach((row, i) => { tg.fillStyle = row.color; tg.fillText(row.text, 34, 104 + i * 44, 1172); });
    if (cursor && phase !== 'ready') { tg.fillStyle = '#46e3c8'; tg.fillRect(34, 104 + shown.length * 44 - 26, 16, 32); }
    }
    const q = result && paperK > 0 ? quad() : null;
    const termBox = boxOf(anchors.screen), paperBox = q && boxOf([q.tl, q.tr, q.bl, q.br]);
    let box = union(termChanged || moved ? union(termDrawn, termBox) : null, paperDirty ? union(paperDrawn, paperBox) : null);
    moved = false;
    // Whatever the cleared area touches is drawn again whole, so its edges are never painted twice.
    for (let pass = 0; pass < 2; pass++) { if (meets(box, termBox)) box = union(box, termBox); if (meets(box, paperBox)) box = union(box, paperBox); }
    paperDirty = false; termDrawn = termBox; paperDrawn = paperBox;
    if (!box) return;
    clear(box);
    if (meets(box, termBox)) drawQuad(ctx, term, 1240, 720, anchors.screen, 24);
    if (q && meets(box, paperBox)) drawQuad(ctx, paper, 620, Math.min(806, 806 * q.top / 0.26), [q.tl, q.tr, q.bl, q.br], 8);
  };
  const redrawPaper = () => {
    if (!result) return;
    pg.fillStyle = '#fbfaf6'; pg.fillRect(0, 0, 620, 806);
    pg.fillStyle = '#5a6474'; pg.font = '500 26px "JetBrains Mono", monospace'; pg.fillText(L.desk.paperHead, 44, 70);
    pg.fillStyle = '#1a1f27'; pg.font = '700 36px Inter, sans-serif'; pg.fillText(result.bom.project_summary.slice(0, 25), 44, 140);
    pg.font = '400 26px Inter, sans-serif'; pg.fillText(L.desk.paperCounts(result.bom.components.reduce((n, p) => n + p.quantity, 0), connections(result.wiring).length), 44, 186);
    if (!validationStats(result.validation).errors.length) {
      pg.save(); pg.translate(470, 100); pg.rotate(-0.12); pg.strokeStyle = '#0e8a78'; pg.lineWidth = 4; pg.strokeRect(-90, -30, 180, 56);
      pg.fillStyle = '#0e8a78'; pg.font = '600 20px "JetBrains Mono", monospace'; pg.textAlign = 'center'; pg.fillText(L.desk.stamp, 0, 4); pg.restore();
    }
    pg.font = '400 22px Inter, sans-serif';
    result.bom.components.slice(0, 9).forEach((part, i) => { pg.fillStyle = '#3d4a57'; pg.fillText(`${part.quantity} × ${part.name ?? part.id}`.slice(0, 38), 44, 270 + i * 52); });
  };
  const timer = setInterval(() => { if (!anchors || document.hidden) return; cursor = !cursor; dirty = true; draw(); }, 530);
  return {
    setAnchors(value: Anchors | null) {
      anchors = value; canvas.dataset.anchored = value ? 'true' : 'false';
      const w = Math.round(innerWidth * devicePixelRatio), h = Math.round(innerHeight * devicePixelRatio);
      // A new size clears the canvas; the same size (the camera moving) only moves what is drawn.
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; termDrawn = paperDrawn = null; dirty = true; } else moved = true;
      paperDirty = true; draw();
    },
    /** While the landing page covers the desk, the monitor's header says the workshop is starting. */
    setBooting(value: boolean) { if (value !== booting) { booting = value; dirty = true; draw(); } },
    setLogs(value: MonitorLine[]) { logs = value; dirty = true; draw(); },
    setStrings(value: Dict) { L = value; dirty = paperDirty = true; redrawPaper(); draw(); },
    setRun(value: { phase: Phase; agent: AgentProgress | null; completed: string[]; nodes: Record<string, AgentNode> }) { phase = value.phase; agent = value.agent; completed = value.completed; nodes = value.nodes; dirty = true; canvas.dataset.agentName = agent ? nodeName(L, agent.node) : ''; canvas.dataset.phase = phase; canvas.dataset.completedSteps = String(agent?.completed ?? 0); draw(); },
    setResult(value: Result | null) { result = value; paperDirty = true; redrawPaper(); draw(); },
    setPaper(value: number) { if (value === paperK) return; paperK = value; paperDirty = true; draw(); },
    hit(x: number, y: number) {
      if (!anchors || paperK < 0.99 || !result) return false;
      const q = quad(), points = [q.bl, q.br, q.tr, q.tl]; let inside = false;
      x *= devicePixelRatio; y *= devicePixelRatio;
      for (let i = 0, j = 3; i < 4; j = i++) { const [xi, yi] = points[i], [xj, yj] = points[j]; if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside; }
      return inside;
    },
    dispose() { clearInterval(timer); ctx.clearRect(0, 0, canvas.width, canvas.height); },
  };
}
