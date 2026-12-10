"""Estimate equilibration cutoffs for one independent ticket 09 pilot trajectory."""

import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "thermostats"))
from sample_statistics import _integrated_autocorrelation_time_python as integrated_time


def equilibration(samples):
    """Maximize retained ESS separately for T, P, V and squared volume deviations."""
    if len(samples) < 4:
        raise ValueError("at least four observations are needed to estimate serial correlation")
    series = {"temperature_K": [s.temperature_K for s in samples],
              "pressure_GPa": [s.pressure_GPa for s in samples],
              "volume_A3": [s.volume_A3 for s in samples]}
    results = {}
    for name in (*series, "squared_volume_deviation"):
        values = series.get(name, series["volume_A3"])
        best = None
        for start in range(len(values) - 3):
            retained = values[start:]
            if name == "squared_volume_deviation":
                mean = math.fsum(retained) / len(retained)
                retained = [(value - mean) ** 2 for value in retained]
            if min(retained) == max(retained):
                continue
            tau = integrated_time(retained, len(retained) - 1)
            ess = len(retained) / tau
            if best is None or ess > best["ess"]:
                best = dict(first_retained_step=samples[start].step, discarded_samples=start,
                            ess=ess, tau_samples=tau)
        if best is None:
            raise ValueError(f"pilot series has no measurable variation for {name}")
        results[name] = best
    return results
