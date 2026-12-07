(() => {
  if (window.utLunchQueueV1) return;
  const days = ['شنبه', 'یکشنبه', 'دوشنبه', 'سه‌شنبه', 'چهارشنبه'];
  const norm = s => (s || '').replace(/[\s\u200c\u200e\u200f]/g, '').replace(/ي/g, 'ی').replace(/ك/g, 'ک');
  const boxSelector = 'input.reserveFoodCheckBox[type=checkbox]';
  const dirtySelector = '.reserveFoodCheckBox[changed=true],input.reserveFoodCheckBox[data-countchange=true]:checked';
  const byId = id => document.getElementById(id);
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const hhmm = ts => new Date(ts).toLocaleTimeString('fa', { hour: '2-digit', minute: '2-digit' });
  const moneyWords = /موجودی|اعتبار|کیف پول|کمبود|وجه|پرداخت/;
  let job = null;
  let status = {running: false, note: '', done: [], attempts: 0, polls: 0, lastMessage: '', chosen: {}};
  function context() {
    const ids = ['Restaurant', 'PersonGroup', 'EWalletId'].map(id => byId(id)?.value);
    const week = norm(byId('TopDateDiv')?.textContent);
    if (!ids[0] || ids[0] === '0' || !week || !byId('mainTable')?.querySelector('.PhoneView') ||
        typeof window.getReservePage !== 'function' || !window.jQuery || !byId('btnReg2')) {
      throw Error('صفحهٔ رزرو را باز کن و رستوران و هفته را انتخاب کن.');
    }
    return JSON.stringify([...ids, week]);
  }
  function waitForMenu(j, fastDelay) {
    if (!j.waiting) return pause(fastDelay);
    return new Promise(resolve => {
      const finish = () => { j.wake = null; resolve(); };
      const timer = setTimeout(finish, 300000);
      j.wake = () => { clearTimeout(timer); finish(); };
    });
  }
  function selectedMeal() {
    const group = byId('PersonGroup');
    const label = norm(group.selectedOptions[0]?.textContent);
    if (label.includes('شام') || group.value === '284') return 'شام';
    if (/ناهار|نهار/.test(label) || group.value === '283') return 'ناهار';
    throw Error('گروه ناهار یا شام را در سامانه انتخاب کنید.');
  }
  function options(root = byId('mainTable')) {
    const menu = days.map(() => []);
    const rest = byId('Restaurant').value;
    // The portal renders each meal twice. Its phone layout labels rows by day and meal.
    const mealType = selectedMeal();
    const copiesById = new Map();
    for (const box of root.querySelectorAll(boxSelector)) {
      const base = box.id.split('---')[0];
      if (!copiesById.has(base)) copiesById.set(base, []);
      copiesById.get(base).push(box);
    }
    for (const phone of root.querySelectorAll('.PhoneView')) {
      let day = -1;
      for (const row of phone.children) {
        if (row.matches('.dayContainer')) {
          day = days.findIndex(d => norm(d) === norm(row.querySelector('.day')?.textContent));
          continue;
        }
        const rowMeal = norm(row.querySelector('.reserveFoodMeal .TimeMeal')?.textContent).replace('نهار', 'ناهار');
        if (day < 0 || rowMeal !== mealType) continue;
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
            // A parsed document has no layout, so the visible-copy check cannot work; fall back to the first copy.
            const copies = copiesById.get(raw);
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
    return {signature, meal: selectedMeal(), restaurant: byId('Restaurant').selectedOptions[0]?.textContent.trim(),
      week: byId('TopDateDiv').textContent.match(/\d{4}\/\d{1,2}\/\d{1,2}/)?.[0] || '',
      menu: options().map(row => row.map(({key, label, reserved}) => ({key, label, reserved})))};
  }
  // Observe only the request synchronously launched by this native page action.
  function nativeRequest(path, action, timeout = 90000) {
    const $doc = window.jQuery(document);
    let request;
    function capture(_event, xhr, settings) {
      if (new URL(settings.url, location.href).pathname.toLowerCase() === path) request = xhr;
    }
    $doc.on('ajaxSend.utLunch', capture);
    try { action(); } finally { $doc.off('ajaxSend.utLunch', capture); }
    if (!request) throw Error('سامانه درخواست مورد انتظار را ارسال نکرد. صفحهٔ رزرو را دوباره باز کن.');
    return new Promise(resolve => {
      const timer = setTimeout(() => request.abort('timeout'), timeout);
      request.always(() => {
        clearTimeout(timer);
        const header = request.getResponseHeader('Retry-After');
        let retry = header && (/^\d+$/.test(header) ? Number(header) * 1000 : Date.parse(header) - Date.now());
        if (!Number.isFinite(retry)) retry = 0;
        const html = request.responseText || '';
        resolve({code: request.status, retry: Math.max(0, retry), login: /name=["']Password["']/i.test(html), html});
      });
    });
  }
  // Light single-endpoint poll: returns the menu HTML of one week without touching the page.
  function retryDelay(header) {
    if (!header) return 0;
    const ms = /^\d+$/.test(header) ? Number(header) * 1000 : Date.parse(header) - Date.now();
    return Number.isFinite(ms) ? Math.max(ms, 0) : 0;
  }
  function poll(path) {
    const personGroupId = byId('PersonGroup').value;
    const restId = byId('Restaurant').value;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    return fetch(path, {
      method: 'POST',
      headers: {'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8', 'X-Requested-With': 'XMLHttpRequest'},
      body: new URLSearchParams({personGroupId, restId, isKiosk: 'false'}),
      signal: controller.signal,
    }).then(r => r.text().then(html => ({code: r.status, html, retry: retryDelay(r.headers.get('Retry-After')), login: /name=["']Password["']/i.test(html)})))
      .catch(() => ({code: 0, html: '', retry: 0, login: false}))
      .finally(() => clearTimeout(timer));
  }
  // Decide which endpoint returns the week currently shown, and leave the session on it.
  async function weekPath(minRateWait) {
    const shown = byId('TopDateDiv').textContent.match(/\d{4}\/\d{1,2}\/\d{1,2}/)?.[0];
    const firstDate = html => html.match(/\d{4}\/\d{1,2}\/\d{1,2}/)?.[0];
    for (let attempt = 0; attempt < 20; attempt++) {
      const cur = await poll('/Reserves/GetCurrentReservePage');
      if (cur.login || [401, 403].includes(cur.code)) throw Error('دسترسی به صفحهٔ رزرو قطع شده. وارد سامانه شو و دوباره شروع کن.');
      if (cur.code === 200 && firstDate(cur.html) === shown) return {path: '/Reserves/GetCurrentReservePage', html: cur.html};
      const next = await poll('/Reserves/GetNextReservePage');
      if (next.login || [401, 403].includes(next.code)) throw Error('دسترسی به صفحهٔ رزرو قطع شده. وارد سامانه شو و دوباره شروع کن.');
      if (next.code === 200 && firstDate(next.html) === shown) return {path: '/Reserves/GetNextReservePage', html: next.html};
      if (cur.code === 200 && next.code === 200) throw Error('هفتهٔ صفحه را نمی‌توانم تشخیص بدهم. صفحهٔ رزرو را دوباره باز کن.');
      const r429 = cur.code === 429 ? cur : next.code === 429 ? next : null;
      if (r429) await pause(Math.max(r429.retry, minRateWait));
      else await pause(1000 + Math.random() * 1000);
    }
    throw Error('هفتهٔ صفحه را نمی‌توانم تشخیص بدهم. صفحهٔ رزرو را دوباره باز کن.');
  }
  function checkScope(j) {
    if (context() !== j.signature) throw Error('رستوران، کیف پول یا هفته تغییر کرد. برای صفحهٔ جدید دوباره شروع کن.');
    if ([...document.querySelectorAll(dirtySelector)].some(n => !j.own.has(n))) {
      throw Error('صفحه تغییر ثبت‌نشده دارد. اول انتخاب دستی‌ات را ثبت کن یا برگردان.');
    }
  }
  // The Index response re-renders the page; message.push calls are not re-run, so read them from the raw reply.
  function readMessages(html) {
    const out = [];
    const re = /message\.push\((["'])(.*?)\1\)/g;
    let m;
    while ((m = re.exec(html || ''))) out.push(m[2]);
    return out;
  }
  // One Index POST for every pending target, sent directly instead of through the page.
  async function directSubmit(j) {
    const body = new URLSearchParams();
    for (const t of j.targets) if (!status.done.includes(days[t.day])) body.append('DataId[]', j.dataIds[t.day]);
    body.append('type', 'Index');
    body.append('personGroupId', byId('PersonGroup').value);
    body.append('restId', byId('Restaurant').value);
    body.append('firstEWalletId', byId('EWalletId').value);
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 60000);
    let code = 0, retry = 0, html = '';
    try {
      const r = await fetch('/Reserves/Index', {
        method: 'POST',
        headers: {'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8', 'X-Requested-With': 'XMLHttpRequest'},
        body,
        signal: controller.signal,
      });
      code = r.status;
      const header = r.headers.get('Retry-After');
      retry = header && (/^\d+$/.test(header) ? Number(header) * 1000 : Date.parse(header) - Date.now());
      if (!Number.isFinite(retry)) retry = 0;
      html = await r.text();
    } catch { /* timeout/abort: treat as an uncertain reply */ }
    finally { clearTimeout(timer); }
    return {code, retry: Math.max(0, retry), html, login: /name=["']Password["']/i.test(html)};
  }
  async function run(j) {
    const {path, html: firstHtml} = await weekPath(j.minRateWait);
    const fastSince = {t: null};
    let lastKeepAlive = Date.now();
    let reply = {code: 200, html: firstHtml, retry: 0, login: false};
    // The opening moment is judged on the server clock, not the local one.
    if (j.opensAt) {
      try { j.offset = (await window.utLunchTiming.measureOffset('/Reserves')).offset; }
      catch { j.offset = 0; status.note = 'زمان سرور قابل اندازه‌گیری نبود؛ از ساعت محلی استفاده می‌شود'; }
      const serverNow = () => Date.now() + j.offset;
      while (!j.stop && serverNow() < j.opensAt - 60000) {
        status.note = 'منتظر زمان باز شدن · ' + hhmm(j.opensAt);
        if (Date.now() - lastKeepAlive >= 240000) { await poll(path); lastKeepAlive = Date.now(); }
        await pause(1000);
      }
      // The menu may already be visible (disabled); if so, submit at the opening moment.
      let armed = null;
      let remeasured = false;
      while (!j.stop && serverNow() < j.opensAt) {
        if (!remeasured) {
          remeasured = true;
          try { j.offset = (await window.utLunchTiming.measureOffset('/Reserves')).offset; } catch { /* keep the old offset */ }
        }
        status.note = 'منتظر زمان باز شدن · ' + hhmm(j.opensAt);
        const pending = j.targets.filter(t => !status.done.includes(days[t.day]));
        if (pending.length && selectedMeal() === 'ناهار') {
          const doc = new DOMParser().parseFromString((await poll(path)).html, 'text/html');
          const menu = options(doc.getElementById('mainTable') || doc.body);
          const visible = pending.every(t => menu[t.day].some(x => (x.key === t.key || !t.key) && !x.reserved));
          if (visible) {
            armed = {};
            for (const t of pending) {
              const meal = (t.key && menu[t.day].find(x => x.key === t.key)) || menu[t.day][0];
              if (!meal) continue;
              status.chosen[t.day] = meal.label;
              armed[t.day] = window.utLunchTiming.buildDataId(meal.box.id.split('---')[0]);
            }
            break;
          }
        }
        await pause(5000);
      }
      if (armed && !j.stop) {
        j.dataIds = armed;
        status.note = 'در انتظار زمان دقیق باز شدن رزرو';
        // Small steps near the end so the submit lands within a few ms of the opening.
        while (!j.stop && serverNow() < j.opensAt + 150) {
          const left = j.opensAt + 150 - serverNow();
          await pause(left > 1000 ? 250 : Math.min(20, left));
        }
        if (!j.stop) {
          status.attempts++;
          if (status.attempts > j.maxSubmits) throw Error('تعداد تلاش‌های ثبت به سقف رسید؛ متوقف شد.');
          status.note = 'در انتظار پاسخ ثبت';
          const submit = await directSubmit(j);
          const texts = readMessages(submit.html);
          status.lastMessage = texts[0] || '';
          if (moneyWords.test(status.lastMessage) && texts[1] === 'false') throw Error(status.lastMessage);
          if (submit.code === 200 && !submit.login) {
            window.showReservePage(submit.html);
            const fresh = options();
            for (const t of j.targets) {
              if (!status.done.includes(days[t.day]) && fresh[t.day].some(x => (x.key === t.key || !t.key) && x.reserved)) status.done.push(days[t.day]);
            }
            // Days may remain; the main loop continues with this reply as the current one.
            reply = {code: 200, html: submit.html, retry: 0, login: false};
          } else if (submit.login || [401, 403].includes(submit.code)) {
            throw Error('دسترسی به صفحهٔ رزرو قطع شده. وارد سامانه شو و دوباره شروع کن.');
          } else if (submit.code === 429) {
            const delay = Math.max(submit.retry, j.minRateWait);
            status.note = 'سرعت درخواست‌ها زیاد است؛ تا ' + Math.ceil(delay / 1000).toLocaleString('fa') + ' ثانیهٔ دیگر';
            const until = Date.now() + delay;
            while (!j.stop && Date.now() < until) await pause(Math.min(1000, until - Date.now()));
            reply = await poll(path);
          } else {
            // Any other reply (timeout/5xx): the write may still land, so verify before resubmitting.
            j.uncertain = {checks: 0, until: Date.now() + 3000};
            status.note = 'پاسخ ثبت نامشخص است؛ وضعیت را دوباره بررسی می‌کنم';
            await pause(1200 + Math.random() * 600);
            reply = await poll(path);
          }
        }
      }
    }
    for (;;) {
      if (j.stop) return;
      if (reply.code === 200) {
        if (reply.login) throw Error('برای ادامه دوباره وارد سامانه شوید.');
        checkScope(j);
        const doc = new DOMParser().parseFromString(reply.html, 'text/html');
        if (doc.querySelector('.PhoneView')) status.lastChecked = Date.now();
        const menu = options(doc.getElementById('mainTable') || doc.body);
        for (const t of j.targets) {
          if (!status.done.includes(days[t.day]) && menu[t.day].some(x => (x.key === t.key || !t.key) && x.reserved)) {
            status.done.push(days[t.day]);
          }
        }
        const pending = j.targets.filter(t => !status.done.includes(days[t.day]));
        if (!pending.length) break;
        const ready = pending.filter(t => menu[t.day].some(x => (x.key === t.key || !t.key) && !x.reserved && !x.box.disabled));
        if (!ready.length) {
          status.polls++;
          if (!fastSince.t) fastSince.t = Date.now();
          if (!j.waiting && Date.now() - fastSince.t >= 1200000) throw Error('بعد از ۲۰ دقیقهٔ انتظار، غذای قابل رزرو ظاهر نشد.');
          status.note = j.waiting ? 'منتظر باز شدن رزرو · بررسی مجدد پس از ۵ دقیقه' : 'در انتظار باز شدن رزرو';
          await waitForMenu(j, 1200 + Math.random() * 600);
          if (j.stop) return;
          checkScope(j);
          reply = await poll(path);
          continue;
        }
        // After an uncertain submit, verify twice (>=3000 ms apart, first >=3000 ms after the
        // submit ended) that the target is still unreserved before allowing a new submit.
        if (j.uncertain && j.uncertain.checks < 2) {
          status.note = 'پاسخ ثبت نامشخص است؛ وضعیت را دوباره بررسی می‌کنم';
          if (Date.now() >= j.uncertain.until) {
            j.uncertain.checks++;
            j.uncertain.until = Date.now() + 3000;
          }
          await pause(1200 + Math.random() * 600);
          reply = await poll(path);
          continue;
        }
        j.uncertain = null;
        fastSince.t = null;
        // Render the polled menu natively so the page's own controls and submit work unchanged.
        window.showReservePage(reply.html);
        checkScope(j);
        const chosen = [];
        const renderedMenu = options();
        for (const t of ready) {
          const row = renderedMenu[t.day];
          const meal = t.key ? row.find(x => x.key === t.key) : row.find(x => !x.box.disabled && !x.reserved);
          if (!meal) continue;
          if (meal.reserved) { status.done.push(days[t.day]); continue; }
          if (!meal.box.disabled) {
            status.chosen[t.day] = meal.label;
            j.own.add(meal.box);
            j.selecting = true;
            try { meal.box.click(); } finally { j.selecting = false; }
            chosen.push({t, meal});
          }
        }
        const dirty = [...document.querySelectorAll(dirtySelector)];
        if (chosen.length && (dirty.length !== chosen.length || chosen.some(({meal}) => !meal.box.checked || meal.box.dataset.count !== '1'))) {
          throw Error('انتخاب روی صفحه تأیید نشد.');
        }
        if (!chosen.length) {
          status.note = j.waiting ? 'منتظر باز شدن رزرو · بررسی مجدد پس از ۵ دقیقه' : 'در انتظار باز شدن رزرو';
          await waitForMenu(j, 1200 + Math.random() * 600);
          if (j.stop) return;
          checkScope(j);
          reply = await poll(path);
          continue;
        }
        status.attempts++;
        if (status.attempts > j.maxSubmits) throw Error('تعداد تلاش‌های ثبت به سقف رسید؛ متوقف شد.');
        while (window.jQuery.active) { if (j.stop) return; await pause(200); }
        status.note = 'در انتظار پاسخ ثبت';
        const submit = await nativeRequest('/reserves/index', () => byId('btnReg2').click(), 60000);
        if (j.stop) return;
        const texts = readMessages(submit.html);
        status.lastMessage = texts[0] || '';
        if (moneyWords.test(status.lastMessage) && texts[1] === 'false') throw Error(status.lastMessage);
        if (submit.code === 200 && !submit.login) {
          const fresh = options();
          for (const t of j.targets) {
            if (!status.done.includes(days[t.day]) && fresh[t.day].some(x => (x.key === t.key || !t.key) && x.reserved)) status.done.push(days[t.day]);
          }
          j.own.clear();
          checkScope(j);
          if (status.done.length >= j.targets.length) break;
          if (texts[1] === 'false') {
            // Explicit failure (e.g. concurrency): the write did not land, so retry the burst fast.
            status.note = 'ثبت انجام نشد؛ دوباره تلاش می‌کنم';
            reply = {code: 200, html: submit.html, retry: 0, login: false};
            continue;
          }
          // The fresh menu is already in the DOM; burst again without polling.
          await pause(300 + Math.random() * 600);
          reply = {code: 200, html: submit.html, retry: 0, login: false};
          continue;
        }
        if (submit.login || [401, 403].includes(submit.code)) throw Error('دسترسی به صفحهٔ رزرو قطع شده. وارد سامانه شو و دوباره شروع کن.');
        if (submit.code === 429) {
          const delay = Math.max(submit.retry, j.minRateWait);
          status.note = 'سرعت درخواست‌ها زیاد است؛ تا ' + Math.ceil(delay / 1000).toLocaleString('fa') + ' ثانیهٔ دیگر';
          const until = Date.now() + delay;
          while (!j.stop && Date.now() < until) await pause(Math.min(1000, until - Date.now()));
          reply = await poll(path);
          continue;
        }
        // Any other reply (timeout/5xx): the write may still land, so verify before resubmitting.
        j.uncertain = {checks: 0, until: Date.now() + 3000};
        status.note = 'پاسخ ثبت نامشخص است؛ وضعیت را دوباره بررسی می‌کنم';
        await pause(1200 + Math.random() * 600);
        reply = await poll(path);
        continue;
      }
      // Non-200 poll reply.
      if (reply.login || [401, 403].includes(reply.code)) throw Error('دسترسی به صفحهٔ رزرو قطع شده. وارد سامانه شو و دوباره شروع کن.');
      if (reply.code === 429) {
        const delay = Math.max(reply.retry, j.minRateWait);
        status.note = 'سرعت درخواست‌ها زیاد است؛ تا ' + Math.ceil(delay / 1000).toLocaleString('fa') + ' ثانیهٔ دیگر';
        const until = Date.now() + delay;
        while (!j.stop && Date.now() < until) await pause(Math.min(1000, until - Date.now()));
        reply = await poll(path);
        continue;
      }
      if (reply.code === 0 || reply.code >= 500) {
        status.note = 'پاسخ نادرست از سرور؛ دوباره تلاش می‌کنم';
        await waitForMenu(j, 1000 + Math.random() * 1000);
        if (j.stop) return;
        reply = await poll(path);
        continue;
      }
      reply = await poll(path);
    }
    if (!j.stop) status.note = 'تمام وعده‌های انتخاب‌شده تأیید شدند.';
  }
  function start({signature, targets, waiting = false, opensAt = null, maxSubmits = 15, minRateWait = 60000}) {
    if (job) throw Error('صف در حال اجراست.');
    if (signature !== context()) throw Error('صفحه تغییر کرده. افزونه را ببند و دوباره باز کن.');
    const ordered = targets.slice().sort((a,b) => a.day - b.day);
    if (!ordered.length || ordered.some(t => !Number.isInteger(t.day) || !days[t.day])) throw Error('حداقل یک روز را انتخاب کن.');
    const j = {signature, targets: ordered, own: new Set(), stop: false, waiting, opensAt: waiting ? null : opensAt, maxSubmits, minRateWait};
    checkScope(j);
    job = j;
    status = {running: true, note: 'در حال شروع', done: [], attempts: 0, polls: 0, lastMessage: '', chosen: {}};
    navigator.locks.request('ut-lunch-reserve-v1', {ifAvailable: true}, async lock => {
      if (!lock) throw Error('رزرو در تب دیگری از سامانه در حال اجراست.');
      await run(j);
    }).catch(error => {status.note = error.message;}).finally(() => {
      // Untick our own still-unsaved boxes so the page is left clean.
      for (const box of j.own) {
        if (box.isConnected && box.checked && box.dataset.prechecked?.toLowerCase() === 'false') {
          j.selecting = true;
          try { box.click(); } finally { j.selecting = false; }
        }
      }
      job = null;
      status.running = false;
    });
  }
  function stop(message) {
    if (job) {
      job.stop = true;
      job.wake?.();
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
