"""Tests de cohérence des calculs de valeur et du chargement CLI."""

from dataclasses import replace

import pytest

from ider.business import (
    battery_break_even_price,
    calculate_business_kpis,
    calculate_business_model_revenue,
)
from orchestrator import load_config


def test_business_roi_and_avoided_capex_are_calculated_from_inputs() -> None:
    """Le ROI découle du CAPEX et des gains calculés, sans sortie préremplie."""
    config = {
        "energy_tariff_dt_per_kwh": 0.32,
        "monthly_peak_premium_dt_per_kw": 2.5,
        "peak_plant_avoided_dt_per_kwh": 0.18,
        "peak_event_hours_per_day": 0.25,
        "bess_capex_dt_per_kwh": 45,
        "software_capex_dt": 8000,
        "integration_capex_dt": 7500,
        "avoided_grid_capex_dt": 450000,
        "avoided_grid_capex_fraction": 0.18,
        "grid_emissions_kg_per_kwh": 0.55,
        "days_per_month": 30,
    }
    kpis = calculate_business_kpis(
        peak_before_kw=1200,
        peak_after_kw=970,
        hvac_energy_saved_kwh_per_day=24,
        bess_capacity_kwh=500,
        config=config,
    )

    assert kpis.peak_shaved_kw == 230
    assert kpis.monthly_savings_dt > 0
    assert kpis.roi_years == kpis.total_capex_dt / kpis.annual_gains_dt
    assert kpis.avoided_grid_capex_dt == 81000
    assert kpis.avoided_grid_capex_percent == 18
    assert kpis.avoided_co2_tonnes_per_year > 0
    assert kpis.label == "DONNÉES SIMULÉES"


def test_cli_loads_peak_scenario() -> None:
    """La CLI résout le scénario de démonstration depuis le dépôt."""
    config = load_config("peak_19h")
    assert config["scenario"]["name"] == "peak_19h"


def test_battery_losses_reduce_savings_and_co2() -> None:
    """Les pertes sont déduites et une perte nette ne rémunère pas l'agrégateur."""
    config = load_config("peak_19h")["business"]
    inputs = {
        "peak_before_kw": 1200,
        "peak_after_kw": 970,
        "hvac_energy_saved_kwh_per_day": 20,
        "bess_capacity_kwh": 500,
        "config": config,
    }
    ideal = calculate_business_kpis(**inputs)
    real = calculate_business_kpis(**inputs, battery_loss_kwh_per_day=40)

    assert real.monthly_savings_dt == pytest.approx(ideal.monthly_savings_dt - 40 * 30 * 0.32)
    assert real.avoided_co2_tonnes_per_year == pytest.approx(-20 * 360 * 0.55 / 1000)
    revenue = calculate_business_model_revenue(
        monthly_savings_dt=-50,
        peak_shaved_kw=10,
        config=config["business_models"]["Abonnement SaaS"],
    )
    assert revenue.aggregator_monthly_revenue_dt == 0
    assert revenue.prosumer_monthly_revenue_dt == -50
    cheaper = replace(real, annual_gains_dt=real.annual_gains_dt - 1000)
    assert battery_break_even_price(
        with_battery=real, without_battery=cheaper, bess_capacity_kwh=500, lifetime_years=15
    ) == pytest.approx(30)
