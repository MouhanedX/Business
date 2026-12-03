"""CLI du scénario iDER AI Orchestrator."""

from __future__ import annotations

import argparse
import re
import sys
import uuid
from copy import deepcopy
from dataclasses import dataclass, fields, replace
from datetime import datetime
from math import isfinite
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import yaml
from sqlalchemy import func, select

from ider.agents.master_derms import MasterDERMS
from ider.business import BusinessKPIs, calculate_business_kpis
from ider.db import EventRecord, KPIRecord, create_database
from ider.forecasting import ForecastMetrics
from ider.security import SetpointSigner
from ider.simulation.profiles import generate_daily_profiles

PROJECT_ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True, slots=True)
class ScenarioParams:
    """Paramètres validés d'un scénario synthétique iDER."""

    scenario_name: str
    households: int
    transformer_capacity_kva: float
    peak_demand_kw: float
    peak_hour: int
    pv_capacity_kwp: float
    bess_power_kw: float
    bess_capacity_kwh: float
    bess_soc_min: float
    bess_soc_max: float
    bess_initial_soc: float
    bess_round_trip_efficiency: float
    ev_count: int
    ev_charger_power_kw: float
    hvac_controllable_share: float
    hvac_max_reduction_fraction: float
    outdoor_temperature_c: float
    season: str
    energy_tariff_dt_per_kwh: float
    monthly_peak_premium_dt_per_kw: float
    peak_plant_avoided_dt_per_kwh: float
    bess_capex_dt_per_kwh: float
    software_capex_dt: float
    integration_capex_dt: float
    grid_emissions_kg_per_kwh: float
    seed: int
    forecast_source: str
    forecast_train_days: int
    forecast_test_days: int
    forecast_estimators: int
    # Valeur des scénarios enregistrés avant que la durée soit réglable.
    hvac_max_duration_minutes: float = 45.0

    def __post_init__(self) -> None:
        """Rejette les valeurs impossibles avant tout accès au moteur."""
        integer_values = {
            "households": self.households,
            "peak_hour": self.peak_hour,
            "ev_count": self.ev_count,
            "seed": self.seed,
            "forecast_train_days": self.forecast_train_days,
            "forecast_test_days": self.forecast_test_days,
            "forecast_estimators": self.forecast_estimators,
        }
        if any(isinstance(value, bool) or not isinstance(value, int) for value in integer_values.values()):
            raise ValueError("Les foyers, l'heure de pointe, le nombre d'EV et la seed doivent être entiers")
        numeric_values = (
            self.transformer_capacity_kva,
            self.peak_demand_kw,
            self.pv_capacity_kwp,
            self.bess_power_kw,
            self.bess_capacity_kwh,
            self.bess_soc_min,
            self.bess_soc_max,
            self.bess_initial_soc,
            self.bess_round_trip_efficiency,
            self.ev_charger_power_kw,
            self.hvac_controllable_share,
            self.hvac_max_reduction_fraction,
            self.hvac_max_duration_minutes,
            self.outdoor_temperature_c,
            self.energy_tariff_dt_per_kwh,
            self.monthly_peak_premium_dt_per_kw,
            self.peak_plant_avoided_dt_per_kwh,
            self.bess_capex_dt_per_kwh,
            self.software_capex_dt,
            self.integration_capex_dt,
            self.grid_emissions_kg_per_kwh,
        )
        if not all(isfinite(value) for value in numeric_values):
            raise ValueError("Les paramètres numériques doivent être finis")
        if not self.scenario_name or not re.fullmatch(r"[a-z0-9_]+", self.scenario_name):
            raise ValueError("scenario_name ne peut contenir que lettres minuscules, chiffres et '_'")
        if self.households < 1 or self.transformer_capacity_kva <= 0:
            raise ValueError("Le nombre de foyers et la puissance du transformateur doivent être positifs")
        if self.peak_demand_kw < 0 or not 0 <= self.peak_hour < 24 or self.pv_capacity_kwp < 0:
            raise ValueError("La demande de pointe, son heure ou la puissance PV est invalide")
        if self.bess_power_kw < 0 or self.bess_capacity_kwh < 0:
            raise ValueError("La puissance et la capacité BESS ne peuvent pas être négatives")
        if not 0 <= self.bess_soc_min < self.bess_soc_max <= 1:
            raise ValueError("Les bornes SOC doivent respecter 0 <= min < max <= 1")
        if not self.bess_soc_min <= self.bess_initial_soc <= self.bess_soc_max:
            raise ValueError("Le SOC initial doit être compris entre les bornes configurées")
        if not 0 < self.bess_round_trip_efficiency <= 1:
            raise ValueError("Le rendement BESS doit être dans ]0, 1]")
        if self.ev_count < 0 or self.ev_charger_power_kw < 0:
            raise ValueError("Le nombre d'EV et la puissance de recharge doivent être positifs ou nuls")
        if not 0 <= self.hvac_controllable_share <= 1:
            raise ValueError("La part HVAC pilotable doit être comprise entre 0 et 1")
        if not 0 <= self.hvac_max_reduction_fraction <= 1:
            raise ValueError("La réduction HVAC maximale doit être comprise entre 0 et 1")
        if not 0 <= self.hvac_max_duration_minutes <= 1440:
            raise ValueError("La durée HVAC doit être comprise entre 0 et 1440 minutes")
        if not -50 <= self.outdoor_temperature_c <= 60:
            raise ValueError("La température extérieure doit être comprise entre -50 et 60 °C")
        if self.season not in {"summer", "winter", "été", "hiver"}:
            raise ValueError("La saison doit être summer/été ou winter/hiver")
        if self.season in {"été", "hiver"}:
            object.__setattr__(self, "season", "summer" if self.season == "été" else "winter")
        if self.forecast_source not in {"synthetic", "public"}:
            raise ValueError("La source de prévision doit être synthetic ou public")
        if min(
            self.energy_tariff_dt_per_kwh,
            self.monthly_peak_premium_dt_per_kw,
            self.peak_plant_avoided_dt_per_kwh,
            self.bess_capex_dt_per_kwh,
            self.software_capex_dt,
            self.integration_capex_dt,
            self.grid_emissions_kg_per_kwh,
        ) < 0:
            raise ValueError("Les coûts, tarifs et facteurs d'émission doivent être positifs ou nuls")
        if self.seed < 0 or min(
            self.forecast_train_days,
            self.forecast_test_days,
            self.forecast_estimators,
        ) < 1:
            raise ValueError("La seed et les paramètres d'entraînement sont invalides")

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> ScenarioParams:
        """Crée les paramètres depuis la configuration YAML du scénario."""
        scenario = config["scenario"]
        simulation = config["simulation"]
        grid = config["grid"]
        devices = config["devices"]
        bess = devices["bess"]
        ev = devices["ev"]
        hvac = devices["hvac"]
        business = config["business"]
        forecast = config["forecast"]
        return cls(
            scenario_name=str(scenario["name"]),
            households=int(scenario["households"]),
            transformer_capacity_kva=float(grid["transformer_capacity_kva"]),
            peak_demand_kw=float(simulation["evening_peak_kw"]),
            peak_hour=int(scenario["peak_hour"]),
            pv_capacity_kwp=float(simulation["pv_capacity_kw"]),
            bess_power_kw=float(bess["p_max_kw"]),
            bess_capacity_kwh=float(bess["capacity_kwh"]),
            bess_soc_min=float(bess["soc_min"]),
            bess_soc_max=float(bess["soc_max"]),
            bess_initial_soc=float(bess["initial_soc"]),
            bess_round_trip_efficiency=float(bess["round_trip_efficiency"]),
            ev_count=int(ev["count"]),
            ev_charger_power_kw=float(ev["charger_p_max_kw_each"]),
            hvac_controllable_share=float(simulation["hvac_controllable_share"]),
            hvac_max_reduction_fraction=float(hvac["max_reduction_fraction"]),
            hvac_max_duration_minutes=float(hvac["max_duration_minutes"]),
            outdoor_temperature_c=float(scenario["outdoor_temperature_c"]),
            season=str(scenario["season"]),
            energy_tariff_dt_per_kwh=float(business["energy_tariff_dt_per_kwh"]),
            monthly_peak_premium_dt_per_kw=float(business["monthly_peak_premium_dt_per_kw"]),
            peak_plant_avoided_dt_per_kwh=float(business["peak_plant_avoided_dt_per_kwh"]),
            bess_capex_dt_per_kwh=float(business["bess_capex_dt_per_kwh"]),
            software_capex_dt=float(business["software_capex_dt"]),
            integration_capex_dt=float(business["integration_capex_dt"]),
            grid_emissions_kg_per_kwh=float(business["grid_emissions_kg_per_kwh"]),
            seed=int(scenario["random_seed"]),
            forecast_source=str(forecast.get("source", "synthetic")),
            forecast_train_days=int(forecast["train_days"]),
            forecast_test_days=int(forecast["test_days"]),
            forecast_estimators=int(forecast["estimators"]),
        )


@dataclass(frozen=True, slots=True)
class ScenarioEvent:
    """Événement produit pendant une exécution du scénario."""

    ts: datetime
    level: str
    message: str


@dataclass(frozen=True, slots=True)
class ScenarioResult:
    """Résultats complets et réutilisables d'un calcul de scénario."""

    params: ScenarioParams
    timeseries: pd.DataFrame
    kpis: BusinessKPIs
    events: tuple[ScenarioEvent, ...]
    forecast_metrics: ForecastMetrics
    run_id: str


def load_config(scenario: str) -> dict[str, Any]:
    """Charge la configuration YAML du scénario choisi."""
    if not re.fullmatch(r"[a-z0-9_]+", scenario):
        raise ValueError("Le nom de scénario ne peut contenir que lettres, chiffres et '_'")
    config_path = PROJECT_ROOT / "config" / f"scenario_{scenario}.yaml"
    if not config_path.is_file():
        raise FileNotFoundError(f"Configuration de scénario introuvable: {config_path}")
    with config_path.open(encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file)
    if not isinstance(config, dict):
        raise ValueError(f"Configuration invalide: {config_path}")
    return config


def default_params(config: dict[str, Any]) -> ScenarioParams:
    """Retourne le scénario de départ : le YAML modifié par son premier cas d'étude."""
    preset = next(iter(config.get("presets", {}).values()), {})
    return replace(ScenarioParams.from_config(config), **preset)


def _save_outputs(
    output_dir: Path,
    results: pd.DataFrame,
    kpis: BusinessKPIs,
    forecast_metrics: ForecastMetrics,
    run_id: str,
) -> None:
    """Écrit le CSV, le graphique Plotly autonome et le rapport HTML."""
    output_dir.mkdir(parents=True, exist_ok=True)
    results.to_csv(output_dir / "peak_19h_timeseries.csv", index=False)
    figure = go.Figure()
    figure.add_trace(
        go.Scatter(x=results["ts"], y=results["peak_before_kw"], name="Sans iDER", mode="lines")
    )
    figure.add_trace(
        go.Scatter(x=results["ts"], y=results["peak_after_kw"], name="Avec iDER", mode="lines")
    )
    figure.update_layout(
        title="Scénario de pointe 19 h — charge simulée",
        xaxis_title="Heure",
        yaxis_title="Puissance (kW)",
        template="plotly_white",
    )
    figure.write_html(output_dir / "peak_19h_graph.html", include_plotlyjs=True)
    graph_html = figure.to_html(full_html=False, include_plotlyjs=True)

    metrics_rows = "".join(
        f"<tr><th>{label}</th><td>{value}</td></tr>"
        for label, value in (
            ("Pic avant (kW)", f"{kpis.peak_before_kw:.1f}"),
            ("Pic après (kW)", f"{kpis.peak_after_kw:.1f}"),
            ("Puissance écrêtée (kW)", f"{kpis.peak_shaved_kw:.1f}"),
            ("Économie énergie/mois (DT)", f"{kpis.monthly_energy_savings_dt:.2f}"),
            ("Économie pointe/mois (DT)", f"{kpis.monthly_peak_savings_dt:.2f}"),
            ("Centrale de pointe évitée/mois (DT)", f"{kpis.monthly_peak_plant_savings_dt:.2f}"),
            ("Économie totale/mois (DT)", f"{kpis.monthly_savings_dt:.2f}"),
            ("CAPEX total (DT)", f"{kpis.total_capex_dt:.2f}"),
            ("ROI (années)", f"{kpis.roi_years:.2f}"),
            ("CAPEX réseau reporté (DT)", f"{kpis.avoided_grid_capex_dt:.2f}"),
            ("CAPEX réseau reporté (%)", f"{kpis.avoided_grid_capex_percent:.1f}"),
            ("CO₂ évité net (tonnes/an)", f"{kpis.avoided_co2_tonnes_per_year:.2f}"),
        )
    )
    metric_lines = [
        f"<li>{label}: {value:.2f} kW</li>"
        for label, value in (
            ("MAE charge", getattr(forecast_metrics, "load_mae_kw")),
            ("RMSE charge", getattr(forecast_metrics, "load_rmse_kw")),
            ("MAE PV", getattr(forecast_metrics, "pv_mae_kw")),
            ("RMSE PV", getattr(forecast_metrics, "pv_rmse_kw")),
        )
    ]
    html = f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><title>Rapport iDER — {run_id}</title>
<style>body{{font-family:Arial,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem}}
table{{border-collapse:collapse}}td,th{{border:1px solid #ccc;padding:.5rem 1rem;text-align:left}}
.label{{font-weight:bold;color:#8b1e1e}}</style></head>
<body><h1>iDER AI Orchestrator — Scénario de pointe 19 h</h1>
<p class="label">{kpis.label} — Démonstration synthétique, sans données STEG réelles.</p>
<p>Exécution: {run_id}</p><h2>Indicateurs métier</h2><table>{metrics_rows}</table>
<h2>Qualité des prévisions</h2><ul>{''.join(metric_lines)}</ul>
<h2>Charge avant / après</h2>{graph_html}</body></html>"""
    (output_dir / "report.html").write_text(html, encoding="utf-8")


def _resolve_params(params: ScenarioParams | dict[str, Any]) -> ScenarioParams:
    """Complète un dictionnaire partiel avec les valeurs du YAML puis le valide."""
    if isinstance(params, ScenarioParams):
        return params
    if not isinstance(params, dict):
        raise TypeError("params doit être un ScenarioParams ou un dictionnaire")
    scenario_name = params.get("scenario_name", "peak_19h")
    if not isinstance(scenario_name, str):
        raise ValueError("scenario_name doit être une chaîne")
    defaults = ScenarioParams.from_config(load_config(scenario_name))
    allowed = {field.name for field in fields(ScenarioParams)}
    unknown = set(params).difference(allowed)
    if unknown:
        raise ValueError(f"Paramètres inconnus: {', '.join(sorted(unknown))}")
    return replace(defaults, **params)


def _config_for_params(params: ScenarioParams) -> dict[str, Any]:
    """Applique les paramètres au YAML en gardant les hypothèses dans la configuration."""
    config = deepcopy(load_config(params.scenario_name))
    scenario = config["scenario"]
    simulation = config["simulation"]
    grid = config["grid"]
    devices = config["devices"]
    business = config["business"]
    reference_households = int(simulation["reference_households"])
    household_ratio = params.households / reference_households

    scenario["households"] = params.households
    scenario["random_seed"] = params.seed
    scenario["peak_hour"] = params.peak_hour
    scenario["season"] = params.season
    scenario["outdoor_temperature_c"] = params.outdoor_temperature_c
    simulation["base_load_kw"] *= household_ratio
    simulation["evening_peak_kw"] = params.peak_demand_kw * household_ratio
    simulation["pv_capacity_kw"] = params.pv_capacity_kwp
    simulation["hvac_controllable_share"] = params.hvac_controllable_share

    weather_model = simulation["hvac_weather_model"]
    if params.season == "summer":
        weather_delta = (
            params.outdoor_temperature_c
            - float(weather_model["summer_reference_temperature_c"])
        )
        weather_multiplier = 1.0 + weather_delta * float(
            weather_model["summer_load_change_per_c"]
        )
    else:
        weather_delta = (
            float(weather_model["winter_reference_temperature_c"])
            - params.outdoor_temperature_c
        )
        weather_multiplier = 1.0 + weather_delta * float(
            weather_model["winter_load_change_per_c"]
        )
    simulation["hvac_weather_multiplier"] = min(
        float(weather_model["maximum_load_multiplier"]),
        max(float(weather_model["minimum_load_multiplier"]), weather_multiplier),
    )

    grid["transformer_capacity_kva"] = params.transformer_capacity_kva
    grid["reference_load_kw"] *= household_ratio
    pv = devices["pv"]
    pv["p_max_kw_each"] = params.pv_capacity_kwp / int(pv["count"])
    bess = devices["bess"]
    bess.update(
        {
            "p_max_kw": params.bess_power_kw,
            "capacity_kwh": params.bess_capacity_kwh,
            "soc_min": params.bess_soc_min,
            "soc_max": params.bess_soc_max,
            "initial_soc": params.bess_initial_soc,
            "round_trip_efficiency": params.bess_round_trip_efficiency,
        }
    )
    ev = devices["ev"]
    ev["count"] = params.ev_count
    ev["charger_p_max_kw_each"] = params.ev_charger_power_kw
    hvac = devices["hvac"]
    hvac["count"] = max(1, round(int(hvac["count"]) * household_ratio))
    hvac["max_reduction_fraction"] = params.hvac_max_reduction_fraction
    hvac["max_duration_minutes"] = params.hvac_max_duration_minutes
    hvac["controllable_share"] = params.hvac_controllable_share
    business.update(
        {
            "energy_tariff_dt_per_kwh": params.energy_tariff_dt_per_kwh,
            "monthly_peak_premium_dt_per_kw": params.monthly_peak_premium_dt_per_kw,
            "peak_plant_avoided_dt_per_kwh": params.peak_plant_avoided_dt_per_kwh,
            "bess_capex_dt_per_kwh": params.bess_capex_dt_per_kwh,
            "software_capex_dt": params.software_capex_dt,
            "integration_capex_dt": params.integration_capex_dt,
            "grid_emissions_kg_per_kwh": params.grid_emissions_kg_per_kwh,
        }
    )
    config["forecast"].update(
        {
            "source": params.forecast_source,
            "train_days": params.forecast_train_days,
            "test_days": params.forecast_test_days,
            "estimators": params.forecast_estimators,
        }
    )
    return config


def run_scenario(
    params: ScenarioParams | dict[str, Any],
    *,
    persist: bool = False,
) -> ScenarioResult:
    """Calcule un scénario sans sortie externe, sauf demande explicite de persistance."""
    resolved_params = _resolve_params(params)
    config = _config_for_params(resolved_params)
    database_url = (
        config["database"]["url"] if persist else "sqlite:///:memory:"
    )
    session_factory = create_database(database_url)
    signer = SetpointSigner.for_demo()
    master = MasterDERMS(config, session_factory, signer=signer)

    with session_factory() as session:
        previous_event_id = session.scalar(select(func.max(EventRecord.id))) or 0

    master.load_agents()
    forecast = master.forecast_horizon(24)
    optimization = master.optimize_flexibility()

    scenario_config = config["scenario"]
    simulation_config = config["simulation"]
    profiles = generate_daily_profiles(
        seed=int(scenario_config["random_seed"]),
        step_minutes=int(scenario_config["step_minutes"]),
        base_load_kw=float(simulation_config["base_load_kw"]),
        evening_peak_kw=float(simulation_config["evening_peak_kw"]),
        pv_capacity_kw=float(simulation_config["pv_capacity_kw"]),
        peak_hour=float(scenario_config["peak_hour"]),
    )
    step_hours = int(scenario_config["step_minutes"]) / 60.0
    dispatched: list[list[Any]] = []
    for index in range(len(forecast)):
        dispatched.append(master.dispatch_setpoints(index))

    rows: list[dict[str, Any]] = []
    for index, row in forecast.iterrows():
        states = dispatched[index]
        state_by_type = {state.device_type: state for state in states}
        timestamp = pd.Timestamp(row["ts"]).to_pydatetime()
        profile_index = (
            timestamp.hour * 60 + timestamp.minute
        ) // int(scenario_config["step_minutes"])
        profile = profiles.iloc[profile_index % len(profiles)]
        base_load_kw = float(profile["base_load_kw"])
        pv_generation_kw = -state_by_type["pv"].p_kw
        ev_load_kw = float(master._ev_load_kw[index])
        hvac_load_kw = float(master._hvac_load_kw[index])
        before_kw = base_load_kw + ev_load_kw + hvac_load_kw - pv_generation_kw
        grid = master.verify_and_log(
            states,
            base_load_kw=base_load_kw,
            ts=timestamp,
            predicted_net_load_kw=float(optimization.net_load_after_kw[index]),
        )
        hvac_state = state_by_type.get("hvac")
        rows.append(
            {
                "ts": timestamp,
                "base_load_kw": base_load_kw,
                "load_forecast_kw": float(row["load_forecast_kw"]),
                "pv_forecast_kw": float(row["pv_forecast_kw"]),
                "peak_before_kw": before_kw,
                "peak_after_kw": grid.total_kw,
                "pv_kw": pv_generation_kw,
                "bess_kw": state_by_type["bess"].p_kw,
                "bess_soc": state_by_type["bess"].soc,
                "bess_charge_pv_kw": float(optimization.bess_charge_pv_kw[index]),
                "bess_charge_grid_kw": float(optimization.bess_charge_grid_kw[index]),
                "ev_kw": state_by_type["ev"].p_kw,
                "ev_baseline_kw": ev_load_kw,
                "hvac_baseline_kw": hvac_load_kw,
                "hvac_kw": hvac_state.p_kw if hvac_state is not None else 0.0,
                "voltage_pu": grid.voltage_pu,
                "freq_hz": grid.freq_hz,
                "transformer_load_pct": grid.transformer_load_pct,
            }
        )

    results = pd.DataFrame(rows)
    hvac_energy_saved = float(
        np.maximum(
            0.0,
            master._hvac_load_kw - results["hvac_kw"].to_numpy(dtype=float),
        ).sum()
        * step_hours
    )
    # Le SOC revient à son niveau initial : l'écart charge - décharge est une perte.
    battery_loss = max(
        0.0, float(results["bess_kw"].to_numpy(dtype=float).sum() * step_hours)
    )
    kpis = calculate_business_kpis(
        peak_before_kw=float(results["peak_before_kw"].max()),
        peak_after_kw=float(results["peak_after_kw"].max()),
        hvac_energy_saved_kwh_per_day=hvac_energy_saved,
        bess_capacity_kwh=float(config["devices"]["bess"]["capacity_kwh"]),
        config=config["business"],
        battery_loss_kwh_per_day=battery_loss,
    )
    run_id = str(uuid.uuid4())
    if master.forecast_engine is None or master.forecast_engine.metrics is None:
        raise RuntimeError("Les métriques du prévisionneur sont indisponibles")
    forecast_metrics = master.forecast_engine.metrics
    with session_factory() as session:
        events = tuple(
            ScenarioEvent(record.ts, record.level, record.message)
            for record in session.scalars(
                select(EventRecord)
                .where(EventRecord.id > previous_event_id)
                .order_by(EventRecord.id)
            ).all()
        )

    if persist:
        with session_factory() as session:
            session.add_all(
                KPIRecord(run_id=run_id, name=name, value=float(value))
                for name, value in (
                    ("peak_before_kw", kpis.peak_before_kw),
                    ("peak_after_kw", kpis.peak_after_kw),
                    ("peak_shaved_kw", kpis.peak_shaved_kw),
                    ("monthly_savings_dt", kpis.monthly_savings_dt),
                    ("roi_years", kpis.roi_years),
                    ("avoided_grid_capex_dt", kpis.avoided_grid_capex_dt),
                    ("avoided_co2_tonnes_per_year", kpis.avoided_co2_tonnes_per_year),
                )
            )
            session.commit()
        _save_outputs(
            PROJECT_ROOT / "outputs",
            results,
            kpis,
            forecast_metrics,
            run_id,
        )
    return ScenarioResult(
        params=resolved_params,
        timeseries=results,
        kpis=kpis,
        events=events,
        forecast_metrics=forecast_metrics,
        run_id=run_id,
    )


def main() -> None:
    """Point d'entrée de la commande ``python orchestrator.py``."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="iDER AI Orchestrator — simulation synthétique")
    parser.add_argument("--scenario", default="peak_19h", help="Nom de scénario dans config/")
    arguments = parser.parse_args()
    result = run_scenario(
        default_params(load_config(arguments.scenario)),
        persist=True,
    )
    print("Étapes effectuées : load_agents(), forecast_horizon(24), "
          "optimize_flexibility(), dispatch_setpoints(), verify_and_log().")
    print(f"\n{result.kpis.label}")
    for label, value in (
        ("Pic avant (kW)", result.kpis.peak_before_kw),
        ("Pic après (kW)", result.kpis.peak_after_kw),
        ("Puissance écrêtée (kW)", result.kpis.peak_shaved_kw),
        ("Économie mensuelle (DT)", result.kpis.monthly_savings_dt),
        ("ROI (années)", result.kpis.roi_years),
        ("CAPEX réseau reporté (%)", result.kpis.avoided_grid_capex_percent),
    ):
        print(f"{label:38} {value:14.2f}")
    print(f"Rapport: {PROJECT_ROOT / 'outputs' / 'report.html'}")
    print(f"CSV: {PROJECT_ROOT / 'outputs' / 'peak_19h_timeseries.csv'}")


if __name__ == "__main__":
    main()
