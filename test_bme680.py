import time
from machine import Pin, I2C
import bme680

# 1. I2C Initialisierung
i2c = I2C(0, sda=Pin(2), scl=Pin(1), freq=100000)

# 2. Sensor Initialisierung mit dem Treiber
# Der Treiber macht jetzt automatisch:
# - Soft Reset
# - Auslesen aller Kalibrierungsdaten
# - Konfiguration von Heater, Filter und Oversampling
sensor = bme680.BME680_I2C(i2c=i2c, address=0x77)

print("=== BME688 TEST MIT TREIBER ===")
for i in range(5):
    # Der Treiber triggert automatisch eine neue Messung (Forced Mode),
    # wartet auf die Fertigstellung und berechnet die Werte.
    temp = sensor.temperature
    hum = sensor.humidity
    press = sensor.pressure
    gas = sensor.gas  # Gas-Widerstand in Ohm
    
    print(f"Messung {i}:")
    print(f"  Temp:    {temp:.2f} C")
    print(f"  Hum:     {hum:.2f} %")
    print(f"  Press:   {press:.2f} hPa")
    print(f"  Gas:     {gas} Ohm")
    print("-" * 20)
    
    time.sleep(2) # Warten für die nächste Messung

print("=== ENDE ===")
