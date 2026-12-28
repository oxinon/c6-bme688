import time
from machine import Pin, I2C

i2c = I2C(0, sda=Pin(2), scl=Pin(1), freq=100000)
A = 0x77
r = lambda x: i2c.readfrom_mem(A, x, 1)[0]

print("=== BME688 MANUAL MAX WAIT TEST ===")

# 1. Setze einen hohen, aber realistischen Heizwiderstand (0xC0 entspricht ca. 350-380°C)
i2c.writeto_mem(A, 0x5A, bytes([0xC0]))

# 2. Setze die MAXIMALE Gas-Wartezeit: 0xFF = Multiplikator 64 * 63 = 4032 ms (4 Sekunden!)
i2c.writeto_mem(A, 0x64, bytes([0xFF]))

# 3. Oversampling einstellen
i2c.writeto_mem(A, 0x72, bytes([0x02]))  # HUM x2
i2c.writeto_mem(A, 0x74, bytes([0x8C]))  # TEMP x4, PRESS x2

# 4. Gas-Messung aktivieren (BME688 nutzt Bit 5 = 0x20)
i2c.writeto_mem(A, 0x71, bytes([0x20]))

print("Starte Messungen (bitte nach Messung 2 Alkohol/Marker nah halten!)")
for n in range(8):
    # Forced Mode triggern
    ctrl = r(0x74)
    ctrl = (ctrl & 0xFC) | 0x01
    i2c.writeto_mem(A, 0x74, bytes([ctrl]))
    
    # Auf neue Daten warten (Timeout nach 5 Sekunden)
    for t in range(1000):
        time.sleep(0.005)
        status = r(0x1D)
        if status & 0x80:  # New Data Bit
            break
            
    gas_lsb = r(0x2B)
    gas_msb = r(0x2A)
    heat_stab = (gas_lsb >> 4) & 1
    gas_valid = (gas_lsb >> 5) & 1
    adc_gas = ((gas_msb << 2) | (gas_lsb >> 6))
    
    print(f"Messung {n}: STATUS=0x{status:02X} | HeatStab={heat_stab} | GasValid={gas_valid} | ADC={adc_gas}")
    
    if n == 2:
        print(">>> JETZT ALKOHOL ODER MARKER NAHE HALTEN! <<<")
        
    time.sleep(1)  # 1 Sekunde Pause vor dem nächsten Trigger

print("=== ENDE ===")
