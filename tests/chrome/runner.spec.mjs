import { test, expect } from '@playwright/test';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { startPortal, rawFor } from './fake-portal.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const runnerPath = path.join(__dirname, '..', '..', 'chrome', 'runner.js');

async function openNextWeek(page, portal) {
  await page.goto(portal.url + '/Reserves');
  await page.evaluate(() => window.getNextWeek());
  await page.waitForSelector('#mainTable .PhoneView');
  await page.addScriptTag({ path: runnerPath });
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
    await page.evaluate(t => window.utLunchQueueV1.start({ signature: window.utLunchQueueV1.catalog().signature, targets: t, retryCap: 2000 }), targets);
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
