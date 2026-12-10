import { useCallback, useEffect, useReducer, useRef } from 'react';
import type { AgentNode, AgentProgress, Bom, Wiring, Validation, Result, Phase, LogLine, StreamEvent, Constraints, Pending, ProductSpec, ErrorInfo } from '../api/types';
import { DeskError, replanWiring, streamResume, streamRun } from '../api/stream';

const STOP_WORDS = new Set(['a', 'an', 'the', 'that', 'with', 'and', 'for', 'my', 'to', 'of', 'in', 'on', 'when', 'bir', 've', 'ile', 'icin', 'bu', 'olan']);
/** The terminal's `$ maker run <slug>`: the description's first three words, ASCII, kebab-case. */
export const runSlug = (description: string) => description.toLocaleLowerCase('tr')
  .replace(/[çğıöşü]/g, c => ({ ç: 'c', ğ: 'g', ı: 'i', ö: 'o', ş: 's', ü: 'u' })[c] ?? c)
  .normalize('NFKD').replace(/[^a-z0-9\s-]/g, ' ').split(/\s+/).filter(w => w && !STOP_WORDS.has(w)).slice(0, 3).join('-').slice(0, 32) || 'project';

type State = { phase: Phase; agent: AgentProgress | null; nodes: Record<string, AgentNode>; bom: Bom | null; wiring: Wiring | null; validation: Validation | null; result: Result | null; logs: LogLine[]; error: ErrorInfo | null; completed: string[]; description: string; pending: Pending | null };
const initial: State = { phase: 'idle', agent: null, nodes: {}, bom: null, wiring: null, validation: null, result: null, logs: [{ key: 'idle', level: 'ok' }], error: null, completed: [], description: '', pending: null };
type Action = Exclude<StreamEvent, { type: 'agent' } | { type: 'error' }> | (Extract<StreamEvent, { type: 'agent' }> & { at: number })
  | { type: 'fail'; error: ErrorInfo } | { type: 'start'; description: string } | { type: 'resume' } | { type: 'replan' } | { type: 'printed' } | { type: 'restore'; result: Result; description: string } | { type: 'boot'; line: LogLine };
const log = (state: State, line: LogLine): LogLine[] => [...state.logs.slice(-199), line];
/** Track each node for the monitor's agent flow: starts, repairs sent back, skips. */
function trackNode(nodes: Record<string, AgentNode>, node: string, change: (old: AgentNode) => AgentNode) {
  return { ...nodes, [node]: change(nodes[node] ?? { status: 'done', runs: 0, retries: 0 }) };
}
/** A finished or failed run has no agent at work: stop every pulse, even one whose done event was lost. */
const settle = (nodes: Record<string, AgentNode>) => Object.fromEntries(Object.entries(nodes).map(([node, n]) => [node, n.status === 'running' ? { ...n, status: 'done' as const } : n]));

function reducer(state: State, event: Action): State {
  switch (event.type) {
    case 'start': return { ...initial, description: event.description, phase: 'selecting_parts', logs: [{ key: 'run', level: 'info', slug: runSlug(event.description) }] };
    case 'agent': return { ...state, nodes: trackNode(state.nodes, event.node, old => event.status === 'start' ? { ...old, status: 'running', runs: old.runs + 1 } : { ...old, status: 'done' }), agent: { node: event.node, status: event.status, startedAt: event.status === 'start' ? event.at : state.agent?.startedAt ?? event.at, completed: (state.agent?.completed ?? 0) + (event.status === 'done' ? 1 : 0) } };
    case 'step': return event.status === 'done' ? { ...state, completed: [...new Set([...state.completed, event.step])] } : { ...state, phase: ({ parts: 'selecting_parts', wiring: 'planning_wiring', validate: 'validating', print: 'printing' } as const)[event.step] };
    case 'log': {
      const { type: _type, ...line } = event;
      const node = typeof line.node === 'string' ? line.node : '';
      const nodes = !node ? state.nodes : line.key === 'retry' ? trackNode(state.nodes, node, old => ({ ...old, retries: old.retries + 1 }))
        : line.key === 'skipped' ? trackNode(state.nodes, node, old => ({ ...old, skipped: String(line.reason ?? '') })) : state.nodes;
      return { ...state, nodes, logs: log(state, line) };
    }
    case 'bom': return { ...state, bom: event.data };
    case 'wiring': return { ...state, wiring: event.data };
    case 'validation': return { ...state, validation: event.data };
    case 'interrupt':
      if (event.stage === 'spec' && event.spec) return { ...state, phase: 'asking', agent: null, pending: { thread_id: event.thread_id, stage: 'spec', spec: event.spec } };
      if (event.stage === 'bom' && event.data) return { ...state, phase: 'approving', agent: null, bom: event.data.bom, wiring: null, validation: null, pending: { thread_id: event.thread_id, stage: 'bom', plan: event.data } };
      return state;
    case 'resume': return { ...state, phase: 'selecting_parts', pending: null };
    // New wiring for an edited parts list: the parts step stays done, the wiring is planned again.
    case 'replan': return { ...state, phase: 'planning_wiring', agent: null, nodes: Object.fromEntries(Object.entries(state.nodes).filter(([node]) => !node.startsWith('wiring_'))), error: null, result: null, wiring: null, validation: null, completed: ['parts'], logs: log(state, { key: 'replan', level: 'info' }) };
    case 'done': return { ...state, phase: 'printing', nodes: settle(state.nodes), result: event.data, bom: event.data.bom, wiring: event.data.wiring, validation: event.data.validation };
    case 'printed': return { ...state, phase: 'ready', completed: ['parts', 'wiring', 'validate', 'print'], logs: log(state, { key: 'printed', level: 'ok' }) };
    case 'fail': return { ...state, phase: 'error', pending: null, nodes: settle(state.nodes), error: event.error, logs: log(state, { key: 'error', level: 'warn', error: event.error }) };
    // The opening boot lines replace the idle line; once a run has started they are not added.
    case 'boot': return state.phase !== 'idle' ? state : { ...state, logs: state.logs.length === 1 && state.logs[0].key === 'idle' ? [event.line] : log(state, event.line) };
    case 'restore': return { ...initial, phase: 'ready', description: event.description, result: event.result, bom: event.result.bom, wiring: event.result.wiring, validation: event.result.validation, completed: ['parts', 'wiring', 'validate', 'print'] };
  }
}

type Run = (signal: AbortSignal, onEvent: (event: StreamEvent) => void) => Promise<void>;
const infoOf = (error: unknown): ErrorInfo => error instanceof DeskError ? error.info : { code: 'failed' };

export function useRunStore() {
  const [state, dispatch] = useReducer(reducer, initial);
  const controller = useRef<AbortController | null>(null);
  const busyRef = useRef(false);
  const busy = ['selecting_parts', 'planning_wiring', 'validating', 'printing'].includes(state.phase);
  useEffect(() => () => controller.current?.abort(), []);
  const fresh = () => { controller.current?.abort(); const abort = new AbortController(); controller.current = abort; return abort; };

  // One stream at a time. A spec pause without questions goes on by itself: only questions need the user.
  const follow = async (stream: Run) => {
    const abort = fresh();
    let paused: Pending | null = null;
    const handle = (event: StreamEvent) => {
      if (event.type === 'error') { busyRef.current = false; dispatch({ type: 'fail', error: event.code === 'generation_failed' ? { code: 'generation' } : { code: 'server', detail: event.message } }); return; }
      if (event.type === 'interrupt') paused = event.stage === 'spec' && event.spec ? { thread_id: event.thread_id, stage: 'spec', spec: event.spec } : event.stage === 'bom' && event.data ? { thread_id: event.thread_id, stage: 'bom', plan: event.data } : null;
      dispatch(event.type === 'agent' ? { ...event, at: performance.now() } : event);
    };
    try { await stream(abort.signal, handle); }
    catch (error) {
      if (!abort.signal.aborted) { busyRef.current = false; dispatch({ type: 'fail', error: infoOf(error) }); }
      return;
    }
    const pause = paused as Pending | null;
    if (!pause || abort.signal.aborted) return;
    busyRef.current = false;
    if (pause.stage === 'spec' && !pause.spec.clarifying_questions?.length) void resume(pause.thread_id, { spec: null });
  };

  const resume = async (threadId: string, edits: { spec?: ProductSpec | null; bom?: Bom | null }) => {
    if (busyRef.current) return;
    busyRef.current = true;
    dispatch({ type: 'resume' });
    await follow((signal, onEvent) => streamResume(threadId, edits, signal, onEvent));
  };

  /** `demo`: the URL of a recorded stream to replay instead of a request. */
  const start = async (description: string, constraints: Constraints, depth: string, demo: string | null, approve: ('spec' | 'bom')[]) => {
    if (busyRef.current) return;
    busyRef.current = true;
    dispatch({ type: 'start', description });
    if (!demo) { await follow((signal, onEvent) => streamRun(description, constraints, depth, approve, signal, onEvent)); return; }
    await follow(async (signal, onEvent) => {
      const response = await fetch(demo, { signal });
      if (!response.ok) throw new DeskError({ code: 'demo' });
      const events: StreamEvent[] = await response.json();
      for (const event of events) {
        await new Promise<void>((resolve, reject) => {
          const cancel = () => { clearTimeout(timer); reject(new DOMException('Aborted', 'AbortError')); };
          const timer = setTimeout(() => { signal.removeEventListener('abort', cancel); resolve(); }, event.type === 'log' ? 350 : 100);
          signal.addEventListener('abort', cancel, { once: true });
        });
        if (signal.aborted) return;
        onEvent(event);
      }
    });
  };

  /** The user's answers to the spec writer's questions, in question order. All blank: the spec as it is. */
  const answer = (answers: string[]) => {
    const pending = state.pending;
    if (pending?.stage !== 'spec') return;
    const questions = pending.spec.clarifying_questions ?? [];
    const filled = questions.map((question, i) => ({ question, answer: answers[i]?.trim() ?? '' }));
    void resume(pending.thread_id, { spec: filled.some(a => a.answer) ? { ...pending.spec, answers: filled } : null });
  };
  /** Approve the paused parts list; `bom` is the edited list, null keeps the model's. */
  const approveParts = (bom: Bom | null) => {
    const pending = state.pending;
    if (pending?.stage !== 'bom') return;
    void resume(pending.thread_id, { bom });
  };
  /** New wiring for an edited parts list of a finished plan. */
  const replan = async (bom: Bom, constraints: Constraints, depth: string) => {
    if (busyRef.current) return;
    busyRef.current = true;
    const abort = fresh();
    dispatch({ type: 'replan' });
    dispatch({ type: 'bom', data: bom });
    try {
      const result = await replanWiring(bom, constraints, depth, abort.signal);
      if (abort.signal.aborted) return;
      dispatch({ type: 'step', step: 'wiring', status: 'done' });
      dispatch({ type: 'validation', data: result.validation });
      const stats = Object.values(result.validation);
      dispatch({ type: 'log', level: stats.some(v => v.errors.length || v.warnings.length) ? 'warn' : 'ok', key: 'summary', errors: stats.reduce((n, v) => n + v.errors.length, 0), warnings: stats.reduce((n, v) => n + v.warnings.length, 0) });
      dispatch({ type: 'step', step: 'validate', status: 'done' });
      dispatch({ type: 'step', step: 'print', status: 'start' });
      dispatch({ type: 'done', data: result });
    } catch (error) {
      if (!abort.signal.aborted) { busyRef.current = false; dispatch({ type: 'fail', error: infoOf(error) }); }
    }
  };
  const printed = useCallback(() => { busyRef.current = false; dispatch({ type: 'printed' }); }, []);
  const cancel = () => { controller.current?.abort(); busyRef.current = false; dispatch({ type: 'fail', error: { code: 'cancelled' } }); };
  return { state, busy, start, answer, approveParts, replan, cancel, printed, restore: (result: Result, description: string) => dispatch({ type: 'restore', result, description }), boot: useCallback((line: LogLine) => dispatch({ type: 'boot', line }), []) };
}
