import { useEffect, useRef } from 'react';
import type { Bom } from '../api/types';
import { useI18n } from '../i18n';

/** The paused plan's parts wait for the user (phase `approving`, the graph's `bom_approval`). */
export function PartsApproval({ bom, onApprove, onOpen, onCancel }: { bom: Bom; onApprove: () => void; onOpen: () => void; onCancel: () => void }) {
  const { L } = useI18n();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    box.current?.scrollIntoView({ block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    box.current?.querySelector<HTMLButtonElement>('button')?.focus({ preventScroll: true });
  }, []);
  return <div ref={box} className="ask" role="group" aria-labelledby="approve-title">
    <h2 id="approve-title">{L.approve.title}</h2>
    <p className="ask-summary">{L.approve.text(bom.components.reduce((n, part) => n + part.quantity, 0))}</p>
    <ul className="ask-parts">{bom.components.map(part => <li key={part.instance_id}>{part.quantity} × {part.name ?? part.id}</li>)}</ul>
    <button className="primary" id="approveGo" type="button" onClick={onApprove}>{L.approve.go}</button>
    <div className="ask-actions">
      <button className="text-button" id="approveOpen" type="button" onClick={onOpen}>{L.approve.open}</button>
      <button className="text-button" type="button" onClick={onCancel}>{L.approve.cancel}</button>
    </div>
  </div>;
}
