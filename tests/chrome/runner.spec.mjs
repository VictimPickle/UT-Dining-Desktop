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
