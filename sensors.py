"""
I2C sensor selection for the NanoC6 station (same idea as in the
atom-universal project): which sensor hangs on the Grove I2C port is
chosen in the web UI (Settings -> Hardware, config key "sensor").

  "none"    no sensor - no I2C access, no sensor task, no 24 h log; the
            dashboard and the sensor settings are hidden
  "bme688"  Bosch BME688/BME680 (temperature, humidity, pressure, gas, IAQ)

Kept tiny on purpose (the C6 has little RAM): only the list of choices
lives here. The drivers are imported by main.py only for the selected
sensor.

Adding a sensor later: add it to CHOICES, start its task in main.py and
give it a dashboard block in web/overview.html.
"""

# (config value, label in the Settings drop-down, short name)
CHOICES = (
    ("none", "None", "none"),
    ("bme688", "BME688 / BME680 (temperature, humidity, pressure, gas, IAQ)", "BME688"),
)


def valid(kind):
    for item in CHOICES:
        if item[0] == kind:
            return True
    return False


def name(kind):
    for item in CHOICES:
        if item[0] == kind:
            return item[2]
    return str(kind)
