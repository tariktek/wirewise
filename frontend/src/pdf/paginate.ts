import type { Result } from '../api/types';
import { connections, deviceName, devicesOf, validationStats } from '../api/types';
import type { Dict } from '../i18n';
import { wireColor } from '../scene/projectModel';
import type { SchematicImage } from '../scene/schematic';

const el = <K extends keyof HTMLElementTagNameMap>(tag: K, text = '', className = '') => {
  const node = document.createElement(tag); node.textContent = text; node.className = className; return node;
};
const chunks = (text: string, length = 650) => {
  const words = text.split(/\s+/); const out: string[] = []; let chunk = '';
  for (const word of words) { if (chunk.length + word.length > length && chunk) { out.push(chunk); chunk = ''; } chunk += (chunk ? ' ' : '') + word; }
  if (chunk) out.push(chunk); return out;
};
const HIDDEN_REVIEW_SKIPS = ['offline', 'allocator', 'no_board']; // nothing to report for these

/** Measure actual DOM rows at print size. Tables repeat their headings on each page. */
/** `schematics`: one image, or one per device of a plan of separate devices (`title` is the device name). */
export function paginateReport(result: Result, description: string, date: string, outputId: string, schematics: { image: SchematicImage; title: string }[], L: Dict): HTMLElement[] {
  const R = L.report;
  const measure = el('div', '', 'sheet-measure'); document.body.append(measure);
  const pages: HTMLElement[] = []; let body!: HTMLElement;
  const newPage = () => {
    const page = el('article', '', 'a4'); page.setAttribute('aria-label', R.pageAria(pages.length + 1)); page.lang = L.locale.slice(0, 2);
    const top = el('div', '', 'top'); top.append(el('span', R.head), el('span', R.output(outputId, new Date(date).toLocaleDateString(L.locale))));
    body = el('div', '', 'report-body');
    const footer = el('div', '', 'foot'); footer.append(el('span', R.footer), el('span', '', 'page-number'));
    page.append(top, body, footer); measure.append(page); pages.push(page); return page;
  };
  // Keep the complete schematic(s) ahead of all parts and connection tables, one page each.
  for (const { image: schematic, title } of schematics) {
    newPage();
    const schematicTitle = el('div', '', 'report-schematic-heading');
    schematicTitle.append(el('h2', title ? `${R.schematic} · ${title}` : R.schematic), el('p', result.bom.project_summary, 'report-schematic-title'));
    body.append(schematicTitle);
    const figure = el('figure', '', 'report-schematic');
    const image = el('img', '', 'report-schematic-image'); image.src = schematic.src; image.alt = title ? `${R.schematicAlt} · ${title}` : R.schematicAlt;
    figure.append(image); body.append(figure);
    const availableHeight = body.clientHeight - schematicTitle.getBoundingClientRect().height - 14;
    figure.style.height = `${availableHeight}px`;
    const scale = Math.min(body.clientWidth / schematic.width, availableHeight / schematic.height);
    image.style.width = `${schematic.width * scale}px`; image.style.height = `${schematic.height * scale}px`;
  }
  newPage();
  const summaryPage = pages[pages.length - 1];
  const overflows = () => body.scrollHeight > body.clientHeight + 1;
  const append = (node: HTMLElement) => {
    body.append(node);
    if (overflows() && body.children.length > 1) { node.remove(); newPage(); body.append(node); }
  };
  const textBlock = (text: string, className = '') => chunks(text).forEach(chunk => append(el('p', chunk, className)));
  const heading = (text: string) => append(el('h3', text));
  const subheading = (text: string) => append(el('h4', text));
  const title = el('div'); title.append(el('h1', result.bom.project_summary || R.untitled)); append(title);
  textBlock(`“${description}”`, 'desc');
  const stats = validationStats(result.validation);
  const rounds = Object.values(result.meta.steps).reduce((n, step) => n + step.repair_rounds, 0);
  const status = el('div', '', 'st');
  for (const [value, label] of [[R.checks(stats.passed, stats.total), R.checksLabel], [R.issues(stats.errors.length, stats.warnings.length), R.issuesLabel], [R.rounds(rounds), R.roundsLabel]]) {
    const item = el('div'); item.append(el('b', value), el('span', label)); status.append(item);
  }
  append(status);
  if (!stats.errors.length) summaryPage.append(el('div', R.stamp, 'stamp'));
  type Cell = string | HTMLElement;
  const table = (title: string, columns: string[], rows: Cell[][], className: string) => {
    let section!: HTMLElement, tbody!: HTMLTableSectionElement;
    const begin = (continued = false) => {
      section = el('section'); section.append(el('h3', title + (continued ? R.continued : '')));
      const table = el('table', '', className), head = el('thead'), tr = el('tr'); columns.forEach(column => tr.append(el('th', column))); head.append(tr);
      tbody = el('tbody'); table.append(head, tbody); section.append(table); body.append(section);
    };
    begin();
    rows.forEach(cells => {
      // Break unusually verbose backend cells into continuation rows, without losing any text.
      const segments = cells.map(cell => typeof cell === 'string' ? chunks(cell, 450) : [cell]);
      for (let index = 0; index < Math.max(1, ...segments.map(s => s.length)); index++) {
        const row = el('tr');
        segments.forEach(segment => { const td = el('td'); const value = segment[index]; if (value instanceof HTMLElement) td.append(value); else td.textContent = value ?? ''; row.append(td); });
        tbody.append(row);
        if (overflows()) {
          row.remove(); if (!tbody.children.length) section.remove();
          newPage(); begin(true); tbody.append(row);
        }
      }
    });
    if (!rows.length) { const row = el('tr'), cell = el('td', R.none); cell.colSpan = columns.length; row.append(cell); tbody.append(row); }
  };
  // Parts learned from the web stay marked until a person checks them against the datasheet.
  const unitNames = Object.fromEntries(devicesOf(result.bom).map(device => [device.id, deviceName(device)]));
  const partName = (part: Result['bom']['components'][number]) => (part.device && unitNames[part.device] ? `[${unitNames[part.device]}] ` : '') + (part.name ?? part.id) + (part.learned ? ` (${part.verified ? R.learnedChecked : R.learned})` : '');
  table(R.partsTable, R.partCols, result.bom.components.map((part, i) => [String(i + 1), partName(part), String(part.quantity), part.role]), 'parts-table');
  const names = Object.fromEntries(result.bom.components.map(part => [part.instance_id, part.name ?? part.id]));
  table(R.wiresTable, R.wireCols, connections(result.wiring).map(wire => {
    const color = el('span'), swatch = el('i', '', 'w'); swatch.style.background = wireColor(wire); color.append(swatch, document.createTextNode(L.colors[wire.wire_color ?? ''] ?? wire.wire_color ?? R.signal));
    const via = (wire.via ?? []).map(v => `${names[v.instance_id] ?? v.instance_id}: ${v.note}`).join('; ');
    return [`${names[wire.from.instance_id] ?? wire.from.instance_id} · ${wire.from.pin}`, `${names[wire.to.instance_id] ?? wire.to.instance_id} · ${wire.to.pin}`, [wire.signal, wire.note, via].filter(Boolean).join(' · '), color];
  }), 'connections-table');
  heading(R.warnings);
  // Validator messages are English by design; the code's title is shown in the UI language.
  const issue = (code: string, message: string) => `${code}${L.codes[code] ? ` (${L.codes[code]})` : ''}: ${message}`;
  const reviewIssues = Object.values(result.reviews ?? {}).flatMap(review => review.issues.map(item => `${R.review(item.severity === 'major')}: ${item.message}`));
  const notices = [...stats.errors.map(e => `${R.error} · ${issue(e.code, e.message)}`), ...stats.warnings.map(w => issue(w.code, w.message)), ...reviewIssues, ...result.wiring.safety_warnings, ...result.bom.missing_from_catalog.map(R.missing)];
  if (!notices.length) textBlock(R.noIssues, 'box');
  notices.forEach(notice => textBlock(notice, 'box'));
  for (const [step, meta] of Object.entries(result.meta.steps)) if (meta.repair_rounds) textBlock(R.repairs(step, meta.repair_rounds, meta.initial_error_codes.join(', ')), 'box');
  if (result.bom.power_plan) { heading(R.power); textBlock(result.bom.power_plan); }
  if (result.bom.clarifying_questions.length) { heading(R.questions); result.bom.clarifying_questions.forEach(q => textBlock(q, 'box')); }
  if (result.bom.assumptions.length) { heading(R.assumptions); result.bom.assumptions.forEach(a => textBlock(`• ${a}`)); }
  heading(R.assembly);
  const notes = result.wiring.wiring_notes.length ? result.wiring.wiring_notes : R.assemblyDefault;
  notes.forEach((note, i) => textBlock(`${i + 1}. ${note}`));
  if (Object.keys(result.wiring.firmware_pin_map).length) {
    heading(R.pinMap);
    Object.entries(result.wiring.firmware_pin_map).forEach(([key, value]) => textBlock(`${key}: ${value}`, 'mono'));
  }

  // 5 · What each agent contributed: the spec writer (with the user's answers), the researcher, the
  // part finder and the two reviewers. Sections with nothing to say are left out.
  const agentSections: (() => void)[] = [];
  const spec = result.spec;
  if (spec) agentSections.push(() => {
    subheading(R.spec);
    if (spec.summary) textBlock(spec.summary);
    const answers = (spec.answers ?? []).filter(a => a.answer.trim());
    const rows: [string, string][] = [
      [R.specRows.product_type, spec.product_type ?? ''], [R.specRows.use, spec.use ?? ''], [R.specRows.environment, spec.environment ?? ''],
      [R.specRows.inputs, (spec.inputs ?? []).join(', ')], [R.specRows.outputs, (spec.outputs ?? []).join(', ')],
      [R.specRows.link, spec.link?.length ? spec.link.map(k => R.links[k] ?? k).join(', ') : R.standalone],
      [R.specRows.power, spec.power ? R.powers[spec.power] ?? spec.power : ''],
      [R.specRows.architecture, spec.architecture ? [L.ask.archs[spec.architecture], spec.architecture_why].filter(Boolean).join(' · ') : ''],
    ];
    rows.filter(([, value]) => value).forEach(([label, value]) => textBlock(`${label}: ${value}`));
    answers.forEach(a => textBlock(`${R.specRows.answers} · ${a.question} → ${a.answer}`, 'box'));
  });
  const research = result.research;
  if (research) agentSections.push(() => {
    const skip = (research.skipped ?? '').split(':')[0];
    if (!research.must_have.length && !research.nice_to_have.length) { if (skip) { subheading(R.research); textBlock(R.researchSkipped[skip] ?? research.skipped ?? ''); } return; }
    subheading(R.research);
    const urls = research.sources.filter(s => /^https?:\/\//.test(s.url)).map(s => s.url);
    const cite = (sources?: string[]) => (sources ?? []).map(u => urls.indexOf(u) + 1).filter(n => n > 0).map(n => `[${n}]`).join('');
    for (const [label, items] of [[R.mustHave, research.must_have], [R.niceToHave, research.nice_to_have]] as const) {
      if (!items.length) continue;
      textBlock(label, 'lbl');
      items.forEach(f => textBlock(`• ${f.feature}${cite(f.sources) ? ` ${cite(f.sources)}` : ''}${f.why ? `: ${f.why}` : ''}`));
    }
    if (urls.length) { textBlock(R.sources, 'lbl'); research.sources.filter(s => urls.includes(s.url)).forEach((s, i) => textBlock(`[${i + 1}] ${s.title ? `${s.title} · ` : ''}${s.url}`, 'mono')); }
  });
  const sourcing = result.sourcing ?? [];
  if (sourcing.length) agentSections.push(() => {
    subheading(R.finder);
    sourcing.forEach(x => textBlock(`${x.name || x.request}${x.id ? ` (${x.id})` : ''}: ${R.lookup[x.status] ?? x.status}${x.reason ? `, ${x.reason}` : ''}${x.urls?.length ? ` · ${x.urls.join(' · ')}` : ''}`, x.status === 'failed' ? 'box' : ''));
  });
  const reviews = Object.entries(result.reviews ?? {}).filter(([, r]) => !HIDDEN_REVIEW_SKIPS.includes(r.skipped ?? ''));
  if (reviews.length) agentSections.push(() => {
    subheading(R.reviews);
    reviews.forEach(([key, r]) => {
      const who = R.reviewer[key] ?? key;
      if (r.skipped) { textBlock(`${who}: ${R.notRun(L.skip[r.skipped] ?? r.skipped)}`); return; }
      const revise = r.verdict === 'revise' && r.issues.some(i => i.severity === 'major');
      textBlock(`${who}: ${R.verdict(revise)}${r.rounds ? ` · ${R.sentBack(r.rounds)}` : ''}${r.summary ? `. ${r.summary}` : ''}`);
      if (r.coverage?.length) { textBlock(R.mustHaveFeatures, 'lbl'); r.coverage.forEach(c => textBlock(`• ${c.feature}: ${R.coverage[c.status] ?? c.status}`)); }
    });
  });
  const alternatives = result.bom.alternatives ?? [];
  if (alternatives.length) agentSections.push(() => {
    subheading(R.alternatives);
    const name = (id: string) => result.bom.components.find(p => p.id === id)?.name ?? id;
    alternatives.forEach(a => textBlock(`• ${a.with_id} ${R.instead} ${name(a.replace_id)}${a.tradeoff ? `: ${a.tradeoff}` : ''}`));
  });
  if (agentSections.length) { heading(R.agents); agentSections.forEach(section => section()); }

  const hasRelay = result.bom.components.some(p => /relay|röle/i.test(`${p.id} ${p.name}`));
  if (hasRelay && connections(result.wiring).some(w => /COM|NO|NC/.test(`${w.from.pin} ${w.to.pin}`))) textBlock(R.relay, 'box safety');
  textBlock(R.safety, 'safety');
  pages.forEach((page, i) => { page.querySelector('.page-number')!.textContent = R.page(i + 1, pages.length); });
  measure.remove(); return pages;
}
