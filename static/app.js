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
      stepSpec: 'Writing the product spec…', stepResearch: 'Researching features…', stepParts: 'Selecting parts…', stepWiring: 'Planning wiring…', stepValidate: 'Validating…',
      emptyState: 'Describe a project or pick an example to see its parts and wiring.',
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
      noticeApproveBom: 'Waiting for your approval: check the list in the Parts tab, then approve it to plan the wiring.',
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
      noticeMissing: x => `Not in the catalog, so not in this plan: ${x}.`,
      noticeNoWires: 'Only the board was planned. Answer the open questions in Overview, or name the parts you want.',
      logRunning: what => `${what} running…`,
      nodes: { spec_designer: 'Spec writer', spec_checks: 'Spec checks', spec_approval: 'Your review', research_search: 'Web search', research_designer: 'Researcher', research_checks: 'Research checks', bom_reviewer: 'Parts reviewer', bom_approval: 'Your parts approval', wiring_reviewer: 'Wiring reviewer', bom_designer: 'Parts designer', bom_checks: 'Parts checks', wiring_designer: 'Wiring designer', wiring_checks: 'Wiring checks' },
      logNodeModel: (m, s, i, o) => `${m}, ${s} s, ${i} in / ${o} out tokens so far`,
      logCheckOk: 'passed', logCheckRetry: c => `found ${c}: sent back for repair`, logCheckLeft: c => `still ${c} after the last round`,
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
      stepSpec: 'Ürün tanımı yazılıyor…', stepResearch: 'Özellikler araştırılıyor…', stepParts: 'Parçalar seçiliyor…', stepWiring: 'Bağlantılar planlanıyor…', stepValidate: 'Doğrulanıyor…',
      emptyState: 'Parçaları ve bağlantıları görmek için bir proje anlat ya da bir örnek seç.',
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
      noticeApproveBom: 'Onayın bekleniyor: Parçalar sekmesindeki listeyi kontrol et, sonra bağlantıları planlamak için onayla.',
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
      noticeMissing: x => `Katalogda olmadığı için bu planda yok: ${x}.`,
      noticeNoWires: 'Yalnızca kart planlandı. Genel bakıştaki açık soruları yanıtla ya da istediğin parçaları yaz.',
      logRunning: what => `${what} çalışıyor…`,
      nodes: { spec_designer: 'Tanım yazarı', spec_checks: 'Tanım kontrolleri', spec_approval: 'Senin onayın', research_search: 'Web araması', research_designer: 'Araştırmacı', research_checks: 'Araştırma kontrolleri', bom_reviewer: 'Parça gözden geçireni', bom_approval: 'Parça onayın', wiring_reviewer: 'Bağlantı gözden geçireni', bom_designer: 'Parça tasarımcısı', bom_checks: 'Parça kontrolleri', wiring_designer: 'Bağlantı tasarımcısı', wiring_checks: 'Bağlantı kontrolleri' },
      logNodeModel: (m, s, i, o) => `${m}, ${s} sn, şimdiye kadar ${i} giriş / ${o} çıkış token`,
      logCheckOk: 'geçti', logCheckRetry: c => `${c} bulundu: düzeltmeye geri gönderildi`, logCheckLeft: c => `son turdan sonra hâlâ ${c}`,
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
    removed: new Set(), swaps: {}, tab: 'diagram',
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
      if (ev.node === 'research_search') {
        const why = (ev.skipped || '').split(':')[0];
        return `${name}: ${why ? (L.logSkip[why] || ev.skipped) : L.logHits(ev.hits || 0)}`;
      }
      if (ev.node.endsWith('_designer')) {
        if (ev.model === 'mock' || ev.model === 'pin_allocator') return `${name}: ${ev.model}`;
        return `${name}: ${L.logNodeModel(ev.model, ((ev.latency_ms || 0) / 1000).toFixed(1), ev.input_tokens || 0, ev.output_tokens || 0)}`;
      }
      const codes = (ev.codes || []).join(', ');
      return `${name}: ${!codes ? L.logCheckOk : ev.retry ? L.logCheckRetry(codes) : L.logCheckLeft(codes)}`;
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
    if (bom.missing_from_catalog.length) parts.push(L.noticeMissing(bom.missing_from_catalog.join(', ')));
    if (state.pending && state.pending.stage === 'bom') parts.push(L.noticeApproveBom);
    else if (!resp.wiring.connections.length && !resp.wiring.power_connections.length) parts.push(L.noticeNoWires);
    $('#notice').textContent = parts.join(' ');
    $('#notice').hidden = !parts.length;
  }

  function applyStatic() {
    document.documentElement.lang = state.lang;
    $$('[data-i18n]').forEach(el => { const v = t(el.dataset.i18n); if (typeof v === 'string') el.textContent = v; });
    $('#desc').placeholder = t('placeholder');
    renderDepthHint();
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
    h += reviewsHtml(resp.reviews || {});
    h += `<h3>${esc(L.validation)}</h3><div class="cols">` +
      `<div><div class="lbl">${esc(L.bomCheck)}</div>${issueList(v.bom || {})}</div>` +
      `<div><div class="lbl">${esc(L.wiringCheck)}</div>${issueList(v.wiring || {})}</div></div>`;
    $('#tab-overview').innerHTML = h;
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

  function renderParts(resp) {
    const bom = resp.bom, L = T();
    const board = boardOf(resp);
    const edited = state.removed.size || Object.keys(state.swaps).length;
    const rows = bom.components.map(c => {
      const alts = bom.alternatives.filter(a => a.replace_id === c.id && state.catalog[a.with_id]);
      const removed = state.removed.has(c.instance_id), sw = state.swaps[c.instance_id];
      const name = c.name || (state.catalog[c.id] || {}).name || c.id;
      const nameCell = sw ? `<b>${esc(state.catalog[sw].name)}</b><br><span class="muted">${esc(L.swapped)}: ${esc(name)}</span>`
        : `<b>${esc(name)}</b><br><code class="muted">${esc(c.instance_id)} · ${esc(c.id)}</code>`;
      const acts = [];
      if (removed || sw) acts.push(`<button class="btn" type="button" data-restore="${esc(c.instance_id)}">${esc(L.restore)}</button>`);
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
    $('#legend').innerHTML = Object.keys(D.WIRE_HEX).map(c => `<span><i style="background:${D.WIRE_HEX[c]}"></i>${esc(L.legend[c])}</span>`).join('');
  }

  function renderMeta(resp) {
    const m = resp.meta || {}, steps = Object.values(m.steps || {});
    const models = [...new Set(steps.map(s => s.model).filter(Boolean))].join(' + ') || '—';
    const tokens = steps.reduce((a, s) => a + (s.input_tokens || 0) + (s.output_tokens || 0), 0);
    const ms = m.total_latency_ms || 0;
    $('#meta').textContent = T().meta({ model: models, time: ms >= 1000 ? (ms / 1000).toFixed(1) + ' s' : ms + ' ms',
      tokens: tokens.toLocaleString(state.lang), cost: (m.est_cost_usd || 0).toFixed(4) });
  }

  async function renderDiagram(resp) {
    const board = boardOf(resp), host = $('#fig');
    const box = $('#layout-issues');
    box.hidden = true;
    if (!board) { host.innerHTML = ''; state.diagram = null; return null; }
    const pinout = await getPinout(board.id);
    state.diagram = D.render(host, { resp, pinout, catalog: state.catalog, t, describeWire, onSelect: selectOwner });
    fitFigure();
    host.insertAdjacentHTML('beforeend', `<div class="fig-tools"><button class="btn" type="button" id="fit">${esc(t('fit'))}</button></div><div class="hint">${esc(t('hint'))}</div>`);
    $('#fit').addEventListener('click', () => state.diagram && state.diagram.fit());
    // Layout checks (diagram.js): drawing problems, not wiring errors; the messages are in English like the validators'.
    const issues = state.diagram.issues;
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

  let timers = [];
  function progressAt(k) {
    [...$('#progress').children].forEach((li, j) => { li.className = j < k ? 'done' : j === k ? 'now' : ''; });
  }

  // live = the server reports each step, so no timers are needed.
  function progress(on, steps, live = false) {
    const el = $('#progress');
    timers.forEach(clearTimeout); timers = [];
    if (!on) { el.querySelectorAll('li').forEach(li => { li.className = 'done'; }); setTimeout(() => { el.hidden = true; }, 600); return; }
    el.hidden = false;
    el.innerHTML = steps.map(s => `<li>${esc(t(s))}</li>`).join('');
    progressAt(0);
    if (live) return;
    steps.slice(1).forEach((_, k) => timers.push(setTimeout(() => progressAt(k + 1), (state.health && state.health.mock ? 250 : 6000) * (k + 1))));
  }

  // Which progress step each graph node belongs to.
  const NODE_STEP = { spec_designer: 'stepSpec', spec_checks: 'stepSpec', spec_approval: 'stepResearch', research_search: 'stepResearch',
    research_designer: 'stepResearch', research_checks: 'stepParts', bom_designer: 'stepParts', bom_reviewer: 'stepParts',
    bom_approval: 'stepWiring', wiring_reviewer: 'stepValidate',
    bom_checks: 'stepParts', wiring_designer: 'stepWiring', wiring_checks: 'stepValidate' };

  // url: a streaming endpoint (live progress per node) or /api/wiring (one JSON answer).
  async function run(url, body, steps) {
    const go = $('#go'), reviewGo = $('#review-go');
    go.disabled = reviewGo.disabled = true; go.textContent = t('working');
    $('#error').hidden = true;
    const live = url !== '/api/wiring';
    progress(true, steps, live);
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
          const k = steps.indexOf(NODE_STEP[ev.node]);
          if (k >= 0) progressAt(k);
          renderLog();
        })
        : { result: await (await api(url, body)).json() };
      progress(false);
      dropEntry(runningEntry);
      if (out.interrupt) {
        const bomStage = out.interrupt.stage === 'bom';
        logAdd('info', L => (bomStage ? L.logPausedBom : L.logPaused), trace);
        if (bomStage) await openBomApproval(out.interrupt); else openReview(out.interrupt);
        return false;
      }
      state.resp = out.result;
      state.removed = new Set(); state.swaps = {};
      closeReview();
      logResult(what, state.resp, performance.now() - t0, trace);
      await renderAll();
      return true;
    } catch (e) {
      progress(false);
      $('#progress').hidden = true;
      $('#error').textContent = e.message; $('#error').hidden = false;
      const msg = e.message;
      dropEntry(runningEntry);
      logAdd('error', L => L.logFailed(L[what], msg), trace);
      return false;
    } finally {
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
    const steps = ['stepSpec', ...(depth === 'fast' ? [] : ['stepResearch']), 'stepParts', 'stepWiring', 'stepValidate'];
    const approve = [['spec', '#c-approve'], ['bom', '#c-approve-bom']].filter(([, id]) => $(id).checked).map(([k]) => k);
    if (approve.length) run('/api/plan', { description, constraints: state.constraints, approve, depth }, steps);
    else run('/api/recommend/stream', { description, constraints: state.constraints, depth }, steps);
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
    state.removed = new Set(); state.swaps = {};
    state.tab = 'parts';
    await renderAll();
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
      run(`/api/plan/${encodeURIComponent(state.pending.thread_id)}/resume`, { bom: edited ? bom : null }, ['stepWiring', 'stepValidate']);
      return;
    }
    const depth = (state.resp && state.resp.meta && state.resp.meta.depth) || readDepth();
    if (await run('/api/wiring', { bom, constraints: state.constraints, depth }, ['stepWiring', 'stepValidate'])) toast(t('replanned'));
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
      run(`/api/plan/${encodeURIComponent(state.pending.thread_id)}/resume`, { spec }, ['stepResearch', 'stepParts', 'stepWiring', 'stepValidate']);
    });
    $('#review-cancel').addEventListener('click', closeReview);
    $('#lang-en').addEventListener('click', () => setLang('en'));
    $('#lang-tr').addEventListener('click', () => setLang('tr'));
    $('.tabs').addEventListener('click', ev => { const b = ev.target.closest('[data-tab]'); if (b) showTab(b.dataset.tab); });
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
      if (b.dataset.remove) state.removed.add(b.dataset.remove);
      else if (b.dataset.swap) state.swaps[b.dataset.swap] = b.dataset.to;
      else if (b.dataset.restore) { state.removed.delete(b.dataset.restore); delete state.swaps[b.dataset.restore]; }
      else if (b.id === 'reset-edits') { state.removed.clear(); state.swaps = {}; }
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
