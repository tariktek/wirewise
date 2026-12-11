import { createContext, useContext } from 'react';
import type { ErrorInfo, LogLine, Phase } from './api/types';

/** UI strings, English and Turkish. `tr` must have every key of `en` (the type checks it).
 * Plan content (summaries, roles, questions) comes from the model in the user's own language. */
export type Lang = 'en' | 'tr';

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

const en = {
  locale: 'en-GB',
  pageTitle: 'Maker Desk · Wirewise',
  intro: {
    label: 'Welcome to Wirewise', eyebrow: 'Maker desk', title: ['Describe the idea.', 'The desk wires it.'],
    lead: 'Turns your project into a checked parts list and a pin-by-pin wiring plan. AI plans it; code checks every pin against the catalog.',
    cta: 'Try the demo', loading: 'Loading the desk…', boards: 'ESP32 · Raspberry Pi Pico W · Arduino Uno R4',
    parts: (n: number) => `${n} parts`,
  },
  brandSub: 'maker desk',
  example: 'A system that runs a pump when the soil in my greenhouse gets dry and sends the moisture level to my phone.',
  lang: { label: 'Language', en: 'English', tr: 'Türkçe', switchTo: 'Switch language' },
  prompt: {
    title: 'What do you want to build?', sub: 'Describe your project and the workshop prepares it for you.',
    panel: 'Project panel', label: 'Project description',
    chips: { wifi: 'WiFi', battery: 'Runs on battery', budget: 'Budget: low' },
    submit: 'Send to the desk', running: 'The workshop is working…', waiting: 'Waiting for you…', demo: 'Play the demo', cancel: 'Cancel',
    notice: 'An AI model makes the plan and code checks it. Check the datasheets before you power anything. Your description goes to the AI model and a web search.',
  },
  menu: { label: 'Main menu', desk: 'Desk', projects: 'My projects', catalog: 'Parts library', settings: 'Settings', settingsTitle: 'Workshop settings', kick: 'WIREWISE · WORKSHOP', back: 'Back to the desk' },
  projects: { sub: 'Your last 15 projects are kept in this browser.', empty: 'Your first project shows up here once you send it to the desk.', partTypes: (n: number) => plural(n, 'part type', 'part types'), storageError: 'Could not save in this browser. You can download your output as a PDF.' },
  catalog: { search: 'Search parts', placeholder: 'ESP32, sensor, relay…', count: (n: number) => plural(n, 'part', 'parts'), noPins: 'No pin data' },
  settings: {
    depth: 'Planning mode', detailed: 'Detailed · research and review', fast: 'Fast · parts and wiring checks',
    board: 'Development board', boardAuto: 'Pick for the project', boardNone: 'No microcontroller (plain circuit)',
    ask: 'Extra questions', askOn: 'Ask before starting when needed', askOff: 'Go on with assumptions, no questions',
    approveParts: 'Parts approval', approveOn: 'Let me approve the parts before wiring', approveOff: 'Plan the wiring without waiting',
    demo: 'Demo mode: a recorded greenhouse project is replayed.', mock: 'Offline mode: projects are made by the local planner.', live: 'Projects are made with the model set on the server.',
  },
  serviceError: 'Could not reach the workshop. Check that the server is running and reload the page.',
  status: { idle: 'Workshop ready', asking: 'Waiting for your answer', approving: 'Waiting for your approval', selecting_parts: 'Parts designer at work', planning_wiring: 'Planning the wiring', validating: 'Checks running', printing: 'Printer working', ready: 'Output ready', error: 'Could not finish' } satisfies Record<Phase, string>,
  mode: { demo: 'DEMO', offline: 'OFFLINE' },
  steps: {
    label: 'Steps', parts: 'Parts designer', wiring: 'Wiring planner', validate: 'Checker', print: 'Printer',
    partsWork: 'Scanning the catalog…', wiringWork: 'Matching pins…', validateWork: 'Checking voltages and pins…', printWork: 'Printing the output…',
    partsDone: (n: number) => `${plural(n, 'part', 'parts')} picked`, wiringDone: (n: number) => `${plural(n, 'connection', 'connections')} planned`,
    validateDone: (passed: number, total: number, warnings: number) => `${passed}/${total} checks · ${plural(warnings, 'warning', 'warnings')}`, printDone: 'Output ready',
    asking: 'Waiting for your answer', approving: 'Waiting for your approval', agentWorking: (name: string) => `${name} at work…`, stopped: 'Stopped', queued: 'Up next',
  },
  nodes: {
    topology_search: 'Circuit library', spec_designer: 'Spec writer', spec_checks: 'Spec checks', spec_approval: 'Your answers',
    research_search: 'Web search', research_designer: 'Researcher', research_checks: 'Research checks',
    parts_finder: 'Part finder', bom_designer: 'Parts designer', bom_checks: 'Parts checks', bom_reviewer: 'Parts reviewer',
    bom_approval: 'Your parts approval', wiring_designer: 'Wiring planner', wiring_checks: 'Wiring checks', wiring_reviewer: 'Wiring reviewer',
  } as Record<string, string>,
  agent: 'Workshop agent',
  stepLabels: { topology: 'circuits', spec: 'spec', research: 'research', bom: 'parts', parts: 'part finder', wiring: 'wiring', check: 'checks', workshop: 'workshop', printer: 'printer', error: 'error' } as Record<string, string>,
  skip: { fast_mode: 'fast mode', offline: 'offline', allocator: 'pin allocator', no_board: 'no board', nothing_to_wire: 'nothing to wire', mcu_less: 'not needed for a plain circuit', checks_failed: 'checks still failing', unusable: 'no usable answer', no_search_key: 'no TAVILY_API_KEY', no_results: 'no results', search_failed: 'search failed' } as Record<string, string>,
  log: {
    idle: '$ maker — workshop ready', run: '$ maker run',
    boot: '$ maker boot', bootReady: '✓ workshop ready',
    bootCatalog: (parts: number, boards: number) => `catalog · ${plural(parts, 'part', 'parts')}, ${plural(boards, 'board', 'boards')}`,
    bootCatalogFail: 'catalog · unavailable',
    bootPlanner: (model: string, mock: boolean) => `planner · ${mock ? 'offline (mock)' : model}`,
    bootDesk: (mode: string) => `desk · ${mode === '3d' ? '3D scene ready' : mode === '2d' ? '2D view' : 'compact view'}`,
    start: (resumed: boolean): string => resumed ? 'Going on from where it paused…' : 'Preparing the project…',
    working: 'Working…',
    pausedSpec: (n: number) => n ? `${plural(n, 'question waits', 'questions wait')} for your answer` : 'Waiting for your approval',
    pausedBom: 'The parts list waits for your approval',
    retry: (codes: string) => codes ? `Repair requested: ${codes}` : 'The reviewer sent it back',
    codes: (codes: string) => `Checks: ${codes}`,
    skipped: (reason: string) => `Skipped (${reason})`,
    approvedSpec: (edited: boolean): string => edited ? 'Your answers were received' : 'Approved',
    approvedBom: (edited: boolean): string => edited ? 'Your edited list was approved' : 'Approved',
    finder: (found: string[], failed: string[]) => [found.length ? `found: ${found.join(', ')}` : '', failed.length ? `not found: ${failed.join('; ')}` : ''].filter(Boolean).join(' · ') || 'Nothing to look up',
    searched: (n: number) => plural(n, 'web result', 'web results'),
    topologies: (ids: string[], requested: string) => (requested === 'mcu' ? 'A microcontroller was asked for' : ids.length ? `Circuits without a microcontroller: ${ids.join(', ')}` : 'No plain circuit fits')
      + (requested === 'mcu_less' ? ' · no microcontroller was asked for' : ''),
    architecture: (arch: string, topology: string) => arch === 'mcu_less' ? `Plain circuit, no microcontroller (${topology})` : 'Microcontroller design',
    checked: 'Checks passed',
    reviewed: (major: number, minor: number) => major || minor ? `Review: ${major} major, ${minor} minor` : 'Review done',
    ready: 'Ready',
    summary: (errors: number, warnings: number) => `${plural(errors, 'error', 'errors')} · ${plural(warnings, 'warning', 'warnings')}`,
    replan: 'Re-planning the wiring for the new parts list…',
    printed: 'Output ready → tap the paper',
  },
  errors: {
    cancelled: 'Request cancelled.', interrupted: 'The connection closed before the output was complete. You can try again.',
    noStream: 'Could not start the live connection.', status: (code: string) => `The request could not be completed (${code}).`,
    expired: 'This plan has expired. Send your project to the desk again.', demo: 'Could not load the demo recording.',
    failed: 'The request could not be completed.', server: (detail: string) => detail,
    rateLimited: 'Too many requests in a short time. Wait a minute and try again.', generation: 'The plan could not be generated. Try again in a moment.',
    visitorLimit: 'You have used today’s plans on this site. Come back tomorrow, or watch the demo.',
    dailyBudget: 'The site has used today’s model budget. Come back tomorrow, or watch the demo.',
    busy: 'Many plans are running right now. Try again in a minute.', demoOnly: 'The live planner is closed now; the site plays the recorded demo.',
  },
  ask: {
    titleOne: 'One question before I start', titleMany: (n: number) => `${n} questions before I start`,
    understood: 'What I understood:', approach: 'Approach:',
    archs: { mcu: 'Microcontroller board with code', mcu_less: 'Plain circuit, no microcontroller or code' } as Record<string, string>,
    answer: 'Your answer', assumptions: (n: number) => `My assumptions (${n})`,
    go: 'Answer and go on', skip: 'Go on without answering', cancel: 'Cancel',
  },
  approve: {
    title: 'The parts wait for your approval', text: (n: number) => `${plural(n, 'part', 'parts')} picked. The wiring is planned for this list once you approve it.`,
    go: 'Approve parts and plan wiring', open: 'Open the parts list', cancel: 'Cancel',
  },
  parts: {
    title: 'Parts list', approveTitle: 'Approve the parts',
    note: 'Remove or swap parts, then re-plan the wiring for the new list.',
    approveNote: 'Remove or swap parts, then approve: the wiring is planned for this list.',
    part: 'Part', qty: 'Qty', role: 'Role', why: 'Why', board: 'board',
    remove: 'Remove', restore: 'Restore', swapTo: (name: string) => `Swap for ${name}`, swapped: 'instead of',
    replan: 'Re-plan wiring', approve: 'Approve and plan wiring', reset: 'Undo changes', close: 'Close', edit: 'Edit parts',
    learned: 'Learned from the web · not checked', verified: 'Learned from the web · checked', source: 'source',
    pins: (n: number) => `Pins to check (${n})`, markChecked: 'I checked it against the datasheet', unmarkChecked: 'Mark as not checked',
    forget: 'Delete from the catalog', forgetAsk: (name: string) => `Delete ${name} from the learned parts? Later plans will look it up again.`,
    forgotten: 'deleted from the catalog', editFailed: (detail: string) => `Could not change the catalog: ${detail}`,
    alternatives: 'Alternatives', missing: 'Not in the catalog',
  },
  output: { open: 'Open the output', hint: 'Tap the paper in the printer', activity: 'Workshop log' },
  site: {
    left: (n: number) => n === 0 ? 'No plans left today' : `${plural(n, 'plan', 'plans')} left today`,
    collect: 'For a few days your description and the results are kept to improve the project.',
    privacy: 'Privacy', github: 'Source on GitHub', watchDemo: 'Watch the demo',
    vote: 'Was this plan useful?', up: 'Useful', down: 'Not useful', comment: 'What was wrong or missing? (optional)',
    send: 'Send', thanks: 'Thanks, noted.', failed: 'Could not send. Try again.',
    token: 'Catalog edit token', tokenHint: 'Site owner only. Kept in this browser; lets you check or delete learned parts on the live site.',
  },
  preview: {
    title: 'Project preview', view: 'View', tabs: { '3d': '3D', schematic: 'Schematic', pcb: 'PCB' },
    soon: 'Soon', soonTitle: 'Coming in a later version', open: 'Show the preview', close: 'Hide the preview',
    parts: 'parts', wires: 'connections', checks: 'checks', checksTitle: 'Results of the parts list and wiring checks',
  },
  viewer: { aria: 'Rotatable 3D model of the project', unavailable: '3D preview is not available in this browser.', partsHere: 'Your parts are listed here.', useSchematic: 'Use the Schematic tab for the connections.' },
  schematic: { aria: 'Pin connection diagram of the project', failed: 'Could not load the diagram. The connection table is in the output.', empty: 'The connection diagram of your project shows up here.', devices: 'Devices of the project' },
  sheet: {
    label: 'Project output', preparing: 'Preparing the diagram…', failed: 'Could not prepare the diagram. You can try again.',
    pdf: '↓ Download as PDF', pdfBusy: 'Preparing…', pdfPreparing: 'Preparing the PDF…', pdfDone: 'PDF downloaded.', pdfFailed: 'Could not create the PDF. You can try again.',
    retry: 'Try again', close: 'Back to the desk', fileSuffix: 'output',
  },
  desk: {
    loading: 'Preparing the workshop…', fallback: 'Desk · 2D view', header: 'maker — workshop', booting: 'Starting…',
    scene: { codeTitle: 'Wirewise · Code', codeFolder: 'Code folder', codeSub: 'Firmware that matches the wiring', soon: 'COMING SOON', printing: (n: number) => `PRINTING ${n}%` },
    titles: { idle: 'Workshop ready', asking: 'I have a question', approving: 'Approve the parts', selecting_parts: 'Parts designer', planning_wiring: 'Wiring planner', validating: 'Checker', printing: 'Printer working', ready: 'Project done', error: 'Stopped' } satisfies Record<Phase, string>,
    paperHead: 'MAKER DESK', paperCounts: (p: number, w: number) => `${plural(p, 'part', 'parts')} · ${plural(w, 'connection', 'connections')}`, stamp: 'CHECKED',
  },
  report: {
    head: 'MAKER DESK', output: (id: string, date: string) => `OUTPUT #${id} · ${date}`, footer: 'This output is for planning.',
    page: (i: number, n: number) => `Page ${i}/${n}`, pageAria: (i: number) => `Project output, page ${i}`,
    schematic: 'Connection diagram', schematicAlt: 'The full pin connection diagram of the project', untitled: 'Project plan',
    checks: (p: number, t: number) => `${p}/${t} checks`, checksLabel: 'Parts list and wiring',
    issues: (e: number, w: number) => `${plural(e, 'error', 'errors')} · ${plural(w, 'warning', 'warnings')}`, issuesLabel: 'Validation results',
    rounds: (n: number) => plural(n, 'repair round', 'repair rounds'), roundsLabel: 'Automatic repair loops',
    stamp: 'CHECKED', continued: ' · continued', none: 'Nothing recorded.',
    partsTable: '1 · Parts list', partCols: ['#', 'Part', 'Qty', 'Role'],
    learned: 'learned from the web, not checked', learnedChecked: 'learned from the web, checked',
    wiresTable: '2 · Connections', wireCols: ['From', 'To', 'Signal / note', 'Wire'], signal: 'Signal',
    warnings: '3 · Warnings and repairs', error: 'ERROR', review: (major: boolean) => `Review (${major ? 'major' : 'note'})`,
    noIssues: 'The checks reported no errors or warnings.', missing: (name: string) => `Not found in the catalog: ${name}`,
    repairs: (step: string, n: number, codes: string) => `${step}: ${plural(n, 'repair round', 'repair rounds')}. Codes in the first check: ${codes || 'none reported'}.`,
    power: 'Power plan', questions: 'Questions to answer', assumptions: 'Assumptions',
    assembly: '4 · Assembly order',
    assemblyDefault: ['Power off. Compare the pins and supply voltages of the parts with their datasheets.', 'Wire the common ground and supply first, then the signal lines as in the connection table.', 'Check for shorts and wire directions before you power on.'],
    pinMap: 'Firmware pin map',
    relay: 'External load / mains warning: check the voltage and current of the load on relay connections. Never use a breadboard at mains voltage; it needs proper insulation and expert help.',
    safety: 'This output is for planning. Check the part datasheets before you wire anything.',
    agents: '5 · What the agents did',
    spec: 'Product spec (spec writer)', specRows: { product_type: 'Product type', use: 'How it is used', environment: 'Environment', inputs: 'Inputs', outputs: 'Outputs', link: 'Connection', power: 'Power', architecture: 'Approach', answers: 'Your answers' },
    standalone: 'none, works on its own',
    links: { usb_serial: 'USB cable to a computer', usb_hid: 'USB keyboard / mouse / gamepad', ble: 'Bluetooth LE', wifi: 'WiFi', lora: 'LoRa', lte: 'LTE (cellular)' } as Record<string, string>,
    powers: { usb: 'USB', adapter: 'Wall adapter', battery: 'Battery', battery_solar: 'Battery + solar panel' } as Record<string, string>,
    research: 'Features of this kind of product (researcher)', mustHave: 'Must have', niceToHave: 'Nice to have', sources: 'Sources',
    researchSkipped: { fast_mode: 'Fast mode: no web research; the parts were picked from the spec.', no_search_key: 'Web research is off: set TAVILY_API_KEY to compare with real products.', no_results: 'The web search found nothing for this product.', search_failed: 'The web search failed, so the parts were picked from the spec alone.' } as Record<string, string>,
    finder: 'Parts looked up on the web (part finder)', lookup: { found: 'found and learned', known: 'already in the catalog', failed: 'not found', skipped: 'not looked up' } as Record<string, string>,
    reviews: 'Reviews', reviewer: { bom: 'Parts reviewer', wiring: 'Wiring reviewer' } as Record<string, string>,
    verdict: (revise: boolean): string => revise ? 'changes suggested' : 'approved', sentBack: (n: number) => `sent back ${n}×`, notRun: (reason: string) => `not run (${reason})`,
    coverage: { covered: 'covered', missing: 'missing', not_needed: 'not needed' } as Record<string, string>, mustHaveFeatures: 'Must-have features',
    alternatives: 'Alternatives', instead: 'instead of',
  },
  colors: { red: 'Red', black: 'Black', purple: 'Purple', green: 'Green', teal: 'Teal', blue: 'Blue', yellow: 'Yellow', orange: 'Orange', white: 'White' } as Record<string, string>,
  codes: {
    ARCHITECTURE_LOCK: 'Board added to a plain circuit', NO_SUPPLY: 'No power source', VALUE_MISSING: 'Part value missing',
    VALUE_INVALID: 'Unreadable part value', UNKNOWN_TOPOLOGY: 'Unknown circuit type', ARCHITECTURE_CONFLICT: 'Wireless link needs a microcontroller',
    LED_NO_RESISTOR: 'LED without a resistor', LED_OVERCURRENT: 'Too much LED current', OUTPUT_OVERLOAD: 'Output overloaded',
    OPEN_COLLECTOR_NO_PULLUP: 'Open-collector output without pull-up', UNUSED_CMOS_INPUT: 'Unused CMOS input floating',
    FLYBACK_MISSING: 'Flyback diode missing', TIMING_555: '555 timing', TIMING_555_R1: '555 R1 too small',
    UNKNOWN_COMPONENT: 'Part not in the catalog', DUPLICATE_INSTANCE_ID: 'Duplicate instance id', NO_BOARD: 'No board',
    MULTIPLE_BOARDS: 'More than one board', LOGIC_LEVEL_MISMATCH: 'Logic level mismatch', I2C_ADDRESS_CONFLICT: 'I2C address conflict',
    INSUFFICIENT_ADC: 'Not enough analog inputs', MISSING_INTERFACE: 'Board lacks an interface', UART_SHORTAGE: 'Not enough UARTs',
    HIGH_CURRENT_LOAD: 'High-current load', POWER_BUDGET: 'Power budget', BATTERY_RUNTIME: 'Battery runtime',
    UNKNOWN_INSTANCE: 'Unknown part in wiring', UNKNOWN_PIN: 'Unknown pin', FORBIDDEN_PIN: 'Forbidden pin', PIN_CONFLICT: 'Pin used twice',
    INPUT_ONLY_AS_OUTPUT: 'Input-only pin used as output', CAPABILITY_MISMATCH: 'Pin cannot do this', ADC2_WITH_WIFI: 'ADC2 pin with WiFi',
    STRAPPING_PIN_USED: 'Boot strapping pin', NON_DEFAULT_BUS_PIN: 'Bus on non-default pins', BUS_SPLIT: 'Bus split',
    SIGNAL_TYPE_MISMATCH: 'Signal type mismatch', UART_NOT_CROSSED: 'UART not crossed', VOLTAGE_MISMATCH: 'Voltage mismatch',
    UNSAFE_LOGIC_LEVEL: 'Unsafe logic level', MISSING_POWER: 'Power pin not connected', MISSING_GROUND: 'Ground not connected',
    UNCONNECTED_REQUIRED_PIN: 'Required pin not connected', FLOATING_GROUND: 'Floating ground', RAIL_OVERCURRENT: 'Rail overloaded',
    MISSING_PULLUP: 'Missing pull-up',
  } as Record<string, string>,
};
export type Dict = typeof en;

const trPlural = (n: number, word: string) => `${n} ${word}`;

const tr: Dict = {
  locale: 'tr-TR',
  pageTitle: 'Maker Masası · Wirewise',
  intro: {
    label: 'Wirewise\'a hoş geldin', eyebrow: 'Maker masası', title: ['Fikrini anlat.', 'Kabloları masa çizsin.'],
    lead: 'Yazdığın projeyi doğrulanmış bir parça listesine ve pin pin bağlantı şemasına çevirir. Yapay zekâ planlar; her pini kod, katalogla tek tek kontrol eder.',
    cta: 'Demoyu dene', loading: 'Masa hazırlanıyor…', boards: 'ESP32 · Raspberry Pi Pico W · Arduino Uno R4',
    parts: (n: number) => `${n} parça`,
  },
  brandSub: 'maker masası',
  example: 'Seradaki toprak kuruyunca pompayı çalıştıran, nem durumunu telefonuma bildiren bir sistem.',
  lang: { label: 'Dil', en: 'English', tr: 'Türkçe', switchTo: 'Dili değiştir' },
  prompt: {
    title: 'Ne yapmak istiyorsun?', sub: 'Projeni anlat, atölye senin için hazırlasın.',
    panel: 'Proje paneli', label: 'Proje tanımı',
    chips: { wifi: 'WiFi', battery: 'Pille çalışsın', budget: 'Bütçe: düşük' },
    submit: 'Masaya gönder', running: 'Atölye çalışıyor…', waiting: 'Seni bekliyor…', demo: 'Demoyu oynat', cancel: 'İptal et',
    notice: 'Planı yapay zekâ modeli hazırlar, kod kontrol eder. Enerji vermeden önce datasheet’lere bak. Tanımın yapay zekâ modeline ve web aramasına gider.',
  },
  menu: { label: 'Ana menü', desk: 'Masa', projects: 'Projelerim', catalog: 'Parça kütüphanesi', settings: 'Ayarlar', settingsTitle: 'Atölye ayarları', kick: 'WIREWISE · ATÖLYE', back: 'Masaya dön' },
  projects: { sub: 'Son 15 proje bu tarayıcıda saklanır.', empty: 'İlk projeni masaya gönderdiğinde burada görünecek.', partTypes: (n: number) => trPlural(n, 'parça türü'), storageError: 'Tarayıcıya kaydedilemedi. Çıktını PDF olarak indirebilirsin.' },
  catalog: { search: 'Parça ara', placeholder: 'ESP32, sensör, röle…', count: (n: number) => trPlural(n, 'parça'), noPins: 'Pin bilgisi yok' },
  settings: {
    depth: 'Planlama modu', detailed: 'Ayrıntılı · araştırma ve inceleme', fast: 'Hızlı · parça ve bağlantı kontrolleri',
    board: 'Geliştirme kartı', boardAuto: 'Projeye göre seçilsin', boardNone: 'Mikrodenetleyicisiz (basit devre)',
    ask: 'Ek sorular', askOn: 'Gerekirse başlamadan önce sorsun', askOff: 'Sormadan, varsayımlarla devam etsin',
    approveParts: 'Parça onayı', approveOn: 'Kablolamadan önce parçaları onaylayayım', approveOff: 'Beklemeden kablolamaya geçsin',
    demo: 'Demo modu: kayıtlı bir sera projesi oynatılır.', mock: 'Çevrimdışı mod: projeler yerel planlayıcıyla oluşturulur.', live: 'Projeler sunucuda ayarlanmış model ile hazırlanır.',
  },
  serviceError: 'Atölyeye bağlanılamadı. Sunucunun çalıştığını kontrol edip sayfayı yenile.',
  status: { idle: 'Atölye hazır', asking: 'Cevabını bekliyor', approving: 'Onayını bekliyor', selecting_parts: 'Parça seçici çalışıyor', planning_wiring: 'Kablolama planlanıyor', validating: 'Kontrolcü çalışıyor', printing: 'Yazıcı çalışıyor', ready: 'Çıktı hazır', error: 'İşlem tamamlanamadı' },
  mode: { demo: 'DEMO', offline: 'ÇEVRİMDIŞI' },
  steps: {
    label: 'İşlem adımları', parts: 'Parça seçici', wiring: 'Kablolama planlayıcı', validate: 'Kontrolcü', print: 'Yazıcı',
    partsWork: 'Katalog taranıyor…', wiringWork: 'Pinler eşleniyor…', validateWork: 'Voltaj ve pinler kontrol ediliyor…', printWork: 'Çıktı yazdırılıyor…',
    partsDone: (n: number) => `${n} parça seçildi`, wiringDone: (n: number) => `${n} bağlantı planlandı`,
    validateDone: (passed: number, total: number, warnings: number) => `${passed}/${total} doğrulama · ${warnings} uyarı`, printDone: 'Çıktı hazır',
    asking: 'Cevabını bekliyor', approving: 'Onayını bekliyor', agentWorking: (name: string) => `${name} çalışıyor…`, stopped: 'Durduruldu', queued: 'Sırada',
  },
  nodes: {
    topology_search: 'Devre kütüphanesi', spec_designer: 'Proje analisti', spec_checks: 'Proje kontrolcüsü', spec_approval: 'Senin cevapların',
    research_search: 'Web araştırmacısı', research_designer: 'Araştırmacı', research_checks: 'Araştırma kontrolcüsü',
    parts_finder: 'Parça araştırmacısı', bom_designer: 'Parça seçici', bom_checks: 'Parça kontrolcüsü', bom_reviewer: 'Parça inceleyicisi',
    bom_approval: 'Parça onayın', wiring_designer: 'Kablolama planlayıcı', wiring_checks: 'Bağlantı kontrolcüsü', wiring_reviewer: 'Bağlantı inceleyicisi',
  },
  agent: 'Atölye ajanı',
  stepLabels: { topology: 'devreler', spec: 'proje', research: 'araştırma', bom: 'parça', parts: 'parça bulucu', wiring: 'kablolama', check: 'kontrol', workshop: 'atölye', printer: 'yazıcı', error: 'hata' },
  skip: { fast_mode: 'hızlı mod', offline: 'çevrimdışı', allocator: 'pin dağıtıcı', no_board: 'kart yok', nothing_to_wire: 'bağlanacak parça yok', mcu_less: 'basit devrede gerekmez', checks_failed: 'kontroller hâlâ hatalı', unusable: 'kullanılabilir cevap yok', no_search_key: 'TAVILY_API_KEY yok', no_results: 'sonuç yok', search_failed: 'arama başarısız' },
  log: {
    idle: '$ maker — atölye hazır', run: '$ maker run',
    boot: '$ maker boot', bootReady: '✓ atölye hazır',
    bootCatalog: (parts: number, boards: number) => `katalog · ${parts} parça, ${boards} kart`,
    bootCatalogFail: 'katalog · ulaşılamıyor',
    bootPlanner: (model: string, mock: boolean) => `planlayıcı · ${mock ? 'çevrimdışı (mock)' : model}`,
    bootDesk: (mode: string) => `masa · ${mode === '3d' ? '3D sahne hazır' : mode === '2d' ? '2D görünüm' : 'kompakt görünüm'}`,
    start: (resumed: boolean) => resumed ? 'Kaldığı yerden devam ediliyor…' : 'Proje hazırlanıyor…',
    working: 'Çalışıyor…',
    pausedSpec: (n: number) => n ? `${n} soru cevabını bekliyor` : 'Onayını bekliyor',
    pausedBom: 'Parça listesi onayını bekliyor',
    retry: (codes: string) => codes ? `Düzeltme isteniyor: ${codes}` : 'İnceleme geri gönderdi',
    codes: (codes: string) => `Kontrol: ${codes}`,
    skipped: (reason: string) => `Atlandı (${reason})`,
    approvedSpec: (edited: boolean) => edited ? 'Cevapların alındı' : 'Onaylandı',
    approvedBom: (edited: boolean) => edited ? 'Düzenlediğin liste onaylandı' : 'Onaylandı',
    finder: (found: string[], failed: string[]) => [found.length ? `bulundu: ${found.join(', ')}` : '', failed.length ? `bulunamadı: ${failed.join('; ')}` : ''].filter(Boolean).join(' · ') || 'Aranacak parça yok',
    searched: (n: number) => `${n} web sonucu`,
    topologies: (ids: string[], requested: string) => (requested === 'mcu' ? 'Mikrodenetleyici istendi' : ids.length ? `Mikrodenetleyicisiz devreler: ${ids.join(', ')}` : 'Uyan basit devre yok')
      + (requested === 'mcu_less' ? ' · mikrodenetleyicisiz istendi' : ''),
    architecture: (arch: string, topology: string) => arch === 'mcu_less' ? `Basit devre, mikrodenetleyici yok (${topology})` : 'Mikrodenetleyicili tasarım',
    checked: 'Kontrol tamamlandı',
    reviewed: (major: number, minor: number) => major || minor ? `İnceleme: ${major} önemli, ${minor} küçük not` : 'İnceleme tamamlandı',
    ready: 'Hazırlandı',
    summary: (errors: number, warnings: number) => `${errors} hata · ${warnings} uyarı`,
    replan: 'Yeni parça listesi için kablolama yeniden planlanıyor…',
    printed: 'Çıktı hazır → kâğıda dokun',
  },
  errors: {
    cancelled: 'İstek iptal edildi.', interrupted: 'Bağlantı çıktı tamamlanmadan kesildi. Tekrar deneyebilirsin.',
    noStream: 'Canlı bağlantı başlatılamadı.', status: (code: string) => `İstek tamamlanamadı (${code}).`,
    expired: 'Bu planın süresi doldu. Projeni yeniden masaya gönder.', demo: 'Demo kaydı yüklenemedi.',
    failed: 'İstek tamamlanamadı.', server: (detail: string) => detail,
    rateLimited: 'Kısa sürede çok fazla istek geldi. Bir dakika bekleyip tekrar dene.', generation: 'Plan oluşturulamadı. Biraz sonra tekrar dene.',
    visitorLimit: 'Bu sitede bugünkü planlarını kullandın. Yarın tekrar gel ya da demoyu izle.',
    dailyBudget: 'Site bugünkü model bütçesini doldurdu. Yarın tekrar gel ya da demoyu izle.',
    busy: 'Şu anda çok sayıda plan çalışıyor. Bir dakika sonra tekrar dene.', demoOnly: 'Canlı planlayıcı şimdi kapalı; site kayıtlı demoyu oynatıyor.',
  },
  ask: {
    titleOne: 'Başlamadan önce bir sorum var', titleMany: (n: number) => `Başlamadan önce ${n} sorum var`,
    understood: 'Anladığım:', approach: 'Yaklaşım:',
    archs: { mcu: 'Kodlu mikrodenetleyici kartı', mcu_less: 'Mikrodenetleyicisiz, kodsuz basit devre' },
    answer: 'Cevabın', assumptions: (n: number) => `Varsayımlarım (${n})`,
    go: 'Cevapla ve devam et', skip: 'Cevaplamadan devam et', cancel: 'Vazgeç',
  },
  approve: {
    title: 'Parçalar onayını bekliyor', text: (n: number) => `${n} parça seçildi. Onayladığında kablolama bu listeye göre planlanır.`,
    go: 'Parçaları onayla ve kablola', open: 'Parça listesini aç', cancel: 'Vazgeç',
  },
  parts: {
    title: 'Parça listesi', approveTitle: 'Parçaları onayla',
    note: 'Parça çıkar ya da değiştir, sonra yeni liste için kablolamayı yeniden planla.',
    approveNote: 'Parça çıkar ya da değiştir, sonra onayla: kablolama bu listeye göre planlanır.',
    part: 'Parça', qty: 'Adet', role: 'Görevi', why: 'Neden', board: 'kart',
    remove: 'Çıkar', restore: 'Geri al', swapTo: (name: string) => `${name} ile değiştir`, swapped: 'yerine',
    replan: 'Kablolamayı yeniden planla', approve: 'Onayla ve kablola', reset: 'Değişiklikleri geri al', close: 'Kapat', edit: 'Parçaları düzenle',
    learned: "Web'den öğrenildi · kontrol edilmedi", verified: "Web'den öğrenildi · kontrol edildi", source: 'kaynak',
    pins: (n: number) => `Kontrol edilecek pinler (${n})`, markChecked: 'Datasheet ile kontrol ettim', unmarkChecked: 'Kontrol edilmedi say',
    forget: 'Katalogdan sil', forgetAsk: (name: string) => `${name} öğrenilen parçalardan silinsin mi? Sonraki planlar onu yeniden arar.`,
    forgotten: 'katalogdan silindi', editFailed: (detail: string) => `Katalog değiştirilemedi: ${detail}`,
    alternatives: 'Alternatifler', missing: 'Katalogda yok',
  },
  output: { open: 'Çıktıyı aç', hint: 'Yazıcıdaki kâğıda dokun', activity: 'Atölye günlüğü' },
  site: {
    left: (n: number) => n === 0 ? 'Bugün plan hakkın kalmadı' : `Bugün ${n} plan hakkın kaldı`,
    collect: 'Birkaç gün boyunca tanımın ve sonuçlar projeyi geliştirmek için saklanır.',
    privacy: 'Gizlilik', github: 'GitHub’da kaynak kod', watchDemo: 'Demoyu izle',
    vote: 'Bu plan işine yaradı mı?', up: 'Yaradı', down: 'Yaramadı', comment: 'Ne yanlış ya da eksikti? (isteğe bağlı)',
    send: 'Gönder', thanks: 'Teşekkürler, not edildi.', failed: 'Gönderilemedi. Tekrar dene.',
    token: 'Katalog düzenleme anahtarı', tokenHint: 'Yalnızca site sahibi için. Bu tarayıcıda saklanır; canlı sitede öğrenilen parçaları onaylamanı ya da silmeni sağlar.',
  },
  preview: {
    title: 'Proje önizleme', view: 'Görünüm', tabs: { '3d': '3D', schematic: 'Şema', pcb: 'PCB' },
    soon: 'Yakında', soonTitle: 'Sonraki sürümde gelecek', open: 'Önizlemeyi aç', close: 'Önizlemeyi kapat',
    parts: 'parça', wires: 'bağlantı', checks: 'kontrol', checksTitle: 'Parça listesi ve kablolama doğrulamalarının sonucu',
  },
  viewer: { aria: 'Projenin döndürülebilir 3D modeli', unavailable: '3D önizleme bu tarayıcıda kullanılamıyor.', partsHere: 'Parçaların burada listelenecek.', useSchematic: 'Bağlantılar için Şema sekmesini kullanabilirsin.' },
  schematic: { aria: 'Projenin pin bağlantı şeması', failed: 'Şema yüklenemedi. Bağlantı tablosu çıktıda mevcut.', empty: 'Projenin bağlantı şeması burada görünecek.', devices: 'Projenin cihazları' },
  sheet: {
    label: 'Proje çıktısı', preparing: 'Şema hazırlanıyor…', failed: 'Şema hazırlanamadı. Tekrar deneyebilirsin.',
    pdf: '↓ PDF olarak indir', pdfBusy: 'Hazırlanıyor…', pdfPreparing: 'PDF hazırlanıyor…', pdfDone: 'PDF indirildi.', pdfFailed: 'PDF oluşturulamadı. Tekrar deneyebilirsin.',
    retry: 'Tekrar dene', close: 'Masaya dön', fileSuffix: 'cikti',
  },
  desk: {
    loading: 'Atölye hazırlanıyor…', fallback: 'Masa · 2D görünüm', header: 'maker — atölye', booting: 'Başlatılıyor…',
    scene: { codeTitle: 'Wirewise · Kod', codeFolder: 'Kod klasörü', codeSub: 'Bağlantılarla uyumlu firmware', soon: 'YAKINDA', printing: (n: number) => `BASKI %${n}` },
    titles: { idle: 'Atölye hazır', asking: 'Sorum var', approving: 'Parçaları onayla', selecting_parts: 'Parça seçici', planning_wiring: 'Kablolama planlayıcı', validating: 'Kontrolcü', printing: 'Yazıcı çalışıyor', ready: 'Proje tamamlandı', error: 'İşlem durduruldu' },
    paperHead: 'MAKER MASASI', paperCounts: (p: number, w: number) => `${p} parça · ${w} bağlantı`, stamp: 'KONTROL',
  },
  report: {
    head: 'MAKER MASASI', output: (id: string, date: string) => `ÇIKTI #${id} · ${date}`, footer: 'Bu çıktı planlama amaçlıdır.',
    page: (i: number, n: number) => `Sayfa ${i}/${n}`, pageAria: (i: number) => `Proje çıktısı, sayfa ${i}`,
    schematic: 'Bağlantı şeması', schematicAlt: 'Projenin tam pin bağlantı şeması', untitled: 'Proje planı',
    checks: (p: number, t: number) => `${p}/${t} kontrol`, checksLabel: 'Parça listesi ve kablolama',
    issues: (e: number, w: number) => `${e} hata · ${w} uyarı`, issuesLabel: 'Doğrulama sonuçları',
    rounds: (n: number) => `${n} düzeltme turu`, roundsLabel: 'Otomatik onarım döngüleri',
    stamp: 'KONTROL EDİLDİ', continued: ' · devam', none: 'Kayıt yok.',
    partsTable: '1 · Parça listesi', partCols: ['#', 'Parça', 'Adet', 'Görevi'],
    learned: "web'den öğrenildi, kontrol edilmedi", learnedChecked: "web'den öğrenildi, kontrol edildi",
    wiresTable: '2 · Bağlantılar', wireCols: ['Nereden', 'Nereye', 'Sinyal / not', 'Kablo'], signal: 'Sinyal',
    warnings: '3 · Uyarı ve düzeltmeler', error: 'HATA', review: (major: boolean) => `İnceleme (${major ? 'önemli' : 'not'})`,
    noIssues: 'Doğrulamalarda hata veya uyarı raporlanmadı.', missing: (name: string) => `Katalogda bulunamadı: ${name}`,
    repairs: (step: string, n: number, codes: string) => `${step}: ${n} düzeltme turu. İlk kontroldeki kodlar: ${codes || 'raporlanmadı'}.`,
    power: 'Güç planı', questions: 'Yanıtlanması gereken sorular', assumptions: 'Varsayımlar',
    assembly: '4 · Montaj sırası',
    assemblyDefault: ['Gücü kapat. Parçaların pinlerini ve besleme gerilimlerini datasheet ile karşılaştır.', 'Önce ortak toprak ve besleme, ardından sinyal hatlarını bağlantı tablosuna göre bağla.', 'Güç vermeden önce kısa devre ve bağlantı yönlerini kontrol et.'],
    pinMap: 'Firmware pin haritası',
    relay: 'Harici yük / şebeke uyarısı: Röle bağlantılarında yükün gerilimini ve akımını kontrol edin. Şebeke geriliminde breadboard kullanmayın; uygun izolasyon ve uzman desteği gerekir.',
    safety: "Bu çıktı planlama amaçlıdır. Bağlamadan önce parçaların datasheet'lerini kontrol edin.",
    agents: '5 · Ajanların yaptıkları',
    spec: 'Ürün tanımı (proje analisti)', specRows: { product_type: 'Ürün türü', use: 'Nasıl kullanılıyor', environment: 'Ortam', inputs: 'Girişler', outputs: 'Çıkışlar', link: 'Bağlantı', power: 'Güç', architecture: 'Yaklaşım', answers: 'Cevapların' },
    standalone: 'yok, kendi başına çalışır',
    links: { usb_serial: 'Bilgisayara USB kablo', usb_hid: 'USB klavye / fare / oyun kolu', ble: 'Bluetooth LE', wifi: 'WiFi', lora: 'LoRa', lte: 'LTE (hücresel)' },
    powers: { usb: 'USB', adapter: 'Duvar adaptörü', battery: 'Pil', battery_solar: 'Pil + güneş paneli' },
    research: 'Bu tür ürünlerin özellikleri (araştırmacı)', mustHave: 'Olmazsa olmaz', niceToHave: 'Olsa iyi olur', sources: 'Kaynaklar',
    researchSkipped: { fast_mode: 'Hızlı mod: web araştırması yapılmadı; parçalar tanıma göre seçildi.', no_search_key: 'Web araştırması kapalı: gerçek ürünlerle karşılaştırmak için TAVILY_API_KEY ayarla.', no_results: 'Web araması bu ürün için bir şey bulamadı.', search_failed: 'Web araması başarısız oldu; parçalar yalnızca tanıma göre seçildi.' },
    finder: "Web'de aranan parçalar (parça bulucu)", lookup: { found: 'bulundu ve öğrenildi', known: 'zaten katalogda', failed: 'bulunamadı', skipped: 'aranmadı' },
    reviews: 'İncelemeler', reviewer: { bom: 'Parça inceleyicisi', wiring: 'Bağlantı inceleyicisi' },
    verdict: (revise: boolean) => revise ? 'değişiklik önerdi' : 'onayladı', sentBack: (n: number) => `${n} kez geri gönderdi`, notRun: (reason: string) => `çalışmadı (${reason})`,
    coverage: { covered: 'karşılandı', missing: 'eksik', not_needed: 'gerekmiyor' }, mustHaveFeatures: 'Olmazsa olmaz özellikler',
    alternatives: 'Alternatifler', instead: 'yerine',
  },
  colors: { red: 'Kırmızı', black: 'Siyah', purple: 'Mor', green: 'Yeşil', teal: 'Turkuaz', blue: 'Mavi', yellow: 'Sarı', orange: 'Turuncu', white: 'Beyaz' },
  codes: {
    ARCHITECTURE_LOCK: 'Basit devreye kart eklenmiş', NO_SUPPLY: 'Güç kaynağı yok', VALUE_MISSING: 'Parça değeri eksik',
    VALUE_INVALID: 'Okunamayan parça değeri', UNKNOWN_TOPOLOGY: 'Bilinmeyen devre türü', ARCHITECTURE_CONFLICT: 'Kablosuz bağlantı mikrodenetleyici ister',
    LED_NO_RESISTOR: 'Dirençsiz LED', LED_OVERCURRENT: 'LED akımı fazla', OUTPUT_OVERLOAD: 'Çıkış aşırı yüklü',
    OPEN_COLLECTOR_NO_PULLUP: 'Açık kollektör çıkışında pull-up yok', UNUSED_CMOS_INPUT: 'Boşta kalan CMOS girişi',
    FLYBACK_MISSING: 'Flyback diyotu eksik', TIMING_555: '555 zamanlaması', TIMING_555_R1: '555 R1 çok küçük',
    UNKNOWN_COMPONENT: 'Parça katalogda yok', DUPLICATE_INSTANCE_ID: 'Tekrarlanan örnek kimliği', NO_BOARD: 'Kart yok',
    MULTIPLE_BOARDS: 'Birden fazla kart', LOGIC_LEVEL_MISMATCH: 'Mantık seviyesi uyuşmazlığı', I2C_ADDRESS_CONFLICT: 'I2C adres çakışması',
    INSUFFICIENT_ADC: 'Yetersiz analog giriş', MISSING_INTERFACE: 'Kartta arayüz eksik', UART_SHORTAGE: 'Yetersiz UART',
    HIGH_CURRENT_LOAD: 'Yüksek akımlı yük', POWER_BUDGET: 'Güç bütçesi', BATTERY_RUNTIME: 'Pil ömrü',
    UNKNOWN_INSTANCE: 'Bağlantıda bilinmeyen parça', UNKNOWN_PIN: 'Bilinmeyen pin', FORBIDDEN_PIN: 'Yasak pin', PIN_CONFLICT: 'Pin iki kez kullanılmış',
    INPUT_ONLY_AS_OUTPUT: 'Yalnız giriş pini çıkış olarak kullanılmış', CAPABILITY_MISMATCH: 'Pin bunu yapamaz', ADC2_WITH_WIFI: 'WiFi ile ADC2 pini',
    STRAPPING_PIN_USED: 'Açılış (strapping) pini', NON_DEFAULT_BUS_PIN: 'Veri yolu varsayılan pinlerde değil', BUS_SPLIT: 'Bölünmüş veri yolu',
    SIGNAL_TYPE_MISMATCH: 'Sinyal türü uyuşmazlığı', UART_NOT_CROSSED: 'UART çaprazlanmamış', VOLTAGE_MISMATCH: 'Gerilim uyuşmazlığı',
    UNSAFE_LOGIC_LEVEL: 'Güvensiz mantık seviyesi', MISSING_POWER: 'Güç pini bağlı değil', MISSING_GROUND: 'GND bağlı değil',
    UNCONNECTED_REQUIRED_PIN: 'Gerekli pin bağlı değil', FLOATING_GROUND: 'Ortak olmayan GND', RAIL_OVERCURRENT: 'Besleme hattı aşırı yüklü',
    MISSING_PULLUP: 'Pull-up direnci eksik',
  },
};

export const DICTS: Record<Lang, Dict> = { en, tr };
const langKey = 'ww-lang'; // shared with the earlier static UI

/** The page always opens in English (user decision, 2026-12-10); Turkish is one click away. */
export function initialLang(): Lang { return 'en'; }
export function saveLang(lang: Lang) {
  try { localStorage.setItem(langKey, lang); } catch { /* private mode */ }
  document.documentElement.lang = lang;
  document.title = DICTS[lang].pageTitle;
}

export const LangContext = createContext<{ lang: Lang; L: Dict; setLang: (lang: Lang) => void }>({ lang: 'en', L: en, setLang: () => {} });
export const useI18n = () => useContext(LangContext);

export const nodeName = (L: Dict, node: string) => L.nodes[node] ?? L.agent;
export const errorText = (L: Dict, error: ErrorInfo) => {
  switch (error.code) {
    case 'status': return L.errors.status(error.detail ?? '');
    case 'server': return L.errors.server(error.detail ?? '');
    default: return L.errors[error.code];
  }
};
const reason = (L: Dict, value: unknown) => { const key = String(value ?? '').split(':')[0]; return L.skip[key] ?? String(value ?? ''); };

/** One activity line in the current language. Lines with `text` come as they are (recorded streams). */
export function logText(L: Dict, line: LogLine): string {
  if (!line.key) return line.text ?? '';
  const d = line as LogLine & Record<string, unknown>;
  const tag = (label: string) => `[${label}] `;
  const step = tag(L.stepLabels[String(d.step)] ?? String(d.step ?? ''));
  const codes = Array.isArray(d.codes) ? (d.codes as string[]).join(', ') : '';
  switch (line.key) {
    case 'idle': return L.log.idle;
    case 'boot': return L.log.boot;
    case 'bootCatalog': return L.log.bootCatalog(Number(d.parts) || 0, Number(d.boards) || 0);
    case 'bootCatalogFail': return L.log.bootCatalogFail;
    case 'bootPlanner': return L.log.bootPlanner(String(d.model ?? ''), !!d.mock);
    case 'bootDesk': return L.log.bootDesk(String(d.mode));
    case 'bootReady': return L.log.bootReady;
    case 'run': return d.slug ? `${L.log.run} ${String(d.slug)}` : L.log.run;
    case 'start': return tag(L.stepLabels.workshop) + L.log.start(!!d.resumed);
    case 'working': return tag(nodeName(L, String(d.node))) + L.log.working;
    case 'paused': return d.stage === 'bom' ? tag(L.stepLabels.bom) + L.log.pausedBom : tag(L.stepLabels.spec) + L.log.pausedSpec(Number(d.questions) || 0);
    case 'retry': return step + L.log.retry(codes);
    case 'codes': return step + L.log.codes(codes);
    case 'skipped': return step + L.log.skipped(reason(L, d.reason));
    case 'approved': return step + (d.step === 'bom' ? L.log.approvedBom(!!d.edited) : L.log.approvedSpec(!!d.edited));
    case 'finder': return tag(L.stepLabels.parts) + L.log.finder((d.found as string[]) ?? [], (d.failed as string[]) ?? []);
    case 'searched': return tag(L.stepLabels.research) + L.log.searched(Number(d.hits) || 0);
    case 'topologies': return tag(L.stepLabels.topology) + L.log.topologies((d.topologies as string[]) ?? [], String(d.requested ?? ''));
    case 'architecture': return tag(L.stepLabels.spec) + L.log.architecture(String(d.architecture ?? 'mcu'), String(d.topology ?? ''));
    case 'checked': return step + L.log.checked;
    case 'reviewed': return step + L.log.reviewed(Number(d.major) || 0, Number(d.minor) || 0);
    case 'ready': return step + L.log.ready;
    case 'summary': return tag(L.stepLabels.check) + L.log.summary(Number(d.errors) || 0, Number(d.warnings) || 0);
    case 'replan': return tag(L.stepLabels.wiring) + L.log.replan;
    case 'printed': return tag(L.stepLabels.printer) + L.log.printed;
    case 'error': return tag(L.stepLabels.error) + (line.error ? errorText(L, line.error) : '');
    default: return line.text ?? line.key;
  }
}
