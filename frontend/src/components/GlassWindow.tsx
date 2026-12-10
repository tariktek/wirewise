import type { ReactNode } from 'react';
export function GlassWindow({ id, label, className, data, children }: { id: string; label: string; className?: string; data?: Record<`data-${string}`, string>; children: ReactNode }) {
  return <section className={className ? `win ${className}` : 'win'} id={id} aria-label={label} {...data}>{children}<span className="grab" aria-hidden="true" /></section>;
}
