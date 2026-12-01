(() => {
  if (window.utLunchQueueV1) return;
  const days = ['شنبه', 'یکشنبه', 'دوشنبه', 'سه‌شنبه', 'چهارشنبه'];
  const norm = s => (s || '').replace(/[\s\u200c\u200e\u200f]/g, '').replace(/ي/g, 'ی').replace(/ك/g, 'ک');
  const boxSelector = 'input.reserveFoodCheckBox[type=checkbox]';
  const dirtySelector = '.reserveFoodCheckBox[changed=true],input.reserveFoodCheckBox[data-countchange=true]:checked';
  const byId = id => document.getElementById(id);
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  let job = null;
  let status = {running: false, note: '', done: [], attempts: 0};
  function context() {
    const ids = ['Restaurant', 'PersonGroup', 'EWalletId'].map(id => byId(id)?.value);
    const week = norm(byId('TopDateDiv')?.textContent);
    if (!ids[0] || ids[0] === '0' || !week || !byId('mainTable')?.querySelector('.PhoneView') ||
        typeof window.getReservePage !== 'function' || !window.jQuery || !byId('btnReg2')) {
      throw Error('صفحهٔ رزرو را باز کن و رستوران و هفته را انتخاب کن.');
    }
    return JSON.stringify([...ids, week]);
  }
  function options() {
    const menu = days.map(() => []);
    const rest = byId('Restaurant').value;
    // The portal renders each meal twice. Its phone layout labels rows by day and meal.
    const allBoxes = [...byId('mainTable').querySelectorAll(boxSelector)];
    for (const phone of byId('mainTable').querySelectorAll('.PhoneView')) {
      let day = -1;
      for (const row of phone.children) {
        if (row.matches('.dayContainer')) {
          day = days.findIndex(d => norm(d) === norm(row.querySelector('.day')?.textContent));
          continue;
        }
        if (day < 0 || !['ناهار', 'نهار'].includes(norm(row.querySelector('.reserveFoodMeal .TimeMeal')?.textContent))) continue;
        for (const cell of row.querySelectorAll('.WeekMeal')) {
          let main = false;
          for (const item of cell.children) {
            if (item.matches('label.reserveFoodType')) main = norm(item.textContent) === 'غذایاصلی';
            if (!main || !item.matches('.foodMainCnt')) continue;
            const source = item.querySelector(boxSelector);
            if (!source) continue;
            const raw = source.id.split('---')[0];
            const match = /^rr\d+fp(\d+)dd(\d{4}_\d{2}_\d{2})ppp.*?me(\d+)dm(\d+)fo(\d+)ftf.*?rest(\d+)$/.exec(raw);
            if (!match || match[6] !== rest) throw Error('شناسهٔ غذا با رستوران صفحه تطبیق ندارد. فهرست را دوباره باز کن.');
            const key = match.slice(1).join('/');
            if (menu[day].some(x => x.key === key)) continue;
            const copies = allBoxes.filter(n => n.id.split('---')[0] === raw);
            const box = copies.find(n => n.closest('.foodMainCnt')?.getClientRects().length) || source;
            const flag = (box.dataset.prechecked || '').toLowerCase();
            if (!['true','false'].includes(flag) || !/^\d+$/.test(box.dataset.precount || '')) throw Error('وضعیت رزرو غذا از صفحه قابل خواندن نیست.');
            const label = item.querySelector('label.reserveFoodCheckBox');
            const name = [...(label?.childNodes || [])].filter(n => n.nodeType === 3).map(n => n.textContent.trim()).join(' ').trim();
            const price = label?.querySelector('.reserveFoodType')?.textContent.trim();
            menu[day].push({key, label: [name, price && price + ' ریال'].filter(Boolean).join(' · '),
              reserved: flag === 'true' && Number(box.dataset.precount) > 0, box});
          }
        }
      }
    }
    return menu;
  }
  function catalog() {
    const signature = context();
    return {signature, restaurant: byId('Restaurant').selectedOptions[0]?.textContent.trim(),
      week: byId('TopDateDiv').textContent.match(/\d{4}\/\d{1,2}\/\d{1,2}/)?.[0] || '',
      menu: options().map(row => row.map(({key, label, reserved}) => ({key, label, reserved})))};
  }
  // Observe only the request synchronously launched by this native page action.
  function nativeRequest(path, action) {
    const $doc = window.jQuery(document);
    let request;
    function capture(_event, xhr, settings) {
      if (new URL(settings.url, location.href).pathname.toLowerCase() === path) request = xhr;
    }
    $doc.on('ajaxSend.utLunch', capture);
    try { action(); } finally { $doc.off('ajaxSend.utLunch', capture); }
    if (!request) throw Error('سامانه درخواست مورد انتظار را ارسال نکرد. صفحهٔ رزرو را دوباره باز کن.');
    return new Promise(resolve => {
      const timeout = setTimeout(() => request.abort('timeout'), 90000);
      request.always(() => {
        clearTimeout(timeout);
        const header = request.getResponseHeader('Retry-After');
        let retry = header && (/^\d+$/.test(header) ? Number(header) * 1000 : Date.parse(header) - Date.now());
        if (!Number.isFinite(retry)) retry = 0;
        resolve({code: request.status, retry: Math.max(0, retry), login: /name=["']Password["']/i.test(request.responseText || '')});
      });
    });
  }
  function checkScope(j) {
    if (context() !== j.signature) throw Error('رستوران، کیف پول یا هفته تغییر کرد. برای صفحهٔ جدید دوباره شروع کن.');
    if ([...document.querySelectorAll(dirtySelector)].some(n => n !== j.own)) {
      throw Error('صفحه تغییر ثبت‌نشده دارد. اول انتخاب دستی‌ات را ثبت کن یا برگردان.');
    }
  }
  async function run(j) {
    let refresh = false, failures = 0;
    for (const target of j.targets) {
      while (!j.stop) {
        checkScope(j);
        if (window.jQuery.active) { await pause(500); continue; }
        let reply;
        const row = options()[target.day];
        let meal = row.find(x => x.key === target.key);
        if (!target.key && row.length === 1) { meal = row[0]; target.key = meal.key; }
        if (!target.key && row.length > 1) throw Error('چند غذای اصلی برای ' + days[target.day] + ' ظاهر شد. غذا را در افزونه انتخاب کن.');
        const prefix = 'ناهار ' + days[target.day];
        if (!refresh && meal?.reserved) {
          status.done.push(days[target.day]);
          failures = 0;
          break;
        }
        if (refresh || !meal || meal.box.disabled) {
          status.note = prefix + ' · در حال تازه‌کردن فهرست همین هفته';
          reply = await nativeRequest('/reserves/getreservepage', () => window.getReservePage());
          refresh = reply.code !== 200;
          if (!refresh) {
            j.own = null;
            if (j.stop) return;
            checkScope(j);
            const fresh = options()[target.day];
            if (fresh.some(x => (x.key === target.key || !target.key) && (x.reserved || !x.box.disabled))) continue;
          }
        } else {
          status.note = prefix + ' · در انتظار پاسخ ثبت';
          const box = meal.box;
          if (box.dataset.prechecked.toLowerCase() !== 'false' || Number(box.dataset.precount) !== 0) throw Error('وضعیت قبلی غذا مبهم است. رزرو را در صفحه بررسی کن.');
          if (box.checked || box.matches(dirtySelector)) throw Error('این غذا انتخاب ثبت‌نشده دارد. وضعیت صفحه را مشخص کن.');
          j.own = box;
          j.selecting = true;
          try { box.click(); } finally { j.selecting = false; }
          const dirty = [...document.querySelectorAll(dirtySelector)];
          if (!box.checked || dirty.length !== 1 || dirty[0] !== box || box.dataset.count !== '1') throw Error('انتخاب یک پرس روی صفحه تأیید نشد.');
          status.attempts++;
          reply = await nativeRequest('/reserves/index', () => byId('btnReg2').click());
          if (j.stop) return;
          if (reply.code === 200 && !reply.login && !box.isConnected) {
            j.own = null;
            checkScope(j);
            if (options()[target.day].some(x => x.key === target.key && x.reserved)) continue;
          }
          refresh = true;
        }
        if (reply.login || [401,403].includes(reply.code)) throw Error('دسترسی به صفحهٔ رزرو قطع شده. وارد سامانه شو و دوباره شروع کن.');
        failures++;
        const delay = Math.max(reply.retry, reply.code === 429 ? 60000 : 0, Math.min(30000, 3000 * 2 ** Math.min(failures - 1, 4)));
        const seconds = Math.ceil(delay / 1000).toLocaleString('fa');
        status.note = prefix + ' · هنوز تأیید نشده؛ تلاش بعدی تا ' + seconds + ' ثانیهٔ دیگر';
        const until = Date.now() + delay;
        while (!j.stop && Date.now() < until) await pause(Math.min(1000, until - Date.now()));
      }
      if (j.stop) return;
    }
    if (!j.stop) status.note = 'تمام ناهارهای انتخاب‌شده تأیید شدند.';
  }
  function start({signature, targets}) {
    if (job) throw Error('صف در حال اجراست.');
    if (signature !== context()) throw Error('صفحه تغییر کرده. افزونه را ببند و دوباره باز کن.');
    const ordered = targets.slice().sort((a,b) => a.day - b.day);
    if (!ordered.length || ordered.some(t => !Number.isInteger(t.day) || !days[t.day])) throw Error('حداقل یک روز را انتخاب کن.');
    const j = {signature, targets: ordered, own: null, stop: false};
    checkScope(j);
    job = j;
    status = {running: true, note: 'در حال شروع', done: [], attempts: 0, targets: ordered.map(t => t.day)};
    navigator.locks.request('ut-lunch-reserve-v1', {ifAvailable: true}, async lock => {
      if (!lock) throw Error('رزرو در تب دیگری از سامانه در حال اجراست.');
      await run(j);
    }).catch(error => {status.note = error.message;}).finally(() => {
      if (j.own?.isConnected && j.own.checked && j.own.dataset.prechecked?.toLowerCase() === 'false') {
        j.selecting = true;
        try { j.own.click(); } finally { j.selecting = false; }
      }
      job = null;
      status.running = false;
    });
  }
  function stop(message) {
    if (job) {
      job.stop = true;
      status.note = message || 'تلاش‌های بعدی متوقف شدند.';
    }
  }
  document.addEventListener('change', e => {
    if (!job?.selecting && e.isTrusted && e.target.matches('#PersonGroup,#Restaurant,#EWalletId,#mainTable input,#mainTable select')) stop('به‌دلیل تغییر دستی متوقف شد.');
  }, true);
  document.addEventListener('click', e => {
    if (e.isTrusted && e.target.closest('#CurrentWeek,#NextWeek,#PreWeek,.btnRegClass')) stop('به‌دلیل تغییر دستی متوقف شد.');
  }, true);
  window.utLunchQueueV1 = {catalog, start, stop, state: () => status};
})();
