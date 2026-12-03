"""Configuration, calculs mis en cache et état partagé du tableau de bord."""

from __future__ import annotations

import json
from dataclasses import asdict, replace

import pandas as pd
import streamlit as st
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ider.db import SavedScenario, create_database
from orchestrator import (
    ScenarioParams,
    ScenarioResult,
    default_params,
    load_config,
    run_scenario,
)

CONFIG = load_config("peak_19h")
LABEL = CONFIG["scenario"]["data_label"]
PARAMETER_FIELDS = (
    "households",
    "transformer_capacity_kva",
    "peak_demand_kw",
    "peak_hour",
    "pv_capacity_kwp",
    "bess_power_kw",
    "bess_capacity_kwh",
    "bess_soc_min",
    "bess_soc_max",
    "bess_initial_soc",
    "bess_round_trip_efficiency",
    "ev_count",
    "ev_charger_power_kw",
    "hvac_controllable_share",
    "hvac_max_reduction_fraction",
    "hvac_max_duration_minutes",
    "outdoor_temperature_c",
    "season",
    "forecast_source",
    "energy_tariff_dt_per_kwh",
    "monthly_peak_premium_dt_per_kw",
    "peak_plant_avoided_dt_per_kwh",
    "bess_capex_dt_per_kwh",
    "software_capex_dt",
    "integration_capex_dt",
    "grid_emissions_kg_per_kwh",
    "seed",
)


@st.cache_resource
def get_session_factory() -> sessionmaker[Session]:
    """Crée une fabrique de sessions partagée entre les reruns Streamlit."""
    return create_database(CONFIG["database"]["url"])


@st.cache_data(max_entries=32, show_spinner=False)
def run_cached_scenario(params: ScenarioParams) -> ScenarioResult:
    """Réutilise le résultat complet pour des paramètres déjà calculés."""
    return run_scenario(params)


@st.cache_data(max_entries=12, show_spinner=False)
def run_sensitivity_sweep(
    params: ScenarioParams,
    parameter: str,
    values: tuple[float, ...],
) -> pd.DataFrame:
    """Relance réellement le moteur pour chaque point d'une analyse de sensibilité."""
    if parameter not in {
        "bess_capacity_kwh",
        "ev_count",
        "monthly_peak_premium_dt_per_kw",
        "bess_capex_dt_per_kwh",
    }:
        raise ValueError(f"Paramètre de sensibilité non pris en charge: {parameter}")
    rows = []
    for value in values:
        typed_value: int | float = int(round(value)) if parameter == "ev_count" else value
        point = run_scenario(replace(params, **{parameter: typed_value}))
        rows.append(
            {
                parameter: typed_value,
                "peak_shaved_kw": point.kpis.peak_shaved_kw,
                "monthly_savings_dt": point.kpis.monthly_savings_dt,
                "roi_years": point.kpis.roi_years,
            }
        )
    return pd.DataFrame(rows)


def params_for_preset(name: str) -> ScenarioParams:
    """Construit un preset validé à partir du YAML et des valeurs de référence."""
    presets = CONFIG.get("presets", {})
    if name not in presets:
        raise ValueError(f"Preset inconnu: {name}")
    defaults = ScenarioParams.from_config(CONFIG)
    return replace(defaults, **presets[name])


def save_named_scenario(
    factory: sessionmaker[Session],
    name: str,
    params: ScenarioParams,
) -> None:
    """Enregistre en SQLite un nom unique et ses paramètres simulés."""
    normalized_name = name.strip()
    if not normalized_name or len(normalized_name) > 100:
        raise ValueError("Le nom doit contenir entre 1 et 100 caractères")
    with factory() as session:
        existing = session.scalar(
            select(SavedScenario).where(SavedScenario.name == normalized_name)
        )
        if existing is not None:
            raise ValueError(f"Un scénario nommé « {normalized_name} » existe déjà")
        session.add(
            SavedScenario(
                name=normalized_name,
                params_json=json.dumps(asdict(params), ensure_ascii=False, sort_keys=True),
            )
        )
        session.commit()


def load_saved_scenarios(factory: sessionmaker[Session]) -> list[tuple[str, str]]:
    """Retourne les scénarios enregistrés, triés par nom."""
    with factory() as session:
        records = session.scalars(
            select(SavedScenario).order_by(SavedScenario.name)
        ).all()
        return [(record.name, record.params_json) for record in records]


def _set_widget_values(params: ScenarioParams) -> None:
    """Copie les paramètres dans les clés de widgets de la page Paramètres."""
    for field in PARAMETER_FIELDS:
        st.session_state[f"param_{field}"] = getattr(params, field)


def apply_selected_preset() -> None:
    """Charge dans les widgets tous les paramètres d'un preset YAML."""
    name = st.session_state["scenario_preset"]
    _set_widget_values(params_for_preset(name))


def reset_widgets() -> None:
    """Restaure les valeurs YAML et leur résultat calculé."""
    st.session_state["scenario_preset"] = next(iter(CONFIG["presets"]))
    defaults = default_params(CONFIG)
    _set_widget_values(defaults)
    st.session_state["scenario_params"] = defaults
    st.session_state["current_scenario_result"] = run_cached_scenario(defaults)
    st.session_state["scenario_feedback"] = "Valeurs YAML restaurées et recalculées."


def candidate_from_widgets(base: ScenarioParams) -> ScenarioParams:
    """Construit et valide la configuration éditée dans les widgets."""
    return replace(
        base,
        **{
            field: st.session_state[f"param_{field}"]
            for field in PARAMETER_FIELDS
        },
    )


def ensure_state() -> tuple[ScenarioParams, ScenarioResult]:
    """Initialise l'état partagé et retourne l'unique résultat courant."""
    state = st.session_state
    state.setdefault("scenario_params", default_params(CONFIG))
    params = state["scenario_params"]
    # Réécrire les clés évite que Streamlit les efface quand la page change.
    for field in PARAMETER_FIELDS:
        key = f"param_{field}"
        state[key] = state.get(key, getattr(params, field))
    state["scenario_preset"] = state.get("scenario_preset", next(iter(CONFIG["presets"])))
    if "current_scenario_result" not in state:
        with st.spinner("Calcul initial du scénario simulé…"):
            state["current_scenario_result"] = run_cached_scenario(params)
    return params, state["current_scenario_result"]
