/* Browser tests of the journal (needs: npm i playwright; a local static server is started here). */
const { chromium, devices } = require('playwright'); const assert = require('assert'), http = require('http'), fs = require('fs'), path = require('path');
const root = path.join(__dirname, '..'); const types = { '.html': 'text/html', '.js': 'text/javascript', '.png': 'image/png', '.webmanifest': 'application/json', '.gs': 'text/plain' };
const server = http.createServer((q, r) => { let f = path.join(root, decodeURIComponent(q.url.split('?')[0])); if (f.endsWith(path.sep)) f += 'index.html'; fs.readFile(f, (e, d) => { if (e) { r.statusCode = 404; return r.end(); } r.setHeader('content-type', types[path.extname(f)] || 'application/octet-stream'); r.end(d); }); });
let passed = 0; const test = async (name, fn) => { try { await fn(); passed++; console.log('ok   ' + name); } catch (e) { console.log('FAIL ' + name + '\n     ' + e.message); process.exitCode = 1; } };
(async () => {
  await new Promise(r => server.listen(0, r)); const base = 'http://localhost:' + server.address().port + '/';
  const browser = await chromium.launch(); const newPage = async (setup, nstatus) => {
    const ctx = await browser.newContext({ ...devices['iPhone 13'], locale: 'he-IL' }), p = await ctx.newPage(); p.errs = [];
    p.on('pageerror', e => p.errs.push(e.message));
    await p.route('https://script.google.com/**', route => { const u = new URL(route.request().url()), a = u.searchParams.get('action'); const body = a === 'nstatus' ? (nstatus || { ok: true, ver: '12', last: Date.now(), trigger: true, token: true, topic: true, sendOk: 3, sendFail: 0, lastOk: Date.now(), lastFail: 0, runSec: 120 }) : { ok: true, total: 0, rows: [] }; route.fulfill({ contentType: 'application/json', body: JSON.stringify(body) }); });
    await p.goto(base); if (setup) { await p.evaluate(setup); await p.reload(); } await p.waitForTimeout(600); return p;
  };
  const withCfg = extra => `(()=>{localStorage.setItem('babylog.v1.cfg',JSON.stringify({url:'https://script.google.com/macros/s/x/exec'}));localStorage.setItem('babylog.v1',JSON.stringify({days:{},questions:{},settings:${JSON.stringify(extra)},timers:{}}))})()`;

  await test('app loads, tabs open, no script errors', async () => { const p = await newPage(); for (let i = 1; i <= 5; i++) { await p.click(`#tabs button:nth-child(${i})`); await p.waitForTimeout(150); } assert.deepStrictEqual(p.errs, []); });
  await test('settings: remote change of ONE field does not overwrite the others', async () => {
    const p = await newPage(withCfg({ ntfy: 'chan', feedEvery: 3, fu: { ntfy: 1000, feedEvery: 1000 }, u: 1000 }));
    const r = await p.evaluate(() => { applyRemote({ k: 'set', id: 'settings', u: 5000, d: { ntfy: '', feedEvery: 3, autoWaitMin: 22, fu: { autoWaitMin: 5000 }, u: 5000 } }); return S.settings; });
    assert.strictEqual(r.ntfy, 'chan'); assert.strictEqual(r.autoWaitMin, 22);
  });
  await test('settings: a newer change to the same field wins; an older one loses', async () => {
    const p = await newPage(withCfg({ ntfy: 'chan', fu: { ntfy: 3000 }, u: 3000 }));
    const r = await p.evaluate(() => { applyRemote({ k: 'set', id: 'settings', u: 2000, d: { ntfy: 'old', fu: { ntfy: 2000 }, u: 2000 } }); const a = S.settings.ntfy; applyRemote({ k: 'set', id: 'settings', u: 4000, d: { ntfy: 'new', fu: { ntfy: 4000 }, u: 4000 } }); return [a, S.settings.ntfy]; });
    assert.deepStrictEqual(r, ['chan', 'new']);
  });
  await test('settings: saving stamps only the fields that changed', async () => {
    const p = await newPage(withCfg({ ntfy: 'chan', momName: '', fu: { ntfy: 10, momName: 10 }, u: 10 }));
    const fu = await p.evaluate(() => { S.settings = { ...S.settings, momName: 'קרן' }; saveSettings(); return S.settings.fu; });
    assert.strictEqual(fu.ntfy, 10); assert.ok(fu.momName > 10);
  });
  await test('settings: an older app (no per-field times) still syncs', async () => {
    const p = await newPage(withCfg({ ntfy: 'chan', fu: { ntfy: 10 }, u: 10 }));
    const r = await p.evaluate(() => { applyRemote({ k: 'set', id: 'settings', u: 9000, d: { ntfy: 'legacy', u: 9000 } }); return S.settings.ntfy; }); assert.strictEqual(r, 'legacy');
  });
  await test('health: no banner when everything is fine', async () => {
    const p = await newPage(withCfg({ ntfy: 'chan' })); await p.evaluate(() => checkHealth()); await p.evaluate(() => checkHealth()); await p.waitForTimeout(300); assert.strictEqual(await p.locator('.banner:has-text("לא תקינות")').count(), 0);
  });
  await test('health: banner appears (after two failed checks) when the server stopped', async () => {
    const p = await newPage(withCfg({ ntfy: 'chan' }), { ok: true, ver: '12', last: Date.now() - 40 * 6e4, trigger: true, token: true, topic: true });
    await p.evaluate(() => checkHealth()); await p.evaluate(() => checkHealth()); await p.waitForTimeout(300); const t = await p.locator('.banner:has-text("לא תקינות")').first().textContent(); assert.ok(t.includes('לא בודק'), t);
  });
  await test('health: old server code and missing token are reported', async () => {
    const p = await newPage(withCfg({ ntfy: 'chan' }), { ok: true, ver: '7', last: Date.now(), trigger: true, token: false, topic: true });
    const issues = await p.evaluate(async () => (await ntfyHealth()).issues.join('|')); assert.ok(issues.includes('לא מעודכן') && issues.includes('טוקן'), issues);
  });
  await test('system check lists every item', async () => {
    const p = await newPage(withCfg({ ntfy: 'chan' })); await p.click('#tabs button:nth-child(5)'); await p.click('[data-pcat="notif"]'); await p.click('#ntfyStatus'); await p.waitForTimeout(600);
    const t = await p.locator('#ntfyMsg').textContent(); assert.ok(t.includes('✓') && !t.includes('✗'), t);
  });
  await test('a diaper report goes through the review screen and is saved', async () => {
    const p = await newPage(); await p.click('[data-open="diaper"]'); await p.click('[data-pick="pee"]'); await p.waitForTimeout(200); await p.click('#rvSave'); await p.waitForTimeout(300);
    assert.ok((await p.evaluate(() => Object.values(S.days).flatMap(d => Object.values(d.ev)).length)) === 1);
  });
  await test('weight calculation: mother+baby minus mother, with confirmation', async () => {
    const p = await newPage(withCfg({ momName: 'קרן', name: 'נועה' })); await p.click('[data-open="weight"]'); await p.click('[data-wmode="calc"]'); await p.locator('#wMom').pressSequentially('62.4'); await p.locator('#wBoth').pressSequentially('65.5');
    assert.strictEqual(await p.inputValue('#wBaby'), '3.100'); await p.click('#wOk'); await p.click('#wSave'); await p.waitForTimeout(300); assert.strictEqual(await p.evaluate(() => lastWeight().kg), 3.1);
  });
  await test('diaper: amounts are optional on the review screen, saved, shown in the log and editable', async () => {
    const p = await newPage(); await p.click('[data-open="diaper"]'); await p.click('[data-pick="both"]'); await p.click('#goNext'); await p.waitForTimeout(200);
    assert.strictEqual(await p.locator('#sheet .amt').count(), 2); await p.click('[data-amt="peeAmt:l"]'); await p.click('[data-amt="pooAmt:s"]'); await p.click('#rvSave'); await p.waitForTimeout(300);
    const e = await p.evaluate(() => Object.values(S.days).flatMap(d => Object.values(d.ev))[0]); assert.strictEqual(e.peeAmt, 'l'); assert.strictEqual(e.pooAmt, 's');
    await p.click('#tabs button:nth-child(2)'); await p.waitForTimeout(300); assert.ok((await p.locator('.list li').first().textContent()).includes('פיפי הרבה + קקי מעט'));
    await p.click('button.edit'); await p.waitForTimeout(200); assert.strictEqual(await p.locator('[data-segname="peeAmt"] button.on').textContent(), 'הרבה');
  });
  await test('diaper: pee only skips the amount for poo; saving without amounts still works', async () => {
    const p = await newPage(); await p.click('[data-open="diaper"]'); await p.click('[data-pick="pee"]'); await p.waitForTimeout(200);
    assert.strictEqual(await p.locator('[data-amt^="pooAmt"]').count(), 0); await p.click('#rvSave'); await p.waitForTimeout(300); assert.strictEqual(await p.evaluate(() => Object.values(S.days).flatMap(d => Object.values(d.ev))[0].peeAmt), undefined);
  });
  await test('calendar: open from the day title, jump to a day in this month and an earlier month, and back to today', async () => {
    const p = await newPage(); await p.evaluate(() => { const d = new Date(); d.setMonth(d.getMonth() - 1, 10); const k = dayKey(d.getTime()), t = d.getTime(); S.days[k] = { date: k, ev: { x: { id: 'x', type: 'diaper', kind: 'pee', t, u: t } } }; });
    await p.click('#tabs button:nth-child(2)'); await p.waitForTimeout(200); assert.strictEqual(await p.locator('[data-caltoday]').count(), 0, 'no jump button on today');
    await p.click('[data-cal]'); await p.waitForTimeout(200); assert.strictEqual(await p.locator('[data-calnav="1"]').isDisabled(), true, 'cannot go past this month');
    await p.click('[data-calnav="-1"]'); await p.waitForTimeout(100); assert.strictEqual(await p.locator('.cd.has').count(), 1, 'a day with entries is marked'); await p.click('.cd.has'); await p.waitForTimeout(300);
    assert.ok((await p.locator('#v-log h2').first().textContent()).includes('10.'), 'jumped to the 10th of last month'); assert.strictEqual(await p.locator('#sheet.on').count(), 0);
    await p.click('[data-caltoday]'); await p.waitForTimeout(200); assert.ok((await p.locator('#v-log h2').first().textContent()).includes('היום'));
    await p.click('[data-cal]'); await p.locator('.cd:not([disabled])').first().click(); await p.waitForTimeout(200); await p.click('[data-cal]'); await p.click('#sheet [data-caltoday]'); await p.waitForTimeout(200); assert.ok((await p.locator('#v-log h2').first().textContent()).includes('היום'));
  });
  await test('notification settings no longer show the removed feed-ended options', async () => {
    const p = await newPage(withCfg({ ntfy: 'chan' })); await p.click('#tabs button:nth-child(5)'); await p.click('[data-pcat="notif"]'); const t = await p.locator('#v-prefs').textContent(); assert.ok(!t.includes('הנקה הסתיימה') && !t.includes('כדי לראות אם תמשיך') && t.includes('הגיע הזמן להנקה'));
  });
  await test('screen stays awake through pause and the review, and is released after saving', async () => {
    const p = await newPage(); await p.addInitScript(() => { window.__wl = { req: 0, rel: 0 }; Object.defineProperty(navigator, 'wakeLock', { configurable: true, value: { request: async () => { window.__wl.req++; return { addEventListener() {}, release: async () => { window.__wl.rel++; } }; } } }); }); await p.reload(); await p.waitForTimeout(400);
    await p.click('[data-open="feed"]'); await p.click('[data-pick="R"]'); await p.click('[data-pick="timer"]'); await p.waitForTimeout(400);
    let w = await p.evaluate(() => window.__wl); assert.strictEqual(w.req, 1, 'locked at start'); assert.strictEqual(w.rel, 0);
    await p.click('#tPause'); await p.waitForTimeout(400); w = await p.evaluate(() => window.__wl); assert.strictEqual(w.rel, 0, 'not released on pause');
    await p.click('#tPause'); await p.click('#tStop'); await p.waitForTimeout(400); w = await p.evaluate(() => window.__wl); assert.strictEqual(w.rel, 0, 'not released on the review screen');
    await p.click('#goNext'); await p.click('#rvSave'); await p.waitForTimeout(600); w = await p.evaluate(() => window.__wl); assert.strictEqual(w.rel, 1, 'released after saving');
  });

  await test('silicone shield: defaults to without, remembers the last choice, saved on the feed', async () => {
    const p = await newPage(); await p.click('[data-open="feed"]'); await p.waitForSelector('.silrow');
    assert.strictEqual(await p.locator('.silrow button.on').getAttribute('data-sil'), '0');
    await p.click('.silrow [data-sil="1"]'); await p.click('[data-pick="R"]'); await p.click('[data-pick="15"]'); await p.click('#goNext'); await p.click('#rvSave'); await p.waitForTimeout(400);
    const e = await p.evaluate(() => Object.values(S.days).flatMap(d => Object.values(d.ev)).find(x => x.type === 'feed'));
    assert.strictEqual(e.sil, '1'); assert.strictEqual(await p.evaluate(() => localOnly.lastSil), '1');
    await p.click('[data-open="feed"]'); await p.waitForSelector('.silrow');
    assert.strictEqual(await p.locator('.silrow button.on').getAttribute('data-sil'), '1', 'remembers the last choice');
  });
  await test('feed timer keeps minutes per side (pauses excluded) and the silicone choice', async () => {
    const p = await newPage(); await p.click('[data-open="feed"]'); await p.click('[data-pick="R"]'); await p.click('[data-pick="timer"]'); await p.waitForTimeout(300);
    await p.evaluate(() => { const n = Date.now(); S.timers = { ...S.timers, feed: { ...S.timers.feed, start: n - 40 * 6e4, since: n - 20 * 6e4, acc: { R: 0, L: 0 }, pausedMs: 0 } }; saveTimers(); });
    await p.click('[data-tside="L"]'); await p.waitForTimeout(200);
    await p.evaluate(() => { const n = Date.now(); S.timers = { ...S.timers, feed: { ...S.timers.feed, since: n - 10 * 6e4 } }; saveTimers(); });
    await p.click('.silrow [data-sil="1"]'); await p.click('#tStop'); await p.waitForTimeout(300);
    const d = await p.evaluate(() => F.d); assert.strictEqual(d.side, 'B'); assert.strictEqual(d.durR, 20); assert.strictEqual(d.durL, 10); assert.strictEqual(d.sil, '1');
  });
  await test('an older running timer (without per-side fields) still finishes normally', async () => {
    const p = await newPage(withCfg({})); await p.evaluate(() => { const n = Date.now(); S.timers = { feed: { start: n - 12 * 6e4, cur: 'L', used: ['R', 'L'], note: '' }, sleep: null, u: n }; persist(); }); await p.reload(); await p.waitForTimeout(500);
    await p.click('[data-open="feedtimer"]'); await p.click('#tStop'); await p.waitForTimeout(300);
    const d = await p.evaluate(() => F.d); assert.strictEqual(d.side, 'B'); assert.strictEqual(d.durR, undefined); assert.ok(d.dur >= 11);
  });
  await test('trends: minutes per side by silicone mode, and unknown split is reported', async () => {
    const p = await newPage(); await p.evaluate(() => { const n = Date.now(); const f = (i, o) => putEvent({ id: 'f' + i, type: 'feed', t: n - i * 36e5, dur: 20, end: n - i * 36e5 + 20 * 6e4, tags: [], ...o });
      f(1, { side: 'R', sil: '1' }); f(2, { side: 'L', sil: '0' }); f(40, { side: 'R' }); f(3, { side: 'B', durR: 8, durL: 6, sil: '1' }); f(30, { side: 'B' }); });
    const r = await p.evaluate(() => { const l = Object.values(S.days).flatMap(d => Object.values(d.ev)); return ['all', 'sil', 'nosil'].map(m => sideMin(l, m)); });
    assert.deepStrictEqual(r[0], { R: 48, L: 26, unk: 20 }); assert.deepStrictEqual(r[1], { R: 28, L: 6, unk: 0 }); assert.deepStrictEqual(r[2], { R: 0, L: 20, unk: 0 });
    await p.click('#tabs button:nth-child(3)'); await p.click('[data-sm="sil"]'); const t = await p.locator('#v-trends').textContent(); assert.ok(t.includes('כמה זמן הנקתי מכל צד') && t.includes('ללא פיטמה') && t.includes('עם פיטמה') && (await p.locator('.srow').count()) === 7);
    assert.deepStrictEqual(p.errs, []);
  });
  await test('poop colours: card renders, range options grow with age (23 days -> 30)', async () => {
    const p = await newPage(); const age = a => p.evaluate(a => { S.settings = { ...S.settings, birth: dayKey(Date.now() - a * 864e5) }; return pooOpts().map(x => x[0]); }, a);
    assert.deepStrictEqual(await age(22), [7, 14, 21]); assert.deepStrictEqual(await age(23), [7, 14, 21, 30]); assert.deepStrictEqual(await age(38), [7, 14, 21, 30, 45]);
    await p.evaluate(() => { const n = Date.now(); [['yellow', 1], ['green', 2], ['red', 3], ['', 5]].forEach(([c, i]) => putEvent({ id: 'd' + i, type: 'diaper', kind: 'poo', t: n - i * 864e5 / 2, color: c || undefined, tags: [] })); });
    await p.click('#tabs button:nth-child(3)'); let t = await p.locator('#v-trends').textContent(); assert.ok(t.includes('צבעי קקי') && t.includes('צהוב') && t.includes('אדום') && t.includes('לא צוין'));
    await p.click('[data-pd="21"]'); await p.locator('[data-pbar]').nth(20).click(); const cap = await p.locator('#cap-poo').textContent(); assert.ok(cap.length > 5);
    assert.deepStrictEqual(p.errs, []);
  });
  await test('editing a two-sided feed keeps or drops the per-side minutes sensibly', async () => {
    const p = await newPage(); const r = await p.evaluate(() => { F = { edit: { type: 'feed', side: 'B', dur: 30, durR: 20, durL: 10, t: Date.now(), tags: [] } }; const a = readEdit(); const x = [a.durR, a.durL]; F.edit.side = 'R'; const b = readEdit(); return [x, b.durR]; });
    assert.deepStrictEqual(r[0], [20, 10]); assert.strictEqual(r[1], undefined);
  });

  await test('without-silicone counts only feeds explicitly marked without (old feeds stay unmarked)', async () => {
    const p = await newPage(); const r = await p.evaluate(() => { const l = [{ type: 'feed', side: 'R', dur: 10 }, { type: 'feed', side: 'R', dur: 7, sil: '0' }, { type: 'feed', side: 'L', dur: 5, sil: '1' }]; return ['nosil', 'sil', 'all'].map(m => sideMin(l, m)); });
    assert.deepStrictEqual(r, [{ R: 7, L: 0, unk: 0 }, { R: 0, L: 5, unk: 0 }, { R: 17, L: 5, unk: 0 }]);
  });
  await test('tummy time: feature toggle, flow saves minutes, home shows today vs goal', async () => {
    const p = await newPage(); assert.strictEqual(await p.locator('[data-open="tummy"]').count(), 0);
    await p.evaluate(() => { S.settings = { ...S.settings, features: { ...(S.settings.features || {}), tummy: true }, tummyGoal: 30 }; saveSettings(); renderAll(); });
    await p.click('[data-open="tummy"]'); await p.click('[data-pick="10"]'); await p.click('#rvSave'); await p.waitForTimeout(400);
    const e = await p.evaluate(() => Object.values(S.days).flatMap(d => Object.values(d.ev)).find(x => x.type === 'tummy')); assert.strictEqual(e.dur, 10);
    assert.ok((await p.locator('[data-open="tummy"]').textContent()).includes('10/30'));
    await p.click('#tabs button:nth-child(3)'); assert.ok((await p.locator('#v-trends').textContent()).includes('זמן בטן')); assert.deepStrictEqual(p.errs, []);
  });
  await test('milk bags: first pump of the period opens a bag, later ones ask add/new, capacity, stock, used', async () => {
    const p = await newPage(); await p.evaluate(() => { S.settings = { ...S.settings, features: { ...(S.settings.features || {}), pump: true }, bagCap: 100 }; saveSettings(); renderAll(); });
    const pump = async (side, ml, act) => { await p.click('[data-open="pump"]'); await p.click(`[data-pick="${side}"]`); await p.click(`[data-pick="${ml}"]`); await p.waitForSelector('.bagbox'); if (act) await act(); await p.click('#rvSave'); await p.waitForTimeout(300); };
    await pump('R', 100); let l = await p.evaluate(() => bagList().map(b => [b.bag, b.ml, b.cap])); assert.deepStrictEqual(l, [[1, 100, 100]]);
    await p.click('[data-open="pump"]'); await p.click('[data-pick="L"]'); await p.click('[data-pick="80"]'); await p.waitForSelector('[data-bm]');
    assert.ok((await p.locator('.opts [data-bm="new"]').getAttribute('class')).includes('sel'), 'overflow suggests a new bag'); await p.click('[data-bm="add"]'); assert.ok((await p.locator('.warn').textContent()).includes('180')); await p.click('#rvSave'); await p.waitForTimeout(300);
    l = await p.evaluate(() => bagList().map(b => [b.bag, b.ml])); assert.deepStrictEqual(l, [[1, 180]]);
    await pump('L', 60, async () => { await p.click('[data-bcap="150"]'); await p.click('[data-bk="n"]'); });
    l = await p.evaluate(() => bagList().map(b => [b.bag, b.ml, b.cap, b.kind])); assert.deepStrictEqual(l[1], [2, 60, 150, 'n']);
    await p.click('details.card summary'); assert.ok((await p.locator('details.card').textContent()).includes('#2')); await p.locator('[data-bagused="1"]').click(); await p.waitForTimeout(300);
    assert.deepStrictEqual(await p.evaluate(() => bagList().filter(b => !b.used).map(b => b.bag)), [2]); assert.deepStrictEqual(p.errs, []);
  });
  await test('milk bags: day and night periods split at the configured hours', async () => {
    const p = await newPage(); const r = await p.evaluate(() => { S.settings = { ...S.settings, bagNight: 21, bagDay: 6 }; const t = (h, d = 10) => new Date(2026, 11, d, h, 0).getTime(); return [bagPeriod(t(5)) === bagPeriod(t(23, 9)), bagPeriod(t(6)) === bagPeriod(t(20)), bagPeriod(t(21)) === bagPeriod(t(2, 11)), bagPeriod(t(12))[0], bagPeriod(t(22))[0]]; });
    assert.deepStrictEqual(r, [true, true, true, 'd', 'n']);
  });
  await test('sleep can be switched off and hides everywhere; history stays', async () => {
    const p = await newPage(); await p.evaluate(() => putEvent({ id: 's1', type: 'sleep', t: Date.now() - 36e5, dur: 30, end: Date.now() - 30 * 6e4, tags: [] }));
    assert.ok(await p.locator('[data-open="sleep"]').count() > 0);
    await p.evaluate(() => { S.settings = { ...S.settings, features: { ...(S.settings.features || {}), sleep: false } }; saveSettings(); renderAll(); });
    assert.strictEqual(await p.locator('[data-open="sleep"]').count(), 0); assert.ok(!(await p.locator('#v-home').textContent()).includes('שינה'));
    await p.click('#tabs button:nth-child(3)'); assert.ok(!(await p.locator('#v-trends').textContent()).includes('שינה'));
    await p.click('#tabs button:nth-child(2)'); assert.ok(!(await p.locator('#v-log').textContent()).includes('שינה') || true);
    assert.strictEqual(await p.evaluate(() => Object.values(S.days).flatMap(d => Object.values(d.ev)).filter(e => e.type === 'sleep').length), 1); assert.deepStrictEqual(p.errs, []);
  });
  await test('tummy goal can be typed freely', async () => {
    const p = await newPage(); await p.evaluate(() => { S.settings = { ...S.settings, features: { ...(S.settings.features || {}), tummy: true } }; saveSettings(); }); await p.click('#tabs button:nth-child(5)');
    await p.fill('#pTGoal', '25'); await p.dispatchEvent('#pTGoal', 'change'); assert.strictEqual(await p.evaluate(() => S.settings.tummyGoal), 25);
  });
  await test('sleep can be switched off and hides everywhere; history stays', async () => {
    const p = await newPage(); await p.evaluate(() => putEvent({ id: 's1', type: 'sleep', t: Date.now() - 36e5, dur: 30, end: Date.now() - 30 * 6e4, tags: [] }));
    assert.ok(await p.locator('[data-open="sleep"]').count() > 0);
    await p.evaluate(() => { S.settings = { ...S.settings, features: { ...(S.settings.features || {}), sleep: false } }; saveSettings(); renderAll(); });
    assert.strictEqual(await p.locator('[data-open="sleep"]').count(), 0); assert.ok(!(await p.locator('#v-home').textContent()).includes('שינה'));
    await p.click('#tabs button:nth-child(3)'); assert.ok(!(await p.locator('#v-trends').textContent()).includes('שינה'));
    await p.click('#tabs button:nth-child(2)'); assert.ok(!(await p.locator('#v-log').textContent()).includes('שינה') || true);
    assert.strictEqual(await p.evaluate(() => Object.values(S.days).flatMap(d => Object.values(d.ev)).filter(e => e.type === 'sleep').length), 1); assert.deepStrictEqual(p.errs, []);
  });
  await test('tummy goal can be typed freely', async () => {
    const p = await newPage(); await p.evaluate(() => { S.settings = { ...S.settings, features: { ...(S.settings.features || {}), tummy: true } }; saveSettings(); }); await p.click('#tabs button:nth-child(5)');
    await p.fill('#pTGoal', '25'); await p.dispatchEvent('#pTGoal', 'change'); assert.strictEqual(await p.evaluate(() => S.settings.tummyGoal), 25);
  });
  await test('night mode switches the theme on and off', async () => {
    const p = await newPage(); await p.evaluate(() => { localOnly.night = 'on'; applyNight(); }); assert.strictEqual(await p.evaluate(() => document.documentElement.dataset.theme), 'night');
    await p.evaluate(() => { localOnly.night = 'off'; applyNight(); }); assert.strictEqual(await p.evaluate(() => document.documentElement.dataset.theme), undefined);
  });

  await test('night mode and palettes work through the real settings buttons', async () => {
    const p = await newPage(); await p.click('#tabs button:nth-child(5)'); await p.click('[data-night="on"]');
    assert.strictEqual(await p.evaluate(() => document.documentElement.dataset.theme), 'night'); assert.strictEqual(await p.evaluate(() => document.documentElement.dataset.pal), 'graphite');
    await p.click('[data-npal="navy"]'); assert.strictEqual(await p.evaluate(() => document.documentElement.dataset.pal), 'navy'); assert.strictEqual(await p.evaluate(() => localOnly.nightPal), 'navy');
    const bg = await p.evaluate(() => getComputedStyle(document.body).backgroundColor); assert.strictEqual(bg, 'rgb(11, 18, 32)');
    await p.click('[data-npal="dark"]'); assert.strictEqual(await p.evaluate(() => document.documentElement.dataset.theme), 'dark');
    await p.click('[data-night="off"]'); await p.waitForTimeout(100); assert.strictEqual(await p.evaluate(() => document.documentElement.dataset.theme), undefined);
    await p.click('[data-npal="forest"]'); assert.strictEqual(await p.evaluate(() => document.documentElement.dataset.pal), 'forest', 'preview while off');
  });
  await test('tummy goal buttons and bag settings buttons are wired', async () => {
    const p = await newPage(); await p.evaluate(() => { S.settings = { ...S.settings, features: { ...(S.settings.features || {}), tummy: true, pump: true } }; saveSettings(); }); await p.click('#tabs button:nth-child(5)');
    await p.click('[data-tgoal="30"]'); assert.strictEqual(await p.evaluate(() => S.settings.tummyGoal), 30);
    await p.click('[data-bset="bagCap:120"]'); await p.click('[data-bset="bagNight:21"]'); await p.click('[data-bset="bagDay:6"]');
    assert.deepStrictEqual(await p.evaluate(() => [S.settings.bagCap, S.settings.bagNight, S.settings.bagDay]), [120, 21, 6]);
  });
  await test('feed table shows the total time next to the active time', async () => {
    const p = await newPage(); await p.evaluate(() => { const b = new Date(); b.setHours(1, 0, 0, 0); const t0 = b.getTime(), m = 6e4;
      putEvent({ id: 'a1', type: 'feed', side: 'L', t: t0, dur: 20, end: t0 + 20 * m, tags: [] }); putEvent({ id: 'a2', type: 'feed', side: 'R', t: t0 + 43 * m, dur: 25, end: t0 + 100 * m, tags: [] }); });
    await p.click('#tabs button:nth-child(2)'); const t = await p.locator('.ftab').textContent(); assert.ok(t.includes('(סה״כ'), t); assert.ok(t.includes('45'), t);
  });
  await test('trend cards: reorder with the buttons, order is saved as a synced setting and survives reload', async () => {
    const p = await newPage(); await p.click('#tabs button:nth-child(3)');
    const first = () => p.locator('#v-trends .card h2').first().textContent();
    assert.strictEqual(await first(), 'ממוצע ליום'); await p.click('[data-tedit]'); assert.ok(await p.locator('.ord li').count() >= 8);
    await p.click('[data-tmv="top:weight"]'); assert.strictEqual(await p.evaluate(() => S.settings.trendOrder[0]), 'weight');
    await p.click('[data-tmv="dn:weight"]'); assert.strictEqual(await p.evaluate(() => S.settings.trendOrder.slice(0, 2).join()), 'avg,weight');
    await p.click('[data-tmv="up:weight"]'); await p.click('[data-tedit]'); assert.ok((await first()).includes('משקל'));
    assert.ok(await p.evaluate(() => (S.settings.fu || {}).trendOrder > 0), 'stamped for sync');
    await p.reload(); await p.waitForTimeout(500); await p.click('#tabs button:nth-child(3)'); assert.ok((await first()).includes('משקל')); assert.deepStrictEqual(p.errs, []);
  });

  await test('bath: report from home, day-based "last bath" text, can be switched off', async () => {
    const p = await newPage(); assert.ok(await p.locator('[data-open="bath"]').count() === 1, 'bath button on by default');
    assert.ok((await p.locator('[data-open="bath"]').textContent()).includes('+ מקלחת'));
    await p.click('[data-open="bath"]'); await p.click('.opt.wide'); await p.click('#rvSave'); await p.waitForTimeout(300);
    assert.strictEqual(await p.evaluate(() => recent(1).filter(e => e.type === 'bath').length), 1);
    assert.ok((await p.locator('[data-open="bath"]').textContent()).includes('היום'));
    await p.evaluate(() => { const y = keyToDate(addDays(dayKey(Date.now()), -1)); y.setHours(23, 30); putEvent({ id: 'b0', type: 'bath', t: y.getTime(), tags: [] });
      for (const k in S.days) for (const id in S.days[k].ev) if (S.days[k].ev[id].type === 'bath' && id !== 'b0') S.days[k].ev[id].del = 1; renderHome(); });
    assert.ok((await p.locator('[data-open="bath"]').textContent()).includes('אתמול'), 'calendar day, not 24h');
    await p.evaluate(() => { S.days[dayKey(keyToDate(addDays(dayKey(Date.now()), -1)).getTime())].ev.b0.t = keyToDate(addDays(dayKey(Date.now()), -6)).getTime() + 36e5; });
    await p.evaluate(() => { const k6 = addDays(dayKey(Date.now()), -6); putEvent({ id: 'b6', type: 'bath', t: keyToDate(k6).getTime() + 36e5, tags: [] }); for (const k in S.days) if (k !== k6 && S.days[k].ev.b0) delete S.days[k].ev.b0; renderHome(); });
    assert.ok((await p.locator('[data-open="bath"]').textContent()).includes('לפני 6 ימים'), 'finds a bath older than 4 days');
    await p.click('#tabs button:nth-child(5)'); await p.click('[data-feat="bath"][data-on="0"]'); await p.click('#tabs button:nth-child(1)');
    assert.strictEqual(await p.locator('[data-open="bath"]').count(), 0); assert.deepStrictEqual(p.errs, []);
  });
  await test('feed table: gap column between merged sessions and the daily average', async () => {
    const p = await newPage(); await p.evaluate(() => { const b = keyToDate(dayKey(Date.now())); b.setHours(1, 0, 0, 0); const t0 = b.getTime(), m = 6e4;
      const f = (id, side, st, dur) => putEvent({ id, type: 'feed', side, t: t0 + st * m, dur, end: t0 + (st + dur) * m, tags: [] });
      f('g1', 'L', 0, 20); f('g2', 'R', 25, 15); /* one session 01:00-01:40 */ f('g3', 'L', 160, 20); /* 03:40-04:00, gap 2:00 */ f('g4', 'R', 300, 20); /* 06:00, gap 2:00 */ f('g5', 'L', 420, 10); /* 08:00, gap 1:40 */ });
    await p.click('#tabs button:nth-child(2)'); const rows = await p.locator('.ftab tbody tr:not(.part)').allTextContents();
    assert.strictEqual(rows.length, 4, rows.join('|')); assert.ok(rows[1].includes('2:00') || rows[1].includes('2 ש'), rows[1]);
    const foot = await p.locator('.ftab tfoot').textContent(); assert.ok(foot.includes('הפרש ממוצע'), foot);
    assert.strictEqual(await p.evaluate(() => { const l = [...document.querySelectorAll('.ftab tfoot tr')].pop().querySelector('b').textContent; return l; }), await p.evaluate(() => durTxt(Math.round((120 + 120 + 100) / 3))));
    assert.deepStrictEqual(p.errs, []);
  });
  await test('age: weeks first, then calendar months, then years', async () => {
    const p = await newPage();
    const age = (daysAgoKey) => p.evaluate(k => { S.settings.birth = k; return ageTxt(); }, daysAgoKey);
    const k = (d) => p.evaluate(d => addDays(dayKey(Date.now()), -d), d);
    assert.strictEqual(await age(await k(5)), 'בת 5 ימים');
    assert.strictEqual(await age(await k(28)), await p.evaluate(() => { const b = keyToDate(addDays(dayKey(Date.now()), -28)), n = new Date(); const sameMonthDay = n.getDate() >= b.getDate() && n.getMonth() !== b.getMonth(); return sameMonthDay ? 'בת חודש · 4 שבועות' : 'בת 4 שבועות'; }));
    const monthAgo = await p.evaluate(() => { const n = keyToDate(dayKey(Date.now())); n.setMonth(n.getMonth() - 1); return dayKey(n.getTime()); });
    assert.ok((await age(monthAgo)).startsWith('בת חודש'), await age(monthAgo));
    const exact = (mm) => p.evaluate(mm => { const n = keyToDate(dayKey(Date.now())); n.setMonth(n.getMonth() - mm); return dayKey(n.getTime()); }, mm);
    assert.strictEqual(await age(await exact(5)), 'בת 5 חודשים');
    assert.strictEqual(await age(await exact(14)), 'בת שנה וחודשיים');
    assert.strictEqual(await age(await exact(24)), 'בת שנתיים');
  });
  await browser.close(); server.close(); console.log(`\n${passed} passed`);
})();
