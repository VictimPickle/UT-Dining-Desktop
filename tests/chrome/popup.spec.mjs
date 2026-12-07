import { test, expect } from '@playwright/test';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const popupPath = path.join(__dirname, '..', '..', 'chrome', 'popup.html');

// Fake chrome + utLunchQueueV1 injected before the popup scripts run.
async function loadPopup(page, { stateValue, catalogValue } = {}) {
  await page.addInitScript(({ stateValue, catalogValue }) => {
    window.__popupTest = {
      startCalls: [],
      stateValue: stateValue || { running: false, note: '', done: [], attempts: 0 },
      catalogValue: catalogValue || {
        signature: 'sig-1',
        restaurant: 'رستوران مرکزی',
        week: '1405/09/14 - 1405/09/18',
        menu: [[], [], [], [], []],
      },
    };
    window.utLunchQueueV1 = {
      start: (arg) => { window.__popupTest.startCalls.push(arg); },
      catalog: () => window.__popupTest.catalogValue,
      state: () => window.__popupTest.stateValue,
      stop: () => {},
    };
    window.chrome = {
      tabs: { query: async () => [{ id: 1, url: 'https://dining2.ut.ac.ir/Reserves' }] },
      scripting: {
        executeScript: async ({ func, args, files }) => {
          if (files) return [{ result: undefined }];
          return [{ result: func(...(args || [])) }];
        },
      },
    };
  }, { stateValue, catalogValue });
  await page.goto('file://' + popupPath);
  await page.waitForFunction(() => document.getElementById('progress').textContent.length > 0);
}

test('nextOccurrence: today when ahead, tomorrow when passed, null for empty', async ({ page }) => {
  await loadPopup(page);
  const result = await page.evaluate(() => ({
    ahead: window.nextOccurrence('12:00', new Date(2026, 11, 2, 10, 0, 0)),
    passed: window.nextOccurrence('12:00', new Date(2026, 11, 2, 13, 0, 0)),
    late10: window.nextOccurrence('12:00', new Date(2026, 11, 2, 12, 10, 0)),
    late31: window.nextOccurrence('12:00', new Date(2026, 11, 2, 12, 31, 0)),
    empty: window.nextOccurrence(''),
    nullInput: window.nextOccurrence(null),
  }));
  expect(result.ahead).toBe(new Date(2026, 11, 2, 12, 0, 0).getTime());
  expect(result.passed).toBe(new Date(2026, 11, 3, 12, 0, 0).getTime());
  expect(result.late10).toBe(new Date(2026, 11, 2, 12, 0, 0).getTime());
  expect(result.late31).toBe(new Date(2026, 11, 3, 12, 0, 0).getTime());
  expect(result.empty).toBeNull();
  expect(result.nullInput).toBeNull();
});

test('passes opensAt and targets to start', async ({ page }) => {
  const now = new Date(2026, 11, 2, 10, 0, 0);
  await page.clock.install({ time: now });
  await loadPopup(page);
  const checkboxes = page.locator('#days .row input[type=checkbox]');
  await checkboxes.nth(2).uncheck();
  await page.fill('#opensAt', '12:30');
  await page.click('#start');
  const arg = await page.evaluate(() => window.__popupTest.startCalls[0]);
  expect(arg.opensAt).toBe(new Date(2026, 11, 2, 12, 30, 0).getTime());
  expect(arg.targets).toEqual([
    { day: 0, key: '' }, { day: 1, key: '' }, { day: 3, key: '' }, { day: 4, key: '' },
  ]);
});

test('shows the unpublished-menu note for days with no foods', async ({ page }) => {
  await loadPopup(page);
  await page.waitForFunction(() => document.getElementById('days').children.length === 5);
  const notes = page.locator('.menu-note');
  await expect(notes).toHaveCount(5);
  await expect(notes.first()).toHaveText('منو هنوز منتشر نشده؛ اولین غذای اصلی رزرو می‌شود');
});

test('waiting button starts a five-minute watch', async ({ page }) => {
  await loadPopup(page);
  await page.click('#wait');
  expect(await page.evaluate(() => window.__popupTest.startCalls[0].waiting)).toBe(true);
});

test('shows polls, last message and chosen food', async ({ page }) => {
  await loadPopup(page, { stateValue: {
    running: true, polls: 12, attempts: 2, lastMessage: 'خطای همزمانی',
    chosen: { 0: 'چلو کباب' }, done: [], note: 'در حال تلاش',
  }});
  const progress = page.locator('#progress');
  await expect(progress).toContainText('دفعات ارسال ثبت: ۲');
  await expect(progress).toContainText('دفعات بررسی: ۱۲');
  await expect(progress).toContainText('پیام سامانه: خطای همزمانی');
  await expect(progress).toContainText('شنبه: چلو کباب');
  await expect(page.locator('#note')).toHaveText('در حال تلاش');
});

test('old runner state without new fields does not break', async ({ page }) => {
  await loadPopup(page, { stateValue: { running: false, note: 'پایان', done: ['شنبه'], attempts: 1 } });
  const progress = page.locator('#progress');
  await expect(progress).toContainText('دفعات ارسال ثبت: ۱');
  await expect(progress).toContainText('دفعات بررسی: ۰');
  await expect(progress).toContainText('تأییدشده: شنبه');
  await expect(page.locator('#note')).toHaveText('پایان');
});
