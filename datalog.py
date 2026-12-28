"""
24h in-RAM data log (ring buffer) for the NanoC6 BME688 station, exported
as CSV via GET /log.csv.

Why averages instead of every 2 s reading: 24 h x 2 s = 43,200 rows, which
would need ~1.1 MB even as packed binary - the ESP32-C6 has 512 KB SRAM in
total (no PSRAM on the NanoC6), and MicroPython + WiFi already use most of
it. So every `interval_s` (default 60 s) one row is written containing:
  - local temperature / humidity / pressure: AVERAGE of all 2 s readings
    in that window
  - local gas / IAQ: latest value (gas is only measured every 60 s anyway)
  - remote: same fields, fetched by THIS device from the remote station's
    /api/status (averaged over the remote fetches in that window)

Storage: 26 bytes/row, packed with struct into small bytearray chunks (no
single huge allocation -> no heap fragmentation problem). 60 s -> 1440 rows
-> ~37 KB, 30 s -> 2880 rows -> ~75 KB. Everything lives in RAM only: a reboot clears the log (by design).
"""

import struct
import time
import gc

# t, local T/H/P/gas/iaq, remote T/H/P/gas/iaq
_FMT = "<IhHHIBhHHIB"
ROW_BYTES = struct.calcsize(_FMT)   # 26
_CHUNK_ROWS = 64

# "no value" sentinels
_NO_T = -32768
_NO_U16 = 65535
_NO_GAS = 0
_NO_IAQ = 255

_P_BASE = 800.0   # pressure stored as (hPa - 800) * 100 -> 800.00 .. 1455.34 hPa, 0.01 hPa (=1 Pa)


class _Acc:
    """Running averages of T/H/P + latest gas/IAQ for one source."""

    def __init__(self):
        self.gas = None
        self.iaq = None
        self.gas_ms = None
        self.reset()

    def reset(self):
        self.n = 0
        self.st = self.sh = self.sp = 0.0

    def add(self, t, h, p):
        if t is None or h is None or p is None:
            return
        self.n += 1
        self.st += t
        self.sh += h
        self.sp += p

    def set_gas(self, gas, iaq):
        if gas is not None:
            self.gas = gas
            self.iaq = iaq
            self.gas_ms = time.ticks_ms()

    def pack_fields(self, gas_max_age_ms):
        if self.n:
            t = self.st / self.n
            h = self.sh / self.n
            p = self.sp / self.n
            ft = max(-32767, min(32767, int(round(t * 100))))
            fh = max(0, min(65534, int(round(h * 100))))
            fp = max(0, min(65534, int(round((p - _P_BASE) * 100))))
        else:
            ft, fh, fp = _NO_T, _NO_U16, _NO_U16
        fresh = self.gas_ms is not None and time.ticks_diff(time.ticks_ms(), self.gas_ms) <= gas_max_age_ms
        fg = max(1, min(0xFFFFFFFF, int(self.gas))) if (fresh and self.gas is not None) else _NO_GAS
        fi = max(0, min(100, int(round(self.iaq)))) if (fresh and self.iaq is not None) else _NO_IAQ
        return ft, fh, fp, fg, fi


class DataLog:
    def __init__(self, interval_s=60, keep_s=86400, reserve_bytes=70000):
        interval_s = max(10, int(interval_s))
        # Pick the shortest interval (>= requested) whose buffer still
        # leaves `reserve_bytes` of heap free for the web server etc.
        gc.collect()
        free = gc.mem_free()
        while True:
            capacity = max(1, keep_s // interval_s)
            need = capacity * ROW_BYTES + (capacity // _CHUNK_ROWS + 1) * 32
            if need + reserve_bytes <= free or interval_s >= 3600:
                break
            interval_s *= 2
        self.interval_s = interval_s
        self.capacity = capacity
        self.requested_ok = True
        self._chunks = []
        try:
            for i in range(0, capacity, _CHUNK_ROWS):
                self._chunks.append(bytearray(min(_CHUNK_ROWS, capacity - i) * ROW_BYTES))
        except MemoryError:
            # Keep what we got - a shorter history is better than none.
            self.capacity = sum(len(c) for c in self._chunks) // ROW_BYTES
            self.requested_ok = False
        self.bytes = self.capacity * ROW_BYTES
        self.count = 0      # rows stored (<= capacity)
        self.head = 0       # next row index to write
        self.local = _Acc()
        self.remote = _Acc()
        gc.collect()
        print("DataLog: {} rows x {} s = {:.1f} h, {} KB RAM, {} KB heap left".format(
            self.capacity, self.interval_s, self.capacity * self.interval_s / 3600,
            self.bytes // 1024, gc.mem_free() // 1024))

    # -- writing -----------------------------------------------------------
    def commit(self, gas_max_age_ms):
        """Write one row from the accumulators, then reset the averages."""
        if self.capacity < 1:
            return
        l = self.local.pack_fields(gas_max_age_ms)
        r = self.remote.pack_fields(gas_max_age_ms)
        self.local.reset()
        self.remote.reset()
        if l[0] == _NO_T and r[0] == _NO_T and l[3] == _NO_GAS and r[3] == _NO_GAS:
            return  # nothing measured in this window (e.g. sensor unplugged)
        idx = self.head
        chunk = self._chunks[idx // _CHUNK_ROWS]
        struct.pack_into(_FMT, chunk, (idx % _CHUNK_ROWS) * ROW_BYTES, int(time.time()), *(l + r))
        self.head = (idx + 1) % self.capacity
        if self.count < self.capacity:
            self.count += 1

    def clear(self):
        self.count = 0
        self.head = 0

    # -- reading -----------------------------------------------------------
    def rows(self):
        """Yields unpacked rows oldest -> newest."""
        start = (self.head - self.count) % self.capacity if self.capacity else 0
        for k in range(self.count):
            idx = (start + k) % self.capacity
            chunk = self._chunks[idx // _CHUNK_ROWS]
            yield struct.unpack_from(_FMT, chunk, (idx % _CHUNK_ROWS) * ROW_BYTES)

    def info(self):
        return {"rows": self.count, "capacity": self.capacity, "interval_s": self.interval_s,
                "hours": round(self.capacity * self.interval_s / 3600, 1),
                "kb": self.bytes // 1024}


# ---------------------------------------------------------------------------
# JSON export (GET /api/history)
# ---------------------------------------------------------------------------
JSON_FIELDS = '["age_s","t","h","p","gas","iaq","rt","rh","rp","rgas","riaq"]'
_EMPTY = (_NO_T, _NO_U16, _NO_U16, _NO_GAS, _NO_IAQ)


def json_row(row, now):
    """One row as a JSON array of integers (null = no value): age in s, then
    local and remote T*100, H*100, (P-800)*100, gas in ohm, IAQ. The browser
    converts them - that keeps the work on the device small."""
    out = "[" + str(now - row[0])
    for i in range(10):
        v = row[i + 1]
        out += ",null" if v == _EMPTY[i % 5] else "," + str(v)
    return out + "]"


# ---------------------------------------------------------------------------
# CSV export
# ---------------------------------------------------------------------------
def _eu_dst(tm):
    """Central European Summer Time: last Sunday of March 01:00 UTC ->
    last Sunday of October 01:00 UTC. tm = time.gmtime() tuple
    (year, month, mday, hour, minute, second, weekday[0=Mon], yearday)."""
    month = tm[1]
    if month < 3 or month > 10:
        return False
    if 3 < month < 10:
        return True
    mday, hour, wday = tm[2], tm[3], tm[6]
    wday31 = (wday + (31 - mday)) % 7          # weekday of the 31st (Mar & Oct have 31 days)
    last_sun = 31 - ((wday31 - 6) % 7)
    if month == 3:
        return mday > last_sun or (mday == last_sun and hour >= 1)
    return mday < last_sun or (mday == last_sun and hour < 1)


def _fmt_time(t, tz):
    tm = time.gmtime(t)
    if tm[0] < 2024:
        # Clock never set (no NTP, e.g. AP mode) -> time since boot
        return "uptime {:d}:{:02d}:{:02d}".format(t // 3600, (t // 60) % 60, t % 60)
    if tz == "europe":
        tm = time.gmtime(t + (7200 if _eu_dst(tm) else 3600))
    return "{:04d}-{:02d}-{:02d} {:02d}:{:02d}:{:02d}".format(*tm[:6])


def csv_header(sep, has_remote, tz):
    cols = ["time_" + ("local_berlin" if tz == "europe" else "utc"),
            "temp_c", "humidity_pct", "pressure_hpa", "gas_ohm", "iaq"]
    if has_remote:
        cols += ["remote_temp_c", "remote_humidity_pct", "remote_pressure_hpa", "remote_gas_ohm",
                 "remote_iaq", "diff_pressure_pa"]
    return sep.join(cols) + "\r\n"


def csv_line(row, sep, dec, has_remote, dp_offset_pa, tz):
    t, lt, lh, lp, lg, li, rt, rh, rp, rg, ri = row

    def num(v, nd):
        s = ("%." + str(nd) + "f") % v   # (nested format specs are not reliable on MicroPython)
        return s.replace(".", dec) if dec != "." else s

    def src(ft, fh, fp, fg, fi):
        return [num(ft / 100, 2) if ft != _NO_T else "",
                num(fh / 100, 2) if fh != _NO_U16 else "",
                num(fp / 100 + _P_BASE, 2) if fp != _NO_U16 else "",
                str(fg) if fg != _NO_GAS else "",
                str(fi) if fi != _NO_IAQ else ""]

    cells = [_fmt_time(t, tz)] + src(lt, lh, lp, lg, li)
    if has_remote:
        cells += src(rt, rh, rp, rg, ri)
        if lp != _NO_U16 and rp != _NO_U16:
            cells.append(num(lp - rp + dp_offset_pa, 1))   # stored in 0.01 hPa = Pa
        else:
            cells.append("")
    return sep.join(cells) + "\r\n"
