"""Tests de génération des graphiques du tableau de bord."""

import json
import tomllib
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from dashboard.app import PAGES
from dashboard.figures import timeseries_figure, timeseries_png
from dashboard.state import (
    CONFIG,
    load_saved_scenarios,
    params_for_preset,
    run_sensitivity_sweep,
    save_named_scenario,
)
from dashboard.theme import UI_COLORS, fr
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


def test_light_theme_and_all_button_states_meet_contrast_requirement() -> None:
    """Le thème et les couleurs réelles des états de boutons respectent WCAG AA."""
    config_path = Path(__file__).resolve().parents[1] / ".streamlit" / "config.toml"
    with config_path.open("rb") as config_file:
        theme = tomllib.load(config_file)["theme"]

    assert theme["base"] == "light"
    assert theme["primaryColor"] == UI_COLORS["primary"]
    assert theme["backgroundColor"] == UI_COLORS["background"]
    assert theme["secondaryBackgroundColor"] == UI_COLORS["surface"]
    assert theme["textColor"] == UI_COLORS["text"]

    button_states = (
        ("#FFFFFF", UI_COLORS["primary"]),
        ("#FFFFFF", UI_COLORS["primary_hover"]),
        (UI_COLORS["disabled_text"], UI_COLORS["disabled_background"]),
        (UI_COLORS["text"], UI_COLORS["background"]),
        (UI_COLORS["muted"], UI_COLORS["background"]),
        (UI_COLORS["muted"], UI_COLORS["surface"]),
        (UI_COLORS["primary"], UI_COLORS["surface"]),
        (UI_COLORS["sidebar_text"], UI_COLORS["sidebar"]),
        ("#FFFFFF", UI_COLORS["sidebar_active"]),
        (UI_COLORS["warning"], UI_COLORS["warning_background"]),
        (UI_COLORS["good"], UI_COLORS["good_background"]),
    )
    for foreground, background in button_states:
        assert _contrast_ratio(foreground, background) >= 4.5


def test_yaml_presets_change_the_expected_scenario_parameters() -> None:
    """Les presets sont construits depuis les hypothèses YAML."""
    residential = params_for_preset("Avec batterie 500 kWh")
    hot_summer = params_for_preset("Été chaud (forte clim)")
    ev_heavy = params_for_preset("Forte pénétration EV")
    no_battery = params_for_preset(
        "Sans batterie, climatisation 120 min (recommandé)"
    )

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


APP_PATH = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"


def _open(page: str) -> AppTest:
    app = AppTest.from_file(str(APP_PATH), default_timeout=120).run()
    return app.radio(key="navigation").set_value(page).run()


def _monthly_savings(app: AppTest) -> str:
    return next(m.value for m in app.metric if m.label == "Économie mensuelle")


def test_numbers_use_french_format() -> None:
    """Les nombres affichés suivent la typographie française."""
    assert fr(1327.76, 1, "kW") == "1\u00a0327,8\u00a0kW"
    assert fr(-0.01) == "0"
    assert fr(-4.64, 1) == "-4,6"


def test_streamlit_apply_recalculates_displayed_business_kpi() -> None:
    """Appliquer une prime change le KPI ; Réinitialiser le restaure."""
    app = _open("Synthèse")
    before_result = app.session_state["current_scenario_result"]
    before_display = _monthly_savings(app)
    premium = "param_monthly_peak_premium_dt_per_kw"

    app.radio(key="navigation").set_value("Paramètres").run()
    app.number_input(key=premium).set_value(6.0).run()
    app.radio(key="navigation").set_value("Synthèse").run()
    app.radio(key="navigation").set_value("Paramètres").run()
    assert app.number_input(key=premium).value == 6.0
    app.button(key="apply_scenario").click().run()
    after_result = app.session_state["current_scenario_result"]
    assert not app.exception
    assert after_result.params.monthly_peak_premium_dt_per_kw == 6.0
    assert after_result.kpis.monthly_savings_dt > before_result.kpis.monthly_savings_dt
    app.radio(key="navigation").set_value("Synthèse").run()
    assert _monthly_savings(app) != before_display

    app.radio(key="navigation").set_value("Paramètres").run()
    app.button(key="reset_scenario").click().run()
    restored = app.session_state["current_scenario_result"]
    assert restored.params == before_result.params
    assert restored.kpis == before_result.kpis


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_without_exception(page: str) -> None:
    """Chaque page s'affiche sans erreur."""
    app = _open(page)
    assert not app.exception
    assert app.header[0].value == page


def test_playback_controls_advance_the_simulated_time() -> None:
    """Étape suivante et le curseur changent réellement le pas affiché."""
    app = _open("Pilotage des ressources")
    app.button(key="next_simulation_step").click().run()
    assert app.session_state["simulation_step"] == 1
    app.select_slider(key="simulation_slider").set_value(40).run()
    assert not app.exception
    assert app.session_state["simulation_step"] == 40


@pytest.mark.parametrize("name", ["Sans batterie, climatisation 45 min", "Forte pénétration EV"])
def test_business_page_renders_for_presets(name: str) -> None:
    """La page métier accepte un site sans batterie ou surchargé."""
    app = AppTest.from_file(str(APP_PATH), default_timeout=120)
    app.session_state["scenario_params"] = params_for_preset(name)
    app.run()
    app.radio(key="navigation").set_value("Valeur métier").run()
    assert not app.exception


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
