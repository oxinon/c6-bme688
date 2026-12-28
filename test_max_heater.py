import time
from machine import Pin, I2C

i2c = I2C(0, sda=Pin(2), scl=Pin(1), freq=100000)
A = 0x77
r = lambda x: i2c.readfrom_mem(A, x, 1)[0]

print("=== BME688 MAX HEATER TEST ===")

# 1. Maximale Heizung setzen
print("Setze MAXIMALE Heizung...")
i2c.writeto_mem(A, 0x5A, bytes([0xFF]))  # RES_HEAT_0 = Maximum
i2c.writeto_mem(A, 0x64, bytes([0x7F]))  # GAS_WAIT_0 = Maximum (127 ms)
print("RES_HEAT_0 = 0x%02X" % r(0x5A))
print("GAS_WAIT_0 = 0x%02X" % r(0x64))
print()

# 2. Oversampling setzen
print("Setze Oversampling...")
i2c.writeto_mem(A, 0x72, bytes([0x02]))  # CTRL_HUM = 2x oversampling
i2c.writeto_mem(A, 0x74, bytes([0x8C]))  # CTRL_MEAS = temp 4x, press 2x
print("CTRL_HUM = 0x%02X" % r(0x72))
print("CTRL_MEAS = 0x%02X" % r(0x74))
print()

# 3. Gas-Messung aktivieren (BME688: Bit 5)
print("Aktiviere Gas-Messung...")
i2c.writeto_mem(A, 0x71, bytes([0x20]))  # CTRL_GAS_1 = run_gas_r (Bit 5)
print("CTRL_GAS_1 = 0x%02X" % r(0x71))
print()

# 4. Messungen triggern und Status beobachten
print("--- Messungen ---")
for n in range(5):
    # Forced Mode triggern
    ctrl = r(0x74)
    ctrl = (ctrl & 0xFC) | 0x01
    i2c.writeto_mem(A, 0x74, bytes([ctrl]))
    
    # Warten und Status beobachten
    for t in range(40):
        time.sleep(0.05)
        status = r(0x1D)
        gas_r = r(0x2B)
        heat_stab = (gas_r >> 4) & 1
        gas_valid = (gas_r >> 5) & 1
        
        if status & 0x80:  # New data
            break
    
    # Ergebnisse
    adc_gas = ((r(0x2A) << 2) | (r(0x2B) >> 6))
    gas_range = r(0x2B) & 0x0F
    
    print(f"Messung {n}: STATUS=0x{status:02X} heat_stab={heat_stab} gas_valid={gas_valid} ADC={adc_gas} range={gas_range}")
    time.sleep(0.5)

print("=== ENDE ===")
