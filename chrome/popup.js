const el = id => document.getElementById(id);
const days = ['شنبه', 'یکشنبه', 'دوشنبه', 'سه‌شنبه', 'چهارشنبه'];
let tabId, menu, timer, lastRunning;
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
  el('location').textContent = [menu.restaurant, menu.week && 'هفتهٔ ' + menu.week].filter(Boolean).join(' · ');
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
  if (state.attempts) summary.push('دفعات ارسال ثبت: ' + state.attempts.toLocaleString('fa'));
  if (state.done.length) summary.push('تأییدشده: ' + state.done.join('، '));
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
  try {
    const targets = [...el('days').children].flatMap((row, day) => row.querySelector('input').checked ?
      [{day, key:row.querySelector('select')?.value || ''}] : []);
    await call('start', {signature:menu.signature, targets});
    await sync();
  } catch (error) {problem(error);}
  finally {el('start').disabled = false;}
};
el('stop').onclick = async () => {try {await call('stop'); await sync();} catch (error) {problem(error);}};
(async () => {
  const [tab] = await chrome.tabs.query({active:true, currentWindow:true});
  if (!/^https:\/\/dining2?\.ut\.ac\.ir\/reserves(?:\/index)?\/?(?:[?#]|$)/i.test(tab?.url || '')) {
    throw Error('افزونه را روی تب رزرو غذای دانشگاه تهران باز کن.');
  }
  tabId = tab.id;
  await execute({files:['runner.js']});
  await sync();
  timer = setInterval(() => {
    if (lastRunning) sync().catch(error => {clearInterval(timer); problem(error);});
  }, 900);
})().catch(problem);
