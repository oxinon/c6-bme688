import time
from machine import Pin, I2C

i2c = I2C(0, sda=Pin(2), scl=Pin(1), freq=100000)
A = 0x77
r = lambda x: i2c.readfrom_mem(A, x, 1)[0]

print("=== BME688 HEATER VERIFICATION ===")

# 1. Soft Reset
print("1. Soft Reset...")
i2c.writeto_mem(A, 0xE0, bytes([0xB6]))
time.sleep(0.1)
print("   CHIP_ID nach Reset: 0x%02X" % r(0xD0))
print("   VARIANT_ID: 0x%02X" % r(0xF0))
print()

# 2. Register VOR dem Schreiben lesen
print("2. Register VOR dem Schreiben:")
print("   RES_HEAT_0 (0x5A) = 0x%02X" % r(0x5A))
print("   GAS_WAIT_0 (0x64) = 0x%02X" % r(0x64))
print("   CTRL_GAS_1 (0x71) = 0x%02X" % r(0x71))
print()

# 3. Heizung schreiben und SOFORT lesen (Read-back)
print("3. Heizung setzen und Read-back:")
i2c.writeto_mem(A, 0x5A, bytes([0xFF]))
time.sleep(0.01)
print("   RES_HEAT_0 geschrieben: 0xFF, gelesen: 0x%02X" % r(0x5A))

i2c.writeto_mem(A, 0x64, bytes([0x7F]))
time.sleep(0.01)
print("   GAS_WAIT_0 geschrieben: 0x7F, gelesen: 0x%02X" % r(0x64))
print()

# 4. Gas-Messung aktivieren
print("4. Gas-Messung aktivieren:")
i2c.writeto_mem(A, 0x71, bytes([0x20]))
time.sleep(0.01)
print("   CTRL_GAS_1 geschrieben: 0x20, gelesen: 0x%02X" % r(0x71))
print()

# 5. Oversampling setzen
print("5. Oversampling setzen:")
i2c.writeto_mem(A, 0x72, bytes([0x02]))
i2c.writeto_mem(A, 0x74, bytes([0x8C]))
time.sleep(0.01)
print("   CTRL_HUM = 0x%02X" % r(0x72))
print("   CTRL_MEAS = 0x%02X" % r(0x74))
print()

# 6. Messung triggern und LANGSAM beobachten
print("6. Messung triggern und Status beobachten (50ms Intervall):")
ctrl = r(0x74)
ctrl = (ctrl & 0xFC) | 0x01
i2c.writeto_mem(A, 0x74, bytes([ctrl]))

for i in range(30):
    time.sleep(0.05)
    status = r(0x1D)
    gas_r = r(0x2B)
    heat_stab = (gas_r >> 4) & 1
    gas_valid = (gas_r >> 5) & 1
    new_data = (status >> 7) & 1
    
    print("   t=%03dms STATUS=0x%02X new_data=%d heat_stab=%d gas_valid=%d" % (
        (i+1)*50, status, new_data, heat_stab, gas_valid))
    
    if new_data:
        break

print()
print("7. Finale Register:")
print("   STATUS (0x1D) = 0x%02X" % r(0x1D))
print("   GAS_MSB (0x2A) = 0x%02X" % r(0x2A))
print("   GAS_LSB (0x2B) = 0x%02X" % r(0x2B))
