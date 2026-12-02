import { test, expect } from '@playwright/test';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const timingPath = path.join(__dirname, '..', '..', 'chrome', 'timing.js');

// Deterministic PRNG so the generated delays are reproducible run to run.
function mulberry32(a) {
  return function () {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Samples with a known true offset: one-way delays 20–300 ms, local send times spread over 1 s.
function genSamples(trueOffset, seed, n = 8) {
  const rnd = mulberry32(seed);
  const base = 1700000000000;
  const samples = [];
  for (let i = 0; i < n; i++) {
    const t0 = base + i * (1000 / (n - 1));
    const d1 = 20 + rnd() * 280;
    const d2 = 20 + rnd() * 280;
    const t1 = t0 + d1 + d2;
    const serverAtResponse = t0 + d1 + trueOffset;
    const date = Math.floor(serverAtResponse / 1000) * 1000;
    samples.push({ t0, t1, date });
  }
  return samples;
}

async function loadTiming(page) {
  await page.goto('about:blank');
  await page.addScriptTag({ path: timingPath });
}

test('offset interval contains the true offset', async ({ page }) => {
  await loadTiming(page);
  for (const trueOffset of [1234, -800, 0]) {
    const samples = genSamples(trueOffset, 42);
    const r = await page.evaluate(s => window.utLunchTiming.offsetFromSamples(s), samples);
    expect(r.consistent).toBe(true);
    expect(Math.abs(r.offset - trueOffset)).toBeLessThanOrEqual(r.error);
    expect(r.error).toBeLessThan(400);
  }
});

test('inconsistent samples are flagged', async ({ page }) => {
  await loadTiming(page);
  // Two samples whose offset intervals do not overlap: [-100, 1000] and [9900, 11000].
  const samples = [
    { t0: 0, t1: 100, date: 0 },
    { t0: 0, t1: 100, date: 10000 },
  ];
  const r = await page.evaluate(s => window.utLunchTiming.offsetFromSamples(s), samples);
  expect(r.consistent).toBe(false);
  expect(Number.isFinite(r.offset)).toBe(true);
});

test('empty samples throw', async ({ page }) => {
  await loadTiming(page);
  await expect(page.evaluate(() => window.utLunchTiming.offsetFromSamples([]))).rejects.toThrow();
});

test('measureOffset uses HEAD and the Date header', async ({ page }) => {
  await loadTiming(page);
  await page.evaluate(() => {
    window.__calls = [];
    window.__fakeFetch = (url, opts) => {
      window.__calls.push({ url, method: opts.method });
      const serverNow = Date.now() + 2000;
      return new Response(null, { headers: { Date: new Date(serverNow).toUTCString() } });
    };
  });
  const r = await page.evaluate(() =>
    window.utLunchTiming.measureOffset('http://127.0.0.1:1/x', { fetchImpl: window.__fakeFetch }));
  const calls = await page.evaluate(() => window.__calls);
  expect(calls.length).toBe(8);
  for (const c of calls) expect(c.method).toBe('HEAD');
  expect(Math.abs(r.offset - 2000)).toBeLessThanOrEqual(r.error);
});

test('measureOffset throws with too few Date headers', async ({ page }) => {
  await loadTiming(page);
  await page.evaluate(() => {
    window.__fakeFetchNoDate = () => new Response(null, {});
  });
  await expect(page.evaluate(() =>
    window.utLunchTiming.measureOffset('http://127.0.0.1:1/x', { fetchImpl: window.__fakeFetchNoDate })))
    .rejects.toThrow();
});

test('buildDataId matches the portal format', async ({ page }) => {
  await loadTiming(page);
  const raw = 'rr0fp220dd2026_12_02ppp00-00dt2026_12_02ppp00-00me1dm1fo3093ftf2026_01_11ppp10-00ftt2026_01_11ppp15-59gff2026_01_11ppp10-00gft2026_01_11ppp15-59rest203';
  const dataId = await page.evaluate(r => window.utLunchTiming.buildDataId(r), raw);
  expect(dataId).toBe(raw + 'tfco1pco0options||diet:0');
  await expect(page.evaluate(() => window.utLunchTiming.buildDataId('not-a-valid-raw')))
    .rejects.toThrow('شناسهٔ غذا نامعتبر است.');
});
