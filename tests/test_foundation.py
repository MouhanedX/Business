"""Tests de base pour le schéma et les modèles de données."""

from datetime import datetime, timezone

import yaml

from ider.db import Base, Device, latest_state, save_state, create_database
from ider.models import DERState, GridState, Setpoint


def test_scenario_configuration_is_loadable() -> None:
    """La configuration de démonstration contient ses paramètres essentiels."""
    with open("config/scenario_peak_19h.yaml", encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file)

    assert config["scenario"]["name"] == "peak_19h"
    assert config["scenario"]["data_label"] == "DONNÉES SIMULÉES"
    assert config["grid"]["voltage_min_pu"] < config["grid"]["voltage_max_pu"]


def test_models_and_sqlite_state_crud() -> None:
    """Les modèles métier sont utilisables et l'état se persiste en SQLite."""
    timestamp = datetime(2026, 11, 18, 19, tzinfo=timezone.utc)
    state = DERState("bess-01", "bess", timestamp, -25.0, soc=0.75)
    setpoint = Setpoint("bess-01", timestamp, -20.0, "peak shaving")
    grid = GridState(timestamp, 1.0, 50.0, 80.0, 900.0)

    assert state.device_type == "bess"
    assert setpoint.reason == "peak shaving"
    assert grid.total_kw == 900.0

    factory = create_database("sqlite://")
    with factory() as session:
        session.add(
            Device(
                id=state.device_id,
                type=state.device_type,
                site="demo",
                p_max_kw=250.0,
                capacity_kwh=500.0,
            )
        )
        save_state(session, state)
        session.commit()

        stored = latest_state(session, state.device_id)
        assert stored is not None
        assert stored.p_kw == -25.0
        assert stored.soc == 0.75

    assert {"devices", "states", "forecasts", "setpoints", "grid_metrics", "events", "kpis"} <= set(
        Base.metadata.tables
    )
