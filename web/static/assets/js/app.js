/* NanoC6-BME688-Station: Kopfzeile, Live-Werte, Verlauf, Remote-Station.
   CFG (poll_ms, remote_ip, dp_offset, sensor) setzt der Webserver in head.html ein.
   T/H/P kommen mit jeder Abfrage, Gas/IAQ nur, wenn gas_seq sich geaendert hat. */
const CHART_MAX_MIN = 1440, MAX_POINTS = 400, DASH = '–';
let rangeMin = 10;
const src = {local: {tph: [], gas: [], seq: null}, remote: {tph: [], gas: [], seq: null}};
const dpBuf = [];

function classifyIaq(s) {
  if (s == null) return [t('Calibrating'), '', ''];
  if (s >= 80) return [t('Excellent'), 'ok', '--ok'];
  if (s >= 60) return [t('Good'), 'ok', '--ok'];
  if (s >= 40) return [t('Moderate'), 'warn', '--warn'];
  if (s >= 20) return [t('Poor'), 'warn', '--serious'];
  return [t('Very poor'), 'bad', '--error'];
}
function onRangeChange() { rangeMin = parseInt($('range-select').value, 10); renderCharts(); }
function trim(buf, now) {
  const cut = now - CHART_MAX_MIN * 60000; let i = 0;
  while (i < buf.length && buf[i].t < cut) i++;
  if (i) buf.splice(0, i);
}
function ingest(which, s, now) {
  const b = s.bme680 || {}, q = s.iaq || {}, d = src[which];
  if (b.ok && b.temperature != null) d.tph.push({t: now, temp: b.temperature, hum: b.humidity, pres: b.pressure});
  if (b.gas != null && (b.gas_seq == null || b.gas_seq !== d.seq)) { d.seq = b.gas_seq; d.gas.push({t: now, gas: b.gas / 1000, iaq: q.score}); }
  trim(d.tph, now); trim(d.gas, now);
  if (which === 'remote') addDiff(now);
}
// neuester Remote- mit neuestem lokalen Druck, nur wenn beide frisch sind
function addDiff(now) {
  const l = src.local.tph[src.local.tph.length - 1], r = src.remote.tph[src.remote.tph.length - 1];
  if (!l || !r || l.pres == null || r.pres == null) return;
  const fresh = Math.max(CFG.poll_ms * 1.5, 3000);
  if (now - l.t > fresh || now - r.t > fresh) return;
  dpBuf.push({t: now, dp: (l.pres - r.pres) * 100 + CFG.dp_offset}); trim(dpBuf, now);
}
// Mittelwerte je Zeitfenster; fehlende Zeiten ergeben eine Luecke statt einer geraden Linie
function points(buf, key, now, gapMs) {
  const start = now - rangeMin * 60000, bucket = rangeMin * 60000 / MAX_POINTS, gap = Math.max(gapMs, bucket * 3), out = [];
  let cur = null, sx = 0, sy = 0, n = 0, last = null, lastGap = 0;
  const flush = () => { if (n) out.push({x: sx / n, y: sy / n}); sx = sy = n = 0; };
  for (const p of buf) {
    const v = p[key]; if (p.t < start || v == null) continue;
    // Punkte aus dem 24-h-Log (p.gap) liegen weiter auseinander als die Live-Werte
    const g = Math.max(gap, p.gap || 0, lastGap); lastGap = p.gap || 0;
    if (last != null && p.t - last > g) { flush(); out.push({x: last + 1, y: null}); cur = null; }
    const b = Math.floor((p.t - start) / bucket); if (b !== cur) { flush(); cur = b; }
    sx += p.t; sy += v; n++; last = p.t;
  }
  flush(); return out;
}
function renderCharts() {
  if (!$('chart-temp') || CFG.sensor === 'none') return;
  const now = Date.now(), t0 = now - rangeMin * 60000, tphGap = Math.max(CFG.poll_ms * 4, 10000), gasGap = Math.max(CFG.gas_ms * 3, 30000);
  const draw = (id, kind, key, gap, opt, withRemote) => {
    const s = [{name: t('Local'), color: cv('--s1'), pts: points(src.local[kind], key, now, gap)}];
    if (withRemote && CFG.remote_ip) s.push({name: t('Remote'), color: cv('--s2'), dash: true, pts: points(src.remote[kind], key, now, gap)});
    timeChart(id, s, t0, now, opt);
  };
  draw('chart-temp', 'tph', 'temp', tphGap, {dec: 2, unit: '°C', minSpan: 0.5}, true);
  draw('chart-hum', 'tph', 'hum', tphGap, {dec: 1, unit: '%', minSpan: 2}, true);
  draw('chart-pres', 'tph', 'pres', tphGap, {dec: 2, unit: 'hPa', minSpan: 0.4}, true);
  draw('chart-iaq', 'gas', 'iaq', gasGap, {dec: 0, unit: '', min: 0, max: 100}, true);
  draw('chart-gas', 'gas', 'gas', gasGap, {dec: 1, unit: 'kΩ', minSpan: 1}, false);
  if (CFG.remote_ip) timeChart('chart-dp', [{name: '', color: cv('--s3'), pts: points(dpBuf, 'dp', now, tphGap)}], t0, now, {dec: 1, unit: 'Pa', minSpan: 4});
}
function fillMetrics(p, s) {
  const b = s.bme680 || {}, q = s.iaq || {};
  const set = (k, v, d, u) => { const e = $(p + '-' + k); if (e) e.innerHTML = v == null ? DASH : fmt(v, d) + ' <small>' + u + '</small>'; };
  set('temp', b.temperature, 2, '°C'); set('hum', b.humidity, 1, '%'); set('pres', b.pressure, 1, 'hPa'); set('gas', b.gas == null ? null : b.gas / 1000, 1, 'kΩ');
  const e = $(p + '-iaq'), c = classifyIaq(q.score);
  if (e) { e.innerHTML = (q.score == null ? '' : Math.round(q.score) + ' ') + '<small>' + esc(c[0]) + '</small>'; e.style.color = c[2] ? 'var(' + c[2] + ')' : ''; }
}
function header(s) {
  const m = s.wifi_mode;
  badge($('wifi-badge'), m === 'WiFi' ? t('WiFi connected') : m === 'AP' ? t('Access point') : m === 'lost' ? t('Reconnecting') : 'WiFi', m === 'WiFi' ? 'ok' : m === 'AP' ? 'info' : m === 'lost' ? 'bad' : '');
  const none = CFG.sensor === 'none', ok = (s.bme680 || {}).ok, c = classifyIaq((s.iaq || {}).score);
  badge($('sensor-badge'), none ? t('No sensor') : ok ? t('Sensor OK') : s.sensor_error ? t('Sensor error') : 'Sensor', ok ? 'ok' : s.sensor_error ? 'bad' : '');
  $('sensor-badge').title = s.sensor_error || '';
  setText('hubCount', none ? t('No sensor') : !ok ? t('Sensor error') : s.iaq.score == null ? c[0] : t('Air') + ': ' + c[0]);
  $('hubDot').className = 'status-dot ' + (none ? '' : ok ? c[1] : 'bad');
  if (s.wifi_ip) setText('my-ip', s.wifi_ip);
  if (s.mem_free != null) document.querySelectorAll('.mem-free').forEach(e => { e.textContent = Math.round(s.mem_free / 1024) + ' KB'; });
}
function details(s) {
  const q = s.iaq || {}, conf = Math.round(q.confidence || 0);
  setText('iaq-conf', conf + ' %');
  if ($('iaq-confidence-badge')) badge($('iaq-confidence-badge'), conf >= 100 ? t('Calibrated') : t('Calibration {n} %', {n: conf}), conf >= 100 ? 'ok' : 'info');
  setText('iaq-mode-label', q.mode === 'rolling' ? t('Rolling') : q.mode === 'fixed' ? t('Fixed') : DASH);
  const b = s.buffer, l = s.log;
  if (b) {
    setText('buf-info', t('{a} of {b} rows, {c} of {d} min', {a: b.rows, b: b.capacity, c: fmt(b.rows * b.interval_s / 60, 1), d: b.minutes}) + (b.dropped ? ', ' + t('{n} lost', {n: b.dropped}) : ''));
    setText('buf-fetch', b.fetch_age_s == null ? t('never') : b.fetch_age_s < 120 ? t('{n} s ago', {n: b.fetch_age_s}) : t('{n} min ago', {n: Math.round(b.fetch_age_s / 60)}));
  }
  if (l) setText('log-info', t('{a} of {b} rows, every {c} s', {a: l.rows, b: l.capacity, c: l.interval_s}));
}

// 24-h-Log der Station einmal beim Oeffnen laden und vor die Live-Werte setzen
async function loadHistory(tries) {
  if (!CFG.log || CFG.sensor === 'none' || !$('chart-temp')) return;
  try {
    const r = await fetch('/api/history', {cache: 'no-store'}); if (!r.ok) throw 0;
    const now = Date.now(), h = await r.json(), gap = h.interval_s * 2500;
    const old = {local: {tph: [], gas: []}, remote: {tph: [], gas: []}}, dp = [];
    for (const [age, ...v] of h.rows) {
      const tm = now - age * 1000 - h.interval_s * 500;            // Mitte des Mittelungs-Fensters
      if (age < 0 || age > CHART_MAX_MIN * 60) continue;           // Uhr wurde inzwischen gestellt
      const add = (which, o) => {
        if (v[o] != null) old[which].tph.push({t: tm, gap, temp: v[o] / 100, hum: v[o + 1] / 100, pres: v[o + 2] / 100 + 800});
        if (v[o + 3] != null) old[which].gas.push({t: tm, gap, gas: v[o + 3] / 1000, iaq: v[o + 4]});
      };
      add('local', 0);
      if (CFG.remote_ip) {
        add('remote', 5);
        if (v[2] != null && v[7] != null) dp.push({t: tm, gap, dp: v[2] - v[7] + CFG.dp_offset});
      }
    }
    const put = (buf, o) => { const first = buf.length ? buf[0].t : Infinity; buf.unshift(...o.filter(p => p.t < first)); };
    for (const w of ['local', 'remote']) { put(src[w].tph, old[w].tph); put(src[w].gas, old[w].gas); }
    put(dpBuf, dp);
    renderCharts();
  } catch (e) { if (tries > 1) setTimeout(() => loadHistory(tries - 1), 5000); }
}

let localBusy = false, remoteBusy = false, fails = 0;
async function getStatus(url, ms) {
  const ac = new AbortController(), tm = setTimeout(() => ac.abort(), ms);
  try { return await (await fetch(url, {cache: 'no-store', signal: ac.signal})).json(); } finally { clearTimeout(tm); }
}
async function updateStatus() {
  if (localBusy) return; localBusy = true;
  try {
    const s = await getStatus('/api/status', 8000); fails = 0;
    header(s); fillMetrics('m', s); details(s);
    if (CFG.sensor !== 'none' && $('chart-temp')) { ingest('local', s, Date.now()); renderCharts(); }
  } catch (e) {
    if (++fails >= 3) { badge($('wifi-badge'), t('Not reachable'), 'bad'); $('hubDot').className = 'status-dot bad'; setText('hubCount', t('Not reachable')); }
  } finally { localBusy = false; }
}
async function updateRemote() {
  if (!CFG.remote_ip || remoteBusy || !$('remote-card')) return; remoteBusy = true;
  try {
    const s = await getStatus('http://' + CFG.remote_ip + '/api/status', Math.max(1500, CFG.poll_ms - 200)), ok = (s.bme680 || {}).ok;
    setText('r-name', s.device_name || CFG.remote_ip); badge($('r-badge'), ok ? 'Online' : t('Sensor error'), ok ? 'ok' : 'bad');
    fillMetrics('r', s); ingest('remote', s, Date.now());
  } catch (e) { badge($('r-badge'), 'Offline', 'bad'); } finally { remoteBusy = false; }
}
async function recalibrate() {
  try {
    const r = await fetch('/recalibrate', {method: 'POST'}); if (!r.ok) throw 0;
    setText('recalibrate-status', t('Recalibration started, the confidence counts up again.'));
  } catch (e) { setText('recalibrate-status', t('Station not reachable.')); }
}
if (CFG.remote_ip && $('remote-card')) { $('remote-card').hidden = false; $('dp-block').hidden = false; setText('r-ip', CFG.remote_ip); setText('r-name', CFG.remote_ip); }
if ($('setForm')) $('setForm').addEventListener('submit', () => setText('status', t('Saving, the station restarts.')));
updateStatus(); updateRemote(); loadHistory(3);
setInterval(updateStatus, CFG.poll_ms); setInterval(updateRemote, CFG.poll_ms);
window.addEventListener('resize', renderCharts); window.addEventListener('themechange', renderCharts);
