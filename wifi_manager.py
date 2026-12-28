"""
WiFi management for the M5Stack NanoC6.

Flow:
  1. If WiFi credentials are present in the configuration, the device tries
     to join that network as a Station (STA), with a timeout of ~15s.
  2. If that fails (or no credentials are stored), the device instead starts
     its own Access Point (AP) so you can connect and configure it.
  3. Once connected as a station, monitor_sta() keeps watching the link in
     the background and tries to reconnect automatically if it drops
     (reported to the caller via the LED / state dict).

A static IP (config "static_ip": ip / netmask / gateway / dns) replaces DHCP
in station mode when enabled in Settings; the setup Access Point is unaffected.

connect_or_ap() returns: (mode, ip, wlan_interface) where mode is "sta" or "ap".
"""

import network
import time
import uasyncio as asyncio

AP_SSID_PREFIX = "NanoC6-Setup"
AP_PASSWORD = "configure123"   # min. 8 characters for WPA2
STA_TIMEOUT_S = 15
RECONNECT_CHECK_S = 5


def valid_ip(s):
    """True for an IPv4 address a.b.c.d (each part 0..255)."""
    parts = str(s).strip().split(".")
    if len(parts) != 4:
        return False
    for p in parts:
        if not p.isdigit() or int(p) > 255:
            return False
    return True


def static_tuple(st):
    """config "static_ip" -> (ip, netmask, gateway, dns) for WLAN.ifconfig(),
    or None if incomplete/invalid. Empty DNS = gateway."""
    if not isinstance(st, dict):
        return None
    ip = str(st.get("ip") or "").strip()
    mask = str(st.get("netmask") or "").strip() or "255.255.255.0"
    gw = str(st.get("gateway") or "").strip()
    dns = str(st.get("dns") or "").strip() or gw
    for v in (ip, mask, gw, dns):
        if not valid_ip(v):
            return None
    return (ip, mask, gw, dns)


def connect_or_ap(cfg):
    ssid = cfg.get("wifi_ssid", "")
    password = cfg.get("wifi_password", "")

    if ssid:
        sta = network.WLAN(network.STA_IF)
        sta.active(True)
        st = cfg.get("static_ip") or {}
        if st.get("enabled"):
            static = static_tuple(st)
            if static:
                try:
                    sta.ifconfig(static)
                    print("Static IP:", static)
                except Exception as e:
                    print("Static IP not applied ({}), using DHCP".format(e))
            else:
                print("Static IP settings invalid, using DHCP")
        sta.connect(ssid, password)

        start = time.time()
        while not sta.isconnected() and (time.time() - start) < STA_TIMEOUT_S:
            time.sleep_ms(200)

        if sta.isconnected():
            ip = sta.ifconfig()[0]
            print("WiFi (station) connected, IP:", ip)
            return "sta", ip, sta
        else:
            print("WiFi connection failed, starting Access Point")
            sta.active(False)

    ap_ssid = "{}-{}".format(AP_SSID_PREFIX, cfg.get("device_name", "") or "device")
    ap = network.WLAN(network.AP_IF)
    ap.active(True)
    ap.config(essid=ap_ssid, password=AP_PASSWORD, authmode=network.AUTH_WPA2_PSK)
    ip = ap.ifconfig()[0]
    print("Access Point active: SSID='{}' password='{}' IP={}".format(
        ap_ssid, AP_PASSWORD, ip))
    return "ap", ip, ap


async def monitor_sta(sta, cfg, on_lost, on_restored):
    """Watches an established STA connection. If it drops, calls
    on_lost() and repeatedly tries to reconnect in the background; once
    back online, calls on_restored(ip)."""
    ssid = cfg.get("wifi_ssid", "")
    password = cfg.get("wifi_password", "")
    was_connected = True
    while True:
        if sta.isconnected():
            was_connected = True
        else:
            if was_connected:
                on_lost()
            was_connected = False
            try:
                sta.connect(ssid, password)
            except OSError:
                pass
            start = time.time()
            while not sta.isconnected() and (time.time() - start) < STA_TIMEOUT_S:
                await asyncio.sleep_ms(300)
            if sta.isconnected():
                on_restored(sta.ifconfig()[0])
                was_connected = True
        await asyncio.sleep(RECONNECT_CHECK_S)
