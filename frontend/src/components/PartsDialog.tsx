import { useState } from 'react';
import type { Bom, CatalogPart, Part } from '../api/types';
import { DeskError, editLearned } from '../api/stream';
import { errorText, useI18n } from '../i18n';
import { editedBom, isBoard, isEdited, noEdits } from '../state/partsEdit';
import type { PartEdits } from '../state/partsEdit';
import { Modal } from './Modal';

const httpUrl = (url?: string | null): url is string => !!url && /^https?:\/\//.test(url);

/** The parts list to approve (`approve`: the paused plan's `bom_approval`) or to edit after a plan
 * (`edit`: re-plan the wiring). Remove and swap parts; check or delete parts learned from the web. */
export function PartsDialog({ mode, bom, catalog, onApply, onClose, onCatalog }: {
  mode: 'approve' | 'edit'; bom: Bom; catalog: CatalogPart[];
  onApply: (bom: Bom | null) => void; onClose: () => void; onCatalog: (change: { id: string; part: CatalogPart | null }) => void;
}) {
  const { L } = useI18n();
  const [edits, setEdits] = useState<PartEdits>(noEdits);
  const [forgotten, setForgotten] = useState<Set<string>>(() => new Set());
  const [message, setMessage] = useState('');
  const byId = new Map(catalog.map(part => [part.id, part]));
  const edited = isEdited(edits);
  const update = (change: (old: PartEdits) => PartEdits) => setEdits(old => change({ removed: new Set(old.removed), swaps: { ...old.swaps } }));
  const remove = (iid: string) => update(e => { e.removed.add(iid); delete e.swaps[iid]; return e; });
  const swap = (iid: string, to: string) => update(e => { e.swaps[iid] = to; e.removed.delete(iid); return e; });
  const restore = (iid: string) => update(e => { e.removed.delete(iid); delete e.swaps[iid]; return e; });
  const shortName = (id: string) => (byId.get(id)?.name ?? id).replace(/\s*\(.*\)/, '');

  const learnedEdit = async (part: Part, action: { verified: boolean } | 'forget') => {
    const entry = byId.get(part.id);
    if (action === 'forget' && !window.confirm(L.parts.forgetAsk(entry?.name ?? part.name ?? part.id))) return;
    try {
      const changed = await editLearned(part.id, action);
      if (action === 'forget') {
        onCatalog({ id: part.id, part: null });
        setForgotten(old => new Set(old).add(part.id));
        bom.components.filter(c => c.id === part.id).forEach(c => remove(c.instance_id));
      } else onCatalog({ id: part.id, part: changed });
      setMessage('');
    } catch (error) {
      setMessage(L.parts.editFailed(error instanceof DeskError ? errorText(L, error.info) : String(error)));
    }
  };

  const learned = (part: Part) => {
    if (forgotten.has(part.id)) return <span className="learned gone">{L.parts.forgotten}</span>;
    const entry = byId.get(part.id);
    const verified = entry?.source ? !!entry.source.verified : !!part.verified;
    const urls = (entry?.source?.urls ?? [part.source_url]).filter(httpUrl);
    return <div className="learned-box">
      <span className={`learned${verified ? ' ok' : ''}`}>{verified ? L.parts.verified : L.parts.learned}
        {urls.map((url, k) => <span key={url}> · <a href={url} target="_blank" rel="noopener noreferrer">{L.parts.source}{urls.length > 1 ? ` ${k + 1}` : ''}</a></span>)}</span>
      {!!entry?.pins.length && <details><summary>{L.parts.pins(entry.pins.length)}</summary><ul>{entry.pins.map(pin => <li key={pin.name}><b>{pin.name}</b> {pin.type}{pin.voltage?.length ? ` · ${pin.voltage.join('–')} V` : ''}</li>)}</ul></details>}
      <div className="row-actions">
        <button type="button" className="mini" onClick={() => learnedEdit(part, { verified: !verified })}>{verified ? L.parts.unmarkChecked : L.parts.markChecked}</button>
        <button type="button" className="mini" onClick={() => learnedEdit(part, 'forget')}>{L.parts.forget}</button>
      </div>
    </div>;
  };

  const alternatives = bom.alternatives ?? [];
  const title = mode === 'approve' ? L.parts.approveTitle : L.parts.title;
  return <Modal label={title} className="menu-dialog win parts-dialog" onClose={onClose}>
    <button className="close" type="button" aria-label={L.parts.close} onClick={onClose}>×</button>
    <p className="kick">{L.menu.kick}</p>
    <h2 className="big">{title}</h2>
    <p className="sub">{mode === 'approve' ? L.parts.approveNote : L.parts.note}</p>
    {message && <p role="alert" className="error-message">{message}</p>}
    <div className="parts-scroll"><table className="parts-edit">
      <thead><tr><th>{L.parts.part}</th><th>{L.parts.qty}</th><th>{L.parts.role}</th><th /></tr></thead>
      <tbody>{bom.components.map(part => {
        const removed = edits.removed.has(part.instance_id), to = edits.swaps[part.instance_id];
        const name = part.name ?? byId.get(part.id)?.name ?? part.id;
        const swaps = alternatives.filter(alt => alt.replace_id === part.id && byId.has(alt.with_id));
        return <tr key={part.instance_id} className={removed ? 'removed' : to ? 'swapped' : ''}>
          <td data-l={L.parts.part}>
            {to ? <><b>{byId.get(to)?.name ?? to}</b><small>{L.parts.swapped}: {name}</small></> : <><b>{name}</b><small className="mono">{part.instance_id} · {part.id}{isBoard(part) ? ` · ${L.parts.board}` : ''}</small></>}
            {part.why && !to && <small>{part.why}</small>}
            {part.learned && !to && learned(part)}
          </td>
          <td data-l={L.parts.qty}>{part.quantity}</td>
          <td data-l={L.parts.role}>{part.role}</td>
          <td><div className="row-actions">
            {forgotten.has(part.id) ? null : removed || to
              ? <button type="button" className="mini" onClick={() => restore(part.instance_id)}>{L.parts.restore}</button>
              : <>{!isBoard(part) && <button type="button" className="mini" onClick={() => remove(part.instance_id)}>{L.parts.remove}</button>}
                {swaps.map(alt => <button key={alt.with_id} type="button" className="mini" title={alt.tradeoff} onClick={() => swap(part.instance_id, alt.with_id)}>{L.parts.swapTo(shortName(alt.with_id))}</button>)}</>}
          </div></td>
        </tr>;
      })}</tbody>
    </table></div>
    {!!alternatives.length && <><h3>{L.parts.alternatives}</h3><ul className="plain">{alternatives.map(alt => <li key={`${alt.replace_id}-${alt.with_id}`}><b>{byId.get(alt.with_id)?.name ?? alt.with_id}</b> · {L.report.instead} {byId.get(alt.replace_id)?.name ?? alt.replace_id}{alt.tradeoff ? `: ${alt.tradeoff}` : ''}</li>)}</ul></>}
    {!!bom.missing_from_catalog.length && <><h3>{L.parts.missing}</h3><ul className="plain">{bom.missing_from_catalog.map(name => <li key={name}>{name}</li>)}</ul></>}
    <div className="parts-actions">
      <button className="primary" id="partsGo" type="button" disabled={mode === 'edit' && !edited} onClick={() => onApply(edited ? editedBom(bom, edits, catalog) : null)}>{mode === 'approve' ? L.parts.approve : L.parts.replan}</button>
      {edited && <button className="text-button" type="button" onClick={() => setEdits(noEdits())}>{L.parts.reset}</button>}
    </div>
  </Modal>;
}
