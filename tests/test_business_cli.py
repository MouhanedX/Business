"""Tests de cohérence des calculs de valeur et du chargement CLI."""

from ider.business import calculate_business_kpis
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
