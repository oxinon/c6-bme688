/* Gemeinsame Helfer der Seiten (aus head.html / common.js der Core2-Vorlage, auf den NanoC6 gekuerzt). */
const $ = id => document.getElementById(id);
function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c])); }
function cv(n) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim(); }
function setText(id, text) { const e = $(id); if (e && e.textContent !== text) e.textContent = text; }
function badge(el, text, kind) { if (el) { el.className = 'pill ' + (kind || ''); el.innerHTML = '<i></i>' + esc(text); } }
function clockTick() { setText('clock', new Date().toLocaleTimeString(LOCALE, {hour: '2-digit', minute: '2-digit'})); }

/* Linien ueber der Uhrzeit, mit Luecken (y = null) und Ablesen per Maus/Finger.
   series: [{name, color, dash, pts: [{x: ms, y}]}], t0/t1: Achse in ms, opt: {dec, unit, minSpan, min, max} */
function timeChart(id, series, t0, t1, opt) {
  const c = $(id); if (!c || !c.clientWidth) return;
  c._args = [id, series, t0, t1, opt];
  if (!c._hover) {
    c._hover = true;
    c.addEventListener('pointermove', e => { c._mx = e.offsetX; timeChart(...c._args); });
    c.addEventListener('pointerleave', () => { c._mx = null; timeChart(...c._args); });
  }
  const dpr = window.devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight;
  if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
  const g = c.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
  g.font = '11px Inter, system-ui, sans-serif';
  const L = 52, R = 10, T = 24, B = 20, pw = w - L - R, ph = h - T - B, muted = cv('--muted');
  let lo = Infinity, hi = -Infinity;
  series.forEach(s => s.pts.forEach(p => { if (p.y != null) { lo = Math.min(lo, p.y); hi = Math.max(hi, p.y); } }));
  if (!isFinite(lo)) { g.fillStyle = muted; g.textAlign = 'center'; g.fillText(t('waiting for data…'), L + pw / 2, T + ph / 2); return; }
  if (opt.min != null) { lo = opt.min; hi = opt.max; }
  else {
    const ms = opt.minSpan || 1;
    if (hi - lo < ms) { const m = (hi + lo) / 2; lo = m - ms / 2; hi = m + ms / 2; }
    const pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
  }
  const X = x => L + (x - t0) / (t1 - t0) * pw, Y = v => T + (1 - (v - lo) / (hi - lo)) * ph;
  g.lineWidth = 1; g.strokeStyle = cv('--grid'); g.fillStyle = muted; g.textAlign = 'right';
  for (let i = 0; i <= 4; i++) {
    const v = lo + (hi - lo) * i / 4, y = Y(v);
    g.beginPath(); g.moveTo(L, y); g.lineTo(L + pw, y); g.stroke(); g.fillText(fmt(v, opt.dec), L - 6, y + 3);
  }
  // Zeitmarken auf runden Uhrzeiten
  const mins = (t1 - t0) / 60000, step = ([1, 2, 5, 10, 15, 30, 60, 120, 180, 240, 360].find(s => s >= mins / 5) || 360) * 60000;
  const tz = new Date().getTimezoneOffset() * 60000;
  const hm = ms => new Date(ms).toLocaleTimeString(LOCALE, {hour: '2-digit', minute: '2-digit'});
  g.textAlign = 'center';
  for (let x = Math.ceil((t0 - tz) / step) * step + tz; x <= t1; x += step) g.fillText(hm(x), Math.min(Math.max(X(x), L + 14), L + pw - 14), h - 5);
  series.forEach(s => {
    g.strokeStyle = g.fillStyle = s.color; g.lineWidth = 1.8; g.lineJoin = 'round'; g.setLineDash(s.dash ? [6, 4] : []); g.beginPath();
    let pen = false, last = null, n = 0;
    s.pts.forEach(p => {
      if (p.y == null) { pen = false; return; }
      const x = X(p.x), y = Y(p.y); if (pen) g.lineTo(x, y); else g.moveTo(x, y); pen = true; last = [x, y]; n++;
    });
    g.stroke(); g.setLineDash([]);
    if (last) { g.beginPath(); g.arc(last[0], last[1], 2.5, 0, 7); g.fill(); }
  });
  // Legende bzw. abgelesene Werte
  let hx = null;
  if (c._mx != null && c._mx >= L) {
    const want = t0 + (c._mx - L) / pw * (t1 - t0); let best = Infinity;
    series.forEach(s => s.pts.forEach(p => { const d = Math.abs(p.x - want); if (p.y != null && d < best) { best = d; hx = p.x; } }));
  }
  if (hx != null) { g.strokeStyle = muted; g.lineWidth = 1; g.beginPath(); g.moveTo(X(hx), T); g.lineTo(X(hx), T + ph); g.stroke(); }
  g.textAlign = 'left'; let lx = L; const text = cv('--text-secondary');
  if (hx != null) { g.fillStyle = text; const s = new Date(hx).toLocaleTimeString(LOCALE); g.fillText(s, lx, 14); lx += g.measureText(s).width + 12; }
  series.forEach(s => {
    let lab = series.length > 1 ? s.name : '';
    if (hx != null) {
      let p = null; s.pts.forEach(q => { if (q.y != null && (!p || Math.abs(q.x - hx) < Math.abs(p.x - hx))) p = q; });
      if (!p || Math.abs(p.x - hx) > (t1 - t0) / 20) return;
      g.fillStyle = s.color; g.beginPath(); g.arc(X(p.x), Y(p.y), 3.5, 0, 7); g.fill();
      lab += (lab ? ' ' : '') + fmt(p.y, opt.dec) + ' ' + opt.unit;
    } else if (!lab) return;
    g.strokeStyle = s.color; g.lineWidth = 2; g.setLineDash(s.dash ? [5, 3] : []);
    g.beginPath(); g.moveTo(lx, 10); g.lineTo(lx + 14, 10); g.stroke(); g.setLineDash([]);
    g.fillStyle = text; g.fillText(lab, lx + 19, 14); lx += 31 + g.measureText(lab).width;
  });
}
