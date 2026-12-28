import time
from machine import Pin, I2C
import bme680

i2c = I2C(0, sda=Pin(2), scl=Pin(1), freq=100000)

# Sensor initialisieren
sensor = bme680.BME680_I2C(i2c=i2c, address=0x77)

# 🔥 MANUELL HEIZUNG AUF MAXIMAL (0xFF) SETZEN 🔥
sensor._write(0x5A, [0xFF])  # RES_HEAT_0
sensor._write(0x64, [0x7F])  # GAS_WAIT_0 = max

print("=== BME688 MIT MAX-HEIZUNG ===")
for i in range(10):
    gas = sensor.gas
    temp = sensor.temperature
    status = sensor._read(0x1D, 1)[0]
    gas_lsb = sensor._read(0x2B, 1)[0]
    heat_stab = (gas_lsb >> 4) & 1
    gas_valid = (gas_lsb >> 5) & 1
    
    print(f"#{i} | Temp={temp:.1f}°C | Gas={gas:>7} Ohm | HeatStab={heat_stab} | GasValid={gas_valid}")
    time.sleep(1)
