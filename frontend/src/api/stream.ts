import type { Bom, CatalogPart, Constraints, ErrorInfo, ProductSpec, Result, StreamEvent } from './types';
import { catalogToken, readRunHeaders, updateSite } from './site';

/** A failure the page words in the user's language (see `errorText` in i18n.ts). */
export class DeskError extends Error {
  constructor(readonly info: ErrorInfo) { super(info.detail ?? info.code); }
}

// The site's own limits (app/usage.py) answer 429/503 with a code the page words itself.
const SITE_CODES: Record<string, ErrorInfo['code']> = { visitor_limit: 'visitorLimit', daily_budget: 'dailyBudget', busy: 'busy', demo_only: 'demoOnly' };

async function failure(response: Response, url: string): Promise<DeskError> {
  if (response.status === 404 && url.includes('/resume')) return new DeskError({ code: 'expired' });
  const error = await response.json().catch(() => null);
  const site = SITE_CODES[error?.detail?.code ?? ''];
  if (site) {
    if (site === 'visitorLimit') updateSite({ plansLeft: 0 });
    if (site === 'demoOnly') updateSite({ demoOnly: true });
    return new DeskError({ code: site });
  }
  if (response.status === 429) return new DeskError({ code: 'rateLimited' });
  if (response.status >= 500) return new DeskError({ code: 'generation' }); // details stay in the server log
  // FastAPI details are English server messages (rate limit, unknown board, …): shown as they are.
  return new DeskError(typeof error?.detail === 'string' ? { code: 'server', detail: error.detail } : { code: 'status', detail: String(response.status) });
}

/** POST SSE reader: handles UTF-8 split across chunks, CRLF, comments and multi-line data. A stream
 * ends with `done`, `error` or `interrupt` (the plan paused for the user). */
async function streamEvents(url: string, body: unknown, signal: AbortSignal, onEvent: (event: StreamEvent) => void) {
  const response = await fetch(url, {
    method: 'POST', signal, headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw await failure(response, url);
  readRunHeaders(response);
  if (!response.body) throw new DeskError({ code: 'noStream' });
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '', terminal = false;
  const consume = (frame: string) => {
    const lines = frame.split('\n');
    const name = lines.find(line => line.startsWith('event:'))?.slice(6).trim();
    const data = lines.filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n');
    if (!data) return;
    const payload = JSON.parse(data);
    const event = { ...payload, type: name ?? payload.type } as StreamEvent;
    if (event.type === 'done' || event.type === 'error' || event.type === 'interrupt') terminal = true;
    onEvent(event);
  };
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer = (buffer + decoder.decode(value, { stream: !done })).replace(/\r\n/g, '\n');
      let boundary: number;
      while ((boundary = buffer.indexOf('\n\n')) !== -1) { consume(buffer.slice(0, boundary)); buffer = buffer.slice(boundary + 2); }
      if (done) break;
    }
    if (buffer.trim()) consume(buffer);
    if (!terminal) throw new DeskError({ code: 'interrupted' });
  } finally { await reader.cancel().catch(() => {}); reader.releaseLock(); }
}

/** A new plan. `approve` lists the steps that pause for the user ("spec": questions, "bom": parts);
 * without any, the one-shot stream runs. */
export function streamRun(description: string, constraints: Constraints, depth: string, approve: ('spec' | 'bom')[], signal: AbortSignal, onEvent: (event: StreamEvent) => void) {
  return approve.length
    ? streamEvents('/api/plan?format=desk', { description, constraints, depth, approve }, signal, onEvent)
    : streamEvents('/api/recommend/stream?format=desk', { description, constraints, depth }, signal, onEvent);
}

/** Go on with a paused plan; `spec` / `bom` carry the user's answers or edits (null keeps the model's). */
export function streamResume(threadId: string, edits: { spec?: ProductSpec | null; bom?: Bom | null }, signal: AbortSignal, onEvent: (event: StreamEvent) => void) {
  return streamEvents(`/api/plan/${encodeURIComponent(threadId)}/resume?format=desk`, edits, signal, onEvent);
}

/** New wiring for an edited parts list (the wiring designer, its checks and reviewer run again). */
export async function replanWiring(bom: Bom, constraints: Constraints, depth: string, signal: AbortSignal): Promise<Result> {
  const url = '/api/wiring';
  const response = await fetch(url, { method: 'POST', signal, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ bom, constraints, depth }) });
  if (!response.ok) throw await failure(response, url);
  readRunHeaders(response);
  return response.json();
}

/** A person checks a learned part against its datasheet, or deletes it (localhost or CATALOG_EDIT_TOKEN). */
export async function editLearned(id: string, action: { verified: boolean } | 'forget'): Promise<CatalogPart> {
  const url = `/api/learned/${encodeURIComponent(id)}${action === 'forget' ? '' : '/verify'}`;
  const token = catalogToken();
  const auth: Record<string, string> = token ? { 'X-Catalog-Token': token } : {};
  const response = await fetch(url, action === 'forget' ? { method: 'DELETE', headers: auth } : { method: 'POST', headers: { 'Content-Type': 'application/json', ...auth }, body: JSON.stringify(action) });
  if (!response.ok) throw await failure(response, url);
  return response.json();
}
