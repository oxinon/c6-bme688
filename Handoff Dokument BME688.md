# Handoff-Dokument: BME688 Debugging-Session

## 1. Ausgangslage

**Problem:** BME688-Sensor liefert konstante Gas-Werte (~782.717 Ohm), die sich über 24 Stunden nicht ändern und auch nicht auf Reizstoffe (Alkohol, Marker, Atem) reagieren.

**Hardware-Setup:**
- Sensor: BME688 (I2C-Adresse `0x77`)
- Mikrocontroller: Raspberry Pi Pico (MicroPython)
- I2C-Pins: SDA=GP2, SCL=GP1, Frequenz=100 kHz
- Verbindung: USB (`/dev/ttyACM2`)
- Host-PC: Linux (Ubuntu/Debian-basiert)
- Tool: `mpremote` für Kommunikation mit dem Pico

---

## 2. Identifizierte Bugs im Original-Treiber (`bme680.py`)

Im Laufe der Debugging-Session wurden **vier fundamentale Bugs** im Adafruit-Treiber entdeckt:

### Bug 1: Falsches `run_gas`-Enable-Bit für BME688
- **BME680:** Bit 4 (`0x10`) in Register `CTRL_GAS_1` (`0x71`)
- **BME688:** Bit 5 (`0x20`) in Register `CTRL_GAS_1` (`0x71`)
- **Ursache:** Bosch-Datenblatt-Errata (falsch dokumentiert in mehreren Druckversionen)
- **Erkennung:** Über Register `0xF0` (Variant-ID): `0x00` = BME680, `0x01` = BME688

### Bug 2: Falsche Register-Reihenfolge
- **Falsch (Original):** `CTRL_MEAS` (0x74) → `CTRL_HUM` (0x72)
- **Richtig:** `CTRL_HUM` (0x72) → `CTRL_MEAS` (0x74)
- **Grund:** Laut Datenblatt wird `CTRL_HUM` nur übernommen, wenn **danach** `CTRL_MEAS` geschrieben wird.

### Bug 3: Falsche Kalibrierungs-Register für Heater
- **Falsch (Original):** `0x00`, `0x02`, `0x04`
- **Richtig:** `0xE7` (res_heat_val), `0xE8` (heat_range), `0xE9` (range_sw_err)
- **Symptom:** `sw_err` wurde mit `15.0` ausgelesen (sollte 0-1 sein)

### Bug 4: Hartcodierter Heater-Wert
- **Original:** `RES_HEAT_0 = 0x73` (fest, ignoriert individuelle Chip-Kalibrierung)
- **Korrektur:** Dynamische Berechnung über `_calc_heater_resistance(target_temp_c)`

---

## 3. Wichtige Register-Map (BME688)

| Register | Funktion |
|----------|----------|
| `0xD0` | Chip-ID (immer `0x61`) |
| `0xF0` | Variant-ID (`0x00`=BME680, `0x01`=BME688) |
| `0x1D` | MEAS_STATUS (Bit 7 = new_data) |
| `0x22-0x24` | Temperatur-ADC (24-bit) |
| `0x25-0x26` | Feuchtigkeits-ADC |
| `0x1F-0x21` | Druck-ADC |
| **`0x2A`** | **Gas-ADC MSB** |
| **`0x2B`** | **Gas-ADC LSB + Range (Bits 3:0) + heat_stab (Bit 4) + gas_valid (Bit 5)** |
| `0x5A` | RES_HEAT_0 (Heizwiderstand) |
| `0x64` | GAS_WAIT_0 (Heizdauer) |
| `0x71` | CTRL_GAS_1 (run_gas_r Enable) |
| `0x72` | CTRL_HUM (Humidity Oversampling) |
| `0x74` | CTRL_MEAS (Temp/Pressure Oversampling + Mode) |
| `0x75` | CONFIG (IIR-Filter) |
| `0xE0` | Soft-Reset (Wert `0xB6`) |
| `0xE7` | res_heat_val (signed 8-bit) |
| `0xE8` | res_heat_range (Bits 5:4) |
| `0xE9` | range_sw_err (signed 8-bit) |

---

## 4. Durchgeführte Tests (reproduzierbar)

### Test 1: Basis-Identifikation
```bash
mpremote connect /dev/ttyACM2 exec "from machine import Pin, I2C; \
i2c = I2C(0, sda=Pin(2), scl=Pin(1), freq=100000); \
A = 0x77; r = lambda reg: i2c.readfrom_mem(A, reg, 1)[0]; \
print('CHIP_ID 0xD0 = 0x%02X' % r(0xD0)); \
print('VARIANT 0xF0 = 0x%02X' % r(0xF0))"
```
**Ergebnis:** `CHIP_ID=0x61`, `VARIANT=0x01` → Bestätigt BME688

### Test 2: Roh-Gas-Register auslesen
```bash
mpremote connect /dev/ttyACM2 run diag_gas.py
```
**Script-Inhalt (`diag_gas.py`):**
```python
import time
from machine import Pin, I2C
import bme680

i2c = I2C(0, sda=Pin(2), scl=Pin(1), freq=100000)
sensor = bme680.BME680_I2C(i2c=i2c, address=0x77)

for i in range(10):
    gas = sensor.gas
    status = i2c.readfrom_mem(0x77, 0x1D, 1)[0]
    gas_valid = (status & 0x20) != 0
    new_data = (status & 0x80) != 0
    gas_msb = i2c.readfrom_mem(0x77, 0x2A, 1)[0]
    gas_lsb = i2c.readfrom_mem(0x77, 0x2B, 1)[0]
    adc_gas = ((gas_msb << 2) | (gas_lsb >> 6))
    print(f"#{i:02d} | Gas: {gas:>7} Ohm | Status: 0x{status:02X} | GasValid: {gas_valid} | NewData: {new_data} | ADC: {adc_gas}")
    time.sleep(2)
```

### Test 3: Kalibrierungsdaten auslesen
```bash
mpremote connect /dev/ttyACM2 run check_calibration.py
```
**Script-Inhalt (`check_calibration.py`):**
```python
from machine import Pin, I2C
import bme680

i2c = I2C(0, sda=Pin(2), scl=Pin(1), freq=100000)
sensor = bme680.BME680_I2C(i2c=i2c, address=0x77)

print(f"Variant ID: 0x{sensor._variant_id:02X}")
print(f"Run Gas Bit: 0x{sensor._run_gas_bit:02X}")
print(f"Heater-Kalibrierung:")
print(f"  _heat_range: {sensor._heat_range}")
print(f"  _heat_val:   {sensor._heat_val}")
print(f"  _sw_err:     {sensor._sw_err}")
print(f"Berechnete Heater-Resistance für 300°C: 0x{sensor._calc_heater_resistance(300):02X}")
```

### Test 4: Heater-Verifikation mit Read-back
```bash
mpremote connect /dev/ttyACM2 run verify_heater.py
```
**Script-Inhalt (`verify_heater.py`):**
```python
import time
from machine import Pin, I2C

i2c = I2C(0, sda=Pin(2), scl=Pin(1), freq=100000)
A = 0x77
r = lambda x: i2c.readfrom_mem(A, x, 1)[0]

# Soft Reset
i2c.writeto_mem(A, 0xE0, bytes([0xB6]))
time.sleep(0.1)

# Maximale Heizung setzen und Read-back
i2c.writeto_mem(A, 0x5A, bytes([0xFF]))  # RES_HEAT_0
i2c.writeto_mem(A, 0x64, bytes([0x7F]))  # GAS_WAIT_0
i2c.writeto_mem(A, 0x71, bytes([0x20]))  # CTRL_GAS_1 (BME688: Bit 5)
i2c.writeto_mem(A, 0x72, bytes([0x02]))  # CTRL_HUM
i2c.writeto_mem(A, 0x74, bytes([0x8C]))  # CTRL_MEAS

print(f"Read-back: RES_HEAT=0x{r(0x5A):02X}, GAS_WAIT=0x{r(0x64):02X}, CTRL_GAS=0x{r(0x71):02X}")

# Messung triggern
ctrl = r(0x74)
i2c.writeto_mem(A, 0x74, bytes([(ctrl & 0xFC) | 0x01]))

# Status beobachten
for i in range(30):
    time.sleep(0.05)
    status = r(0x1D)
    gas_r = r(0x2B)
    heat_stab = (gas_r >> 4) & 1
    gas_valid = (gas_r >> 5) & 1
    print(f"t={(i+1)*50:3d}ms STATUS=0x{status:02X} heat_stab={heat_stab} gas_valid={gas_valid}")
    if status & 0x80:
        break
```

### Test 5: Temperatur-Monitoring während Heizung
```bash
mpremote connect /dev/ttyACM2 run test_heater_temp.py
```
**Ergebnis:** Temperatur stieg von 24,5°C auf 27,4°C → Heizung erzeugt Wärme.

### Test 6: Strom- und Spannungsmessung (manuell mit Multimeter)
- **Ruhezustand (Heizung AUS):** 86 mA
- **Mit Heizung:** 107 mA
- **Differenz (Heizstrom):** 21 mA ✓ (normal, laut Datenblatt 20-35 mA)
- **Spannung am Sensor:** stabil bei 3,28V ✓
- **Eingangsspannung Board:** stabil bei 5,16V ✓

---

## 5. Finale Diagnose

| Kriterium | Ergebnis | Bewertung |
|-----------|----------|-----------|
| I2C-Kommunikation | funktioniert | ✓ |
| Chip-ID korrekt | `0x61` | ✓ |
| Variant-ID korrekt | `0x01` (BME688) | ✓ |
| Temperatur-Messung | 25°C, plausibel | ✓ |
| Feuchtigkeits-Messung | ~60%, plausibel | ✓ |
| Druck-Messung | ~1014 hPa, plausibel | ✓ |
| Register-Schreiben | Read-back OK | ✓ |
| Heizstrom | 21 mA (normal) | ✓ |
| Versorgungsspannung | 3,28V stabil | ✓ |
| Temperaturanstieg bei Heizung | ~3°C | ✓ (Heizung funktioniert physikalisch) |
| `heat_stab_r` Bit | immer `0` | ❌ |
| `gas_valid_r` Bit | immer `0` | ❌ |
| `ADC_GAS` | immer `0` | ❌ |

**Diagnose:** Der **interne Temperatursensor der Heizplatte** ist defekt. Die Heizung erzeugt zwar physikalisch Wärme (21 mA Strom, ~3°C Temperaturanstieg messbar), aber der Chip "weiß" nicht, wie heiß die Heizplatte wirklich ist. Er wartet vergeblich auf das Signal "Zieltemperatur erreicht", timeoutet und verwirft die Gas-Messung als ungültig.

---

## 6. Empfehlung

### Kurzfristig:
**Sensor ersetzen.** Kein Software-Fix kann einen defekten internen Temperatursensor reparieren.

### Für den neuen Sensor:
Die korrigierte `bme680.py` (siehe Knowledge Base, zweite und dritte Version) enthält alle Fixes und ist vollständig BME688-kompatibel. Wichtige Änderungen:

```python
# 1. Variant-Erkennung in __init__
self._variant_id = self._read_byte(0xF0)
self._run_gas_bit = (0x20 if self._variant_id == 0x01 else 0x10)

# 2. Korrekte Register-Reihenfolge in _perform_reading
self._write(0x72, [self._humidity_oversample])      # ZUERST CTRL_HUM
self._write(0x74, [(self._temp_oversample << 5) |   # DANN CTRL_MEAS
                   (self._pressure_oversample << 2)])

# 3. Korrekte Kalibrierungs-Register in _read_calibration
self._heat_range = (self._read_byte(0xE8) & 0x30) >> 4
raw_heat_val = self._read_byte(0xE7)
self._heat_val = raw_heat_val - 256 if raw_heat_val > 127 else raw_heat_val
raw_sw_err = self._read_byte(0xE9)
self._sw_err = raw_sw_err - 256 if raw_sw_err > 127 else raw_sw_err

# 4. Dynamische Heater-Berechnung statt hartcodiertem 0x73
self._write(0x5A, [self._calc_heater_resistance(300)])
```

### Validierung des neuen Sensors:
Nach dem Einsetzen des neuen Sensors mit dem korrigierten Treiber sollte `diag_gas.py` folgende Werte zeigen:
- `GasValid: True`
- `NewData: True`
- `ADC_GAS` zwischen 10.000 und 100.000
- `Gas`-Wert in Ohm bricht bei Alkohol/Marker/Atem sofort ein (z.B. von 700.000 auf 30.000 Ohm)

---

## 7. Hinweise zum BME688

- Der BME688 unterstützt offiziell den **BSEC-Algorithmus** von Bosch für kalibrierte IAQ-Werte (Indoor Air Quality). BSEC ist eine proprietäre C-Bibliothek, die unter MicroPython nicht direkt läuft.
- Für reine Roh-Widerstandswerte in Ohm ist der vorliegende Treiber ausreichend.
- **Burn-In-Phase:** Brandneue BME688-Sensoren benötigen 24-48 Stunden Dauerbetrieb mit aktiver Heizung, bevor sich die chemische Schicht stabilisiert und sinnvolle Werte liefert.
