export type Constraints = { wireless?: 'wifi'; battery_powered?: boolean; budget?: 'low'; board?: string };
/** A separate unit of the project (a remote and its car, an RF transmitter and its receiver): own board and power, no wire between units. */
export type Device = { id: string; name?: string; purpose?: string };
export type Part = { instance_id: string; id: string; quantity: number; device?: string; name?: string | null; category?: string | null; role: string; interface?: string; why?: string; value?: string; learned?: boolean; verified?: boolean; source_url?: string | null };
export type Pin = { instance_id: string; pin: string };
export type Connection = { from: Pin; to: Pin; signal?: string; wire_color?: string | null; note?: string | null; via?: { instance_id: string; note: string }[] };
export type Alternative = { replace_id: string; with_id: string; tradeoff: string };
export type Bom = { project_summary: string; components: Part[]; assumptions: string[]; clarifying_questions: string[]; power_plan: string; missing_from_catalog: string[]; alternatives?: Alternative[]; devices?: Device[]; [key: string]: unknown };
export type Wiring = { connections: Connection[]; power_connections: Connection[]; wiring_notes: string[]; safety_warnings: string[]; firmware_pin_map: Record<string, string> };
export type Issue = { level: string; code: string; message: string; instance_ids: string[]; pins?: string[] };
export type Validation = Record<string, { errors: Issue[]; warnings: Issue[]; info: Issue[] }>;
export type SpecAnswer = { question: string; answer: string };
/** What the spec writer understood; the plan pauses with it when the user asked to be asked first. */
export type ProductSpec = { product_type?: string; summary?: string; use?: string; environment?: string; inputs?: string[]; outputs?: string[]; link?: string[]; power?: string; architecture?: 'mcu' | 'mcu_less'; topology?: string; architecture_why?: string; assumptions?: string[]; clarifying_questions?: string[]; answers?: SpecAnswer[]; [key: string]: unknown };
export type Feature = { feature: string; why?: string; sources?: string[] };
export type Research = { must_have: Feature[]; nice_to_have: Feature[]; sources: { title?: string; url: string }[]; skipped?: string };
export type Review = { verdict: 'approve' | 'revise'; summary: string; issues: { severity: 'major' | 'minor'; message: string; instance_ids?: string[] }[]; coverage?: { feature: string; status: string; instance_ids?: string[] }[]; rounds?: number; skipped?: string };
export type PartLookup = { request: string; status: 'found' | 'known' | 'failed' | 'skipped'; id?: string; name?: string; urls?: string[]; reason?: string };
export type Result = {
  bom: Bom; wiring: Wiring; validation: Validation;
  meta: { depth: 'fast' | 'detailed'; total_latency_ms: number; est_cost_usd: number; steps: Record<string, { repair_rounds: number; initial_error_codes: string[]; model: string }> };
  spec?: ProductSpec | null; research?: Research | null;
  reviews?: Record<string, Review>;
  sourcing?: PartLookup[];
  /** The instance the schematic draws in the middle: the board, or a plain circuit's main part. */
  layout_hub?: string | null;
  topologies?: { id: string; title: string; score: number; review_status: string }[];
};
export type CatalogPart = { id: string; name: string; category: string; pins: { name: string; type: string; voltage?: number[] }[]; notes: string[]; source?: { urls: string[]; verified?: boolean } | null };
export type ErrorInfo = { code: 'cancelled' | 'interrupted' | 'noStream' | 'status' | 'expired' | 'demo' | 'failed' | 'server' | 'rateLimited' | 'generation' | 'visitorLimit' | 'dailyBudget' | 'busy' | 'demoOnly'; detail?: string };
/** An activity line: a `key` the page words in the current language (with its data), or a recorded `text`. */
export type LogLine = { level: 'info' | 'ok' | 'warn' | 'fix'; key?: string; text?: string; error?: ErrorInfo; [data: string]: unknown };
export type StreamEvent =
  | { type: 'agent'; node: string; name?: string; status: 'start' | 'done' }
  | { type: 'step'; step: 'parts' | 'wiring' | 'validate' | 'print'; status: 'start' | 'done'; summary?: string }
  | ({ type: 'log' } & LogLine)
  | { type: 'bom'; data: Bom }
  | { type: 'wiring'; data: Wiring }
  | { type: 'validation'; data: Validation }
  | { type: 'done'; data: Result }
  | { type: 'interrupt'; thread_id: string; stage: 'spec' | 'bom'; spec?: ProductSpec; data?: Result }
  | { type: 'error'; message: string; code?: string };
/** A plan paused for the user: the spec writer's questions, or the parts list to approve. */
export type Pending = { thread_id: string; stage: 'spec'; spec: ProductSpec } | { thread_id: string; stage: 'bom'; plan: Result };
export type Phase = 'idle' | 'asking' | 'approving' | 'selecting_parts' | 'planning_wiring' | 'validating' | 'printing' | 'ready' | 'error';
/** One graph node as the monitor shows it: runs (a designer runs again after each repair), how often it
 * sent the step back (checks / reviewer), or why it was skipped. */
export type AgentNode = { status: 'running' | 'done'; runs: number; retries: number; skipped?: string };
export type AgentProgress = { node: string; status: 'start' | 'done'; startedAt: number; completed: number };
export type SavedRun = { id: string; date: string; description: string; result: Result; runId?: string };

export function connections(wiring?: Wiring | null): Connection[] {
  return wiring ? [...wiring.connections, ...wiring.power_connections] : [];
}
/** The plan's separate devices; [] for a one-device plan. */
export function devicesOf(bom?: Bom | null): Device[] {
  return (bom?.devices?.length ?? 0) >= 2 ? bom!.devices! : [];
}
export const deviceName = (device: Device) => device.name || device.id;
/** One device of a plan of separate devices, as a one-device plan: its parts, the wires between its
 * parts and the findings about them (the server names the device at the start of each message). */
export function deviceResult(result: Result, device: Device): Result {
  const mine = new Set(result.bom.components.filter(part => part.device === device.id).map(part => part.instance_id));
  const inside = (wire: Connection) => [wire.from.instance_id, wire.to.instance_id, ...(wire.via ?? []).map(v => v.instance_id)].every(id => mine.has(id));
  const tag = `[${deviceName(device)}] `;
  const keep = (issue: Issue) => issue.message.startsWith(tag) || (!/^\[[^\]]+\] /.test(issue.message) && issue.instance_ids.some(id => mine.has(id)));
  const validation = Object.fromEntries(Object.entries(result.validation).map(([step, v]) => [step, { errors: v.errors.filter(keep), warnings: v.warnings.filter(keep), info: v.info.filter(keep) }]));
  const components = result.bom.components.filter(part => mine.has(part.instance_id));
  return {
    ...result, validation,
    bom: { ...result.bom, project_summary: `${deviceName(device)} · ${result.bom.project_summary}`, components, devices: [] },
    wiring: { ...result.wiring, connections: result.wiring.connections.filter(inside), power_connections: result.wiring.power_connections.filter(inside) },
    layout_hub: components.find(part => part.category === 'board')?.instance_id ?? result.layout_hub,
  };
}
export function validationStats(validation?: Validation | null) {
  const reports = Object.values(validation ?? {});
  const errors = reports.flatMap(v => v.errors);
  const warnings = reports.flatMap(v => v.warnings);
  // The backend reports validator outcomes, not counts of individual rules tested.
  return { errors, warnings, passed: reports.filter(v => !v.errors.length).length, total: reports.length };
}
