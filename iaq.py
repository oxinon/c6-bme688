"""
Community-style Indoor Air Quality (IAQ) approximation for the BME680/688.

Bosch does not publish the real BSEC algorithm used in their own IAQ
calculation. This is a well-known approximation instead:

  - The BME680/688 gas resistance rises with cleaner air (fewer VOCs). It
    is normalised against a self-learned baseline (the best air quality
    observed since boot / recalibration) - weighted `humidity_weight`
    fraction goes to the humidity comfort score, the rest to the gas score.
  - Relative humidity is compared against `humidity_target` (default 40%
    RH), since air that is too dry or too humid is also uncomfortable.
  - The result is a 0-100 score (higher = better air).

This is **not** Bosch's official IAQ and gives no absolute pollutant
concentration - only a relative "better/worse than what I've seen so far"
indication.

Two baseline modes (selectable in the web UI):
  "fixed"   - collect burn_in_readings gas readings once at boot/reset,
              average the best half, and use that forever as the "good
              air" reference. Simple, but an unlucky first few minutes
              skew the whole scale from then on.
  "rolling" - the baseline keeps adapting: it rises quickly when cleaner
              air is seen (tau_up_h) and slowly "forgets" old good air
              over time (tau_down_h), similar in spirit to how Bosch's own
              BSEC continuously re-learns its baseline. Recovers
              gracefully from an unlucky first calibration.

1:1 ported from the T-Display-S3 project (main.py's IAQTracker), just
pulled out into its own module and with the humidity target/weight made
configurable instead of hard-coded.
"""


class IAQTracker:
    # Sanity bounds for a freshly-computed gas baseline (ohms). A BME680/688
    # in clean air typically lands somewhere in the tens-of-kOhm to a few
    # MOhm range; a value outside this band almost always means a bad/noisy
    # sensor read got averaged in, not a real "good air" reading - accepting
    # it would otherwise poison the baseline for the rest of the session (or,
    # in rolling mode, for up to tau_down_h hours).
    BASELINE_MIN_OHM = 1000
    BASELINE_MAX_OHM = 50000000

    def __init__(self, mode="fixed", humidity_target=40.0, humidity_weight=0.25,
                 burn_in_readings=10, tau_up_h=1.0, tau_down_h=24.0,
                 sample_interval_s=30.0, burn_in_factor=2.0):
        self.mode = mode
        self.humidity_target = humidity_target
        self.humidity_weight = humidity_weight
        # Effective burn-in length: burn_in_readings * burn_in_factor.
        # Default factor 2.0 -> the baseline (and "100%" confidence in fixed
        # mode) is reached after twice as many gas readings as before, so a
        # still-warming-up heater plate doesn't get locked in as "good air".
        self.burn_in_readings = max(1, int(round(burn_in_readings * max(0.1, burn_in_factor))))
        self.sample_interval_s = sample_interval_s

        tau_up_s = tau_up_h * 3600.0
        tau_down_s = tau_down_h * 3600.0
        self.alpha_up = sample_interval_s / (tau_up_s + sample_interval_s)
        self.alpha_down = sample_interval_s / (tau_down_s + sample_interval_s)
        # Number of readings representing "one full memory window" - used
        # to express calibration confidence as a percentage.
        self.confidence_target = max(1, int(tau_down_s / sample_interval_s))

        self.gas_readings = []
        self.gas_baseline = None
        self.readings_count = 0

    def reset(self):
        """Manually restart calibration from scratch (e.g. after airing out the room)."""
        self.gas_readings = []
        self.gas_baseline = None
        self.readings_count = 0

    def _is_plausible_baseline(self, value):
        return self.BASELINE_MIN_OHM < value < self.BASELINE_MAX_OHM

    def update(self, gas_ohm, humidity):
        self.readings_count += 1

        if self.gas_baseline is None:
            # Unified burn-in phase for BOTH modes: collect burn_in_readings
            # samples and seed the baseline from the average of the best
            # (highest-resistance/cleanest-air) half, instead of "rolling"
            # mode locking onto whatever the very first raw sample happened
            # to be. A single noisy first reading used to be able to skew
            # the whole scale for up to tau_down_h hours before this fix.
            self.gas_readings.append(gas_ohm)
            if len(self.gas_readings) < self.burn_in_readings:
                return None  # short initial warm-up before showing a score
            sorted_vals = sorted(self.gas_readings)
            top_half = sorted_vals[len(sorted_vals) // 2:]
            candidate = sum(top_half) / len(top_half)
            self.gas_readings = []
            if self._is_plausible_baseline(candidate):
                self.gas_baseline = candidate
            # else: keep collecting - an implausible candidate (e.g. from a
            # glitchy read during warm-up) is discarded rather than locked
            # in, and burn-in simply restarts on the next reading.
            return None

        if self.mode == "rolling":
            if gas_ohm > self.gas_baseline:
                self.gas_baseline += self.alpha_up * (gas_ohm - self.gas_baseline)
            else:
                self.gas_baseline += self.alpha_down * (gas_ohm - self.gas_baseline)

        hum_offset = humidity - self.humidity_target
        hum_weight_pct = self.humidity_weight * 100
        if hum_offset > 0:
            hum_score = (100 - self.humidity_target - hum_offset) / (100 - self.humidity_target) * hum_weight_pct
        else:
            hum_score = (self.humidity_target + hum_offset) / self.humidity_target * hum_weight_pct
        hum_score = max(0.0, min(hum_score, hum_weight_pct))

        gas_weight_pct = 100 - hum_weight_pct
        if gas_ohm >= self.gas_baseline:
            gas_score = gas_weight_pct
        else:
            gas_score = (gas_ohm / self.gas_baseline) * gas_weight_pct
        gas_score = max(0.0, min(gas_score, gas_weight_pct))

        return round(hum_score + gas_score, 1)

    def confidence(self):
        """Rough 0-100% indicator of how trustworthy the current baseline is."""
        if self.mode == "fixed":
            if self.gas_baseline is not None:
                return 100.0
            return round(100.0 * len(self.gas_readings) / self.burn_in_readings, 1)
        else:
            return round(100.0 * min(self.readings_count, self.confidence_target) / self.confidence_target, 1)


def classify(score):
    """Returns (label, css/level-ish key) for a score - the on-screen
    widget maps the key to a display.py color, the web UI maps it to a
    CSS color, so this function stays presentation-agnostic."""
    if score is None:
        return "Calibrating...", "calibrating"
    if score >= 80:
        return "Excellent", "excellent"
    if score >= 60:
        return "Good", "good"
    if score >= 40:
        return "Moderate", "moderate"
    if score >= 20:
        return "Poor", "poor"
    return "Very poor", "very_poor"
