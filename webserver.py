"""
Lightweight HTTP server built on uasyncio, no external dependencies.

Sensor-only fork of the original NanoC6 "sync switch" webserver.py: all
relay/switch/partner-sync UI and routes have been removed. This board does
two jobs - a live BME680/688 dashboard and a separate settings page.

Provides:
  GET  /                -> HTML live sensor dashboard page
  GET  /settings         -> HTML settings + IAQ calibration page
  POST /save             -> Saves the configuration (form submit, then reboots)
  GET  /api/status       -> Current sensor state as JSON (CORS-enabled, so a
                            second station's dashboard can show it as "Remote")
  POST /recalibrate      -> Resets the BME688/IAQ baseline immediately
  GET  /api/buffer       -> collector buffer as packets, released only after the
                            collector acknowledged them (?boot=<id>&ack=<seq>&max=<n>)
  GET  /buffer.csv       -> collector buffer as CSV download (read-only)
  GET  /static/...       -> design, fonts, scripts (flat in web/, CSS/JS stored as .gz)
  POST /api/web          -> colour variant of the web UI ({"color_variant": "blue"|"red"})
  GET  /api/history      -> 24h RAM log as JSON; the dashboard loads it once when it
                            is opened, so the charts start with the last 24 h
  GET  /log.csv          -> 24h RAM log (averaged rows) as CSV download (optional,
                            Settings -> "Keep a 24 h log in RAM")

Required files next to this module on /flash:
  web/head.html, web/overview.html, web/settings.html, web/tail.html, web/<static files>
  (layout of the Core2 template; copy_to_nanoc6_bme688.sh builds and copies them)

Wiring to main.py is done via the module-level callables below (set by
main.py before webserver.run() is started).
"""

import uasyncio as asyncio
import ujson as json
import os
import sys

VERSION = "2.1.0"
COLOR_VARIANTS = ("blue", "red")

get_state = None       # -> dict with current readings/status
cfg_load = None        # -> config.load
cfg_save = None        # -> config.save
iaq_reset = None        # -> resets the IAQ baseline
datalog = None          # -> datalog.DataLog instance (24h RAM log), None if off / no RAM
log_status = "on"       # set by main.py: "on" | "off" (switched off in Settings) | "no_ram"
sbuf = None             # -> buffer.SampleBuffer (1 h collector buffer), None if no sensor / no RAM
set_clock = None        # -> main._set_clock(unix_s): sets the clock if it was never set


def _url_decode(s):
    """Percent-decoding on bytes, so UTF-8 (umlauts in names) survives."""
    b = s.replace('+', ' ').encode()
    out = bytearray()
    i = 0
    while i < len(b):
        if b[i] == 37 and i + 2 < len(b):
            try:
                out.append(int(bytes(b[i + 1:i + 3]).decode(), 16))
                i += 3
                continue
            except ValueError:
                pass
        out.append(b[i])
        i += 1
    try:
        return bytes(out).decode()
    except (UnicodeError, ValueError):
        return "".join(chr(c) for c in out if c < 128)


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


# ---------------------------------------------------------------------------
# Page templates live as FILES on flash (web/*.html), not as Python
# string constants: they used to be ~23 KB of strings held in RAM forever,
# plus every page view built the whole ~20 KB page via ~25 str.replace()
# copies + an .encode() copy. On the ESP32-C6 (no PSRAM) together with the
# 24h log that ran out of RAM. Now each template is streamed line by line,
# placeholders are replaced per line, and at most ~1 KB is buffered.
# ---------------------------------------------------------------------------
_WEB = "web/"
_HEAD = _WEB + "head.html"
_TAIL = _WEB + "tail.html"

# (path, title, text under the title, icon) - same navigation as the Core2 template
_PAGES = (
    ("/", "Overview", "Live values and history",
     '<rect x="3.5" y="3.5" width="7" height="7" rx="1.2"/><rect x="13.5" y="3.5" width="7" height="4.5" rx="1.2"/>'
     '<rect x="13.5" y="11" width="7" height="9.5" rx="1.2"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.2"/>'),
    ("/settings", "Settings", "Network, sensor, IAQ and log",
     '<circle cx="12" cy="12" r="3"/><path d="M12 3v2.4M12 18.6V21M3 12h2.4M18.6 12H21M5.6 5.6l1.7 1.7M16.7 16.7l1.7 1.7'
     'M5.6 18.4l1.7-1.7M16.7 7.3l1.7-1.7"/><circle cx="12" cy="12" r="6.6"/>'),
)
_asset_v = None


def _asset_version():
    """Mark appended to all static addresses (?v=...): written by the copy script,
    changes with the content, so browsers may cache the files for a year."""
    global _asset_v
    if _asset_v is None:
        try:
            with open(_WEB + "version.txt") as f:
                _asset_v = f.read().strip()
        except OSError:
            _asset_v = VERSION
    return _asset_v


def _nav(active):
    dots = rows = ""
    for path, title, sub, icon in _PAGES:
        cur = ' aria-current="page"' if path == active else ""
        svg = '<svg viewBox="0 0 24 24" aria-hidden="true">' + icon + "</svg>"
        dots += '<a href="{0}"{1} title="{2}" aria-label="{2}">{3}</a>'.format(path, cur, title, svg)
        rows += ('<a href="{}" class="settings-row{}"{}><span class="settings-row-icon">{}</span><span class="settings-row-text">'
                 '<span>{}</span><span class="settings-row-sub">{}</span></span><span class="settings-row-arrow">\u203a</span></a>').format(
                     path, " active" if cur else "", cur, svg, title, sub)
    return dots, rows


def _quick_links():
    links = [("/api/status", "Status (JSON)")]
    if sbuf is not None:
        links.append(("/buffer.csv", "Buffer (CSV)"))
    if datalog is not None:
        links.append(("/log.csv", "24 h log (CSV)"))
    return "".join('<a href="{}" target="_blank" class="settings-row"><span class="settings-row-text">{}</span>'
                   '<span class="settings-row-arrow">\u2197</span></a>'.format(p, t) for p, t in links)


def _html_attr(v):
    return str(v).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def _clean_remote_ip(v):
    """'http://192.168.1.42/' -> '192.168.1.42'. Only host[:port] is kept."""
    v = (v or "").strip()
    for prefix in ("http://", "https://"):
        if v.lower().startswith(prefix):
            v = v[len(prefix):]
    v = v.split("/", 1)[0]
    ok = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-:"
    return "".join(c for c in v if c in ok)


def _poll_ms(cfg):
    # The dashboard polls at the fast T/H/P rate; gas/IAQ points are only
    # added when the station reports a new gas reading (gas_seq).
    return max(1000, int(cfg.get("tph_interval_s", 2.0) * 1000))


def _dp_offset(cfg):
    try:
        return float(cfg.get("dp_offset_pa", 0.0))
    except (TypeError, ValueError):
        return 0.0


def _fmt_s(v):
    v = float(v)
    return str(int(v)) if v == int(v) else str(v)


def _signed(v):
    s = _fmt_s(v)
    return s if s.startswith("-") else "+" + s


def _running_sensor():
    """The sensor that is RUNNING now (chosen at boot). The pages follow the
    running hardware; a changed selection takes effect with the restart
    that /save triggers."""
    return (get_state().get("sensor") or {}).get("id", "none")


def _common_values(cfg, active_page):
    import sensors
    state = get_state()
    sensor = _running_sensor()
    has = sensor != "none"
    n = 1 if active_page == "dashboard" else 2
    path, title, sub, _ = _PAGES[n - 1]
    nav, menu = _nav(path)
    return {
        "__V__": _asset_version(),
        "__ACCENT__": _color_variant(),
        "__VERSION__": VERSION,
        "__FW__": "MicroPython " + ".".join(str(x) for x in sys.implementation.version[:3]),
        "__NAV__": nav,
        "__MENU_PAGES__": menu,
        "__QUICK__": _quick_links(),
        "__PN__": '<span class="pn" data-noi18n>{} &middot; </span>'.format(n),
        "__HEADING__": title,
        "__SUB__": sub,
        # sensor-specific sections are hidden while no sensor is running
        "__SENSOR_HIDDEN__": "" if has else "hidden",
        "__NOSENSOR_HIDDEN__": "hidden" if has else "",
        "__SENSOR_NAME__": sensors.name(sensor),
        "__DEVICE_NAME__": _html_attr(cfg.get("device_name", "NanoC6") or "NanoC6"),
        "__MY_IP__": state.get("wifi_ip") or "-",
        "__CFG_JSON__": json.dumps({
            "poll_ms": _poll_ms(cfg),
            "gas_ms": int(max(5.0, cfg.get("read_interval_s", 60.0)) * 1000),
            "remote_ip": _clean_remote_ip(cfg.get("remote_ip", "")),
            "dp_offset": _dp_offset(cfg),
            "sensor": sensor,
            "log": datalog is not None,
        }),
    }


def _log_text():
    if datalog is not None:
        i = datalog.info()
        return "{} h / {} s / {} KB".format(i["hours"], i["interval_s"], i["kb"])
    if log_status == "off":
        return "switched off"
    if log_status == "no_ram":
        return "not active - too little free RAM at boot"
    return "-"


def _net_now():
    """'192.168.1.60 / 255.255.255.0, gateway 192.168.1.1, DNS 192.168.1.1'"""
    try:
        import network
        wl = network.WLAN(network.STA_IF)
        if not wl.isconnected():
            wl = network.WLAN(network.AP_IF)
        c = wl.ifconfig()
        return "{} / {}, gateway {}, DNS {}".format(c[0], c[1], c[2], c[3])
    except Exception:
        return "-"


def _dashboard_values(cfg):
    v = _common_values(cfg, "dashboard")
    v["__LOG_HIDDEN__"] = "" if datalog is not None else "hidden"
    v["__BUF_HIDDEN__"] = "" if sbuf is not None else "hidden"
    v["__LOG_STATE__"] = _log_text()
    v["__DP_OFFSET__"] = _signed(_dp_offset(cfg))
    return v


def _settings_values(cfg):
    off = cfg["offsets"]
    iaq = cfg["iaq"]
    i2c_addr = cfg.get("i2c_address", 0x77)
    factor = iaq.get("burn_in_factor", 2.0)
    eff = max(1, int(round(iaq["burn_in_readings"] * max(0.1, factor))))
    actual = _log_text()
    st = cfg.get("static_ip") or {}
    import sensors
    v = _common_values(cfg, "settings")
    opts = ""
    for item in sensors.CHOICES:
        opts += '<option value="{}"{}>{}</option>'.format(
            item[0], " selected" if item[0] == cfg.get("sensor", "bme688") else "", item[1])
    v.update({
        "__SENSOR_OPTIONS__": opts,
        "__DEVICE_NAME_RAW__": _html_attr(cfg.get("device_name", "")),
        "__WIFI_SSID__": _html_attr(cfg.get("wifi_ssid", "")),
        # the password itself never leaves the device
        "__PW_STATE__": "stored" if cfg.get("wifi_password") else "none stored",
        "__GAS_S__": _fmt_s(max(5.0, cfg.get("read_interval_s", 60.0))),
        "__STATIC_CHK__": "checked" if st.get("enabled") else "",
        "__STATIC_IP__": _html_attr(st.get("ip", "")),
        "__STATIC_MASK__": _html_attr(st.get("netmask", "") or "255.255.255.0"),
        "__STATIC_GW__": _html_attr(st.get("gateway", "")),
        "__STATIC_DNS__": _html_attr(st.get("dns", "")),
        "__NET_NOW__": _net_now(),
        "__I2C_ADDR_77_SEL__": "selected" if i2c_addr == 0x77 else "",
        "__I2C_ADDR_76_SEL__": "selected" if i2c_addr == 0x76 else "",
        "__READ_INTERVAL__": str(cfg.get("read_interval_s", 60.0)),
        "__TPH_INTERVAL__": str(cfg.get("tph_interval_s", 2.0)),
        "__REMOTE_IP__": _html_attr(cfg.get("remote_ip", "")),
        "__DP_OFFSET__": str(_dp_offset(cfg)),
        "__LOG_INTERVAL__": str(cfg.get("log_interval_s", 60)),
        "__LOG_ENABLED_CHK__": "checked" if cfg.get("log_enabled", True) else "",
        "__CSV_DE_SEL__": "selected" if cfg.get("csv_format", "de") == "de" else "",
        "__CSV_STD_SEL__": "selected" if cfg.get("csv_format", "de") == "std" else "",
        "__TZ_EU_SEL__": "selected" if cfg.get("csv_timezone", "europe") == "europe" else "",
        "__TZ_UTC_SEL__": "selected" if cfg.get("csv_timezone", "europe") == "utc" else "",
        "__LOG_ACTUAL__": actual,
        "__TEMPERATURE__": str(off["temperature"]),
        "__HUMIDITY__": str(off["humidity"]),
        "__PRESSURE__": str(off["pressure"]),
        "__IAQ_MODE_FIXED_SEL__": "selected" if iaq["baseline_mode"] == "fixed" else "",
        "__IAQ_MODE_ROLLING_SEL__": "selected" if iaq["baseline_mode"] == "rolling" else "",
        "__IAQ_BURN_IN__": str(iaq["burn_in_readings"]),
        "__IAQ_BURN_IN_FACTOR__": str(factor),
        "__IAQ_BURN_IN_EFF__": str(eff),
        "__IAQ_BURN_IN_MIN__": "{:.1f}".format(eff * max(5.0, cfg.get("read_interval_s", 60.0)) / 60),
        "__IAQ_TAU_UP__": str(iaq["tau_up_h"]),
        "__IAQ_TAU_DOWN__": str(iaq["tau_down_h"]),
        "__IAQ_HUM_TARGET__": str(iaq.get("humidity_target", 40.0)),
        "__IAQ_HUM_WEIGHT__": str(iaq.get("humidity_weight", 0.25)),
    })
    return v


# ESP32's lwIP TCP send buffer is much smaller than a response like
# a font file (~23 KB). A single writer.write(big_body) + one drain()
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


async def _send(writer, status, content_type, body, extra_headers=""):
    if isinstance(body, str):
        body = body.encode()
    writer.write("HTTP/1.1 {}\r\nContent-Type: {}\r\nContent-Length: {}\r\n{}Connection: close\r\n\r\n".format(
        status, content_type, len(body), extra_headers).encode())
    await writer.drain()
    await _write_body(writer, body)


async def _send_file(writer, path_on_disk, content_type, extra_headers=""):
    """Streams a static file off flash in _SEND_CHUNK pieces (a big one
    is ~69 KB - it used to be read into RAM in one piece on every request)."""
    try:
        f = open(path_on_disk, "rb")
    except OSError:
        await _send(writer, "404 Not Found", "text/plain",
                    "{} not found on device - copy it to /flash".format(path_on_disk))
        return
    try:
        writer.write("HTTP/1.1 200 OK\r\nContent-Type: {}\r\n{}Connection: close\r\n\r\n".format(
            content_type, extra_headers).encode())
        await writer.drain()
        buf = bytearray(_SEND_CHUNK)
        while True:
            n = f.readinto(buf)
            if not n:
                break
            writer.write(buf if n == _SEND_CHUNK else buf[:n])
            await writer.drain()
    finally:
        f.close()


_TYPES = {"css": "text/css; charset=utf-8", "js": "text/javascript; charset=utf-8", "png": "image/png",
          "woff2": "font/woff2", "txt": "text/plain; charset=utf-8"}


def _color_variant():
    v = cfg_load().get("color_variant")
    return v if v in COLOR_VARIANTS else COLOR_VARIANTS[0]


async def _send_static(writer, rel, versioned):
    """Static file. On the device all of them lie flat in web/ (every folder costs
    8 KB of flash), so only the file name counts. CSS/JS exist only as <name>.gz."""
    rel = rel.rsplit("/", 1)[-1]
    ctype = _TYPES.get(rel.rsplit(".", 1)[-1])
    if ctype is None:
        await _send(writer, "404 Not Found", "text/plain", "Not found")
        return
    extra = "Cache-Control: public, max-age=31536000, immutable\r\n" if versioned or rel.endswith(".woff2") \
        else "Cache-Control: no-cache\r\n"
    fn = _WEB + rel
    try:
        size = os.stat(fn + ".gz")[6]
        fn += ".gz"
        extra += "Content-Encoding: gzip\r\n"
    except OSError:
        try:
            size = os.stat(fn)[6]
        except OSError:
            await _send(writer, "404 Not Found", "text/plain", "Not found")
            return
    await _send_file(writer, fn, ctype, extra + "Content-Length: {}\r\n".format(size))


async def _send_page(writer, files, values):
    """Streams HTML template files, replacing __PLACEHOLDERS__ line by line."""
    for fn in files:
        try:
            open(fn).close()
        except OSError:
            await _send(writer, "500 Internal Server Error", "text/plain",
                        "{} missing on device - run copy_to_nanoc6_bme688.sh".format(fn))
            return
    writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
                 b"Cache-Control: no-store\r\nConnection: close\r\n\r\n")
    await writer.drain()
    buf = ""
    for fn in files:
        with open(fn) as f:
            for line in f:
                if "__" in line:
                    for k in values:
                        if k in line:
                            line = line.replace(k, values[k])
                buf += line
                if len(buf) >= _SEND_CHUNK:
                    writer.write(buf.encode())
                    await writer.drain()
                    buf = ""
    if buf:
        writer.write(buf.encode())
        await writer.drain()


async def _send_csv(writer, cfg):
    """Streams the 24h log as CSV, a few rows at a time - the full file
    (up to ~300 KB) is never built in RAM. No Content-Length (unknown up
    front); the end of the body is marked by closing the connection."""
    import datalog as dl
    if datalog is None:
        await _send(writer, "503 Service Unavailable", "text/plain", "log not available")
        return
    de = cfg.get("csv_format", "de") == "de"
    sep, dec = (";", ",") if de else (",", ".")
    tz = cfg.get("csv_timezone", "europe")
    has_remote = bool(cfg.get("remote_ip"))
    dp_off = _dp_offset(cfg)
    name = "".join(c for c in (cfg.get("device_name") or "nanoc6") if c.isalpha() or c.isdigit() or c in "-_")
    writer.write(("HTTP/1.1 200 OK\r\nContent-Type: text/csv; charset=utf-8\r\n"
                  "Content-Disposition: attachment; filename=\"{}_24h.csv\"\r\n"
                  "Cache-Control: no-store\r\nConnection: close\r\n\r\n").format(name or "nanoc6").encode())
    buf = dl.csv_header(sep, has_remote, tz)
    for row in datalog.rows():
        buf += dl.csv_line(row, sep, dec, has_remote, dp_off, tz)
        if len(buf) > _SEND_CHUNK:
            writer.write(buf.encode())
            await writer.drain()
            buf = ""
    if buf:
        writer.write(buf.encode())
        await writer.drain()


async def _send_history(writer):
    """GET /api/history - the 24h log as JSON for the dashboard charts.
    Streamed in small pieces like the CSV, never built in RAM as a whole."""
    import time
    import datalog as dl
    writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                 b"Cache-Control: no-store\r\nConnection: close\r\n\r\n")
    now = int(time.time())
    buf = '{"interval_s":' + str(datalog.interval_s) + ',"fields":' + dl.JSON_FIELDS + ',"rows":['
    sep = ""
    for row in datalog.rows():
        buf += sep + dl.json_row(row, now)
        sep = ","
        if len(buf) >= _SEND_CHUNK:
            writer.write(buf.encode())
            await writer.drain()
            buf = ""
    writer.write((buf + "]}").encode())
    await writer.drain()


def _unix_now():
    """Unix time of the device clock, or None while it was never set."""
    import time
    t = time.time()
    return int(t) + 946684800 if time.gmtime(t)[0] >= 2024 else None


def _num(v, nd):
    return "null" if v is None else ("%." + str(nd) + "f") % v


async def _send_buffer(writer, query):
    """GET /api/buffer - one packet of the collector buffer as JSON.

      ?boot=<id>&ack=<seq>  release all rows up to <seq> (the packet received
                            last). Ignored if <id> is not this boot's id - then
                            the device restarted and seq started again at 1.
      ?max=<n>              rows per packet (default 300, 1..600)
      ?unix=<s>             collector's clock; sets ours if it was never set

    Streamed in small pieces; no Content-Length (end = connection closed)."""
    cfg = cfg_load()
    ack_ignored = False
    if "unix" in query and set_clock is not None:
        try:
            set_clock(int(float(query["unix"])))
        except ValueError:
            pass
    if "ack" in query:
        try:
            if int(query.get("boot", "0")) == sbuf.boot:
                sbuf.ack(int(query["ack"]))
            else:
                ack_ignored = True
        except ValueError:
            ack_ignored = True
    try:
        limit = max(1, min(600, int(query.get("max", "300"))))
    except ValueError:
        limit = 300
    sbuf.note_fetch()
    pending = sbuf.count
    first = sbuf.first_seq()
    n = min(pending, limit)
    writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                 b"Access-Control-Allow-Origin: *\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n")
    head = {
        "schema": "sensor.buffer/1",
        "device_name": cfg.get("device_name", ""),
        "sensor": (get_state().get("sensor") or {}).get("id"),
        "boot": sbuf.boot,
        "uptime_s": sbuf.uptime_s(),
        "unix": _unix_now(),
        "interval_s": sbuf.interval_s,
        "capacity": sbuf.capacity,
        "pending": pending,
        "dropped": sbuf.dropped,
        "ack_ignored": ack_ignored,
        "first_seq": first if n else None,
        "last_seq": first + n - 1 if n else None,
        "more": pending > n,
        "fields": ["seq", "t", "temp_c", "humidity", "pressure_hpa", "gas_ohm", "iaq_score"],
    }
    buf = json.dumps(head)[:-1] + ', "rows": ['
    sep = ""
    for seq, t, temp, hum, pres, gas, iaq in sbuf.rows(n):
        buf += "{}[{},{},{},{},{},{},{}]".format(sep, seq, t, _num(temp, 2), _num(hum, 2), _num(pres, 2),
                                                 "null" if gas is None else gas, _num(iaq, 1))
        sep = ","
        if len(buf) >= _SEND_CHUNK:
            writer.write(buf.encode())
            await writer.drain()
            buf = ""
    writer.write((buf + "]}").encode())
    await writer.drain()


async def _send_buffer_csv(writer, cfg):
    """GET /buffer.csv - everything currently in the collector buffer.
    Read-only: nothing is acknowledged or released."""
    import time
    import datalog as dl
    de = cfg.get("csv_format", "de") == "de"
    sep, dec = (";", ",") if de else (",", ".")
    tz = cfg.get("csv_timezone", "europe")

    def num(v, nd):
        if v is None:
            return ""
        s = ("%." + str(nd) + "f") % v
        return s.replace(".", dec) if dec != "." else s

    name = "".join(c for c in (cfg.get("device_name") or "nanoc6") if c.isalpha() or c.isdigit() or c in "-_")
    writer.write(("HTTP/1.1 200 OK\r\nContent-Type: text/csv; charset=utf-8\r\n"
                  "Content-Disposition: attachment; filename=\"{}_buffer.csv\"\r\n"
                  "Cache-Control: no-store\r\nConnection: close\r\n\r\n").format(name or "nanoc6").encode())
    up = sbuf.uptime_s()
    now = time.time()
    clock_ok = time.gmtime(now)[0] >= 2024
    buf = sep.join(["seq", "time_" + ("local_berlin" if tz == "europe" else "utc"), "age_s",
                    "temp_c", "humidity_pct", "pressure_hpa", "gas_ohm", "iaq"]) + "\r\n"
    for seq, t, temp, hum, pres, gas, iaq in sbuf.rows():
        age = up - t
        buf += sep.join([str(seq), dl._fmt_time(now - age, tz) if clock_ok else "", str(age),
                         num(temp, 2), num(hum, 2), num(pres, 2),
                         "" if gas is None else str(gas), num(iaq, 1)]) + "\r\n"
        if len(buf) >= _SEND_CHUNK:
            writer.write(buf.encode())
            await writer.drain()
            buf = ""
    if buf:
        writer.write(buf.encode())
        await writer.drain()


async def _handle_client(reader, writer):
    req_desc = "?"
    try:
        request_line = await reader.readline()
        if not request_line:
            writer.close()
            return
        parts = request_line.decode().split()
        method, raw_path = parts[0], parts[1]
        path, query = _parse_query(raw_path)
        req_desc = "{} {}".format(method, path)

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

        if path.startswith("/static/") and method == "GET":
            await _send_static(writer, path[8:], "v" in query)

        elif path == "/api/web" and method == "POST":
            v = None
            try:
                v = json.loads(body.decode()).get("color_variant")
            except (ValueError, AttributeError):
                pass
            if v in COLOR_VARIANTS:
                cfg = cfg_load()
                cfg["color_variant"] = v
                cfg_save(cfg)
                await _send(writer, "200 OK", "application/json", json.dumps({"ok": True, "color_variant": v}))
            else:
                await _send(writer, "400 Bad Request", "application/json", json.dumps({"ok": False, "msg": "color_variant: blue or red"}))

        elif path == "/" and method == "GET":
            cfg = cfg_load()
            await _send_page(writer, (_HEAD, _WEB + "overview.html", _TAIL), _dashboard_values(cfg))

        elif path == "/settings" and method == "GET":
            cfg = cfg_load()
            await _send_page(writer, (_HEAD, _WEB + "settings.html", _TAIL), _settings_values(cfg))

        elif path == "/save" and method == "POST":
            fields = _parse_form(body.decode())
            cfg = cfg_load()
            cfg["device_name"] = fields.get("device_name", cfg["device_name"])
            if "sensor" in fields:
                import sensors
                if sensors.valid(fields["sensor"]):
                    cfg["sensor"] = fields["sensor"]
            cfg["wifi_ssid"] = fields.get("wifi_ssid", "")
            # empty field = keep the stored password (the page never shows it)
            if fields.get("wifi_open") == "1":
                cfg["wifi_password"] = ""
            elif fields.get("wifi_password"):
                cfg["wifi_password"] = fields["wifi_password"]
            if "static_enabled" in fields:
                # hidden field "0" + checkbox "1" -> the last one wins (see _parse_form)
                import wifi_manager
                st = {"enabled": fields["static_enabled"] == "1"}
                for key in ("ip", "netmask", "gateway", "dns"):
                    st[key] = fields.get("static_" + key, "").strip()
                if st["enabled"] and wifi_manager.static_tuple(st) is None:
                    # nothing saved, no restart - a broken address would lock the station out
                    await _send(writer, "400 Bad Request", "text/html; charset=utf-8",
                                "<!DOCTYPE html><meta charset='utf-8'><meta name='viewport' "
                                "content='width=device-width,initial-scale=1'>"
                                "<body style='font-family:system-ui,sans-serif;padding:24px'>"
                                "<p><b>Not saved.</b> Static IP: IP address, subnet mask and gateway must be "
                                "valid IPv4 addresses (DNS may stay empty).</p>"
                                "<p><a href='javascript:history.back()'>Back to the settings</a></p></body>")
                    return
                cfg["static_ip"] = st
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
            if "tph_interval_s" in fields:
                try:
                    cfg["tph_interval_s"] = max(1.0, float(fields["tph_interval_s"]))
                except ValueError:
                    pass
            if "remote_ip" in fields:
                cfg["remote_ip"] = _clean_remote_ip(fields["remote_ip"])
            if "log_enabled" in fields:
                # hidden field "0" + checkbox "1" -> the last one wins (see _parse_form)
                cfg["log_enabled"] = fields["log_enabled"] == "1"
            if "log_interval_s" in fields:
                try:
                    cfg["log_interval_s"] = max(10, min(3600, int(float(fields["log_interval_s"]))))
                except ValueError:
                    pass
            if fields.get("csv_format") in ("de", "std"):
                cfg["csv_format"] = fields["csv_format"]
            if fields.get("csv_timezone") in ("europe", "utc"):
                cfg["csv_timezone"] = fields["csv_timezone"]
            if "dp_offset_pa" in fields:
                try:
                    cfg["dp_offset_pa"] = float(fields["dp_offset_pa"].replace(",", "."))
                except ValueError:
                    pass
            if "iaq_burn_in_factor" in fields:
                try:
                    cfg["iaq"]["burn_in_factor"] = max(0.1, min(20.0, float(fields["iaq_burn_in_factor"])))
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
            print("Config saved: device_name={!r} wifi_ssid={!r} wifi_password={} i2c_address={:#x} "
                  "tph_interval_s={} read_interval_s={} remote_ip={!r}".format(
                cfg["device_name"], cfg["wifi_ssid"],
                "<set, len={}>".format(len(cfg["wifi_password"])) if cfg["wifi_password"] else "<empty>",
                cfg["i2c_address"], cfg["tph_interval_s"], cfg["read_interval_s"], cfg["remote_ip"]))
            html = ("<!DOCTYPE html><html><head><meta charset='utf-8'><meta name='viewport' "
                    "content='width=device-width,initial-scale=1'><meta http-equiv='refresh' content='12;url=/'>"
                    "<style>body{font-family:system-ui,sans-serif;background:#161616;color:#f0f0f0;"
                    "display:grid;place-items:center;height:100vh;margin:0}"
                    "@media(prefers-color-scheme:light){body{background:#f5f7fa;color:#132030}}</style></head>"
                    "<body><p>Saved. The station restarts &ndash; this page reloads in a few seconds.</p>"
                    "</body></html>")
            st = cfg.get("static_ip") or {}
            if st.get("enabled") and cfg["wifi_ssid"]:
                # the address may have changed -> reload at the new one
                html = html.replace("url=/'", "url=http://{}/'".format(st["ip"])).replace(
                    "this page reloads in a few seconds.",
                    "it will be at <a style='color:inherit' href='http://{0}/'>http://{0}/</a> in a few seconds.".format(st["ip"]))
            await _send(writer, "200 OK", "text/html; charset=utf-8", html)
            await writer.drain()
            import machine
            machine.reset()

        elif path == "/api/buffer" and method == "GET":
            if sbuf is None:
                await _send(writer, "404 Not Found", "application/json",
                            json.dumps({"ok": False, "msg": "no collector buffer (no sensor selected or not enough RAM)"}),
                            "Access-Control-Allow-Origin: *\r\n")
            else:
                await _send_buffer(writer, query)

        elif path == "/buffer.csv" and method == "GET":
            if sbuf is None:
                await _send(writer, "404 Not Found", "text/plain; charset=utf-8",
                            "No collector buffer (no sensor selected or not enough RAM).")
            else:
                await _send_buffer_csv(writer, cfg_load())

        elif path == "/api/history" and method == "GET":
            if datalog is None:
                await _send(writer, "404 Not Found", "application/json",
                            json.dumps({"ok": False, "msg": "24 h log is " + _log_text()}))
            else:
                await _send_history(writer)

        elif path == "/log.csv" and method == "GET":
            if datalog is None:
                await _send(writer, "404 Not Found", "text/plain; charset=utf-8",
                            "24 h log is " + _log_text() + " (Settings -> 24 h data log).")
            else:
                await _send_csv(writer, cfg_load())

        elif path == "/recalibrate" and method == "POST":
            if iaq_reset is not None:
                iaq_reset()
            await _send(writer, "200 OK", "application/json", json.dumps({"ok": True}))

        elif path == "/api/status" and method == "GET":
            # CORS: lets the OTHER station's dashboard (different IP = different
            # origin) read this JSON directly from the browser as "Remote".
            await _send(writer, "200 OK", "application/json", json.dumps(get_state()),
                        "Access-Control-Allow-Origin: *\r\nCache-Control: no-store\r\n")

        else:
            await _send(writer, "404 Not Found", "text/plain", "Not found")

    except Exception as e:
        print("Web server error on {}:".format(req_desc), e)
        try:
            import sys
            sys.print_exception(e)
        except Exception:
            pass
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def run(port=80):
    server = await asyncio.start_server(_handle_client, "0.0.0.0", port, backlog=12)
    print("Web server running on port", port)
    while True:
        await asyncio.sleep(3600)
