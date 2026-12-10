import { useMemo } from 'react';
import type { CatalogPart } from '../api/types';
import type { DeskMode, IntroState } from './DeskScene';
import { useI18n } from '../i18n';

/** Faint circuit-board traces at the screen's edges, the same every visit (seeded). The middle stays
 *  clear for the words. Drawn in a 1600 × 1000 box that is cropped to the window. */
function traces() {
  let seed = 7;
  const rand = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  const paths: string[] = [], pads: [number, number][] = [];
  for (const side of [-1, 1]) for (let i = 0; i < 7; i++) {
    const y = 110 + i * 125 + rand() * 40, jog = (rand() < 0.5 ? -1 : 1) * (30 + rand() * 40);
    // Beside the title and lead the traces stay short, so no line runs under the words.
    const middle = y > 230 && y < 760, run = middle ? 40 + rand() * 60 : 140 + rand() * 160, tail = middle ? 30 + rand() * 30 : 60 + rand() * 90;
    const left: [number, number][] = [[-10, y], [run, y], [run + Math.abs(jog), y + jog], [run + Math.abs(jog) + tail, y + jog]];
    const points = side < 0 ? left : left.map(([x, py]): [number, number] => [1600 - x, py]);
    paths.push('M' + points.map(([x, py]) => `${x.toFixed(1)} ${py.toFixed(1)}`).join('L'));
    pads.push(points[3]);
  }
  return { paths, pads };
}

export function Intro({ state, mode, catalog, onStart }: { state: Exclude<IntroState, 'done'>; mode: DeskMode | null; catalog: CatalogPart[]; onStart: () => void }) {
  const { L } = useI18n();
  const art = useMemo(traces, []);
  const leaving = state === 'leaving';
  // The landing page fades once the desk behind it can be shown; until then it says the desk is loading.
  const reveal = leaving && mode !== null;
  return <section id="intro" className={reveal ? 'leaving reveal' : leaving ? 'leaving' : ''} aria-label={L.intro.label} aria-busy={leaving && !reveal}>
    <svg className="intro-traces" viewBox="0 0 1600 1000" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      {art.paths.map((d, i) => <path key={i} d={d} />)}
      {art.pads.map(([x, y], i) => <circle key={i} cx={x} cy={y} r={i % 3 ? 5 : 8} className={i % 3 ? '' : 'via'} />)}
    </svg>
    <div className="intro-content">
      <p className="intro-eyebrow"><span className="dot" aria-hidden="true" /><span><span lang="en">Wirewise</span> · {L.intro.eyebrow}</span></p>
      <h1 className="intro-title"><span>{L.intro.title[0]}</span> <span>{L.intro.title[1]}</span></h1>
      <p className="intro-lead">{L.intro.lead}</p>
      <button type="button" className="intro-cta" onClick={onStart} disabled={leaving} autoFocus>
        {L.intro.cta}<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" aria-hidden="true"><path d="M12 5v14M6 13l6 6 6-6" /></svg>
      </button>
      <p className="intro-meta">{L.intro.boards}{catalog.length > 0 && ` · ${L.intro.parts(catalog.length)}`}</p>
    </div>
    {leaving && !reveal && <p className="intro-wait" role="status">$ maker boot · {L.intro.loading}</p>}
  </section>;
}
