"""Tests de simulation synthétique et contraintes des agents DER."""

import json
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from ider.agents import BESSAgent, EVAgent, EVVehicle, HVACAgent, PVAgent
from ider.db import Device, create_database
from ider.models import Setpoint
from ider.simulation.grid import DistributionGrid
from ider.simulation.profiles import generate_daily_profiles


def _register_device(factory, device_id: str, kind: str, p_max: float, capacity: float, params: dict) -> None:
    with factory() as session:
        session.add(
            Device(
                id=device_id,
                type=kind,
                site="demo",
                p_max_kw=p_max,
                capacity_kwh=capacity,
                params_json=json.dumps(params),
            )
        )
        session.commit()


def test_profiles_are_reproducible_and_cover_24_hours() -> None:
    """Le profil journalier a 96 pas et la graine garantit sa reproductibilité."""
    first = generate_daily_profiles(seed=7)
    second = generate_daily_profiles(seed=7)

    assert len(first) == 96
    pd.testing.assert_frame_equal(first, second)
    assert first["irradiance_pu"].between(0.0, 1.0).all()
    assert first.loc[first["hour"] == 19.0, "base_load_kw"].mean() > first["base_load_kw"].mean()


def test_bess_respects_soc_and_power_limits() -> None:
    """La batterie limite sa décharge à son SOC minimum."""
    factory = create_database("sqlite://")
    _register_device(
        factory,
        "bess",
        "bess",
        100.0,
        100.0,
        {"soc_min": 0.10, "soc_max": 0.90, "initial_soc": 0.11, "round_trip_efficiency": 0.90},
    )
    agent = BESSAgent("bess", factory)
    now = datetime.now(timezone.utc)
    state = agent.apply_constraints(Setpoint("bess", now, -100.0, "test"))

    assert state.p_kw >= -100.0
    assert 0.10 <= state.soc <= 0.90
    assert state.soc == pytest.approx(0.10)


def test_ev_energy_is_delivered_before_departure() -> None:
    """Le planificateur recharge l'EV avant son départ avec un chargeur réalisable."""
    arrival = datetime(2026, 11, 18, 18, tzinfo=timezone.utc)
    vehicle = EVVehicle(
        vehicle_id="ev-1",
        arrival=arrival,
        departure=arrival + timedelta(hours=4),
        required_kwh=12.0,
        charger_p_max_kw=7.4,
    )
    vehicles = [vehicle]
    now = arrival
    while now < vehicle.departure:
        schedule = EVAgent.schedule_fleet_step(vehicles, now, 0.25)
        EVAgent.deliver_step(vehicles, schedule, 0.25)
        now += timedelta(minutes=15)

    assert vehicle.delivered_kwh == pytest.approx(vehicle.required_kwh)


def test_hvac_reduction_respects_comfort_and_duration() -> None:
    """La réduction HVAC reste dans la plage configurée et expire."""
    factory = create_database("sqlite://")
    _register_device(
        factory,
        "hvac",
        "hvac",
        12.0,
        0.0,
        {"max_reduction_fraction": 0.18, "max_duration_minutes": 30, "rebound_fraction": 0.05},
    )
    agent = HVACAgent("hvac", factory)
    start = datetime.now(timezone.utc)
    reduced = agent.apply_constraints(
        Setpoint("hvac", start, 5.0, "test"), baseline_kw=10.0, dt_minutes=15.0
    )
    assert reduced.p_kw == pytest.approx(8.2)
    agent.apply_constraints(
        Setpoint("hvac", start + timedelta(minutes=15), 5.0, "test"),
        baseline_kw=10.0,
        dt_minutes=15.0,
    )
    expired = agent.apply_constraints(
        Setpoint("hvac", start + timedelta(minutes=30), 5.0, "test"),
        baseline_kw=10.0,
        dt_minutes=15.0,
    )
    assert expired.p_kw == pytest.approx(10.5)
    assert expired.status == "rebound"


def test_pv_is_limited_by_irradiance_and_grid_metrics_are_plausible() -> None:
    """La production PV suit l'irradiance et les mesures de réseau sont cohérentes."""
    factory = create_database("sqlite://")
    _register_device(factory, "pv", "pv", 50.0, 0.0, {"nameplate_kw": 50.0})
    agent = PVAgent("pv", factory)
    state = agent.apply_constraints(
        Setpoint("pv", datetime.now(timezone.utc), -50.0, "sun"),
        irradiance_pu=0.5,
    )
    assert state.p_kw == -25.0

    grid = DistributionGrid(transformer_capacity_kva=1250.0)
    metrics = grid.measure(datetime.now(timezone.utc), 900.0)
    assert 0.95 <= metrics.voltage_pu <= 1.05
    assert 49.8 <= metrics.freq_hz <= 50.2
    assert metrics.transformer_load_pct < 100.0
