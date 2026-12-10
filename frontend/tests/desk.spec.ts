import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

// Both the one-shot run and the ask-first plan (the default) stream desk events.
const deskStream = /\/api\/(recommend\/stream|plan)\?format=desk$/;

/** Open the page and pass its landing page: the page always opens in English, so Turkish (the language
 *  most tests read) is chosen on the landing page first, then "Try the demo" until the panels are in. */
async function openDesk(page: import('@playwright/test').Page, url = '/', lang: 'tr' | 'en' = 'tr') {
  await page.goto(url);
  if (lang === 'tr') await page.locator('.lang-toggle').getByRole('button', { name: 'TR', exact: true }).click();
  await page.locator('.intro-cta').click();
  await expect(page.locator('html')).not.toHaveAttribute('data-intro', /./);
}

test('live monitor shows an in-flight agent while the scope animates without rerendering the desk', async ({ page }) => {
  const errors: string[] = []; page.on('pageerror', error => errors.push(error.message));
  const result = JSON.parse(fs.readFileSync('public/demo-events.json', 'utf8')).find((event: { type: string }) => event.type === 'done').data;
  await page.addInitScript(() => {
    const original = window.fetch.bind(window);
    window.fetch = async (input, options) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
      if (!url.includes('/api/recommend/stream') && !url.includes('/api/plan')) return original(input, options);
      const runtime = window as unknown as { deskTestEmit: (event: unknown) => void; deskTestClose: () => void };
      return new Response(new ReadableStream({ start(controller) {
        runtime.deskTestEmit = event => controller.enqueue(new TextEncoder().encode(`data: ${JSON.stringify(event)}\n\n`));
        runtime.deskTestClose = () => controller.close();
      } }), { headers: { 'Content-Type': 'text/event-stream' } });
    };
  });
  await openDesk(page);
  await expect(page.locator('#loading')).toHaveCount(0);
  const renders = await page.locator('#scene').getAttribute('data-render-count');
  // At 1440x900 the left panel covers the scope: it shows one still frame, so the blurred glass is not
  // redrawn 20 times a second. Without the panel over it, the wave moves.
  await expect(page.locator('#scopeFx')).toHaveAttribute('data-covered', 'true');
  const coveredFrames = await page.locator('#scopeFx').getAttribute('data-frame-count');
  await page.waitForTimeout(300);
  expect(await page.locator('#scopeFx').getAttribute('data-frame-count')).toBe(coveredFrames);
  await page.locator('#left').evaluate((el: HTMLElement) => { el.style.display = 'none'; });
  await expect(page.locator('#scopeFx')).toHaveAttribute('data-covered', 'false');
  const firstWave = await page.locator('#scopeFx').evaluate((canvas: HTMLCanvasElement) => canvas.toDataURL());
  await expect.poll(() => page.locator('#scopeFx').evaluate((canvas: HTMLCanvasElement) => canvas.toDataURL())).not.toBe(firstWave);
  expect(await page.locator('#scene').getAttribute('data-render-count')).toBe(renders);
  await page.evaluate(() => { Object.defineProperty(document, 'hidden', { value: true, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); });
  const pausedFrames = await page.locator('#scopeFx').getAttribute('data-frame-count');
  await page.waitForTimeout(250);
  expect(await page.locator('#scopeFx').getAttribute('data-frame-count')).toBe(pausedFrames);
  await page.evaluate(() => { Object.defineProperty(document, 'hidden', { value: false, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); });
  await expect.poll(() => page.locator('#scopeFx').getAttribute('data-frame-count')).not.toBe(pausedFrames);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.waitForTimeout(100);
  const reducedFrames = await page.locator('#scopeFx').getAttribute('data-frame-count');
  await page.waitForTimeout(250);
  expect(await page.locator('#scopeFx').getAttribute('data-frame-count')).toBe(reducedFrames);
  await page.locator('#left').evaluate((el: HTMLElement) => { el.style.display = ''; });
  await page.locator('#go').click();
  await page.evaluate(() => {
    const runtime = window as unknown as { deskTestEmit: (event: unknown) => void };
    runtime.deskTestEmit({ type: 'step', step: 'wiring', status: 'start' });
    runtime.deskTestEmit({ type: 'agent', node: 'wiring_designer', name: 'Kablolama planlayıcı', status: 'start' });
    runtime.deskTestEmit({ type: 'log', text: '[kablolama] Pin haritası hazırlanıyor…', level: 'info' });
  });
  await expect(page.locator('#fx')).toHaveAttribute('data-agent-name', 'Kablolama planlayıcı');
  await expect(page.locator('#fx')).toHaveAttribute('data-phase', 'planning_wiring');
  await expect.poll(async () => Number(await page.locator('#fx').getAttribute('data-agent-elapsed'))).toBeGreaterThanOrEqual(1);
  // The monitor's agent flow marks the working agent and counts a repair sent back to it.
  await expect(page.locator('#fx')).toHaveAttribute('data-flow-running', 'wiring_designer');
  await page.evaluate(() => (window as unknown as { deskTestEmit: (event: unknown) => void }).deskTestEmit({ type: 'log', level: 'warn', key: 'retry', step: 'wiring', node: 'wiring_designer', codes: ['PIN_CONFLICT'] }));
  await expect(page.locator('#fx')).toHaveAttribute('data-flow-retries', '1');
  await page.screenshot({ path: 'test-results/monitor-live.png' });
  await page.evaluate(result => {
    const runtime = window as unknown as { deskTestEmit: (event: unknown) => void; deskTestClose: () => void };
    runtime.deskTestEmit({ type: 'agent', node: 'wiring_designer', name: 'Kablolama planlayıcı', status: 'done' });
    runtime.deskTestEmit({ type: 'done', data: result }); runtime.deskTestClose();
  }, result);
  await expect(page.getByRole('dialog', { name: 'Proje çıktısı' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.locator('#fx')).toHaveAttribute('data-phase', 'ready');
  await expect(page.locator('#fx')).toHaveAttribute('data-flow-running', '');
  expect(errors).toEqual([]);
});

test('real mock stream drives the desk, report, schematic and PDF', async ({ page }) => {
  const errors: string[] = []; page.on('pageerror', error => errors.push(error.message));
  await openDesk(page);
  await expect(page.locator('#loading')).toHaveCount(0);
  await expect(page.locator('#go')).toBeEnabled();
  await page.screenshot({ path: 'test-results/desk-idle-1440.png' });
  const count = await page.locator('#scene').getAttribute('data-render-count');
  await page.waitForTimeout(1200);
  expect(await page.locator('#scene').getAttribute('data-render-count')).toBe(count);
  await page.getByRole('button', { name: 'Masaya gönder', exact: true }).click();
  await expect(page.getByRole('dialog', { name: 'Proje çıktısı' })).toBeVisible();
  await expect(page.locator('.a4').first()).toContainText('MAKER MASASI');
  await expect(page.locator('.a4').first()).toContainText('ESP32');
  await expect(page.locator('.a4').first().locator('.report-schematic-image')).toBeVisible();
  await expect(page.locator('.a4').first().locator('table')).toHaveCount(0);
  await expect(page.locator('.a4').nth(1)).toContainText('Parça listesi');
  await expect(page.locator('#pdfBtn')).toBeEnabled();
  await expect.poll(() => page.locator('.a4').count()).toBeGreaterThanOrEqual(1);
  expect(await page.locator('.report-body').evaluateAll(nodes => nodes.every(node => node.scrollHeight <= node.clientHeight + 1))).toBeTruthy();
  await page.screenshot({ path: 'test-results/report.png' });
  const downloadPromise = page.waitForEvent('download', { timeout: 60000 });
  await page.getByRole('button', { name: 'PDF olarak indir' }).click();
  const download = await downloadPromise; expect(download.suggestedFilename()).toMatch(/-cikti\.pdf$/);
  const pdfPath = await download.path(), pdf = fs.readFileSync(pdfPath!); expect(pdf.subarray(0, 4).toString()).toBe('%PDF');
  expect((pdf.toString('latin1').match(/\/Type\s*\/Page\b/g) ?? []).length).toBe(await page.locator('.a4').count());
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.locator('#openBtn')).toBeFocused();
  await page.getByRole('tab', { name: 'Şema', exact: true }).click();
  await expect(page.locator('.schematic-host svg')).toBeVisible();
  await page.getByRole('button', { name: 'Projelerim', exact: true }).click();
  await expect(page.locator('.project-list button')).toHaveCount(1);
  await page.keyboard.press('Escape');
  expect(errors).toEqual([]);
});

test('25+ connections paginate, preserve rows, and never stamp an invalid plan', async ({ page, request }) => {
  const response = await request.post('/api/recommend', { data: { description: 'A WiFi greenhouse with a soil sensor and water pump' } });
  const result = await response.json();
  const original = result.wiring.connections[0];
  result.wiring.connections = Array.from({ length: 40 }, (_, i) => ({ ...original, note: `Bağlantı ${i + 1}: Türkçe karakterler şğüçöı ve gerçek pin bilgileri.` }));
  result.validation.wiring.errors = [{ code: 'TEST_ERROR', level: 'error', message: 'Invalid wiring for report test', instance_ids: [] }];
  await page.route(deskStream, route => route.fulfill({ contentType: 'text/event-stream', body: `event: done\ndata: ${JSON.stringify({ type: 'done', data: result })}\n\n` }));
  await openDesk(page);
  await page.getByRole('button', { name: 'Masaya gönder', exact: true }).click();
  await expect(page.getByRole('dialog', { name: 'Proje çıktısı' })).toBeVisible();
  await expect.poll(() => page.locator('.a4').count()).toBeGreaterThan(1);
  await expect(page.locator('.stamp')).toHaveCount(0);
  const contents = await page.locator('.sheet-pages').innerText();
  expect(contents).toContain('Bağlantı 40:'); expect(contents).toContain('TEST_ERROR');
  expect(contents).toContain("datasheet'lerini kontrol edin");
  expect(await page.locator('.report-body').evaluateAll(nodes => nodes.every(node => node.scrollHeight <= node.clientHeight + 1))).toBeTruthy();
});

test('mobile + no WebGL stays usable, honors reduced motion and shows stream errors', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(type: string, ...args: unknown[]) {
      if (type.includes('webgl')) return null;
      return original.call(this, type as '2d', ...args as []) as never;
    } as typeof original;
  });
  let attempts = 0;
  await page.route(deskStream, route => { attempts++; return route.fulfill({ contentType: 'text/event-stream', body: 'event: error\ndata: {"type":"error","message":"Sunucu bağlantısı kesildi"}\n\n' }); });
  await openDesk(page);
  await expect(page.locator('#loading')).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Ne yapmak istiyorsun?' })).toBeVisible();
  await page.getByRole('button', { name: 'Masaya gönder', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Sunucu bağlantısı kesildi');
  await expect(page.locator('#go')).toBeEnabled();
  await page.locator('#go').click();
  await expect.poll(() => attempts).toBe(2);
  // No monitor on a phone: the agent steps stay in the left panel. The preview opens on request.
  await expect(page.locator('#left .steps')).toBeVisible();
  await expect(page.locator('#right')).toHaveClass(/closed/);
  await page.locator('#previewToggle').click();
  await expect(page.locator('#right .schematic-view')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  // The still's laptop and 3D printer screens carry words: the Turkish page shows the Turkish still.
  expect(await page.locator('.desk-background').evaluate(el => getComputedStyle(el).backgroundImage)).toContain('desk-fallback.tr.jpg');
  await page.screenshot({ path: 'test-results/mobile-no-webgl.png', fullPage: true });
});

test('the preview starts closed with the schematic first, 3D and PCB marked as coming soon', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await openDesk(page);
  await expect(page.locator('#loading')).toHaveCount(0, { timeout: 60000 });
  // The monitor shows the agents' progress on a desktop, so the left panel has no step list.
  await expect(page.locator('#left .steps')).toBeHidden();
  const toggle = page.getByRole('button', { name: 'Önizlemeyi aç' });
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await expect(page.locator('#preview-body')).toHaveCount(0);
  const tabs = page.getByRole('tablist', { name: 'Görünüm' }).getByRole('tab');
  await expect(tabs).toHaveText(['Şema', '3DYakında', 'PCBYakında']);
  await expect(page.locator('#tab-3d')).toHaveAttribute('aria-disabled', 'true');
  await page.locator('#tab-3d').click({ force: true });
  await expect(page.locator('#preview-body')).toHaveCount(0);
  await toggle.click();
  await expect(page.locator('#right .schematic-view')).toBeVisible();
  await page.getByRole('button', { name: 'Önizlemeyi kapat' }).click();
  await expect(page.locator('#preview-body')).toHaveCount(0);
  await expect(page.getByRole('tab', { name: 'Şema' })).toBeVisible();
  await page.getByRole('tab', { name: 'Şema' }).click();
  await expect(page.locator('#preview-body')).toBeVisible();
});

test('demo replays locally without a recommendation request', async ({ page }) => {
  let requests = 0; page.on('request', request => { if (/\/api\/(recommend|plan)/.test(request.url())) requests++; });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await openDesk(page, '/?demo=1');
  await page.getByRole('button', { name: 'Demoyu oynat', exact: true }).click();
  await expect(page.getByRole('dialog', { name: 'Proje çıktısı' })).toBeVisible();
  expect(requests).toBe(0);
});

test('five eval projects and an unknown part produce complete schematics', async ({ page, request }) => {
  await page.setViewportSize({ width: 960, height: 900 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const errors: string[] = []; page.on('pageerror', error => errors.push(error.message));
  const cases = JSON.parse(fs.readFileSync(path.resolve('../evals/cases.json'), 'utf8'));
  const ids = ['greenhouse_irrigation', 'door_motion_alarm', 'robot_araba_tr', 'led_effects', 'plant_monitor_pico'];
  let result: any;
  await page.route(deskStream, route => route.fulfill({ contentType: 'text/event-stream', body: `event: done\ndata: ${JSON.stringify({ type: 'done', data: result })}\n\n` }));
  await openDesk(page);
  await page.locator('#previewToggle').click();
  for (const id of ids) {
    const data = cases.find((entry: { id: string }) => entry.id === id);
    const response = await request.post('/api/recommend', { data: { description: data.description, constraints: data.constraints ?? {} } });
    expect(response.ok()).toBeTruthy(); result = await response.json();
    if (id === 'led_effects') result.bom.components.push({ id: 'future_unknown_module', instance_id: 'unknown', quantity: 1, role: 'Generic module fallback', name: 'Yeni modül' });
    await page.locator('#desc').fill(data.description);
    await page.locator('#go').click();
    await expect(page.getByRole('dialog', { name: 'Proje çıktısı' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.locator('#right')).toHaveAttribute('data-parts', String(result.bom.components.length));
    await expect(page.locator('#right')).toHaveAttribute('data-wires', String(result.wiring.connections.length + result.wiring.power_connections.length));
    await expect(page.locator('.schematic-host svg')).toBeVisible();
    await expect(page.locator('.schematic-view .preview-message')).toHaveCount(0);
  }
  expect(errors).toEqual([]);
});

test('desktop WebGL failure preserves the desk, live run and printable report', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(type: string, ...args: unknown[]) {
      if (type.includes('webgl')) return null;
      return original.call(this, type as '2d', ...args as []) as never;
    } as typeof original;
  });
  await openDesk(page);
  await expect(page.locator('.fallback-label')).toBeVisible();
  await expect(page.locator('#scene')).toBeHidden();
  // The monitor overlay is placed on the 2D still, so the agent flow still shows.
  await expect(page.locator('#fx')).toHaveAttribute('data-anchored', 'true');
  await page.locator('#go').click();
  await expect(page.getByRole('dialog', { name: 'Proje çıktısı' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.locator('#openBtn')).toBeFocused();
  await page.locator('#openBtn').click();
  await expect(page.getByRole('dialog', { name: 'Proje çıktısı' })).toBeVisible();
});

test('ask first: the spec writer\'s questions pause the plan and the answers resume it', async ({ page }) => {
  const errors: string[] = []; page.on('pageerror', error => errors.push(error.message));
  const bodies: { url: string; body: unknown }[] = [];
  page.on('request', request => { if (request.url().includes('/api/plan')) bodies.push({ url: request.url(), body: request.postDataJSON() }); });
  await openDesk(page);
  await expect(page.locator('#go')).toBeEnabled();
  // The offline spec writer asks how a keyboard should connect when the text does not say.
  await page.locator('#desc').fill('Bilgisayarım için 4 tuşlu bir makro klavye yapmak istiyorum, tuşlara basınca kısayol göndersin.');
  await page.locator('#go').click();
  const form = page.getByRole('form', { name: 'Başlamadan önce bir sorum var' });
  await expect(form).toBeVisible();
  await expect(page.locator('#pill')).toHaveAttribute('data-phase', 'asking');
  await expect(page.locator('#go')).toBeDisabled();
  await expect(page.locator('#answerGo')).toBeDisabled();
  await expect(page.locator('#answer-0')).toBeFocused();
  await page.screenshot({ path: 'test-results/ask-first.png' });
  await page.locator('#answer-0').fill('USB kablo ile');
  await page.locator('#answerGo').click();
  await expect(form).toHaveCount(0);
  await expect(page.getByRole('dialog', { name: 'Proje çıktısı' })).toBeVisible();
  expect(bodies[0].url).toContain('/api/plan?format=desk');
  expect(bodies[0].body).toMatchObject({ approve: ['spec'] });
  expect(bodies[1].url).toMatch(/\/api\/plan\/\w+\/resume\?format=desk$/);
  expect((bodies[1].body as { spec: { answers: { answer: string }[] } }).spec.answers[0].answer).toBe('USB kablo ile');
  await page.keyboard.press('Escape');
  await expect(page.locator('.activity li').filter({ hasText: 'Cevapların alındı' })).toHaveCount(1);
  expect(errors).toEqual([]);
});

test('ask first goes on by itself when the spec has no questions, and can be turned off', async ({ page }) => {
  const plans: string[] = []; page.on('request', request => { if (/\/api\/(plan|recommend)/.test(request.url())) plans.push(new URL(request.url()).pathname); });
  await openDesk(page);
  await page.locator('#go').click();
  await expect(page.getByRole('dialog', { name: 'Proje çıktısı' })).toBeVisible();
  expect(plans[0]).toBe('/api/plan'); expect(plans[1]).toMatch(/\/resume$/);
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Ayarlar' }).first().click();
  await page.locator('#ask-first').selectOption('skip');
  await page.keyboard.press('Escape');
  plans.length = 0;
  await page.locator('#go').click();
  await expect(page.getByRole('dialog', { name: 'Proje çıktısı' })).toBeVisible();
  expect(plans).toEqual(['/api/recommend/stream']);
});

const openSettings = async (page: import('@playwright/test').Page, name = 'Ayarlar') => {
  await page.locator('#orn').getByRole('button', { name }).click();
};

test('parts approval: the plan pauses with its parts, an edited list resumes it', async ({ page }) => {
  const errors: string[] = []; page.on('pageerror', error => errors.push(error.message));
  const bodies: { url: string; body: any }[] = [];
  page.on('request', request => { if (request.url().includes('/api/plan')) bodies.push({ url: request.url(), body: request.postDataJSON() }); });
  await openDesk(page);
  await openSettings(page);
  await page.locator('#approve-parts').selectOption('approve');
  await page.keyboard.press('Escape');
  await page.locator('#go').click();
  // The greenhouse spec has no questions: it goes on by itself and stops at the parts.
  const card = page.getByRole('group', { name: 'Parçalar onayını bekliyor' });
  await expect(card).toBeVisible();
  await expect(page.locator('#pill')).toHaveAttribute('data-phase', 'approving');
  await expect(page.locator('#right')).not.toHaveAttribute('data-parts', '0');
  expect(bodies[0].body.approve).toEqual(['spec', 'bom']);
  await page.locator('#approveOpen').click();
  const dialog = page.getByRole('dialog', { name: 'Parçaları onayla' });
  await expect(dialog).toBeVisible();
  const before = bodies.at(-1)!;
  await dialog.getByRole('button', { name: 'Çıkar' }).first().click();
  await expect(dialog.locator('tr.removed')).toHaveCount(1);
  await page.screenshot({ path: 'test-results/parts-approval.png' });
  await dialog.locator('#partsGo').click();
  await expect(page.getByRole('dialog', { name: 'Proje çıktısı' })).toBeVisible();
  const resume = bodies.at(-1)!;
  expect(resume).not.toBe(before);
  expect(resume.url).toMatch(/\/resume\?format=desk$/);
  const kept = resume.body.bom.components.length;
  await page.keyboard.press('Escape');
  await expect(page.locator('#right')).toHaveAttribute('data-parts', String(kept));
  await expect(page.locator('.activity li').filter({ hasText: 'Düzenlediğin liste onaylandı' })).toHaveCount(1);
  expect(errors).toEqual([]);
});

test('edit parts after a plan: swap or remove, then re-plan the wiring; learned parts can be checked', async ({ page, request }) => {
  const errors: string[] = []; page.on('pageerror', error => errors.push(error.message));
  const response = await request.post('/api/recommend', { data: { description: 'A WiFi greenhouse with a soil sensor and water pump' } });
  const result = await response.json();
  result.bom.components.push({ instance_id: 'drv1', id: 'learned_driver', quantity: 1, role: 'Motor driver', name: 'Learned driver', learned: true, verified: false, source_url: 'https://example.com/driver' });
  let verified: unknown = null;
  await page.route('**/api/learned/learned_driver/verify', async route => {
    verified = route.request().postDataJSON();
    await route.fulfill({ json: { id: 'learned_driver', name: 'Learned driver', category: 'driver', pins: [{ name: 'VCC', type: 'power' }], notes: [], source: { urls: ['https://example.com/driver'], verified: true } } });
  });
  await page.route(deskStream, route => route.fulfill({ contentType: 'text/event-stream', body: `event: done\ndata: ${JSON.stringify({ type: 'done', data: result })}\n\n` }));
  let wiringBody: any = null;
  page.on('request', r => { if (r.url().endsWith('/api/wiring')) wiringBody = r.postDataJSON(); });
  await openDesk(page);
  await page.locator('#go').click();
  await expect(page.getByRole('dialog', { name: 'Proje çıktısı' })).toBeVisible();
  // The report names what each agent did and marks the unchecked learned part.
  await expect(page.locator('.sheet-pages')).toContainText('5 · Ajanların yaptıkları');
  await expect(page.locator('.sheet-pages')).toContainText("web'den öğrenildi, kontrol edilmedi");
  await page.keyboard.press('Escape');
  await page.locator('#editParts').click();
  const dialog = page.getByRole('dialog', { name: 'Parça listesi' });
  await expect(dialog.locator('#partsGo')).toBeDisabled();
  await expect(dialog.locator('.learned')).toContainText('kontrol edilmedi');
  await dialog.getByRole('button', { name: 'Datasheet ile kontrol ettim' }).click();
  await expect(dialog.locator('.learned').first()).toContainText('kontrol edildi');
  expect(verified).toEqual({ verified: true });
  await dialog.locator('tr', { hasText: 'Learned driver' }).getByRole('button', { name: 'Çıkar' }).click();
  await dialog.locator('#partsGo').click();
  await expect(page.getByRole('dialog', { name: 'Proje çıktısı' })).toBeVisible();
  expect(wiringBody.bom.components.map((c: { id: string }) => c.id)).not.toContain('learned_driver');
  await expect(page.locator('.activity li').filter({ hasText: 'yeniden planlanıyor' })).toHaveCount(1);
  expect(errors).toEqual([]);
});

test('the page opens in English every time, behind a landing page, and the whole desk works in English', async ({ page }) => {
  const errors: string[] = []; page.on('pageerror', error => errors.push(error.message));
  // A Turkish browser that chose Turkish before still opens in English (user decision, 2026-12-10).
  await page.addInitScript(() => localStorage.setItem('ww-lang', 'tr'));
  await page.goto('/');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page.getByRole('heading', { name: 'Describe the idea. The desk wires it.' })).toBeVisible();
  await expect(page.locator('.intro-meta')).toContainText(/\d+ parts/);
  // The desk's panels wait behind the landing page, out of the tab order.
  await expect(page.locator('.stage')).toHaveAttribute('inert', '');
  await page.getByRole('button', { name: 'Try the demo' }).click();
  await expect(page.locator('html')).not.toHaveAttribute('data-intro', /./);
  await expect(page.locator('#intro')).toHaveCount(0);
  // The camera moved: drawn in 3D, or (software WebGL here) the kept desk view zoomed out.
  await expect(page.locator('#scene')).toHaveAttribute('data-flight', /^(3d|zoom)$/);
  await expect(page.locator('.stage')).not.toHaveAttribute('inert', '');
  // The terminal booted with what really loaded.
  await expect(page.locator('.activity li').first()).toHaveText('$ maker boot');
  await expect(page.locator('.activity li').filter({ hasText: /^catalog · \d+ parts, \d+ boards$/ })).toHaveCount(1);
  await expect(page.locator('.activity li').filter({ hasText: 'planner · offline (mock)' })).toHaveCount(1);
  await expect(page.locator('.activity li').filter({ hasText: /^desk · / })).toHaveCount(1);
  await expect(page.locator('.activity li').last()).toHaveText('✓ workshop ready');
  await expect(page.getByRole('heading', { name: 'What do you want to build?' })).toBeVisible();
  await expect(page.locator('#desc')).toHaveValue(/greenhouse/);
  await expect(page.locator('#pill')).toContainText('Workshop ready');
  await page.getByRole('button', { name: 'Send to the desk', exact: true }).click();
  // The mock run takes about 13 s on its own and longer when the machine is busy.
  await expect(page.getByRole('dialog', { name: 'Project output' })).toBeVisible({ timeout: 45000 });
  const report = page.locator('.sheet-pages');
  await expect(report).toContainText('1 · Parts list');
  await expect(report).toContainText('5 · What the agents did');
  await expect(report).toContainText('This output is for planning.');
  await expect(report).not.toContainText('Parça listesi');
  await page.screenshot({ path: 'test-results/report-en.png' });
  await page.keyboard.press('Escape');
  await expect(page.locator('.activity li').filter({ hasText: '[parts] Checks passed' })).toHaveCount(1);
  await expect(page.locator('.activity')).not.toContainText('Kontrol tamamlandı');
  await page.screenshot({ path: 'test-results/desk-en.png' });
  // Choosing Turkish works, and the next visit is English again, landing page first.
  await openSettings(page, 'Settings');
  await page.locator('#lang').selectOption('tr');
  await expect(page.getByRole('heading', { name: 'Atölye ayarları' })).toBeVisible();
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page.getByRole('button', { name: 'Try the demo' })).toBeVisible();
  expect(errors).toEqual([]);
});

test('failed generations and rate limits are worded in the page language, and the AI notice is shown', async ({ page }) => {
  let attempts = 0;
  await page.route(deskStream, route => {
    attempts++;
    return attempts === 1
      ? route.fulfill({ contentType: 'text/event-stream', body: 'event: error\ndata: {"type":"error","code":"generation_failed","message":"Generation failed. Try again in a moment."}\n\n' })
      : route.fulfill({ status: 429, contentType: 'application/json', body: '{"detail":"Too many requests: try again in a minute."}' });
  });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await openDesk(page);
  await expect(page.locator('#loading')).toHaveCount(0);
  await expect(page.locator('#left .notice')).toContainText('yapay zekâ modeli');
  await page.getByRole('button', { name: 'Masaya gönder', exact: true }).click();
  await expect(page.getByRole('alert')).toHaveText('Plan oluşturulamadı. Biraz sonra tekrar dene.');
  await page.locator('#go').click();
  await expect(page.getByRole('alert')).toHaveText('Kısa sürede çok fazla istek geldi. Bir dakika bekleyip tekrar dene.');
});
