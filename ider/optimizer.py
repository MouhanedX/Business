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
    bess_charge_pv_kw: np.ndarray
    bess_charge_grid_kw: np.ndarray
    bess_soc: np.ndarray
    ev_shift_down_kw: np.ndarray
    ev_shift_up_kw: np.ndarray
    hvac_reduction_kw: np.ndarray
    peak_before_kw: float
    peak_after_kw: float
    bess_energy_used_kwh: float
    ev_energy_shifted_kwh: float
    success: bool

    @property
    def bess_charge_kw(self) -> np.ndarray:
        """Puissance totale de recharge de la batterie."""
        return self.bess_charge_pv_kw + self.bess_charge_grid_kw


def optimize_peak_shaving(
    load_forecast_kw: list[float] | np.ndarray,
    pv_forecast_kw: list[float] | np.ndarray,
    *,
    bess_capacity_kwh: float,
    bess_soc: float,
    bess_p_max_kw: float,
    bess_soc_min: float = 0.10,
    bess_soc_max: float = 0.90,
    bess_soc_final: float | None = None,
    bess_round_trip_efficiency: float = 0.90,
    ev_load_kw: list[float] | np.ndarray | None = None,
    ev_flex_kw: list[float] | np.ndarray | None = None,
    hvac_load_kw: list[float] | np.ndarray | None = None,
    hvac_reduction_fraction: float = 0.18,
    hvac_max_duration_minutes: float = 45.0,
    step_hours: float = 0.25,
    bess_cost_weight: float = 0.001,
    bess_pv_charge_cost_weight: float = 0.001,
    bess_grid_charge_cost_weight: float = 0.01,
    rebound_cost_weight: float = 0.05,
    ev_shift_cost_weight: float = 0.01,
    hvac_reduction_cost_weight: float = 0.02,
    max_peak_shaving_kw: float | None = None,
) -> OptimizationResult:
    """Minimise le pic prévu avec des variables de flexibilité bornées.

    La batterie peut se charger et se décharger : son SOC reste dans ses bornes à
    chaque pas et termine au moins à ``bess_soc_final`` (SOC initial par défaut),
    pour que le cycle soit répétable chaque jour. La recharge « PV » est plafonnée
    par la production prévue et préférée à la recharge réseau. La recharge EV ne
    peut être rattrapée qu'après avoir été reportée.
    """
    load = np.asarray(load_forecast_kw, dtype=float)
    pv = np.asarray(pv_forecast_kw, dtype=float)
    if load.ndim != 1 or pv.shape != load.shape or load.size == 0:
        raise ValueError("Les prévisions charge/PV doivent être des vecteurs non vides de même taille")
    if not np.isfinite(load).all() or not np.isfinite(pv).all():
        raise ValueError("Les prévisions contiennent une valeur non finie")
    if bess_capacity_kwh < 0 or bess_p_max_kw < 0 or step_hours <= 0:
        raise ValueError("Les paramètres BESS et le pas doivent être non négatifs")
    if not 0 <= bess_soc_min <= bess_soc <= bess_soc_max <= 1:
        raise ValueError("Le SOC doit être compris entre son minimum et son maximum")
    soc_final = bess_soc if bess_soc_final is None else bess_soc_final
    if not bess_soc_min <= soc_final <= bess_soc_max:
        raise ValueError("Le SOC final doit être compris entre son minimum et son maximum")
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

    # Variables : décharge, recharge PV, recharge réseau, EV baisse/hausse, HVAC,
    # puis deux scalaires : pic net et plus forte puissance de recharge ajoutée.
    names = ("discharge", "charge_pv", "charge_grid", "ev_down", "ev_up", "hvac")
    slices = {
        name: slice(position * count, (position + 1) * count)
        for position, name in enumerate(names)
    }
    peak_index = len(names) * count
    rebound_index = peak_index + 1
    variable_count = rebound_index + 1

    objective = np.zeros(variable_count)
    for name, weight in (
        ("discharge", bess_cost_weight),
        ("charge_pv", bess_pv_charge_cost_weight),
        ("charge_grid", bess_grid_charge_cost_weight),
        ("ev_down", ev_shift_cost_weight),
        ("ev_up", ev_shift_cost_weight),
        ("hvac", hvac_reduction_cost_weight),
    ):
        objective[slices[name]] = weight * step_hours
    objective[peak_index] = 1.0
    objective[rebound_index] = rebound_cost_weight

    net_load = load - pv + ev_load + hvac_load
    identity = np.eye(count)
    cumulative = np.tril(np.ones((count, count))) * step_hours
    efficiency = float(np.sqrt(bess_round_trip_efficiency))

    def _block(**terms: np.ndarray) -> np.ndarray:
        rows = next(iter(terms.values())).shape[0]
        block = np.zeros((rows, variable_count))
        for name, matrix in terms.items():
            block[:, slices[name]] = matrix
        return block

    # Réduction nette de puissance à chaque pas.
    reduction = _block(
        discharge=identity,
        charge_pv=-identity,
        charge_grid=-identity,
        ev_down=identity,
        ev_up=-identity,
        hvac=identity,
    )
    peak_rows = -reduction
    peak_rows[:, peak_index] = -1.0
    inequality_rows: list[np.ndarray] = [peak_rows]
    inequality_rhs: list[np.ndarray] = [-net_load]
    if max_peak_shaving_kw is not None:
        inequality_rows.append(reduction)
        inequality_rhs.append(np.full(count, max_peak_shaving_kw))

    # Lisse la recharge batterie et le rattrapage EV au lieu de créer un nouveau pic.
    rebound_rows = _block(charge_pv=identity, charge_grid=identity, ev_up=identity)
    rebound_rows[:, rebound_index] = -1.0
    inequality_rows.append(rebound_rows)
    inequality_rhs.append(np.zeros(count))

    # Énergie stockée à chaque pas, relative à l'état initial.
    stored = _block(
        discharge=-cumulative / efficiency,
        charge_pv=cumulative * efficiency,
        charge_grid=cumulative * efficiency,
    )
    inequality_rows.extend((stored, -stored, -stored[-1:]))
    inequality_rhs.extend(
        (
            np.full(count, (bess_soc_max - bess_soc) * bess_capacity_kwh),
            np.full(count, (bess_soc - bess_soc_min) * bess_capacity_kwh),
            np.array([(bess_soc - soc_final) * bess_capacity_kwh]),
        )
    )
    # Convertisseur partagé entre recharge PV et recharge réseau.
    inequality_rows.append(_block(charge_pv=identity, charge_grid=identity))
    inequality_rhs.append(np.full(count, bess_p_max_kw))
    # Causalité EV : l'énergie rattrapée ne dépasse jamais l'énergie déjà reportée.
    inequality_rows.append(_block(ev_up=cumulative, ev_down=-cumulative))
    inequality_rhs.append(np.zeros(count))

    horizon_minutes = count * step_hours * 60.0
    max_hvac_energy_kwh = (
        float(np.sum(hvac_load))
        * step_hours
        * hvac_reduction_fraction
        * min(hvac_max_duration_minutes, horizon_minutes)
        / horizon_minutes
    )
    inequality_rows.append(_block(hvac=np.full((1, count), step_hours)))
    inequality_rhs.append(np.array([max_hvac_energy_kwh]))

    equality = _block(
        ev_down=np.full((1, count), step_hours),
        ev_up=np.full((1, count), -step_hours),
    )
    bounds = (
        [(0.0, bess_p_max_kw)] * count
        + [(0.0, min(bess_p_max_kw, max(0.0, float(value)))) for value in pv]
        + [(0.0, bess_p_max_kw)] * count
        + [(0.0, float(value)) for value in ev_load]
        + [(0.0, float(value)) for value in ev_flex]
        + [(0.0, float(value * hvac_reduction_fraction)) for value in hvac_load]
        + [(0.0, None), (0.0, None)]
    )
    result = linprog(
        objective,
        A_ub=np.vstack(inequality_rows),
        b_ub=np.concatenate(inequality_rhs),
        A_eq=equality,
        b_eq=np.zeros(1),
        bounds=bounds,
        method="highs",
    )
    if not result.success:
        raise RuntimeError(f"L'optimisation du peak shaving a échoué: {result.message}")

    # Le solveur peut dépasser une borne de son epsilon numérique.
    values = np.maximum(0.0, result.x)
    bess_discharge = values[slices["discharge"]]
    charge_pv = values[slices["charge_pv"]]
    charge_grid = values[slices["charge_grid"]]
    ev_down = values[slices["ev_down"]]
    ev_up = values[slices["ev_up"]]
    hvac_reduction = values[slices["hvac"]]
    net_after = net_load - reduction @ values
    soc = np.full(count, bess_soc)
    if bess_capacity_kwh > 0:
        soc = np.clip(
            bess_soc + stored @ values / bess_capacity_kwh,
            bess_soc_min,
            bess_soc_max,
        )
    return OptimizationResult(
        net_load_before_kw=net_load,
        net_load_after_kw=net_after,
        bess_discharge_kw=bess_discharge,
        bess_charge_pv_kw=charge_pv,
        bess_charge_grid_kw=charge_grid,
        bess_soc=soc,
        ev_shift_down_kw=ev_down,
        ev_shift_up_kw=ev_up,
        hvac_reduction_kw=hvac_reduction,
        peak_before_kw=float(np.max(net_load)),
        peak_after_kw=float(np.max(net_after)),
        bess_energy_used_kwh=float(np.sum(bess_discharge) * step_hours),
        ev_energy_shifted_kwh=float(np.sum(ev_down) * step_hours),
        success=bool(result.success),
    )
