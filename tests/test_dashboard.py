"""Tests de génération des graphiques du tableau de bord."""

import json
import tomllib
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from dashboard.app import (
    CONFIG,
    UI_COLORS,
    apply_flexibility_controls,
    load_saved_scenarios,
    params_for_preset,
    run_sensitivity_sweep,
    save_named_scenario,
    timeseries_figure,
    timeseries_png,
)
from ider.business import calculate_business_model_revenue
from ider.db import create_database
from orchestrator import ScenarioParams


def _contrast_ratio(foreground: str, background: str) -> float:
    """Calcule le contraste WCAG entre deux couleurs hexadécimales sRGB."""
    def relative_luminance(color: str) -> float:
        channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [
            channel / 12.92
            if channel <= 0.04045
            else ((channel + 0.055) / 1.055) ** 2.4
            for channel in channels
        ]
        return sum(
            weight * channel
            for weight, channel in zip((0.2126, 0.7152, 0.0722), linear)
        )

    luminances = sorted(
        (relative_luminance(foreground), relative_luminance(background)),
        reverse=True,
    )
    return (luminances[0] + 0.05) / (luminances[1] + 0.05)


def test_dark_theme_and_all_button_states_meet_contrast_requirement() -> None:
    """Le thème et les couleurs réelles des états de boutons respectent WCAG AA."""
    config_path = Path(__file__).resolve().parents[1] / ".streamlit" / "config.toml"
    with config_path.open("rb") as config_file:
        theme = tomllib.load(config_file)["theme"]

    assert theme["base"] == "dark"
    assert theme["primaryColor"] == UI_COLORS["primary"]
    assert theme["backgroundColor"] == UI_COLORS["background"]
    assert theme["secondaryBackgroundColor"] == UI_COLORS["surface"]
    assert theme["textColor"] == UI_COLORS["text"]

    button_states = (
        ("#FFFFFF", UI_COLORS["primary"]),
        ("#FFFFFF", UI_COLORS["primary_hover"]),
        ("#FFFFFF", UI_COLORS["action"]),
        ("#FFFFFF", UI_COLORS["action_hover"]),
        (UI_COLORS["disabled_text"], UI_COLORS["disabled_background"]),
        (UI_COLORS["focus"], UI_COLORS["background"]),
        (UI_COLORS["focus"], UI_COLORS["surface"]),
        ("#FFFFFF", UI_COLORS["reset_hover"]),
    )
    for foreground, background in button_states:
        assert _contrast_ratio(foreground, background) >= 4.5


def test_yaml_presets_change_the_expected_scenario_parameters() -> None:
    """Les quatre presets sont construits depuis les hypothèses YAML."""
    residential = params_for_preset("Quartier résidentiel Tunis (200 foyers)")
    hot_summer = params_for_preset("Été chaud (forte clim)")
    ev_heavy = params_for_preset("Forte pénétration EV")
    no_battery = params_for_preset("Sans batterie")

    assert residential.households == CONFIG["scenario"]["households"]
    assert hot_summer.outdoor_temperature_c == 40
    assert hot_summer.hvac_controllable_share == 0.30
    assert ev_heavy.ev_count == 250
    assert no_battery.bess_capacity_kwh == 0
    assert no_battery.bess_power_kw == 0


def test_named_scenarios_round_trip_through_sqlite() -> None:
    """Les paramètres nommés sont persistés et relus sans perte."""
    factory = create_database("sqlite://")
    params = ScenarioParams.from_config(CONFIG)

    save_named_scenario(factory, "Cas de test", params)
    saved = load_saved_scenarios(factory)

    assert len(saved) == 1
    assert saved[0][0] == "Cas de test"
    assert ScenarioParams(**json.loads(saved[0][1])) == params
    with pytest.raises(ValueError, match="existe déjà"):
        save_named_scenario(factory, "Cas de test", params)
    with pytest.raises(ValueError, match="entre 1 et 100"):
        save_named_scenario(factory, "  ", params)


def test_business_model_selection_changes_simulated_revenue_split() -> None:
    """Les hypothèses YAML répartissent réellement les gains mensuels simulés."""
    models = CONFIG["business"]["business_models"]
    revenues = {
        name: calculate_business_model_revenue(
            monthly_savings_dt=1000.0,
            peak_shaved_kw=200.0,
            config=model,
        )
        for name, model in models.items()
    }

    assert len({value.aggregator_monthly_revenue_dt for value in revenues.values()}) > 1
    for revenue in revenues.values():
        assert (
            revenue.aggregator_monthly_revenue_dt
            + revenue.prosumer_monthly_revenue_dt
        ) == pytest.approx(1000.0)


def test_sensitivity_sweep_runs_the_scenario_for_each_point() -> None:
    """Les points de sensibilité retournent des KPI issus de runs distincts."""
    params = ScenarioParams.from_config(CONFIG)
    params = replace(
        params,
        forecast_train_days=2,
        forecast_test_days=1,
        forecast_estimators=3,
    )
    sensitivity = run_sensitivity_sweep(
        params,
        "bess_capacity_kwh",
        (0.0, 1000.0),
    )

    assert sensitivity["bess_capacity_kwh"].tolist() == [0.0, 1000.0]
    assert sensitivity["peak_shaved_kw"].iloc[1] > sensitivity["peak_shaved_kw"].iloc[0]
    assert (sensitivity["monthly_savings_dt"] >= 0).all()


def test_streamlit_apply_recalculates_displayed_business_kpi() -> None:
    """Modifier le tarif et appliquer change le KPI affiché sans changer l'UI source."""
    app_path = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=120).run()
    before_result = app.session_state["current_scenario_result"]
    before_display = next(
        metric.value for metric in app.metric if metric.label == "Économie mensuelle"
    )

    app.number_input(key="sidebar_energy_tariff_dt_per_kwh").set_value(0.64)
    app.button[0].click().run()
    after_result = app.session_state["current_scenario_result"]
    after_display = next(
        metric.value for metric in app.metric if metric.label == "Économie mensuelle"
    )

    assert not app.exception
    assert after_result.params.energy_tariff_dt_per_kwh == 0.64
    assert after_result.kpis.monthly_savings_dt > before_result.kpis.monthly_savings_dt
    assert after_display != before_display

    app.button[1].click().run()
    restored_result = app.session_state["current_scenario_result"]
    assert restored_result.params.energy_tariff_dt_per_kwh == float(
        CONFIG["business"]["energy_tariff_dt_per_kwh"]
    )
    assert restored_result.kpis.monthly_savings_dt == pytest.approx(
        before_result.kpis.monthly_savings_dt
    )


def test_scenario_figure_contains_all_five_series() -> None:
    """Le graphique expose charge, SOC, EV, HVAC et tension."""
    frame = pd.DataFrame(
        {
            "ts": [datetime(2026, 11, 18, 19, 0), datetime(2026, 11, 18, 19, 15)],
            "peak_before_kw": [1000.0, 980.0],
            "peak_after_kw": [770.0, 750.0],
            "bess_soc": [0.8, 0.75],
            "ev_kw": [20.0, 15.0],
            "hvac_kw": [30.0, 25.0],
            "voltage_pu": [0.99, 0.995],
        }
    )
    figure = timeseries_figure(frame, "Avec iDER")

    assert len(figure.data) == 5
    assert [trace.name for trace in figure.data] == [
        "Avec iDER",
        "SOC BESS",
        "Puissance EV (kW)",
        "Puissance HVAC (kW)",
        "Tension (pu)",
    ]


def test_scenario_selector_filters_real_load_curve() -> None:
    """Les modes comparaison, sans et avec iDER affichent des séries différentes."""
    frame = pd.DataFrame(
        {
            "ts": [datetime(2026, 11, 18, 19, 0)],
            "peak_before_kw": [1000.0],
            "peak_after_kw": [770.0],
            "bess_soc": [0.8],
            "ev_kw": [20.0],
            "hvac_kw": [30.0],
            "voltage_pu": [0.99],
        }
    )

    before = timeseries_figure(frame, "Sans iDER")
    after = timeseries_figure(frame, "Avec iDER")
    comparison = timeseries_figure(frame, "Comparer les deux")

    assert before.data[0].name == "Sans iDER"
    assert after.data[0].name == "Avec iDER"
    assert {trace.name for trace in comparison.data} >= {"Sans iDER", "Avec iDER"}


def test_business_controls_reoptimize_and_change_curves() -> None:
    """Les curseurs de batterie et d'EV recalculent réellement le dispatch et les courbes."""
    steps = 96
    timestamps = pd.date_range("2026-01-01", periods=steps, freq="15min")
    hour = timestamps.hour.to_numpy()
    frame = pd.DataFrame(
        {
            "ts": timestamps,
            "base_load_kw": 600.0 + 400.0 * np.exp(-0.5 * ((hour - 19.0) / 2.2) ** 2),
            "pv_kw": 0.0,
            "ev_baseline_kw": np.where((hour >= 17) & (hour <= 21), 80.0, 0.0),
            "hvac_baseline_kw": 120.0,
        }
    )

    small_bess = apply_flexibility_controls(
        frame,
        bess_capacity_kwh=100.0,
        ev_count=100,
    )
    large_bess = apply_flexibility_controls(
        frame,
        bess_capacity_kwh=1000.0,
        ev_count=100,
    )
    no_evs = apply_flexibility_controls(
        frame,
        bess_capacity_kwh=500.0,
        ev_count=0,
    )

    assert large_bess.attrs["optimization_success"]
    assert large_bess["peak_after_kw"].max() < small_bess["peak_after_kw"].max()
    assert not np.allclose(small_bess["bess_kw"], large_bess["bess_kw"])
    assert (no_evs["ev_kw"] == 0).all()


def test_scenario_figure_exports_to_png() -> None:
    """L'export PNG produit une image lisible par les navigateurs."""
    frame = pd.DataFrame(
        {
            "ts": [datetime(2026, 11, 18, 19, 0)],
            "peak_before_kw": [1000.0],
            "peak_after_kw": [770.0],
            "bess_soc": [0.8],
            "ev_kw": [20.0],
            "hvac_kw": [30.0],
            "voltage_pu": [0.99],
        }
    )
    image = timeseries_png(frame, width=700, height=900)

    assert image.startswith(b"\x89PNG\r\n\x1a\n")
