"""
M5Stack NanoC6 BME688 sensor station - main application.

Sensor-only fork of the original NanoC6 "sync switch" project: the relay/
button/partner-sync mode has been removed completely. This board does
exactly one thing - read the I2C sensor selected in the web UI (Settings ->
Hardware, see sensors.py; for now: none or BME680/688), track a
self-learned IAQ score, serve a live dashboard, and show the current air
quality on the onboard RGB LED.

Required files on the device:
  config.py
  led.py
  wifi_manager.py
  sensors.py
  bme680.py
  iaq.py
  webserver.py (+ web/)
  datalog.py
  buffer.py
  main.py          <- this file

Pin usage:
  G9  - onboard button (BUTTON, active-low):
          short click (< 1.5 s)  -> force-recalibrate the IAQ baseline
          hold 5 s               -> restart (LED blinks purple from 1.5 s,
                                    turns white just before the reset;
                                    let go early to cancel)
        Formerly: any press = recalibrate
        the IAQ baseline without opening the web UI
  G20 - WS2812 RGB status LED (data)
  G19 - RGB LED power enable
  G2  - I2C SDA (BME680/688)
  G1  - I2C SCL (BME680/688)

Note: this is SWAPPED relative to the original NanoC6 "sync switch"
project's documented Grove/HY2.0-4P pinout (which had SDA=G1/white,
SCL=G2/yellow) - confirmed by an i2c.scan() against the actual wiring on
this specific board, which only found the sensor (address 0x77) with
SDA=G2/SCL=G1. If you rewire to match the original white=G1/yellow=G2
Grove convention instead, swap these two constants back.
"""

from machine import Pin, I2C
import time
import uasyncio as asyncio
import ujson as json

import config
import wifi_manager
import webserver
import sensors
from led import StatusLED
import gc

# ---------------------------------------------------------------------------
# Load configuration
# ---------------------------------------------------------------------------
cfg = config.load()

# Which I2C sensor is connected - chosen in the web UI (Settings -> Hardware).
# The drivers are only imported for the selected sensor (saves RAM).
SENSOR = cfg.get("sensor", "bme688")
if not sensors.valid(SENSOR):
    SENSOR = "none"
HAS_BME = SENSOR == "bme688"
if HAS_BME:
    from bme680 import BME680_I2C
    from iaq import IAQTracker, classify
    from datalog import DataLog
    from buffer import SampleBuffer

# The 24h log is allocated in main() AFTER WiFi is up, so the WiFi driver
# gets its memory first. It is split into small chunks (no fragmentation
# issue) and automatically falls back to a longer interval if RAM is tight.
datalog = None
# Collector buffer (1 h of every reading, fetched + acknowledged by the Core2
# via /api/buffer) - also allocated in main(), see buffer.py.
sbuf = None

led = StatusLED()

BUTTON_DEBOUNCE_MS = 50      # shorter presses are ignored (contact bounce)
BUTTON_SHORT_MAX_MS = 1500   # released before this -> recalibrate
BUTTON_LONG_MS = 5000        # held this long -> restart
ONBOARD_BUTTON_PIN = 9
I2C_SDA_PIN = 2   # G2 - swapped vs. the original docs, see module docstring
I2C_SCL_PIN = 1   # G1 - swapped vs. the original docs, see module docstring

# Same top-level shape as the Core2 MiniDash reference project's
# /api/status ({"bme680": {...}, "iaq": {...}}) - this is what lets the
# Tab5's "climate_ext" widget (sensors/air_quality.py::RemoteSensorSource,
# via web_server.py's /api/env-sensor proxy) treat this NanoC6 exactly
# like a Core2 as an external BME680/688 source. Don't rename these keys
# without also updating the matching field names on the Tab5 side.
state = {
    "device_name": cfg.get("device_name", ""),
    "wifi_mode": None,     # "AP" | "WiFi" | "lost"
    "wifi_ip": None,
    "bme680": {"ok": False, "temperature": None, "humidity": None, "pressure": None, "gas": None,
               "gas_seq": 0},
    "iaq": {"ok": False, "score": None, "confidence": 0.0, "mode": cfg["iaq"]["baseline_mode"]},
    "sensor_error": None,  # not part of the Core2 schema - kept for our own dashboard/debugging
    # which sensor is selected / running (same block as in the atom-universal project)
    "sensor": {"id": SENSOR, "ok": False, "msg": ""},
}

def _get_state():
    gc.collect()   # otherwise mem_free also counts not-yet-collected garbage as "used"
    state["mem_free"] = gc.mem_free()
    if datalog is not None:
        state["log"] = datalog.info()
    if sbuf is not None:
        state["buffer"] = sbuf.info()
    return state


def _set_clock(unix_s):
    """Sets the clock from a time handed over by the collector (/api/buffer
    ?unix=...), but only while it was never set (no NTP, e.g. in the Core2's
    access point network). Returns True if the clock was set."""
    if time.gmtime()[0] >= 2024:
        return False
    try:
        from machine import RTC
        tm = time.gmtime(int(unix_s) - 946684800)     # device epoch is 2000-01-01
        if tm[0] < 2024:
            return False
        RTC().datetime((tm[0], tm[1], tm[2], tm[6], tm[3], tm[4], tm[5], 0))
        print("Clock set by the collector (UTC)", tm[:6])
        return True
    except Exception as e:
        print("Setting the clock failed:", e)
        return False


webserver.set_clock = _set_clock


webserver.get_state = _get_state
webserver.cfg_load = config.load
webserver.cfg_save = config.save


# ---------------------------------------------------------------------------
# BME680/688 + IAQ
# ---------------------------------------------------------------------------
def _build_iaq_tracker(cfg):
    iaq_cfg = cfg["iaq"]
    return IAQTracker(
        mode=iaq_cfg["baseline_mode"],
        humidity_target=iaq_cfg.get("humidity_target", 40.0),
        humidity_weight=iaq_cfg.get("humidity_weight", 0.25),
        burn_in_readings=iaq_cfg["burn_in_readings"],
        burn_in_factor=iaq_cfg.get("burn_in_factor", 2.0),
        tau_up_h=iaq_cfg["tau_up_h"],
        tau_down_h=iaq_cfg["tau_down_h"],
        sample_interval_s=_gas_interval_s(cfg),
    )


def _gas_interval_s(cfg):
    return max(5.0, cfg.get("read_interval_s", 60.0))


def _tph_interval_s(cfg):
    return max(1.0, cfg.get("tph_interval_s", 2.0))


def _make_sensor():
    return BME680_I2C(i2c, address=cfg.get("i2c_address", 0x77))


bme = None
bme_init_error = None
iaq_tracker = None
if HAS_BME:
    i2c = I2C(0, sda=Pin(I2C_SDA_PIN), scl=Pin(I2C_SCL_PIN), freq=100000)
    try:
        bme = _make_sensor()
    except Exception as e:
        bme_init_error = str(e)
        print("BME680/688 init failed:", e)

    iaq_tracker = _build_iaq_tracker(cfg)
    webserver.iaq_reset = iaq_tracker.reset
else:
    print("No I2C sensor selected (Settings -> Hardware)")


def _sensor_failed(msg):
    state["bme680"]["ok"] = False
    state["iaq"]["ok"] = False
    state["sensor_error"] = msg
    state["sensor"]["ok"] = False
    state["sensor"]["msg"] = msg


async def bme_task():
    """One loop, two rhythms (single task = no concurrent I2C access):
      - every tph_interval_s (default 2 s): temperature / humidity /
        pressure, measured with the gas heater OFF
      - every read_interval_s (default 60 s): one measurement
        WITH the gas heater -> gas resistance + IAQ update
    """
    global bme, bme_init_error
    off = cfg["offsets"]
    tph_ms = int(_tph_interval_s(cfg) * 1000)
    gas_ms = int(_gas_interval_s(cfg) * 1000)
    last_gas_ms = None  # None -> first loop pass does a gas read right away

    while True:
        loop_start = time.ticks_ms()

        if bme is None:
            # Sensor missing/failed at boot (e.g. not wired yet) - keep
            # retrying periodically instead of leaving the dashboard dead
            # forever, so plugging it in later just starts working.
            try:
                bme = _make_sensor()
                bme_init_error = None
                last_gas_ms = None
                print("BME680/688: sensor found, resuming readings")
            except Exception as e:
                bme_init_error = str(e)
                _sensor_failed(bme_init_error)
                await asyncio.sleep_ms(gas_ms)
                continue

        do_gas = last_gas_ms is None or time.ticks_diff(loop_start, last_gas_ms) >= gas_ms
        try:
            m = bme.measure(gas=do_gas)
            temp = m["temperature"] + off["temperature"]
            hum = max(0.0, min(100.0, m["humidity"] + off["humidity"]))
            pres = m["pressure"] + off["pressure"]

            b = state["bme680"]
            b["ok"] = True
            b["temperature"] = temp
            b["humidity"] = hum
            b["pressure"] = pres
            if datalog is not None:
                datalog.local.add(temp, hum, pres)
            if sbuf is not None:
                sbuf.add(temp, hum, pres)

            if do_gas:
                last_gas_ms = loop_start
                gas = m["gas"]
                if gas is not None:
                    b["gas"] = gas
                    # Increments on every NEW gas reading, so the dashboard
                    # can tell a fresh gas/IAQ value from a repeated one
                    # (T/H/P arrive 30x more often). Extra key only - the
                    # Core2/Tab5 schema fields are unchanged.
                    b["gas_seq"] = b.get("gas_seq", 0) + 1
                    score = iaq_tracker.update(gas, hum)
                    state["iaq"] = {"ok": True, "score": score, "confidence": iaq_tracker.confidence(),
                                    "mode": iaq_tracker.mode}
                    if datalog is not None:
                        datalog.local.set_gas(gas, score)
                    if sbuf is not None:
                        sbuf.add_gas(gas, score)   # belongs to the row added just above
                    _, iaq_key = classify(score)
                    led.set_iaq_key(iaq_key if score is not None else None)
                else:
                    # gas_valid/heat_stab not set - skip this one, IAQ keeps
                    # its last value (previously this crashed the tracker)
                    print("BME688: gas reading invalid (heater not stable), skipped")
            state["sensor_error"] = None
            state["sensor"]["ok"] = True
            state["sensor"]["msg"] = ""
        except Exception as e:
            print("BME680/688 read error:", e)
            _sensor_failed(str(e))
            # A read that keeps failing (e.g. the sensor dropped off the
            # bus) is treated as "gone" so the retry-init path above has a
            # chance to recover it, instead of hammering a wedged sensor.
            bme = None

        elapsed = time.ticks_diff(time.ticks_ms(), loop_start)
        await asyncio.sleep_ms(max(50, tph_ms - elapsed))


# ---------------------------------------------------------------------------
# Remote station (fetched by THIS device for the 24h log - independent of the
# browser dashboard, which polls the remote directly for its live charts)
# ---------------------------------------------------------------------------
REMOTE_FETCH_S = 10


def _split_host(host_port):
    if ":" in host_port:
        h, p = host_port.rsplit(":", 1)
        try:
            return h, int(p)
        except ValueError:
            return h, 80
    return host_port, 80


async def _http_get_json(host_port, path="/api/status", timeout_s=4):
    host, port = _split_host(host_port)
    reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout_s)
    try:
        writer.write("GET {} HTTP/1.0\r\nHost: {}\r\nConnection: close\r\n\r\n".format(path, host).encode())
        await writer.drain()
        data = b""
        while True:
            part = await asyncio.wait_for(reader.read(512), timeout_s)
            if not part:
                break
            data += part
            if len(data) > 8192:
                raise ValueError("remote response too large")
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass
    sep = data.find(b"\r\n\r\n")
    if sep < 0 or b" 200 " not in data[:data.find(b"\r\n")]:
        raise ValueError("remote HTTP error")
    return json.loads(data[sep + 4:].decode())


async def remote_task():
    remote = cfg.get("remote_ip", "")
    if not remote:
        return
    last_seq = None
    while True:
        try:
            s = await _http_get_json(remote)
            b = s.get("bme680") or {}
            if b.get("ok"):
                datalog.remote.add(b.get("temperature"), b.get("humidity"), b.get("pressure"))
            seq = b.get("gas_seq")
            if b.get("gas") is not None and (seq is None or seq != last_seq):
                last_seq = seq
                datalog.remote.set_gas(b.get("gas"), (s.get("iaq") or {}).get("score"))
        except Exception as e:
            print("Remote fetch failed:", e)
        gc.collect()
        await asyncio.sleep(REMOTE_FETCH_S)


# ---------------------------------------------------------------------------
# 24h log + clock
# ---------------------------------------------------------------------------
def _sync_time():
    try:
        import ntptime
        ntptime.settime()
        print("NTP: clock set (UTC)", time.gmtime()[:6])
        return True
    except Exception as e:
        print("NTP sync failed:", e)
        return False


async def log_task():
    gas_max_age_ms = int(max(3 * _gas_interval_s(cfg), 3 * datalog.interval_s) * 1000)
    last_ntp = time.ticks_ms()
    while True:
        await asyncio.sleep(datalog.interval_s)
        datalog.commit(gas_max_age_ms)
        # Re-sync the clock twice a day (ESP32 RTC drifts a few s/day)
        if time.ticks_diff(time.ticks_ms(), last_ntp) > 12 * 3600 * 1000:
            if state.get("wifi_mode") == "WiFi":
                _sync_time()
            last_ntp = time.ticks_ms()


async def button_task():
    """Onboard button (G9), evaluated on RELEASE (not while held):
      - short click (< 1.5 s): force-recalibrate the IAQ baseline, same as
        the web UI's 'Recalibrate now' button
      - held 1.5 s .. 5 s: LED blinks purple = "restart armed"; letting go
        now cancels, nothing happens
      - held 5 s: LED white, then machine.reset()
    """
    import machine
    button_pin = Pin(ONBOARD_BUTTON_PIN, Pin.IN, Pin.PULL_UP)
    pressed_since = None
    # Button already held at boot (e.g. still pressed from the previous
    # long-press restart) -> wait for release first, so it can't instantly
    # trigger another restart.
    while button_pin.value() == 0:
        await asyncio.sleep_ms(30)
    while True:
        now = time.ticks_ms()
        down = button_pin.value() == 0
        if down:
            if pressed_since is None:
                pressed_since = now
            held = time.ticks_diff(now, pressed_since)
            if held >= BUTTON_LONG_MS:
                print("Button: long press -> restarting")
                led.set_override("restarting")
                await asyncio.sleep_ms(400)   # let the white LED show
                machine.reset()
            elif held >= BUTTON_SHORT_MAX_MS:
                led.set_override("restart_armed")
        elif pressed_since is not None:
            held = time.ticks_diff(now, pressed_since)
            pressed_since = None
            led.set_override(None)
            if BUTTON_DEBOUNCE_MS <= held < BUTTON_SHORT_MAX_MS:
                if iaq_tracker is not None:
                    print("Button: recalibrating IAQ baseline")
                    iaq_tracker.reset()
                    led.set_iaq_key(None)   # LED back to "calibrating" blue right away
            elif held >= BUTTON_SHORT_MAX_MS:
                print("Button: released before 5 s - restart cancelled")
        await asyncio.sleep_ms(30)


# ---------------------------------------------------------------------------
# WiFi + LED status wiring
# ---------------------------------------------------------------------------
def _on_wifi_lost():
    state["wifi_mode"] = "lost"
    led.set_status("lost")


def _on_wifi_restored(ip):
    state["wifi_mode"] = "WiFi"
    state["wifi_ip"] = ip
    led.set_status("connected")


async def main():
    global datalog, sbuf
    wifi_mode, ip, wlan = wifi_manager.connect_or_ap(cfg)
    state["wifi_mode"] = "AP" if wifi_mode == "ap" else "WiFi"
    state["wifi_ip"] = ip
    led.set_status("ap" if wifi_mode == "ap" else "connected")

    if wifi_mode == "sta":
        _sync_time()

    gc.collect()
    if HAS_BME:
        # Collector buffer first: it is what the measuring network relies on,
        # the 24 h log below takes what is left.
        try:
            sbuf = SampleBuffer(interval_s=_tph_interval_s(cfg), gas_interval_s=_gas_interval_s(cfg))
            print("Collector buffer: {} rows, free RAM {}".format(sbuf.capacity, gc.mem_free()))
        except MemoryError as e:
            print("Collector buffer disabled - not enough RAM:", e)
            sbuf = None
    webserver.sbuf = sbuf

    gc.collect()
    if not HAS_BME:
        # no sensor selected -> nothing to log
        datalog = None
        webserver.log_status = "off"
    elif not cfg.get("log_enabled", True):
        # Log switched off in Settings: never allocate it -> its RAM stays free
        print("24h log switched off in settings")
        datalog = None
        webserver.log_status = "off"
    else:
        print("Free RAM before 24h log:", gc.mem_free())
        try:
            datalog = DataLog(interval_s=cfg.get("log_interval_s", 60))
            webserver.log_status = "on"
        except MemoryError as e:
            print("24h log disabled - not enough RAM:", e)
            datalog = None
            webserver.log_status = "no_ram"
    webserver.datalog = datalog

    tasks = [led.run(), button_task(), webserver.run(80)]
    if HAS_BME:
        tasks.append(bme_task())
    if datalog is not None:
        tasks.append(log_task())
    if cfg.get("remote_ip") and datalog is not None:
        tasks.append(remote_task())
    if wifi_mode == "sta":
        tasks.append(wifi_manager.monitor_sta(wlan, cfg, _on_wifi_lost, _on_wifi_restored))

    await asyncio.gather(*tasks)


asyncio.run(main())
