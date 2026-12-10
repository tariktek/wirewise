import type { Phase } from '../api/types';
import { useI18n } from '../i18n';
export function StatusPill({ phase, demo, mock }: { phase: Phase; demo: boolean; mock: boolean }) {
  const { L } = useI18n();
  return <div id="pill" role="status" data-phase={phase}><span className="led" /><span id="pillTxt">{L.status[phase]}</span>{(demo || mock) && <span className="mode-label">{demo ? L.mode.demo : L.mode.offline}</span>}</div>;
}
