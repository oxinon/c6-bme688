import time
from machine import Pin, I2C

i2c = I2C(0, sda=Pin(2), scl=Pin(1), freq=100000)
A = 0x77
r = lambda x: i2c.readfrom_mem(A, x, 1)[0]

print("=== BME688 HEATER TEMPERATURE TEST ===")
print("Dieser Test prüft, ob die Heizung überhaupt Wärme erzeugt.")
print()

# 1. Basis-Temperatur messen (Heizung AUS)
print("1. Basis-Temperatur (Heizung AUS):")
i2c.writeto_mem(A, 0x71, bytes([0x00]))  # Gas AUS
i2c.writeto_mem(A, 0x74, bytes([0x8C]))  # Forced mode
for i in range(3):
    ctrl = r(0x74)
    ctrl = (ctrl & 0xFC) | 0x01
    i2c.writeto_mem(A, 0x74, bytes([ctrl]))
    time.sleep(0.1)
    
    # Temperatur lesen
    t_raw = (r(0x22) << 12) | (r(0x23) << 4) | (r(0x24) >> 4)
    print(f"   Messung {i}: T_raw = {t_raw}")
    time.sleep(0.5)

print()

# 2. Heizung aktivieren und Temperatur beobachten
print("2. Heizung MAXIMAL aktivieren (0xFF):")
i2c.writeto_mem(A, 0x5A, bytes([0xFF]))  # RES_HEAT_0 = Maximum
i2c.writeto_mem(A, 0x64, bytes([0x7F]))  # GAS_WAIT_0 = Maximum
i2c.writeto_mem(A, 0x71, bytes([0x20]))  # Gas AN (BME688)

print("   Temperatur während Heizung (10 Messungen, je 200ms):")
for i in range(10):
    ctrl = r(0x74)
    ctrl = (ctrl & 0xFC) | 0x01
    i2c.writeto_mem(A, 0x74, bytes([ctrl]))
    time.sleep(0.2)
    
    # Temperatur lesen
    t_raw = (r(0x22) << 12) | (r(0x23) << 4) | (r(0x24) >> 4)
    status = r(0x1D)
    gas_r = r(0x2B)
    heat_stab = (gas_r >> 4) & 1
    
    print(f"   t={i*200:4d}ms: T_raw={t_raw:5d}  heat_stab={heat_stab}  STATUS=0x{status:02X}")

print()
print("=== ENDE ===")
print()
print("INTERPRETATION:")
print("- Wenn T_raw während der Heizung ANSTEIGT (z.B. von 50000 auf 60000+):")
print("  → Heizung funktioniert teilweise, aber erreicht nicht genug Temperatur")
print("  → Möglicherweise Kalibrierungsproblem oder Sensor altert")
print()
print("- Wenn T_raw KONSTANT bleibt oder nur minimal steigt:")
print("  → Heizung ist defekt (Hardware-Fehler)")
print("  → Sensor muss ersetzt werden")
