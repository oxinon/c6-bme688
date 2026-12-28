"""
RGB status LED (WS2812, onboard) driver for the M5Stack NanoC6 BME688
sensor station.

Hardware (per M5Stack's official pin map for the NanoC6):
  G20 - WS2812 data pin
  G19 - RGB power enable. Must be driven HIGH before the LED will light up.

This is the sensor-only fork of the original "sync switch" project's LED
driver: there is no relay output anymore, so the LED's only job now is to
show WiFi/setup status until the sensor is live, and from then on to
reflect the current IAQ score at a glance - handy since the NanoC6 has no
screen.

Status colors (button feedback takes priority over everything else):
  - Button held 1.5-5 s ("restart armed")      -> fast blinking purple
  - Button held 5 s (restarting now)           -> solid white

  - Access Point (setup) mode active           -> blinking blue
  - WiFi connection lost / reconnecting         -> blinking red
  - WiFi connected, IAQ still calibrating       -> solid blue
  - WiFi connected, IAQ score available         -> solid color from the
                                                    score's classify() key:
                                                      excellent  -> green
                                                      good       -> teal
                                                      moderate   -> yellow
                                                      poor       -> orange
                                                      very_poor  -> red
"""

from machine import Pin
import neopixel
import uasyncio as asyncio

RGB_PWR_PIN = 19
RGB_DATA_PIN = 20

# Kept dim on purpose - this LED sits a few cm from your eyes on a desk.
_RED = (40, 0, 0)
_BLUE = (0, 0, 40)
_GREEN = (0, 40, 0)
_TEAL = (0, 30, 20)
_YELLOW = (35, 30, 0)
_ORANGE = (40, 15, 0)
_PURPLE = (30, 0, 40)
_WHITE = (35, 35, 35)
_OFF = (0, 0, 0)

_IAQ_COLORS = {
    "excellent": _GREEN,
    "good": _TEAL,
    "moderate": _YELLOW,
    "poor": _ORANGE,
    "very_poor": _RED,
}

BLINK_PERIOD_MS = 300
FAST_BLINK_MS = 120


class StatusLED:
    def __init__(self):
        Pin(RGB_PWR_PIN, Pin.OUT, value=1)  # enable RGB power rail
        self.np = neopixel.NeoPixel(Pin(RGB_DATA_PIN), 1)
        self.status = "ap"       # "ap" | "connected" | "lost"
        self.iaq_key = None      # None (still calibrating) or an _IAQ_COLORS key
        self.override = None     # None | "restart_armed" | "restarting" (button feedback)
        self._set(_OFF)

    def _set(self, color):
        self.np[0] = color
        self.np.write()

    def set_status(self, status):
        """status: 'ap', 'connected' or 'lost'."""
        self.status = status

    def set_override(self, mode):
        """Button feedback: 'restart_armed', 'restarting' or None (= normal)."""
        self.override = mode
        if mode == "restarting":
            self._set(_WHITE)   # set immediately - the reset follows shortly

    def set_iaq_key(self, key):
        """Called whenever a fresh IAQ score comes in - pass the second
        element of iaq.classify(score) ('excellent'/'good'/'moderate'/
        'poor'/'very_poor'), or None while still calibrating/no reading
        yet. Only shown while status == 'connected'."""
        self.iaq_key = key

    async def run(self):
        blink_on = True
        while True:
            if self.override == "restarting":
                self._set(_WHITE)
                await asyncio.sleep_ms(FAST_BLINK_MS)
                continue
            if self.override == "restart_armed":
                self._set(_PURPLE if blink_on else _OFF)
                blink_on = not blink_on
                await asyncio.sleep_ms(FAST_BLINK_MS)
                continue

            if self.status == "ap":
                self._set(_BLUE if blink_on else _OFF)
                blink_on = not blink_on
                await asyncio.sleep_ms(BLINK_PERIOD_MS)
                continue

            if self.status == "lost":
                self._set(_RED if blink_on else _OFF)
                blink_on = not blink_on
                await asyncio.sleep_ms(BLINK_PERIOD_MS)
                continue

            # status == "connected"
            color = _IAQ_COLORS.get(self.iaq_key, _BLUE)  # _BLUE = still calibrating
            self._set(color)
            await asyncio.sleep_ms(BLINK_PERIOD_MS)
