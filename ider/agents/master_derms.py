"""Agent maître DERMS orchestrant prévision, optimisation et vérification."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..bus import BusMessage, MessageBus
from ..db import Device, GridMetric, ForecastRecord, latest_state
from ..forecasting import (
    ForecastEngine,
    PublicForecastEngine,
    detect_zscore_anomalies,
    get_trained_forecast_engine,
)
from ..models import DERState, GridState, Setpoint
from ..optimizer import OptimizationResult, optimize_peak_shaving
from ..security import AuditLogger, SetpointSigner
from .bess_agent import BESSAgent
from .ev_agent import EVAgent
from .hvac_agent import HVACAgent
from .pv_agent import PVAgent

LOGGER = logging.getLogger(__name__)


class MasterDERMS:
    """Orchestrateur central; les états opérationnels restent persistés en DB."""

    def __init__(
        self,
        config: dict[str, Any],
        session_factory: sessionmaker[Session],
        bus: MessageBus | None = None,
        signer: SetpointSigner | None = None,
    ) -> None:
        self.config = config
        self.session_factory = session_factory
        self.bus = bus or MessageBus()
        self.signer = signer or SetpointSigner.for_demo()
        self.audit = AuditLogger(session_factory)
        self.agents: dict[str, PVAgent | BESSAgent | EVAgent | HVACAgent] = {}
        self.forecast_engine: ForecastEngine | PublicForecastEngine | None = None
        self.forecast: pd.DataFrame | None = None
        self.optimization: OptimizationResult | None = None
        self._ev_load_kw: np.ndarray | None = None
        self._hvac_load_kw: np.ndarray | None = None
        self.degraded_mode = False
        self.degraded_reasons: list[str] = []

    def _mark_degraded(self, reason: str, ts: datetime | None = None) -> None:
        """Active le mode dégradé et journalise explicitement la cause."""
        self.degraded_mode = True
        self.degraded_reasons.append(reason)
        event_ts = ts or datetime.now().astimezone()
        LOGGER.warning("Mode dégradé DERMS: %s", reason)
        self.audit.log(event_ts, "WARNING", f"Mode dégradé: {reason}")

    def load_agents(self) -> dict[str, PVAgent | BESSAgent | EVAgent | HVACAgent]:
        """Crée les équipements agrégés manquants et instancie leurs agents."""
        device_config = self.config["devices"]
        specs = {
            "pv": (
                "pv-fleet",
                float(device_config["pv"]["count"] * device_config["pv"]["p_max_kw_each"]),
                0.0,
                {"nameplate_kw": device_config["pv"]["count"] * device_config["pv"]["p_max_kw_each"]},
            ),
            "bess": (
                "bess-01",
                float(device_config["bess"]["p_max_kw"]),
                float(device_config["bess"]["capacity_kwh"]),
                device_config["bess"],
            ),
            "ev": (
                "ev-fleet",
                float(device_config["ev"]["count"] * device_config["ev"]["charger_p_max_kw_each"]),
                0.0,
                device_config["ev"],
            ),
            "hvac": (
                "hvac-fleet",
                float(device_config["hvac"]["count"] * device_config["hvac"]["p_max_kw_each"]),
                0.0,
                device_config["hvac"],
            ),
        }
        agent_types = {"pv": PVAgent, "bess": BESSAgent, "ev": EVAgent, "hvac": HVACAgent}
        with self.session_factory() as session:
            for kind, (device_id, p_max_kw, capacity_kwh, params) in specs.items():
                device = session.get(Device, device_id)
                if device is None:
                    device = Device(
                        id=device_id,
                        type=kind,
                        site="tunisie-demo",
                        p_max_kw=p_max_kw,
                        capacity_kwh=capacity_kwh,
                        params_json=json.dumps(params),
                    )
                    session.add(device)
                else:
                    device.type = kind
                    device.site = "tunisie-demo"
                    device.p_max_kw = p_max_kw
                    device.capacity_kwh = capacity_kwh
                    device.params_json = json.dumps(params)
            session.commit()

        self.agents = {
            kind: agent_types[kind](device_id, self.session_factory)
            for kind, (device_id, _, _, _) in specs.items()
        }
        self.audit.log(
            datetime.now().astimezone(),
            "INFO",
            f"Agents chargés: {', '.join(sorted(self.agents))}",
        )
        return self.agents

    def forecast_horizon(self, horizon_hours: int = 24) -> pd.DataFrame:
        """Calcule puis persiste la prévision issue de la source configurée."""
        forecast_config = self.config["forecast"]
        simulation_config = self.config["simulation"]
        scenario_config = self.config["scenario"]
        source = str(forecast_config.get("source", "synthetic"))
        try:
            if source == "synthetic":
                engine: ForecastEngine | PublicForecastEngine = get_trained_forecast_engine(
                    seed=int(scenario_config["random_seed"]),
                    train_days=int(forecast_config["train_days"]),
                    test_days=int(forecast_config["test_days"]),
                    step_minutes=int(scenario_config["step_minutes"]),
                    base_load_kw=float(simulation_config["base_load_kw"]),
                    evening_peak_kw=float(simulation_config["evening_peak_kw"]),
                    pv_capacity_kw=float(simulation_config["pv_capacity_kw"]),
                    estimators=int(forecast_config["estimators"]),
                    peak_hour=float(scenario_config["peak_hour"]),
                )
            elif source == "public":
                engine = PublicForecastEngine(
                    project_root=Path(__file__).resolve().parents[2],
                    site_base_load_kw=float(simulation_config["base_load_kw"]),
                    pv_capacity_kw=float(simulation_config["pv_capacity_kw"]),
                )
            else:
                raise ValueError(f"Source de prévision inconnue: {source}")
            metrics = engine.metrics
            if metrics is None:
                raise RuntimeError("Les métriques du modèle entraîné sont indisponibles")
            step_minutes = int(scenario_config["step_minutes"])
            forecast_month = (
                7
                if source == "public" and scenario_config.get("season") == "summer"
                else 1
            )
            # L'horizon part du matin : soleil, pointe du soir puis nuit de rattrapage.
            start_hour = int(scenario_config["horizon_start_hour"])
            start_ts = datetime(2026, forecast_month, 1, start_hour)
            bess_agent = self.agents.get("bess")
            if bess_agent is not None:
                with self.session_factory() as session:
                    latest_bess_state = latest_state(session, bess_agent.device_id)
                if latest_bess_state is not None:
                    next_ts = latest_bess_state.ts + timedelta(minutes=step_minutes)
                    start_ts = next_ts.replace(hour=start_hour, minute=0)
                    if start_ts < next_ts:
                        start_ts += timedelta(days=1)
            if source == "public":
                forecast = engine.forecast_horizon(
                    horizon_hours,
                    start_time=start_ts,
                    step_minutes=step_minutes,
                )
            else:
                forecast = engine.forecast_horizon(horizon_hours, start_time=start_ts)
        except (FileNotFoundError, ValueError, RuntimeError) as error:
            self._mark_degraded(f"Prévision indisponible: {error}")
            raise

        self.forecast_engine = engine
        self.forecast = forecast
        if bess_agent is not None:
            initial_soc = float(self.config["devices"]["bess"]["initial_soc"])
            bess_agent.publish_state(
                DERState(
                    device_id=bess_agent.device_id,
                    device_type="bess",
                    ts=start_ts - timedelta(minutes=step_minutes),
                    p_kw=0.0,
                    soc=initial_soc,
                    status="initialized",
                )
            )
        forecast_ts = datetime.now(timezone.utc).replace(tzinfo=None)
        mae_by_kind = {"load": metrics.load_mae_kw, "pv": metrics.pv_mae_kw}
        with self.session_factory() as session:
            records = []
            for index, row in forecast.iterrows():
                for kind, column in (
                    ("load", "load_forecast_kw"),
                    ("pv", "pv_forecast_kw"),
                ):
                    records.append(
                        ForecastRecord(
                            ts=forecast_ts,
                            horizon=int(index) + 1,
                            kind=kind,
                            value=float(row[column]),
                            mae=mae_by_kind[kind],
                        )
                    )
            session.add_all(records)
            session.commit()
        self.audit.log(
            forecast_ts,
            "INFO",
            f"Prévision {horizon_hours} h: MAE charge={metrics.load_mae_kw:.2f} kW, "
            f"PV={metrics.pv_mae_kw:.2f} kW.",
        )
        return forecast

    def optimize_flexibility(self) -> OptimizationResult:
        """Optimise les consignes agrégées avec les limites configurées."""
        if self.forecast is None:
            raise RuntimeError("La prévision doit être calculée avant l'optimisation")
        device_config = self.config["devices"]
        step_hours = float(self.config["scenario"]["step_minutes"]) / 60.0
        count = int(device_config["ev"]["count"])
        ev_max_kw = count * float(device_config["ev"]["charger_p_max_kw_each"])
        hour = self.forecast["ts"].dt.hour.to_numpy()
        peak_hour = float(self.config["scenario"]["peak_hour"])
        evening_factor = np.exp(-0.5 * ((hour - peak_hour) / 2.2) ** 2)
        self._ev_load_kw = ev_max_kw * 0.18 * evening_factor
        charging_window = (hour >= 22) | (hour < 7)
        ev_flex = np.where(charging_window, ev_max_kw - self._ev_load_kw, 0.0)
        self._hvac_load_kw = (
            self.forecast["load_forecast_kw"].to_numpy(dtype=float)
            * float(self.config["simulation"]["hvac_controllable_share"])
            * float(self.config["simulation"]["hvac_weather_multiplier"])
        )
        optimizer_config = self.config["optimizer"]
        bess = device_config["bess"]
        result = optimize_peak_shaving(
            self.forecast["load_forecast_kw"].to_numpy(),
            self.forecast["pv_forecast_kw"].to_numpy(),
            bess_capacity_kwh=float(bess["capacity_kwh"]),
            bess_soc=float(bess["initial_soc"]),
            bess_p_max_kw=float(bess["p_max_kw"]),
            bess_soc_min=float(bess["soc_min"]),
            bess_soc_max=float(bess["soc_max"]),
            bess_round_trip_efficiency=float(bess["round_trip_efficiency"]),
            ev_load_kw=self._ev_load_kw,
            ev_flex_kw=ev_flex,
            hvac_load_kw=self._hvac_load_kw,
            hvac_reduction_fraction=float(device_config["hvac"]["max_reduction_fraction"]),
            hvac_max_duration_minutes=float(device_config["hvac"]["max_duration_minutes"]),
            step_hours=step_hours,
            bess_cost_weight=float(optimizer_config["bess_cost_weight"]),
            bess_pv_charge_cost_weight=float(optimizer_config["bess_pv_charge_cost_weight"]),
            bess_grid_charge_cost_weight=float(optimizer_config["bess_grid_charge_cost_weight"]),
            rebound_cost_weight=float(optimizer_config["rebound_cost_weight"]),
            ev_shift_cost_weight=float(optimizer_config["ev_shift_cost_weight"]),
            hvac_reduction_cost_weight=float(optimizer_config["hvac_reduction_cost_weight"]),
            max_peak_shaving_kw=float(optimizer_config["max_peak_shaving_kw"]),
        )
        self.optimization = result
        self.audit.log(
            datetime.now().astimezone(),
            "INFO",
            f"Optimisation: pic prévu {result.peak_before_kw:.1f} -> "
            f"{result.peak_after_kw:.1f} kW.",
        )
        return result

    def dispatch_setpoints(self, step_index: int = 0) -> list[DERState]:
        """Signe, publie, authentifie et applique les consignes d'un pas."""
        if self.forecast is None or self.optimization is None:
            raise RuntimeError("Prévision et optimisation nécessaires avant dispatch")
        if not 0 <= step_index < len(self.forecast):
            raise IndexError("step_index hors de l'horizon prédit")
        if not self.agents:
            raise RuntimeError("Les agents doivent être chargés avant le dispatch")

        row = self.forecast.iloc[step_index]
        ts = pd.Timestamp(row["ts"]).to_pydatetime()
        capacities = {
            "pv": float(self.config["simulation"]["pv_capacity_kw"]),
        }
        requested = {
            "pv": -float(row["pv_forecast_kw"]),
            "bess": float(
                self.optimization.bess_charge_kw[step_index]
                - self.optimization.bess_discharge_kw[step_index]
            ),
            "ev": max(
                0.0,
                float(self._ev_load_kw[step_index])
                - float(self.optimization.ev_shift_down_kw[step_index])
                + float(self.optimization.ev_shift_up_kw[step_index]),
            ),
            "hvac": max(
                0.0,
                float(self._hvac_load_kw[step_index])
                - float(self.optimization.hvac_reduction_kw[step_index]),
            ),
        }
        states: list[DERState] = []
        for kind, agent in self.agents.items():
            setpoint = self.signer.sign(
                Setpoint(
                    device_id=agent.device_id,
                    ts=ts,
                    p_kw=requested[kind],
                    reason="peak shaving optimisé",
                )
            )
            topic = f"der/{kind}/{agent.device_id}/setpoint"
            self.bus.publish(BusMessage(topic=topic, payload=setpoint, ts=ts))
            queued = self.bus.receive(topic)
            if queued is None or not isinstance(queued.payload, Setpoint):
                self._mark_degraded(f"Aucune consigne reçue pour {agent.device_id}", ts)
                continue
            received = queued.payload
            if not self.signer.verify(received):
                self._mark_degraded(f"Signature invalide pour {agent.device_id}", ts)
                continue
            agent.receive_setpoint(received)
            if kind == "pv":
                capacity = max(capacities[kind], 1e-9)
                kwargs = {"irradiance_pu": float(row["pv_forecast_kw"]) / capacity}
            elif kind == "ev":
                kwargs = {"connected_vehicles": int(requested[kind] > 0)}
            elif kind == "hvac":
                kwargs = {"baseline_kw": float(self._hvac_load_kw[step_index])}
            else:
                kwargs = {"dt_hours": float(self.config["scenario"]["step_minutes"]) / 60.0}
            state = agent.apply_constraints(received, **kwargs)
            states.append(state)
        return states

    def verify_and_log(
        self,
        states: list[DERState],
        base_load_kw: float,
        ts: datetime,
        predicted_net_load_kw: float | None = None,
    ) -> GridState:
        """Compare la mesure simulée à la prévision et contrôle les limites réseau."""
        total_kw = base_load_kw + sum(state.p_kw for state in states)
        grid_config = self.config["grid"]
        power_factor = float(grid_config["power_factor"])
        apparent_power_kva = abs(total_kw) / power_factor
        loading_pct = apparent_power_kva / float(grid_config["transformer_capacity_kva"]) * 100.0
        deviation_kw = total_kw - float(grid_config.get("reference_load_kw", 500.0))
        grid = GridState(
            ts=ts,
            voltage_pu=float(grid_config["nominal_voltage_pu"])
            - deviation_kw * float(grid_config.get("voltage_sensitivity_per_kw", 0.000025)),
            freq_hz=float(grid_config["nominal_frequency_hz"])
            - deviation_kw * float(grid_config.get("frequency_sensitivity_per_kw", 0.00008)),
            transformer_load_pct=loading_pct,
            total_kw=total_kw,
        )
        with self.session_factory() as session:
            session.add(
                GridMetric(
                    ts=ts,
                    voltage_pu=grid.voltage_pu,
                    freq_hz=grid.freq_hz,
                    transformer_load_pct=grid.transformer_load_pct,
                    total_kw=grid.total_kw,
                )
            )
            session.commit()
            recent_measurements = list(
                session.scalars(
                    select(GridMetric.total_kw)
                    .order_by(GridMetric.ts.desc(), GridMetric.id.desc())
                    .limit(96)
                ).all()
            )
        anomaly_flags = detect_zscore_anomalies(recent_measurements)
        if anomaly_flags.size and anomaly_flags[0]:
            self.audit.log(
                ts,
                "WARNING",
                f"Anomalie de puissance réseau détectée: {grid.total_kw:.1f} kW.",
            )

        in_bounds = (
            float(grid_config["voltage_min_pu"]) <= grid.voltage_pu <= float(grid_config["voltage_max_pu"])
            and float(grid_config["frequency_min_hz"])
            <= grid.freq_hz
            <= float(grid_config["frequency_max_hz"])
            and grid.transformer_load_pct < 100.0
        )
        if not in_bounds:
            self._mark_degraded("Mesure réseau hors limites de sécurité", ts)
        if predicted_net_load_kw is not None:
            actual_net = grid.total_kw
            error_kw = actual_net - predicted_net_load_kw
            self.audit.log(
                ts,
                "INFO",
                f"Vérification: prévu={predicted_net_load_kw:.1f} kW, "
                f"mesuré={actual_net:.1f} kW, erreur={error_kw:.1f} kW.",
            )
        else:
            self.audit.log(
                ts,
                "INFO",
                f"Mesure réseau: {grid.total_kw:.1f} kW, tension={grid.voltage_pu:.3f} pu.",
            )
        return grid
