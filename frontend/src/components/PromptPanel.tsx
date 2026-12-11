import type { ReactNode } from 'react';
import type { Constraints } from '../api/types';
import { useI18n } from '../i18n';
import { GlassWindow } from './GlassWindow';

export function PromptPanel({ description, onDescription, constraints, onConstraints, busy, waiting, onSubmit, onCancel, demo, notice, plansLeft, collect, children }: { description: string; onDescription: (value: string) => void; constraints: Constraints; onConstraints: (value: Constraints) => void; busy: boolean; waiting: boolean; onSubmit: () => void; onCancel: () => void; demo: boolean; notice: boolean; plansLeft: number | null; collect: boolean; children: ReactNode }) {
  const { L, lang } = useI18n();
  const locked = busy || waiting; // a paused plan belongs to this description: answer it or cancel first
  const chips = [
    { label: L.prompt.chips.wifi, active: constraints.wireless === 'wifi', toggle: () => onConstraints({ ...constraints, wireless: constraints.wireless ? undefined : 'wifi' }) },
    { label: L.prompt.chips.battery, active: !!constraints.battery_powered, toggle: () => onConstraints({ ...constraints, battery_powered: constraints.battery_powered ? undefined : true }) },
    { label: L.prompt.chips.budget, active: constraints.budget === 'low', toggle: () => onConstraints({ ...constraints, budget: constraints.budget ? undefined : 'low' }) },
  ];
  return <GlassWindow id="left" label={L.prompt.panel}><h1>{L.prompt.title}</h1><p className="sub">{L.prompt.sub}</p>
    <form onSubmit={event => { event.preventDefault(); onSubmit(); }}>
      <label htmlFor="desc" className="description-label">{L.prompt.label}</label>
      <textarea id="desc" rows={4} value={description} onChange={event => onDescription(event.target.value)} minLength={10} maxLength={3000} required disabled={locked || demo} />
      <div className="chips">{chips.map((chip, i) => <button key={i} className="chip" type="button" aria-pressed={chip.active} onClick={chip.toggle} disabled={locked || demo}>{chip.label}</button>)}</div>
      <button className="primary" id="go" type="submit" disabled={locked || description.trim().length < 10}><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>{busy ? L.prompt.running : waiting ? L.prompt.waiting : demo ? L.prompt.demo : L.prompt.submit}</button>
      {busy && <button className="text-button cancel" type="button" onClick={onCancel}>{L.prompt.cancel}</button>}
      {!demo && (plansLeft !== null || collect) && <p className="notice site-note">{plansLeft !== null && <b>{L.site.left(plansLeft)}</b>}{plansLeft !== null && collect ? ' · ' : ''}{collect && L.site.collect}</p>}
      {notice && <p className="notice">{L.prompt.notice}</p>}
      <p className="legal"><a href={`/privacy?lang=${lang}`} target="_blank" rel="noopener">{L.site.privacy}</a> · <a href="https://github.com/tariktek/wirewise" target="_blank" rel="noopener">{L.site.github}</a></p>
    </form>{children}
  </GlassWindow>;
}
