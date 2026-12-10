import { useState } from 'react';
import type { Bom, Wiring, Validation, Result, CatalogPart } from '../api/types';
import { connections, validationStats } from '../api/types';
import { GlassWindow } from './GlassWindow';
import { Schematic } from './Schematic';
import { useI18n } from '../i18n';

// Only the schematic is ready; 3D and PCB are shown as "coming soon". `ProjectViewer` (the 3D model)
// stays in the code for when the 3D tab comes back.
const tabs = [{ id: 'schematic', ready: true }, { id: '3d', ready: false }, { id: 'pcb', ready: false }] as const;

/** The project preview. It starts closed, showing only its title and view options; the button at its
 *  top right opens and closes the body. Choosing the schematic opens it too. */
export function PreviewPanel({ bom, wiring, validation, result, catalog }: { bom: Bom | null; wiring: Wiring | null; validation: Validation | null; result: Result | null; catalog: CatalogPart[] }) {
  const { L } = useI18n();
  const [open, setOpen] = useState(false);
  const stats = validationStats(validation), wires = connections(wiring);
  return <GlassWindow id="right" label={L.preview.title} className={open ? 'open' : 'closed'} data={{ 'data-parts': String(bom?.components.length ?? 0), 'data-wires': String(wires.length) }}>
    <div className="rhead">
      <h2>{L.preview.title}</h2>
      <button className="panel-toggle" id="previewToggle" type="button" aria-expanded={open} aria-controls="preview-body" aria-label={open ? L.preview.close : L.preview.open} title={open ? L.preview.close : L.preview.open} onClick={() => setOpen(!open)}>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
      </button>
    </div>
    <div className="seg" role="tablist" aria-label={L.preview.view}>{tabs.map(tab => tab.ready
      ? <button key={tab.id} id={`tab-${tab.id}`} role="tab" type="button" aria-selected="true" aria-controls="preview-body" onClick={() => setOpen(true)}>{L.preview.tabs[tab.id]}</button>
      : <button key={tab.id} id={`tab-${tab.id}`} role="tab" type="button" aria-selected={false} aria-disabled="true" tabIndex={-1} title={L.preview.soonTitle} className="soon">{L.preview.tabs[tab.id]}<small>{L.preview.soon}</small></button>)}
    </div>
    {open && <div id="preview-body">
      <div id="projWrap" role="tabpanel" aria-labelledby="tab-schematic"><Schematic result={result} catalog={catalog} /></div>
      <div className="stats"><div className="stat"><b id="sParts">{bom ? bom.components.reduce((n, p) => n + p.quantity, 0) : '–'}</b><span>{L.preview.parts}</span></div><div className="stat"><b id="sWires">{wiring ? wires.length : '–'}</b><span>{L.preview.wires}</span></div><div className="stat" title={L.preview.checksTitle}><b id="sChecks">{validation ? `${stats.passed}/${stats.total}` : '–'}</b><span>{L.preview.checks}</span></div></div>
    </div>}
  </GlassWindow>;
}
