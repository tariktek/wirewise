import { useLayoutEffect, useRef, useState } from 'react';
import type { SavedRun } from '../api/types';
import { paginateReport } from '../pdf/paginate';
import { Modal } from './Modal';
import { captureSchematic } from '../scene/schematic';
import { useI18n } from '../i18n';

export function PrintSheet({ run, onClose }: { run: SavedRun; onClose: () => void }) {
  const { L } = useI18n();
  const container = useRef<HTMLDivElement>(null);
  const [busy, setBusy] = useState(false), [message, setMessage] = useState('');
  const [ready, setReady] = useState(false), [failed, setFailed] = useState(false), [attempt, setAttempt] = useState(0);
  useLayoutEffect(() => {
    const abort = new AbortController();
    let imageUrl: string | undefined;
    setReady(false); setFailed(false); setMessage(L.sheet.preparing);
    const fit = () => { if (container.current) container.current.style.zoom = String(Math.min((innerWidth - 32) / 794, innerWidth >= 980 ? (innerHeight - 125) / 1123 : 0.8, 1)); };
    Promise.all([document.fonts.ready, captureSchematic(run.result, run.date, L, abort.signal)]).then(async ([, schematic]) => {
      imageUrl = schematic.src;
      if (abort.signal.aborted || !container.current) { URL.revokeObjectURL(imageUrl); return; }
      container.current.replaceChildren(...paginateReport(run.result, run.description, run.date, run.id.slice(-6).toUpperCase(), schematic, L));
      await Promise.all(Array.from(container.current.querySelectorAll('img')).map(image => image.decode()));
      if (!abort.signal.aborted) { setReady(true); setMessage(''); }
    }).catch(() => { if (!abort.signal.aborted) { setFailed(true); setMessage(L.sheet.failed); } });
    fit(); window.addEventListener('resize', fit);
    return () => { abort.abort(); window.removeEventListener('resize', fit); if (imageUrl) URL.revokeObjectURL(imageUrl); };
  }, [run, attempt, L]);
  const download = async () => {
    if (!container.current || !ready) return;
    setBusy(true); setMessage(L.sheet.pdfPreparing);
    try { const { exportPdf } = await import('../pdf/exportPdf'); await exportPdf(Array.from(container.current.querySelectorAll<HTMLElement>('.a4')), run.result.bom.project_summary, L.sheet.fileSuffix); setMessage(L.sheet.pdfDone); }
    catch { setMessage(L.sheet.pdfFailed); }
    finally { setBusy(false); }
  };
  return <Modal label={L.sheet.label} className="sheet-dialog" onClose={onClose} restoreFocus="#openBtn"><div id="sheetWrap" className="open"><div className="sheet-pages" ref={container} aria-busy={!ready} /></div><div id="sheetBar"><button className="p" id="pdfBtn" type="button" onClick={download} disabled={busy || !ready}>{busy ? L.sheet.pdfBusy : L.sheet.pdf}</button>{failed && <button type="button" onClick={() => setAttempt(value => value + 1)}>{L.sheet.retry}</button>}<button id="closeSheet" type="button" onClick={onClose} autoFocus>{L.sheet.close}</button></div>{message && <div id="dlMsg" className="show" role="status">{message}</div>}</Modal>;
}
