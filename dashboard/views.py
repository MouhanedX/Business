"""Pages du tableau de bord."""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from math import isfinite

import numpy as np
import pandas as pd
import streamlit as st

from dashboard.figures import (
    comparison_figure,
    contribution_figure,
    gains_figure,
    load_figure,
    peak_contributions,
    resources_figure,
    sensitivity_figure,
    sharing_figure,
    timeseries_figure,
    timeseries_png,
)
from dashboard.state import (
    CONFIG,
    LABEL,
    apply_selected_preset,
    candidate_from_widgets,
    get_session_factory,
    load_saved_scenarios,
    reset_widgets,
    run_cached_scenario,
    run_sensitivity_sweep,
    save_named_scenario,
)
from dashboard.theme import callout, card_title, fr
from ider.business import BusinessKPIs, battery_break_even_price
from ider.forecasting import ForecastMetrics
from orchestrator import ScenarioParams, ScenarioResult


def transformer_limit_kw(params: ScenarioParams) -> float:
    """Convertit la puissance apparente en limite active simulée."""
    return params.transformer_capacity_kva * float(CONFIG["grid"]["power_factor"])


def payback_text(years: float) -> str:
    """Formate le temps de retour, y compris lorsqu'il n'existe pas."""
    return fr(years, 1, "ans") if isfinite(years) and years < 1000 else "Aucun retour"


def page_header(title: str, subtitle: str, params: ScenarioParams) -> None:
    """En-tête commun : titre, objectif de la page et scénario actif."""
    has_battery = params.bess_capacity_kwh > 0
    battery = f"Batterie {fr(params.bess_capacity_kwh)} kWh" if has_battery else "Sans batterie"
    st.header(title, anchor=False)
    st.markdown(
        f'<div class="card-sub" style="font-size:1.05rem">{subtitle}</div>'
        f'<div style="margin:.7rem 0 .4rem"><span class="badge sim">{LABEL}</span>'
        '<span class="badge">Prototype académique · Business Value</span>'
        f'<span class="badge">{fr(params.households)} foyers</span>'
        f'<span class="badge">PV {fr(params.pv_capacity_kwp)} kWp</span>'
        f'<span class="badge">{battery}</span>'
        f'<span class="badge">{fr(params.ev_count)} EV</span></div>',
        unsafe_allow_html=True,
    )


def render_overview(frame: pd.DataFrame, kpis: BusinessKPIs, params: ScenarioParams) -> None:
    """Page de synthèse : résultat, graphique principal et état du réseau."""
    page_header(
        "Synthèse",
        "Coordonner batterie, véhicules électriques et climatisation pour réduire la pointe du soir.",
        params,
    )
    limit = transformer_limit_kw(params)
    before_pct = kpis.peak_before_kw / limit * 100.0
    after_pct = kpis.peak_after_kw / limit * 100.0
    if after_pct < 100:
        title = "Transformateur protégé." if before_pct >= 100 else "Transformateur dans ses limites."
        callout("good", title, f"Sa charge maximale passe de {fr(before_pct, 1)} % à {fr(after_pct, 1)} %.")
    else:
        callout(
            "warning",
            "Transformateur toujours surchargé.",
            f"Sa charge maximale passe de {fr(before_pct, 1)} % à {fr(after_pct, 1)} % : "
            "les flexibilités ne suffisent pas.",
        )
    share = kpis.peak_shaved_kw / kpis.peak_before_kw * 100 if kpis.peak_before_kw else 0.0
    columns = st.columns(4)
    columns[0].metric("Pic sans iDER", fr(kpis.peak_before_kw, 0, "kW"))
    columns[1].metric("Pic avec iDER", fr(kpis.peak_after_kw, 0, "kW"))
    columns[2].metric(f"Écrêtement ({fr(share)} % du pic)", fr(kpis.peak_shaved_kw, 0, "kW"))
    columns[3].metric("Économie mensuelle", fr(kpis.monthly_savings_dt, 0, "DT"))

    left, right = st.columns([2, 1])
    with left, st.container(border=True):
        card_title("Charge du quartier sur 24 h", "De 7 h à 7 h, avec et sans coordination")
        st.plotly_chart(load_figure(frame, limit), use_container_width=True)
    with right, st.container(border=True):
        moment, contributions = peak_contributions(frame)
        card_title("Qui réduit la pointe ?", f"Au moment du pic initial, {moment:%H:%M}")
        st.plotly_chart(contribution_figure(contributions), use_container_width=True)

    st.subheader("Santé du réseau, valeurs extrêmes de la journée", anchor=False)
    columns = st.columns(4)
    columns[0].metric("Transformateur (max)", fr(frame["transformer_load_pct"].max(), 1, "%"))
    columns[1].metric("Tension (min)", fr(frame["voltage_pu"].min(), 3, "pu"))
    columns[2].metric("Fréquence (min)", fr(frame["freq_hz"].min(), 2, "Hz"))
    if params.bess_capacity_kwh > 0:
        start, top = params.bess_initial_soc, frame["bess_soc"].max()
        end = frame["bess_soc"].iloc[-1]
        columns[3].metric(
            "Cycle batterie (début → max → fin)",
            f"{fr(start * 100)} → {fr(top * 100)} → {fr(end * 100)} %",
        )
    else:
        hvac_saved = (frame["hvac_baseline_kw"] - frame["hvac_kw"]).sum() * 0.25
        columns[3].metric("Climatisation évitée", fr(hvac_saved, 0, "kWh"))


def render_peak_scenario(frame: pd.DataFrame, params: ScenarioParams) -> None:
    """Courbes détaillées et exports."""
    page_header(
        "Pointe du soir",
        "Le détail de la journée : charge, batterie, véhicules, climatisation et tension.",
        params,
    )
    step_hours = float(CONFIG["scenario"]["step_minutes"]) / 60.0

    def energy(series: pd.Series) -> str:
        return fr(series.clip(lower=0).sum() * step_hours, 0, "kWh")

    columns = st.columns(4)
    columns[0].metric(
        "Recharge solaire",
        energy(frame["bess_charge_pv_kw"]),
        help="Recharge de la batterie plafonnée par la production PV prévue.",
    )
    columns[1].metric("Recharge réseau", energy(frame["bess_charge_grid_kw"]))
    columns[2].metric("Énergie déchargée", energy(-frame["bess_kw"]))
    columns[3].metric(
        "Recharge EV décalée",
        energy(frame["ev_baseline_kw"] - frame["ev_kw"]),
        help="Toujours rattrapée après le report, jamais avant.",
    )
    with st.container(border=True):
        card_title("Évolution sur 24 h")
        highlight = st.radio(
            "Courbes de charge affichées",
            ["Comparer les deux", "Sans iDER", "Avec iDER"],
            horizontal=True,
        )
        figure = timeseries_figure(frame, highlight, transformer_limit_kw(params))
        st.plotly_chart(figure, use_container_width=True)
    with st.container(border=True):
        card_title("Exporter les résultats", "Scénario actuellement appliqué")
        columns = st.columns(3)
        columns[0].download_button(
            "Données CSV", frame.to_csv(index=False).encode("utf-8"),
            "ider_scenario.csv", "text/csv", use_container_width=True,
        )
        columns[1].download_button(
            "Graphique interactif HTML",
            figure.to_html(full_html=True, include_plotlyjs=True).encode("utf-8"),
            "ider_scenario.html", "text/html", use_container_width=True,
        )
        columns[2].download_button(
            "Image PNG", timeseries_png(frame), "ider_scenario.png", "image/png",
            use_container_width=True,
        )


def _slider_moved() -> None:
    """Reporte la position du curseur dans l'état de lecture."""
    st.session_state["simulation_step"] = st.session_state["simulation_slider"]


def _render_agent_timeline(frame: pd.DataFrame, params: ScenarioParams) -> None:
    """Rend le curseur et avance automatiquement quand la lecture est active."""
    state = st.session_state
    playing = state.get("simulation_playing", False)
    step = int(state.get("simulation_step", 0)) % len(frame)
    play_col, step_col, _ = st.columns([1, 1, 3])
    toggled = play_col.button(
        "Pause" if playing else "Lecture", type="primary",
        key="toggle_simulation_playback", use_container_width=True,
    )
    advanced = step_col.button(
        "Étape suivante", key="next_simulation_step", use_container_width=True
    )
    if toggled:
        state["simulation_playing"] = not playing
        st.rerun()
    if playing or advanced:
        step = (step + 1) % len(frame)
    state["simulation_step"] = step
    state["simulation_slider"] = step
    st.select_slider(
        "Heure simulée", options=list(range(len(frame))), key="simulation_slider",
        format_func=lambda index: f"{frame['ts'].iloc[index]:%H:%M}", on_change=_slider_moved,
    )
    sample = frame.iloc[step]
    bess = float(sample["bess_kw"])
    bess_state = "en charge" if bess > 0.5 else "en décharge" if bess < -0.5 else "au repos"
    columns = st.columns(5)
    columns[0].metric("Production PV", fr(sample["pv_kw"], 0, "kW"))
    columns[1].metric(f"Batterie {bess_state}", fr(abs(bess), 0, "kW"))
    columns[2].metric("Niveau batterie", fr(sample["bess_soc"] * 100, 0, "%"))
    columns[3].metric("Recharge EV", fr(sample["ev_kw"], 0, "kW"))
    columns[4].metric("Climatisation", fr(sample["hvac_kw"], 0, "kW"))
    with st.container(border=True):
        share = sample["peak_after_kw"] / transformer_limit_kw(params) * 100
        card_title(
            f"Ressources à {sample['ts']:%H:%M}",
            f"Charge nette {fr(sample['peak_after_kw'], 0, 'kW')}, soit {fr(share)} % de la limite "
            "du transformateur. Batterie : positif = charge, négatif = décharge.",
        )
        st.plotly_chart(resources_figure(frame, step), use_container_width=True)


def render_agents(frame: pd.DataFrame, params: ScenarioParams) -> None:
    """Vue instantanée des ressources avec navigation par pas de temps."""
    page_header(
        "Pilotage des ressources",
        "Rejouez la journée pas à pas et observez la réaction de chaque ressource.",
        params,
    )
    interval = 1 if st.session_state.get("simulation_playing", False) else None
    st.fragment(_render_agent_timeline, run_every=interval)(frame, params)


def _render_battery_case(kpis: BusinessKPIs, params: ScenarioParams) -> None:
    """Compare le projet avec et sans batterie."""
    if params.bess_capacity_kwh > 0:
        without = run_cached_scenario(
            replace(params, bess_power_kw=0.0, bess_capacity_kwh=0.0)
        ).kpis
    else:
        # Sans batterie active, la comparaison utilise la batterie de référence du YAML.
        without = kpis
        reference = CONFIG["devices"]["bess"]
        params = replace(
            params,
            bess_power_kw=float(reference["p_max_kw"]),
            bess_capacity_kwh=float(reference["capacity_kwh"]),
        )
        kpis = run_cached_scenario(params).kpis
    lifetime = float(CONFIG["business"]["bess_lifetime_years"])
    break_even = battery_break_even_price(
        with_battery=kpis,
        without_battery=without,
        bess_capacity_kwh=params.bess_capacity_kwh,
        lifetime_years=lifetime,
    )
    if break_even >= params.bess_capex_dt_per_kwh:
        callout("good", "La batterie se rembourse.", f"Elle l'est jusqu'à {fr(break_even)} DT/kWh.")
    else:
        extra_kw = kpis.peak_shaved_kw - without.peak_shaved_kw
        callout(
            "warning",
            "La batterie ne se rembourse pas.",
            f"Elle ajoute {fr(extra_kw)} kW d'écrêtement, mais il faudrait un prix de "
            f"{fr(break_even)} DT/kWh au lieu de {fr(params.bess_capex_dt_per_kwh)} "
            f"pour la rembourser en {fr(lifetime)} ans.",
        )

    def column(values: BusinessKPIs) -> list[str]:
        return [
            fr(values.peak_shaved_kw, 0, "kW"),
            fr(values.peak_after_kw, 0, "kW"),
            fr(values.monthly_savings_dt, 0, "DT"),
            fr(values.total_capex_dt, 0, "DT"),
            payback_text(values.roi_years),
            fr(values.avoided_co2_tonnes_per_year, 1, "t/an"),
        ]

    st.dataframe(
        pd.DataFrame(
            {
                "Indicateur": [
                    "Écrêtement", "Pic final", "Économie mensuelle", "Investissement",
                    "Temps de retour", "CO₂ évité net",
                ],
                "Sans batterie": column(without),
                f"Batterie {fr(params.bess_capacity_kwh)} kWh": column(kpis),
            }
        ),
        use_container_width=True,
        hide_index=True,
    )
    st.caption("Calcul simple, sans actualisation ni vieillissement de la batterie.")


def _sensitivity_specs(
    params: ScenarioParams,
) -> tuple[tuple[str, str, tuple[float, ...]], ...]:
    """Définit les huit points étudiés pour chaque paramètre."""

    def sweep(maximum: float) -> tuple[float, ...]:
        return tuple(float(value) for value in np.linspace(0.0, maximum, 8))

    ev_points = np.unique(np.rint(np.linspace(0, max(14, params.ev_count * 2), 8)).astype(int))
    return (
        ("Capacité batterie (kWh)", "bess_capacity_kwh", sweep(max(1.0, params.bess_capacity_kwh * 2))),
        ("Prix batterie (DT/kWh)", "bess_capex_dt_per_kwh", sweep(max(100.0, params.bess_capex_dt_per_kwh * 1.5))),
        (
            "Prime de pointe (DT/kW/mois)",
            "monthly_peak_premium_dt_per_kw",
            sweep(max(1.0, params.monthly_peak_premium_dt_per_kw * 10)),
        ),
        ("Nombre d'EV", "ev_count", tuple(float(value) for value in ev_points)),
    )


def _render_sensitivity(params: ScenarioParams) -> None:
    """Calcule à la demande puis affiche les analyses de sensibilité."""
    specs = _sensitivity_specs(params)
    state = st.session_state
    if state.get("sensitivity_params") != params:
        state.pop("sensitivity_results", None)
    if st.button("Calculer les sensibilités", type="primary"):
        try:
            with st.spinner("Calcul en cours, environ une minute…"):
                results = {
                    key: run_sensitivity_sweep(params, key, values) for _, key, values in specs
                }
        except (FileNotFoundError, RuntimeError, ValueError) as error:
            st.error(f"Analyse de sensibilité impossible : {error}")
        else:
            state["sensitivity_params"] = params
            state["sensitivity_results"] = results
    results = state.get("sensitivity_results")
    if not results:
        st.info("Huit simulations par paramètre. Le résultat est mémorisé.")
        return
    metrics = (
        ("peak_shaved_kw", "Écrêtement (kW)"),
        ("monthly_savings_dt", "Économie (DT/mois)"),
        ("roi_years", "Temps de retour (ans)"),
    )
    for tab, (label, key, _) in zip(st.tabs([spec[0] for spec in specs]), specs):
        with tab:
            for column, (metric, title) in zip(st.columns(3), metrics):
                with column:
                    st.markdown(f"**{title}**")
                    st.plotly_chart(
                        sensitivity_figure(results[key], key, metric, label),
                        use_container_width=True,
                        key=f"sensitivity_{key}_{metric}",
                    )
            with st.expander("Voir les données"):
                st.dataframe(
                    results[key].rename(columns={key: label, **dict(metrics)}).round(2),
                    use_container_width=True,
                    hide_index=True,
                )


def render_business(
    kpis: BusinessKPIs, params: ScenarioParams, forecast_metrics: ForecastMetrics
) -> None:
    """Valeur économique, batterie, partage, sensibilités et prévision."""
    page_header(
        "Valeur métier",
        "Ce que la coordination rapporte, ce qu'elle coûte et qui en bénéficie.",
        params,
    )
    business = CONFIG["business"]
    columns = st.columns(4)
    columns[0].metric("Économie mensuelle", fr(kpis.monthly_savings_dt, 0, "DT"))
    columns[1].metric("Investissement", fr(kpis.total_capex_dt, 0, "DT"))
    columns[2].metric(
        "Temps de retour",
        payback_text(kpis.roi_years),
        help="Investissement divisé par le gain annuel, sans actualisation.",
    )
    columns[3].metric(
        "CO₂ évité net",
        fr(kpis.avoided_co2_tonnes_per_year, 1, "t/an"),
        help=(
            f"Climatisation évitée : {fr(kpis.co2_hvac_tonnes_per_year, 1)} t/an. "
            f"Pertes de la batterie : {fr(-kpis.co2_battery_losses_tonnes_per_year, 1)} t/an. "
            "Déplacer la recharge des EV n'évite pas d'énergie. Une valeur négative est une hausse."
        ),
    )
    left, right = st.columns(2)
    with left, st.container(border=True):
        card_title("D'où vient l'économie ?", "En DT par mois")
        st.plotly_chart(
            gains_figure(kpis, float(business["days_per_month"]), params.energy_tariff_dt_per_kwh),
            use_container_width=True,
        )
    with right, st.container(border=True):
        card_title("Faut-il investir dans la batterie ?")
        _render_battery_case(kpis, params)
    with st.container(border=True):
        card_title("Qui gagne quoi ?", "Partage de l'économie mensuelle selon le contrat (hypothèses)")
        st.plotly_chart(sharing_figure(kpis, business["business_models"]), use_container_width=True)
        st.caption("Économie mensuelle brute, avant remboursement de l'investissement.")
    with st.container(border=True):
        card_title("Analyse de sensibilité", "Comment le résultat change avec chaque hypothèse")
        _render_sensitivity(params)
    with st.expander("Report d'investissement réseau (hypothèse)"):
        st.write(
            f"{fr(kpis.avoided_grid_capex_dt, 0, 'DT')} "
            f"({fr(kpis.avoided_grid_capex_percent)} % du CAPEX réseau). "
            "Montant fixe choisi dans la configuration : il ne dépend pas de l'écrêtement "
            "et n'entre pas dans le temps de retour."
        )
    with st.expander("Qualité de la prévision"):
        if params.forecast_source == "public":
            st.warning(
                "UCI décrit un foyer en France et PVGIS est une estimation solaire : "
                "représentativité limitée pour la Tunisie."
            )
        values = asdict(forecast_metrics)
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Ressource": name,
                        "MAE modèle (kW)": values[f"{key}_mae_kw"],
                        "MAE persistance (kW)": values[f"{key}_persistence_mae_kw"],
                        "RMSE modèle (kW)": values[f"{key}_rmse_kw"],
                        "RMSE persistance (kW)": values[f"{key}_persistence_rmse_kw"],
                    }
                    for name, key in (("Charge", "load"), ("PV", "pv"))
                ]
            ).round(2),
            use_container_width=True,
            hide_index=True,
        )


def render_comparison(current: ScenarioResult) -> None:
    """Compare le scénario courant aux scénarios enregistrés."""
    page_header(
        "Comparaison", "Placez vos scénarios enregistrés face au scénario actif.", current.params
    )
    saved = dict(load_saved_scenarios(get_session_factory()))
    if not saved:
        st.info("Enregistrez d'abord un scénario depuis la page Paramètres.")
        return
    names = st.multiselect(
        "Scénarios enregistrés", list(saved), max_selections=3,
        placeholder="Choisissez jusqu'à trois scénarios",
    )
    results = {"Scénario actif": current}
    try:
        with st.spinner("Calcul des scénarios…"):
            for name in names:
                results[name] = run_cached_scenario(ScenarioParams(**json.loads(saved[name])))
    except (FileNotFoundError, TypeError, ValueError, RuntimeError) as error:
        st.error(f"Comparaison impossible : {error}")
        return
    if len(results) == 1:
        st.info("Sélectionnez au moins un scénario pour afficher la comparaison.")
        return
    with st.container(border=True):
        card_title("Charge avec iDER", "Limite du transformateur du scénario actif")
        st.plotly_chart(
            comparison_figure(
                {name: result.timeseries for name, result in results.items()},
                transformer_limit_kw(current.params),
            ),
            use_container_width=True,
        )
    with st.container(border=True):
        card_title("Indicateurs")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Scénario": name,
                        "Pic sans iDER": fr(result.kpis.peak_before_kw, 0, "kW"),
                        "Pic avec iDER": fr(result.kpis.peak_after_kw, 0, "kW"),
                        "Écrêtement": fr(result.kpis.peak_shaved_kw, 0, "kW"),
                        "Économie mensuelle": fr(result.kpis.monthly_savings_dt, 0, "DT"),
                        "Investissement": fr(result.kpis.total_capex_dt, 0, "DT"),
                        "Temps de retour": payback_text(result.kpis.roi_years),
                    }
                    for name, result in results.items()
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )


def _number(
    column, label: str, field: str, maximum: float, step: float, minimum: float = 0.0
) -> None:
    """Champ numérique relié à un paramètre du scénario."""
    column.number_input(
        label, min_value=minimum, max_value=maximum, step=step, format="%g",
        key=f"param_{field}"
    )


def _ratio(column, label: str, field: str, minimum: float = 0.0) -> None:
    """Curseur entre 0 et 1 relié à un paramètre du scénario."""
    column.slider(label, minimum, 1.0, step=0.01, key=f"param_{field}")


def _render_parameter_tabs() -> None:
    """Champs de saisie regroupés par thème."""
    grid, battery, flexibility, money, simulation = st.tabs(
        ["Réseau et PV", "Batterie", "EV et climatisation", "Économie", "Simulation"]
    )
    with grid:
        a, b = st.columns(2)
        a.number_input("Nombre de foyers", 1, 10000, step=10, key="param_households")
        _number(b, "Transformateur (kVA)", "transformer_capacity_kva", 100000.0, 50.0, 1.0)
        _number(a, "Surcroît de demande au pic (kW)", "peak_demand_kw", 10000.0, 25.0)
        _number(b, "Puissance photovoltaïque (kWp)", "pv_capacity_kwp", 20000.0, 10.0)
        a.slider("Heure du pic", 0, 23, step=1, key="param_peak_hour")
    with battery:
        a, b = st.columns(2)
        _number(a, "Puissance (kW)", "bess_power_kw", 20000.0, 10.0)
        _number(b, "Capacité (kWh)", "bess_capacity_kwh", 100000.0, 50.0)
        _ratio(a, "SOC minimum", "bess_soc_min")
        _ratio(b, "SOC maximum", "bess_soc_max")
        _ratio(a, "SOC de début et de fin de cycle (7 h)", "bess_initial_soc")
        _ratio(b, "Rendement aller-retour", "bess_round_trip_efficiency", 0.01)
    with flexibility:
        a, b = st.columns(2)
        a.number_input("Nombre d'EV", 0, 10000, step=10, key="param_ev_count")
        _number(b, "Puissance de recharge par EV (kW)", "ev_charger_power_kw", 100.0, 0.1)
        _ratio(a, "Part de climatisation pilotable", "hvac_controllable_share")
        _ratio(b, "Réduction maximale de climatisation", "hvac_max_reduction_fraction")
        a.slider(
            "Durée maximale de pilotage (min)", 0.0, 240.0, step=15.0, format="%g",
            key="param_hvac_max_duration_minutes",
        )
        _number(a, "Température extérieure (°C)", "outdoor_temperature_c", 60.0, 1.0, -50.0)
        b.selectbox(
            "Saison", ["summer", "winter"], key="param_season",
            format_func=lambda value: "Été" if value == "summer" else "Hiver",
        )
    with money:
        a, b = st.columns(2)
        _number(a, "Tarif énergie (DT/kWh)", "energy_tariff_dt_per_kwh", 10.0, 0.01)
        _number(b, "Prime de pointe (DT/kW/mois)", "monthly_peak_premium_dt_per_kw", 1000.0, 0.1)
        _number(a, "Coût de centrale évité (DT/kWh)", "peak_plant_avoided_dt_per_kwh", 10.0, 0.01)
        _number(b, "Prix de la batterie (DT/kWh)", "bess_capex_dt_per_kwh", 10000.0, 10.0)
        _number(a, "Logiciel (DT)", "software_capex_dt", 1e8, 1000.0)
        _number(b, "Intégration (DT)", "integration_capex_dt", 1e8, 1000.0)
        _number(a, "Émissions du réseau (kg CO₂/kWh)", "grid_emissions_kg_per_kwh", 10.0, 0.01)
        st.caption(
            "Prix batterie par défaut : milieu de 821 à 900 DT/kWh, estimation pour un système de "
            "430 kWh importé et dédouané en Tunisie, hors installation (ProTunisie, juin 2026). "
            "Ce n'est pas un devis."
        )
    with simulation:
        a, b = st.columns(2)
        a.selectbox(
            "Source de prévision", ["synthetic", "public"], key="param_forecast_source",
            format_func=lambda value: (
                "Synthétique (simulation)" if value == "synthetic" else "Modèles publics (UCI / PVGIS)"
            ),
        )
        b.number_input("Graine aléatoire", 0, 2147483647, step=1, key="param_seed")


def render_parameters(params: ScenarioParams) -> None:
    """Page de configuration : cas d'étude, hypothèses et enregistrement."""
    page_header(
        "Paramètres",
        "Modifiez les hypothèses, puis appliquez pour recalculer toutes les pages.",
        params,
    )
    feedback = st.session_state.pop("scenario_feedback", None)
    if feedback:
        st.success(feedback)
    with st.container(border=True):
        card_title("Cas d'étude")
        st.selectbox(
            "Point de départ", list(CONFIG["presets"]), key="scenario_preset",
            on_change=apply_selected_preset,
        )
        try:
            candidate = candidate_from_widgets(params)
        except (TypeError, ValueError) as error:
            candidate = None
            st.error(f"Paramètres invalides : {error}")
        if candidate is not None and candidate != params:
            st.warning("Modifications en attente : cliquez sur Appliquer.")
        apply_col, reset_col, _ = st.columns([1, 1, 2])
        if apply_col.button(
            "Appliquer", type="primary", disabled=candidate is None,
            key="apply_scenario", use_container_width=True,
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
            "Réinitialiser", on_click=reset_widgets, key="reset_scenario",
            use_container_width=True,
        )
    with st.container(border=True):
        card_title("Hypothèses")
        _render_parameter_tabs()
    with st.container(border=True):
        card_title("Enregistrer ce scénario", "Il sera disponible sur la page Comparaison")
        name_col, save_col = st.columns([3, 1], vertical_alignment="bottom")
        name = name_col.text_input("Nom du scénario", key="saved_scenario_name")
        if save_col.button(
            "Enregistrer", disabled=candidate is None, key="save_scenario",
            use_container_width=True,
        ):
            try:
                save_named_scenario(get_session_factory(), name, candidate)
            except ValueError as error:
                st.error(str(error))
            else:
                st.session_state["scenario_feedback"] = "Scénario enregistré."
                st.rerun()


def render_events(result: ScenarioResult) -> None:
    """Affiche le journal d'événements et d'audit."""
    page_header(
        "Journal d'audit", "Chaque décision et chaque contrôle du dernier calcul.", result.params
    )
    events = pd.DataFrame(
        [
            {"Horodatage": event.ts, "Niveau": event.level, "Message": event.message}
            for event in result.events
        ]
    )
    if events.empty:
        st.info("Aucun événement produit pendant ce calcul.")
        return
    columns = st.columns(2)
    columns[0].metric("Événements", fr(len(events)))
    columns[1].metric("Alertes", fr(int((events["Niveau"] != "INFO").sum())))
    with st.container(border=True):
        card_title("Événements")
        selected = st.selectbox("Filtrer par niveau", ["Tous", *sorted(events["Niveau"].unique())])
        if selected != "Tous":
            events = events[events["Niveau"] == selected]
        st.dataframe(events, use_container_width=True, hide_index=True, height=520)
