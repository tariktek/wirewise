import type { CatalogPart, Result } from '../api/types';
import type { Dict } from '../i18n';
import '../styles/schematic.css';

type DiagramHost = HTMLElement & { _wwAbort?: AbortController };
type DiagramView = { svgText: () => string; fit?: () => void };
type DiagramEdge = { a: { i: string; p: string }; b: { i: string; p: string }; signal: string; note?: string };
export type SchematicImage = { src: string; width: number; height: number };
declare global { interface Window { WirewiseDiagram?: { render: (host: HTMLElement, options: Record<string, unknown>) => DiagramView } } }

let diagramLoading: Promise<void> | undefined;
async function loadDiagram() {
  if (window.WirewiseDiagram) return;
  if (!diagramLoading) diagramLoading = new Promise<void>((resolve, reject) => {
    const script = document.createElement('script'); script.src = '/static/diagram.js';
    script.onload = () => resolve(); script.onerror = () => { diagramLoading = undefined; script.remove(); reject(new Error('Diagram unavailable')); };
    document.head.append(script);
  });
  await diagramLoading;
}

export async function renderSchematic(host: HTMLElement, result: Result, catalog: CatalogPart[], date: string, L: Dict, signal: AbortSignal) {
  // The main board (with a companion computer, the server's layout_hub), or for a plain circuit without one
  // the part the diagram draws in the middle.
  const boards = result.bom.components.filter(part => part.category === 'board');
  const board = boards.find(part => part.instance_id === result.layout_hub) ?? boards[0]
    ?? result.bom.components.find(part => part.instance_id === (result.layout_hub ?? 'board'));
  if (!board) throw new Error('No board in this plan');
  const pinoutOf = (id: string) => fetch(`/api/pinout/${encodeURIComponent(id)}`, { signal }).then(r => { if (!r.ok) throw new Error('Pinout unavailable'); return r.json(); });
  // A second board (companion computer) is drawn as a part box from its own pinout.
  const others = [...new Set(boards.filter(part => part.instance_id !== board.instance_id).map(part => part.id))];
  const [pinout, , latestCatalog, otherPinouts] = await Promise.all([
    pinoutOf(board.id),
    loadDiagram(),
    fetch('/api/catalog', { signal }).then(r => r.ok ? r.json() as Promise<CatalogPart[]> : catalog).catch(() => catalog),
    Promise.all(others.map(id => pinoutOf(id).then(po => [id, po] as const).catch(() => null))),
  ]);
  signal.throwIfAborted();
  if (!window.WirewiseDiagram) throw new Error('Diagram unavailable');
  const names = Object.fromEntries(result.bom.components.map(part => [part.instance_id, part.name ?? part.id]));
  return window.WirewiseDiagram.render(host, {
    resp: result, pinout, catalog: Object.fromEntries(latestCatalog.map(part => [part.id, part])),
    t: (key: string) => key === 'diagramAria' ? L.schematic.aria : key,
    describeWire: (wire: DiagramEdge) => [`${names[wire.a.i] ?? wire.a.i} · ${wire.a.p} → ${names[wire.b.i] ?? wire.b.i} · ${wire.b.p}`, wire.signal, wire.note].filter(Boolean).join('\n'),
    style: 'schematic', title: result.bom.project_summary, date: new Date(date).toLocaleDateString(L.locale),
    boards: Object.fromEntries(otherPinouts.filter(entry => entry !== null)),
  });
}

export function disposeSchematic(host: HTMLElement) { (host as DiagramHost)._wwAbort?.abort(); }

/** Capture the full, unzoomed schematic with the preview's computed print styles. `src` is an object
 *  URL: the caller revokes it when the sheet closes. */
export async function captureSchematic(result: Result, date: string, L: Dict, signal: AbortSignal): Promise<SchematicImage> {
  const host = document.createElement('div'); host.className = 'schematic-host';
  Object.assign(host.style, { position: 'fixed', inset: 'auto', left: '-10000px', top: '0', width: '1400px', height: '1000px', background: '#f5f4ef' });
  document.body.append(host);
  let url: string | undefined;
  try {
    const view = await renderSchematic(host, result, [], date, L, signal);
    const svg = host.querySelector('svg')!;
    const width = Number(svg.getAttribute('viewBox')!.split(/\s+/)[2]);
    const height = Number(svg.getAttribute('viewBox')!.split(/\s+/)[3]);
    url = URL.createObjectURL(new Blob([view.svgText()], { type: 'image/svg+xml;charset=utf-8' }));
    // The hidden diagram is no longer needed: take it out before the slow raster and encode steps.
    disposeSchematic(host); host.remove();
    const image = new Image();
    const loaded = new Promise<void>((resolve, reject) => { image.onload = () => resolve(); image.onerror = () => reject(new Error('Schematic image unavailable')); });
    image.src = url; await loaded; signal.throwIfAborted();
    // About 2.5 device pixels per CSS pixel of the A4 page (the PDF's own scale) is all the sheet uses.
    const scale = Math.min(3, 2400 / Math.max(width, height));
    const canvas = document.createElement('canvas'); canvas.width = Math.ceil(width * scale); canvas.height = Math.ceil(height * scale);
    const ctx = canvas.getContext('2d')!; ctx.fillStyle = '#f5f4ef'; ctx.fillRect(0, 0, canvas.width, canvas.height); ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    // toBlob encodes off the main thread; toDataURL froze the page for a fifth of a second.
    const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/png'));
    if (!blob) throw new Error('Schematic image unavailable');
    signal.throwIfAborted();
    return { src: URL.createObjectURL(blob), width, height };
  } finally { if (url) URL.revokeObjectURL(url); disposeSchematic(host); host.remove(); }
}
