import type { AgentNode, AgentProgress, LogLine, Phase, Result } from '../api/types';
import { connections, validationStats } from '../api/types';
import type { Anchors, Point } from './renderStill';
import { DICTS, nodeName } from '../i18n';
import type { Dict } from '../i18n';

/** A monitor line, already worded in the UI language. */
export type MonitorLine = { text: string; level: LogLine['level'] };

/** The graph's stages and their agents in run order. Optional agents show once they run. */
const FLOW = [
  { id: 'spec', rows: ['spec_designer', 'spec_checks', 'spec_approval'] },
  { id: 'research', rows: ['research_search', 'research_designer', 'research_checks'] },
  { id: 'parts', rows: ['bom_designer', 'bom_checks', 'parts_finder', 'bom_reviewer', 'bom_approval'] },
  { id: 'wiring', rows: ['wiring_designer', 'wiring_checks', 'wiring_reviewer'] },
] as const;
const OPTIONAL = new Set<string>(['spec_approval', 'parts_finder', 'bom_approval']);

export function createOverlay(canvas: HTMLCanvasElement) {
  const ctx = canvas.getContext('2d')!;
  const term = document.createElement('canvas'); term.width = 1240; term.height = 720;
  const tg = term.getContext('2d')!;
  const paper = document.createElement('canvas'); paper.width = 620; paper.height = 806;
  const pg = paper.getContext('2d')!;
  let anchors: Anchors | null = null, logs: MonitorLine[] = [], L: Dict = DICTS.tr, cursor = true, paperK = 0, result: Result | null = null;
  let phase: Phase = 'idle', agent: AgentProgress | null = null, completed: string[] = [], nodes: Record<string, AgentNode> = {};
  let dirty = true, lastSecond = -1;
  const working = () => ['selecting_parts', 'planning_wiring', 'validating', 'printing'].includes(phase);
  const colors = { info: '#9fb8b3', ok: '#46e3c8', fix: '#46e3c8', warn: '#ffb547' };
  const affine = (img: HTMLCanvasElement, sw: number, sh: number, a: Point, b: Point, c: Point) => {
    ctx.setTransform((b[0] - a[0]) / sw, (b[1] - a[1]) / sw, (c[0] - a[0]) / sh, (c[1] - a[1]) / sh, a[0], a[1]);
    ctx.drawImage(img, 0, 0, sw, sh, 0, 0, sw, sh); ctx.resetTransform();
  };
  const quad = () => {
    const base = anchors!.paperBase, top = 0.01 + paperK * 0.22;
    return { top, tl: base(-0.1, top), tr: base(0.1, top), bl: base(-0.1, 0), br: base(0.1, 0) };
  };
  // The agent flow: one card per graph stage with its agents in order, then the output card. Running:
  // amber, pulsing with the cursor blink. Done: teal check. Skipped: grey dash. ↺n: sent back n times.
  const drawFlow = () => {
    const top = 178, height = 292, gap = 22, cardW = 228, outW = 1172 - 4 * cardW - 4 * gap;
    const rowsOf = (card: typeof FLOW[number]) => card.rows.filter(node => !OPTIONAL.has(node) || nodes[node]);
    const state = (node: string) => nodes[node]?.skipped ? 'skipped' : nodes[node]?.status ?? 'pending';
    const cards = [...FLOW.map(card => ({ title: L.desk.flow[card.id], rows: rowsOf(card).map(node => ({ label: L.desk.short[node] ?? node, state: state(node), retries: nodes[node]?.retries ?? 0, human: node.endsWith('_approval') })) })),
      { title: L.desk.stages.print, rows: [
        { label: L.desk.validating, state: completed.includes('validate') ? 'done' : phase === 'validating' ? 'running' : 'pending', retries: 0, human: false },
        { label: L.desk.printing, state: completed.includes('print') ? 'done' : phase === 'printing' ? 'running' : 'pending', retries: 0, human: false },
      ] }];
    const seenFrom = (i: number) => cards.slice(i).some(card => card.rows.some(r => r.state !== 'pending'));
    let x = 34;
    cards.forEach((card, i) => {
      const w = i < 4 ? cardW : outW;
      const running = card.rows.some(r => r.state === 'running'), seen = card.rows.some(r => r.state !== 'pending');
      // Finished: nothing runs and every agent ran, or a later stage already started.
      const done = seen && !running && (card.rows.every(r => r.state !== 'pending') || seenFrom(i + 1));
      tg.fillStyle = running ? '#122421' : '#0b1816'; tg.strokeStyle = running ? '#ffb547' : done ? '#2f8f80' : '#1f3430'; tg.lineWidth = running ? 3 : 2;
      tg.beginPath(); tg.roundRect(x, top, w, height, 14); tg.fill(); tg.stroke();
      tg.fillStyle = running ? '#ffb547' : done ? '#46e3c8' : '#6e8580'; tg.font = '700 20px "JetBrains Mono", monospace'; tg.fillText(card.title, x + 16, top + 34, w - 32);
      card.rows.forEach((row, k) => {
        const cy = top + 74 + k * 44, gx = x + 26;
        if (k) { tg.strokeStyle = card.rows[k - 1].state === 'done' ? '#2f8f80' : '#22342f'; tg.lineWidth = 2; tg.beginPath(); tg.moveTo(gx, cy - 34); tg.lineTo(gx, cy - 11); tg.stroke(); }
        if (row.state === 'running') {
          if (cursor) { tg.fillStyle = 'rgba(255,181,71,.25)'; tg.beginPath(); tg.arc(gx, cy, 15, 0, 7); tg.fill(); }
          tg.fillStyle = '#ffb547'; tg.beginPath(); tg.arc(gx, cy, 8, 0, 7); tg.fill();
        } else if (row.state === 'done') {
          tg.fillStyle = '#46e3c8'; tg.beginPath(); tg.arc(gx, cy, 10, 0, 7); tg.fill();
          tg.strokeStyle = '#06110f'; tg.lineWidth = 3; tg.beginPath(); tg.moveTo(gx - 5, cy); tg.lineTo(gx - 1, cy + 4); tg.lineTo(gx + 5, cy - 4); tg.stroke();
        } else if (row.state === 'skipped') {
          tg.strokeStyle = '#4d625d'; tg.lineWidth = 3; tg.beginPath(); tg.moveTo(gx - 6, cy); tg.lineTo(gx + 6, cy); tg.stroke();
        } else { tg.strokeStyle = '#2c403b'; tg.lineWidth = 2; tg.beginPath(); tg.arc(gx, cy, 8, 0, 7); tg.stroke(); }
        const badge = row.retries ? `↺${row.retries}` : '';
        tg.font = '500 23px Inter, sans-serif';
        tg.fillStyle = row.state === 'running' ? (row.human ? '#ffb547' : '#eef3f2') : row.state === 'done' ? (row.human ? '#e9c98f' : '#c4d6d2') : '#566b66';
        tg.fillText(row.label, gx + 22, cy + 8, w - 58 - (badge ? 44 : 0));
        if (badge) { tg.fillStyle = '#ffb547'; tg.font = '600 20px "JetBrains Mono", monospace'; tg.textAlign = 'right'; tg.fillText(badge, x + w - 12, cy + 7); tg.textAlign = 'left'; }
      });
      if (i < 4) {
        const ax = x + w + gap / 2, ay = top + height / 2;
        tg.fillStyle = done ? '#46e3c8' : '#2c403b'; tg.beginPath(); tg.moveTo(ax - 5, ay - 9); tg.lineTo(ax + 6, ay); tg.lineTo(ax - 5, ay + 9); tg.fill();
      }
      x += w + gap;
    });
    canvas.dataset.flowRunning = Object.entries(nodes).filter(([, n]) => n.status === 'running' && !n.skipped).map(([node]) => node).join(' ');
    canvas.dataset.flowRetries = String(Object.values(nodes).reduce((n, node) => n + node.retries, 0));
  };
  const draw = () => {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (!anchors || document.hidden) return;
    const second = agent && working() ? Math.floor((performance.now() - agent.startedAt) / 1000) : 0;
    canvas.dataset.agentElapsed = String(second);
    if (dirty || second !== lastSecond) {
    dirty = false; lastSecond = second;
    tg.fillStyle = '#06110f'; tg.fillRect(0, 0, 1240, 720);
    tg.fillStyle = '#0d1a18'; tg.fillRect(0, 0, 1240, 54);
    ['#ff5f57', '#febc2e', '#28c840'].forEach((color, i) => { tg.fillStyle = color; tg.beginPath(); tg.arc(30 + i * 28, 27, 8, 0, 7); tg.fill(); });
    tg.fillStyle = '#7f9c97'; tg.font = '500 24px "JetBrains Mono", monospace'; tg.fillText(L.desk.header, 120, 35);
    const active = working() && phase !== 'printing' && agent ? nodeName(L, agent.node) : L.desk.titles[phase];
    tg.fillStyle = phase === 'error' ? '#ffb547' : '#eef3f2'; tg.font = '600 44px Inter, sans-serif'; tg.fillText(active, 34, 108, 1172);
    tg.font = '400 25px "JetBrains Mono", monospace'; tg.fillStyle = '#7f9c97';
    const elapsed = `${String(Math.floor(second / 60)).padStart(2, '0')}:${String(second % 60).padStart(2, '0')}`;
    tg.fillText(working() ? L.desk.progress(agent?.completed ?? 0, elapsed, agent?.status === 'start') : phase === 'asking' ? L.desk.asking : phase === 'approving' ? L.desk.approving : phase === 'ready' ? L.desk.ready : phase === 'error' ? L.desk.error : L.desk.idle, 34, 150, 1172);
    drawFlow();
    tg.font = '500 20px "JetBrains Mono", monospace'; tg.fillStyle = '#607a74'; tg.fillText(L.desk.logTitle, 34, 514);
    tg.font = '400 26px "JetBrains Mono", monospace';
    const rows: { text: string; level: LogLine['level'] }[] = [];
    for (const line of logs.slice(-4)) {
      let text = '';
      for (const word of line.text.split(' ')) { if (tg.measureText(`${text} ${word}`).width > 1160 && text) { rows.push({ text, level: line.level }); text = ''; } text += (text ? ' ' : '') + word; }
      if (text) rows.push({ text, level: line.level });
    }
    rows.slice(-3).forEach((line, i) => { tg.fillStyle = colors[line.level]; tg.fillText(line.text, 34, 556 + i * 40, 1172); });
    if (cursor && phase !== 'ready') { tg.fillStyle = '#46e3c8'; tg.fillRect(34, 660, 13, 24); }
    }
    affine(term, 1240, 720, ...anchors.screen);
    if (result && paperK > 0) { const q = quad(); affine(paper, 620, Math.min(806, 806 * q.top / 0.26), q.tl, q.tr, q.bl); }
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
    setAnchors(value: Anchors | null) { anchors = value; canvas.dataset.anchored = value ? 'true' : 'false'; canvas.width = Math.round(innerWidth * devicePixelRatio); canvas.height = Math.round(innerHeight * devicePixelRatio); dirty = true; draw(); },
    setLogs(value: MonitorLine[]) { logs = value; dirty = true; draw(); },
    setStrings(value: Dict) { L = value; dirty = true; redrawPaper(); draw(); },
    setRun(value: { phase: Phase; agent: AgentProgress | null; completed: string[]; nodes: Record<string, AgentNode> }) { phase = value.phase; agent = value.agent; completed = value.completed; nodes = value.nodes; dirty = true; canvas.dataset.agentName = agent ? nodeName(L, agent.node) : ''; canvas.dataset.phase = phase; canvas.dataset.completedSteps = String(agent?.completed ?? 0); draw(); },
    setResult(value: Result | null) { result = value; redrawPaper(); draw(); },
    setPaper(value: number) { paperK = value; draw(); },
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
