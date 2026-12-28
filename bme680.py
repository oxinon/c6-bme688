# The MIT License (MIT)
# Copyright (c) 2017 ladyada for Adafruit Industries
# (License text omitted for brevity, remains unchanged)
#
# BME688-Korrekturen (Register geprüft gegen Bosch BME68x-Sensor-API):
#  - run_gas: BME688 = 0x20 (run_gas=0b10), BME680 = 0x10 (run_gas=0b01)
#  - Gas-Daten BME688: 0x2C/0x2D (BME680: 0x2A/0x2B) -> 17 Bytes ab 0x1D lesen
#  - Gas-Formel BME688 ("high"-Variante) ohne Lookup-Tabellen
#  - Heater-Kalibrierung: 0x00 (res_heat_val), 0x02 (res_heat_range), 0x04 (range_sw_err)
#    (0xE7/0xE8/0xE9 sind par_h6, par_h7, par_t1-LSB und gehören NICHT dazu)
#  - gas_valid / heat_stab werden ausgewertet; ungültige Gasmessung -> gas = None

import time
from micropython import const
try:
    import struct
except ImportError:
    import ustruct as struct

_BME680_CHIPID = const(0x61)
_BME680_REG_CHIPID = const(0xD0)
_BME680_REG_VARIANT_ID = const(0xF0)
_BME680_COEFF_ADDR1 = const(0x89)
_BME680_COEFF_ADDR2 = const(0xE1)
_BME680_RES_HEAT_0 = const(0x5A)
_BME680_GAS_WAIT_0 = const(0x64)
_BME680_REG_SOFTRESET = const(0xE0)
_BME680_REG_CTRL_GAS_1 = const(0x71)
_BME680_REG_CTRL_HUM = const(0x72)
_BME680_REG_CTRL_MEAS = const(0x74)
_BME680_REG_CONFIG = const(0x75)
_BME680_REG_MEAS_STATUS = const(0x1D)

# Heater-Kalibrierung (Bosch: coeff-Block 3 ab 0x00)
_BME680_REG_RES_HEAT_VAL = const(0x00)
_BME680_REG_RES_HEAT_RANGE = const(0x02)
_BME680_REG_RANGE_SW_ERR = const(0x04)

_BME680_RUNGAS_BME680 = const(0x10)
_BME680_RUNGAS_BME688 = const(0x20)
_VARIANT_BME688 = const(0x01)

_LOOKUP_TABLE_1 = (2147483647.0, 2147483647.0, 2147483647.0, 2147483647.0, 2147483647.0,
                   2126008810.0, 2147483647.0, 2130303777.0, 2147483647.0, 2147483647.0,
                   2143188679.0, 2136746228.0, 2147483647.0, 2126008810.0, 2147483647.0,
                   2147483647.0)

_LOOKUP_TABLE_2 = (4096000000.0, 2048000000.0, 1024000000.0, 512000000.0, 255744255.0, 127110228.0,
                   64000000.0, 32258064.0, 16016016.0, 8000000.0, 4000000.0, 2000000.0, 1000000.0,
                   500000.0, 250000.0, 125000.0)


def _read24(arr):
    ret = 0.0
    for b in arr:
        ret *= 256.0
        ret += float(b & 0xFF)
    return ret


def _signed8(v):
    return v - 256 if v > 127 else v


class Adafruit_BME680:
    def __init__(self, *, refresh_rate=10):
        self._write(_BME680_REG_SOFTRESET, [0xB6])
        time.sleep(0.005)

        chip_id = self._read_byte(_BME680_REG_CHIPID)
        if chip_id != _BME680_CHIPID:
            raise RuntimeError('Failed to find BME680/688! Chip ID 0x%x' % chip_id)

        self._variant_id = self._read_byte(_BME680_REG_VARIANT_ID)
        self._is_bme688 = (self._variant_id == _VARIANT_BME688)
        self._run_gas_bit = _BME680_RUNGAS_BME688 if self._is_bme688 else _BME680_RUNGAS_BME680

        self._read_calibration()

        self._gas_heater_temp_c = 300
        self._write(_BME680_RES_HEAT_0, [self._calc_heater_resistance(self._gas_heater_temp_c)])
        self._write(_BME680_GAS_WAIT_0, [0x65])  # 37 * 4 = 148 ms

        self.sea_level_pressure = 1013.25
        self._pressure_oversample = 0b011
        self._temp_oversample = 0b100
        self._humidity_oversample = 0b010
        self._filter = 0b010

        self._adc_pres = None
        self._adc_temp = None
        self._adc_hum = None
        self._adc_gas = None
        self._gas_range = None
        self._gas_valid = False
        self._heat_stab = False
        self._t_fine = None
        self._last_reading = time.ticks_ms()
        self._min_refresh_time = 1000 // refresh_rate
        self._read_timeout_ms = 1000

    # ------------------------------------------------------------------
    # measure(): EINE Messung, alle Werte daraus berechnet.
    # gas=False -> Heizer bleibt aus (schnelle T/H/P-Messung, keine
    # Eigenerwärmung, kein Einfluss auf den Gas-Sensor-Rhythmus).
    # Die Properties unten (temperature/humidity/...) lösen weiterhin je
    # eine eigene Messung aus - nur für Kompatibilität/Diagnose.
    # ------------------------------------------------------------------
    def measure(self, gas=True):
        self._perform_reading(with_gas=gas)
        return {
            "temperature": self._calc_temperature(),
            "humidity": self._calc_humidity(),
            "pressure": self._calc_pressure(),
            "gas": self._calc_gas() if gas else None,
        }

    @property
    def temperature(self):
        self._perform_reading()
        return self._calc_temperature()

    @property
    def pressure(self):
        self._perform_reading()
        return self._calc_pressure()

    @property
    def humidity(self):
        self._perform_reading()
        return self._calc_humidity()

    @property
    def gas(self):
        """Gaswiderstand in Ohm, oder None wenn gas_valid/heat_stab nicht gesetzt sind."""
        self._perform_reading()
        return self._calc_gas()

    def _calc_temperature(self):
        calc_temp = (((self._t_fine * 5) + 128) / 256)
        return calc_temp / 100

    def _calc_pressure(self):
        var1 = (self._t_fine / 2) - 64000
        var2 = ((var1 / 4) * (var1 / 4)) / 2048
        var2 = (var2 * self._pressure_calibration[5]) / 4
        var2 = var2 + (var1 * self._pressure_calibration[4] * 2)
        var2 = (var2 / 4) + (self._pressure_calibration[3] * 65536)
        var1 = (((((var1 / 4) * (var1 / 4)) / 8192) * (self._pressure_calibration[2] * 32) / 8) + ((self._pressure_calibration[1] * var1) / 2))
        var1 = var1 / 262144
        var1 = ((32768 + var1) * self._pressure_calibration[0]) / 32768
        calc_pres = 1048576 - self._adc_pres
        calc_pres = (calc_pres - (var2 / 4096)) * 3125
        calc_pres = (calc_pres / var1) * 2
        var1 = (self._pressure_calibration[8] * (((calc_pres / 8) * (calc_pres / 8)) / 8192)) / 4096
        var2 = ((calc_pres / 4) * self._pressure_calibration[7]) / 8192
        var3 = (((calc_pres / 256) ** 3) * self._pressure_calibration[9]) / 131072
        calc_pres += ((var1 + var2 + var3 + (self._pressure_calibration[6] * 128)) / 16)
        return calc_pres / 100

    def _calc_humidity(self):
        temp_scaled = ((self._t_fine * 5) + 128) / 256
        var1 = ((self._adc_hum - (self._humidity_calibration[0] * 16)) - ((temp_scaled * self._humidity_calibration[2]) / 200))
        var2 = (self._humidity_calibration[1] * (((temp_scaled * self._humidity_calibration[3]) / 100) + (((temp_scaled * ((temp_scaled * self._humidity_calibration[4]) / 100)) / 64) / 100) + 16384)) / 1024
        var3 = var1 * var2
        var4 = self._humidity_calibration[5] * 128
        var4 = (var4 + ((temp_scaled * self._humidity_calibration[6]) / 100)) / 16
        var5 = ((var3 / 16384) * (var3 / 16384)) / 1024
        var6 = (var4 * var5) / 2
        calc_hum = (((var3 + var6) / 1024) * 1000) / 4096
        calc_hum /= 1000
        if calc_hum > 100: calc_hum = 100
        if calc_hum < 0: calc_hum = 0
        return calc_hum

    @property
    def gas_valid(self):
        """Status der letzten Messung: (gas_valid, heat_stab)."""
        return self._gas_valid, self._heat_stab

    def _calc_gas(self):
        if not (self._gas_valid and self._heat_stab):
            return None
        if self._is_bme688:
            # Bosch calc_gas_resistance_high (float)
            var1 = 262144 >> self._gas_range
            var2 = (self._adc_gas - 512) * 3 + 4096
            return int(1000000.0 * var1 / var2)
        # BME680: calc_gas_resistance_low
        var1 = ((1340 + (5 * self._sw_err)) * (_LOOKUP_TABLE_1[self._gas_range])) / 65536
        var2 = ((self._adc_gas * 32768) - 16777216) + var1
        var3 = (_LOOKUP_TABLE_2[self._gas_range] * var1) / 512
        return int((var3 + (var2 / 2)) / var2)

    def _perform_reading(self, with_gas=True):
        expired = time.ticks_diff(time.ticks_ms(), self._last_reading)
        if 0 <= expired < self._min_refresh_time:
            time.sleep_ms(self._min_refresh_time - expired)

        self._write(_BME680_REG_CONFIG, [self._filter << 2])
        self._write(_BME680_REG_CTRL_HUM, [self._humidity_oversample])          # zuerst CTRL_HUM
        self._write(_BME680_REG_CTRL_MEAS, [(self._temp_oversample << 5) | (self._pressure_oversample << 2)])
        # nb_conv = 0 -> Profil 0; run_gas = 0 -> reine T/H/P-Messung ohne Heizer
        self._write(_BME680_REG_CTRL_GAS_1, [self._run_gas_bit if with_gas else 0x00])

        ctrl = self._read_byte(_BME680_REG_CTRL_MEAS)
        self._write(_BME680_REG_CTRL_MEAS, [(ctrl & 0xFC) | 0x01])              # Forced Mode

        start = time.ticks_ms()
        while True:
            data = self._read(_BME680_REG_MEAS_STATUS, 17)                      # 0x1D .. 0x2D
            if data[0] & 0x80:
                break
            if time.ticks_diff(time.ticks_ms(), start) > self._read_timeout_ms:
                raise RuntimeError('BME68x: Timeout, kein new_data')
            time.sleep_ms(5)

        self._last_reading = time.ticks_ms()
        self._adc_pres = _read24(data[2:5]) / 16
        self._adc_temp = _read24(data[5:8]) / 16
        self._adc_hum = struct.unpack('>H', bytes(data[8:10]))[0]

        if self._is_bme688:
            msb, lsb = data[15], data[16]    # 0x2C, 0x2D
        else:
            msb, lsb = data[13], data[14]    # 0x2A, 0x2B
        self._adc_gas = (msb << 2) | (lsb >> 6)
        self._gas_range = lsb & 0x0F
        self._gas_valid = bool(lsb & 0x20) and with_gas
        self._heat_stab = bool(lsb & 0x10) and with_gas

        var1 = (self._adc_temp / 8) - (self._temp_calibration[0] * 2)
        var2 = (var1 * self._temp_calibration[1]) / 2048
        var3 = ((var1 / 2) * (var1 / 2)) / 4096
        var3 = (var3 * self._temp_calibration[2] * 16) / 16384
        self._t_fine = int(var2 + var3)

    def _read_calibration(self):
        coeff = self._read(_BME680_COEFF_ADDR1, 25)
        coeff += self._read(_BME680_COEFF_ADDR2, 16)
        coeff = list(struct.unpack('<hbBHhbBhhbbHhhBBBHbbbBbHhbb', bytes(coeff[1:39])))
        coeff = [float(i) for i in coeff]

        self._temp_calibration = [coeff[x] for x in [23, 0, 1]]
        self._pressure_calibration = [coeff[x] for x in [3, 4, 5, 7, 8, 10, 9, 12, 13, 14]]
        self._humidity_calibration = [coeff[x] for x in [17, 16, 18, 19, 20, 21, 22]]
        self._gas_calibration = [coeff[x] for x in [25, 24, 26]]

        self._humidity_calibration[1] *= 16
        self._humidity_calibration[1] += self._humidity_calibration[0] % 16
        self._humidity_calibration[0] /= 16

        # Heater-Kalibrierung laut Bosch-API (0x00 / 0x02 / 0x04)
        self._heat_range = (self._read_byte(_BME680_REG_RES_HEAT_RANGE) & 0x30) >> 4
        self._heat_val = _signed8(self._read_byte(_BME680_REG_RES_HEAT_VAL))
        sw = (self._read_byte(_BME680_REG_RANGE_SW_ERR) & 0xF0) >> 4
        self._sw_err = sw - 16 if sw > 7 else sw   # signed 4 bit (nur BME680-Formel)

    def _calc_heater_resistance(self, target_temp_c, amb_temp_c=25):
        target_temp_c = min(max(target_temp_c, 200), 400)
        par_g1, par_g2, par_g3 = self._gas_calibration

        var1 = (par_g1 / 16.0) + 49.0
        var2 = ((par_g2 / 32768.0) * 0.0005) + 0.00235
        var3 = par_g3 / 1024.0
        var4 = var1 * (1.0 + (var2 * target_temp_c))
        var5 = var4 + (var3 * amb_temp_c)
        res_heat = 3.4 * ((var5 * (4.0 / (4.0 + self._heat_range)) * (1.0 / (1.0 + (self._heat_val * 0.002)))) - 25)
        return int(min(max(res_heat, 0), 255))

    def _read_byte(self, register):
        return self._read(register, 1)[0]

    def _read(self, register, length):
        raise NotImplementedError()

    def _write(self, register, values):
        raise NotImplementedError()


class BME680_I2C(Adafruit_BME680):
    def __init__(self, i2c, address=0x77, debug=False, *, refresh_rate=10):
        self._i2c = i2c
        self._address = address
        self._debug = debug
        super().__init__(refresh_rate=refresh_rate)

    def _read(self, register, length):
        result = bytearray(length)
        self._i2c.readfrom_mem_into(self._address, register & 0xff, result)
        return result

    def _write(self, register, values):
        for value in values:
            self._i2c.writeto_mem(self._address, register, bytearray([value & 0xFF]))
            register += 1
