import type { AgentProgress, Phase, Bom, Wiring, Validation } from '../api/types';
import { connections, validationStats } from '../api/types';
import { nodeName, useI18n } from '../i18n';

const steps = [
  { id: 'parts', phase: 'selecting_parts' },
  { id: 'wiring', phase: 'planning_wiring' },
  { id: 'validate', phase: 'validating' },
  { id: 'print', phase: 'printing' },
] as const;

export function AgentSteps({ phase, completed, agent, bom, wiring, validation }: { phase: Phase; completed: string[]; agent: AgentProgress | null; bom: Bom | null; wiring: Wiring | null; validation: Validation | null }) {
  const { L } = useI18n();
  const stats = validationStats(validation);
  const titles = { parts: L.steps.parts, wiring: L.steps.wiring, validate: L.steps.validate, print: L.steps.print };
  const working = { parts: L.steps.partsWork, wiring: L.steps.wiringWork, validate: L.steps.validateWork, print: L.steps.printWork };
  const summaries = {
    parts: L.steps.partsDone(bom?.components.reduce((n, p) => n + p.quantity, 0) ?? 0), wiring: L.steps.wiringDone(connections(wiring).length),
    validate: L.steps.validateDone(stats.passed, stats.total, stats.warnings.length), print: L.steps.printDone,
  };
  // The parts step covers the spec writer, research, part finder, parts designer and their checks:
  // the agent at work is named under it. A paused plan waits in the parts step.
  const waiting = phase === 'asking' ? L.steps.asking : phase === 'approving' ? L.steps.approving : '';
  return <div className="steps" aria-label={L.steps.label}>{steps.map(step => {
    const done = completed.includes(step.id), paused = !!waiting && step.id === 'parts', active = (phase === step.phase || paused) && !done;
    const live = active && agent?.status === 'start' && step.id !== 'print' ? L.steps.agentWorking(nodeName(L, agent.node)) : working[step.id];
    return <div className={`step ${done ? 'done' : active ? 'on' : ''}`} key={step.id} aria-current={active ? 'step' : undefined}><span className="ico" aria-hidden="true" /><div><b>{titles[step.id]}</b><span>{done ? summaries[step.id] : paused ? waiting : active ? live : phase === 'error' ? L.steps.stopped : L.steps.queued}</span></div></div>;
  })}</div>;
}
