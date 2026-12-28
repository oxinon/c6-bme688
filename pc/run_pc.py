#!/usr/bin/env python3
"""Weboberflaeche am PC mit simulierten Messwerten: python3 pc/run_pc.py STAGE_ORDNER [PORT]
STAGE_ORDNER vorher mit  STAGE=ordner bash copy_to_nanoc6_bme688.sh  bauen."""
import asyncio, json, math, os, sys, time, types
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, root)
sys.modules["uasyncio"], sys.modules["ujson"] = asyncio, json
sys.modules["machine"] = types.SimpleNamespace(reset=lambda: print("RESET"))
sys.modules["network"] = types.ModuleType("network")
time.ticks_ms = lambda: int(time.monotonic() * 1000)
time.ticks_diff = lambda a, b: a - b
import gc
gc.mem_free = lambda: 180000
import buffer, config, datalog, webserver
os.chdir(sys.argv[1])
port = int(sys.argv[2]) if len(sys.argv) > 2 else 8104
config.CONFIG_PATH = "pc-config.json"
cfg = config.load()
if not os.path.exists(config.CONFIG_PATH):
    cfg.update(wifi_ssid="Testnetz", wifi_password="geheim-test", device_name="Prüfraum 1", remote_ip="127.0.0.1:%d" % port)
    config.save(cfg)
sb, log = buffer.SampleBuffer(), datalog.DataLog(60)
t0 = time.time()
def state():
    x = time.time() - t0
    n = int(x // 5)
    return {"device_name": cfg["device_name"], "wifi_mode": "WiFi", "wifi_ip": "127.0.0.1", "sensor_error": None,
            "bme680": {"ok": True, "temperature": 21.5 + .4 * math.sin(x / 6), "humidity": 48 + 2 * math.sin(x / 9),
                       "pressure": 1013.2 + .1 * math.sin(x / 4), "gas": 52000 + 900 * n, "gas_seq": n},
            "iaq": {"ok": True, "score": min(95, 60 + n), "confidence": 100.0, "mode": "fixed"},
            "sensor": {"id": cfg["sensor"], "ok": True, "msg": ""}, "mem_free": 180000, "buffer": sb.info(), "log": log.info()}
async def main():
    async def feed():
        while True:
            b = state()["bme680"]; sb.add(b["temperature"], b["humidity"], b["pressure"]); await asyncio.sleep(2)
    webserver.get_state, webserver.cfg_load, webserver.cfg_save = state, config.load, config.save
    webserver.iaq_reset = lambda: print("RECAL"); webserver.sbuf, webserver.datalog = sb, log
    await asyncio.gather(feed(), webserver.run(port))
asyncio.run(main())
