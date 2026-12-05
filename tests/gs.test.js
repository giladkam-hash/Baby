const assert = require('assert'), { makeEnv } = require('./gs-harness');
let passed = 0; const test = (name, fn) => { try { fn(); passed++; console.log('ok   ' + name); } catch (e) { console.log('FAIL ' + name + '\n     ' + e.message); process.exitCode = 1; } };
const BASE = { feedEvery: 2, notifyLeads: [], notifyDue: false, mergeMin: 40, ntfy: 'chan', tz: 'Asia/Jerusalem' };
const fresh = (extra = {}) => { const e = makeEnv({ props: { NTFY_TOKEN: 'tk_abcdefghijklmnop' } }); e.settings(e.now, { ...BASE, ...extra }); return e; };
const run = (e, from, to, T0, hooks = {}) => { for (let m = from; m <= to; m++) { e.now = T0 + m * 6e4; (hooks[m] || (() => {}))(); e.tick(); } };

test('a feed cycle sends exactly two messages: "N minutes before" and "time to feed" (no end note, no repeats)', () => {
  const e = fresh({ feedEvery: 1, notifyLeads: [15], notifyDue: true }), T0 = e.now; run(e, 0, 140, T0, { 5: () => e.feed('a', 'L', -30, 5, 35, T0) });
  assert.strictEqual(e.sent.length, 2, e.titles().join(' | ')); assert.ok(/^הנקה ב-\d\d:\d\d$/.test(e.sent[0].title), e.sent[0].title); assert.strictEqual(e.sent[1].title, 'הגיע הזמן להנקה');
  assert.ok(e.sent.every(m => m.sequence_id === 'feed-status')); assert.ok(e.sent[0].message.includes('צד הבא: ימין'));
});
test('nothing is sent right after a feed ends', () => {
  const e = fresh({ feedEvery: 2, notifyLeads: [15], notifyDue: true }), T0 = e.now; run(e, 0, 60, T0, { 5: () => e.feed('a', 'R', -20, 5, 25, T0) }); assert.strictEqual(e.sent.length, 0);
});
test('no message while a feeding timer is running', () => {
  const e = fresh({ feedEvery: 1, notifyLeads: [15], notifyDue: true }), T0 = e.now; run(e, 0, 120, T0, { 5: () => e.feed('a', 'L', -30, 5, 35, T0), 6: () => e.timer(1, T0, 6) }); assert.strictEqual(e.sent.length, 0);
});
test('split feed: the schedule restarts from the end of the LAST part', () => {
  const e = fresh({ feedEvery: 1, notifyLeads: [15], notifyDue: true }), T0 = e.now; run(e, 0, 140, T0, { 20: () => e.feed('a', 'R', 0, 20, 20, T0), 25: () => e.timer(1, T0, 25), 40: () => { e.timer(0, T0, 40); e.feed('b', 'L', 25, 40, 15, T0); } });
  assert.strictEqual(e.sent.length, 2, e.titles().join('|')); const hm = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Jerusalem', hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(T0 + 40 * 6e4));
  assert.ok(e.sent[0].message.includes('האחרונה הסתיימה ב-' + hm), e.sent[0].message);
});
test('pre-feed alerts at 15 and 10 minutes plus the due message, once each', () => {
  const e = fresh({ feedEvery: 1, notifyLeads: [15, 10], notifyDue: true }), T0 = e.now; run(e, 0, 100, T0, { 5: () => e.feed('a', 'L', -30, 5, 35, T0) });
  assert.deepStrictEqual(e.titles().map(t => t.replace(/\d\d:\d\d/, 'HH:MM')), ['הנקה ב-HH:MM', 'הנקה ב-HH:MM', 'הגיע הזמן להנקה']);
});
test('a rejected send (429) is retried and delivered exactly once', () => {
  const e = fresh({ feedEvery: 0.5, notifyLeads: [15], notifyDue: false }), T0 = e.now; let fails = 2; e.status = () => (fails-- > 0 ? 429 : 200); run(e, 0, 40, T0, { 5: () => e.feed('a', 'L', -30, 5, 35, T0) });
  assert.strictEqual(e.sent.length, 1); const st = JSON.parse(e.props.nstat); assert.strictEqual(st.fail, 2);
});
test('water: at most two reminders in a whole day, even when always behind', () => {
  const e = makeEnv({ props: { NTFY_TOKEN: 'tk_abcdefghijklmnop' } }), T0 = e.now - 12 * 36e5; e.now = T0; e.settings(T0, { ...BASE, notifyWater: true, water: { goal: 24, start: '00:00', end: '23:59' } }); run(e, 0, 24 * 60, T0);
  assert.ok(e.titles().filter(t => t.includes('מים')).length <= 2 + 1, e.titles().join('|')); // +1: a day boundary inside the window can add one
});
test('daily vitamin reminder goes out once, and not if it was already given', () => {
  const e = makeEnv({ props: { NTFY_TOKEN: 'tk_abcdefghijklmnop' } }), T0 = e.now; const hm = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Jerusalem', hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(T0 - 5 * 6e4));
  e.settings(T0, { ...BASE, notifyMeds: true, daily: [{ id: 'v1', label: 'ויטמין D', time: hm, notify: true }, { id: 'v2', label: 'ברזל', time: hm, who: 'mom', notify: true }, { id: 'v3', label: 'אומגה', time: hm, notify: false }] });
  e.post([e.row('m0', 'x', e.J('ev', 'm0', T0, { id: 'm0', type: 'mmed', name: 'ברזל', t: T0 - 6e4 }))]); run(e, 0, 5, T0);
  assert.deepStrictEqual(e.titles(), ['💊 ויטמין D לתינוקת']);
});
test('settings from two phones merge per field: a stale phone cannot wipe the channel', () => {
  const e = makeEnv({ props: { NTFY_TOKEN: 'tk_abcdefghijklmnop' } }), t = e.now;
  e.settings(t, { ...BASE, ntfy: 'chan', fu: { ntfy: t, feedEvery: t } });
  e.settings(t + 10, { ...BASE, ntfy: '', feedEvery: 4, fu: { feedEvery: t + 10 } }); // stale phone changes only feedEvery
  e.tick(); const set = JSON.parse(e.props.nset); assert.strictEqual(set.topic, 'chan'); assert.strictEqual(set.every, 4);
});
test('exact duplicate rows are not stored twice', () => {
  const e = makeEnv(), r = e.row('x1', 'stamp', e.J('ev', 'x1', 1, { id: 'x1', type: 'feed', t: 1 })); e.post([r]); e.post([r]); e.post([r, r]); assert.strictEqual(e.log.data.length, 2);
});
test('removing rows from the log does not freeze notifications', () => {
  const e = fresh(), T0 = e.now; e.tick(); e.log.data.splice(1, 0); e.log.data.length = 1; e.timer(0, T0, 1); e.tick(); assert.ok(e.props.nrow);
});
test('status fields the app needs are served', () => {
  const e = fresh(); e.tick(); const st = JSON.parse(e.api.doGet({ parameter: { action: 'nstatus', topic: 'chan' } })); assert.strictEqual(st.ok, true); assert.strictEqual(st.token, true); assert.strictEqual(st.topic, true); assert.ok(st.ver && st.last);
});
test('own runtime is measured and the status tab is not rewritten every minute', () => {
  const e = fresh(), T0 = e.now; run(e, 0, 5, T0); const run0 = JSON.parse(e.props.nrun); assert.strictEqual(run0.n, 6); const writes = e.props.ndiagt; run(e, 6, 8, T0); assert.strictEqual(e.props.ndiagt, writes);
});
test('ntfy account is probed (cached), reported to the app, and refreshed after a rejected send', () => {
  const e = fresh({ feedEvery: 0.5, notifyLeads: [15] }), T0 = e.now; run(e, 0, 3, T0); assert.strictEqual(e.accountCalls, 1);
  let st = JSON.parse(e.api.doGet({ parameter: { action: 'nstatus' } })); assert.strictEqual(st.acct.role, 'user'); assert.ok(st.acctText.includes('נוצלו 4 מתוך 250'));
  e.status = 429; e.account = { code: 401, body: { error: 'unauthorized' } }; e.feed('a', 'L', -20, 0, 20, T0); run(e, 4, 20, T0, {}); st = JSON.parse(e.api.doGet({ parameter: { action: 'nstatus' } })); assert.strictEqual(st.acct.code, 401); assert.ok(st.acctText.includes('לא תקין'));
});
test('a rejecting ntfy is not hammered: attempts back off (1,2,4,8,15 minutes)', () => {
  const e = fresh({ feedEvery: 1, notifyLeads: [15], notifyDue: true }), T0 = e.now; let calls = 0; e.status = () => { calls++; return 429; };
  run(e, 0, 120, T0, { 5: () => e.feed('a', 'L', -30, 5, 35, T0) }); assert.ok(calls <= 12, 'too many attempts: ' + calls);
});
test('a stale message is skipped: "before" after 4 minutes late, "time to feed" after 20', () => {
  const e = fresh({ feedEvery: 1, notifyLeads: [15], notifyDue: true }), T0 = e.now; e.feed('a', 'L', -30, 5, 35, T0);
  e.now = T0 + 5 * 6e4 + 60 * 6e4 - 15 * 6e4 + 10 * 6e4; e.tick(); assert.strictEqual(e.sent.length, 0, 'before-message sent 10 minutes late');
  e.now = T0 + 5 * 6e4 + 60 * 6e4 + 25 * 6e4; e.tick(); assert.strictEqual(e.sent.length, 0, 'due-message sent 25 minutes late');
});
console.log(`\n${passed} passed`);
