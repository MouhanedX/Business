"""Profils synthétiques reproductibles pour une journée de démonstration."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd


def generate_daily_profiles(
    seed: int = 2026,
    step_minutes: int = 15,
    base_load_kw: float = 600.0,
    evening_peak_kw: float = 400.0,
    pv_capacity_kw: float = 400.0,
    peak_hour: float = 19.0,
) -> pd.DataFrame:
    """Génère 24 h de charge, d'irradiance, de PV et d'arrivées EV simulées."""
    if step_minutes <= 0 or 1440 % step_minutes != 0:
        raise ValueError("step_minutes doit être un diviseur positif de 1440")
    if not 0 <= peak_hour < 24:
        raise ValueError("peak_hour doit être compris entre 0 et 24")

    rng = np.random.default_rng(seed)
    periods = 1440 // step_minutes
    minutes = np.arange(periods) * step_minutes
    hours = minutes / 60.0
    evening_peak = np.exp(-0.5 * ((hours - peak_hour) / 2.2) ** 2)
    morning_peak = np.exp(-0.5 * ((hours - 8.0) / 1.5) ** 2)
    load = (
        base_load_kw
        + evening_peak_kw * evening_peak
        + evening_peak_kw * 0.28 * morning_peak
        + rng.normal(0.0, base_load_kw * 0.015, periods)
    )

    daylight = np.clip(np.sin(np.pi * (hours - 6.0) / 12.0), 0.0, None)
    clouds = rng.uniform(0.78, 1.0, periods)
    irradiance = daylight * clouds
    pv_power = pv_capacity_kw * irradiance

    arrival_shape = np.exp(-0.5 * ((hours - (peak_hour - 1.0)) / 2.0) ** 2)
    ev_arrivals = rng.poisson(3.0 * arrival_shape)
    start = datetime(2026, 1, 1)

    return pd.DataFrame(
        {
            "ts": [start + timedelta(minutes=int(value)) for value in minutes],
            "hour": hours,
            "base_load_kw": np.maximum(load, 0.0),
            "irradiance_pu": irradiance,
            "pv_available_kw": pv_power,
            "ev_arrivals": ev_arrivals,
        }
    )
