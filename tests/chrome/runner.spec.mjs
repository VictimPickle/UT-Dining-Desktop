import { test, expect } from '@playwright/test';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { startPortal, rawFor } from './fake-portal.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const chromeDir = path.join(__dirname, '..', '..', 'chrome');

async function openNextWeek(page, portal) {
  await page.goto(portal.url + '/Reserves');
  await page.evaluate(() => window.getNextWeek());
  await page.waitForSelector('#mainTable .PhoneView');
  await page.addScriptTag({ path: path.join(chromeDir, 'timing.js') });
  await page.addScriptTag({ path: path.join(chromeDir, 'runner.js') });
}

async function waitIdle(page) {
  const deadline = Date.now() + 60000;
  while (Date.now() < deadline) {
    if (!(await page.evaluate(() => window.utLunchQueueV1.state().running))) return;
    await page.waitForTimeout(200);
  }
  throw new Error('runner did not stop within 60 s');
}

// The DataId[] values a single Index POST carried.
function dataIds(entry) {
  const out = [];
  for (const pair of entry.body.split('&')) {
    if (!pair.startsWith('DataId%5B%5D=')) continue;
    out.push(decodeURIComponent(pair.slice('DataId%5B%5D='.length)));
  }
  return out;
}

test('catalog lists five lunch days when the week is open', async ({ page }) => {
  const portal = await startPortal();
  portal.control({ open: true });
  try {
    await openNextWeek(page, portal);
    const cat = await page.evaluate(() => window.utLunchQueueV1.catalog());
    expect(cat.menu).toHaveLength(5);
    for (const row of cat.menu) {
      expect(row).toHaveLength(1);
      expect(row[0].reserved).toBe(false);
    }
  } finally {
    await portal.close();
  }
});

test('reserves the selected days', async ({ page }) => {
  const portal = await startPortal();
  portal.control({ open: true });
  try {
    await openNextWeek(page, portal);
    const cat = await page.evaluate(() => window.utLunchQueueV1.catalog());
    const targets = [0, 1, 2].map(d => ({ day: d, key: cat.menu[d][0].key }));
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t }), targets);
    await waitIdle(page);
    const reserved = await portal.reserved();
    expect(reserved.size).toBe(3);
    for (const d of [0, 1, 2]) expect(reserved.has(rawFor(d))).toBe(true);
    const done = await page.evaluate(() => window.utLunchQueueV1.state().done);
    expect(done).toHaveLength(3);
  } finally {
    await portal.close();
  }
});

test('retries after explicit failures', async ({ page }) => {
  const portal = await startPortal();
  portal.control({ open: true, failIndex: 2 });
  try {
    await openNextWeek(page, portal);
    const cat = await page.evaluate(() => window.utLunchQueueV1.catalog());
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t }), [{ day: 0, key: cat.menu[0][0].key }]);
    await waitIdle(page);
    expect((await portal.reserved()).has(rawFor(0))).toBe(true);
    const indexPosts = portal.log().filter(e => e.path === '/Reserves/Index');
    expect(indexPosts.length).toBeGreaterThanOrEqual(3);
  } finally {
    await portal.close();
  }
});

test('stops on login page', async ({ page }) => {
  const portal = await startPortal();
  portal.control({ open: true, indexStatus: 401 });
  try {
    await openNextWeek(page, portal);
    const cat = await page.evaluate(() => window.utLunchQueueV1.catalog());
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t }), [{ day: 0, key: cat.menu[0][0].key }]);
    await waitIdle(page);
    const st = await page.evaluate(() => window.utLunchQueueV1.state());
    expect(st.running).toBe(false);
    expect(st.note.length).toBeGreaterThan(0);
    expect((await portal.reserved()).has(rawFor(0))).toBe(false);
  } finally {
    await portal.close();
  }
});

test('waits for the week to open, then reserves every day with one request', async ({ page }) => {
  const portal = await startPortal();
  portal.control({ open: false });
  try {
    await openNextWeek(page, portal);
    // Week is closed, so the catalog has no boxes; key is undefined and the runner picks the only meal.
    const targets = [0, 1, 2, 3, 4].map(d => ({ day: d }));
    const startLogLen = portal.log().length;
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t }), targets);
    await page.waitForTimeout(3000);
    portal.control({ open: true });
    await waitIdle(page);
    const reserved = await portal.reserved();
    for (const d of [0, 1, 2, 3, 4]) expect(reserved.has(rawFor(d))).toBe(true);
    const indexPosts = portal.log().filter(e => e.path === '/Reserves/Index');
    expect(indexPosts.length).toBe(1);
    expect(dataIds(indexPosts[0]).length).toBe(5);
    // Only the runner's own polls (after start) must be spaced; the setup's getNextWeek is a one-off.
    const polls = portal.log().slice(startLogLen).filter(e => e.path === '/Reserves/GetNextReservePage');
    for (let i = 1; i < polls.length; i++) {
      expect(polls[i].t - polls[i - 1].t).toBeGreaterThanOrEqual(1000);
    }
  } finally {
    await portal.close();
  }
});

test('retries fast on a concurrency error', async ({ page }) => {
  const portal = await startPortal();
  portal.control({ open: true, failIndex: 3 });
  try {
    await openNextWeek(page, portal);
    const cat = await page.evaluate(() => window.utLunchQueueV1.catalog());
    const targets = [0, 1, 2, 3, 4].map(d => ({ day: d, key: cat.menu[d][0].key }));
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t }), targets);
    await waitIdle(page);
    const reserved = await portal.reserved();
    for (const d of [0, 1, 2, 3, 4]) expect(reserved.has(rawFor(d))).toBe(true);
    const log = portal.log();
    const indexPosts = log.filter(e => e.path === '/Reserves/Index');
    expect(indexPosts.length).toBe(4);
    for (let i = 1; i < indexPosts.length; i++) {
      expect(indexPosts[i].t - indexPosts[i - 1].t).toBeLessThan(2000);
    }
    // No poll POST may sit between two consecutive Index POSTs.
    const idx = log.map((e, i) => ({ e, i }));
    const indexIdx = idx.filter(x => x.e.path === '/Reserves/Index').map(x => x.i);
    for (let k = 1; k < indexIdx.length; k++) {
      for (let i = indexIdx[k - 1] + 1; i < indexIdx[k]; i++) {
        expect(log[i].path).not.toBe('/Reserves/GetNextReservePage');
        expect(log[i].path).not.toBe('/Reserves/GetCurrentReservePage');
      }
    }
  } finally {
    await portal.close();
  }
});

test('never has two requests in flight', async ({ page }) => {
  const portal = await startPortal();
  portal.control({ open: false, delayMs: 300, failIndex: 2 });
  try {
    await openNextWeek(page, portal);
    const targets = [0, 1, 2, 3, 4].map(d => ({ day: d }));
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t }), targets);
    await page.waitForTimeout(2000);
    portal.control({ open: true });
    await waitIdle(page);
    const posts = portal.log().filter(e => e.path.endsWith('/Reserves/Index') || e.path.endsWith('ReservePage'));
    for (let i = 1; i < posts.length; i++) {
      expect(posts[i].t).toBeGreaterThanOrEqual(posts[i - 1].end);
    }
  } finally {
    await portal.close();
  }
});

test('honours Retry-After on 429', async ({ page }) => {
  const portal = await startPortal();
  portal.control({ open: true, indexStatus: 429, retryAfter: 2 });
  try {
    await openNextWeek(page, portal);
    const cat = await page.evaluate(() => window.utLunchQueueV1.catalog());
    const targets = [0, 1, 2, 3, 4].map(d => ({ day: d, key: cat.menu[d][0].key }));
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t, minRateWait: 2000 }), targets);
    await waitIdle(page);
    const indexPosts = portal.log().filter(e => e.path === '/Reserves/Index');
    expect(indexPosts.length).toBeGreaterThanOrEqual(2);
    expect(indexPosts[1].t - indexPosts[0].t).toBeGreaterThanOrEqual(2000);
  } finally {
    await portal.close();
  }
});

test('stops on a balance error', async ({ page }) => {
  const portal = await startPortal();
  portal.control({ open: true, failIndex: 1, failMsg: 'اعتبار کافی نیست' });
  try {
    await openNextWeek(page, portal);
    const cat = await page.evaluate(() => window.utLunchQueueV1.catalog());
    const targets = [0, 1, 2, 3, 4].map(d => ({ day: d, key: cat.menu[d][0].key }));
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t }), targets);
    await waitIdle(page);
    const st = await page.evaluate(() => window.utLunchQueueV1.state());
    expect(st.running).toBe(false);
    const indexPosts = portal.log().filter(e => e.path === '/Reserves/Index');
    expect(indexPosts.length).toBe(1);
    expect((await portal.reserved()).size).toBe(0);
    expect(st.note).toContain('اعتبار کافی نیست');
  } finally {
    await portal.close();
  }
});

test('an uncertain submit is verified twice before resubmitting', async ({ page }) => {
  const portal = await startPortal();
  // The 500 reply still lands the write on the server, but the menu hides it for 5 s,
  // so a runner that resubmits right away would produce a second POST before it is visible.
  portal.control({ open: true, indexStatus: 500, reserveOnError: true, hideReservationsForMs: 5000 });
  try {
    await openNextWeek(page, portal);
    const cat = await page.evaluate(() => window.utLunchQueueV1.catalog());
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t }), [{ day: 0, key: cat.menu[0][0].key }]);
    await waitIdle(page);
    const indexPosts = portal.log().filter(e => e.path === '/Reserves/Index');
    expect(indexPosts.length).toBe(1);
    expect((await portal.reserved()).has(rawFor(0))).toBe(true);
    const done = await page.evaluate(() => window.utLunchQueueV1.state().done);
    expect(done).toContain('شنبه');
  } finally {
    await portal.close();
  }
});

test('an uncertain submit without a landed write is retried only after two checks', async ({ page }) => {
  const portal = await startPortal();
  portal.control({ open: true, indexStatus: 500, reserveOnError: false });
  try {
    await openNextWeek(page, portal);
    const cat = await page.evaluate(() => window.utLunchQueueV1.catalog());
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t }), [{ day: 0, key: cat.menu[0][0].key }]);
    await waitIdle(page);
    const indexPosts = portal.log().filter(e => e.path === '/Reserves/Index');
    expect(indexPosts.length).toBe(2);
    expect(indexPosts[1].t - indexPosts[0].end).toBeGreaterThanOrEqual(6000);
    expect((await portal.reserved()).has(rawFor(0))).toBe(true);
  } finally {
    await portal.close();
  }
});

test('recovers from early server errors while detecting the week', async ({ page }) => {
  const portal = await startPortal();
  portal.control({ open: true });
  try {
    await openNextWeek(page, portal);
    // Fail the runner's first two week-detection polls (setup's getNextWeek already happened).
    portal.control({ failPolls: 2 });
    const cat = await page.evaluate(() => window.utLunchQueueV1.catalog());
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t }), [{ day: 0, key: cat.menu[0][0].key }]);
    await waitIdle(page);
    expect((await portal.reserved()).has(rawFor(0))).toBe(true);
    const st = await page.evaluate(() => window.utLunchQueueV1.state());
    expect(st.note).toBe('تمام وعده‌های انتخاب‌شده تأیید شدند.');
  } finally {
    await portal.close();
  }
});

test('marks every day done when the menu already shows them reserved', async ({ page }) => {
  const portal = await startPortal();
  portal.control({ open: true });
  try {
    // Pre-reserve all five days through the fake's own Index endpoint, before the job starts.
    const body = new URLSearchParams();
    for (let d = 0; d < 5; d++) body.append('DataId[]', rawFor(d) + 'tfco1pco0options||diet:0');
    body.append('type', 'Index');
    body.append('personGroupId', '283');
    body.append('restId', '203');
    body.append('firstEWalletId', '1');
    const r = await fetch(portal.url + '/Reserves/Index', { method: 'POST', body });
    expect(r.status).toBe(200);
    expect((await portal.reserved()).size).toBe(5);
    await openNextWeek(page, portal);
    const targets = [0, 1, 2, 3, 4].map(d => ({ day: d }));
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t }), targets);
    await waitIdle(page);
    const st = await page.evaluate(() => window.utLunchQueueV1.state());
    expect(st.done).toHaveLength(5);
    // No submit was needed.
    expect(portal.log().filter(e => e.path === '/Reserves/Index').length).toBe(1);
  } finally {
    await portal.close();
  }
});

test('a partially landed uncertain write finishes the landed days', async ({ page }) => {
  const portal = await startPortal();
  // The 500 reply lands only day 0 (landOnly); day 1 lands later, when it becomes visible.
  portal.control({ open: true, indexStatus: 500, reserveOnError: true, landOnly: [0] });
  try {
    await openNextWeek(page, portal);
    const cat = await page.evaluate(() => window.utLunchQueueV1.catalog());
    const targets = [0, 1].map(d => ({ day: d, key: cat.menu[d][0].key }));
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t }), targets);
    // Let the first submit fail and the landed day become visible to the menu.
    await page.waitForTimeout(6000);
    portal.control({ landOnly: null });
    await waitIdle(page);
    const reserved = await portal.reserved();
    expect(reserved.has(rawFor(0))).toBe(true);
    expect(reserved.has(rawFor(1))).toBe(true);
    const done = await page.evaluate(() => window.utLunchQueueV1.state().done);
    expect(done).toContain('شنبه');
    expect(done).toContain('یکشنبه');
    const indexPosts = portal.log().filter(e => e.path === '/Reserves/Index');
    expect(indexPosts.length).toBeLessThanOrEqual(2);
  } finally {
    await portal.close();
  }
});

test('armed submit fires at the server opening time', async ({ page }, testInfo) => {
  testInfo.setTimeout(30000);
  const portal = await startPortal();
  // Server clock is 2 s ahead of local; the week opens (server time) 8 s from now.
  const openAt = Date.now() + 2000 + 8000;
  portal.control({ preview: true, skewMs: 2000, openAt });
  try {
    await openNextWeek(page, portal);
    const targets = [0, 1, 2, 3, 4].map(d => ({ day: d }));
    await page.evaluate(({ t, o }) => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t, opensAt: o }), { t: targets, o: openAt });
    await waitIdle(page);
    const reserved = await portal.reserved();
    for (const d of [0, 1, 2, 3, 4]) expect(reserved.has(rawFor(d))).toBe(true);
    const indexPosts = portal.log().filter(e => e.path === '/Reserves/Index');
    expect(indexPosts.length).toBe(1);
    expect(dataIds(indexPosts[0]).length).toBe(5);
    expect(indexPosts[0].serverT).toBeGreaterThanOrEqual(openAt);
    expect(indexPosts[0].serverT).toBeLessThanOrEqual(openAt + 700);
  } finally {
    await portal.close();
  }
});

test('armed submit with the server clock behind', async ({ page }, testInfo) => {
  testInfo.setTimeout(30000);
  const portal = await startPortal();
  // Server clock is 3 s behind local; the week opens (server time) 5 s from now.
  const openAt = Date.now() - 3000 + 8000;
  portal.control({ preview: true, skewMs: -3000, openAt });
  try {
    await openNextWeek(page, portal);
    const targets = [0, 1, 2, 3, 4].map(d => ({ day: d }));
    await page.evaluate(({ t, o }) => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t, opensAt: o }), { t: targets, o: openAt });
    await waitIdle(page);
    const reserved = await portal.reserved();
    for (const d of [0, 1, 2, 3, 4]) expect(reserved.has(rawFor(d))).toBe(true);
    const indexPosts = portal.log().filter(e => e.path === '/Reserves/Index');
    expect(indexPosts.length).toBe(1);
    expect(indexPosts[0].serverT).toBeGreaterThanOrEqual(openAt);
    expect(indexPosts[0].serverT).toBeLessThanOrEqual(openAt + 700);
  } finally {
    await portal.close();
  }
});

test('not visible early falls back to polling', async ({ page }) => {
  const portal = await startPortal();
  // No preview: boxes appear only when the week opens, so the armed path cannot fire.
  const openAt = Date.now() + 2000 + 6000;
  portal.control({ preview: false, skewMs: 2000, openAt });
  try {
    await openNextWeek(page, portal);
    const targets = [0, 1, 2, 3, 4].map(d => ({ day: d }));
    await page.evaluate(({ t, o }) => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t, opensAt: o }), { t: targets, o: openAt });
    await waitIdle(page);
    const reserved = await portal.reserved();
    for (const d of [0, 1, 2, 3, 4]) expect(reserved.has(rawFor(d))).toBe(true);
    const indexPosts = portal.log().filter(e => e.path === '/Reserves/Index');
    expect(indexPosts.length).toBe(1);
    expect(indexPosts[0].serverT).toBeGreaterThanOrEqual(openAt);
    const polls = portal.log().filter(e => e.path === '/Reserves/GetNextReservePage');
    expect(polls.length).toBeGreaterThan(0);
  } finally {
    await portal.close();
  }
});

test('stays quiet before opensAt', async ({ page }) => {
  const portal = await startPortal();
  portal.control({ open: false });
  try {
    await openNextWeek(page, portal);
    const targets = [0, 1, 2, 3, 4].map(d => ({ day: d }));
    const opensAt = Date.now() + 120000;
    const startLogLen = portal.log().length;
    await page.evaluate(({ t, o }) => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t, opensAt: o }), { t: targets, o: opensAt });
    await page.waitForTimeout(3000);
    // Only the runner's own requests count; the setup's getNextWeek is a one-off.
    const posts = portal.log().slice(startLogLen).filter(e => e.path.endsWith('ReservePage'));
    expect(posts.length).toBeLessThanOrEqual(2);
    await page.evaluate(() => window.utLunchQueueV1.stop());
    await waitIdle(page);
  } finally {
    await portal.close();
  }
});
