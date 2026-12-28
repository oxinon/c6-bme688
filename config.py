"""
Configuration storage for the M5Stack NanoC6 BME688 sensor station.
Reads/writes /flash/config.json on flash.

This is the sensor-only fork of the original NanoC6 "sync switch" project -
the relay/switch/partner-sync mode has been removed entirely. G1/G2 are
always the BME688 I2C bus now (SDA=G1, SCL=G2), nothing else.

Note: on this board's firmware (M5Stack UIFlow2), the writable filesystem
is mounted at /flash, not at bare "/" - bare "/" has no block device behind
it and raises OSError(ENODEV) on any write. All project files already live
under /flash (that's also mpremote's and the REPL's default cwd), so this
uses the explicit /flash/ prefix to be robust regardless of cwd.
"""

import os
import ujson as json

CONFIG_PATH = "/flash/config.json"

DEFAULTS = {
    "wifi_ssid": "",
    "wifi_password": "",
    "static_ip": {                    # fixed address instead of DHCP (Settings -> Device & WiFi)
        "enabled": False,
        "ip": "",
        "netmask": "255.255.255.0",
        "gateway": "",
        "dns": "",                    # empty = use the gateway
    },
    "device_name": "nanoc6-bme688",   # shown in the UI, also used as the AP name suffix
    "sensor": "bme688",               # I2C sensor on the Grove port: "none" | "bme688" (sensors.py),
                                       # chosen in Settings -> Hardware
    "i2c_address": 0x77,              # BME680/688 default address (0x76 on some breakouts)
    "tph_interval_s": 2.0,            # temperature/humidity/pressure read interval (heater OFF,
                                       # so this can be fast without self-heating the sensor)
    "color_variant": "blue",          # colour of the web UI: "blue" | "red" (menu -> Appearance)
    "config_version": 3,
    "read_interval_s": 60.0,          # gas (+IAQ) read interval - the BME688 fires its ~300C
                                       # gas heater on every gas read, don't go much faster
    "remote_ip": "",                  # IP (or host[:port]) of a second, identical NanoC6 station
                                       # shown as "Remote" in the dashboard charts. Empty = off.
    "log_enabled": True,              # 24h RAM log on/off. Off = the log is never allocated, so its
                                       # ~37 KB stay free (e.g. when the Core2/dc-monitor logs anyway)
    "log_interval_s": 60,             # 24h RAM log: one averaged row every N s (CSV via /log.csv)
                                       # 60 s -> ~37 KB RAM, 30 s -> ~75 KB (tight on the C6)
    "csv_format": "de",               # "de" = Excel German (; and decimal comma), "std" = , and .
    "csv_timezone": "europe",         # "europe" = Berlin time incl. summer time, "utc"
    "dp_offset_pa": 0.0,              # added to the differential pressure (Local - Remote) in Pa,
                                       # e.g. to zero the constant offset between the two sensors
    "offsets": {
        "temperature": 0.0,
        "humidity": 0.0,
        "pressure": 0.0,
    },
    "iaq": {
        "baseline_mode": "fixed",     # "fixed" (calibrate once at boot) or "rolling" (keeps adapting)
        "burn_in_readings": 10,       # readings collected before the first score is shown
        "burn_in_factor": 2.0,        # multiplier on burn_in_readings (2.0 = calibration takes
                                       # twice as long before the score / 100% is reached)
        "tau_up_h": 1.0,              # rolling mode: how fast baseline rises when air gets better
        "tau_down_h": 24.0,           # rolling mode: how fast baseline "forgets" old good air
        "humidity_target": 40.0,      # % RH considered ideal
        "humidity_weight": 0.25,      # fraction of the score driven by humidity comfort (0-1)
    },
}


def _merge_defaults(cfg, defaults):
    """Recursively fill in missing keys with default values."""
    for key, value in defaults.items():
        if key not in cfg:
            # Deep-copy dict defaults so two configs (or repeated loads)
            # never end up sharing - and accidentally mutating - the same
            # nested dict object.
            cfg[key] = json.loads(json.dumps(value)) if isinstance(value, dict) else value
        elif isinstance(value, dict) and isinstance(cfg[key], dict):
            _merge_defaults(cfg[key], value)
    return cfg


def _migrate(cfg):
    """One-time upgrades of an existing config.json.
    v1 -> v2: gas interval default raised 30 s -> 60 s. Only touches the
    value if it is still the old default (a custom value is kept)."""
    if cfg.get("config_version", 1) < 2:
        if cfg.get("read_interval_s", 30.0) == 30.0:
            cfg["read_interval_s"] = 60.0
        cfg["config_version"] = 2
    # v2 -> v3: 24h log default 30 s -> 60 s (RAM). Custom values are kept.
    if cfg.get("config_version", 1) < 3:
        if cfg.get("log_interval_s", 30) == 30:
            cfg["log_interval_s"] = 60
        cfg["config_version"] = 3
    return cfg


def load():
    try:
        with open(CONFIG_PATH) as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    return _merge_defaults(_migrate(cfg), DEFAULTS)


def save(cfg):
    # write a new file, then swap: a full flash or power loss never destroys the old settings
    tmp = CONFIG_PATH + ".new"
    try:
        with open(tmp, "w") as f:
            json.dump(cfg, f)
        os.rename(tmp, CONFIG_PATH)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
