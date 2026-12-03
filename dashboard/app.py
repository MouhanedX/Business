"""Tableau de bord Streamlit de démonstration iDER."""

from __future__ import annotations

import json
from io import BytesIO
from dataclasses import asdict, replace

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from PIL import Image, ImageDraw, ImageFont
from plotly.subplots import make_subplots
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ider.business import BusinessKPIs, calculate_business_model_revenue
from ider.db import SavedScenario, create_database
from ider.forecasting import ForecastMetrics
from ider.optimizer import optimize_peak_shaving
from orchestrator import (
    ScenarioParams,
    ScenarioResult,
    load_config,
    run_scenario,
)

SCENARIO = "peak_19h"
CONFIG = load_config(SCENARIO)
LABEL = CONFIG["scenario"]["data_label"]
# Les tons d'action sont assombris pour garder le texte blanc conforme au contraste WCAG AA.
UI_COLORS = {
    "primary": "#1E6FD9",
    "primary_hover": "#176DBF",
    "action": "#167A51",
    "action_hover": "#155F41",
    "disabled_background": "#3A4455",
    "disabled_text": "#AAB4C3",
    "focus": "#6FA8FF",
    "reset_hover": "#1B3555",
    "text": "#F5F7FA",
    "background": "#0E1117",
    "surface": "#1B2433",
}
SIDEBAR_FIELDS = (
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
    if parameter not in {"bess_capacity_kwh", "ev_count", "energy_tariff_dt_per_kwh"}:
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


def _set_sidebar_values(params: ScenarioParams) -> None:
    """Copie les paramètres dans les clés de widgets de la sidebar."""
    for field in SIDEBAR_FIELDS:
        st.session_state[f"sidebar_{field}"] = getattr(params, field)


def _apply_selected_preset() -> None:
    """Charge dans les widgets tous les paramètres d'un preset YAML."""
    name = st.session_state["scenario_preset"]
    _set_sidebar_values(params_for_preset(name))


def _reset_sidebar_values() -> None:
    """Restaure les valeurs YAML et leur résultat calculé."""
    defaults = ScenarioParams.from_config(CONFIG)
    _set_sidebar_values(defaults)
    st.session_state["scenario_params"] = defaults
    st.session_state["current_scenario_result"] = run_cached_scenario(defaults)
    st.session_state["scenario_feedback"] = "Valeurs YAML restaurées et recalculées."


def _candidate_from_sidebar(base: ScenarioParams) -> ScenarioParams:
    """Construit et valide la configuration éditée dans les widgets."""
    return replace(
        base,
        **{
            field: st.session_state[f"sidebar_{field}"]
            for field in SIDEBAR_FIELDS
        },
    )


def render_parameter_sidebar() -> tuple[ScenarioParams, ScenarioResult]:
    """Affiche les paramètres globaux et retourne l'unique résultat courant."""
    defaults = ScenarioParams.from_config(CONFIG)
    st.session_state.setdefault("scenario_params", defaults)
    for field in SIDEBAR_FIELDS:
        st.session_state.setdefault(
            f"sidebar_{field}",
            getattr(st.session_state["scenario_params"], field),
        )
    preset_names = list(CONFIG.get("presets", {}))
    if not preset_names:
        raise ValueError("Aucun preset n'est défini dans le YAML")
    st.session_state.setdefault("scenario_preset", preset_names[0])

    if "current_scenario_result" not in st.session_state:
        with st.spinner("Calcul initial du scénario simulé…"):
            st.session_state["current_scenario_result"] = run_cached_scenario(
                st.session_state["scenario_params"]
            )

    with st.sidebar:
        st.header("Paramètres du scénario")
        st.caption(LABEL)
        st.selectbox(
            "Preset de cas d'étude",
            preset_names,
            key="scenario_preset",
            on_change=_apply_selected_preset,
        )

        with st.expander("Réseau", expanded=True):
            st.number_input(
                "Nombre de foyers", min_value=1, max_value=10000, step=10,
                key="sidebar_households",
            )
            st.number_input(
                "Transformateur (kVA)", min_value=1.0, max_value=100000.0, step=50.0,
                key="sidebar_transformer_capacity_kva",
            )
            st.number_input(
                "Surcroît de demande au pic (kW)", min_value=0.0, max_value=10000.0, step=25.0,
                key="sidebar_peak_demand_kw",
            )
            st.slider("Heure du pic", 0, 23, step=1, key="sidebar_peak_hour")

        with st.expander("PV"):
            st.number_input(
                "Puissance photovoltaïque (kWp)", min_value=0.0, max_value=20000.0, step=10.0,
                key="sidebar_pv_capacity_kwp",
            )

        with st.expander("Batterie BESS"):
            st.number_input(
                "Puissance BESS (kW)", min_value=0.0, max_value=20000.0, step=10.0,
                key="sidebar_bess_power_kw",
            )
            st.number_input(
                "Capacité BESS (kWh)", min_value=0.0, max_value=100000.0, step=50.0,
                key="sidebar_bess_capacity_kwh",
            )
            st.slider("SOC minimum", 0.0, 1.0, step=0.01, key="sidebar_bess_soc_min")
            st.slider("SOC maximum", 0.0, 1.0, step=0.01, key="sidebar_bess_soc_max")
            st.slider("SOC initial", 0.0, 1.0, step=0.01, key="sidebar_bess_initial_soc")
            st.slider(
                "Rendement aller-retour", 0.01, 1.0, step=0.01,
                key="sidebar_bess_round_trip_efficiency",
            )

        with st.expander("Véhicules électriques"):
            st.number_input(
                "Nombre d'EV", min_value=0, max_value=10000, step=10,
                key="sidebar_ev_count",
            )
            st.number_input(
                "Puissance de recharge par EV (kW)", min_value=0.0, max_value=100.0, step=0.1,
                key="sidebar_ev_charger_power_kw",
            )

        with st.expander("HVAC et météo"):
            st.slider(
                "Part HVAC pilotable", 0.0, 1.0, step=0.01,
                key="sidebar_hvac_controllable_share",
            )
            st.slider(
                "Réduction HVAC maximale", 0.0, 1.0, step=0.01,
                key="sidebar_hvac_max_reduction_fraction",
            )
            st.number_input(
                "Température extérieure (°C)", min_value=-50.0, max_value=60.0, step=1.0,
                key="sidebar_outdoor_temperature_c",
            )

        with st.expander("Économie"):
            st.number_input(
                "Tarif énergie (DT/kWh)", min_value=0.0, max_value=10.0, step=0.01,
                key="sidebar_energy_tariff_dt_per_kwh",
            )
            st.number_input(
                "Prime de pointe (DT/kW/mois)", min_value=0.0, max_value=1000.0, step=0.1,
                key="sidebar_monthly_peak_premium_dt_per_kw",
            )
            st.number_input(
                "Coût centrale évité (DT/kWh)", min_value=0.0, max_value=10.0, step=0.01,
                key="sidebar_peak_plant_avoided_dt_per_kwh",
            )
            st.number_input(
                "CAPEX BESS (DT/kWh)", min_value=0.0, max_value=10000.0, step=1.0,
                key="sidebar_bess_capex_dt_per_kwh",
            )
            st.number_input(
                "CAPEX logiciel (DT)", min_value=0.0, max_value=100000000.0, step=1000.0,
                key="sidebar_software_capex_dt",
            )
            st.number_input(
                "CAPEX intégration (DT)", min_value=0.0, max_value=100000000.0, step=1000.0,
                key="sidebar_integration_capex_dt",
            )
            st.number_input(
                "Facteur CO₂ (kg/kWh)", min_value=0.0, max_value=10.0, step=0.01,
                key="sidebar_grid_emissions_kg_per_kwh",
            )

        with st.expander("Scénario"):
            st.selectbox(
                "Saison",
                ["summer", "winter"],
                format_func=lambda value: "Été" if value == "summer" else "Hiver",
                key="sidebar_season",
            )
            st.number_input(
                "Seed aléatoire", min_value=0, max_value=2147483647, step=1,
                key="sidebar_seed",
            )
            st.selectbox(
                "Source de prévision",
                ["synthetic", "public"],
                format_func=lambda value: (
                    "Synthétique (simulation)"
                    if value == "synthetic"
                    else "Modèles publics entraînés (UCI / PVGIS)"
                ),
                key="sidebar_forecast_source",
            )

        try:
            candidate = _candidate_from_sidebar(st.session_state["scenario_params"])
            candidate_error = None
        except (TypeError, ValueError) as error:
            candidate = None
            candidate_error = str(error)
        if candidate_error:
            st.error(f"Paramètres invalides : {candidate_error}")
        elif candidate != st.session_state["scenario_params"]:
            st.warning("Modifications en attente — cliquez sur Appliquer.")

        apply_col, reset_col = st.columns(2)
        if apply_col.button(
            "Appliquer",
            type="primary",
            disabled=candidate is None,
            key="apply_scenario",
        ):
            try:
                with st.spinner("Recalcul du scénario…"):
                    result = run_cached_scenario(candidate)
            except (FileNotFoundError, RuntimeError, ValueError) as error:
                st.error(f"Impossible d'appliquer les paramètres : {error}")
            else:
                st.session_state["scenario_params"] = candidate
                st.session_state["current_scenario_result"] = result
                st.session_state["scenario_feedback"] = "Paramètres appliqués."
                st.rerun()
        reset_col.button(
            "Réinitialiser",
            on_click=_reset_sidebar_values,
            key="reset_scenario",
        )

        st.text_input("Nom du scénario à enregistrer", key="saved_scenario_name")
        if st.button("Enregistrer ce scénario", disabled=candidate is None):
            try:
                save_named_scenario(get_session_factory(), st.session_state["saved_scenario_name"], candidate)
            except ValueError as error:
                st.error(str(error))
            else:
                st.session_state["saved_scenarios"] = dict(
                    st.session_state.get("saved_scenarios", {}),
                    **{st.session_state["saved_scenario_name"].strip(): asdict(candidate)},
                )
                st.session_state["scenario_feedback"] = "Scénario enregistré dans SQLite."
                st.rerun()

        saved = load_saved_scenarios(get_session_factory())
        if saved:
            saved_by_name = dict(saved)
            selected_comparisons = st.multiselect(
                "Scénarios enregistrés à comparer",
                list(saved_by_name),
                key="compare_scenario_names",
            )
            if st.button(
                "Comparer avec les scénarios enregistrés",
                disabled=not selected_comparisons,
            ):
                try:
                    with st.spinner("Calcul des scénarios de comparaison…"):
                        comparisons = {
                            name: run_cached_scenario(
                                ScenarioParams(**json.loads(saved_by_name[name]))
                            )
                            for name in selected_comparisons
                        }
                except (FileNotFoundError, TypeError, ValueError, RuntimeError) as error:
                    st.error(f"Comparaison impossible : {error}")
                else:
                    st.session_state["comparison_scenario_results"] = comparisons
                    st.session_state["scenario_feedback"] = (
                        f"{len(comparisons)} scénario(s) prêt(s) à comparer."
                    )
                    st.rerun()
        else:
            st.info("Enregistrez un scénario pour activer la comparaison.")

        comparison_results = st.session_state.get("comparison_scenario_results", {})
        for name, comparison_result in comparison_results.items():
            st.metric(
                f"Pic après — {name}",
                f"{comparison_result.kpis.peak_after_kw:,.1f} kW",
            )

        feedback = st.session_state.pop("scenario_feedback", None)
        if feedback:
            st.success(feedback)

        current_result = st.session_state["current_scenario_result"]
        current_frame = current_result.timeseries
        st.download_button(
            "Exporter CSV",
            data=current_frame.to_csv(index=False).encode("utf-8"),
            file_name="ider_scenario_courant.csv",
            mime="text/csv",
        )
        current_figure = timeseries_figure(current_frame, "Comparer les deux")
        st.download_button(
            "Exporter HTML",
            data=current_figure.to_html(full_html=True, include_plotlyjs=True).encode("utf-8"),
            file_name="ider_scenario_courant.html",
            mime="text/html",
        )
        st.download_button(
            "Exporter PNG",
            data=timeseries_png(current_frame),
            file_name="ider_scenario_courant.png",
            mime="image/png",
        )

    return (
        st.session_state["scenario_params"],
        st.session_state["current_scenario_result"],
    )


def apply_flexibility_controls(
    frame: pd.DataFrame,
    *,
    bess_capacity_kwh: float,
    ev_count: int,
) -> pd.DataFrame:
    """Relance l'optimisation et recalcule les courbes physiques du scénario."""
    required = {
        "ts",
        "base_load_kw",
        "pv_kw",
        "ev_baseline_kw",
        "hvac_baseline_kw",
    }
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(
            "La série doit contenir "
            + ", ".join(sorted(missing))
            + "; relancez une simulation pour régénérer le CSV."
        )
    if bess_capacity_kwh <= 0 or ev_count < 0:
        raise ValueError("La capacité BESS doit être positive et le nombre d'EV non négatif")

    step_hours = float(CONFIG["scenario"]["step_minutes"]) / 60.0
    step_minutes = int(CONFIG["scenario"]["step_minutes"])
    device_config = CONFIG["devices"]
    bess_config = device_config["bess"]
    ev_config = device_config["ev"]
    ev_ratio = ev_count / max(1, int(ev_config["count"]))
    ev_baseline = frame["ev_baseline_kw"].to_numpy(dtype=float) * ev_ratio
    ev_max_kw = ev_count * float(ev_config["charger_p_max_kw_each"])
    hours = pd.to_datetime(frame["ts"]).dt.hour.to_numpy()
    ev_flexible_window = (hours >= 22) | (hours < 7)
    ev_flex = np.where(
        ev_flexible_window,
        np.maximum(0.0, ev_max_kw - ev_baseline),
        0.0,
    )
    hvac_baseline = frame["hvac_baseline_kw"].to_numpy(dtype=float)
    result = optimize_peak_shaving(
        frame["base_load_kw"].to_numpy(dtype=float),
        frame["pv_kw"].to_numpy(dtype=float),
        bess_capacity_kwh=bess_capacity_kwh,
        bess_soc=float(bess_config["initial_soc"]),
        bess_p_max_kw=float(bess_config["p_max_kw"]),
        bess_soc_min=float(bess_config["soc_min"]),
        bess_round_trip_efficiency=float(bess_config["round_trip_efficiency"]),
        ev_load_kw=ev_baseline,
        ev_flex_kw=ev_flex,
        hvac_load_kw=hvac_baseline,
        hvac_reduction_fraction=float(device_config["hvac"]["max_reduction_fraction"]),
        hvac_max_duration_minutes=float(device_config["hvac"]["max_duration_minutes"]),
        step_hours=step_hours,
        bess_cost_weight=float(CONFIG["optimizer"]["bess_cost_weight"]),
        ev_shift_cost_weight=float(CONFIG["optimizer"]["ev_shift_cost_weight"]),
        hvac_reduction_cost_weight=float(CONFIG["optimizer"]["hvac_reduction_cost_weight"]),
        max_peak_shaving_kw=float(CONFIG["optimizer"]["max_peak_shaving_kw"]),
    )
    adjusted = frame.copy()
    adjusted["ev_baseline_kw"] = ev_baseline
    adjusted["bess_kw"] = -result.bess_discharge_kw
    adjusted["bess_soc"] = np.maximum(
        float(bess_config["soc_min"]),
        float(bess_config["initial_soc"])
        - np.cumsum(result.bess_discharge_kw)
        * step_hours
        / (np.sqrt(float(bess_config["round_trip_efficiency"])) * bess_capacity_kwh),
    )
    adjusted["ev_kw"] = (
        ev_baseline - result.ev_shift_down_kw + result.ev_shift_up_kw
    )
    adjusted["hvac_kw"] = hvac_baseline - result.hvac_reduction_kw
    adjusted["peak_before_kw"] = result.net_load_before_kw
    adjusted["peak_after_kw"] = result.net_load_after_kw

    grid_config = CONFIG["grid"]
    reference_load_kw = float(grid_config.get("reference_load_kw", 500.0))
    deviation_kw = result.net_load_after_kw - reference_load_kw
    adjusted["voltage_pu"] = float(grid_config["nominal_voltage_pu"]) - deviation_kw * float(
        grid_config.get("voltage_sensitivity_per_kw", 0.000025)
    )
    adjusted["freq_hz"] = float(grid_config["nominal_frequency_hz"]) - deviation_kw * float(
        grid_config.get("frequency_sensitivity_per_kw", 0.00008)
    )
    adjusted["transformer_load_pct"] = (
        np.abs(result.net_load_after_kw)
        / float(grid_config["power_factor"])
        / float(grid_config["transformer_capacity_kva"])
        * 100.0
    )
    adjusted.attrs["optimization_success"] = result.success
    adjusted.attrs["step_minutes"] = step_minutes
    return adjusted


def show_kpis(kpis: BusinessKPIs) -> None:
    """Affiche les indicateurs clés avec leur provenance simulée."""
    st.caption(LABEL)
    columns = st.columns(4)
    columns[0].metric("Pic avant", f"{kpis.peak_before_kw:,.1f} kW")
    columns[1].metric("Pic après", f"{kpis.peak_after_kw:,.1f} kW")
    columns[2].metric("Écrêtement", f"{kpis.peak_shaved_kw:,.1f} kW")
    columns[3].metric("Économie mensuelle", f"{kpis.monthly_savings_dt:,.0f} DT")


def timeseries_figure(
    frame: pd.DataFrame,
    highlighted: str | None = None,
    current_step: int | None = None,
    transformer_limit_kw: float | None = None,
) -> go.Figure:
    """Construit les courbes du scénario et filtre réellement le mode choisi."""
    figure = make_subplots(
        rows=5,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.06,
        subplot_titles=(
            "Charge totale — sans / avec iDER",
            "SOC de la batterie",
            "Recharge des véhicules électriques",
            "Puissance HVAC",
            "Tension réseau",
        ),
    )
    if highlighted in (None, "Comparer les deux", "Sans iDER"):
        figure.add_trace(
            go.Scatter(
                x=frame["ts"],
                y=frame["peak_before_kw"],
                name="Sans iDER",
                line={"color": "#c43c39", "width": 2, "dash": "dash"},
            ),
            row=1,
            col=1,
        )
    if highlighted in (None, "Comparer les deux", "Avec iDER"):
        figure.add_trace(
            go.Scatter(
                x=frame["ts"],
                y=frame["peak_after_kw"],
                name="Avec iDER",
                line={"color": "#218c74", "width": 2},
            ),
            row=1,
            col=1,
        )
    if transformer_limit_kw is not None:
        figure.add_hline(
            y=transformer_limit_kw,
            row=1,
            col=1,
            line={"color": "#e67e22", "dash": "dot", "width": 2},
            annotation_text=f"Limite transformateur {transformer_limit_kw:.0f} kW",
            annotation_position="top left",
        )
    for row, column, label, color in (
        (2, "bess_soc", "SOC BESS", "#7451a6"),
        (3, "ev_kw", "Puissance EV (kW)", "#2878b5"),
        (4, "hvac_kw", "Puissance HVAC (kW)", "#db8b22"),
        (5, "voltage_pu", "Tension (pu)", "#3b8f5a"),
    ):
        figure.add_trace(
            go.Scatter(x=frame["ts"], y=frame[column], name=label, line={"color": color}),
            row=row,
            col=1,
        )
    if current_step is not None:
        if not 0 <= current_step < len(frame):
            raise IndexError("current_step hors de la série temporelle")
        selected = frame.iloc[current_step]
        marker_specs = (
            (1, "peak_after_kw"),
            (2, "bess_soc"),
            (3, "ev_kw"),
            (4, "hvac_kw"),
            (5, "voltage_pu"),
        )
        for row, column in marker_specs:
            figure.add_trace(
                go.Scatter(
                    x=[selected["ts"]],
                    y=[selected[column]],
                    mode="markers",
                    name="Pas sélectionné",
                    marker={"color": "#142b4a", "size": 10, "symbol": "diamond"},
                    showlegend=row == 1,
                ),
                row=row,
                col=1,
            )
    figure.update_yaxes(title_text="kW", row=1, col=1)
    figure.update_yaxes(title_text="SOC (%)", range=[0, 1], tickformat=".0%", row=2, col=1)
    figure.update_yaxes(title_text="kW", row=3, col=1)
    figure.update_yaxes(title_text="kW", row=4, col=1)
    figure.update_yaxes(title_text="pu", range=[0.94, 1.06], row=5, col=1)
    figure.update_xaxes(title_text="Heure", row=5, col=1)
    figure.update_layout(
        height=1000,
        title=f"Scénario 19 h — {LABEL}",
        template="plotly_white",
        legend={"orientation": "h", "y": 1.02, "x": 0},
        margin={"l": 30, "r": 30, "t": 100, "b": 35},
    )
    return figure


def timeseries_png(frame: pd.DataFrame, width: int = 1400, height: int = 1800) -> bytes:
    """Rend les cinq séries en PNG sans navigateur ni service externe."""
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    left, right = 95, width - 35
    chart_height = (height - 150) // 5
    series = (
        (
            "Charge (kW) — sans / avec iDER",
            (
                ("peak_before_kw", (196, 60, 57)),
                ("peak_after_kw", (33, 140, 116)),
            ),
        ),
        ("SOC BESS", (("bess_soc", (116, 81, 166)),)),
        ("Puissance EV (kW)", (("ev_kw", (40, 120, 181)),)),
        ("Puissance HVAC (kW)", (("hvac_kw", (219, 139, 34)),)),
        ("Tension (pu)", (("voltage_pu", (59, 143, 90)),)),
    )
    sample_indexes = np.linspace(0, len(frame) - 1, min(len(frame), 500), dtype=int)
    for chart_index, (title, columns) in enumerate(series):
        top = 60 + chart_index * chart_height
        bottom = top + chart_height - 45
        draw.text((left, top), title, fill=(35, 35, 35), font=font)
        values = np.concatenate(
            [frame[column].to_numpy(dtype=float)[sample_indexes] for column, _ in columns]
        )
        low, high = float(np.nanmin(values)), float(np.nanmax(values))
        if chart_index == 1:
            low, high = 0.0, 1.0
        elif chart_index == 4:
            low, high = 0.94, 1.06
        if high <= low:
            padding = max(abs(high) * 0.05, 1.0)
            low, high = low - padding, high + padding
        else:
            padding = (high - low) * 0.08
            low, high = low - padding, high + padding
        draw.rectangle((left, top + 22, right, bottom), outline=(190, 190, 190), width=1)
        for grid_index in range(1, 5):
            y = top + 22 + (bottom - top - 22) * grid_index / 5
            draw.line((left, y, right, y), fill=(230, 230, 230), width=1)

        for column, color in columns:
            values_for_line = frame[column].to_numpy(dtype=float)[sample_indexes]
            points = []
            for index, value in enumerate(values_for_line):
                x = left + index * (right - left) / max(1, len(values_for_line) - 1)
                y = bottom - (value - low) * (bottom - top - 22) / (high - low)
                points.append((int(x), int(y)))
            if len(points) > 1:
                draw.line(points, fill=color, width=3)
        if chart_index == 0:
            draw.text((left, bottom + 8), str(frame["ts"].iloc[0]), fill=(70, 70, 70), font=font)
            draw.text((right - 130, bottom + 8), str(frame["ts"].iloc[-1]), fill=(70, 70, 70), font=font)

    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _transformer_limit_kw(params: ScenarioParams) -> float:
    """Convertit la puissance apparente en limite active simulée."""
    return params.transformer_capacity_kva * float(CONFIG["grid"]["power_factor"])


def render_overview(
    frame: pd.DataFrame,
    kpis: BusinessKPIs,
    params: ScenarioParams,
) -> None:
    """Vue globale des indicateurs de réseau et de valeur."""
    st.header("Vue d'ensemble du réseau")
    show_kpis(kpis)
    latest = frame.iloc[-1]
    columns = st.columns(4)
    columns[0].metric("Tension", f"{latest['voltage_pu']:.3f} pu")
    columns[1].metric("Fréquence", f"{latest['freq_hz']:.2f} Hz")
    columns[2].metric("Transformateur", f"{latest['transformer_load_pct']:.1f} %")
    columns[3].metric("Puissance nette", f"{latest['peak_after_kw']:.1f} kW")
    st.plotly_chart(
        timeseries_figure(
            frame,
            "Comparer les deux",
            transformer_limit_kw=_transformer_limit_kw(params),
        ),
        use_container_width=True,
    )


@st.fragment(run_every=1)
def _render_agent_timeline(frame: pd.DataFrame, params: ScenarioParams) -> None:
    """Rend le curseur et avance automatiquement quand la lecture est active."""
    maximum = len(frame) - 1
    st.session_state.setdefault("simulation_step", 0)
    st.session_state.setdefault("simulation_slider", 0)
    if st.session_state.get("simulation_playing", False):
        next_step = (int(st.session_state.get("simulation_step", 0)) + 1) % len(frame)
        st.session_state["simulation_step"] = next_step
        st.session_state["simulation_slider"] = next_step

    play_col, step_col = st.columns(2)
    if play_col.button(
        "Pause ⏸" if st.session_state.get("simulation_playing", False) else "Lecture ▶",
        key="toggle_simulation_playback",
    ):
        st.session_state["simulation_playing"] = not st.session_state.get(
            "simulation_playing", False
        )
        st.rerun()
    if step_col.button("Étape suivante", key="next_simulation_step"):
        next_step = (int(st.session_state.get("simulation_step", 0)) + 1) % len(frame)
        st.session_state["simulation_step"] = next_step
        st.session_state["simulation_slider"] = next_step
        st.rerun()

    slider_step = st.slider(
        "Curseur de simulation",
        min_value=0,
        max_value=maximum,
        key="simulation_slider",
    )
    st.session_state["simulation_step"] = slider_step
    sample = frame.iloc[slider_step]
    st.caption(f"{sample['ts']} — {LABEL}")
    columns = st.columns(4)
    columns[0].metric("PV", f"{sample['pv_kw']:.1f} kW")
    columns[1].metric("BESS", f"{sample['bess_kw']:.1f} kW", f"SOC {sample['bess_soc']:.0%}")
    columns[2].metric("EV", f"{sample['ev_kw']:.1f} kW")
    columns[3].metric("HVAC", f"{sample['hvac_kw']:.1f} kW")
    st.dataframe(
        frame.iloc[[slider_step]][
            [
                "ts",
                "peak_before_kw",
                "peak_after_kw",
                "voltage_pu",
                "freq_hz",
                "transformer_load_pct",
            ]
        ],
        use_container_width=True,
        hide_index=True,
    )
    st.plotly_chart(
        timeseries_figure(
            frame,
            "Comparer les deux",
            current_step=slider_step,
            transformer_limit_kw=_transformer_limit_kw(params),
        ),
        use_container_width=True,
    )


def render_agents(frame: pd.DataFrame, params: ScenarioParams) -> None:
    """Vue instantanée des ressources avec navigation par pas de temps."""
    st.header("Agents DER en temps réel")
    _render_agent_timeline(frame, params)


def render_peak_scenario(frame: pd.DataFrame, params: ScenarioParams) -> None:
    """Courbes superposées, comparaison et export CSV/PNG."""
    st.header("Scénario de pointe 19 h")
    highlight = st.radio(
        "Courbes de charge",
        ["Comparer les deux", "Sans iDER", "Avec iDER"],
        horizontal=True,
        help="Le mode choisi filtre les courbes de charge affichées.",
    )
    figure = timeseries_figure(
        frame,
        highlight,
        transformer_limit_kw=_transformer_limit_kw(params),
    )
    st.plotly_chart(figure, use_container_width=True)
    st.download_button(
        "Exporter les données CSV",
        data=frame.to_csv(index=False).encode("utf-8"),
        file_name="ider_peak_19h.csv",
        mime="text/csv",
    )
    st.download_button(
        "Télécharger le graphique HTML",
        data=figure.to_html(full_html=True, include_plotlyjs=True).encode("utf-8"),
        file_name="ider_peak_19h.html",
        mime="text/html",
    )
    if st.button("Préparer l’export PNG"):
        st.session_state["ider_png"] = timeseries_png(frame)
    if "ider_png" in st.session_state:
        st.download_button(
            "Télécharger le graphique PNG",
            data=st.session_state["ider_png"],
            file_name="ider_peak_19h.png",
            mime="image/png",
        )


def render_business(
    frame: pd.DataFrame,
    kpis: BusinessKPIs,
    params: ScenarioParams,
    forecast_metrics: ForecastMetrics,
) -> None:
    """Affiche les indicateurs métier du résultat actif."""
    st.header("Valeur métier")
    show_kpis(kpis)
    columns = st.columns(4)
    columns[0].metric("ROI", f"{kpis.roi_years:.2f} ans")
    columns[1].metric("CAPEX total", f"{kpis.total_capex_dt:,.0f} DT")
    columns[2].metric(
        "CAPEX réseau reporté",
        f"{kpis.avoided_grid_capex_dt:,.0f} DT ({kpis.avoided_grid_capex_percent:.0f} %)",
    )
    columns[3].metric("CO₂ évité", f"{kpis.avoided_co2_tonnes_per_year:.2f} t/an")
    business_models = CONFIG["business"]["business_models"]
    selected_model = st.selectbox("Modèle économique", list(business_models))
    revenue = calculate_business_model_revenue(
        monthly_savings_dt=kpis.monthly_savings_dt,
        peak_shaved_kw=kpis.peak_shaved_kw,
        config=business_models[selected_model],
    )
    model_config = business_models[selected_model]
    revenue_columns = st.columns(2)
    revenue_columns[0].metric(
        "Revenu mensuel agrégateur",
        f"{revenue.aggregator_monthly_revenue_dt:,.0f} DT",
    )
    revenue_columns[1].metric(
        "Gain mensuel prosumer",
        f"{revenue.prosumer_monthly_revenue_dt:,.0f} DT",
    )
    st.caption(
        "Hypothèses simulées — partage agrégateur "
        f"{model_config['aggregator_savings_share']:.0%}, frais fixes "
        f"{model_config['fixed_monthly_dt']:.0f} DT/mois, prime écrêtement "
        f"{model_config['peak_shaved_kw_payment_dt']:.2f} DT/kW."
    )
    st.plotly_chart(
        timeseries_figure(
            frame,
            "Comparer les deux",
            transformer_limit_kw=_transformer_limit_kw(params),
        ),
        use_container_width=True,
    )
    st.subheader("Analyse de sensibilité")
    st.caption(
        "Le balayage automatique évalue huit points par paramètre en relançant le moteur; "
        "les résultats sont mémorisés pour les mêmes paramètres."
    )
    sensitivity_specs = (
        (
            "Capacité BESS (kWh)",
            "bess_capacity_kwh",
            tuple(float(value) for value in np.linspace(
                0.0, max(1.0, params.bess_capacity_kwh * 2.0), 8
            )),
        ),
        (
            "Nombre d'EV",
            "ev_count",
            tuple(
                float(value)
                for value in np.unique(
                    np.rint(
                        np.linspace(0, max(14, params.ev_count * 2), 8)
                    ).astype(int)
                )
            ),
        ),
        (
            "Tarif énergie (DT/kWh)",
            "energy_tariff_dt_per_kwh",
            tuple(
                float(value)
                for value in np.linspace(
                    0.0, max(0.1, params.energy_tariff_dt_per_kwh * 2.0), 8
                )
            ),
        ),
    )
    if st.session_state.get("sensitivity_params") != params:
        st.session_state.pop("sensitivity_results", None)
        st.session_state.pop("sensitivity_params", None)
    if st.button("Calculer les sensibilités (8 points par paramètre)"):
        try:
            with st.spinner("Calcul des sensibilités du scénario actif…"):
                sensitivity_results = {
                    parameter: run_sensitivity_sweep(params, parameter, values)
                    for _, parameter, values in sensitivity_specs
                }
        except (FileNotFoundError, RuntimeError, ValueError) as error:
            st.error(f"Analyse de sensibilité impossible : {error}")
        else:
            st.session_state["sensitivity_params"] = params
            st.session_state["sensitivity_results"] = sensitivity_results

    sensitivity_results = st.session_state.get("sensitivity_results")
    if sensitivity_results:
        sensitivity_tabs = st.tabs([spec[0] for spec in sensitivity_specs])
        for tab, (label, parameter, _) in zip(sensitivity_tabs, sensitivity_specs):
            with tab:
                sensitivity = sensitivity_results[parameter]
                metrics = (
                    ("peak_shaved_kw", "Écrêtement (kW)"),
                    ("monthly_savings_dt", "Économie mensuelle (DT)"),
                    ("roi_years", "ROI (ans)"),
                )
                for metric, title in metrics:
                    plot = go.Figure(
                        go.Scatter(
                            x=sensitivity[parameter],
                            y=sensitivity[metric].replace([np.inf, -np.inf], np.nan),
                            mode="lines+markers",
                            line={"color": "#218c74", "width": 3},
                        )
                    )
                    plot.update_layout(
                        title=title,
                        xaxis_title=label,
                        yaxis_title=title,
                        template="plotly_white",
                        height=320,
                    )
                    st.plotly_chart(plot, use_container_width=True)
                st.dataframe(sensitivity, use_container_width=True, hide_index=True)
    else:
        st.info("Lancez l'analyse pour comparer les effets des paramètres sur ce scénario.")
    st.subheader("Qualité de prévision")
    if params.forecast_source == "public":
        st.warning(
            "Modèles publics préentraînés : UCI décrit un foyer en France et PVGIS "
            "est une estimation solaire. Les erreurs sont mises à l'échelle du site; "
            "le transfert géographique et l'écart de parc limitent leur représentativité."
        )
    else:
        st.info("Modèles de prévision entraînés sur les profils synthétiques du scénario.")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Ressource": "Charge",
                    "MAE modèle (kW)": forecast_metrics.load_mae_kw,
                    "RMSE modèle (kW)": forecast_metrics.load_rmse_kw,
                    "MAE persistance (kW)": forecast_metrics.load_persistence_mae_kw,
                    "RMSE persistance (kW)": forecast_metrics.load_persistence_rmse_kw,
                },
                {
                    "Ressource": "PV",
                    "MAE modèle (kW)": forecast_metrics.pv_mae_kw,
                    "RMSE modèle (kW)": forecast_metrics.pv_rmse_kw,
                    "MAE persistance (kW)": forecast_metrics.pv_persistence_mae_kw,
                    "RMSE persistance (kW)": forecast_metrics.pv_persistence_rmse_kw,
                },
            ]
        ),
        use_container_width=True,
        hide_index=True,
    )


def render_comparison(current_result: ScenarioResult) -> None:
    """Compare le résultat courant aux scénarios recalculés sauvegardés."""
    st.header("Comparaison de scénarios")
    saved_results = st.session_state.get("comparison_scenario_results", {})
    if not saved_results:
        st.info("Sélectionnez un ou plusieurs scénarios dans la barre latérale.")
        return

    results = {"Scénario actif": current_result, **saved_results}
    summary = []
    figure = go.Figure()
    for name, result in results.items():
        kpis = result.kpis
        summary.append(
            {
                "Scénario": name,
                "Pic avant (kW)": kpis.peak_before_kw,
                "Pic après (kW)": kpis.peak_after_kw,
                "Écrêtement (kW)": kpis.peak_shaved_kw,
                "Économie (DT/mois)": kpis.monthly_savings_dt,
                "ROI (ans)": kpis.roi_years,
            }
        )
        figure.add_trace(
            go.Scatter(
                x=result.timeseries["ts"],
                y=result.timeseries["peak_after_kw"],
                mode="lines",
                name=f"{name} — avec iDER",
            )
        )
    figure.add_hline(
        y=_transformer_limit_kw(current_result.params),
        line={"color": "#e67e22", "dash": "dot"},
        annotation_text="Limite du transformateur actif",
    )
    figure.update_layout(
        title="Puissance nette après iDER",
        xaxis_title="Heure",
        yaxis_title="Puissance (kW)",
        template="plotly_white",
        legend={"orientation": "h"},
    )
    st.dataframe(pd.DataFrame(summary), use_container_width=True, hide_index=True)
    st.plotly_chart(figure, use_container_width=True)


def render_events(result: ScenarioResult) -> None:
    """Affiche le journal d'événements et d'audit."""
    st.header("Journal d'événements et d'audit")
    events = pd.DataFrame(
        [
            {"ts": event.ts, "level": event.level, "message": event.message}
            for event in result.events
        ]
    )
    if events.empty:
        st.info("Aucun événement produit pendant ce calcul.")
        return
    levels = ["Tous"] + sorted(events["level"].unique().tolist())
    selected_level = st.selectbox("Filtrer par niveau", levels)
    if selected_level != "Tous":
        events = events[events["level"] == selected_level]
    st.dataframe(events, use_container_width=True, hide_index=True)


def main() -> None:
    """Construit la navigation et rend la page sélectionnée."""
    st.set_page_config(page_title="iDER AI Orchestrator", page_icon="⚡", layout="wide")
    st.markdown(
        f"""
        <style>
        .stApp, [data-testid="stAppViewContainer"] {{
            background: {UI_COLORS["background"]};
            color: {UI_COLORS["text"]};
        }}
        .main .block-container {{ max-width: 1500px; padding-top: 1.3rem; padding-bottom: 3rem; }}
        [data-testid="stSidebar"] {{
            background: {UI_COLORS["surface"]};
            border-right: 1px solid #34445C;
        }}
        [data-testid="stSidebar"] *,
        .main label,
        .main [data-testid="stCaptionContainer"],
        .main [data-testid="stMarkdownContainer"] p {{
            color: {UI_COLORS["text"]};
        }}
        [data-testid="stMetric"] {{
            background: #1B2433; border: 1px solid #34445C; border-radius: 14px;
            padding: 1rem 1.1rem; box-shadow: 0 5px 18px rgba(0, 0, 0, .18);
        }}
        [data-testid="stMetricValue"], [data-testid="stMetricLabel"] {{
            color: {UI_COLORS["text"]}; font-weight: 700;
        }}
        h1, h2, h3 {{ color: {UI_COLORS["text"]}; letter-spacing: -.02em; }}
        .stButton > button, .stDownloadButton > button {{
            background-color: {UI_COLORS["primary"]} !important;
            color: #FFFFFF !important;
            border: 1px solid {UI_COLORS["focus"]} !important;
            border-radius: 8px !important;
            min-height: 2.6rem;
            font-weight: 700 !important;
            opacity: 1 !important;
        }}
        .stButton > button:hover, .stDownloadButton > button:hover {{
            background-color: {UI_COLORS["primary_hover"]} !important;
            color: #FFFFFF !important;
            border-color: {UI_COLORS["focus"]} !important;
        }}
        .stButton > button:disabled, .stDownloadButton > button:disabled,
        .stButton > button[aria-disabled="true"],
        .stDownloadButton > button[aria-disabled="true"] {{
            background-color: {UI_COLORS["disabled_background"]} !important;
            color: {UI_COLORS["disabled_text"]} !important;
            border-color: #667387 !important;
            opacity: 1 !important;
            cursor: not-allowed;
        }}
        .stButton button[kind="primary"],
        .st-key-apply_scenario button {{
            background-color: {UI_COLORS["action"]} !important;
            color: #FFFFFF !important;
            border-color: #55C79A !important;
        }}
        .stButton button[kind="primary"]:hover,
        .st-key-apply_scenario button:hover {{
            background-color: {UI_COLORS["action_hover"]} !important;
            color: #FFFFFF !important;
        }}
        .st-key-reset_scenario button {{
            background-color: transparent !important;
            color: {UI_COLORS["focus"]} !important;
            border: 1px solid {UI_COLORS["focus"]} !important;
        }}
        .st-key-reset_scenario button:hover {{
            background-color: {UI_COLORS["reset_hover"]} !important;
            color: #FFFFFF !important;
        }}
        .st-key-reset_scenario button:disabled {{
            background-color: {UI_COLORS["disabled_background"]} !important;
            color: {UI_COLORS["disabled_text"]} !important;
        }}
        .stButton > button:disabled, .stDownloadButton > button:disabled,
        [data-testid="stDownloadButton"] button:disabled,
        button[data-testid^="stBaseButton"]:disabled,
        .stButton > button[aria-disabled="true"],
        .stDownloadButton > button[aria-disabled="true"],
        .stButton > button:disabled:hover, .stDownloadButton > button:disabled:hover,
        [data-testid="stDownloadButton"] button:disabled:hover,
        button[data-testid^="stBaseButton"]:disabled:hover,
        .st-key-apply_scenario button:disabled,
        .st-key-apply_scenario button:disabled:hover,
        .st-key-reset_scenario button:disabled,
        .st-key-reset_scenario button:disabled:hover {{
            background-color: {UI_COLORS["disabled_background"]} !important;
            color: {UI_COLORS["disabled_text"]} !important;
            border: 1px solid #667387 !important;
            opacity: 1 !important;
        }}
        [data-testid="stRadio"] input,
        [data-testid="stCheckbox"] input,
        input[type="range"] {{ accent-color: {UI_COLORS["primary"]}; }}
        [data-testid="stRadio"] label,
        [data-testid="stSelectbox"] label,
        [data-testid="stSlider"] label,
        [data-testid="stTabs"] button {{
            color: {UI_COLORS["text"]} !important;
        }}
        [data-baseweb="select"] > div {{
            background-color: {UI_COLORS["surface"]};
            border-color: #52627A;
        }}
        [data-baseweb="popover"], [data-baseweb="menu"] {{
            background-color: {UI_COLORS["surface"]};
            color: {UI_COLORS["text"]};
        }}
        [role="tab"][aria-selected="true"] {{
            color: {UI_COLORS["focus"]} !important;
            border-bottom-color: {UI_COLORS["primary"]} !important;
        }}
        [data-testid="stSlider"] [role="slider"] {{
            background-color: {UI_COLORS["primary"]};
            border-color: {UI_COLORS["focus"]};
        }}
        button:focus-visible, input:focus-visible,
        [role="combobox"]:focus-visible, [role="tab"]:focus-visible,
        [role="radio"]:focus-visible, [role="slider"]:focus-visible,
        section:focus-visible,
        [data-testid="stRadio"]:focus-within,
        [data-testid="stSelectbox"]:focus-within,
        [data-testid="stSlider"]:focus-within,
        [data-testid="stTabs"] button:focus-visible {{
            outline: 2px solid {UI_COLORS["focus"]} !important;
            outline-offset: 2px !important;
            box-shadow: 0 0 0 2px {UI_COLORS["background"]} !important;
        }}
        div[data-testid="stPlotlyChart"] {{
            background: {UI_COLORS["surface"]};
            border: 1px solid #34445C;
            border-radius: 16px;
            padding: .5rem;
            box-shadow: 0 5px 18px rgba(0, 0, 0, .18);
        }}
        @media (max-width: 700px) {{
            .main .block-container {{ padding: .8rem .7rem 2rem; }}
            [data-testid="stHorizontalBlock"] {{ gap: .55rem; }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        f"""
        <div style="background:linear-gradient(120deg,#10233f,#1c5277);padding:1.25rem 1.6rem;
        border-radius:18px;margin-bottom:1rem;color:#fff">
          <div style="font-size:1.8rem;font-weight:750">⚡ iDER AI Orchestrator</div>
          <div style="opacity:.86;margin-top:.25rem">Digital Grid 2026 · Use case 2 · STEG / Tunisie</div>
          <div style="display:inline-block;margin-top:.8rem;padding:.25rem .65rem;border-radius:20px;
          background:#d8f1e7;color:#14563f;font-weight:700;font-size:.78rem">{LABEL}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    try:
        params, current_result = render_parameter_sidebar()
    except (FileNotFoundError, RuntimeError, TypeError, ValueError) as error:
        st.error(f"Impossible de charger le scénario : {error}")
        st.stop()
    frame = current_result.timeseries.copy()
    kpis = current_result.kpis
    st.caption(
        f"{LABEL} · {params.households} foyers · PV {params.pv_capacity_kwp:.0f} kWp · "
        f"BESS {params.bess_capacity_kwh:.0f} kWh · {params.ev_count} EV · "
        f"pic {params.peak_hour:02d}:00 · prévision {params.forecast_source}"
    )

    page = st.sidebar.radio(
        "Navigation",
        [
            "1 · Vue d'ensemble du réseau",
            "2 · Agents DER en temps réel",
            "3 · Scénario de pointe 19 h",
            "4 · Business",
            "5 · Comparaison de scénarios",
            "6 · Journal et audit",
        ],
    )
    if page.startswith("1"):
        render_overview(frame, kpis, params)
    elif page.startswith("2"):
        render_agents(frame, params)
    elif page.startswith("3"):
        render_peak_scenario(frame, params)
    elif page.startswith("4"):
        render_business(frame, kpis, params, current_result.forecast_metrics)
    elif page.startswith("5"):
        render_comparison(current_result)
    else:
        render_events(current_result)


if __name__ == "__main__":
    main()
