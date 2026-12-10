import { useEffect, useRef, useState } from 'react';
import type { Result, CatalogPart } from '../api/types';
import { disposeSchematic, renderSchematic } from '../scene/schematic';
import { useI18n } from '../i18n';

export function Schematic({ result, catalog }: { result: Result | null; catalog: CatalogPart[] }) {
  const { L } = useI18n();
  const host = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!result || !host.current || !catalog.length) return;
    const abort = new AbortController(), element = host.current;
    renderSchematic(element, result, catalog, new Date().toISOString(), L, abort.signal)
      .then(() => setFailed(false))
      .catch(() => { if (!abort.signal.aborted) setFailed(true); });
    return () => { abort.abort(); disposeSchematic(element); };
  }, [result, catalog, L]);
  return <div className="schematic-view">{(!result || failed) && <p className="preview-message">{failed ? L.schematic.failed : L.schematic.empty}</p>}<div ref={host} className="schematic-host" /></div>;
}
