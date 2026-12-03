"""Tests de signature des consignes et orchestration DERMS."""

import json
from datetime import datetime, timezone

import yaml

from ider.agents.master_derms import MasterDERMS
from ider.db import EventRecord, create_database
from ider.models import Setpoint
from ider.security import SetpointSigner


def test_setpoint_signature_detects_tampering() -> None:
    """Une consigne signée est acceptée et toute modification est détectée."""
    signer = SetpointSigner(b"0123456789abcdef-demo-key")
    signed = signer.sign(
        Setpoint("bess-01", datetime.now(timezone.utc), -25.0, "peak shaving")
    )
    assert signer.verify(signed)
    tampered = Setpoint(signed.device_id, signed.ts, -100.0, signed.reason, signed.signature)
    assert not signer.verify(tampered)


def test_master_loads_dispatches_verifies_and_audits() -> None:
    """Le DERMS persiste les agents, applique des consignes et contrôle le réseau."""
    with open("config/scenario_peak_19h.yaml", encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file)
    config["forecast"]["estimators"] = 5
    factory = create_database("sqlite://")
    master = MasterDERMS(config, factory, signer=SetpointSigner(b"0123456789abcdef-demo-key"))

    agents = master.load_agents()
    forecast = master.forecast_horizon(24)
    optimization = master.optimize_flexibility()
    states = master.dispatch_setpoints(0)
    ts = forecast.iloc[0]["ts"].to_pydatetime()
    grid = master.verify_and_log(
        states,
        base_load_kw=float(forecast.iloc[0]["load_forecast_kw"]),
        ts=ts,
        predicted_net_load_kw=float(optimization.net_load_after_kw[0]),
    )

    assert set(agents) == {"pv", "bess", "ev", "hvac"}
    assert len(states) == 4
    assert grid.total_kw > 0
    assert all(agent.read_state() is not None for agent in agents.values())
    with factory() as session:
        assert session.query(EventRecord).count() >= 4
