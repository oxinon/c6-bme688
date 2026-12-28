# NanoC6 BME688 station

Air quality station with an M5Stack NanoC6 (ESP32-C6) and a Bosch BME688 or BME680 sensor, written in MicroPython. It measures temperature,
humidity, pressure and gas resistance, works out an air quality score and shows everything in its own web interface, in English or German.

![Overview with live values of two stations and the history of 24 hours](docs/overview.png)

(Picture with simulated readings, `127.0.0.1` is the test PC.)

## What it can do

- **Live values and charts** for up to 24 hours, without anything from the internet: design, fonts and scripts come from the device.
- **Air quality score (IAQ)** from 0 to 100, higher is better. The station learns by itself what good air is. This is an approximation, not the
  algorithm of Bosch (BSEC), and it gives no concentrations of pollutants.
- **Status LED:** green, teal, yellow, orange or red for the air quality, blue while calibrating, blinking blue in setup mode, blinking red without WiFi.
- **Second station:** enter its address, and the charts show both, with the differential pressure between the two places.
- **24 h log** in RAM, one averaged row per minute, as a CSV download (German Excel or standard format).
- **Buffer for a collector:** every reading of the last hour is kept until another device has fetched and acknowledged it, see below.
- Settings in the browser: WiFi, fixed IP address, sensor offsets, intervals, calibration, light or dark design.

Log and buffer are only in RAM, a restart clears them.

## Hardware

| Part | Connection |
|---|---|
| M5Stack NanoC6 | |
| BME688 or BME680 board, I2C address 0x77 (or 0x76) | Grove port: **SDA = G2, SCL = G1** |

SDA and SCL are swapped compared with the usual Grove order of the NanoC6. If the sensor is not found, swap the two pins in `main.py`.

Button: a short click calibrates again (best right after airing out), holding it for 5 seconds restarts the station.

## Setting up

1. Install the UIFlow2 firmware for the NanoC6 (tested with 2.5.6) from
   [m5stack/uiflow-micropython](https://github.com/m5stack/uiflow-micropython/releases). This erases the device.
2. On a Linux PC: `pip install --user pyserial mpremote mpy-cross`, connect the NanoC6 by USB and run

   ```bash
   bash copy_to_nanoc6_bme688.sh /dev/ttyACM0
   mpremote connect /dev/ttyACM0 reset
   ```

   The settings on the device (`/flash/config.json`) are kept.
3. Without a known WiFi the station opens its own, `NanoC6-Setup-...` with the password `configure123`. Connect to it, open
   `http://192.168.4.1/settings` and enter your WiFi.

**There is no login and no HTTPS.** Everybody in the same network can read the values and change the settings, so do not make the station
reachable from the internet. The password of the setup WiFi is public; it can be changed in `wifi_manager.py`.

## Interfaces

| Address | Content |
|---|---|
| `GET /api/status` | current values and state (JSON) |
| `GET /api/history` | 24 h log (JSON) |
| `GET /api/buffer` | readings in packets for a collector, released with `?boot=<id>&ack=<seq>` |
| `GET /buffer.csv`, `GET /log.csv` | buffer and 24 h log as CSV |
| `POST /recalibrate` | start the calibration again |

The packets of `/api/buffer` are described in [CHANGES.md](CHANGES.md) (German).

## On the PC

The web interface with simulated readings, without a device (Python 3 and `mpy-cross`):

```bash
STAGE=/tmp/stage bash copy_to_nanoc6_bme688.sh
python3 pc/run_pc.py /tmp/stage 8104          # http://127.0.0.1:8104/
```

## Files

`main.py` (sensor tasks, button), `bme680.py` (driver for BME680 and BME688), `iaq.py` (score), `buffer.py` and `datalog.py` (buffer and 24 h log),
`webserver.py` with `web/`, `wifi_manager.py`, `led.py`, `config.py`.

`test_*.py`, `check_*.py`, `diag_gas.py`, `verify_heater.py`, `*_heater_test.py`, `test-gas-info.txt` and "Handoff Dokument BME688.md" (German) come from
the search for a fault in the gas measurement and are not copied to the device. The register addresses in that document are partly outdated;
the ones in `bme680.py` count. `webserver-old.py` is the previous web interface and is no longer used.

## Licence

MIT, see [LICENSE](LICENSE). The oxinon.com logo is not covered by the MIT licence; please replace it if you publish your own version.

Parts by others:

- `bme680.py` is based on the driver by ladyada for Adafruit Industries, `neopixel.py` is by Damien P. George and Jim Mussared, both under the
  MIT licence, see [THIRD-PARTY-LICENSES.txt](THIRD-PARTY-LICENSES.txt).
- The fonts Inter and Montserrat have their own licences in `web/static/assets/fonts`.
