"""Point d'entrée du tableau de bord Streamlit iDER."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

# ``streamlit run`` n'ajoute que le dossier du script au chemin d'import.
PROJECT_ROOT = str(Path(__file__).resolve().parents[1])
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from dashboard import views  # noqa: E402
from dashboard.state import ensure_state  # noqa: E402
from dashboard.theme import fr, inject_styles  # noqa: E402

PAGES = (
    "Synthèse",
    "Pointe du soir",
    "Pilotage des ressources",
    "Valeur métier",
    "Comparaison",
    "Paramètres",
    "Journal d'audit",
)


def main() -> None:
    """Construit la navigation et rend la page sélectionnée."""
    st.set_page_config(page_title="iDER AI Orchestrator", page_icon="⚡", layout="wide")
    inject_styles()
    try:
        params, result = ensure_state()
    except (FileNotFoundError, RuntimeError, TypeError, ValueError) as error:
        st.error(f"Impossible de charger le scénario : {error}")
        st.stop()
    with st.sidebar:
        st.markdown(
            '<div class="brand">iDER AI Orchestrator</div>'
            '<div class="brand-sub">SUP\'COM · Digital Grid 2026</div>',
            unsafe_allow_html=True,
        )
        page = st.radio("Navigation", PAGES, key="navigation", label_visibility="collapsed")
        st.markdown(
            '<div class="side-box">Scénario actif<br>'
            f"Écrêtement <b>{fr(result.kpis.peak_shaved_kw, 0, 'kW')}</b><br>"
            f"Économie <b>{fr(result.kpis.monthly_savings_dt, 0, 'DT/mois')}</b><br>"
            f"Retour <b>{views.payback_text(result.kpis.roi_years)}</b></div>",
            unsafe_allow_html=True,
        )
    if page != "Pilotage des ressources":
        st.session_state["simulation_playing"] = False
    frame = result.timeseries.copy()
    if page == "Synthèse":
        views.render_overview(frame, result.kpis, params)
    elif page == "Pointe du soir":
        views.render_peak_scenario(frame, params)
    elif page == "Pilotage des ressources":
        views.render_agents(frame, params)
    elif page == "Valeur métier":
        views.render_business(result.kpis, params, result.forecast_metrics)
    elif page == "Comparaison":
        views.render_comparison(result)
    elif page == "Paramètres":
        views.render_parameters(params)
    else:
        views.render_events(result)


if __name__ == "__main__":
    main()
