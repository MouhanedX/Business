"""Optimisation linéaire de l'écrêtement de pointe."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import linprog


@dataclass(frozen=True, slots=True)
class OptimizationResult:
    """Consignes optimales et résultat de l'écrêtement."""

    net_load_before_kw: np.ndarray
    net_load_after_kw: np.ndarray
    bess_discharge_kw: np.ndarray
    ev_shift_down_kw: np.ndarray
    ev_shift_up_kw: np.ndarray
    hvac_reduction_kw: np.ndarray
    peak_before_kw: float
    peak_after_kw: float
    bess_energy_used_kwh: float
    ev_energy_shifted_kwh: float
    success: bool


def optimize_peak_shaving(
    load_forecast_kw: list[float] | np.ndarray,
    pv_forecast_kw: list[float] | np.ndarray,
    *,
    bess_capacity_kwh: float,
    bess_soc: float,
    bess_p_max_kw: float,
    bess_soc_min: float = 0.10,
    bess_round_trip_efficiency: float = 0.90,
    ev_load_kw: list[float] | np.ndarray | None = None,
    ev_flex_kw: list[float] | np.ndarray | None = None,
    hvac_load_kw: list[float] | np.ndarray | None = None,
    hvac_reduction_fraction: float = 0.18,
    hvac_max_duration_minutes: float = 45.0,
    step_hours: float = 0.25,
    bess_cost_weight: float = 0.001,
    ev_shift_cost_weight: float = 0.01,
    hvac_reduction_cost_weight: float = 0.02,
    max_peak_shaving_kw: float | None = None,
) -> OptimizationResult:
    """Minimise le pic prévu avec des variables de flexibilité bornées."""
    load = np.asarray(load_forecast_kw, dtype=float)
    pv = np.asarray(pv_forecast_kw, dtype=float)
    if load.ndim != 1 or pv.shape != load.shape or load.size == 0:
        raise ValueError("Les prévisions charge/PV doivent être des vecteurs non vides de même taille")
    if not np.isfinite(load).all() or not np.isfinite(pv).all():
        raise ValueError("Les prévisions contiennent une valeur non finie")
    if bess_capacity_kwh < 0 or bess_p_max_kw < 0 or step_hours <= 0:
        raise ValueError("Les paramètres BESS et le pas doivent être non négatifs")
    if not 0 <= bess_soc_min <= bess_soc <= 1:
        raise ValueError("Le SOC doit être compris entre son minimum et 1")
    if not 0 < bess_round_trip_efficiency <= 1:
        raise ValueError("Le rendement BESS doit être dans ]0, 1]")
    if not 0 <= hvac_reduction_fraction <= 1 or hvac_max_duration_minutes < 0:
        raise ValueError("Les contraintes HVAC sont invalides")
    if max_peak_shaving_kw is not None and max_peak_shaving_kw <= 0:
        raise ValueError("max_peak_shaving_kw doit être positif")

    count = load.size

    def _profile(values: list[float] | np.ndarray | None, name: str) -> np.ndarray:
        if values is None:
            return np.zeros(count, dtype=float)
        profile = np.asarray(values, dtype=float)
        if profile.shape != load.shape or not np.isfinite(profile).all() or np.any(profile < 0):
            raise ValueError(f"{name} doit être un vecteur non négatif de même taille que la charge")
        return profile

    ev_load = _profile(ev_load_kw, "ev_load_kw")
    ev_flex = _profile(ev_flex_kw, "ev_flex_kw")
    hvac_load = _profile(hvac_load_kw, "hvac_load_kw")

    # Variables continues : décharge BESS, report EV (baisse/hausse), réduction HVAC, pic.
    sections = (count, count, count, count, 1)
    offsets = np.cumsum((0, *sections))
    bess_slice = slice(offsets[0], offsets[1])
    ev_down_slice = slice(offsets[1], offsets[2])
    ev_up_slice = slice(offsets[2], offsets[3])
    hvac_slice = slice(offsets[3], offsets[4])
    peak_index = offsets[4]
    variable_count = offsets[5]

    objective = np.zeros(variable_count)
    objective[bess_slice] = bess_cost_weight * step_hours
    objective[ev_down_slice] = ev_shift_cost_weight * step_hours
    objective[ev_up_slice] = ev_shift_cost_weight * step_hours
    objective[hvac_slice] = hvac_reduction_cost_weight * step_hours
    objective[peak_index] = 1.0

    net_load = load - pv + ev_load + hvac_load
    inequality_rows: list[np.ndarray] = []
    inequality_rhs: list[float] = []
    for index in range(count):
        row = np.zeros(variable_count)
        row[bess_slice.start + index] = -1.0
        row[ev_down_slice.start + index] = -1.0
        row[ev_up_slice.start + index] = 1.0
        row[hvac_slice.start + index] = -1.0
        row[peak_index] = -1.0
        inequality_rows.append(row)
        inequality_rhs.append(-float(net_load[index]))
        if max_peak_shaving_kw is not None:
            reduction_row = np.zeros(variable_count)
            reduction_row[bess_slice.start + index] = 1.0
            reduction_row[ev_down_slice.start + index] = 1.0
            reduction_row[ev_up_slice.start + index] = -1.0
            reduction_row[hvac_slice.start + index] = 1.0
            inequality_rows.append(reduction_row)
            inequality_rhs.append(max_peak_shaving_kw)

    available_bess_kwh = max(0.0, (bess_soc - bess_soc_min) * bess_capacity_kwh)
    energy_row = np.zeros(variable_count)
    energy_row[bess_slice] = step_hours / np.sqrt(bess_round_trip_efficiency)
    inequality_rows.append(energy_row)
    inequality_rhs.append(available_bess_kwh)

    horizon_minutes = count * step_hours * 60.0
    max_hvac_energy_kwh = (
        float(np.sum(hvac_load))
        * step_hours
        * hvac_reduction_fraction
        * min(hvac_max_duration_minutes, horizon_minutes)
        / horizon_minutes
    )
    hvac_energy_row = np.zeros(variable_count)
    hvac_energy_row[hvac_slice] = step_hours
    inequality_rows.append(hvac_energy_row)
    inequality_rhs.append(max_hvac_energy_kwh)

    equality = np.zeros((1, variable_count))
    equality[0, ev_down_slice] = step_hours
    equality[0, ev_up_slice] = -step_hours
    bounds = (
        [(0.0, bess_p_max_kw)] * count
        + [(0.0, float(ev_load[index])) for index in range(count)]
        + [(0.0, float(ev_flex[index])) for index in range(count)]
        + [
            (0.0, float(hvac_load[index] * hvac_reduction_fraction))
            for index in range(count)
        ]
        + [(0.0, None)]
    )
    result = linprog(
        objective,
        A_ub=np.asarray(inequality_rows),
        b_ub=np.asarray(inequality_rhs),
        A_eq=equality,
        b_eq=np.zeros(1),
        bounds=bounds,
        method="highs",
    )
    if not result.success:
        raise RuntimeError(f"L'optimisation du peak shaving a échoué: {result.message}")

    bess_discharge = result.x[bess_slice]
    ev_down = result.x[ev_down_slice]
    ev_up = result.x[ev_up_slice]
    hvac_reduction = result.x[hvac_slice]
    net_after = net_load - bess_discharge - ev_down + ev_up - hvac_reduction
    return OptimizationResult(
        net_load_before_kw=net_load,
        net_load_after_kw=net_after,
        bess_discharge_kw=bess_discharge,
        ev_shift_down_kw=ev_down,
        ev_shift_up_kw=ev_up,
        hvac_reduction_kw=hvac_reduction,
        peak_before_kw=float(np.max(net_load)),
        peak_after_kw=float(np.max(net_after)),
        bess_energy_used_kwh=float(np.sum(bess_discharge) * step_hours),
        ev_energy_shifted_kwh=float(np.sum(ev_down) * step_hours),
        success=bool(result.success),
    )
