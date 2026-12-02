(function () {
  if (window.utLunchTiming) return;

  const RAW_RE = /^rr\d+fp(\d+)dd(\d{4}_\d{2}_\d{2})ppp.*?me(\d+)dm(\d+)fo(\d+)ftf.*?rest(\d+)$/;

  // server clock sat in [date, date+1000) at some local time in [t0, t1]
  function offsetFromSamples(samples) {
    if (!samples.length) throw new Error('no samples');
    let lo = -Infinity, hi = Infinity;
    const mids = [];
    let widest = 0;
    for (const s of samples) {
      const a = s.date - s.t1;
      const b = s.date + 1000 - s.t0;
      lo = Math.max(lo, a);
      hi = Math.min(hi, b);
      mids.push((a + b) / 2);
      widest = Math.max(widest, b - a);
    }
    if (lo <= hi) return { offset: (lo + hi) / 2, error: (hi - lo) / 2, consistent: true };
    return { offset: median(mids), error: widest / 2, consistent: false };
  }

  function median(arr) {
    const s = [...arr].sort((x, y) => x - y);
    const m = s.length >> 1;
    return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
  }

  async function measureOffset(url, { count = 8, gapMs = 125, fetchImpl = fetch } = {}) {
    const samples = [];
    for (let i = 0; i < count; i++) {
      const t0 = Date.now();
      const res = await fetchImpl(url, { method: 'HEAD', cache: 'no-store' });
      const t1 = Date.now();
      const date = Date.parse(res.headers.get('Date'));
      if (Number.isFinite(date)) samples.push({ t0, t1, date });
      if (i < count - 1) await new Promise(r => setTimeout(r, gapMs));
    }
    if (samples.length < 3) throw new Error('not enough Date headers');
    return { ...offsetFromSamples(samples), samples };
  }

  function buildDataId(raw) {
    if (!RAW_RE.test(raw)) throw new Error('شناسهٔ غذا نامعتبر است.');
    return raw + 'tfco1pco0options||diet:0';
  }

  window.utLunchTiming = { offsetFromSamples, measureOffset, buildDataId };
})();
