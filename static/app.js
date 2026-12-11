/* Wirewise page controller: form, i18n, result tabs, tables, exports. The diagram lives in diagram.js. */
(function () {
  'use strict';

  // ------------------------------------------------------------------------------------------
  // i18n
  // ------------------------------------------------------------------------------------------
  const I18N = {
    en: {
      tagline: 'Describe your embedded project. Get a checked parts list and a pin-by-pin wiring plan.',
      describe: 'What do you want to build?', placeholder: 'e.g. Measure soil moisture in my greenhouse, run a pump when it is dry and notify my phone over WiFi',
      examples: 'Examples', wireless: 'Wireless', battery: 'Battery powered', budget: 'Budget', board: 'Board',
      any: 'Any', none: 'None', yes: 'Yes', no: 'No', low: 'Low', medium: 'Medium', high: 'High', auto: 'Auto',
      generate: 'Generate plan', working: 'Working…',
      emptyState: 'Describe a project or pick an example to see its parts and wiring.',
      agentsTitle: 'Agents',
      agentsIdle: 'Each step is its own agent. Code checks every answer and sends errors back for repair.',
      agentsNow: (name, s) => `Working: ${name} · ${s} s`,
      agentsPaused: name => `Waiting for you: ${name}`,
      agentsDone: (calls, tokens, s, depth) => `${calls} model request${calls === 1 ? '' : 's'} · ${tokens} tokens · ${s} s · ${depth}`,
      agentsFailed: 'Stopped with an error: see the message under the form.',
      agents: {
        spec: ['Spec writer', 'Turns your words into a product spec'],
        spec_ok: ['You', 'Approve or edit the spec'],
        research: ['Researcher', 'Finds must-have features on the web'],
        bom: ['Parts designer', 'Picks parts from the catalog'],
        finder: ['Part finder', 'Finds missing parts on the web'],
        bom_review: ['Parts reviewer', 'Checks the parts against the spec'],
        bom_ok: ['You', 'Approve or edit the parts'],
        wiring: ['Wiring designer', 'Wires every pin'],
        wiring_review: ['Wiring reviewer', 'Looks for what the checks miss'],
        layout: ['Diagram check', 'Code checks the drawing'],
      },
      agentKind: { llm: 'LLM', web: 'LLM + web', code: 'Code', you: 'You' },
      stages: { spec: 'Spec', research: 'Research', bom: 'Parts', wiring: 'Wiring', layout: 'Diagram' },
      roles: { spec: 'Writer', research: 'Researcher', bom: 'Designer', wiring: 'Designer', bom_review: 'Reviewer',
        wiring_review: 'Reviewer', layout: 'Drawing check', checks: 'Code checks', you: 'You', finder: 'Part finder' },
      finderDone: (f, x) => [f ? `${f} found` : '', x ? `${x} not found` : ''].filter(Boolean).join(' · ') || 'Done',
      sourcing: 'Parts found on the web', learnedTag: 'from the web · not checked by a person',
      verifiedTag: 'from the web · checked by a person', forgottenTag: 'deleted from the catalog',
      learnedPins: n => `Pins to check against the datasheet (${n})`,
      markChecked: 'Mark as checked', unmarkChecked: 'Mark as not checked', forget: 'Delete from catalog',
      forgetAsk: name => `Delete ${name} from the catalog? Later plans will look it up on the web again. It is also taken out of this plan.`,
      checkedDone: 'Marked as checked by a person', uncheckedDone: 'Marked as not checked', forgetDone: 'Deleted from the catalog and taken out of this plan',
      lookupStatus: { found: 'found and added to the catalog', known: 'already in the catalog', failed: 'not found', skipped: 'not looked up' },
      sourceLink: 'source',
      checks: { name: 'Code checks', done: 'Passed', fail: 'Found errors: back to repair', error: 'Errors left', skip: 'Not run' },
      checksDuty: { spec: 'Python, no AI', research: 'Python, no AI', bom: '13 rules in Python', wiring: '21 rules in Python' },
      flowKey: { llm: 'LLM agent', web: 'LLM agent with web search', code: 'code, no AI', you: 'you',
        repair: 'errors go back for repair', back: 'reviewer sends it back' },
      agentState: {
        idle: 'Ready', wait: 'Queued', pause: 'Waiting for you', error: 'Error',
        run: s => `Working · ${s} s`, fixChecks: (n, s) => `Repairing, round ${n} · ${s} s`, fixReview: s => `Fixing the reviewer's notes · ${s} s`,
        done: s => (s ? `Done · ${s} s` : 'Done'), left: n => `${n} major issue${n === 1 ? '' : 's'} left`,
        drawing: n => `${n} drawing problem${n === 1 ? '' : 's'}`,
      },
      agentSkip: { not_needed: 'Not needed · all parts in the catalog', fast_mode: 'Skipped · fast mode', offline: 'Not run · offline mode', allocator: 'Not run · pin allocator',
        no_board: 'Not run · no board', checks_failed: 'Not run · checks failed', unusable: 'No usable answer',
        no_search_key: 'Skipped · no Tavily key', no_results: 'Skipped · no results', search_failed: 'Skipped · search failed' },
      agentChip: { repairs: n => `↺ ${n} repair${n === 1 ? '' : 's'}`, back: n => `↩ sent back ${n}×`, approved: 'Approved',
        edited: 'You edited it', kept: 'You approved it', hits: n => `${n} web result${n === 1 ? '' : 's'}`,
        tokens: n => `${n} tokens`, strong: m => `stronger model: ${m}`, strongFailed: 'stronger model unavailable' },
      depth: 'Depth', depthFast: 'Fast', depthDetailed: 'Detailed',
      depthHint: { fast: 'Spec, parts and wiring with every check: about 3 model requests.',
        detailed: 'Adds web research and two AI reviewers: about 6–9 model requests.' },
      approve: 'Review the product spec before parts are picked',
      reviewTitle: 'Check the plan before parts are picked',
      reviewNote: 'This is what Wirewise understood. Fix anything that is wrong and answer the questions: the parts list will follow this spec.',
      reviewGo: 'Pick parts for this spec', cancel: 'Cancel',
      approveBom: 'Review the parts before the wiring is planned',
      approveParts: 'Approve parts and plan wiring',
      approveNote: 'The parts are waiting for your approval. Remove or swap parts, then approve: the wiring is planned for this list.',
      noticeApproveBom: 'The parts are waiting for your approval. Approve them as they are, or open the list to remove or swap parts first.',
      openParts: 'Open the parts list',
      reviews: 'Reviews', reviewBom: 'Parts review', reviewWiring: 'Wiring review', verdictApprove: 'Approved', verdictRevise: 'Changes suggested',
      sev: { major: 'major', minor: 'minor' }, coverage: 'Must-have features', status: { covered: 'covered', missing: 'missing', not_needed: 'not needed' },
      reviewRounds: n => `sent back ${n}×`, badgeReview: 'Reviewer suggests changes',
      reviewSkip: { fast_mode: 'not run (fast mode)', offline: 'not run (offline mode)', allocator: 'not run (pin allocator wiring)', no_board: 'not run (no board)', checks_failed: 'not run: the checks still found errors', unusable: 'no usable answer from the reviewer' },
      spec: 'Product spec', specType: 'Product type', specUse: 'How it is used', specEnv: 'Environment',
      specInputs: 'Inputs', specOutputs: 'Outputs', specLink: 'Connection', specPower: 'Power', specAnswers: 'Your answers',
      onePerLine: 'one per line', answerPh: 'Your answer (optional)', standalone: 'none, works on its own',
      features: 'Features of this kind of product', mustHave: 'Must have', niceToHave: 'Nice to have', sources: 'Sources',
      researchSkipped: { fast_mode: 'Fast mode: no web research; the parts were picked from the spec.', no_search_key: 'Web research is off: set TAVILY_API_KEY to compare with real products.', no_results: 'The web search found nothing for this product.', search_failed: 'The web search failed, so the parts were picked from the spec alone.' },
      links: { usb_serial: 'USB cable to a computer', usb_hid: 'USB keyboard / mouse / gamepad', ble: 'Bluetooth LE', wifi: 'WiFi', lora: 'LoRa', lte: 'LTE (cellular)' },
      powers: { usb: 'USB', adapter: 'Wall adapter', battery: 'Battery', battery_solar: 'Battery + solar panel' },
      downloadJson: 'Download JSON', copyMd: 'Copy as Markdown', wokwi: 'Export to Wokwi',
      tabDiagram: 'Wiring diagram', tabOverview: 'Overview', tabParts: 'Parts (BOM)', tabConnections: 'Connections', tabPower: 'Power & safety',
      dlSvg: 'Download SVG', dlPng: 'Download PNG', print: 'Print', fit: 'Fit', connTable: 'Connection table',
      viewSchematic: 'Schematic', viewWiring: 'Colour wires', viewLabel: 'Diagram style',
      legendSch: { wire: 'wire', junction: 'junction: wires meet at a pin', power: 'supply port: ports with one name are connected',
        ground: 'ground port (GND)', num: 'pin number' },
      hint: 'Scroll to zoom · drag to pan · click a part to trace its wires',
      layoutIssues: n => `The diagram could not draw ${n === 1 ? 'one wire or label' : n + ' wires or labels'} cleanly: check them in the connection table.`,
      diagramAria: 'Wiring diagram of the board and all connected parts',
      errors: n => `${n} error${n === 1 ? '' : 's'}`, warnings: n => `${n} warning${n === 1 ? '' : 's'}`, infos: n => `${n} note${n === 1 ? '' : 's'}`,
      allClear: 'No validation errors',
      summary: 'Summary', assumptions: 'Assumptions', questions: 'Questions before you build', validation: 'Validation',
      bomCheck: 'Parts check', wiringCheck: 'Wiring check', nothing: 'Nothing to report.',
      part: 'Part', qty: 'Qty', role: 'Role', iface: 'Interface', why: 'Why', actions: '',
      remove: 'Remove', restore: 'Restore', swapTo: name => `Swap for ${name}`, swapped: 'swapped for',
      replan: 'Re-plan wiring', resetEdits: 'Undo changes', editNote: 'Remove or swap parts, then re-plan the wiring for the new list.',
      alternatives: 'Alternatives', missing: 'Not in the catalog', instead: 'instead of',
      num: '#', from: 'From', to: 'To', signal: 'Signal', wire: 'Wire', via: 'Via', note: 'Note',
      checklist: 'Assembly checklist', pinMap: 'Firmware pin map', copy: 'Copy', copied: 'Copied',
      ckFixFirst: 'Fix the validation errors listed in Overview before you build this.',
      ckPowerOff: 'Unplug USB and disconnect every battery or adapter.',
      ckGround: 'Ground wires first', ckPower: 'Then the power wires', ckSignals: part => `Signals: ${part}`,
      ckFinal: 'Compare every wire with the table, check that no supply is shorted to GND, then power on.',
      connect: (a, b, c) => `${a} → ${b} (${c})`,
      noPinMap: 'The plan has no firmware pin map.', piNote: 'BCM numbering (gpiozero / lgpio)',
      powerPlan: 'Power plan', rails: 'Board rail usage (peak)', safety: 'Safety warnings', wiringNotes: 'Wiring notes', boardNotes: 'Board notes',
      external: 'fed by an external supply', railOver: 'over the rail limit', noRails: 'No board rail is used.',
      meta: m => `${m.model} · ${m.time} · ${m.tokens} tokens · ~$${m.cost}`,
      disclaimer: 'Generated wiring is a planning aid, not a verified schematic. Always check part datasheets and pinouts before powering a circuit. Never work on mains voltage (e.g. relay-switched 230V loads) without proper knowledge and protection. Handle Li-ion cells with a protected charger.',
      modeMock: 'Mock mode', modeLive: m => `Live · ${m}`,
      wokwiSkipped: n => `diagram.json saved. Not in Wokwi, left out: ${n}`, wokwiSaved: 'diagram.json saved: open wokwi.com, start a project and paste it into diagram.json.', mdCopied: 'Markdown copied to the clipboard',
      log: 'Log', logCopy: 'Copy', logClear: 'Clear', logCopied: 'Log copied',
      logEmpty: 'Nothing yet. Requests, results and errors show up here.',
      logServer: (mock, model) => mock ? 'Connected · mock mode, no API calls' : `Connected · live model ${model}`,
      logPlan: 'Plan', logReplan: 'Re-plan', logReady: (what, s) => `${what} ready in ${s} s`,
      logFailed: (what, msg) => `${what} failed: ${msg}`, logStepSpec: 'Spec', logStepBom: 'Parts', logStepWiring: 'Wiring',
      logPaused: 'Waiting for your review of the product spec', logApproved: 'approved', logEdited: 'approved with your edits',
      logStepResearch: 'Research', logStepBomReview: 'Parts review', logStepWiringReview: 'Wiring review',
      logPausedBom: 'Waiting for your approval of the parts',
      logReviewOk: m => `approved${m ? `, ${m} note${m === 1 ? '' : 's'}` : ''}`, logReviewBack: n => `asks for ${n} change${n === 1 ? '' : 's'}: sent back`,
      logReviewLeft: n => `still asks for ${n} change${n === 1 ? '' : 's'} after the last round`, logHits: n => `${n} web result${n === 1 ? '' : 's'}`,
      logSkip: { fast_mode: 'skipped (fast mode)', no_search_key: 'skipped (no TAVILY_API_KEY)', no_results: 'skipped (no results)', search_failed: 'skipped (search failed)' },
      logRounds: n => `${n} repair round${n === 1 ? '' : 's'}`, logTokens: (i, o) => `${i} in / ${o} out tokens`,
      logFirst: codes => `first answer had: ${codes}`, logCounts: (p, w) => `${p} parts, ${w} wires`,
      logChecks: (e, w) => `checks: ${e} error${e === 1 ? '' : 's'}, ${w} warning${w === 1 ? '' : 's'}`,
      logMissing: x => `not in the catalog: ${x}`, logQuestions: n => `${n} open question${n === 1 ? '' : 's'} in Overview`,
      logNoWires: 'no wires: only the board was planned', logWokwi: 'Wokwi export', logLeftOut: x => `left out: ${x}`,
      noticeMissing: x => `Not in the wiring plan (mechanics and other parts you source yourself): ${x}.`,
      noticeNotFound: x => `Looked up on the web but not found: ${x}.`,
      noticeNoWires: 'Only the board was planned. Answer the open questions in Overview, or name the parts you want.',
      logRunning: what => `${what} running…`,
      nodes: { parts_finder: 'Part finder', spec_designer: 'Spec writer', spec_checks: 'Spec checks', spec_approval: 'Your review', research_search: 'Web search', research_designer: 'Researcher', research_checks: 'Research checks', bom_reviewer: 'Parts reviewer', bom_approval: 'Your parts approval', wiring_reviewer: 'Wiring reviewer', bom_designer: 'Parts designer', bom_checks: 'Parts checks', wiring_designer: 'Wiring designer', wiring_checks: 'Wiring checks' },
      logNodeModel: (m, s, i, o) => `${m}, ${s} s, ${i} in / ${o} out tokens so far`,
      logCheckOk: 'passed', logCheckRetry: c => `found ${c}: sent back for repair`, logCheckLeft: c => `still ${c} after the last round`,
      logEscalate: c => `still ${c}: one more try with the stronger model`,
      logStrong: { complex: 'stronger model: big wiring job', failed: 'stronger model: last try', parts: 'stronger model: reading datasheets' },
      logFinder: (found, failed) => [found.length ? `found ${found.join(', ')}` : '', failed.length ? `not found: ${failed.join('; ')}` : ''].filter(Boolean).join(' · '),
      logStrongError: e => `stronger model unavailable, answered by the usual one (${e})`,
      replanned: 'Wiring re-planned', failed: 'Request failed', networkError: 'Could not reach the server.',
      colors: { red: 'red', black: 'black', blue: 'blue', yellow: 'yellow', green: 'green', orange: 'orange', purple: 'purple', white: 'white' },
      legend: { red: '+ supply', black: 'GND', blue: 'I2C / SPI data', yellow: 'clock', green: 'digital', orange: 'PWM', purple: 'analog', white: 'UART' },
      signals: { power: 'power', ground: 'ground', digital: 'digital', analog: 'analog', pwm: 'PWM', onewire: '1-Wire' },
      codes: {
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
      },
      ex: [
        ['Greenhouse', 'A system that measures soil moisture in my greenhouse, runs a pump when the soil is dry and sends notifications to my phone over WiFi'],
        ['Weather station', 'Battery-powered weather station with solar charging that logs temperature, humidity, pressure and light over WiFi'],
        ['Parking sensor', 'Measure the distance to the wall with an ultrasonic sensor and show it on a small OLED display'],
        ['Voice assistant', 'A small voice assistant with a microphone and a speaker, connected over WiFi'],
        ['Robot car', 'A two-wheel robot car with DC motors that avoids obstacles, running on an 18650 battery'],
        ['LED effects', 'Addressable LED strip light effects with a button to change the pattern'],
      ],
    },
    tr: {
      tagline: 'Gömülü projeni anlat. Kontrol edilmiş bir parça listesi ve pin pin bağlantı planı al.',
      describe: 'Ne yapmak istiyorsun?', placeholder: 'örn. Seradaki toprak nemini ölç, toprak kuruyunca pompayı çalıştır ve telefonuma WiFi ile bildirim gönder',
      examples: 'Örnekler', wireless: 'Kablosuz', battery: 'Pille çalışma', budget: 'Bütçe', board: 'Kart',
      any: 'Fark etmez', none: 'Yok', yes: 'Evet', no: 'Hayır', low: 'Düşük', medium: 'Orta', high: 'Yüksek', auto: 'Otomatik',
      generate: 'Plan oluştur', working: 'Çalışıyor…',
      emptyState: 'Parçaları ve bağlantıları görmek için bir proje anlat ya da bir örnek seç.',
      agentsTitle: 'Ajanlar',
      agentsIdle: 'Her adımı ayrı bir ajan yapar. Kod her cevabı denetler, hata varsa onarım için geri gönderir.',
      agentsNow: (name, s) => `Çalışıyor: ${name} · ${s} sn`,
      agentsPaused: name => `Seni bekliyor: ${name}`,
      agentsDone: (calls, tokens, s, depth) => `${calls} model isteği · ${tokens} token · ${s} sn · ${depth}`,
      agentsFailed: 'Bir hatayla durdu: formun altındaki mesaja bak.',
      agents: {
        spec: ['Tanım yazarı', 'Anlattığını ürün tanımına çevirir'],
        spec_ok: ['Sen', 'Tanımı onayla ya da düzelt'],
        research: ['Araştırmacı', 'Webde olmazsa olmaz özellikleri bulur'],
        bom: ['Parça tasarımcısı', 'Katalogdan parça seçer'],
        finder: ['Parça bulucu', 'Eksik parçayı webde bulur'],
        bom_review: ['Parça denetçisi', 'Parçaları tanıma göre denetler'],
        bom_ok: ['Sen', 'Parçaları onayla ya da düzelt'],
        wiring: ['Bağlantı tasarımcısı', 'Her pini bağlar'],
        wiring_review: ['Bağlantı denetçisi', 'Kontrollerin kaçırdığını arar'],
        layout: ['Şema kontrolü', 'Kod çizimi denetler'],
      },
      agentKind: { llm: 'LLM', web: 'LLM + web', code: 'Kod', you: 'Sen' },
      stages: { spec: 'Tanım', research: 'Araştırma', bom: 'Parçalar', wiring: 'Bağlantılar', layout: 'Şema' },
      roles: { spec: 'Yazar', research: 'Araştırmacı', bom: 'Tasarımcı', wiring: 'Tasarımcı', bom_review: 'Denetçi',
        wiring_review: 'Denetçi', layout: 'Çizim kontrolü', checks: 'Kod kontrolü', you: 'Sen', finder: 'Parça bulucu' },
      finderDone: (f, x) => [f ? `${f} bulundu` : '', x ? `${x} bulunamadı` : ''].filter(Boolean).join(' · ') || 'Tamam',
      sourcing: 'Webde bulunan parçalar', learnedTag: 'webden bulundu · henüz bir insan kontrol etmedi',
      verifiedTag: 'webden bulundu · bir insan kontrol etti', forgottenTag: 'katalogdan silindi',
      learnedPins: n => `Datasheet ile karşılaştırılacak pinler (${n})`,
      markChecked: 'Kontrol edildi olarak işaretle', unmarkChecked: 'Kontrol edilmedi olarak işaretle', forget: 'Katalogdan sil',
      forgetAsk: name => `${name} katalogdan silinsin mi? Sonraki planlar onu webde yeniden arar. Bu plandan da çıkarılır.`,
      checkedDone: 'Bir insan kontrol etti olarak işaretlendi', uncheckedDone: 'Kontrol edilmedi olarak işaretlendi', forgetDone: 'Katalogdan silindi ve bu plandan çıkarıldı',
      lookupStatus: { found: 'bulundu ve kataloğa eklendi', known: 'zaten katalogda', failed: 'bulunamadı', skipped: 'aranmadı' },
      sourceLink: 'kaynak',
      checks: { name: 'Kod kontrolleri', done: 'Geçti', fail: 'Hata buldu: onarıma döndü', error: 'Hata kaldı', skip: 'Çalışmadı' },
      checksDuty: { spec: 'Python, yapay zekâ yok', research: 'Python, yapay zekâ yok', bom: 'Python’da 13 kural', wiring: 'Python’da 21 kural' },
      flowKey: { llm: 'LLM ajanı', web: 'web araması yapan LLM ajanı', code: 'kod, yapay zekâ yok', you: 'sen',
        repair: 'hatalar onarıma döner', back: 'denetçi geri gönderir' },
      agentState: {
        idle: 'Hazır', wait: 'Sırada', pause: 'Onayını bekliyor', error: 'Hata',
        run: s => `Çalışıyor · ${s} sn`, fixChecks: (n, s) => `Onarıyor, ${n}. tur · ${s} sn`, fixReview: s => `Denetçinin notlarını düzeltiyor · ${s} sn`,
        done: s => (s ? `Tamam · ${s} sn` : 'Tamam'), left: n => `${n} önemli sorun kaldı`,
        drawing: n => `${n} çizim sorunu`,
      },
      agentSkip: { not_needed: 'Gerekmedi · tüm parçalar katalogda', fast_mode: 'Atlandı · hızlı mod', offline: 'Çalışmadı · deneme modu', allocator: 'Çalışmadı · pin dağıtıcı',
        no_board: 'Çalışmadı · kart yok', checks_failed: 'Çalışmadı · kontroller hata buldu', unusable: 'Kullanılabilir cevap yok',
        no_search_key: 'Atlandı · Tavily anahtarı yok', no_results: 'Atlandı · sonuç yok', search_failed: 'Atlandı · arama başarısız' },
      agentChip: { repairs: n => `↺ ${n} onarım`, back: n => `↩ ${n} kez geri gönderdi`, approved: 'Onayladı',
        edited: 'Düzenledin', kept: 'Onayladın', strong: m => `güçlü model: ${m}`, strongFailed: 'güçlü model kullanılamadı', hits: n => `${n} web sonucu`, tokens: n => `${n} token` },
      depth: 'Derinlik', depthFast: 'Hızlı', depthDetailed: 'Detaylı',
      depthHint: { fast: 'Tanım, parçalar ve bağlantılar, tüm kontrollerle: yaklaşık 3 model isteği.',
        detailed: 'Web araştırması ve iki yapay zekâ gözden geçireni ekler: yaklaşık 6–9 model isteği.' },
      approve: 'Parçalar seçilmeden önce ürün tanımını gözden geçir',
      reviewTitle: 'Parçalar seçilmeden önce planı kontrol et',
      reviewNote: "Wirewise'ın anladığı bu. Yanlış olanı düzelt ve soruları yanıtla: parça listesi bu tanıma göre hazırlanacak.",
      reviewGo: 'Bu tanıma göre parça seç', cancel: 'Vazgeç',
      approveBom: 'Bağlantılar planlanmadan önce parçaları gözden geçir',
      approveParts: 'Parçaları onayla ve bağlantıları planla',
      approveNote: 'Parçalar onayını bekliyor. Parça çıkar ya da değiştir, sonra onayla: bağlantılar bu listeye göre planlanır.',
      noticeApproveBom: 'Parçalar onayını bekliyor. Olduğu gibi onaylayabilir ya da önce listeyi açıp parça çıkarabilir veya değiştirebilirsin.',
      openParts: 'Parça listesini aç',
      reviews: 'İncelemeler', reviewBom: 'Parça incelemesi', reviewWiring: 'Bağlantı incelemesi', verdictApprove: 'Onaylandı', verdictRevise: 'Değişiklik önerildi',
      sev: { major: 'önemli', minor: 'küçük' }, coverage: 'Olmazsa olmaz özellikler', status: { covered: 'karşılandı', missing: 'eksik', not_needed: 'gerekmiyor' },
      reviewRounds: n => `${n} kez geri gönderildi`, badgeReview: 'İnceleme değişiklik öneriyor',
      reviewSkip: { fast_mode: 'çalışmadı (hızlı mod)', offline: 'çalışmadı (deneme modu)', allocator: 'çalışmadı (pin dağıtıcı bağlantısı)', no_board: 'çalışmadı (kart yok)', checks_failed: 'çalışmadı: kontroller hâlâ hata buldu', unusable: 'gözden geçirenden kullanılabilir cevap gelmedi' },
      spec: 'Ürün tanımı', specType: 'Ürün türü', specUse: 'Nasıl kullanılıyor', specEnv: 'Ortam',
      specInputs: 'Girişler', specOutputs: 'Çıkışlar', specLink: 'Bağlantı', specPower: 'Güç', specAnswers: 'Cevapların',
      onePerLine: 'her satıra bir tane', answerPh: 'Cevabın (isteğe bağlı)', standalone: 'yok, kendi başına çalışır',
      features: 'Bu tür ürünlerin özellikleri', mustHave: 'Olmazsa olmaz', niceToHave: 'Olsa iyi olur', sources: 'Kaynaklar',
      researchSkipped: { fast_mode: 'Hızlı mod: web araştırması yapılmadı; parçalar tanıma göre seçildi.', no_search_key: 'Web araştırması kapalı: gerçek ürünlerle karşılaştırmak için TAVILY_API_KEY ayarla.', no_results: 'Web araması bu ürün için bir şey bulamadı.', search_failed: 'Web araması başarısız oldu; parçalar yalnızca tanıma göre seçildi.' },
      links: { usb_serial: 'Bilgisayara USB kablo', usb_hid: 'USB klavye / fare / oyun kolu', ble: 'Bluetooth LE', wifi: 'WiFi', lora: 'LoRa', lte: 'LTE (hücresel)' },
      powers: { usb: 'USB', adapter: 'Duvar adaptörü', battery: 'Pil', battery_solar: 'Pil + güneş paneli' },
      downloadJson: 'JSON indir', copyMd: 'Markdown olarak kopyala', wokwi: "Wokwi'ye aktar",
      tabDiagram: 'Bağlantı şeması', tabOverview: 'Genel bakış', tabParts: 'Parçalar (BOM)', tabConnections: 'Bağlantılar', tabPower: 'Güç ve güvenlik',
      dlSvg: 'SVG indir', dlPng: 'PNG indir', print: 'Yazdır', fit: 'Sığdır', connTable: 'Bağlantı tablosu',
      viewSchematic: 'Şema', viewWiring: 'Renkli kablolar', viewLabel: 'Şema stili',
      legendSch: { wire: 'tel', junction: 'bağlantı noktası: teller bir pinde birleşir', power: 'besleme portu: aynı adlı portlar birbirine bağlıdır',
        ground: 'toprak portu (GND)', num: 'pin numarası' },
      hint: 'Yakınlaştırmak için kaydır · kaydırmak için sürükle · kablolarını görmek için bir parçaya tıkla',
      layoutIssues: n => `Şema ${n === 1 ? 'bir kabloyu ya da etiketi' : n + ' kabloyu ya da etiketi'} düzgün çizemedi: bağlantı tablosundan kontrol edin.`,
      diagramAria: 'Kartın ve bağlı tüm parçaların bağlantı şeması',
      errors: n => `${n} hata`, warnings: n => `${n} uyarı`, infos: n => `${n} not`,
      allClear: 'Doğrulama hatası yok',
      summary: 'Özet', assumptions: 'Varsayımlar', questions: 'Başlamadan önce sorular', validation: 'Doğrulama',
      bomCheck: 'Parça kontrolü', wiringCheck: 'Bağlantı kontrolü', nothing: 'Bildirilecek bir şey yok.',
      part: 'Parça', qty: 'Adet', role: 'Görev', iface: 'Arayüz', why: 'Neden', actions: '',
      remove: 'Çıkar', restore: 'Geri al', swapTo: name => `${name} ile değiştir`, swapped: 'yerine',
      replan: 'Bağlantıları yeniden planla', resetEdits: 'Değişiklikleri geri al', editNote: 'Parça çıkar ya da değiştir, sonra yeni liste için bağlantıları yeniden planla.',
      alternatives: 'Alternatifler', missing: 'Katalogda yok', instead: 'yerine',
      num: '#', from: 'Nereden', to: 'Nereye', signal: 'Sinyal', wire: 'Kablo', via: 'Üzerinden', note: 'Not',
      checklist: 'Montaj kontrol listesi', pinMap: 'Yazılım pin haritası', copy: 'Kopyala', copied: 'Kopyalandı',
      ckFixFirst: 'Kurmadan önce Genel bakış sekmesindeki doğrulama hatalarını düzelt.',
      ckPowerOff: 'USB kablosunu çıkar, tüm pil ve adaptörlerin bağlantısını kes.',
      ckGround: 'Önce GND kabloları', ckPower: 'Sonra güç kabloları', ckSignals: part => `Sinyaller: ${part}`,
      ckFinal: 'Her kabloyu tabloyla karşılaştır, hiçbir beslemenin GND’ye kısa devre olmadığını kontrol et, sonra enerji ver.',
      connect: (a, b, c) => `${a} → ${b} (${c})`,
      noPinMap: 'Planda yazılım pin haritası yok.', piNote: 'BCM numaralandırma (gpiozero / lgpio)',
      powerPlan: 'Güç planı', rails: 'Kart besleme hattı kullanımı (tepe)', safety: 'Güvenlik uyarıları', wiringNotes: 'Bağlantı notları', boardNotes: 'Kart notları',
      external: 'harici kaynaktan besleniyor', railOver: 'hat sınırının üstünde', noRails: 'Kartın besleme hatları kullanılmıyor.',
      meta: m => `${m.model} · ${m.time} · ${m.tokens} token · ~$${m.cost}`,
      disclaimer: 'Üretilen bağlantılar bir planlama yardımcısıdır, doğrulanmış bir şema değildir. Devreye enerji vermeden önce parça veri sayfalarını ve pin dizilimlerini mutlaka kontrol et. Yeterli bilgi ve koruma olmadan şebeke gerilimiyle (ör. röleyle anahtarlanan 230V yükler) çalışma. Li-ion hücreleri korumalı bir şarj devresiyle kullan.',
      modeMock: 'Deneme modu', modeLive: m => `Canlı · ${m}`,
      wokwiSkipped: n => `diagram.json kaydedildi. Wokwi'de olmadığı için çıkarılanlar: ${n}`, wokwiSaved: "diagram.json kaydedildi: wokwi.com'da bir proje açıp diagram.json içine yapıştırın.", mdCopied: 'Markdown panoya kopyalandı',
      log: 'Kayıt', logCopy: 'Kopyala', logClear: 'Temizle', logCopied: 'Kayıt kopyalandı',
      logEmpty: 'Henüz bir şey yok. İstekler, sonuçlar ve hatalar burada görünür.',
      logServer: (mock, model) => mock ? 'Bağlandı · deneme modu, API çağrısı yok' : `Bağlandı · canlı model ${model}`,
      logPlan: 'Plan', logReplan: 'Yeniden plan', logReady: (what, s) => `${what} ${s} sn'de hazır`,
      logFailed: (what, msg) => `${what} başarısız: ${msg}`, logStepSpec: 'Tanım', logStepBom: 'Parçalar', logStepWiring: 'Bağlantı',
      logPaused: 'Ürün tanımı için onayın bekleniyor', logApproved: 'onaylandı', logEdited: 'düzenlemelerinle onaylandı',
      logStepResearch: 'Araştırma', logStepBomReview: 'Parça incelemesi', logStepWiringReview: 'Bağlantı incelemesi',
      logPausedBom: 'Parçalar için onayın bekleniyor',
      logReviewOk: m => `onayladı${m ? `, ${m} not` : ''}`, logReviewBack: n => `${n} değişiklik istedi: geri gönderildi`,
      logReviewLeft: n => `son turdan sonra hâlâ ${n} değişiklik istiyor`, logHits: n => `${n} web sonucu`,
      logSkip: { fast_mode: 'atlandı (hızlı mod)', no_search_key: 'atlandı (TAVILY_API_KEY yok)', no_results: 'atlandı (sonuç yok)', search_failed: 'atlandı (arama başarısız)' },
      logRounds: n => `${n} düzeltme turu`, logTokens: (i, o) => `${i} giriş / ${o} çıkış token`,
      logFirst: codes => `ilk cevaptaki hatalar: ${codes}`, logCounts: (p, w) => `${p} parça, ${w} kablo`,
      logChecks: (e, w) => `kontroller: ${e} hata, ${w} uyarı`,
      logMissing: x => `katalogda yok: ${x}`, logQuestions: n => `Genel bakışta ${n} açık soru`,
      logNoWires: 'kablo yok: yalnızca kart planlandı', logWokwi: 'Wokwi aktarımı', logLeftOut: x => `çıkarılanlar: ${x}`,
      noticeMissing: x => `Bağlantı planının dışında (mekanik ve kendin temin edeceğin parçalar): ${x}.`,
      noticeNotFound: x => `Webde arandı ama bulunamadı: ${x}.`,
      noticeNoWires: 'Yalnızca kart planlandı. Genel bakıştaki açık soruları yanıtla ya da istediğin parçaları yaz.',
      logRunning: what => `${what} çalışıyor…`,
      nodes: { parts_finder: 'Parça bulucu', spec_designer: 'Tanım yazarı', spec_checks: 'Tanım kontrolleri', spec_approval: 'Senin onayın', research_search: 'Web araması', research_designer: 'Araştırmacı', research_checks: 'Araştırma kontrolleri', bom_reviewer: 'Parça gözden geçireni', bom_approval: 'Parça onayın', wiring_reviewer: 'Bağlantı gözden geçireni', bom_designer: 'Parça tasarımcısı', bom_checks: 'Parça kontrolleri', wiring_designer: 'Bağlantı tasarımcısı', wiring_checks: 'Bağlantı kontrolleri' },
      logNodeModel: (m, s, i, o) => `${m}, ${s} sn, şimdiye kadar ${i} giriş / ${o} çıkış token`,
      logCheckOk: 'geçti', logCheckRetry: c => `${c} bulundu: düzeltmeye geri gönderildi`, logCheckLeft: c => `son turdan sonra hâlâ ${c}`,
      logEscalate: c => `hâlâ ${c}: daha güçlü modelle son bir deneme`,
      logStrong: { complex: 'güçlü model: büyük bağlantı işi', failed: 'güçlü model: son deneme', parts: 'güçlü model: datasheet okuma' },
      logFinder: (found, failed) => [found.length ? `bulundu: ${found.join(', ')}` : '', failed.length ? `bulunamadı: ${failed.join('; ')}` : ''].filter(Boolean).join(' · '),
      logStrongError: e => `güçlü model kullanılamadı, normal model cevapladı (${e})`,
      replanned: 'Bağlantılar yeniden planlandı', failed: 'İstek başarısız', networkError: 'Sunucuya ulaşılamadı.',
      colors: { red: 'kırmızı', black: 'siyah', blue: 'mavi', yellow: 'sarı', green: 'yeşil', orange: 'turuncu', purple: 'mor', white: 'beyaz' },
      legend: { red: '+ besleme', black: 'GND', blue: 'I2C / SPI veri', yellow: 'saat', green: 'dijital', orange: 'PWM', purple: 'analog', white: 'UART' },
      signals: { power: 'güç', ground: 'toprak', digital: 'dijital', analog: 'analog', pwm: 'PWM', onewire: '1-Wire' },
      codes: {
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
      ex: [
        ['Sera', 'Seramdaki toprak nemini ölçen, toprak kuruyunca pompayı çalıştıran ve telefonuma WiFi ile bildirim gönderen sistem'],
        ['Hava istasyonu', 'Güneş paneliyle şarj olan, pille çalışan, sıcaklık, nem, basınç ve ışığı WiFi ile kaydeden hava istasyonu'],
        ['Park sensörü', 'Ultrasonik sensörle duvara olan mesafeyi ölçüp küçük bir OLED ekranda gösteren devre'],
        ['Sesli asistan', 'Mikrofon ve hoparlörü olan, WiFi ile bağlanan küçük bir sesli asistan'],
        ['Robot araba', 'Engellerden kaçan, DC motorlu, 18650 pille çalışan iki tekerlekli robot araba'],
        ['LED efektleri', 'Desen değiştirmek için butonu olan adreslenebilir LED şerit ışık efektleri'],
      ],
    },
  };

  // ------------------------------------------------------------------------------------------
  // State and helpers
  // ------------------------------------------------------------------------------------------
  const $ = s => document.querySelector(s);
  const $$ = s => [...document.querySelectorAll(s)];
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const D = window.WirewiseDiagram;

  const state = {
    lang: localStorage.getItem('ww-lang') || ((navigator.language || '').toLowerCase().startsWith('tr') ? 'tr' : 'en'),
    health: null, catalog: {}, pinouts: {}, resp: null, constraints: {}, diagram: null,
    removed: new Set(), swaps: {}, forgotten: new Set(), tab: 'diagram', view: localStorage.getItem('ww-view') || 'schematic',
    pending: null, // a plan paused for the user's review: { thread_id, spec }
  };
  const T = () => I18N[state.lang];
  const t = key => { const v = T()[key]; return v === undefined ? I18N.en[key] ?? key : v; };

  async function api(path, body) {
    let r;
    try {
      r = await fetch(path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    } catch (e) { throw new Error(t('networkError')); }
    if (!r.ok) throw await httpError(r);
    return r;
  }

  // Catalog edits (learned parts): POST with a body, or DELETE.
  async function apiSend(method, path, body) {
    let r;
    try {
      r = await fetch(path, { method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
    } catch (e) { throw new Error(t('networkError')); }
    if (!r.ok) throw await httpError(r);
    return r.json();
  }

  async function httpError(r) {
    let msg = `${t('failed')} (${r.status})`;
    try {
      const j = await r.json();
      if (typeof j.detail === 'string') msg += ': ' + j.detail;
      else if (Array.isArray(j.detail)) msg += ': ' + j.detail.map(d => `${(d.loc || []).slice(1).join('.')} ${d.msg}`).join('; ');
    } catch (e) { /* not JSON */ }
    const err = new Error(msg); err.status = r.status;
    return err;
  }

  // Server-Sent Events (/api/recommend/stream, /api/plan, /api/plan/{id}/resume): one event per graph node,
  // then the result, or an interrupt when the plan pauses for the user's review. Returns { result } or { interrupt }.
  async function streamPlan(url, body, onEvent) {
    let r;
    try {
      r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    } catch (e) { throw new Error(t('networkError')); }
    if (!r.ok) throw await httpError(r);
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = '', out = null;
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n\n')) >= 0) {
        const line = buf.slice(0, i).split('\n').find(l => l.startsWith('data: '));
        buf = buf.slice(i + 2);
        if (!line) continue;
        const ev = JSON.parse(line.slice(6));
        if (ev.type === 'result') out = { result: ev.data };
        else if (ev.type === 'interrupt') out = { interrupt: ev };
        else if (ev.type === 'error') throw new Error(ev.message);
        else onEvent(ev);
      }
    }
    if (!out) throw new Error(t('networkError'));
    return out;
  }

  // One live log line per graph node.
  function nodeLine(ev) {
    const quiet = ['fast_mode', 'no_search_key', 'offline', 'allocator', 'no_board'];
    const level = ev.codes && ev.codes.length ? (ev.retry ? 'warning' : 'error')
      : ev.node.endsWith('_reviewer') && (ev.retry || (ev.verdict === 'revise' && ev.major)) ? 'warning'
      : ev.skipped && !quiet.some(q => ev.skipped.startsWith(q)) ? 'warning' : '';
    return [level, L => {
      const name = (L.nodes && L.nodes[ev.node]) || ev.node;
      if (ev.node.endsWith('_approval')) return `${name}: ${ev.edited ? L.logEdited : L.logApproved}`;
      if (ev.node.endsWith('_reviewer')) {
        if (ev.skipped) return `${name}: ${(L.reviewSkip[ev.skipped] || ev.skipped)}`;
        const timing = ev.model ? ` (${L.logNodeModel(ev.model, ((ev.latency_ms || 0) / 1000).toFixed(1), ev.input_tokens || 0, ev.output_tokens || 0)})` : '';
        const verdict = ev.retry ? L.logReviewBack(ev.major) : ev.verdict === 'revise' && ev.major ? L.logReviewLeft(ev.major) : L.logReviewOk(ev.minor || 0);
        return `${name}: ${verdict}${timing}`;
      }
      if (ev.node === 'parts_finder') {
        const model = ev.model ? ` (${L.logNodeModel(ev.model, ((ev.latency_ms || 0) / 1000).toFixed(1), ev.input_tokens || 0, ev.output_tokens || 0)})` : '';
        return `${name}: ${L.logFinder(ev.found || [], ev.failed || [])}${model}`;
      }
      if (ev.node === 'research_search') {
        const why = (ev.skipped || '').split(':')[0];
        return `${name}: ${why ? (L.logSkip[why] || ev.skipped) : L.logHits(ev.hits || 0)}`;
      }
      if (ev.node.endsWith('_designer')) {
        if (ev.model === 'mock' || ev.model === 'pin_allocator') return `${name}: ${ev.model}`;
        return `${name}: ${L.logNodeModel(ev.model, ((ev.latency_ms || 0) / 1000).toFixed(1), ev.input_tokens || 0, ev.output_tokens || 0)}` +
          (ev.strong ? ` · ${L.logStrong[ev.strong] || ev.strong}` : '') +
          (ev.strong_error && !ev.strong ? ` · ${L.logStrongError(ev.strong_error)}` : '');
      }
      const codes = (ev.codes || []).join(', ');
      return `${name}: ${!codes ? L.logCheckOk : ev.escalate ? L.logEscalate(codes) : ev.retry ? L.logCheckRetry(codes) : L.logCheckLeft(codes)}`;
    }];
  }

  function toast(text) {
    const el = document.createElement('div');
    el.className = 'toast'; el.textContent = text; el.setAttribute('role', 'status');
    document.body.appendChild(el);
    setTimeout(() => el.remove(), Math.min(8000, 1800 + text.length * 40));
  }

  function download(name, blob) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) {
      const ta = document.createElement('textarea'); ta.value = text; document.body.appendChild(ta); ta.select();
      const ok = document.execCommand('copy'); ta.remove(); return ok;
    }
  }

  const boardOf = resp => resp.bom.components.find(c => (state.catalog[c.id] || {}).category === 'board');
  const partName = (resp, iid) => { const bc = resp.bom.components.find(c => c.instance_id === iid); return bc ? (bc.name || (state.catalog[bc.id] || {}).name || bc.id) : iid; };
  const colorName = c => T().colors[c] || c;

  function signalLabel(sig) {
    if (!sig) return '';
    if (T().signals[sig]) return T().signals[sig];
    return sig.replace(/^(i2c|spi|uart|i2s)_/, (m, p) => p.toUpperCase() + ' ').replace(/_/g, ' ').replace(/\b(sda|scl|mosi|miso|sck|cs|tx|rx|ws|bclk)\b/g, s => s.toUpperCase());
  }

  // ------------------------------------------------------------------------------------------
  // Connections: one flat list shared by the diagram, the table and the checklist
  // ------------------------------------------------------------------------------------------
  function edgesOf(resp) {
    const typeOf = (ref) => {
      const bc = resp.bom.components.find(c => c.instance_id === ref.instance_id);
      const comp = bc && state.catalog[bc.id];
      const pin = comp && comp.pins.find(p => p.name === ref.pin);
      if (pin) return pin.type;
      const po = bc && state.pinouts[bc.id];
      const bp = po && po.pins.find(p => p.name === ref.pin);
      return bp && bp.caps.includes('ground') ? 'ground' : null;
    };
    const list = [];
    const push = (c, id, power) => {
      let signal = power ? 'power' : (c.signal || '');
      const ground = typeOf(c.from) === 'ground' || typeOf(c.to) === 'ground';
      if ((signal === 'power' || !signal) && ground) signal = 'ground';
      const color = c.wire_color && D.WIRE_HEX[c.wire_color] ? c.wire_color : (D.SIGNAL_COLOR[signal] || 'green');
      list.push({ id, from: c.from, to: c.to, signal, color, via: (c.via || []).map(v => v.instance_id), note: c.note || '' });
    };
    (resp.wiring.connections || []).forEach((c, k) => push(c, 'c' + k, false));
    (resp.wiring.power_connections || []).forEach((c, k) => push(c, 'p' + k, true));

    // Sort by component (BOM order, board last), then power → ground → signals.
    const board = boardOf(resp), biid = board ? board.instance_id : 'board';
    const order = Object.fromEntries(resp.bom.components.map((c, k) => [c.instance_id, k]));
    const owner = e => (e.from.instance_id !== biid ? e.from.instance_id : e.to.instance_id);
    const rank = e => (e.signal === 'power' ? 0 : e.signal === 'ground' ? 1 : 2);
    list.forEach(e => { e.owner = owner(e); });
    return list.map((e, k) => [e, k]).sort(([a, i], [b, j]) =>
      (order[a.owner] ?? 999) - (order[b.owner] ?? 999) || rank(a) - rank(b) || i - j).map(([e]) => e);
  }

  const refText = r => `${r.instance_id}.${r.pin}`;
  function describeWire(e) {
    if (!e) return '';
    const via = e.via && e.via.length ? ` via ${e.via.join(', ')}` : '';
    return `${e.a.i}.${e.a.p} → ${e.b.i}.${e.b.p} (${signalLabel(e.signal)}, ${colorName(e.color)})${via}${e.note ? '\n' + e.note : ''}`;
  }

  function connTable(resp) {
    const L = T();
    const rows = edgesOf(resp).map((e, k) => `<tr data-id="${e.id}" data-owner="${esc(e.owner)}">` +
      `<td data-l="${L.num}">${k + 1}</td>` +
      `<td data-l="${esc(L.from)}"><code>${esc(refText(e.from))}</code></td>` +
      `<td data-l="${esc(L.to)}"><code>${esc(refText(e.to))}</code></td>` +
      `<td data-l="${esc(L.signal)}">${esc(signalLabel(e.signal))}</td>` +
      `<td data-l="${esc(L.wire)}"><span class="sw" style="background:${D.WIRE_HEX[e.color]}"></span>${esc(colorName(e.color))}</td>` +
      `<td data-l="${esc(L.via)}">${e.via.map(v => `<code>${esc(v)}</code>`).join(', ')}</td>` +
      `<td data-l="${esc(L.note)}" class="muted">${esc(e.note)}</td></tr>`).join('');
    return `<div class="scroll"><table class="stack"><thead><tr><th>${L.num}</th><th>${esc(L.from)}</th><th>${esc(L.to)}</th><th>${esc(L.signal)}</th>` +
      `<th>${esc(L.wire)}</th><th>${esc(L.via)}</th><th>${esc(L.note)}</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  // ------------------------------------------------------------------------------------------
  // Validation helpers
  // ------------------------------------------------------------------------------------------
  function counts(resp) {
    const v = resp.validation || {}, n = { error: 0, warning: 0, info: 0 };
    Object.values(v).forEach(r => { n.error += (r.errors || []).length; n.warning += (r.warnings || []).length; n.info += (r.info || []).length; });
    return n;
  }

  function issueList(result) {
    const all = [...(result.errors || []), ...(result.warnings || []), ...(result.info || [])];
    if (!all.length) return `<p class="muted">${esc(t('nothing'))}</p>`;
    return all.map(i => `<div class="issue ${i.level}"><span class="dot"></span><div><b>${esc(T().codes[i.code] || i.code)}</b> ` +
      `<code class="muted">${esc(i.code)}</code></div><div class="msg">${esc(i.message)}</div></div>`).join('');
  }

  // ------------------------------------------------------------------------------------------
  // Firmware pin map
  // ------------------------------------------------------------------------------------------
  function pinMapCode(resp) {
    const map = resp.wiring.firmware_pin_map || {};
    const board = boardOf(resp), id = board ? board.id : '';
    const name = board ? partName(resp, board.instance_id) : '';
    const entries = Object.entries(map).map(([k, v]) => [k.toUpperCase().replace(/[^A-Z0-9_]/g, '_'), String(v).replace(/^board\./, '')]);
    if (!entries.length) return [];
    const num = v => { const m = /^(?:GPIO|GP|D)(\d+)$/.exec(v); return m ? m[1] : null; };
    const stm = v => /^P[A-H]\d{1,2}$/.test(v);
    const out = [];
    const w = Math.max(...entries.map(([k]) => k.length));
    if (id === 'raspberry_pi_5') {
      out.push(['Python (Raspberry Pi)', `# ${name} — ${t('piNote')}\n` + entries.map(([k, v]) =>
        num(v) ? `${k.padEnd(w)} = ${num(v)}` : `# ${k}: ${v}`).join('\n')]);
      return out;
    }
    out.push(['Arduino', `// ${name}\n` + entries.map(([k, v]) => {
      const val = num(v) || (/^A\d+$/.test(v) || stm(v) ? v : null);
      return val ? `#define ${k.padEnd(w)} ${val}` : `// ${k}: ${v}`;
    }).join('\n')]);
    if (!['arduino_nano', 'arduino_uno_r4_wifi'].includes(id)) {
      out.push(['MicroPython', `# ${name}\nfrom machine import Pin\n` + entries.map(([k, v]) => {
        if (num(v)) return `${k.padEnd(w)} = ${num(v)}`;
        if (stm(v)) return `${k.padEnd(w)} = '${v}'`;
        return `# ${k}: ${v}`;
      }).join('\n')]);
    }
    return out;
  }

  // ------------------------------------------------------------------------------------------
  // Rail usage (mirrors RAIL_OVERCURRENT in wiring_validator.py)
  // ------------------------------------------------------------------------------------------
  function railUsage(resp, pinout) {
    const board = boardOf(resp);
    if (!board || !pinout) return [];
    const parts = {};
    resp.bom.components.forEach(bc => { if (bc.instance_id !== board.instance_id && state.catalog[bc.id]) parts[bc.instance_id] = { c: state.catalog[bc.id], q: bc.quantity || 1 }; });
    const parent = {};
    const find = k => { while (parent[k] !== undefined && parent[k] !== k) k = parent[k]; return k; };
    const union = (a, b) => { parent[a] = parent[a] ?? a; parent[b] = parent[b] ?? b; const ra = find(a), rb = find(b); if (ra !== rb) parent[ra] = rb; };
    const copper = {};
    const edges = [...(resp.wiring.connections || []), ...(resp.wiring.power_connections || [])];
    const connected = new Set();
    edges.forEach(e => { const a = refText(e.from), b = refText(e.to); connected.add(a); connected.add(b); union(a, b); });
    Object.keys(parent).forEach(k => { copper[k] = find(k); });
    const copperNet = k => copper[k] ?? k;
    Object.entries(parts).forEach(([iid, { c }]) => {
      const loads = c.pins.filter(p => p.type === 'load_plus' || p.type === 'load_minus');
      const supplies = c.pins.filter(p => p.type === 'power_in' && p.voltage);
      if (loads.length && supplies.length) {
        const vm = supplies.reduce((a, b) => (Math.max(...b.voltage) > Math.max(...a.voltage) ? b : a));
        loads.forEach(p => union(`${iid}.${p.name}`, `${iid}.${vm.name}`));
      } else if (loads.length && loads.every(p => p.type === 'load_plus')) {
        loads.slice(1).forEach(p => union(`${iid}.${loads[0].name}`, `${iid}.${p.name}`));
      }
    });
    return (pinout.power_rails || []).filter(r => r.max_current_ma && r.voltage).map(rail => {
      const node = `${board.instance_id}.${rail.pin}`;
      if (!connected.has(node)) return null;
      const net = copperNet(node);
      const external = Object.entries(parts).some(([iid, { c }]) => c.pins.some(p => p.type === 'power_out' && copperNet(`${iid}.${p.name}`) === net && connected.has(`${iid}.${p.name}`)));
      let peak = 0, typ = 0;
      const root = find(node);
      Object.entries(parts).forEach(([iid, { c, q }]) => {
        const feeds = c.pins.filter(p => p.type === 'power_in').length ? c.pins.filter(p => p.type === 'power_in') : c.pins.filter(p => p.type === 'load_plus');
        if (feeds.some(p => connected.has(`${iid}.${p.name}`) && find(`${iid}.${p.name}`) === root)) {
          peak += (c.peak_current_ma || 0) * q; typ += (c.typ_current_ma || 0) * q;
        }
      });
      return { rail, peak, typ, external };
    }).filter(Boolean);
  }

  // ------------------------------------------------------------------------------------------
  // Rendering
  // ------------------------------------------------------------------------------------------
  // Activity log: entries keep their data and are rendered in the current language.
  const logEntries = [];
  function logAdd(level, title, lines = []) {
    logEntries.unshift({ at: new Date(), level, title, lines });
    if (logEntries.length > 100) logEntries.pop();
    renderLog();
  }
  function dropEntry(e) {
    const i = logEntries.indexOf(e);
    if (e && i >= 0) logEntries.splice(i, 1);
  }
  function logText(e, L) {
    const v = typeof e.title === 'function' ? e.title(L) : e.title;
    return { title: v, lines: e.lines.map(([lvl, f]) => [lvl, typeof f === 'function' ? f(L) : f]) };
  }
  const hhmmss = d => d.toLocaleTimeString(state.lang === 'tr' ? 'tr-TR' : 'en-GB', { hour12: false });
  function renderLog() {
    const L = T();
    $('#log-list').innerHTML = logEntries.length ? logEntries.map(e => {
      const x = logText(e, L);
      const lines = x.lines.length ? `<ul class="lines">${x.lines.map(([lvl, v]) => `<li class="${lvl}">${esc(v)}</li>`).join('')}</ul>` : '';
      return `<li class="${e.level}"><span class="when">${hhmmss(e.at)}</span><span class="what">${esc(x.title)}</span>${lines}</li>`;
    }).join('') : `<li class="log-empty">${esc(L.logEmpty)}</li>`;
    const cnt = $('#log-count'), last = logEntries[0];
    cnt.textContent = logEntries.length ? `(${logEntries.length})` : '';
    cnt.className = 'log-count ' + (last && ['warning', 'error'].includes(last.level) ? last.level : '');
  }
  function logCopy() {
    const L = T();
    return logEntries.slice().reverse().map(e => {
      const x = logText(e, L);
      return [`${hhmmss(e.at)} [${e.level}] ${x.title}`, ...x.lines.map(([, v]) => '    ' + v)].join('\n');
    }).join('\n');
  }
  function logResult(what, resp, ms, trace = []) {
    const steps = resp.meta && resp.meta.steps || {};
    const v = resp.validation || {};
    const errs = Object.values(v).flatMap(r => r.errors || []);
    const warns = Object.values(v).flatMap(r => r.warnings || []);
    const lines = [...trace];
    if (!trace.length) [['spec', 'logStepSpec'], ['research', 'logStepResearch'], ['bom', 'logStepBom'], ['bom_review', 'logStepBomReview'],
      ['wiring', 'logStepWiring'], ['wiring_review', 'logStepWiringReview']].forEach(([k, label]) => {
      const m = steps[k];
      if (!m) return;
      lines.push(['', L => `${L[label]}: ${m.model} · ${L.logRounds(m.repair_rounds)} · ${L.logTokens(m.input_tokens, m.output_tokens)} · ${(m.latency_ms / 1000).toFixed(1)} s`]);
      if ((m.initial_error_codes || []).length) lines.push(['warning', L => `  ${L.logFirst(m.initial_error_codes.join(', '))}`]);
    });
    lines.push(['', L => L.logCounts(resp.bom.components.length, resp.wiring.connections.length + resp.wiring.power_connections.length)]);
    const codes = [...new Set([...errs, ...warns].map(i => i.code))].join(', ');
    lines.push([errs.length ? 'error' : warns.length ? 'warning' : '', L => L.logChecks(errs.length, warns.length) + (codes ? ` (${codes})` : '')]);
    if (resp.bom.missing_from_catalog.length) lines.push(['warning', L => L.logMissing(resp.bom.missing_from_catalog.join(', '))]);
    const noWires = !resp.wiring.connections.length && !resp.wiring.power_connections.length;
    if (noWires) lines.push(['warning', L => L.logNoWires]);
    if (resp.bom.clarifying_questions.length) lines.push(['', L => L.logQuestions(resp.bom.clarifying_questions.length)]);
    const level = errs.length ? 'error' : (warns.length || noWires || resp.bom.missing_from_catalog.length) ? 'warning' : 'ok';
    const cost = resp.meta && resp.meta.est_cost_usd ? ` · ~$${resp.meta.est_cost_usd.toFixed(4)}` : '';
    const fast = resp.meta && resp.meta.depth === 'fast';
    logAdd(level, L => L.logReady(L[what], (ms / 1000).toFixed(1)) + ` · ${fast ? L.depthFast : L.depthDetailed}` + cost, lines);
  }

  function renderNotice(resp) {
    const L = T(), bom = resp.bom, parts = [];
    // Parts the finder looked up and could not find, apart from what was never meant for it (mechanics).
    const looked = (resp.sourcing || []).filter(x => x.status === 'failed' || x.status === 'skipped');
    const fromLookup = m => looked.some(x => m === x.request || m.startsWith(x.request + ' ('));
    const notFound = bom.missing_from_catalog.filter(fromLookup), outside = bom.missing_from_catalog.filter(m => !fromLookup(m));
    if (notFound.length) parts.push(L.noticeNotFound(notFound.join(', ')));
    if (outside.length) parts.push(L.noticeMissing(outside.join(', ')));
    const approving = state.pending && state.pending.stage === 'bom';
    if (approving) parts.push(L.noticeApproveBom);
    else if (!resp.wiring.connections.length && !resp.wiring.power_connections.length) parts.push(L.noticeNoWires);
    $('#notice').innerHTML = `<p>${esc(parts.join(' '))}</p>` + (approving
      ? `<div class="notice-acts"><button class="btn primary" type="button" data-approve="go">${esc(L.approveParts)}</button>` +
        `<button class="btn" type="button" data-approve="open">${esc(L.openParts)}</button></div>` : '');
    $('#notice').classList.toggle('ask', !!approving);
    $('#notice').hidden = !parts.length;
  }

  function applyStatic() {
    document.documentElement.lang = state.lang;
    $$('[data-i18n]').forEach(el => { const v = t(el.dataset.i18n); if (typeof v === 'string') el.textContent = v; });
    $('#desc').placeholder = t('placeholder');
    renderDepthHint();
    renderAgents();
    $('#lang-en').setAttribute('aria-pressed', state.lang === 'en');
    $('#lang-tr').setAttribute('aria-pressed', state.lang === 'tr');
    $('#examples').innerHTML = T().ex.map(([label], k) => `<button type="button" class="chip" data-ex="${k}">${esc(label)}</button>`).join('');
    if (state.health) $('#mode').textContent = state.health.mock ? t('modeMock') : T().modeLive(state.health.model);
    $('.hint') && ($('.hint').textContent = t('hint'));
    renderLog();
  }

  function renderBadges(resp) {
    const n = counts(resp), L = T();
    const b = [];
    if (n.error) b.push(`<span class="badge error">${L.errors(n.error)}</span>`);
    else b.push(`<span class="badge ok">${esc(L.allClear)}</span>`);
    if (n.warning) b.push(`<span class="badge warning">${L.warnings(n.warning)}</span>`);
    if (n.info) b.push(`<span class="badge info">${L.infos(n.info)}</span>`);
    if (Object.values(resp.reviews || {}).some(wantsChanges)) b.push(`<span class="badge warning">${esc(L.badgeReview)}</span>`);
    $('#badges').innerHTML = b.join('');
  }

  function renderOverview(resp) {
    const bom = resp.bom, L = T(), v = resp.validation || {};
    const list = items => `<ul class="plain">${items.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`;
    let h = `<h3>${esc(L.summary)}</h3><p>${esc(bom.project_summary)}</p>`;
    if (bom.clarifying_questions.length) h += `<h3>${esc(L.questions)}</h3>${list(bom.clarifying_questions)}`;
    if (bom.assumptions.length) h += `<h3>${esc(L.assumptions)}</h3>${list(bom.assumptions)}`;
    const sp = resp.spec;
    if (sp) {
      const answers = (sp.answers || []).filter(a => a.answer.trim());
      const rows = [
        [L.specType, esc(sp.product_type)], [L.specUse, esc(sp.use)], [L.specEnv, esc(sp.environment)],
        [L.specInputs, esc(sp.inputs.join(', '))], [L.specOutputs, esc(sp.outputs.join(', '))],
        [L.specLink, esc(sp.link.length ? sp.link.map(k => L.links[k] || k).join(', ') : L.standalone)],
        [L.specPower, esc(L.powers[sp.power] || sp.power)],
        [L.specAnswers, answers.map(a => `${esc(a.question)} <b>${esc(a.answer)}</b>`).join('<br>')],
      ].filter(([, v]) => v);
      h += `<h3>${esc(L.spec)}</h3><dl class="spec">${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${v}</dd>`).join('')}</dl>`;
    }
    h += researchHtml(resp.research);
    h += sourcingHtml(resp.sourcing || []);
    h += reviewsHtml(resp.reviews || {});
    h += `<h3>${esc(L.validation)}</h3><div class="cols">` +
      `<div><div class="lbl">${esc(L.bomCheck)}</div>${issueList(v.bom || {})}</div>` +
      `<div><div class="lbl">${esc(L.wiringCheck)}</div>${issueList(v.wiring || {})}</div></div>`;
    $('#tab-overview').innerHTML = h;
  }

  // Part finder results: each requested part, what happened, and the pages it was read from.
  function sourcingHtml(looks) {
    if (!looks.length) return '';
    const L = T();
    return `<h3>${esc(L.sourcing)}</h3><ul class="plain sourcing">` + looks.map(x => {
      const head = x.name ? `<b>${esc(x.name)}</b> <code class="muted">${esc(x.id)}</code>` : `<b>${esc(x.request)}</b>`;
      const links = (x.urls || []).map((u, k) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(L.sourceLink)} ${k + 1}</a>`).join(' · ');
      return `<li class="look-${esc(x.status)}">${head}<br><span class="muted">${esc(L.lookupStatus[x.status] || x.status)}` +
        (x.reason ? `: ${esc(x.reason)}` : '') + `</span>${links ? `<br>${links}` : ''}</li>`;
    }).join('') + '</ul>';
  }

  const wantsChanges = r => r.verdict === 'revise' && (r.issues || []).some(i => i.severity === 'major');

  // Reviewer verdicts: summary, issues, must-have coverage. Offline/allocator skips are left out.
  function reviewsHtml(reviews) {
    const L = T();
    const shown = [['bom', L.reviewBom], ['wiring', L.reviewWiring]].filter(([k]) => reviews[k] && !['offline', 'allocator', 'no_board'].includes(reviews[k].skipped));
    if (!shown.length) return '';
    return `<h3>${esc(L.reviews)}</h3><div class="cols">` + shown.map(([k, label]) => {
      const r = reviews[k];
      if (r.skipped) return `<div><div class="lbl">${esc(label)}</div><p class="muted">${esc(L.reviewSkip[r.skipped] || r.skipped)}</p></div>`;
      const verdict = wantsChanges(r) ? `<span class="badge warning">${esc(L.verdictRevise)}</span>` : `<span class="badge ok">${esc(L.verdictApprove)}</span>`;
      const rounds = r.rounds ? ` <span class="muted">· ${esc(L.reviewRounds(r.rounds))}</span>` : '';
      const issues = (r.issues || []).map(i => `<div class="issue ${i.severity === 'major' ? 'warning' : 'info'}"><span class="dot"></span>` +
        `<div><b>${esc(L.sev[i.severity] || i.severity)}</b>${i.instance_ids.length ? ` <code class="muted">${esc(i.instance_ids.join(', '))}</code>` : ''}</div>` +
        `<div class="msg">${esc(i.message)}</div></div>`).join('');
      const cov = (r.coverage || []).length ? `<div class="lbl cov-h">${esc(L.coverage)}</div><ul class="plain cov">` + r.coverage.map(c =>
        `<li class="${c.status}"><span class="st">${esc(L.status[c.status] || c.status)}</span> ${esc(c.feature)}` +
        (c.instance_ids.length ? ` <code class="muted">${esc(c.instance_ids.join(', '))}</code>` : '') + `</li>`).join('') + `</ul>` : '';
      return `<div><div class="lbl">${esc(label)} ${verdict}${rounds}</div>${r.summary ? `<p>${esc(r.summary)}</p>` : ''}${issues}${cov}</div>`;
    }).join('') + `</div>`;
  }

  // Researched features with numbered source links (only http(s) URLs that were search results).
  function researchHtml(r) {
    if (!r) return '';
    const L = T();
    const skip = (r.skipped || '').split(':')[0];
    if (skip && skip !== 'no_search_key') return `<h3>${esc(L.features)}</h3><p class="muted">${esc(L.researchSkipped[skip] || r.skipped)}</p>`;
    if (!r.must_have.length && !r.nice_to_have.length) return skip ? `<p class="muted">${esc(L.researchSkipped[skip])}</p>` : '';
    const num = Object.fromEntries((r.sources || []).filter(s => /^https?:\/\//.test(s.url)).map((s, k) => [s.url, k + 1]));
    const cite = f => (f.sources || []).filter(u => num[u]).map(u => `<a class="cite" href="${esc(u)}" target="_blank" rel="noopener noreferrer">[${num[u]}]</a>`).join('');
    const list = items => `<ul class="plain feats">${items.map(f => `<li><b>${esc(f.feature)}</b>${cite(f)}` +
      (f.why ? `<br><span class="muted">${esc(f.why)}</span>` : '') + `</li>`).join('')}</ul>`;
    let h = `<h3>${esc(L.features)}</h3><div class="cols">`;
    if (r.must_have.length) h += `<div><div class="lbl">${esc(L.mustHave)}</div>${list(r.must_have)}</div>`;
    if (r.nice_to_have.length) h += `<div><div class="lbl">${esc(L.niceToHave)}</div>${list(r.nice_to_have)}</div>`;
    h += `</div>`;
    const srcs = (r.sources || []).filter(s => num[s.url]);
    if (srcs.length) h += `<details class="srcs"><summary>${esc(L.sources)} (${srcs.length})</summary><ol>` +
      srcs.map(s => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.title || s.url)}</a></li>`).join('') + `</ol></details>`;
    if (skip) h += `<p class="muted">${esc(L.researchSkipped[skip])}</p>`;
    return h;
  }

  // A learned part's tag, its pins to check, and the buttons that check or delete it. The live catalog
  // entry wins over the plan's copy, so a click shows at once.
  function learnedHtml(c) {
    const L = T(), id = c.id;
    if (state.forgotten.has(id)) return `<br><span class="learned gone">${esc(L.forgottenTag)}</span>`;
    const comp = state.catalog[id] || {}, src = comp.source || {};
    const verified = comp.source ? !!src.verified : !!c.verified;
    const urls = (src.urls || [c.source_url]).filter(u => /^https?:\/\//.test(u || ''));
    const links = urls.map((u, k) => ` · <a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(L.sourceLink)}${urls.length > 1 ? ' ' + (k + 1) : ''}</a>`).join('');
    const pins = (comp.pins || []).map(p => `<li><b>${esc(p.name)}</b> <span class="muted">${esc(p.type)}` +
      ((p.voltage || []).length ? ` · ${esc(p.voltage.join('–'))} V` : '') + `</span></li>`).join('');
    return `<br><span class="learned${verified ? ' ok' : ''}">${esc(verified ? L.verifiedTag : L.learnedTag)}${links}</span>` +
      (pins ? `<details class="srcs"><summary>${esc(L.learnedPins(comp.pins.length))}</summary><ul class="plain">${pins}</ul></details>` : '') +
      `<div class="row-actions learned-acts"><button class="btn" type="button" data-verify="${esc(id)}" data-to="${verified ? '0' : '1'}">${esc(verified ? L.unmarkChecked : L.markChecked)}</button>` +
      `<button class="btn" type="button" data-forget="${esc(id)}">${esc(L.forget)}</button></div>`;
  }

  async function verifyLearned(id, verified) {
    const L = T();
    try {
      state.catalog[id] = await apiSend('POST', `/api/learned/${encodeURIComponent(id)}/verify`, { verified });
      toast(verified ? L.checkedDone : L.uncheckedDone);
      logAdd('ok', L => `${verified ? L.checkedDone : L.uncheckedDone}: ${id}`);
    } catch (e) { toast(e.message); }
    renderParts(state.resp);
  }

  async function forgetLearned(id) {
    const L = T(), name = (state.catalog[id] || {}).name || id;
    if (!window.confirm(L.forgetAsk(name))) return;
    try {
      await apiSend('DELETE', `/api/learned/${encodeURIComponent(id)}`);
      delete state.catalog[id];
      state.forgotten.add(id);
      state.resp.bom.components.filter(c => c.id === id).forEach(c => { state.removed.add(c.instance_id); delete state.swaps[c.instance_id]; });
      toast(L.forgetDone);
      logAdd('ok', L => `${L.forgetDone}: ${id}`);
    } catch (e) { toast(e.message); }
    renderParts(state.resp);
  }

  function renderParts(resp) {
    const bom = resp.bom, L = T();
    const board = boardOf(resp);
    const edited = state.removed.size || Object.keys(state.swaps).length;
    const rows = bom.components.map(c => {
      const alts = bom.alternatives.filter(a => a.replace_id === c.id && state.catalog[a.with_id]);
      const removed = state.removed.has(c.instance_id), sw = state.swaps[c.instance_id];
      const name = c.name || (state.catalog[c.id] || {}).name || c.id;
      const nameCell = sw ? `<b>${esc(state.catalog[sw].name)}</b><br><span class="muted">${esc(L.swapped)}: ${esc(name)}</span>`
        : `<b>${esc(name)}</b><br><code class="muted">${esc(c.instance_id)} · ${esc(c.id)}</code>` +
          (c.learned ? learnedHtml(c) : '');
      const acts = [];
      if (state.forgotten.has(c.id)) { /* gone from the catalog: nothing to restore */ }
      else if (removed || sw) acts.push(`<button class="btn" type="button" data-restore="${esc(c.instance_id)}">${esc(L.restore)}</button>`);
      else {
        if (!board || c.instance_id !== board.instance_id) acts.push(`<button class="btn" type="button" data-remove="${esc(c.instance_id)}">${esc(L.remove)}</button>`);
        alts.forEach(a => acts.push(`<button class="btn" type="button" data-swap="${esc(c.instance_id)}" data-to="${esc(a.with_id)}" title="${esc(a.tradeoff)}">${esc(L.swapTo(state.catalog[a.with_id].name.replace(/\s*\(.*\)/, '')))}</button>`));
      }
      return `<tr class="${removed ? 'removed' : ''}"><td data-l="${esc(L.part)}">${nameCell}</td><td data-l="${esc(L.qty)}">${c.quantity}</td>` +
        `<td data-l="${esc(L.role)}">${esc(c.role)}</td><td data-l="${esc(L.iface)}">${esc(c.interface)}</td>` +
        `<td data-l="${esc(L.why)}" class="muted">${esc(c.why)}</td><td><div class="row-actions">${acts.join('')}</div></td></tr>`;
    }).join('');
    const approving = state.pending && state.pending.stage === 'bom';
    let h = `<p class="edit-note">${esc(approving ? L.approveNote : L.editNote)}</p>` +
      `<div class="scroll"><table class="stack"><thead><tr><th>${esc(L.part)}</th><th>${esc(L.qty)}</th><th>${esc(L.role)}</th>` +
      `<th>${esc(L.iface)}</th><th>${esc(L.why)}</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>` +
      `<div class="fig-actions"><button class="btn primary" style="width:auto" type="button" id="replan" ${edited || approving ? '' : 'disabled'}>${esc(approving ? L.approveParts : L.replan)}</button>` +
      (edited ? `<button class="btn" type="button" id="reset-edits">${esc(L.resetEdits)}</button>` : '') + `</div>`;
    if (bom.alternatives.length) {
      h += `<h3>${esc(L.alternatives)}</h3><ul class="plain">` + bom.alternatives.map(a =>
        `<li><b>${esc((state.catalog[a.with_id] || {}).name || a.with_id)}</b> ${esc(L.instead)} ${esc((state.catalog[a.replace_id] || {}).name || a.replace_id)}` +
        (a.tradeoff ? ` — <span class="muted">${esc(a.tradeoff)}</span>` : '') + `</li>`).join('') + `</ul>`;
    }
    if (bom.missing_from_catalog.length) h += `<h3>${esc(L.missing)}</h3><ul class="plain">${bom.missing_from_catalog.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`;
    $('#tab-parts').innerHTML = h;
  }

  function renderConnections(resp) {
    const L = T(), edges = edgesOf(resp), n = counts(resp);
    const item = e => `<li><input type="checkbox"><span>${esc(L.connect(refText(e.from), refText(e.to), colorName(e.color)))}` +
      (e.via.length ? ` <span class="muted">· ${esc(L.via)}: ${esc(e.via.join(', '))}</span>` : '') + `</span></li>`;
    const steps = [];
    if (n.error) steps.push(`<li class="step" style="color:var(--err)">${esc(L.ckFixFirst)}</li>`);
    steps.push(`<li><input type="checkbox"><span>${esc(L.ckPowerOff)}</span></li>`);
    const gnd = edges.filter(e => e.signal === 'ground'), pwr = edges.filter(e => e.signal === 'power'), sig = edges.filter(e => e.signal !== 'ground' && e.signal !== 'power');
    if (gnd.length) steps.push(`<li class="step">${esc(L.ckGround)}</li>`, ...gnd.map(item));
    if (pwr.length) steps.push(`<li class="step">${esc(L.ckPower)}</li>`, ...pwr.map(item));
    const owners = [...new Set(sig.map(e => e.owner))];
    owners.forEach(o => steps.push(`<li class="step">${esc(L.ckSignals(`${o} (${partName(resp, o)})`))}</li>`, ...sig.filter(e => e.owner === o).map(item)));
    steps.push(`<li><input type="checkbox"><span>${esc(L.ckFinal)}</span></li>`);

    const codes = pinMapCode(resp);
    const code = codes.length ? codes.map(([title, src], k) => `<div style="margin-bottom:14px"><div class="code-head"><span class="lbl" style="margin:0">${esc(title)}</span>` +
      `<button class="btn" type="button" data-copy="${k}">${esc(L.copy)}</button></div><pre><code>${esc(src)}</code></pre></div>`).join('')
      : `<p class="muted">${esc(L.noPinMap)}</p>`;
    $('#tab-connections').innerHTML = `<h3>${esc(L.connTable)}</h3>${connTable(resp)}` +
      `<div class="cols" style="margin-top:8px"><div><h3>${esc(L.checklist)}</h3><ul class="check">${steps.join('')}</ul></div>` +
      `<div><h3>${esc(L.pinMap)}</h3>${code}</div></div>`;
    $('#tab-connections').querySelectorAll('[data-copy]').forEach(b => b.addEventListener('click', async () => {
      if (await copyText(codes[+b.dataset.copy][1])) toast(L.copied);
    }));
  }

  function renderPower(resp, pinout) {
    const L = T(), w = resp.wiring;
    const list = items => `<ul class="plain">${items.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`;
    let h = `<h3>${esc(L.powerPlan)}</h3><p>${esc(resp.bom.power_plan || '—')}</p>`;
    const rails = railUsage(resp, pinout);
    h += `<h3>${esc(L.rails)}</h3>`;
    h += rails.length ? rails.map(({ rail, peak, typ, external }) => {
      const pct = Math.min(100, (peak / rail.max_current_ma) * 100), over = !external && peak > rail.max_current_ma;
      const right = external ? `<span class="muted">${esc(L.external)}</span>` :
        `<span class="mono">${Math.round(typ)} / ${Math.round(peak)} / ${rail.max_current_ma} mA</span>${over ? ` <b style="color:var(--err)">${esc(L.railOver)}</b>` : ''}`;
      return `<div class="rail"><div class="rail-top"><b class="mono">${esc(rail.pin)} (${rail.voltage} V)</b><span>${right}</span></div>` +
        `<div class="bar${over ? ' over' : ''}"><i style="width:${external ? 0 : pct}%"></i></div></div>`;
    }).join('') + `<p class="muted" style="font-size:13px">typ / peak / max</p>` : `<p class="muted">${esc(L.noRails)}</p>`;
    if (w.safety_warnings.length) h += `<h3>${esc(L.safety)}</h3>${list(w.safety_warnings)}`;
    if (w.wiring_notes.length) h += `<h3>${esc(L.wiringNotes)}</h3>${list(w.wiring_notes)}`;
    if (pinout && pinout.notes && pinout.notes.length) h += `<h3>${esc(L.boardNotes)}</h3>${list(pinout.notes)}`;
    $('#tab-power').innerHTML = h;
  }

  function renderLegend() {
    const L = T();
    if (state.view === 'schematic') {
      // Small drawings in the sheet's own colours (KiCad: green wires, dark-red symbols and pin numbers).
      const ico = d => `<svg viewBox="0 0 26 16" aria-hidden="true">${d}</svg>`;
      const items = [
        ['wire', ico('<path d="M2,8 H24" stroke="#008400" stroke-width="1.8"/>')],
        ['junction', ico('<path d="M2,8 H24 M13,8 V15" stroke="#008400" stroke-width="1.8"/><circle cx="13" cy="8" r="2.8" fill="#008400"/>')],
        ['power', ico('<path d="M2,8 H12" stroke="#008400" stroke-width="1.8"/><path d="M12,2 V14" stroke="#840000" stroke-width="1.8"/><text x="15" y="11.5" font-size="8" fill="#840000" font-family="monospace">V</text>')],
        ['ground', ico('<path d="M2,8 H11" stroke="#008400" stroke-width="1.8"/><path d="M11,1 V15 M15,3.5 V12.5 M19,6 V10" stroke="#840000" stroke-width="1.8"/>')],
        ['num', ico('<path d="M4,11 H22" stroke="#840000" stroke-width="1.5"/><text x="13" y="8" font-size="8" text-anchor="middle" fill="#a90000" font-family="monospace">1</text>')],
      ];
      $('#legend').innerHTML = items.map(([k, svg]) => `<span>${svg}${esc(L.legendSch[k])}</span>`).join('');
      return;
    }
    $('#legend').innerHTML = Object.keys(D.WIRE_HEX).map(c => `<span><i style="background:${D.WIRE_HEX[c]}"></i>${esc(L.legend[c])}</span>`).join('');
  }

  // Today as YYYY-MM-DD in local time, for the schematic's title block.
  const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

  function renderMeta(resp) {
    const m = resp.meta || {}, steps = Object.values(m.steps || {});
    const models = [...new Set(steps.map(s => s.model).filter(Boolean))].join(' + ') || '—';
    const tokens = steps.reduce((a, s) => a + (s.input_tokens || 0) + (s.output_tokens || 0), 0);
    const ms = m.total_latency_ms || 0;
    $('#meta').textContent = T().meta({ model: models, time: ms >= 1000 ? (ms / 1000).toFixed(1) + ' s' : ms + ' ms',
      tokens: tokens.toLocaleString(state.lang), cost: (m.est_cost_usd || 0).toFixed(4) });
  }

  async function renderDiagram(resp) {
    // A plain circuit has no board: its main part (resp.layout_hub) is drawn in the middle instead.
    const board = boardOf(resp) || resp.bom.components.find(c => c.instance_id === resp.layout_hub), host = $('#fig');
    const box = $('#layout-issues');
    box.hidden = true;
    if (!board) { host.innerHTML = ''; state.diagram = null; return null; }
    const pinout = await getPinout(board.id);
    const schematic = state.view === 'schematic';
    host.classList.toggle('paper', schematic);
    state.diagram = D.render(host, { resp, pinout, catalog: state.catalog, t, describeWire, onSelect: selectOwner,
      style: state.view, title: resp.bom.project_summary || '', date: today() });
    fitFigure();
    host.insertAdjacentHTML('beforeend', `<div class="fig-tools"><div class="seg mini" role="group" aria-label="${esc(t('viewLabel'))}">` +
      ['schematic', 'wiring'].map(v => `<button type="button" data-view="${v}" aria-pressed="${state.view === v}">${esc(t(v === 'schematic' ? 'viewSchematic' : 'viewWiring'))}</button>`).join('') +
      `</div><button class="btn" type="button" id="fit">${esc(t('fit'))}</button></div><div class="hint">${esc(t('hint'))}</div>`);
    $('#fit').addEventListener('click', () => state.diagram && state.diagram.fit());
    host.querySelectorAll('[data-view]').forEach(b => b.addEventListener('click', () => {
      if (state.view === b.dataset.view) return;
      state.view = b.dataset.view;
      localStorage.setItem('ww-view', state.view);
      renderLegend();
      renderDiagram(state.resp);
    }));
    // Layout checks (diagram.js): drawing problems, not wiring errors; the messages are in English like the validators'.
    const issues = state.diagram.issues;
    agentsLayout(issues);
    if (issues.length) {
      box.innerHTML = `<summary>${esc(t('layoutIssues')(issues.length))}</summary><ul>${issues.map(i => `<li><code>${esc(i.code)}</code> ${esc(i.message)}</li>`).join('')}</ul>`;
      box.hidden = false;
    }
    return pinout;
  }

  // Size the figure to the drawing's aspect ratio so wide plans do not float in empty space.
  function fitFigure() {
    const host = $('#fig'), svg = host.querySelector('svg');
    if (!svg || !host.clientWidth) return;
    const vb = svg.viewBox.baseVal;
    host.style.height = Math.round(Math.min(760, Math.max(380, host.clientWidth * vb.height / vb.width + 48))) + 'px';
  }

  async function getPinout(id) {
    if (!state.pinouts[id]) state.pinouts[id] = await (await api(`/api/pinout/${encodeURIComponent(id)}`)).json();
    return state.pinouts[id];
  }

  async function renderAll() {
    const resp = state.resp;
    if (!resp) return;
    $('#empty').hidden = true; $('#out').hidden = !!(state.pending && state.pending.stage === 'spec'); // the spec form stays in front
    const board = boardOf(resp);
    const pinout = board ? await getPinout(board.id) : null;
    // Parts the finder learned during this plan are not in the catalog loaded at start: fetch them.
    if (resp.bom.components.some(c => c.learned && !state.catalog[c.id] && !state.forgotten.has(c.id))) {
      try { (await (await api('/api/learned')).json()).forEach(c => { state.catalog[c.id] = c; }); } catch (e) { /* tags still show */ }
    }
    $('#summary').textContent = resp.bom.project_summary || '—';
    renderBadges(resp);
    renderNotice(resp);
    renderLegend();
    $('#conn-table-1').innerHTML = connTable(resp);
    renderOverview(resp);
    renderParts(resp);
    renderConnections(resp);
    renderPower(resp, pinout);
    renderMeta(resp);
    await renderDiagram(resp);
    showTab(state.tab);
  }

  function showTab(name) {
    state.tab = name;
    $$('.tabs [role=tab]').forEach(b => b.setAttribute('aria-selected', b.dataset.tab === name));
    $$('.tabpanel').forEach(p => { p.hidden = p.id !== 'tab-' + name; });
    if (name === 'diagram') fitFigure();
  }

  function selectOwner(iid) {
    // A part's rows: wires it owns plus wires that reach it through a helper.
    $$('tr[data-owner]').forEach(r => r.classList.toggle('sel', !!iid &&
      [...r.querySelectorAll('td:nth-child(2) code, td:nth-child(3) code')].some(c => c.textContent.startsWith(iid + '.'))));
    const first = $('#conn-table-1 tr.sel');
    if (first) first.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }

  // ------------------------------------------------------------------------------------------
  // Requests
  // ------------------------------------------------------------------------------------------
  function readConstraints() {
    const c = {};
    const w = $('#c-wireless').value, b = $('#c-battery').value, g = $('#c-budget').value, bd = $('#c-board').value;
    if (w) c.wireless = w;
    if (b) c.battery_powered = b === 'yes';
    if (g) c.budget = g;
    if (bd && bd !== 'auto') c.board = bd;
    return c;
  }

  // ------------------------------------------------------------------------------------------
  // Agent rail: one station per agent of the LangGraph workflow. Live progress events move it during a
  // run; the response settles it at the end (models, tokens, repairs, review rounds, skip reasons).
  // ------------------------------------------------------------------------------------------
  const AGENTS = [
    { id: 'spec', nodes: ['spec_designer', 'spec_checks'], kind: 'llm', tab: 'overview', step: 'spec' },
    { id: 'spec_ok', nodes: ['spec_approval'], kind: 'you', human: 'spec' },
    { id: 'research', nodes: ['research_search', 'research_designer', 'research_checks'], kind: 'web', fast: true, tab: 'overview', step: 'research' },
    { id: 'bom', nodes: ['bom_designer', 'bom_checks'], kind: 'llm', tab: 'parts', step: 'bom' },
    { id: 'finder', nodes: ['parts_finder'], kind: 'web', tab: 'overview', step: 'parts' },
    { id: 'bom_review', nodes: ['bom_reviewer'], kind: 'llm', fast: true, tab: 'overview', step: 'bom_review' },
    { id: 'bom_ok', nodes: ['bom_approval'], kind: 'you', human: 'bom', tab: 'parts' },
    { id: 'wiring', nodes: ['wiring_designer', 'wiring_checks'], kind: 'llm', tab: 'connections', step: 'wiring' },
    { id: 'wiring_review', nodes: ['wiring_reviewer'], kind: 'llm', fast: true, tab: 'overview', step: 'wiring_review' },
    { id: 'layout', nodes: [], kind: 'code', tab: 'diagram' },
  ];
  const AGENT_OF = Object.fromEntries(AGENTS.flatMap(a => a.nodes.map(n => [n, a.id])));
  const agents = { approve: [], depth: 'detailed', st: {}, timer: 0, t0: 0, mode: 'idle', total: '' };
  const blank = () => ({ state: 'idle', ms: 0, since: 0, model: '', tokens: 0, repairs: 0, back: 0, note: '', fixing: '' });
  AGENTS.forEach(a => (agents.st[a.id] = blank()));
  const shown = a => !a.human || agents.approve.includes(a.human);

  function agentsAdvance() {
    const cur = AGENTS.find(a => shown(a) && ['run', 'wait'].includes(agents.st[a.id].state));
    if (cur && agents.st[cur.id].state === 'wait') Object.assign(agents.st[cur.id], { state: 'run', since: performance.now() });
  }

  function agentsFinish(id, state) {
    const s = agents.st[id];
    if (s.since) s.ms += performance.now() - s.since;
    Object.assign(s, { state, since: 0, fixing: '' });
  }

  // plan: {approve, depth} for a new plan, {resume: true} after an approval, {replan: true} for new wiring.
  function agentsStart(plan) {
    clearInterval(agents.timer);
    if (plan.resume) AGENTS.forEach(a => { if (agents.st[a.id].state === 'pause') agentsFinish(a.id, 'done'); });
    else {
      if (!plan.replan) agents.approve = plan.approve || [];
      agents.depth = plan.depth || agents.depth;
      const keep = plan.replan ? ['spec', 'spec_ok', 'research', 'bom', 'finder', 'bom_review', 'bom_ok'] : [];
      AGENTS.filter(a => !keep.includes(a.id)).forEach(a => {
        const s = (agents.st[a.id] = blank());
        if (a.fast && agents.depth === 'fast') Object.assign(s, { state: 'skip', note: 'fast_mode' });
        else s.state = 'wait';
      });
      agents.t0 = performance.now();
    }
    agents.mode = 'run';
    agentsAdvance();
    agents.timer = setInterval(renderAgents, 200);
    renderAgents();
  }

  function agentsEvent(ev) {
    const id = AGENT_OF[ev.node];
    if (!id) return;
    const s = agents.st[id], n = ev.node;
    if (s.state !== 'run') Object.assign(s, { state: 'run', since: performance.now() });
    if (ev.model) Object.assign(s, { model: ev.model, tokens: (ev.input_tokens || 0) + (ev.output_tokens || 0) });
    if (ev.strong) s.strong = ev.model;
    if (ev.strong_error) s.strongFailed = true;
    if (n === 'research_search') Object.assign(s, { note: ev.skipped || '', hits: ev.hits || 0 });
    if (n === 'bom_checks' && !ev.retry && !ev.requests && agents.st.finder.state === 'wait') Object.assign(agents.st.finder, { state: 'skip', note: 'not_needed' });
    if (n === 'parts_finder') { Object.assign(s, { found: (ev.found || []).length, failed: (ev.failed || []).length }); agentsFinish(id, s.failed && !s.found ? 'warn' : 'done'); }
    if (n.endsWith('_checks')) {
      if (ev.retry) Object.assign(s, { repairs: ev.round || s.repairs + 1, fixing: 'checks' });
      else agentsFinish(id, (ev.codes || []).length ? 'error' : s.note ? 'skip' : 'done');
    }
    if (n.endsWith('_reviewer')) {
      if (ev.skipped) { s.note = ev.skipped; agentsFinish(id, 'skip'); }
      else if (ev.retry) {
        // The reviewer sends the step back: its designer runs again, then the reviewer once more.
        agentsFinish(id, 'wait');
        Object.assign(s, { back: s.back + 1, verdict: ev.verdict });
        Object.assign(agents.st[id.replace('_review', '')], { state: 'run', since: performance.now(), fixing: 'review' });
      } else {
        Object.assign(s, { verdict: ev.verdict, major: ev.major || 0 });
        agentsFinish(id, ev.verdict === 'revise' && ev.major ? 'warn' : 'done');
      }
    }
    if (n.endsWith('_approval')) { s.edited = !!ev.edited; agentsFinish(id, 'done'); }
    agentsAdvance();
    renderAgents();
  }

  function agentsStop(mode) {
    clearInterval(agents.timer);
    const cur = AGENTS.find(a => agents.st[a.id].state === 'run');
    if (mode === 'pause' && cur) agentsFinish(cur.id, 'pause');
    else if (mode === 'error' && cur) agentsFinish(cur.id, 'error');
    agents.mode = mode;
    renderAgents();
  }

  // The response is the record: it settles every station the run touched.
  function agentsFromResponse(resp) {
    const steps = (resp.meta && resp.meta.steps) || {}, reviews = resp.reviews || {};
    AGENTS.forEach(a => {
      const s = agents.st[a.id], m = steps[a.step];
      if (!a.step || !m || ['idle'].includes(s.state)) return;
      Object.assign(s, { model: m.model || s.model, tokens: (m.input_tokens || 0) + (m.output_tokens || 0), repairs: m.repair_rounds || 0,
        calls: m.calls || 0, llmMs: m.latency_ms || 0, strong: m.strong_model || '', strongFailed: !!m.strong_error });
    });
    const fs = agents.st.finder, looks = resp.sourcing || [];
    if (fs.state !== 'idle') {
      const found = looks.filter(x => ['found', 'known'].includes(x.status)).length, failed = looks.length - found;
      if (!looks.length) Object.assign(fs, { state: 'skip', note: 'not_needed' });
      else Object.assign(fs, { state: failed && !found ? 'warn' : 'done', found, failed });
    }
    const research = resp.research, rs = agents.st.research;
    if (research && rs.state !== 'idle') {
      if (research.skipped) Object.assign(rs, { state: 'skip', note: research.skipped.split(':')[0] });
      else Object.assign(rs, { state: 'done', hits: (research.sources || []).length });
    }
    ['bom', 'wiring'].forEach(k => {
      const r = reviews[k], s = agents.st[k + '_review'];
      if (!r || s.state === 'idle') return;
      Object.assign(s, { back: r.rounds || 0, verdict: r.verdict, major: (r.issues || []).filter(i => i.severity === 'major').length });
      if (r.skipped) Object.assign(s, { state: 'skip', note: r.skipped }); else s.state = r.verdict === 'revise' && s.major ? 'warn' : 'done';
    });
    ['spec', 'bom', 'wiring'].forEach(k => { if (['run', 'wait'].includes(agents.st[k].state)) agents.st[k].state = 'done'; });
    const all = Object.values(steps);
    agents.total = { model: (all.find(m => m.model && m.model !== 'mock' && m.calls) || {}).model || '',
      calls: all.reduce((x, m) => x + (m.calls || 0), 0), tokens: all.reduce((x, m) => x + (m.input_tokens || 0) + (m.output_tokens || 0), 0),
      ms: (resp.meta && resp.meta.total_latency_ms) || 0, depth: (resp.meta && resp.meta.depth) || agents.depth };
    agents.mode = 'done';
  }

  // Diagram check station: the drawing's own layout issues (set after each diagram render).
  function agentsLayout(issues) {
    const s = agents.st.layout;
    if (s.state === 'idle' || s.state === 'skip' || !doneish(agents.st.wiring.state)) return;
    if (s.since) s.ms += performance.now() - s.since;
    Object.assign(s, { state: issues.length ? 'warn' : 'done', since: 0, drawing: issues.length });
    renderAgents();
  }

  // The flow diagram: one column per stage of the graph, its nodes top to bottom (agent, code checks,
  // reviewer, your approval). The repair loop (checks -> agent) runs down the left side, the reviewer's
  // send-back loop down the right; a badge counts the rounds. Nodes are HTML (text wraps); the wires are
  // one SVG over them, measured from the nodes, so they follow any width.
  const STAGES = [
    { id: 'spec', items: ['spec', 'spec#checks', 'spec_ok'] },
    { id: 'research', items: ['research', 'research#checks'] },
    { id: 'bom', items: ['bom', 'bom#checks', 'finder', 'bom_review', 'bom_ok'] },
    { id: 'wiring', items: ['wiring', 'wiring#checks', 'wiring_review'] },
    { id: 'layout', items: ['layout'] },
  ];
  const AGENT = Object.fromEntries(AGENTS.map(a => [a.id, a]));
  const GLYPH = {
    llm: '<path d="M7 1C7.6 4.6 9.4 6.4 13 7 9.4 7.6 7.6 9.4 7 13 6.4 9.4 4.6 7.6 1 7 4.6 6.4 6.4 4.6 7 1Z" fill="currentColor"/>',
    web: '<circle cx="7" cy="7" r="5.6" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M1.4 7H12.6M7 1.4C4.4 4.6 4.4 9.4 7 12.6M7 1.4C9.6 4.6 9.6 9.4 7 12.6" fill="none" stroke="currentColor" stroke-width="1.2"/>',
    code: '<path d="M5 3 1.6 7 5 11M9 3 12.4 7 9 11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>',
    you: '<circle cx="7" cy="4.4" r="2.6" fill="currentColor"/><path d="M1.8 13.2C2.2 9.6 11.8 9.6 12.2 13.2Z" fill="currentColor"/>',
  };
  const glyph = (k, cls = 'fn-ico') => `<svg class="${cls}" viewBox="0 0 14 14" aria-hidden="true">${GLYPH[k]}</svg>`;
  const flow = { sig: '', nodes: [], edges: [] };
  const sec = ms => (ms / 1000).toFixed(1);
  const doneish = st => ['done', 'warn', 'skip', 'error'].includes(st);

  // What one node shows now: state (LED and border), a status line, a quiet meta line.
  function nodeView(key, L, now) {
    const [id, part] = key.split('#'), a = AGENT[id], s = agents.st[id], A = L.agentState;
    if (part === 'checks') {
      const st = s.state === 'skip' ? 'skip' : s.state === 'error' ? 'error' : doneish(s.state) ? 'done'
        : s.state === 'run' && s.fixing === 'checks' ? 'warn' : s.state === 'idle' ? 'idle' : 'wait';
      const status = st === 'done' ? L.checks.done : st === 'warn' ? L.checks.fail : st === 'error' ? L.checks.error
        : st === 'skip' ? L.checks.skip : L.checksDuty[id];
      return { st, status, meta: '' };
    }
    const duty = L.agents[id][1], live = s.state === 'run' ? s.ms + now - (s.since || now) : s.ms;
    let status;
    if (s.state === 'idle' || s.state === 'wait') status = duty;
    else if (s.state === 'run') status = a.human ? A.pause : s.fixing === 'checks' ? A.fixChecks(s.repairs, sec(live))
      : s.fixing === 'review' ? A.fixReview(sec(live)) : A.run(sec(live));
    else if (s.state === 'done') status = a.human ? (s.edited ? L.agentChip.edited : L.agentChip.kept)
      : id.endsWith('_review') && s.verdict === 'approve' ? L.agentChip.approved
      : A.done((s.llmMs || s.ms) >= 100 ? sec(s.llmMs || s.ms) : '');
    else if (id === 'finder' && ['done', 'warn'].includes(s.state)) status = L.finderDone(s.found || 0, s.failed || 0);
    else if (s.state === 'warn') status = id === 'layout' ? A.drawing(s.drawing) : A.left(s.major);
    else if (s.state === 'skip') status = L.agentSkip[s.note] || s.note;
    else status = A[s.state];
    const meta = [];
    if (id === 'research' && s.hits && s.state !== 'skip') meta.push(L.agentChip.hits(s.hits));
    if (s.strong) meta.push(L.agentChip.strong(s.strong));
    else if (s.strongFailed) meta.push(L.agentChip.strongFailed);
    if (s.model && s.model !== 'mock' && s.tokens) meta.push(L.agentChip.tokens(s.tokens.toLocaleString(state.lang)));
    return { st: s.state === 'run' && a.human ? 'pause' : s.state, status, meta: meta.join(' · ') };
  }

  const stageState = views => views.some(v => ['run', 'pause'].includes(v.st)) ? 'live'
    : views.every(v => v.st === 'skip') ? 'skip' : views.every(v => doneish(v.st)) ? 'done' : 'idle';

  // Builds the nodes and the wire skeleton when the set of nodes or the language changes.
  const roleOf = key => key.includes('#') ? 'checks' : AGENT[key].human ? 'you' : key.endsWith('_review') ? 'review'
    : key === 'finder' ? 'finder' : 'agent';
  function flowBuild(L, stages) {
    const host = $('#agent-rail'), cols = host.querySelector('.flow-cols');
    const rows = ['agent', 'checks', 'finder', 'review', 'you'].filter(r => stages.some(s => s.items.some(k => roleOf(k) === r)));
    cols.style.setProperty('--rows', rows.length + 1);
    cols.innerHTML = stages.map((s, i) =>
      `<div class="fcol" data-stage="${s.id}"><div class="fcol-head"><span class="pill"><span class="fcol-n">${i + 1}</span>${esc(L.stages[s.id])}</span></div>` +
      s.items.map(key => {
        const [id, part] = key.split('#'), kind = part ? 'code' : AGENT[id].kind, role = roleOf(key);
        const name = part ? L.roles.checks : AGENT[id].human ? L.roles.you : L.roles[id];
        const tip = (part ? L.roles.checks + ': ' + L.checksDuty[id] : L.agents[id].join(': '));
        return `<button type="button" class="fn k-${kind}" style="grid-row:${rows.indexOf(role) + 2}" data-agent="${id}" data-key="${key}" title="${esc(tip)}">` +
          `<span class="fn-top">${glyph(kind)}<b class="fn-name">${esc(name)}</b></span>` +
          '<span class="fn-status"></span><span class="fn-meta"></span></button>';
      }).join('') + '</div>').join('');
    const edges = [];
    stages.forEach((s, i) => {
      s.items.slice(1).forEach((key, k) => edges.push({ type: 'spine', from: s.items[k], to: key }));
      if (s.items.includes(s.id + '#checks')) edges.push({ type: 'repair', from: s.id + '#checks', to: s.id });
      if (s.items.includes(s.id + '_review')) edges.push({ type: 'back', from: s.id + '_review', to: s.id });
      if (i) edges.push({ type: 'stage', from: stages[i - 1], to: s });
    });
    flow.edges = edges;
    host.querySelector('.flow-wires').innerHTML = edges.map((e, k) =>
      `<g class="e e-${e.type}" data-e="${k}"><path class="e-line"/><path class="e-head"/>` +
      (e.type === 'repair' || e.type === 'back' ? '<g class="e-badge"><circle r="10"/><text></text></g>' : '') + '</g>').join('');
    const K = L.flowKey, loop = c => `<svg class="key-ico" viewBox="0 0 26 14" aria-hidden="true"><path d="M24 3H6Q3 3 3 6V8Q3 11 6 11H22" fill="none" stroke="${c}" stroke-width="1.8"/><path d="M20 8 24 11 20 14Z" fill="${c}"/></svg>`;
    $('#flow-key').innerHTML = [[glyph('llm', 'key-ico'), K.llm], [glyph('web', 'key-ico'), K.web], [glyph('code', 'key-ico'), K.code],
      [glyph('you', 'key-ico'), K.you], [loop('var(--pad)'), K.repair + ' · ' + K.back]]
      .map(([i, t]) => `<span>${i}${esc(t)}</span>`).join('');
  }

  // Wire geometry, measured from the nodes. Wide: stages side by side, joined at their headings.
  // Narrow: stages stacked, the last node of one joined to the first of the next.
  function flowGeom() {
    const host = $('#agent-rail'), svg = host && host.querySelector('.flow-wires');
    if (!svg || !flow.edges.length || !host.offsetWidth) return;
    const box = host.getBoundingClientRect();
    svg.setAttribute('viewBox', `0 0 ${box.width.toFixed(1)} ${box.height.toFixed(1)}`);
    const R = el => { const r = el.getBoundingClientRect(), l = r.left - box.left, t = r.top - box.top;
      return { l, t, r: l + r.width, b: t + r.height, cx: l + r.width / 2, cy: t + r.height / 2 }; };
    const node = key => R(host.querySelector(`[data-key="${key}"]`));
    const cols = [...host.querySelectorAll('.fcol')];
    const narrow = cols.length > 1 && Math.abs(cols[1].offsetTop - cols[0].offsetTop) > 4;
    const f = n => n.toFixed(1), down = (x, y) => `M${f(x - 4.5)} ${f(y - 7)}L${f(x + 4.5)} ${f(y - 7)}L${f(x)} ${f(y)}Z`;
    const side = (x, y, dir) => `M${f(x - 7 * dir)} ${f(y - 4.5)}L${f(x - 7 * dir)} ${f(y + 4.5)}L${f(x)} ${f(y)}Z`;
    flow.edges.forEach((e, k) => {
      const g = svg.querySelector(`[data-e="${k}"]`), line = g.children[0], head = g.children[1];
      let d = '', h = '', badge = null;
      if (e.type === 'spine' || (e.type === 'stage' && narrow)) {
        const a = e.type === 'spine' ? node(e.from) : node(e.from.items[e.from.items.length - 1]);
        const b = e.type === 'spine' ? node(e.to) : node(e.to.items[0]);
        d = `M${f(b.cx)} ${f(a.b)}V${f(b.t - 6)}`; h = down(b.cx, b.t);
      } else if (e.type === 'stage') {
        const a = R(host.querySelector(`[data-stage="${e.from.id}"] .pill`)), b = R(host.querySelector(`[data-stage="${e.to.id}"] .pill`));
        d = `M${f(a.r + 8)} ${f(a.cy)}H${f(b.l - 12)}`; h = side(b.l - 5, b.cy, 1);
      } else {
        // Loops: out of the lower node's side, up beside the column, back into the agent's side.
        const a = node(e.to), c = node(e.from), dir = e.type === 'repair' ? -1 : 1;
        const ax = dir < 0 ? a.l : a.r, cx = dir < 0 ? c.l : c.r, x = (dir < 0 ? Math.min(ax, cx) : Math.max(ax, cx)) + 9 * dir;
        const r = 5;
        d = `M${f(cx)} ${f(c.cy)}H${f(x - r * dir)}Q${f(x)} ${f(c.cy)} ${f(x)} ${f(c.cy - r)}V${f(a.cy + r)}Q${f(x)} ${f(a.cy)} ${f(x - r * dir)} ${f(a.cy)}H${f(ax + 6 * dir)}`;
        h = side(ax, a.cy, -dir);
        badge = [x, (a.cy + c.cy) / 2];
      }
      line.setAttribute('d', d); head.setAttribute('d', h);
      if (badge) g.querySelector('.e-badge').setAttribute('transform', `translate(${f(badge[0])} ${f(badge[1])})`);
    });
  }

  function renderAgents() {
    const L = T(), now = performance.now();
    const stages = STAGES.map(s => ({ id: s.id, items: s.items.filter(k => shown(AGENT[k.split('#')[0]]) || k.includes('#')) }));
    const sig = state.lang + '|' + stages.map(s => s.items.join(',')).join('/');
    if (sig !== flow.sig) { flow.sig = sig; flowBuild(L, stages); }
    const host = $('#agent-rail'), views = {};
    stages.forEach(s => {
      const vs = s.items.map(key => (views[key] = nodeView(key, L, now)));
      const ss = (views['stage:' + s.id] = stageState(vs));
      host.querySelector(`[data-stage="${s.id}"]`).className = `fcol is-${ss}`;
    });
    host.querySelectorAll('.fn').forEach(b => {
      const v = views[b.dataset.key], a = AGENT[b.dataset.agent];
      b.className = b.className.replace(/ is-\w+/g, '') + ' is-' + v.st;
      b.querySelector('.fn-status').textContent = v.status;
      b.querySelector('.fn-meta').textContent = v.meta;
      b.disabled = !((a.tab && state.resp && doneish(v.st)) || v.st === 'pause');
    });
    const live = st => ['run', 'pause'].includes(st);
    flow.edges.forEach((e, k) => {
      let cls = 'idle', count = 0;
      if (e.type === 'spine') {
        const b = views[e.to].st;
        cls = live(b) ? 'live' : b === 'skip' ? 'skip' : doneish(b) || b === 'warn' ? 'done' : 'idle';
      } else if (e.type === 'stage') {
        const ss = views['stage:' + e.to.id];
        cls = ss === 'live' ? 'live' : ss === 'skip' ? 'skip' : ss === 'done' ? 'done' : 'idle';
      } else {
        const s = agents.st[e.to], fixing = e.type === 'repair' ? 'checks' : 'review';
        count = e.type === 'repair' ? s.repairs : agents.st[e.from].back;
        cls = s.state === 'run' && s.fixing === fixing ? 'live' : count ? 'used' : 'idle';
      }
      const g = host.querySelector(`.flow-wires [data-e="${k}"]`);
      g.setAttribute('class', `e e-${e.type} is-${cls}`);
      const badge = g.querySelector('.e-badge');
      if (badge) { badge.style.display = count ? '' : 'none'; badge.querySelector('text').textContent = count; }
    });
    flowGeom();
    const list = AGENTS.filter(shown);
    const cur = list.find(a => ['run', 'pause'].includes(agents.st[a.id].state));
    const tot = agents.total;
    const sum = agents.mode === 'run' && cur ? L.agentsNow(L.agents[cur.id].join(': '), sec(now - agents.t0))
      : agents.mode === 'pause' && cur ? L.agentsPaused(L.agents[cur.id][1])
      : agents.mode === 'error' ? L.agentsFailed
      : agents.mode === 'done' && tot ? (tot.model ? tot.model + ' · ' : '') + L.agentsDone(tot.calls, tot.tokens.toLocaleString(state.lang), sec(tot.ms),
        tot.depth === 'fast' ? L.depthFast : L.depthDetailed)
      : L.agentsIdle;
    $('#agents-sum').textContent = sum;
  }

  // url: a streaming endpoint (live progress per node) or /api/wiring (one JSON answer).
  // plan: what the agent rail expects (see agentsStart).
  async function run(url, body, plan) {
    // One run at a time: a second click on an approve button would resume the same paused plan twice.
    if (state.running) return false;
    state.running = true;
    document.body.classList.add('busy');
    const go = $('#go'), reviewGo = $('#review-go');
    go.disabled = reviewGo.disabled = true; go.textContent = t('working');
    $('#error').hidden = true;
    const live = url !== '/api/wiring';
    agentsStart(plan);
    if (matchMedia('(max-width: 1000px)').matches) $('#agents').scrollIntoView({ behavior: 'smooth', block: 'start' });
    const what = live ? 'logPlan' : 'logReplan';
    const t0 = performance.now();
    // While the graph runs, one log entry grows a line per node; it becomes the result entry at the end.
    const trace = [];
    if (live) logAdd('info', L => L.logRunning(L[what]), trace);
    const runningEntry = logEntries[0];
    try {
      const out = live
        ? await streamPlan(url, body, ev => {
          trace.push(nodeLine(ev));
          agentsEvent(ev);
          renderLog();
        })
        : { result: await (await api(url, body)).json() };
      dropEntry(runningEntry);
      if (out.interrupt) {
        agentsStop('pause');
        const bomStage = out.interrupt.stage === 'bom';
        logAdd('info', L => (bomStage ? L.logPausedBom : L.logPaused), trace);
        if (bomStage) await openBomApproval(out.interrupt); else openReview(out.interrupt);
        return false;
      }
      state.resp = out.result;
      state.removed = new Set(); state.swaps = {}; state.forgotten = new Set();
      closeReview();
      logResult(what, state.resp, performance.now() - t0, trace);
      agentsFromResponse(state.resp);
      await renderAll();  // the diagram render settles the diagram-check station
      clearInterval(agents.timer);
      renderAgents();
      return true;
    } catch (e) {
      agentsStop('error');
      $('#error').textContent = e.message; $('#error').hidden = false;
      const msg = e.message;
      dropEntry(runningEntry);
      logAdd('error', L => L.logFailed(L[what], msg), trace);
      return false;
    } finally {
      state.running = false;
      document.body.classList.remove('busy');
      go.disabled = reviewGo.disabled = false; go.textContent = t('generate');
    }
  }

  function submit(ev, tab = 'diagram') {
    ev && ev.preventDefault();
    const description = $('#desc').value.trim();
    if (description.length < 10) { $('#desc').reportValidity(); $('#desc').focus(); return; }
    state.constraints = readConstraints();
    state.tab = tab;
    const depth = readDepth();
    const approve = [['spec', '#c-approve'], ['bom', '#c-approve-bom']].filter(([, id]) => $(id).checked).map(([k]) => k);
    if (approve.length) run('/api/plan', { description, constraints: state.constraints, approve, depth }, { approve, depth });
    else run('/api/recommend/stream', { description, constraints: state.constraints, depth }, { approve, depth });
  }

  // Fast: spec, parts and wiring with their checks. Detailed: plus web research and the two reviewers.
  const readDepth = () => ($('input[name=depth]:checked') || {}).value || 'detailed';
  function renderDepthHint() {
    $('#depth-hint').textContent = T().depthHint[readDepth()];
  }

  // ------------------------------------------------------------------------------------------
  // Spec review (approval step): the paused plan's spec as an editable form
  // ------------------------------------------------------------------------------------------
  const lines = v => v.split('\n').map(x => x.trim()).filter(Boolean);

  function openReview(ev) {
    const spec = ev.spec || {};
    const old = state.pending && state.pending.spec && state.pending.spec.answers || [];
    spec.answers = (spec.clarifying_questions || []).map(q => ({ question: q, answer: (old.find(a => a.question === q) || {}).answer || '' }));
    state.pending = { thread_id: ev.thread_id, stage: 'spec', spec };
    renderReview();
    $('#empty').hidden = true; $('#out').hidden = true; $('#review').hidden = false;
    if (matchMedia('(max-width:1000px)').matches) $('#review').scrollIntoView({ behavior: 'smooth', block: 'start' });
    $('#rv-type').focus({ preventScroll: true });
  }

  // Approval 2: the paused plan's parts are shown as a wire-less plan; the Parts tab edits and approves them.
  async function openBomApproval(ev) {
    $('#review').hidden = true;
    state.pending = { thread_id: ev.thread_id, stage: 'bom' };
    state.resp = ev.data;
    state.removed = new Set(); state.swaps = {}; state.forgotten = new Set();
    state.tab = 'parts';
    await renderAll();
  }

  function goApprove() {
    if (state.pending.stage === 'spec') {
      $('#review').scrollIntoView({ behavior: 'smooth', block: 'start' });
      $('#rv-type').focus({ preventScroll: true });
      return;
    }
    showTab('parts');
    $('.tabs').scrollIntoView({ behavior: 'smooth', block: 'start' });
    const go = $('#replan');
    if (go) go.focus({ preventScroll: true });
  }

  function closeReview() {
    state.pending = null;
    $('#review').hidden = true;
    if (state.resp) $('#out').hidden = false; else $('#empty').hidden = false;
  }

  function renderReview() {
    const sp = state.pending.spec, L = T();
    const area = (id, label, value, cls = '') => `<div class="${cls}"><label for="${id}">${esc(label)}</label>` +
      `<textarea id="${id}" class="${id === 'rv-summary' ? 'sum' : ''}">${esc(value)}</textarea></div>`;
    const text = (id, label, value) => `<div><label for="${id}">${esc(label)}</label><input type="text" id="${id}" value="${esc(value)}"></div>`;
    const many = (label) => `${label} (${L.onePerLine})`;
    let h = text('rv-type', L.specType, sp.product_type || '') + text('rv-use', L.specUse, sp.use || '') +
      area('rv-summary', L.summary, sp.summary || '', 'full') +
      area('rv-inputs', many(L.specInputs), (sp.inputs || []).join('\n')) +
      area('rv-outputs', many(L.specOutputs), (sp.outputs || []).join('\n')) +
      `<fieldset><legend>${esc(L.specLink)}</legend><div class="links">` +
      Object.keys(L.links).map(k => `<label class="chk"><input type="checkbox" name="rv-link" value="${k}" ${(sp.link || []).includes(k) ? 'checked' : ''}> ${esc(L.links[k])}</label>`).join('') +
      `</div></fieldset>` +
      `<div><label for="rv-power">${esc(L.specPower)}</label><select id="rv-power">` +
      Object.keys(L.powers).map(k => `<option value="${k}" ${sp.power === k ? 'selected' : ''}>${esc(L.powers[k])}</option>`).join('') +
      `</select><div style="height:12px"></div>${text('rv-env', L.specEnv, sp.environment || '')}</div>`;
    if ((sp.answers || []).length) {
      h += `<div class="full qa"><div class="lbl">${esc(L.questions)}</div>` + sp.answers.map((a, k) =>
        `<div><label for="rv-a${k}">${esc(a.question)}</label><input type="text" id="rv-a${k}" data-q="${k}" placeholder="${esc(L.answerPh)}" value="${esc(a.answer)}"></div>`).join('') + `</div>`;
    }
    h += area('rv-assumptions', many(L.assumptions), (sp.assumptions || []).join('\n'), 'full');
    $('#review-fields').innerHTML = h;
  }

  // Keep state.pending.spec in step with the form (so a language switch keeps the edits).
  function readReview() {
    const sp = state.pending.spec;
    sp.product_type = $('#rv-type').value.trim();
    sp.use = $('#rv-use').value.trim();
    sp.summary = $('#rv-summary').value.trim();
    sp.environment = $('#rv-env').value.trim();
    sp.inputs = lines($('#rv-inputs').value);
    sp.outputs = lines($('#rv-outputs').value);
    sp.assumptions = lines($('#rv-assumptions').value);
    sp.link = $$('input[name=rv-link]:checked').map(x => x.value);
    sp.power = $('#rv-power').value;
    $$('#review-fields [data-q]').forEach(x => { sp.answers[+x.dataset.q].answer = x.value.trim(); });
    return sp;
  }

  async function replan() {
    const bom = JSON.parse(JSON.stringify(state.resp.bom));
    const board = boardOf(state.resp);
    const taken = new Set(bom.components.map(c => c.instance_id));
    // A swapped part gets an instance id that matches its new type (the board keeps "board").
    const freshId = to => {
      const base = to.split('_')[0];
      let k = 1;
      while (taken.has(base + k)) k++;
      taken.add(base + k);
      return base + k;
    };
    bom.components = bom.components.filter(c => !state.removed.has(c.instance_id)).map(c => {
      const to = state.swaps[c.instance_id];
      if (!to) return c;
      const iid = board && c.instance_id === board.instance_id ? c.instance_id : freshId(to);
      return { ...c, instance_id: iid, id: to, name: null, category: null };
    });
    const swappedFrom = new Set(Object.keys(state.swaps).map(iid => (state.resp.bom.components.find(c => c.instance_id === iid) || {}).id));
    bom.alternatives = bom.alternatives.filter(a => !swappedFrom.has(a.replace_id));
    if (state.pending && state.pending.stage === 'bom') {
      const edited = state.removed.size || Object.keys(state.swaps).length;
      run(`/api/plan/${encodeURIComponent(state.pending.thread_id)}/resume`, { bom: edited ? bom : null }, { resume: true });
      return;
    }
    const depth = (state.resp && state.resp.meta && state.resp.meta.depth) || readDepth();
    if (await run('/api/wiring', { bom, constraints: state.constraints, depth }, { replan: true, depth })) toast(t('replanned'));
  }

  // ------------------------------------------------------------------------------------------
  // Wiring up the page
  // ------------------------------------------------------------------------------------------
  function bind() {
    $('#form').addEventListener('submit', submit);
    $('#desc').addEventListener('input', () => { $('#count').textContent = $('#desc').value.length; });
    $('#desc').addEventListener('keydown', ev => { if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) submit(ev); });
    $('#desc').minLength = 10;
    $('#examples').addEventListener('click', ev => {
      const b = ev.target.closest('[data-ex]');
      if (!b) return;
      $('#desc').value = T().ex[+b.dataset.ex][1];
      $('#count').textContent = $('#desc').value.length;
      $('#desc').focus();
    });
    const setLang = l => {
      const specForm = state.pending && state.pending.stage === 'spec';
      if (specForm) readReview();
      state.lang = l; localStorage.setItem('ww-lang', l); applyStatic(); renderAll();
      if (specForm) renderReview();
    };
    const savedDepth = localStorage.getItem('ww-depth');
    if (savedDepth) $$('input[name=depth]').forEach(r => { r.checked = r.value === savedDepth; });
    $$('input[name=depth]').forEach(r => r.addEventListener('change', () => { localStorage.setItem('ww-depth', readDepth()); renderDepthHint(); }));
    renderDepthHint();
    $('#c-approve').checked = localStorage.getItem('ww-approve') === '1';
    $('#c-approve').addEventListener('change', ev => localStorage.setItem('ww-approve', ev.target.checked ? '1' : '0'));
    $('#c-approve-bom').checked = localStorage.getItem('ww-approve-bom') === '1';
    $('#c-approve-bom').addEventListener('change', ev => localStorage.setItem('ww-approve-bom', ev.target.checked ? '1' : '0'));
    $('#review').addEventListener('input', () => readReview());
    $('#review').addEventListener('submit', ev => {
      ev.preventDefault();
      if (!state.pending || state.pending.stage !== 'spec') return;
      const spec = readReview();
      run(`/api/plan/${encodeURIComponent(state.pending.thread_id)}/resume`, { spec }, { resume: true });
    });
    $('#review-cancel').addEventListener('click', closeReview);
    $('#lang-en').addEventListener('click', () => setLang('en'));
    $('#lang-tr').addEventListener('click', () => setLang('tr'));
    $('.tabs').addEventListener('click', ev => { const b = ev.target.closest('[data-tab]'); if (b) showTab(b.dataset.tab); });
    // A finished agent opens the tab with its work.
    new ResizeObserver(() => flowGeom()).observe($('#agent-rail'));
    $('#agent-rail').addEventListener('click', ev => {
      const b = ev.target.closest('[data-agent]'), a = b && AGENTS.find(x => x.id === b.dataset.agent);
      if (a && a.human && state.pending) { goApprove(); return; }
      if (!a || !a.tab || !state.resp) return;
      showTab(a.tab);
      $('.tabs').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    });
    $('#notice').addEventListener('click', ev => {
      const b = ev.target.closest('[data-approve]');
      if (!b) return;
      if (b.dataset.approve === 'go') replan(); else goApprove();
    });
    $('.tabs').addEventListener('keydown', ev => {
      if (ev.key !== 'ArrowRight' && ev.key !== 'ArrowLeft') return;
      const tabs = $$('.tabs [role=tab]'), k = tabs.findIndex(b => b.dataset.tab === state.tab);
      const n = tabs[(k + (ev.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
      showTab(n.dataset.tab); n.focus();
    });

    // Table rows highlight their wire in the diagram.
    document.addEventListener('click', ev => {
      const row = ev.target.closest('tr[data-id]');
      if (!row || !state.diagram) return;
      $$('tr[data-id]').forEach(r => r.classList.toggle('sel', r.dataset.id === row.dataset.id));
      state.diagram.selectWire(row.dataset.id);
    });

    // BOM edits
    $('#tab-parts').addEventListener('click', ev => {
      const b = ev.target.closest('button');
      if (!b) return;
      if (b.dataset.verify) { verifyLearned(b.dataset.verify, b.dataset.to === '1'); return; }
      if (b.dataset.forget) { forgetLearned(b.dataset.forget); return; }
      if (b.dataset.remove) state.removed.add(b.dataset.remove);
      else if (b.dataset.swap) state.swaps[b.dataset.swap] = b.dataset.to;
      else if (b.dataset.restore) { state.removed.delete(b.dataset.restore); delete state.swaps[b.dataset.restore]; }
      else if (b.id === 'reset-edits') {
        state.removed.clear(); state.swaps = {};
        state.resp.bom.components.filter(c => state.forgotten.has(c.id)).forEach(c => state.removed.add(c.instance_id));
      }
      else if (b.id === 'replan') { replan(); return; }
      else return;
      renderParts(state.resp);
    });

    // Exports
    $('#dl-json').addEventListener('click', () => download('wirewise.json', new Blob([JSON.stringify(state.resp, null, 2)], { type: 'application/json' })));
    $('#copy-md').addEventListener('click', async () => {
      try {
        const md = await (await api('/api/export/markdown', state.resp)).text();
        if (await copyText(md)) toast(t('mdCopied'));
      } catch (e) { toast(e.message); }
    });
    $('#wokwi').addEventListener('click', async () => {
      try {
        const r = await api('/api/export/wokwi', state.resp);
        const skipped = r.headers.get('X-Wokwi-Skipped');
        download('diagram.json', await r.blob());
        toast(skipped ? T().wokwiSkipped(skipped.split(',').join(', ')) : t('wokwiSaved'));
        logAdd(skipped ? 'warning' : 'ok', L => L.logWokwi, skipped ? [['warning', L => L.logLeftOut(skipped.split(',').join(', '))]] : []);
      } catch (e) { toast(e.message); const msg = e.message; logAdd('error', L => L.logFailed(L.logWokwi, msg)); }
    });
    $('#dl-svg').addEventListener('click', () => state.diagram && download('wirewise-wiring.svg', new Blob([state.diagram.svgText()], { type: 'image/svg+xml' })));
    $('#dl-png').addEventListener('click', async () => { if (state.diagram) download('wirewise-wiring.png', await state.diagram.png(2)); });
    $('#print').addEventListener('click', () => window.print());
    $('#log-clear').addEventListener('click', () => { logEntries.length = 0; renderLog(); });
    $('#log-copy').addEventListener('click', async () => { if (await copyText(logCopy())) toast(t('logCopied')); });
    let rt;
    window.addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(fitFigure, 150); });
  }

  async function init() {
    bind();
    // On wide screens the log fills the free space under the form; on phones it starts folded.
    if (matchMedia('(min-width:1001px)').matches) $('#log').open = true;
    applyStatic();
    try {
      const [health, catalog] = await Promise.all([api('/api/health').then(r => r.json()), api('/api/catalog').then(r => r.json())]);
      state.health = health;
      logAdd('info', L => L.logServer(health.mock, health.model));
      catalog.forEach(c => { state.catalog[c.id] = c; });
      const sel = $('#c-board');
      catalog.filter(c => c.category === 'board').forEach(c => sel.insertAdjacentHTML('beforeend', `<option value="${esc(c.id)}">${esc(c.name)}</option>`));
      // Deep link: ?q=<description>&board=<id>&tab=<tab>&lang=en|tr
      const qs = new URLSearchParams(location.search);
      if (I18N[qs.get('lang')]) state.lang = qs.get('lang');
      if (qs.get('board')) sel.value = qs.get('board');
      if (qs.get('tab') && $(`#tab-${qs.get('tab')}`)) state.tab = qs.get('tab');
      applyStatic();
      if (qs.get('q')) {
        $('#desc').value = qs.get('q');
        $('#count').textContent = $('#desc').value.length;
        submit(null, state.tab);
      } else if (health.mock) {
        $('#desc').value = T().ex[0][1];
        $('#count').textContent = $('#desc').value.length;
        submit();
      }
    } catch (e) {
      $('#error').textContent = e.message; $('#error').hidden = false;
      const msg = e.message;
      logAdd('error', () => msg);
    }
  }

  init();
})();
