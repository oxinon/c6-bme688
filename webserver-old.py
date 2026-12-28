"""
Lightweight HTTP server built on uasyncio, no external dependencies.

Sensor-only fork of the original NanoC6 "sync switch" webserver.py: all
relay/switch/partner-sync UI and routes have been removed. This board does
one job - a full BME680/688 settings + live dashboard page.

Provides:
  GET  /                -> HTML settings + live sensor dashboard page
  POST /save             -> Saves the configuration (form submit, then reboots)
  GET  /api/status       -> Current sensor state as JSON
  POST /recalibrate      -> Resets the BME688/IAQ baseline immediately

Wiring to main.py is done via the module-level callables below (set by
main.py before webserver.run() is started).
"""

import uasyncio as asyncio
import ujson as json

get_state = None       # -> dict with current readings/status
cfg_load = None        # -> config.load
cfg_save = None        # -> config.save
iaq_reset = None        # -> resets the IAQ baseline


def _url_decode(s):
    s = s.replace('+', ' ')
    result = ''
    i = 0
    while i < len(s):
        if s[i] == '%' and i + 2 < len(s):
            try:
                result += chr(int(s[i + 1:i + 3], 16))
                i += 3
                continue
            except ValueError:
                pass
        result += s[i]
        i += 1
    return result


def _parse_form(body):
    fields = {}
    for part in body.split('&'):
        if '=' in part:
            k, v = part.split('=', 1)
            fields[_url_decode(k)] = _url_decode(v)
    return fields


def _parse_query(path):
    if '?' not in path:
        return path, {}
    base, qs = path.split('?', 1)
    fields = {}
    for part in qs.split('&'):
        if '=' in part:
            k, v = part.split('=', 1)
            fields[_url_decode(k)] = _url_decode(v)
    return base, fields


PAGE_HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__DEVICE_NAME__ - BME688 Station</title>
<script src="/chart.min.js"></script>
<style>
  :root { color-scheme: dark; }
  body { font-family: -apple-system, Segoe UI, Roboto, sans-serif; background:#111318; color:#eee;
         margin:0; padding:20px; max-width:900px; margin-inline:auto; box-sizing:border-box; }
  h1 { font-size:1.3rem; }
  h2 { font-size:1rem; color:#9ad; margin-top:28px; border-bottom:1px solid #333; padding-bottom:6px; }
  label { display:block; margin-top:10px; font-size:0.85rem; color:#bbb; }
  input, select { width:100%; box-sizing:border-box; padding:8px; margin-top:4px; border-radius:6px;
                  border:1px solid #333; background:#1c1f26; color:#eee; font-size:0.95rem; }
  .row { display:flex; gap:10px; }
  .row > div { flex:1; min-width:0; }
  button { margin-top:16px; padding:10px 16px; border:none; border-radius:6px; background:#3d7fff;
           color:white; font-size:0.95rem; cursor:pointer; }
  .hint { font-size:0.78rem; color:#777; margin-top:4px; }
  .card { background:#181b22; border-radius:10px; padding:14px; margin-top:14px; }
  .gpio-row { display:flex; align-items:center; justify-content:space-between; padding:6px 0; }
  .badge { display:inline-block; min-width:64px; text-align:center; padding:4px 10px;
           border-radius:12px; color:white; font-weight:bold; font-size:0.8rem; }
  .metric-grid { display:grid; grid-template-columns:repeat(auto-fit, minmax(120px, 1fr)); gap:10px; margin-top:10px; }
  .metric { background:#1c1f26; border-radius:8px; padding:10px 12px; }
  .metric .label { font-size:0.75rem; color:#888; }
  .metric .value { font-size:1.15rem; margin-top:2px; }
  .chart-wrap { position:relative; height:200px; margin-top:14px; }
  .bar-row { display:flex; gap:10px; flex-wrap:wrap; }
  .bar-row .chart-wrap { flex:1; min-width:200px; }
  @media (max-width: 700px) {
    body { padding:12px; }
    .row { flex-direction:column; gap:0; }
    .bar-row { flex-direction:column; }
    .bar-row .chart-wrap { min-width:0; }
    .metric-grid { grid-template-columns:repeat(2, 1fr); }
  }
</style>
</head>
<body>
<h1>__DEVICE_NAME__ <span class="hint">(NanoC6 BME688 station)</span></h1>
<div class="card">
  <div class="gpio-row"><span>WiFi</span><span id="wifi-badge" class="badge">-</span></div>
  <div class="gpio-row"><span>My IP</span><span id="my-ip">__MY_IP__</span></div>
  <div class="gpio-row"><span>Sensor</span><span id="sensor-badge" class="badge">-</span></div>
</div>
"""

SENSOR_SECTION = """
<div class="card">
<h2>BME688 - live overview</h2>
<div class="metric-grid">
  <div class="metric"><div class="label">Temperature</div><div class="value" id="m-temp">-</div></div>
  <div class="metric"><div class="label">Humidity</div><div class="value" id="m-hum">-</div></div>
  <div class="metric"><div class="label">Pressure</div><div class="value" id="m-pres">-</div></div>
  <div class="metric"><div class="label">Gas resistance</div><div class="value" id="m-gas">-</div></div>
  <div class="metric"><div class="label">IAQ</div><div class="value" id="m-iaq">-</div></div>
</div>
<label style="margin-top:14px;">Chart look-back window</label>
<select id="range-select" onchange="onRangeChange()">
  <option value="5">Last 5 minutes</option>
  <option value="10" selected>Last 10 minutes</option>
  <option value="30">Last 30 minutes</option>
  <option value="60">Last 1 hour</option>
  <option value="180">Last 3 hours</option>
  <option value="360">Last 6 hours</option>
  <option value="720">Last 12 hours</option>
  <option value="1440">Last 24 hours</option>
</select>
<div class="hint">Buffered for up to 24 hours in your browser while this page stays open - nothing is recorded on the device. Reloading clears it. A full 24h buffer uses noticeably more browser memory; close the tab between viewings on low-memory devices if that matters to you.</div>
<h2 style="margin-top:20px; border-bottom:none; color:#bbb; font-size:0.85rem;">Temperature</h2>
<div class="chart-wrap"><canvas id="chart-temp"></canvas></div>
<h2 style="margin-top:20px; border-bottom:none; color:#bbb; font-size:0.85rem;">Air Quality Index</h2>
<div class="chart-wrap"><canvas id="chart-iaq"></canvas></div>
<h2 style="margin-top:20px; border-bottom:none; color:#bbb; font-size:0.85rem;">Humidity / Pressure / Gas (updates every ~read interval)</h2>
<div class="bar-row">
  <div class="chart-wrap"><canvas id="chart-hum"></canvas></div>
  <div class="chart-wrap"><canvas id="chart-pres"></canvas></div>
  <div class="chart-wrap"><canvas id="chart-gas"></canvas></div>
</div>
</div>

<div class="card">
<h2>IAQ calibration status (live)</h2>
<div class="gpio-row">
  <span>Baseline confidence</span><span id="iaq-confidence-badge" class="badge">-</span>
</div>
<div class="gpio-row">
  <span>Current mode</span><span id="iaq-mode-label">-</span>
</div>
<button type="button" onclick="recalibrate()">Recalibrate now</button>
<div class="hint">Resets the baseline immediately (no reboot needed) - best done right after airing out the room. The onboard button (G9) does the same thing.</div>
<div id="recalibrate-status" class="hint"></div>
</div>
"""

SETTINGS_FORM = """
<form method="POST" action="/save">
<h2>Device</h2>
<label>Device name</label>
<input name="device_name" value="__DEVICE_NAME_RAW__">

<h2>WiFi</h2>
<label>SSID</label>
<input name="wifi_ssid" value="__WIFI_SSID__">
<label>Password</label>
<input name="wifi_password" value="__WIFI_PASSWORD__" type="password">
<div class="hint">Leave SSID empty to force the device back into Access Point setup mode on next boot.</div>

<h2>BME688 sensor</h2>
<div class="row">
  <div><label>I2C address</label>
    <select name="i2c_address">
      <option value="0x77" __I2C_ADDR_77_SEL__>0x77 (default)</option>
      <option value="0x76" __I2C_ADDR_76_SEL__>0x76</option>
    </select>
  </div>
  <div><label>Read interval (s)</label><input name="read_interval_s" value="__READ_INTERVAL__"></div>
</div>
<div class="hint">The BME680/688 fires an internal ~320&deg;C gas heater on every read - keep this at 30s or higher unless you know what you're doing.</div>

<h2>Sensor calibration offsets</h2>
<div class="row">
  <div><label>Temperature</label><input name="temperature" value="__TEMPERATURE__"></div>
  <div><label>Humidity</label><input name="humidity" value="__HUMIDITY__"></div>
  <div><label>Pressure</label><input name="pressure" value="__PRESSURE__"></div>
</div>

<h2>Air Quality Index (IAQ) calibration</h2>
<label>Baseline mode</label>
<select name="iaq_baseline_mode">
  <option value="fixed" __IAQ_MODE_FIXED_SEL__>Fixed (calibrate once at boot)</option>
  <option value="rolling" __IAQ_MODE_ROLLING_SEL__>Rolling (keeps adapting)</option>
</select>
<div class="row">
  <div><label>Burn-in readings</label><input name="iaq_burn_in_readings" value="__IAQ_BURN_IN__"></div>
  <div><label>Tau up (h)</label><input name="iaq_tau_up_h" value="__IAQ_TAU_UP__"></div>
  <div><label>Tau down (h)</label><input name="iaq_tau_down_h" value="__IAQ_TAU_DOWN__"></div>
</div>
<div class="row">
  <div><label>Humidity comfort target (%RH)</label><input name="iaq_humidity_target" value="__IAQ_HUM_TARGET__"></div>
  <div><label>Humidity weight (0-1)</label><input name="iaq_humidity_weight" value="__IAQ_HUM_WEIGHT__"></div>
</div>
<div class="hint">Humidity weight is the fraction of the 0-100 score driven by how close the humidity is to the target; the rest comes from the gas-resistance reading.</div>

<button type="submit">Save &amp; reboot</button>
</form>
"""

PAGE_SCRIPT = """
<script>
function badge(el, text, color) { el.textContent = text; el.style.background = color; }

function classifyIaq(score) {
  if (score == null) return ['Calibrating...', '#3d9ad8'];
  if (score >= 80) return ['Excellent', '#2fae4e'];
  if (score >= 60) return ['Good', '#2fae4e'];
  if (score >= 40) return ['Moderate', '#d8b23d'];
  if (score >= 20) return ['Poor', '#d8813d'];
  return ['Very poor', '#c0392b'];
}

var CHART_MAX_MIN = 1440;  // 24h - must be >= the largest range-select option
var rangeMin = 10;
var tempBuf = [], iaqBuf = [], bmeBuf = [];
var charts = {};

function onRangeChange() {
  rangeMin = parseInt(document.getElementById('range-select').value, 10);
  renderCharts();
}

function trimBuffer(buf, now) {
  var cutoff = now - CHART_MAX_MIN * 60000;
  while (buf.length && buf[0].t < cutoff) buf.shift();
}

function inRange(buf, now) {
  var cutoff = now - rangeMin * 60000;
  return buf.filter(function(p){ return p.t >= cutoff; });
}

function ensureCharts() {
  if (typeof Chart === 'undefined' || charts.temp) return;
  var commonOpts = { responsive:true, maintainAspectRatio:false, animation:false,
    scales: { x:{ display:false }, y:{ ticks:{ color:'#aaa' }, grid:{ color:'#333' } } },
    plugins: { legend: { labels: { color:'#ccc' } } } };
  charts.temp = new Chart(document.getElementById('chart-temp'), { type:'line',
    data:{ labels:[], datasets:[{ label:'Temp (C)', data:[], borderColor:'#ff8a3d', tension:0.25 }] },
    options: commonOpts });
  charts.iaq = new Chart(document.getElementById('chart-iaq'), { type:'line',
    data:{ labels:[], datasets:[{ label:'IAQ score', data:[], borderColor:'#2fae4e', tension:0.25 }] },
    options: Object.assign({}, commonOpts, { scales: Object.assign({}, commonOpts.scales,
      { y: Object.assign({}, commonOpts.scales.y, { min:0, max:100 }) }) }) });
  charts.hum = new Chart(document.getElementById('chart-hum'), { type:'bar',
    data:{ labels:[], datasets:[{ label:'Humidity (%)', data:[], backgroundColor:'#3d9ad8' }] },
    options: commonOpts });
  charts.pres = new Chart(document.getElementById('chart-pres'), { type:'bar',
    data:{ labels:[], datasets:[{ label:'Pressure (hPa)', data:[], backgroundColor:'#9a7dd8' }] },
    options: commonOpts });
  charts.gas = new Chart(document.getElementById('chart-gas'), { type:'bar',
    data:{ labels:[], datasets:[{ label:'Gas (ohm)', data:[], backgroundColor:'#2fae4e' }] },
    options: commonOpts });
}

function renderCharts() {
  if (typeof Chart === 'undefined') return;
  ensureCharts();
  var now = Date.now();
  var t = inRange(tempBuf, now);
  charts.temp.data.labels = t.map(p => new Date(p.t).toLocaleTimeString());
  charts.temp.data.datasets[0].data = t.map(p => p.v);
  charts.temp.update();
  var iq = inRange(iaqBuf, now);
  charts.iaq.data.labels = iq.map(p => new Date(p.t).toLocaleTimeString());
  charts.iaq.data.datasets[0].data = iq.map(p => p.v);
  charts.iaq.update();
  var b = inRange(bmeBuf, now);
  var labels = b.map(p => new Date(p.t).toLocaleTimeString());
  charts.hum.data.labels = labels; charts.hum.data.datasets[0].data = b.map(p => p.hum); charts.hum.update();
  charts.pres.data.labels = labels; charts.pres.data.datasets[0].data = b.map(p => p.pres); charts.pres.update();
  charts.gas.data.labels = labels; charts.gas.data.datasets[0].data = b.map(p => p.gas); charts.gas.update();
}

function updateStatus() {
  fetch('/api/status').then(r => r.json()).then(s => {
    var wifiBadge = document.getElementById('wifi-badge');
    if (wifiBadge) {
      var label = s.wifi_mode, color = '#555';
      if (s.wifi_mode === 'AP') { label = 'Access Point'; color = '#c0392b'; }
      else if (s.wifi_mode === 'WiFi') { label = 'Connected'; color = '#3d7fff'; }
      else if (s.wifi_mode === 'lost') { label = 'Reconnecting...'; color = '#c0392b'; }
      badge(wifiBadge, label, color);
    }
    var myIp = document.getElementById('my-ip');
    if (myIp && s.wifi_ip) myIp.textContent = s.wifi_ip;

    var bme = s.bme680 || {};
    var iaq = s.iaq || {};

    var sensorBadge = document.getElementById('sensor-badge');
    if (sensorBadge) {
      if (bme.ok) badge(sensorBadge, 'OK', '#2fae4e');
      else badge(sensorBadge, s.sensor_error ? 'ERROR' : '...', s.sensor_error ? '#c0392b' : '#555');
    }

    document.getElementById('m-temp').textContent = bme.temperature != null ? bme.temperature.toFixed(2) + ' C' : '...';
    document.getElementById('m-hum').textContent = bme.humidity != null ? bme.humidity.toFixed(1) + ' %' : '...';
    document.getElementById('m-pres').textContent = bme.pressure != null ? bme.pressure.toFixed(1) + ' hPa' : '...';
    document.getElementById('m-gas').textContent = bme.gas != null ? Math.round(bme.gas) + ' ohm' : '...';
    var cls = classifyIaq(iaq.score);
    document.getElementById('m-iaq').textContent = iaq.score != null ? Math.round(iaq.score) + '/100 ' + cls[0] : cls[0];
    document.getElementById('m-iaq').style.color = cls[1];
    var confBadge = document.getElementById('iaq-confidence-badge');
    if (confBadge) badge(confBadge, (iaq.confidence || 0).toFixed(0) + '%', '#3d7fff');
    var modeLbl = document.getElementById('iaq-mode-label');
    if (modeLbl) modeLbl.textContent = iaq.mode || '-';

    var now = Date.now();
    if (bme.temperature != null) tempBuf.push({ t: now, v: bme.temperature });
    if (iaq.score != null) iaqBuf.push({ t: now, v: iaq.score });
    if (bme.gas != null) {
      // One point per poll, same as tempBuf/iaqBuf above - now that the
      // poll interval matches read_interval_s 1:1, every poll IS a fresh
      // sensor reading. (Used to also require bme.gas !== lastGas as a
      // duplicate filter from when polling was faster than the sensor's
      // own read cadence - now that filter just as easily drops a real
      // new reading whenever the rounded gas value happens to repeat,
      // silently freezing this chart.)
      bmeBuf.push({ t: now, hum: bme.humidity, pres: bme.pressure, gas: bme.gas });
    }
    trimBuffer(tempBuf, now); trimBuffer(iaqBuf, now); trimBuffer(bmeBuf, now);
    renderCharts();
  }).catch(() => {});
}

function recalibrate() {
  fetch('/recalibrate', {method:'POST'}).then(r => r.json()).then(() => {
    document.getElementById('recalibrate-status').textContent =
      'Recalibration started at ' + new Date().toLocaleTimeString() + '.';
  }).catch(() => {
    document.getElementById('recalibrate-status').textContent = 'Failed to reach device.';
  });
}

updateStatus();
setInterval(updateStatus, __POLL_INTERVAL_MS__);
</script>
</body></html>
"""


def _page_html(cfg):
    off = cfg["offsets"]
    iaq = cfg["iaq"]
    state = get_state()

    head = PAGE_HEAD
    head = head.replace("__DEVICE_NAME__", cfg.get("device_name", "NanoC6") or "NanoC6")
    head = head.replace("__MY_IP__", state.get("wifi_ip") or "-")

    body = SENSOR_SECTION

    form = SETTINGS_FORM
    form = form.replace("__DEVICE_NAME_RAW__", cfg.get("device_name", ""))
    form = form.replace("__WIFI_SSID__", cfg.get("wifi_ssid", ""))
    form = form.replace("__WIFI_PASSWORD__", cfg.get("wifi_password", ""))
    i2c_addr = cfg.get("i2c_address", 0x77)
    form = form.replace("__I2C_ADDR_77_SEL__", "selected" if i2c_addr == 0x77 else "")
    form = form.replace("__I2C_ADDR_76_SEL__", "selected" if i2c_addr == 0x76 else "")
    form = form.replace("__READ_INTERVAL__", str(cfg.get("read_interval_s", 30.0)))
    form = form.replace("__TEMPERATURE__", str(off["temperature"]))
    form = form.replace("__HUMIDITY__", str(off["humidity"]))
    form = form.replace("__PRESSURE__", str(off["pressure"]))
    form = form.replace("__IAQ_MODE_FIXED_SEL__", "selected" if iaq["baseline_mode"] == "fixed" else "")
    form = form.replace("__IAQ_MODE_ROLLING_SEL__", "selected" if iaq["baseline_mode"] == "rolling" else "")
    form = form.replace("__IAQ_BURN_IN__", str(iaq["burn_in_readings"]))
    form = form.replace("__IAQ_TAU_UP__", str(iaq["tau_up_h"]))
    form = form.replace("__IAQ_TAU_DOWN__", str(iaq["tau_down_h"]))
    form = form.replace("__IAQ_HUM_TARGET__", str(iaq.get("humidity_target", 40.0)))
    form = form.replace("__IAQ_HUM_WEIGHT__", str(iaq.get("humidity_weight", 0.25)))

    # Poll the dashboard no faster than the sensor is actually re-read -
    # the BME680/688 only produces a new value every read_interval_s, so
    # polling faster than that just re-fetches identical stale data and
    # needlessly loads the single-threaded web server / asyncio loop.
    poll_ms = max(1000, int(cfg.get("read_interval_s", 30.0) * 1000))
    script = PAGE_SCRIPT.replace("__POLL_INTERVAL_MS__", str(poll_ms))

    return head + body + form + script


# ESP32's lwIP TCP send buffer is much smaller than a response like
# chart.min.js.gz (~69KB). A single writer.write(big_body) + one drain()
# looks correct but isn't reliably reliable on uasyncio: the socket layer
# can silently accept only part of a huge write, and the browser then sees
# fewer bytes than the announced Content-Length (ERR_CONTENT_LENGTH_MISMATCH).
# Writing in small chunks with a drain() after each one forces real
# backpressure handling instead of hoping one big write magically fits.
_SEND_CHUNK = 1024


async def _write_body(writer, body):
    for i in range(0, len(body), _SEND_CHUNK):
        writer.write(body[i:i + _SEND_CHUNK])
        await writer.drain()


async def _send(writer, status, content_type, body):
    if isinstance(body, str):
        body = body.encode()
    writer.write("HTTP/1.1 {}\r\nContent-Type: {}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n".format(
        status, content_type, len(body)).encode())
    await writer.drain()
    await _write_body(writer, body)


async def _send_static_gzip(writer, path_on_disk, content_type):
    """Serves a pre-gzipped static asset straight off flash (e.g. our
    bundled chart.min.js.gz) - so the dashboard works with no internet
    access at all, instead of pulling Chart.js from a CDN. Sent with
    Content-Encoding: gzip (every browser that matters decodes this
    natively, no server-side unzip needed) and a long-lived Cache-Control
    so it's fetched once per browser, not on every page load - this
    device's own WiFi/web server has better things to do than resend a
    ~70KB file every second thanks to the live dashboard polling."""
    try:
        with open(path_on_disk, "rb") as f:
            body = f.read()
    except OSError:
        await _send(writer, "404 Not Found", "text/plain",
                     "{} not found on device - see copy_to_nanoc6_bme688.sh".format(path_on_disk))
        return
    writer.write(
        "HTTP/1.1 200 OK\r\nContent-Type: {}\r\nContent-Encoding: gzip\r\n"
        "Cache-Control: max-age=604800\r\nContent-Length: {}\r\nConnection: close\r\n\r\n".format(
            content_type, len(body)).encode())
    await writer.drain()
    await _write_body(writer, body)


async def _handle_client(reader, writer):
    try:
        request_line = await reader.readline()
        if not request_line:
            writer.close()
            return
        parts = request_line.decode().split()
        method, raw_path = parts[0], parts[1]
        path, query = _parse_query(raw_path)

        headers = {}
        while True:
            line = await reader.readline()
            if line in (b"\r\n", b""):
                break
            k, v = line.decode().split(":", 1)
            headers[k.strip().lower()] = v.strip()

        body = b""
        if method == "POST":
            length = int(headers.get("content-length", 0))
            if length:
                body = await reader.readexactly(length)

        if path == "/chart.min.js" and method == "GET":
            await _send_static_gzip(writer, "chart.min.js.gz", "application/javascript")

        elif path == "/" and method == "GET":
            cfg = cfg_load()
            await _send(writer, "200 OK", "text/html; charset=utf-8", _page_html(cfg))

        elif path == "/save" and method == "POST":
            fields = _parse_form(body.decode())
            cfg = cfg_load()
            cfg["device_name"] = fields.get("device_name", cfg["device_name"])
            cfg["wifi_ssid"] = fields.get("wifi_ssid", "")
            cfg["wifi_password"] = fields.get("wifi_password", "")
            if "i2c_address" in fields:
                try:
                    cfg["i2c_address"] = int(fields["i2c_address"], 16)
                except ValueError:
                    pass
            if "read_interval_s" in fields:
                try:
                    cfg["read_interval_s"] = max(5.0, float(fields["read_interval_s"]))
                except ValueError:
                    pass
            for key in cfg["offsets"]:
                if key in fields:
                    try:
                        cfg["offsets"][key] = float(fields[key])
                    except ValueError:
                        pass
            if fields.get("iaq_baseline_mode") in ("fixed", "rolling"):
                cfg["iaq"]["baseline_mode"] = fields["iaq_baseline_mode"]
            if "iaq_burn_in_readings" in fields:
                try:
                    cfg["iaq"]["burn_in_readings"] = max(1, int(float(fields["iaq_burn_in_readings"])))
                except ValueError:
                    pass
            for key in ("iaq_tau_up_h", "iaq_tau_down_h"):
                if key in fields:
                    try:
                        cfg["iaq"][key[4:]] = float(fields[key])
                    except ValueError:
                        pass
            if "iaq_humidity_target" in fields:
                try:
                    cfg["iaq"]["humidity_target"] = float(fields["iaq_humidity_target"])
                except ValueError:
                    pass
            if "iaq_humidity_weight" in fields:
                try:
                    cfg["iaq"]["humidity_weight"] = max(0.0, min(1.0, float(fields["iaq_humidity_weight"])))
                except ValueError:
                    pass
            cfg_save(cfg)
            html = "<html><body><p>Saved. Device is restarting...</p></body></html>"
            await _send(writer, "200 OK", "text/html; charset=utf-8", html)
            await writer.drain()
            import machine
            machine.reset()

        elif path == "/recalibrate" and method == "POST":
            if iaq_reset is not None:
                iaq_reset()
            await _send(writer, "200 OK", "application/json", json.dumps({"ok": True}))

        elif path == "/api/status" and method == "GET":
            await _send(writer, "200 OK", "application/json", json.dumps(get_state()))

        else:
            await _send(writer, "404 Not Found", "text/plain", "Not found")

    except Exception as e:
        print("Web server error:", e)
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def run(port=80):
    server = await asyncio.start_server(_handle_client, "0.0.0.0", port)
    print("Web server running on port", port)
    while True:
        await asyncio.sleep(3600)
