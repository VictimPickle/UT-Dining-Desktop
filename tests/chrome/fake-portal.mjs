import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// One main food per day. dd/fo feed the RAW id; date is the Persian label.
const DAYS = [
  { name: 'شنبه', date: '1405/09/14', dd: '2026_12_05', fo: '3093' },
  { name: 'یکشنبه', date: '1405/09/15', dd: '2026_12_06', fo: '3094' },
  { name: 'دوشنبه', date: '1405/09/16', dd: '2026_12_07', fo: '3095' },
  { name: 'سه‌شنبه', date: '1405/09/17', dd: '2026_12_08', fo: '3096' },
  { name: 'چهارشنبه', date: '1405/09/18', dd: '2026_12_09', fo: '3097' },
];
const REST = '203';
export const rawFor = i =>
  `rr0fp220dd${DAYS[i].dd}ppp00-00dt${DAYS[i].dd}ppp00-00me1dm1fo${DAYS[i].fo}` +
  `ftf2026_01_11ppp10-00ftt2026_01_11ppp15-59rest${REST}`;
const ALL_RAW = DAYS.map((_, i) => rawFor(i));

function boxHtml(i, { reserved, disabled, uuid }) {
  const id = `${rawFor(i)}---${uuid}`;
  const pre = reserved ? 'True' : 'False';
  const n = reserved ? '1' : '0';
  const checked = reserved ? ' checked' : '';
  const dis = disabled ? ' disabled="disabled"' : '';
  return `<div class="reserveFoodFoodDiv">
          <input type="checkbox" onchange="chechBoxChanged(this)" changed="false" class="reserveFoodCheckBox"
                 id="${id}" data-countchange="false" data-precount="${n}" data-count="${n}"
                 data-prechecked="${pre}" data-food-options=""${checked}${dis}>
          <div><label class="reserveFoodCheckBox" for="${id}">چلو کباب<span class="reserveFoodType">350,000</span></label></div>
        </div>`;
}

function dayBlock(i, { hasBoxes, reserved, disabled, uuid }) {
  const d = DAYS[i];
  const head = `<div class="dayContainer"><span class="day">${d.name}</span><span class="date">${d.date}</span></div>`;
  if (!hasBoxes) return head;
  const meal = `<div>
    <div class="reserveFoodMeal"><span class="TimeMeal">ناهار</span></div>
    <div class="WeekMeal">
      <label class="reserveFoodType">غذای اصلی</label>
      <div class="foodMainCnt">${boxHtml(i, { reserved, disabled, uuid })}</div>
    </div>
  </div>`;
  return head + meal;
}

// A reservation made within the last hideReservationsForMs is invisible to the menu,
// simulating a slow write that has not yet become visible to other requests.
function isReserved(raw) {
  if (!state.reserved.has(raw)) return false;
  const at = state.reservedAt.get(raw);
  return at === undefined || Date.now() - at >= state.hideReservationsForMs;
}

function isOpen() {
  return state.open || (state.openAt !== null && Date.now() + state.skewMs >= state.openAt);
}

function menuHtml(week, reserved) {
  // Current and next weeks must carry different top dates so the runner can tell them apart.
  const topDate = week === 'current' ? '1405/09/07' : DAYS[0].date;
  const phone = [];
  const desktop = [];
  const open = isOpen();
  for (let i = 0; i < DAYS.length; i++) {
    let hasBoxes = false, res = false, dis = false;
    if (week === 'current') { hasBoxes = true; dis = true; }
    else if (week === 'next' && (open || state.preview)) {
      hasBoxes = true;
      dis = !open;
      res = open && isReserved(rawFor(i));
    }
    phone.push(dayBlock(i, { hasBoxes, reserved: res, disabled: dis, uuid: `p${i}` }));
    desktop.push(dayBlock(i, { hasBoxes, reserved: res, disabled: dis, uuid: `d${i}` }));
  }
  return `<div id="TopDateDiv">روز هفته ${DAYS[0].name} ${topDate} ...</div>
<span id="reserveCredit">1,160,000</span>
<a id="PreWeek" href="#">هفته قبل</a><a id="CurrentWeek" href="#">این هفته</a><a id="NextWeek" href="#">هفته بعد</a>
<div class="PhoneView">${phone.join('')}</div>
<div class="DesktopView" style="display:none">${desktop.join('')}</div>`;
}

const messageScript = ([text, ok]) =>
  `<script>message.push(${JSON.stringify(text)}); message.push(${JSON.stringify(ok)});</script>`;

const state = {
  week: 'current',
  open: false,
  preview: false,
  openAt: null,
  skewMs: 0,
  landOnly: null,
  failIndex: 0,
  failMsg: 'خطای همزمانی',
  indexStatus: null,
  retryAfter: null,
  reserveOnError: false,
  failPolls: 0,
  hideReservationsForMs: 0,
  delayMs: 0,
  reserved: new Set(),
  reservedAt: new Map(),
  log: [],
};

const PAGE = `<!doctype html>
<html lang="fa" dir="rtl">
<head><meta charset="utf-8"><title>رزرو غذا</title>
<script src="/jquery.js"></script></head>
<body>
<select id="PersonGroup"><option value="283" selected>دانشجویان</option></select>
<select id="Restaurant"><option value="203" selected>رستوران مرکزی</option></select>
<select id="EWalletId"><option value="1" selected>کیف پول</option></select>
<div id="mainTable"></div>
<button id="btnReg2" class="btnRegClass" type="button">ثبت رزرو</button>
<script>
var message = [];
function getReservePage() {
  $.ajax({ url: '/Reserves/GetReservePage', type: 'post', dataType: 'html',
    data: { personGroupId: $('#PersonGroup').val(), restId: $('#Restaurant').val(), isKiosk: false },
    success: showReservePage });
}
function getCurrentWeek() {
  $.ajax({ url: '/Reserves/GetCurrentReservePage', type: 'post', dataType: 'html',
    data: { personGroupId: $('#PersonGroup').val(), restId: $('#Restaurant').val(), isKiosk: false },
    success: showReservePage });
}
function getNextWeek() {
  $.ajax({ url: '/Reserves/GetNextReservePage', type: 'post', dataType: 'html',
    data: { personGroupId: $('#PersonGroup').val(), restId: $('#Restaurant').val(), isKiosk: false },
    success: showReservePage });
}
function showReservePage(data) {
  $('#mainTable').html(data);
  $('#CurrentWeek').off('click').on('click', function (e) { e.preventDefault(); getCurrentWeek(); });
  $('#NextWeek').off('click').on('click', function (e) { e.preventDefault(); getNextWeek(); });
}
function chechBoxChanged(el) {
  var pre = (el.getAttribute('data-prechecked') || '').toLowerCase();
  if (el.checked !== (pre === 'true')) {
    el.setAttribute('changed', 'true');
    el.setAttribute('data-count', '1');
  } else {
    el.setAttribute('changed', 'false');
    el.setAttribute('data-count', el.getAttribute('data-precount'));
  }
}
$(function () {
  $('#btnReg2').on('click', function () {
    var dataId = [];
    $('.reserveFoodCheckBox[changed=true]').each(function () {
      var el = this;
      var raw = el.id.split('---')[0];
      dataId.push(raw + (el.checked ? 't' : 'f') + 'fco' + el.getAttribute('data-count') +
        'pco' + el.getAttribute('data-precount') + 'options||diet:0');
    });
    if (!dataId.length) return;
    message.length = 0;
    $.ajax({ type: 'post', url: '/Reserves/Index',
      data: { DataId: dataId, type: 'Index', personGroupId: $('#PersonGroup').val(),
        restId: $('#Restaurant').val(), firstEWalletId: $('#EWalletId').val() },
      success: function (data) { showReservePage(data); } });
  });
});
</script>
</body>
</html>`;

function parseBody(raw) {
  const out = {};
  for (const pair of raw.split('&')) {
    if (!pair) continue;
    const eq = pair.indexOf('=');
    const k = decodeURIComponent(eq < 0 ? pair : pair.slice(0, eq)).replace(/\[\]$/, '');
    const v = eq < 0 ? '' : decodeURIComponent(pair.slice(eq + 1));
    (out[k] ||= []).push(v);
  }
  return out;
}

function send(res, status, body, headers = {}) {
  // The server clock is Date.now() + skewMs; every response carries it in the Date header.
  res.writeHead(status, { 'Content-Type': 'text/html; charset=utf-8', Date: new Date(Date.now() + state.skewMs).toUTCString(), ...headers });
  res.end(body);
}

// landOnly, when set, restricts which days a write lands on (array of day indexes).
function land(raw) {
  if (state.landOnly !== null && !state.landOnly.includes(ALL_RAW.indexOf(raw))) return;
  state.reserved.add(raw);
  state.reservedAt.set(raw, Date.now());
}

function handleIndex(body) {
  const data = parseBody(body);
  const items = data['DataId'] || [];
  const headers = {};
  if (state.openAt !== null && Date.now() + state.skewMs < state.openAt) {
    return { status: 200, body: menuHtml(state.week, state.reserved) + messageScript(['زمان رزرو هنوز شروع نشده', 'false']) };
  }
  if (state.indexStatus !== null) {
    if (state.retryAfter !== null) headers['Retry-After'] = String(state.retryAfter);
    const s = state.indexStatus;
    state.indexStatus = null;
    state.retryAfter = null;
    if (state.reserveOnError) {
      for (const item of items) {
        const m = /fco/.exec(item);
        if (!m) continue;
        const raw = item.slice(0, m.index - 1);
        if (item[m.index - 1] === 't') land(raw);
      }
    }
    return { status: s, body: '', headers };
  }
  if (state.failIndex > 0) {
    state.failIndex--;
    return { status: 200, body: menuHtml(state.week, state.reserved) + messageScript([state.failMsg, 'false']) };
  }
  for (const item of items) {
    const m = /fco/.exec(item);
    if (!m) continue;
    const raw = item.slice(0, m.index - 1);
    if (item[m.index - 1] === 't') land(raw);
  }
  return { status: 200, body: menuHtml(state.week, state.reserved) + messageScript(['رزرو با موفقیت ثبت شد', 'true']) };
}

export async function startPortal() {
  Object.assign(state, {
    week: 'current', open: false, preview: false, openAt: null, skewMs: 0, landOnly: null,
    failIndex: 0, failMsg: 'خطای همزمانی',
    indexStatus: null, retryAfter: null, reserveOnError: false, failPolls: 0, hideReservationsForMs: 0, delayMs: 0,
  });
  state.reserved.clear();
  state.reservedAt.clear();
  state.log.length = 0;
  const server = http.createServer((req, res) => {
    const url = new URL(req.url, 'http://localhost');
    const record = () => {
      const chunks = [];
      req.on('data', c => chunks.push(c));
      req.on('end', async () => {
        const body = Buffer.concat(chunks).toString('utf8');
        const entry = { path: url.pathname, body, t: Date.now(), serverT: Date.now() + state.skewMs };
        state.log.push(entry);
        if (state.delayMs) await new Promise(r => setTimeout(r, state.delayMs));
        const p = url.pathname;
        if (p === '/Reserves/GetReservePage') send(res, 200, menuHtml(state.week, state.reserved));
        else if (p === '/Reserves/GetCurrentReservePage') {
          if (state.failPolls > 0) { state.failPolls--; return send(res, 503, 'service unavailable'); }
          state.week = 'current';
          send(res, 200, menuHtml('current', state.reserved));
        }
        else if (p === '/Reserves/GetNextReservePage') {
          if (state.failPolls > 0) { state.failPolls--; return send(res, 503, 'service unavailable'); }
          state.week = 'next';
          send(res, 200, menuHtml('next', state.reserved));
        }
        else if (p === '/Reserves/Index') { const r = handleIndex(body); send(res, r.status, r.body, r.headers); }
        else send(res, 404, 'not found');
        entry.end = Date.now();
      });
    };
    if (req.method === 'HEAD') {
      if (url.pathname === '/Reserves') return send(res, 200, '');
      return send(res, 404, '');
    }
    if (req.method === 'GET') {
      if (url.pathname === '/Reserves') return send(res, 200, PAGE);
      if (url.pathname === '/jquery.js') {
        readFile(path.join(__dirname, 'node_modules/jquery/dist/jquery.min.js'))
          .then(b => send(res, 200, b.toString('utf8'), { 'Content-Type': 'application/javascript' }))
          .catch(() => send(res, 404, 'no jquery'));
        return;
      }
      return send(res, 404, 'not found');
    }
    if (req.method === 'POST') return record();
    send(res, 405, 'method not allowed');
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const port = server.address().port;
  return {
    url: `http://127.0.0.1:${port}`,
    control: opts => Object.assign(state, opts),
    log: () => state.log,
    reserved: () => new Set(state.reserved),
    close: () => new Promise(resolve => server.close(resolve)),
  };
}
