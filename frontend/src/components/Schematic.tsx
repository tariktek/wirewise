import { useEffect, useMemo, useRef, useState } from 'react';
import type { Result, CatalogPart } from '../api/types';
import { deviceName, deviceResult, devicesOf } from '../api/types';
import { disposeSchematic, renderSchematic } from '../scene/schematic';
import { useI18n } from '../i18n';

export function Schematic({ result, catalog }: { result: Result | null; catalog: CatalogPart[] }) {
  const { L } = useI18n();
  const host = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  // A plan of separate devices draws one device at a time, each around its own board.
  const devices = devicesOf(result?.bom);
  const [picked, setPicked] = useState(0);
  const index = picked < devices.length ? picked : 0;
  const shown = useMemo(() => result && devices.length ? deviceResult(result, devices[index]) : result, [result, devices, index]);
  useEffect(() => {
    if (!shown || !host.current || !catalog.length) return;
    const abort = new AbortController(), element = host.current;
    renderSchematic(element, shown, catalog, new Date().toISOString(), L, abort.signal)
      .then(() => setFailed(false))
      .catch(() => { if (!abort.signal.aborted) setFailed(true); });
    return () => { abort.abort(); disposeSchematic(element); };
  }, [shown, catalog, L]);
  return <div className="schematic-view">{(!result || failed) && <p className="preview-message">{failed ? L.schematic.failed : L.schematic.empty}</p>}<div ref={host} className="schematic-host" />
    {devices.length > 0 && <div className="seg device-tabs" role="tablist" aria-label={L.schematic.devices}>{devices.map((device, i) =>
      <button key={device.id} id={`device-${device.id}`} role="tab" type="button" aria-selected={i === index} title={device.purpose} onClick={() => setPicked(i)}>{deviceName(device)}</button>)}</div>}</div>;
}
