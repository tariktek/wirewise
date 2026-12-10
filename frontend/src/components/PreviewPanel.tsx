import { useState } from 'react';
import type { Bom, Wiring, Validation, Result, CatalogPart, Phase } from '../api/types';
import { connections, validationStats } from '../api/types';
import { wireColor } from '../scene/projectModel';
import { GlassWindow } from './GlassWindow';
import { useI18n } from '../i18n';

const tabs = ['3d', 'schematic', 'pcb'] as const;
type Tab = typeof tabs[number];
import { ProjectViewer } from './ProjectViewer';
import { Schematic } from './Schematic';

export function PreviewPanel({ bom, wiring, validation, result, catalog, phase }: { bom: Bom | null; wiring: Wiring | null; validation: Validation | null; result: Result | null; catalog: CatalogPart[]; phase: Phase }) {
  const { L } = useI18n();
  const [tab, setTab] = useState<Tab>('3d');
  const [unavailable, setUnavailable] = useState(false);
  const stats = validationStats(validation), wires = connections(wiring);
  const legend = wires.length ? [...new Map(wires.map(w => [wireColor(w), { color: wireColor(w), name: (w.wire_color && L.colors[w.wire_color]) ?? w.wire_color ?? w.signal ?? L.preview.signal }])).values()] : [{ color: '#e5484d', name: L.legend.supply }, { color: '#2b2f36', name: L.legend.ground }, { color: '#a78bfa', name: L.legend.analog }, { color: '#46e3c8', name: L.legend.signal }];
  return <GlassWindow id="right" label={L.preview.title}><div className="rhead"><h2>{L.preview.title}</h2><div className="seg" role="tablist" aria-label={L.preview.view}>{tabs.map(name => <button key={name} id={`tab-${name}`} role="tab" aria-selected={tab === name} aria-controls="projWrap" tabIndex={tab === name ? 0 : -1} onKeyDown={event => { if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') { event.preventDefault(); const next = tabs[(tabs.indexOf(tab) + (event.key === 'ArrowRight' ? 1 : 2)) % 3]; setTab(next); document.getElementById(`tab-${next}`)?.focus(); } }} onClick={() => setTab(name)} type="button">{L.preview.tabs[name]}</button>)}</div></div>
    <div id="projWrap" role="tabpanel" aria-labelledby={`tab-${tab}`}>
      <div id="preview-content" className="viewer-layer" hidden={tab !== '3d'}><ProjectViewer bom={bom} wiring={wiring} catalog={catalog} onUnavailable={setUnavailable} /></div>
      {tab === '3d' && !bom && !unavailable && <div id="projMsg">{phase === 'selecting_parts' ? L.preview.picking : L.preview.empty}</div>}
      {tab === 'schematic' && <Schematic result={result} catalog={catalog} />}
      {tab === 'pcb' && <div className="preview-message"><span className="pcb-symbol">▦</span><b>{L.preview.pcbTitle}</b><span>{L.preview.pcbText}</span></div>}
    </div>
    <div className="legend">{legend.map(item => <span key={item.color}><i style={{ background: item.color }} />{item.name}</span>)}</div>
    <div className="stats"><div className="stat"><b id="sParts">{bom ? bom.components.reduce((n, p) => n + p.quantity, 0) : '–'}</b><span>{L.preview.parts}</span></div><div className="stat"><b id="sWires">{wiring ? wires.length : '–'}</b><span>{L.preview.wires}</span></div><div className="stat" title={L.preview.checksTitle}><b id="sChecks">{validation ? `${stats.passed}/${stats.total}` : '–'}</b><span>{L.preview.checks}</span></div></div>
  </GlassWindow>;
}
