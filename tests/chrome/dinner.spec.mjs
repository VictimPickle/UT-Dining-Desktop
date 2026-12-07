import { expect, test } from '@playwright/test';
import { fileURLToPath } from 'node:url';
import { startPortal } from './fake-portal.mjs';

test('waiting for dinner checks again at five minutes and submits only dinner', async ({page}) => {
  const portal = await startPortal();
  const writes = [];
  try {
    // The dinner group returns dinner rows alongside lunch rows in the same week.
    await page.route('**/Reserves/**', async route => {
      const request = route.request();
      const data = request.postData() || '';
      if (request.url().endsWith('/Index')) writes.push(new URLSearchParams(data));
      const response = await route.fetch({postData: data.replaceAll('me3dm', 'me1dm')});
      const html = (await response.text()).replaceAll('>ناهار<', '>شام<').replaceAll('me1dm', 'me3dm');
      await route.fulfill({response, body: html.replaceAll('<div class="reserveFoodMeal">',
        '<div class="reserveFoodMeal"><span class="TimeMeal">ناهار</span></div></div><div><div class="reserveFoodMeal">')});
    });
    await page.goto(portal.url + '/Reserves');
    await page.evaluate(() => {
      const group = document.getElementById('PersonGroup');
      group.add(new Option('رستوران مکمل شام', '284', true, true));
      window.getNextWeek();
    });
    await page.waitForSelector('#mainTable .PhoneView');
    await page.addScriptTag({path:fileURLToPath(new URL('../../chrome/runner.js', import.meta.url))});
    await page.clock.install();
    await page.evaluate(() => {
      const queue = window.utLunchQueueV1;
      queue.start({signature:queue.catalog().signature, waiting:true, targets:[{day:0,key:''}]});
    });
    await expect.poll(() => page.evaluate(() => window.utLunchQueueV1.state().polls)).toBe(1);
    const checks = () => portal.log().filter(r => r.path.endsWith('GetNextReservePage')).length;
    const initial = checks();
    await page.clock.fastForward(290000);
    expect(checks()).toBe(initial);
    expect(writes).toHaveLength(0);
    portal.control({open:true});
    await page.clock.fastForward(10001);
    await expect.poll(() => page.evaluate(() => window.utLunchQueueV1.state().done.length)).toBe(1);
    expect(writes).toHaveLength(1);
    expect(writes[0].get('personGroupId')).toBe('284');
    expect(writes[0].getAll('DataId[]')).toHaveLength(1);
    expect(writes[0].get('DataId[]')).toContain('me3dm');
  } finally { await portal.close(); }
});
