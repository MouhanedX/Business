"""Tests de prévision et de respect des contraintes d'optimisation."""

import numpy as np
import pytest
from datetime import datetime
from pathlib import Path

from ider.forecasting import ForecastEngine, PublicForecastEngine, detect_anomalies
from ider.optimizer import optimize_peak_shaving


def test_forecast_engine_trains_compares_baseline_and_returns_24_hours() -> None:
    """L'IA fournit 96 pas de prévision et des métriques comparables au baseline."""
    engine = ForecastEngine(train_days=30, test_days=7, estimators=20)
    metrics = engine.train()
    forecast = engine.forecast_horizon(24)

    assert len(forecast) == 96
    assert np.isfinite(forecast["load_forecast_kw"]).all()
    assert np.isfinite(forecast["pv_forecast_kw"]).all()
    assert (forecast.loc[forecast["ts"].dt.hour >= 19, "pv_forecast_kw"] == 0).all()
    assert metrics.load_mae_kw >= 0
    assert metrics.load_persistence_mae_kw >= 0
    assert metrics.pv_rmse_kw >= metrics.pv_mae_kw
    evening = engine.forecast_horizon(
        24, start_time=datetime(2026, 11, 18, 18, 15)
    )
    assert (evening.loc[evening["ts"].dt.hour >= 19, "pv_forecast_kw"] == 0).all()


def test_public_forecast_models_scale_to_site_and_respect_nighttime() -> None:
    """Les artefacts publics produisent 96 pas et un PV à l'échelle demandée."""
    project_root = Path(__file__).resolve().parents[1]
    engine = PublicForecastEngine(
        project_root=project_root,
        site_base_load_kw=600.0,
        pv_capacity_kw=400.0,
    )
    forecast = engine.forecast_horizon(
        24,
        start_time=datetime(2026, 7, 1, 0, 15),
        step_minutes=15,
    )

    assert len(forecast) == 96
    assert np.isfinite(forecast[["load_forecast_kw", "pv_forecast_kw"]]).all().all()
    assert forecast["pv_forecast_kw"].between(0.0, 400.0).all()
    assert (forecast.loc[forecast["ts"].dt.hour.isin([0, 1, 2, 3, 4, 5, 19, 20, 21, 22, 23]), "pv_forecast_kw"] == 0).all()
    assert engine.metrics.load_mae_kw > 0
    assert engine.metrics.pv_mae_kw > 0


def test_optimizer_shaves_peak_with_soc_and_ev_energy_constraints() -> None:
    """Le LP réduit le pic sans dépasser l'énergie BESS ni déplacer la charge EV nette."""
    load = np.array([400.0, 400.0, 900.0, 1000.0, 850.0, 450.0, 400.0, 400.0])
    pv = np.zeros_like(load)
    ev_load = np.array([30.0, 30.0, 80.0, 80.0, 50.0, 50.0, 20.0, 20.0])
    ev_flex = np.array([10.0, 10.0, 0.0, 0.0, 0.0, 0.0, 20.0, 20.0])
    result = optimize_peak_shaving(
        load,
        pv,
        bess_capacity_kwh=200.0,
        bess_soc=0.8,
        bess_p_max_kw=100.0,
        bess_soc_min=0.1,
        ev_load_kw=ev_load,
        ev_flex_kw=ev_flex,
        step_hours=0.25,
        max_peak_shaving_kw=230.0,
    )

    assert result.success
    assert result.peak_after_kw < result.peak_before_kw
    np.testing.assert_allclose(result.net_load_before_kw, load + ev_load)
    assert np.all(result.bess_discharge_kw <= 100.0 + 1e-8)
    assert result.bess_energy_used_kwh <= (0.8 - 0.1) * 200.0 + 1e-8
    assert np.sum(result.ev_shift_down_kw) == pytest.approx(np.sum(result.ev_shift_up_kw))
    assert np.all(result.ev_shift_up_kw <= ev_flex + 1e-8)
    assert np.all(
        result.bess_discharge_kw
        + result.ev_shift_down_kw
        - result.ev_shift_up_kw
        + result.hvac_reduction_kw
        <= 230.0 + 1e-8
    )


def test_optimizer_rejects_mismatched_profiles() -> None:
    """Les entrées incompatibles sont signalées explicitement."""
    with pytest.raises(ValueError, match="même taille"):
        optimize_peak_shaving(
            [100.0, 200.0],
            [0.0],
            bess_capacity_kwh=20.0,
            bess_soc=0.5,
            bess_p_max_kw=10.0,
        )


def test_isolation_forest_marks_extreme_grid_measurement() -> None:
    """La détection distingue un pic de mesure manifestement atypique."""
    measurements = np.array([500.0] * 40 + [2000.0])
    anomalies = detect_anomalies(measurements, contamination=0.05, seed=3)

    assert anomalies[-1]
