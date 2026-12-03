"""Calcul reproductible des indicateurs de valeur métier simulés."""

from __future__ import annotations

from dataclasses import dataclass
from math import inf
from typing import Any


@dataclass(frozen=True, slots=True)
class BusinessKPIs:
    """Résultats économiques calculés à partir d'une simulation."""

    peak_before_kw: float
    peak_after_kw: float
    peak_shaved_kw: float
    monthly_energy_savings_dt: float
    monthly_peak_savings_dt: float
    monthly_peak_plant_savings_dt: float
    monthly_savings_dt: float
    total_capex_dt: float
    annual_gains_dt: float
    roi_years: float
    avoided_grid_capex_dt: float
    avoided_grid_capex_percent: float
    avoided_co2_tonnes_per_year: float
    label: str = "DONNÉES SIMULÉES"


@dataclass(frozen=True, slots=True)
class BusinessModelRevenue:
    """Répartition mensuelle simulée des gains entre agrégateur et prosumer."""

    aggregator_monthly_revenue_dt: float
    prosumer_monthly_revenue_dt: float


def calculate_business_model_revenue(
    *,
    monthly_savings_dt: float,
    peak_shaved_kw: float,
    config: dict[str, Any],
) -> BusinessModelRevenue:
    """Calcule une répartition contractuelle à partir d'hypothèses YAML."""
    if monthly_savings_dt < 0 or peak_shaved_kw < 0:
        raise ValueError("Les économies et l'écrêtement doivent être positifs ou nuls")
    share = float(config["aggregator_savings_share"])
    fixed_monthly = float(config["fixed_monthly_dt"])
    peak_payment = float(config["peak_shaved_kw_payment_dt"])
    if not 0 <= share <= 1 or min(fixed_monthly, peak_payment) < 0:
        raise ValueError("Les paramètres du modèle économique sont invalides")
    aggregator_revenue = min(
        monthly_savings_dt,
        monthly_savings_dt * share
        + fixed_monthly
        + peak_shaved_kw * peak_payment,
    )
    return BusinessModelRevenue(
        aggregator_monthly_revenue_dt=aggregator_revenue,
        prosumer_monthly_revenue_dt=monthly_savings_dt - aggregator_revenue,
    )


def calculate_business_kpis(
    *,
    peak_before_kw: float,
    peak_after_kw: float,
    hvac_energy_saved_kwh_per_day: float,
    bess_capacity_kwh: float,
    config: dict[str, Any],
) -> BusinessKPIs:
    """Calcule les économies, le ROI, le report de CAPEX et le CO₂ évité."""
    if peak_before_kw < 0 or peak_after_kw < 0 or hvac_energy_saved_kwh_per_day < 0:
        raise ValueError("Les puissances et l'énergie économisée doivent être positives")
    if bess_capacity_kwh < 0:
        raise ValueError("La capacité BESS ne peut pas être négative")

    peak_shaved = max(0.0, peak_before_kw - peak_after_kw)
    days_per_month = float(config["days_per_month"])
    peak_duration = float(config["peak_event_hours_per_day"])
    energy_savings = (
        hvac_energy_saved_kwh_per_day
        * days_per_month
        * float(config["energy_tariff_dt_per_kwh"])
    )
    peak_savings = peak_shaved * float(config["monthly_peak_premium_dt_per_kw"])
    peak_plant_savings = (
        peak_shaved
        * peak_duration
        * days_per_month
        * float(config["peak_plant_avoided_dt_per_kwh"])
    )
    monthly_savings = energy_savings + peak_savings + peak_plant_savings
    bess_capex = bess_capacity_kwh * float(config["bess_capex_dt_per_kwh"])
    total_capex = (
        bess_capex
        + float(config["software_capex_dt"])
        + float(config["integration_capex_dt"])
    )
    annual_gains = monthly_savings * 12.0
    roi_years = total_capex / annual_gains if annual_gains > 0 else inf

    network_capex = float(config["avoided_grid_capex_dt"])
    avoided_grid = network_capex * float(config["avoided_grid_capex_fraction"])
    avoided_grid_percent = avoided_grid / network_capex * 100.0 if network_capex else 0.0
    monthly_peak_energy = peak_shaved * peak_duration * days_per_month
    co2_tonnes_year = (
        monthly_peak_energy
        * float(config["grid_emissions_kg_per_kwh"])
        * 12.0
        / 1000.0
    )
    return BusinessKPIs(
        peak_before_kw=peak_before_kw,
        peak_after_kw=peak_after_kw,
        peak_shaved_kw=peak_shaved,
        monthly_energy_savings_dt=energy_savings,
        monthly_peak_savings_dt=peak_savings,
        monthly_peak_plant_savings_dt=peak_plant_savings,
        monthly_savings_dt=monthly_savings,
        total_capex_dt=total_capex,
        annual_gains_dt=annual_gains,
        roi_years=roi_years,
        avoided_grid_capex_dt=avoided_grid,
        avoided_grid_capex_percent=avoided_grid_percent,
        avoided_co2_tonnes_per_year=co2_tonnes_year,
    )
