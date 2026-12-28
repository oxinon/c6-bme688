from machine import Pin, I2C

i2c = I2C(0, sda=Pin(2), scl=Pin(1), freq=100000)
A = 0x77

print("=== BME688 RAW KALIBRIERUNGS-CHECK ===")
print()

# Wichtige Kalibrierungsregister direkt auslesen
print("Heater-Kalibrierung:")
print(f"  Register 0x00 (res_heat_val): 0x{i2c.readfrom_mem(A, 0x00, 1)[0]:02X}")
print(f"  Register 0x02 (heat_range):   0x{i2c.readfrom_mem(A, 0x02, 1)[0]:02X}")
print(f"  Register 0x04 (sw_err):       0x{i2c.readfrom_mem(A, 0x04, 1)[0]:02X}")
print()

# Gas-Kalibrierung aus Register-Bereich 0xE1-0xF0
print("Gas-Kalibrierungsregister (0xE1-0xF0):")
for reg in range(0xE1, 0xF1):
    val = i2c.readfrom_mem(A, reg, 1)[0]
    print(f"  0x{reg:02X} = 0x{val:02X} ({val})")
print()

# Temperatur-Kalibrierung aus Register-Bereich 0xE9-0xF0
print("Temperatur-Kalibrierungsregister:")
for reg in [0xE9, 0xEA, 0xEB, 0xEC, 0xED, 0xEE, 0xEF, 0xF0]:
    val = i2c.readfrom_mem(A, reg, 1)[0]
    print(f"  0x{reg:02X} = 0x{val:02X} ({val})")
print()

print("=== INTERPRETATION ===")
sw_err_raw = i2c.readfrom_mem(A, 0x04, 1)[0]
sw_err_val = (sw_err_raw & 0xF0) >> 4
print(f"sw_err raw: 0x{sw_err_raw:02X}, extracted: {sw_err_val}")
if sw_err_val > 3:
    print("⚠️  WARNUNG: sw_err > 3 ist abnormal!")
    print("   Mögliche Ursachen:")
    print("   1. Kalibrierungsdaten sind korrupt")
    print("   2. Sensor wurde nicht korrekt initialisiert")
    print("   3. Hardware-Defekt im Sensor")
else:
    print("✓ sw_err Wert ist im normalen Bereich")
print("=== ENDE ===")
