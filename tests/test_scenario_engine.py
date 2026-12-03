"""Tests de l'API du moteur de scénario paramétrable en mémoire."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

import orchestrator
from orchestrator import ScenarioParams, ScenarioResult, load_config, run_scenario


def _fast_params() -> ScenarioParams:
    """Construit une configuration courte pour tester le moteur sans entraînement coûteux."""
    params = ScenarioParams.from_config(load_config("peak_19h"))
    return replace(params, forecast_train_days=2, forecast_test_days=1, forecast_estimators=3)


def test_scenario_runs_in_memory_without_console_or_file_outputs(monkeypatch, capsys) -> None:
    """L'appel par défaut retourne séries, KPI, événements et métriques sans persister."""
    output_calls: list[object] = []
    monkeypatch.setattr(orchestrator, "_save_outputs", lambda *args: output_calls.append(args))

    result = run_scenario(_fast_params())

    assert isinstance(result, ScenarioResult)
    assert not result.timeseries.empty
    assert {
        "peak_before_kw",
        "peak_after_kw",
        "bess_kw",
        "bess_soc",
        "ev_kw",
        "hvac_kw",
        "pv_kw",
        "voltage_pu",
        "freq_hz",
        "transformer_load_pct",
    }.issubset(result.timeseries.columns)
    assert result.events
    assert result.forecast_metrics.load_mae_kw >= 0
    assert result.kpis.label == "DONNÉES SIMULÉES"
    assert output_calls == []
    assert capsys.readouterr().out == ""


def test_same_seed_is_reproducible_and_ev_count_changes_baseline() -> None:
    """Les courbes sont reproductibles et une flotte EV différente change la charge."""
    params = _fast_params()
    baseline = run_scenario(params)
    repeated = run_scenario(params)
    no_evs = run_scenario(replace(params, ev_count=0, bess_capacity_kwh=0.0))

    pd.testing.assert_frame_equal(baseline.timeseries, repeated.timeseries)
    assert baseline.timeseries["peak_before_kw"].max() > no_evs.timeseries[
        "peak_before_kw"
    ].max()
    assert (no_evs.timeseries["bess_kw"] == 0).all()
    assert np.isfinite(baseline.timeseries["peak_after_kw"]).all()
    assert baseline.timeseries["bess_soc"].between(
        params.bess_soc_min,
        params.bess_soc_max,
    ).all()
    different_seed = run_scenario(replace(params, seed=params.seed + 1))
    assert not np.allclose(
        baseline.timeseries["peak_before_kw"],
        different_seed.timeseries["peak_before_kw"],
    )


def test_scenario_parameter_sensitivities_are_physical_and_consistent() -> None:
    """Les réglages batterie, EV, tarif et transformateur ont l'effet attendu."""
    params = _fast_params()
    baseline = run_scenario(params)
    larger_bess = run_scenario(replace(params, bess_capacity_kwh=1000.0))
    no_bess = run_scenario(replace(params, bess_capacity_kwh=0.0, bess_power_kw=0.0))
    more_evs = run_scenario(replace(params, ev_count=params.ev_count + 100))
    higher_premium = run_scenario(
        replace(params, monthly_peak_premium_dt_per_kw=params.monthly_peak_premium_dt_per_kw * 2)
    )
    smaller_transformer = run_scenario(
        replace(params, transformer_capacity_kva=params.transformer_capacity_kva * 0.8)
    )

    assert larger_bess.kpis.peak_after_kw <= no_bess.kpis.peak_after_kw
    assert no_bess.kpis.peak_shaved_kw > 0
    assert (no_bess.timeseries["bess_kw"] == 0).all()
    assert more_evs.kpis.peak_before_kw > baseline.kpis.peak_before_kw
    assert higher_premium.kpis.monthly_savings_dt > baseline.kpis.monthly_savings_dt
    physical_columns = [
        "peak_before_kw",
        "peak_after_kw",
        "pv_kw",
        "bess_kw",
        "bess_soc",
        "ev_kw",
        "hvac_kw",
        "voltage_pu",
    ]
    pd.testing.assert_frame_equal(
        baseline.timeseries[physical_columns],
        higher_premium.timeseries[physical_columns],
    )
    assert (
        smaller_transformer.timeseries["transformer_load_pct"].max()
        > baseline.timeseries["transformer_load_pct"].max()
    )
    for result in (baseline, larger_bess, no_bess, more_evs, higher_premium):
        assert result.timeseries["bess_soc"].between(
            result.params.bess_soc_min,
            result.params.bess_soc_max,
        ).all()


def test_standard_yaml_presets_keep_voltage_within_configured_limits() -> None:
    """Les presets de démonstration maintiennent la tension dans les limites YAML."""
    config = load_config("peak_19h")
    defaults = _fast_params()

    for overrides in config["presets"].values():
        result = run_scenario(replace(defaults, **overrides))
        assert result.timeseries["voltage_pu"].between(
            float(config["grid"]["voltage_min_pu"]),
            float(config["grid"]["voltage_max_pu"]),
        ).all()


def test_scenario_dict_merges_yaml_defaults_and_validates_values() -> None:
    """Un dictionnaire partiel remplace les valeurs YAML et les invalides sont refusées."""
    params = _fast_params()
    result = run_scenario(
        {
            "ev_count": 0,
            "forecast_train_days": params.forecast_train_days,
            "forecast_test_days": params.forecast_test_days,
            "forecast_estimators": params.forecast_estimators,
        }
    )

    assert result.params.ev_count == 0
    assert result.params.households == params.households
    assert (result.timeseries["ev_kw"] == 0).all()
    with pytest.raises(ValueError, match="Paramètres inconnus"):
        run_scenario({"unknown_parameter": 1})
    with pytest.raises(ValueError, match="SOC"):
        replace(params, bess_soc_min=0.95)


def test_battery_cycle_recharges_and_returns_to_its_initial_soc() -> None:
    """Le cycle quotidien est répétable et se recharge surtout aux heures solaires."""
    result = run_scenario(_fast_params())
    frame, params = result.timeseries, result.params

    assert (frame["bess_kw"] > 0).any() and (frame["bess_kw"] < 0).any()
    assert frame["bess_soc"].iloc[-1] == pytest.approx(params.bess_initial_soc, abs=1e-6)
    assert (frame["bess_charge_pv_kw"] <= frame["pv_forecast_kw"] + 1e-6).all()
    assert frame["bess_charge_pv_kw"].sum() > frame["bess_charge_grid_kw"].sum()
    assert result.kpis.battery_loss_kwh_per_day > 0


def test_ev_catch_up_never_precedes_deferral() -> None:
    """L'énergie EV rattrapée ne dépasse jamais celle déjà reportée."""
    frame = run_scenario(_fast_params()).timeseries
    advance = (frame["ev_kw"] - frame["ev_baseline_kw"]).cumsum() * 0.25

    assert frame["ts"].iloc[0].hour == 7
    assert advance.max() <= 1e-6
    assert advance.min() < -1.0
    assert advance.iloc[-1] == pytest.approx(0.0, abs=1e-6)


def test_net_co2_matches_hvac_savings_minus_battery_losses() -> None:
    """Le CO₂ net suit l'énergie nette réellement évitée."""
    result = run_scenario(_fast_params())
    frame = result.timeseries
    net_kwh = float((frame["peak_before_kw"] - frame["peak_after_kw"]).sum() * 0.25)
    expected = net_kwh * 30 * 12 * result.params.grid_emissions_kg_per_kwh / 1000

    assert result.kpis.avoided_co2_tonnes_per_year == pytest.approx(expected, abs=1e-3)


def test_longer_hvac_control_protects_the_transformer_without_battery() -> None:
    """À 120 min, le scénario par défaut respecte la limite que 45 min dépasse."""
    params = orchestrator.default_params(load_config("peak_19h"))
    limit = params.transformer_capacity_kva * 0.95
    longer = run_scenario(params).kpis
    shorter = run_scenario(replace(params, hvac_max_duration_minutes=45.0)).kpis

    assert params.bess_capacity_kwh == 0
    assert params.hvac_max_duration_minutes == 120
    assert longer.peak_after_kw < limit < shorter.peak_after_kw
    assert longer.roi_years < shorter.roi_years
