import time
from machine import Pin, I2C
import bme680

i2c = I2C(0, sda=Pin(2), scl=Pin(1), freq=100000)
A = 0x77
r = lambda x: i2c.readfrom_mem(A, x, 1)[0]

print("=== TIEFE BME688 DIAGNOSE ===")

# 1. Sensor initialisieren
sensor = bme680.BME680_I2C(i2c=i2c, address=A)
print("Variant ID: 0x%02X" % sensor._variant_id)
print("Run Gas Bit: 0x%02X" % sensor._run_gas_bit)
print("Heater Res: 0x%02X" % r(0x5A))
print("Gas Wait:   0x%02X" % r(0x64))
print()

# 2. Register VOR der Messung
print("--- Register VOR Messung ---")
print("CTRL_GAS_0 0x70 = 0x%02X" % r(0x70))
print("CTRL_GAS_1 0x71 = 0x%02X" % r(0x71))
print("CTRL_HUM   0x72 = 0x%02X" % r(0x72))
print("CTRL_MEAS  0x74 = 0x%02X" % r(0x74))
print("CONFIG     0x75 = 0x%02X" % r(0x75))
print()

# 3. Messung manuell triggern (exakt wie der Treiber)
print("--- Messung triggern ---")
# CTRL_HUM zuerst
i2c.writeto_mem(A, 0x72, bytes([sensor._humidity_oversample]))
# CTRL_MEAS (ohne forced)
i2c.writeto_mem(A, 0x74, bytes([(sensor._temp_oversample << 5) | (sensor._pressure_oversample << 2)]))
# CTRL_GAS_1 mit korrektem run_gas Bit
gas_val = sensor._run_gas_bit
print("Schreibe CTRL_GAS_1 = 0x%02X" % gas_val)
i2c.writeto_mem(A, 0x71, bytes([gas_val]))
# CTRL_MEAS mit forced mode
ctrl = r(0x74)
ctrl = (ctrl & 0xFC) | 0x01
print("Schreibe CTRL_MEAS  = 0x%02X (forced)" % ctrl)
i2c.writeto_mem(A, 0x74, bytes([ctrl]))

# 4. Warten und Status beobachten
print()
print("--- Status beobachten ---")
for i in range(20):
    time.sleep(0.05)
    status = r(0x1D)
    gas_r = r(0x2B)
    print("t=%03dms STATUS=0x%02X gas_r=0x%02X (valid=%d stab=%d)" % (
        (i+1)*50, status, gas_r, (gas_r >> 5) & 1, (gas_r >> 4) & 1))
    if status & 0x80:
        break

# 5. Ergebnisse
print()
print("--- Ergebnisse ---")
print("STATUS     0x1D = 0x%02X" % r(0x1D))
print("GAS_MSB    0x2A = 0x%02X" % r(0x2A))
print("GAS_LSB    0x2B = 0x%02X" % r(0x2B))
adc = ((r(0x2A) << 2) | (r(0x2B) >> 6))
rng = r(0x2B) & 0x0F
print("ADC_GAS = %d, RANGE = %d" % (adc, rng))
print("CTRL_GAS_1 0x71 = 0x%02X (nach Messung)" % r(0x71))
print("=== ENDE ===")
