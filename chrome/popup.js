const el = id => document.getElementById(id);
const days = ['شنبه', 'یکشنبه', 'دوشنبه', 'سه‌شنبه', 'چهارشنبه'];
let tabId, menu, timer, lastRunning;
// Next local occurrence of hhmm: today if still ahead, otherwise tomorrow.
function nextOccurrence(hhmm, now = new Date()) {
  if (!hhmm) return null;
  const [h, m] = hhmm.split(':').map(Number);
  const target = new Date(now.getFullYear(), now.getMonth(), now.getDate(), h, m, 0, 0);
  // A time up to 30 min ago is a late start, not tomorrow's opening.
  if (target < now - 30 * 60 * 1000) target.setDate(target.getDate() + 1);
  return target.getTime();
}
window.nextOccurrence = nextOccurrence;
async function execute(spec) {
  const [frame] = await chrome.scripting.executeScript({target:{tabId}, world:'MAIN', ...spec});
  return frame.result;
}
async function call(method, arg) {
  const response = await execute({func: (method, arg) => {
    try { return {value: window.utLunchQueueV1[method](arg) ?? null}; }
    catch (error) { return {error: error.message}; }
  }, args: [method, arg ?? null]});
  if (response.error) throw Error(response.error);
  return response.value;
}
async function loadChoices() {
  const old = [...el('days').children].map(row => ({
    checked: row.querySelector('input').checked, key: row.querySelector('select')?.value
  }));
  menu = await call('catalog');
  el('location').textContent = [menu.meal, menu.restaurant, menu.week && 'هفتهٔ ' + menu.week].filter(Boolean).join(' · ');
  el('days').textContent = '';
  days.forEach((day, i) => {
    const row = document.createElement('div'), label = document.createElement('label');
    const check = document.createElement('input');
    row.className = 'row';
    check.type = 'checkbox';
    check.checked = old[i]?.checked ?? true;
    label.append(check, day);
    row.append(label);
    const foods = menu.menu[i];
    if (foods.length) {
      const select = document.createElement('select');
      select.setAttribute('aria-label', 'غذای ' + day);
      for (const food of foods) select.add(new Option((food.reserved ? 'رزرو شده · ' : '') + food.label, food.key));
      select.value = foods.find(f => f.key === old[i]?.key)?.key || foods.find(f => f.reserved)?.key || foods[0].key;
      row.append(select);
    } else {
      // Menu not published yet: the runner will pick the first main food.
      const note = document.createElement('small');
      note.className = 'menu-note';
      note.textContent = 'منو هنوز منتشر نشده؛ اولین غذای اصلی رزرو می‌شود';
      row.append(note);
    }
    el('days').append(row);
  });
}
async function sync() {
  const state = await call('state');
  const needsChoices = state.running !== lastRunning && !state.running;
  lastRunning = state.running;
  el('choices').hidden = state.running;
  el('stop').hidden = !state.running;
  el('note').textContent = state.note;
  const summary = [];
  if (state.lastChecked) summary.push('آخرین بررسی: ' + new Date(state.lastChecked).toLocaleTimeString('fa-IR'));
  summary.push('دفعات ارسال ثبت: ' + (state.attempts ?? 0).toLocaleString('fa'));
  summary.push('دفعات بررسی: ' + (state.polls ?? 0).toLocaleString('fa'));
  if (state.done.length) summary.push('تأییدشده: ' + state.done.join('، '));
  if (state.lastMessage) summary.push('پیام سامانه: ' + state.lastMessage);
  for (const [day, label] of Object.entries(state.chosen || {})) summary.push(days[day] + ': ' + label);
  el('progress').textContent = summary.join(' | ');
  if (needsChoices) {
    try { await loadChoices(); }
    catch (error) {
      el('choices').hidden = true;
      el('note').textContent = [state.note, error.message].filter(Boolean).join(' ');
    }
  }
}
function problem(error) {
  el('note').textContent = error.message;
}
el('choices').onsubmit = async e => {
  e.preventDefault();
  el('start').disabled = true;
  el('wait').disabled = true;
  try {
    const targets = [...el('days').children].flatMap((row, day) => row.querySelector('input').checked ?
      [{day, key:row.querySelector('select')?.value || ''}] : []);
    const opensAt = nextOccurrence(el('opensAt').value);
    localStorage.setItem('utLunchOpensAt', el('opensAt').value);
    await call('start', {signature:menu.signature, targets, opensAt, waiting:e.submitter?.id === 'wait'});
    await sync();
  } catch (error) {problem(error);}
  finally {el('start').disabled = false; el('wait').disabled = false;}
};
el('stop').onclick = async () => {try {await call('stop'); await sync();} catch (error) {problem(error);}};
(async () => {
  const [tab] = await chrome.tabs.query({active:true, currentWindow:true});
  if (!/^https:\/\/dining2?\.ut\.ac\.ir\/reserves(?:\/index)?\/?(?:[?#]|$)/i.test(tab?.url || '')) {
    throw Error('افزونه را روی تب رزرو غذای دانشگاه تهران باز کن.');
  }
  tabId = tab.id;
  el('opensAt').value = localStorage.getItem('utLunchOpensAt') || '';
  await execute({files:['timing.js','runner.js']});
  await sync();
  timer = setInterval(() => {
    if (lastRunning) sync().catch(error => {clearInterval(timer); problem(error);});
  }, 900);
})().catch(problem);
