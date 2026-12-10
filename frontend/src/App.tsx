import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { Bom, CatalogPart, Constraints, SavedRun } from './api/types';
import { useRunStore } from './state/useRunStore';
import { DeskScene } from './components/DeskScene';
import { PromptPanel } from './components/PromptPanel';
import { AgentSteps } from './components/AgentSteps';
import { PreviewPanel } from './components/PreviewPanel';
import { StatusPill } from './components/StatusPill';
import { Ornament } from './components/Ornament';
import { PrintSheet } from './components/PrintSheet';
import { Modal } from './components/Modal';
import { SpecQuestions } from './components/SpecQuestions';
import { PartsApproval } from './components/PartsApproval';
import { PartsDialog } from './components/PartsDialog';
import { DICTS, LangContext, errorText, initialLang, logText, saveLang } from './i18n';
import type { Lang } from './i18n';

const demo = new URLSearchParams(location.search).get('demo') === '1';
const storageKey = 'wirewise:maker-projects:v1';
function loadProjects(): SavedRun[] {
  try { const data = JSON.parse(localStorage.getItem(storageKey) ?? '[]'); return Array.isArray(data) ? data.filter(run => run?.result?.bom?.components && run?.result?.wiring && run?.result?.validation && run?.result?.meta && typeof run?.description === 'string' && typeof run?.date === 'string').slice(0, 15) : []; }
  catch { return []; }
}
/** A boolean setting kept in this browser. */
function useStoredFlag(key: string, fallback: boolean) {
  const [value, setValue] = useState(() => { try { const saved = localStorage.getItem(key); return saved === null ? fallback : saved === '1'; } catch { return fallback; } });
  useEffect(() => { try { localStorage.setItem(key, value ? '1' : '0'); } catch { /* private mode */ } }, [key, value]);
  return [value, setValue] as const;
}

export default function App() {
  const [lang, setLang] = useState<Lang>(initialLang);
  const L = DICTS[lang];
  useEffect(() => saveLang(lang), [lang]);
  const i18n = useMemo(() => ({ lang, L, setLang }), [lang, L]);
  const { state, busy, start, answer, approveParts, replan, cancel, printed, restore } = useRunStore();
  const [description, setDescription] = useState(L.example), [constraints, setConstraints] = useState<Constraints>({ wireless: 'wifi' });
  const [depth, setDepth] = useState('detailed'), [catalog, setCatalog] = useState<CatalogPart[]>([]);
  const [mock, setMock] = useState(false), [serviceError, setServiceError] = useState(false);
  const [active, setActive] = useState('desk'), [sheetOpen, setSheetOpen] = useState(false);
  const [projects, setProjects] = useState<SavedRun[]>(loadProjects), [currentRun, setCurrentRun] = useState<SavedRun | null>(null);
  const [search, setSearch] = useState(''), [storageError, setStorageError] = useState(false);
  // Human steps of the agent graph: the spec writer's questions (on by default, like the earlier UI)
  // and the parts approval before wiring (off by default).
  const [askFirst, setAskFirst] = useStoredFlag('wirewise:ask-first', true);
  const [approveFirst, setApproveFirst] = useStoredFlag('wirewise:approve-parts', false);
  const [partsOpen, setPartsOpen] = useState<'approve' | 'edit' | null>(null);
  const lastRun = useRef<{ constraints: Constraints; depth: string }>({ constraints, depth });
  const previousResult = useRef(state.result);
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([
      fetch('/api/catalog', { signal: abort.signal }).then(r => { if (!r.ok) throw new Error(); return r.json(); }),
      fetch('/api/health', { signal: abort.signal }).then(r => { if (!r.ok) throw new Error(); return r.json(); }),
    ]).then(([parts, health]) => { setCatalog(parts); setMock(health.mock); }).catch(() => { if (!abort.signal.aborted) setServiceError(true); });
    return () => abort.abort();
  }, []);
  useEffect(() => {
    if (!state.result || previousResult.current === state.result) return;
    previousResult.current = state.result;
    const run: SavedRun = { id: crypto.randomUUID(), date: new Date().toISOString(), description: state.description, result: state.result };
    setCurrentRun(run);
    setProjects(old => [run, ...old].slice(0, 15));
  }, [state.result, state.description]);
  useEffect(() => {
    try { localStorage.setItem(storageKey, JSON.stringify(projects)); setStorageError(false); }
    catch { setStorageError(true); }
  }, [projects]);
  useEffect(() => { if (state.phase === 'ready') setSheetOpen(true); }, [state.phase]);
  useEffect(() => { if (state.phase !== 'approving' && partsOpen === 'approve') setPartsOpen(null); }, [state.phase, partsOpen]);
  const openSheet = useCallback(() => setSheetOpen(true), []);
  const closeSheet = useCallback(() => setSheetOpen(false), []);
  const changeLang = (next: Lang) => {
    // The untouched example follows the language; a description the user wrote stays as it is.
    if (description === L.example) setDescription(DICTS[next].example);
    setLang(next);
  };
  const submit = () => {
    setSheetOpen(false); setActive('desk');
    lastRun.current = { constraints, depth };
    const approve = [...(askFirst ? ['spec' as const] : []), ...(approveFirst ? ['bom' as const] : [])];
    // The recording matches the page language (the mock planner answers in the language it is given).
    void start(description.trim(), constraints, depth, demo ? (lang === 'en' ? '/demo-events.en.json' : '/demo-events.json') : null, approve);
  };
  const applyParts = (bom: Bom | null) => {
    const mode = partsOpen; setPartsOpen(null);
    if (mode === 'approve') approveParts(bom);
    else if (bom) { setSheetOpen(false); void replan(bom, lastRun.current.constraints, state.result?.meta.depth ?? lastRun.current.depth); }
  };
  const catalogChange = ({ id, part }: { id: string; part: CatalogPart | null }) => setCatalog(old => !part ? old.filter(p => p.id !== id) : old.some(p => p.id === id) ? old.map(p => p.id === id ? part : p) : [...old, part]);
  const closeMenu = () => { setActive('desk'); setSearch(''); };
  const filtered = catalog.filter(part => `${part.name} ${part.id} ${part.category}`.toLocaleLowerCase(L.locale).includes(search.toLocaleLowerCase(L.locale)));
  const pending = state.pending;
  const partsBom = partsOpen === 'approve' ? (pending?.stage === 'bom' ? pending.plan.bom : null) : partsOpen === 'edit' ? state.result?.bom ?? null : null;
  const menuTitle = active === 'projects' ? L.menu.projects : active === 'catalog' ? L.menu.catalog : L.menu.settingsTitle;
  return <LangContext.Provider value={i18n}>
    <DeskScene logs={state.logs} result={state.result} phase={state.phase} agent={state.agent} completed={state.completed} nodes={state.nodes} onPrinted={printed} onOpen={openSheet} />
    <div className="brand" aria-label="Wirewise">wirewise<span>{L.brandSub}</span></div>
    <div className="lang-toggle" role="group" aria-label={L.lang.label}>{(['en', 'tr'] as const).map(code => <button key={code} type="button" lang={code} aria-pressed={lang === code} title={DICTS[code].lang[code]} onClick={() => changeLang(code)}>{code.toUpperCase()}</button>)}</div>
    <StatusPill phase={state.phase} demo={demo} mock={mock} />
    <main className="stage">
      <PromptPanel description={description} onDescription={setDescription} constraints={constraints} onConstraints={setConstraints} busy={busy} waiting={state.phase === 'asking' || state.phase === 'approving'} onSubmit={submit} onCancel={cancel} demo={demo} notice={state.phase === 'idle' || state.phase === 'error'}>
        {state.phase === 'asking' && pending?.stage === 'spec' && <SpecQuestions key={pending.thread_id} spec={pending.spec} onAnswer={answer} onCancel={cancel} />}
        {state.phase === 'approving' && pending?.stage === 'bom' && <PartsApproval key={pending.thread_id} bom={pending.plan.bom} onApprove={() => approveParts(null)} onOpen={() => setPartsOpen('approve')} onCancel={cancel} />}
        <AgentSteps phase={state.phase} completed={state.completed} agent={state.agent} bom={state.bom} wiring={state.wiring} validation={state.validation} />
        {(state.error || serviceError) && <p role="alert" className="error-message">{state.error ? errorText(L, state.error) : L.serviceError}</p>}
        {state.phase === 'ready' && <div className="out-actions"><button className="openbtn show" id="openBtn" type="button" onClick={openSheet}>{L.output.open}</button>{!demo && <button className="openbtn show" id="editParts" type="button" onClick={() => setPartsOpen('edit')}>{L.parts.edit}</button>}</div>}
        <details className="activity"><summary>{L.output.activity} <span>{state.logs.length}</span></summary><ol>{state.logs.map((line, i) => <li key={i} data-level={line.level}>{logText(L, line)}</li>)}</ol></details>
      </PromptPanel>
      <PreviewPanel bom={state.bom} wiring={state.wiring} validation={state.validation} result={state.result} catalog={catalog} phase={state.phase} />
      <div className="mobile-menu"><button type="button" onClick={() => setActive('projects')}>{L.menu.projects}</button><button type="button" onClick={() => setActive('catalog')}>{L.menu.catalog}</button><button type="button" onClick={() => setActive('settings')}>{L.menu.settings}</button></div>
    </main>
    {state.phase === 'ready' && !sheetOpen && <div id="hint" className="show">{L.output.hint}</div>}
    <Ornament active={active} onSelect={id => { if (!busy || id === 'desk') setActive(id); }} />
    {active !== 'desk' && <Modal label={menuTitle} className="menu-dialog win" onClose={closeMenu}>
      <button className="close" type="button" aria-label={L.menu.back} onClick={closeMenu} autoFocus>×</button>
      <p className="kick">{L.menu.kick}</p>
      <h2 className="big">{menuTitle}</h2>
      {active === 'projects' && <><p className="sub">{L.projects.sub}</p>{storageError && <p role="status">{L.projects.storageError}</p>}{!projects.length && <p>{L.projects.empty}</p>}<div className="project-list">{projects.map(run => <button key={run.id} type="button" onClick={() => { previousResult.current = run.result; setCurrentRun(run); setDescription(run.description); restore(run.result, run.description); closeMenu(); setSheetOpen(true); }}><span><b>{run.result.bom.project_summary}</b><small>{new Date(run.date).toLocaleDateString(L.locale)} · {L.projects.partTypes(run.result.bom.components.length)}</small></span><span aria-hidden="true">↗</span></button>)}</div></>}
      {active === 'catalog' && <><label className="description-label" htmlFor="catalog-search">{L.catalog.search}</label><input id="catalog-search" type="search" value={search} onChange={event => setSearch(event.target.value)} placeholder={L.catalog.placeholder} /><p className="sub catalog-count">{L.catalog.count(filtered.length)}</p><div className="catalog-list">{filtered.map(part => <details key={part.id}><summary><b>{part.name}</b><span>{part.category}</span></summary><p className="mono">{part.pins.map(pin => pin.name).join(' · ') || L.catalog.noPins}</p>{part.notes.map((note, i) => <p key={i}>{note}</p>)}</details>)}</div></>}
      {active === 'settings' && <div className="settings-grid">
        <label htmlFor="lang">{L.lang.label}</label><select id="lang" value={lang} onChange={event => changeLang(event.target.value as Lang)}><option value="en">{L.lang.en}</option><option value="tr">{L.lang.tr}</option></select>
        <label htmlFor="depth">{L.settings.depth}</label><select id="depth" value={depth} onChange={event => setDepth(event.target.value)}><option value="detailed">{L.settings.detailed}</option><option value="fast">{L.settings.fast}</option></select>
        <label htmlFor="ask-first">{L.settings.ask}</label><select id="ask-first" value={askFirst ? 'ask' : 'skip'} onChange={event => setAskFirst(event.target.value === 'ask')}><option value="ask">{L.settings.askOn}</option><option value="skip">{L.settings.askOff}</option></select>
        <label htmlFor="approve-parts">{L.settings.approveParts}</label><select id="approve-parts" value={approveFirst ? 'approve' : 'skip'} onChange={event => setApproveFirst(event.target.value === 'approve')}><option value="approve">{L.settings.approveOn}</option><option value="skip">{L.settings.approveOff}</option></select>
        <label htmlFor="board">{L.settings.board}</label><select id="board" value={constraints.board ?? ''} onChange={event => setConstraints({ ...constraints, board: event.target.value || undefined })}><option value="">{L.settings.boardAuto}</option>{catalog.filter(part => part.category === 'board').map(part => <option key={part.id} value={part.id}>{part.name}</option>)}</select>
        <p className="sub">{demo ? L.settings.demo : mock ? L.settings.mock : L.settings.live}</p>
      </div>}
    </Modal>}
    {partsOpen && partsBom && <PartsDialog mode={partsOpen} bom={partsBom} catalog={catalog} onApply={applyParts} onClose={() => setPartsOpen(null)} onCatalog={catalogChange} />}
    {sheetOpen && currentRun && <PrintSheet run={currentRun} onClose={closeSheet} />}
  </LangContext.Provider>;
}
