import { useSyncExternalStore } from 'react';

/** What the server says about this visitor and the site: plans left today (null = no limit), the run
 * the page shows (for 👍/👎), demo-only mode, and whether plans are kept (the privacy line). */
export type Site = { runId: string | null; plansLeft: number | null; limit: number | null; demoOnly: boolean; collect: boolean };

let site: Site = { runId: null, plansLeft: null, limit: null, demoOnly: false, collect: false };
const listeners = new Set<() => void>();

export function updateSite(patch: Partial<Site>) {
  site = { ...site, ...patch };
  listeners.forEach(listener => listener());
}

export const getSite = () => site;

export function useSite(): Site {
  return useSyncExternalStore(listener => { listeners.add(listener); return () => { listeners.delete(listener); }; }, getSite);
}

/** A plan response names its run and the plans left after it. */
export function readRunHeaders(response: Response) {
  const runId = response.headers.get('X-Run-Id'), left = response.headers.get('X-Plans-Left');
  updateSite({ runId: runId || site.runId, plansLeft: left !== null && left !== '' ? Number(left) : site.plansLeft });
}

export async function loadSite(signal: AbortSignal) {
  const response = await fetch('/api/usage', { signal, credentials: 'same-origin' });
  if (!response.ok) return;
  const data = await response.json();
  updateSite({ plansLeft: data.plans_left ?? null, limit: data.limit ?? null, demoOnly: !!data.demo_only, collect: !!data.collect });
}

export async function sendFeedback(runId: string, vote: 'up' | 'down', comment: string): Promise<boolean> {
  const response = await fetch('/api/feedback', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ run_id: runId, vote, comment }) });
  return response.ok;
}

/** The site owner's catalog edit token (CATALOG_EDIT_TOKEN on the server), kept in this browser only. */
export const tokenKey = 'wirewise:catalog-token';
export function catalogToken(): string {
  try { return localStorage.getItem(tokenKey) ?? ''; } catch { return ''; }
}
