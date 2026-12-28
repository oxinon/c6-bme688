"""
Collector buffer: every reading of the last hour, kept in RAM until the
collector (Core2 SensorHub) has fetched AND acknowledged it.

  - one row per T/H/P reading (default every 2 s -> 1800 rows = 18 KB)
  - gas resistance + IAQ are attached to the row they were measured with
    (own, slower interval - see Settings)
  - GET /api/buffer hands the rows out in packets; the collector confirms a
    packet with ?boot=<id>&ack=<seq> on its NEXT request, only then the rows
    are released. An interrupted fetch therefore loses nothing.
  - /api/status and /buffer.csv only read - they never release anything.
  - buffer full (nobody fetched for an hour): the oldest rows are
    overwritten and counted in "dropped".

RAM only: a restart or power loss clears the buffer. "boot" is a random id
chosen at start-up, so the collector notices that "seq" started again at 1.

Time: each row stores the device uptime (s) of its reading. The device
clock may be unset or get set later, so the absolute time is derived when
the data is read:  unix_of_row = unix_now - (uptime_now - t).

Row (10 bytes):  uint32 uptime s | int16 temp*100 | uint16 hum*100 | uint16 pressure Pa - 50000
Gas (10 bytes):  uint32 row seq  | uint32 gas ohm | uint16 iaq*10 (65535 = none)
"""

import struct
import time

_ROW = "<IhHH"
ROW_BYTES = 10
_GAS = "<IIH"
GAS_BYTES = 10
_P_BASE = 50000          # Pa -> 500.00 .. 1155.35 hPa at 0.01 hPa (= 1 Pa)
_NO_IAQ = 65535
_MIN_ROWS = 60

FIELDS = ("seq", "t", "temp_c", "humidity", "pressure_hpa", "gas_ohm", "iaq_score")


def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


class SampleBuffer:
    def __init__(self, interval_s=2.0, gas_interval_s=60.0, keep_s=3600, max_rows=3600):
        cap = _clamp(int(keep_s / max(0.5, interval_s)), _MIN_ROWS, max_rows)
        while True:
            try:
                self._buf = bytearray(cap * ROW_BYTES)
                break
            except MemoryError:
                cap //= 2            # RAM tight: keep a shorter time rather than nothing
                if cap < _MIN_ROWS:
                    raise
        self.capacity = cap
        self.interval_s = interval_s
        self._gcap = _clamp(int(cap * interval_s / max(5.0, gas_interval_s)) + 2, 8, 400)
        self._gas = bytearray(self._gcap * GAS_BYTES)
        self._ghead = 0
        self._gcount = 0
        self._head = 0               # index of the next row to write
        self.count = 0               # rows not yet acknowledged
        self.next_seq = 1            # seq of the next row
        self.dropped = 0             # rows overwritten before they were acknowledged
        self.acked = 0               # highest acknowledged seq
        self.fetches = 0
        self._fetch_up = None        # uptime (s) of the last /api/buffer request
        self._up_ms = 0
        self._tick = time.ticks_ms()
        try:
            import os
            self.boot = int.from_bytes(os.urandom(3), "little") + 1
        except Exception:
            self.boot = (time.ticks_ms() & 0xFFFFFF) + 1

    # -- time --------------------------------------------------------------
    def uptime_s(self):
        """Own uptime counter (ticks_ms() wraps after ~12 days). Must be
        called at least once per wrap period - add() does that."""
        now = time.ticks_ms()
        self._up_ms += time.ticks_diff(now, self._tick)
        self._tick = now
        return self._up_ms // 1000

    # -- writing -----------------------------------------------------------
    def add(self, temp, hum, pres_hpa):
        struct.pack_into(_ROW, self._buf, self._head * ROW_BYTES,
                         self.uptime_s(),
                         _clamp(int(round(temp * 100)), -32768, 32767),
                         _clamp(int(round(hum * 100)), 0, 65535),
                         _clamp(int(round(pres_hpa * 100)) - _P_BASE, 0, 65535))
        self._head = (self._head + 1) % self.capacity
        self.next_seq += 1
        if self.count < self.capacity:
            self.count += 1
        else:
            self.dropped += 1

    def add_gas(self, gas_ohm, iaq_score):
        """Attach a gas/IAQ reading to the row added last."""
        if self.next_seq <= 1:
            return
        iaq = _NO_IAQ if iaq_score is None else _clamp(int(round(iaq_score * 10)), 0, 1000)
        struct.pack_into(_GAS, self._gas, self._ghead * GAS_BYTES,
                         self.next_seq - 1, _clamp(int(gas_ohm), 0, 0xFFFFFFFF), iaq)
        self._ghead = (self._ghead + 1) % self._gcap
        if self._gcount < self._gcap:
            self._gcount += 1

    # -- reading -----------------------------------------------------------
    def first_seq(self):
        return self.next_seq - self.count

    def ack(self, seq):
        """Release all rows up to and including seq."""
        seq = min(int(seq), self.next_seq - 1)
        if seq > self.acked:
            self.acked = seq
        keep = self.next_seq - 1 - seq
        if 0 <= keep < self.count:
            self.count = keep

    def note_fetch(self):
        self.fetches += 1
        self._fetch_up = self.uptime_s()

    def _gas_map(self, lo, hi):
        out = {}
        for i in range(self._gcount):
            seq, gas, iaq = struct.unpack_from(_GAS, self._gas, i * GAS_BYTES)
            if lo <= seq <= hi:
                out[seq] = (gas, None if iaq == _NO_IAQ else iaq / 10)
        return out

    def rows(self, limit=None):
        """Yields (seq, t, temp_c, humidity, pressure_hpa, gas_ohm, iaq_score),
        oldest first. Safe to consume slowly: positions are recomputed per row,
        rows overwritten or acknowledged in the meantime are skipped."""
        lo = self.first_seq()
        hi = self.next_seq - 1
        if limit is not None:
            hi = min(hi, lo + limit - 1)
        gas = self._gas_map(lo, hi)
        for seq in range(lo, hi + 1):
            if seq < self.next_seq - self.count:
                continue
            pos = (self._head - (self.next_seq - seq)) % self.capacity
            t, temp, hum, pres = struct.unpack_from(_ROW, self._buf, pos * ROW_BYTES)
            g = gas.get(seq)
            yield (seq, t, temp / 100, hum / 100, (pres + _P_BASE) / 100,
                   g[0] if g else None, g[1] if g else None)

    def info(self):
        up = self.uptime_s()
        return {"rows": self.count, "capacity": self.capacity, "interval_s": self.interval_s,
                "minutes": round(self.capacity * self.interval_s / 60),
                "first_seq": self.first_seq(), "last_seq": self.next_seq - 1, "acked": self.acked,
                "dropped": self.dropped, "fetches": self.fetches,
                "fetch_age_s": None if self._fetch_up is None else up - self._fetch_up,
                "kb": round((len(self._buf) + len(self._gas)) / 1024, 1), "boot": self.boot}
