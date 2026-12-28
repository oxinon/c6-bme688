from machine import Pin, I2C
import time

i2c = I2C(0, sda=Pin(2), scl=Pin(1), freq=100000)
A = 0x77
r = lambda x: i2c.readfrom_mem(A, x, 1)[0]

print('=== BME688 GAS TEST (KORREKTE REGISTER 0x2A & 0x2B) ===')

# 1. Heater Profile 0 konfigurieren
i2c.writeto_mem(A, 0x5A, b'\x73') # res_heat_0
i2c.writeto_mem(A, 0x64, b'\x65') # gas_wait_0

# 2. Gas Messung aktivieren (CTRL_GAS_1 = 0x71, Bit 4 setzen -> 0x10)
i2c.writeto_mem(A, 0x71, b'\x10')

print('--- Starte Messungen ---')
for n in range(5):
    # Forced Mode triggern (CTRL_MEAS = 0x74)
    ctrl = (r(0x74) & 0xFC) | 0x01
    i2c.writeto_mem(A, 0x74, bytes([ctrl]))
    
    # Warten auf neue Daten (Status 0x1D, Bit 7 = 1)
    timeout = 100
    while timeout > 0:
        status = r(0x1D)
        if status & 0x80:
            break
        time.sleep(0.05)
        timeout -= 1
        
    if timeout == 0:
        print('Messung', n, 'TIMEOUT')
        continue

    # KORREKTE Gas Register lesen: 0x2A (MSB) und 0x2B (LSB)
    msb = r(0x2A)
    lsb = r(0x2B)
    
    adc_gas = ((msb << 2) | (lsb >> 6))
    gas_range = lsb & 0x0F
    
    print('Messung', n, 'STATUS=', hex(status), 'ADC_GAS=', adc_gas, 'RANGE=', gas_range, '(Roh: 0x%02X 0x%02X)' % (msb, lsb))
    
    time.sleep(1)

print('=== ENDE ===')
