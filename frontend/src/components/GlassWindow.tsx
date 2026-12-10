import type { ReactNode } from 'react';
export function GlassWindow({ id, label, children }: { id: string; label: string; children: ReactNode }) {
  return <section className="win" id={id} aria-label={label}>{children}<span className="grab" aria-hidden="true" /></section>;
}
