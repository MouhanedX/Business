"""Identité visuelle du tableau de bord : couleurs, styles et composants HTML."""

from __future__ import annotations

from html import escape

import plotly.graph_objects as go
import streamlit as st

# Contrastes vérifiés par les tests (WCAG AA, 4,5:1 minimum pour le texte).
UI_COLORS = {
    "primary": "#1D4ED8",
    "primary_hover": "#1E40AF",
    "background": "#F4F6FA",
    "surface": "#FFFFFF",
    "text": "#0F172A",
    "muted": "#475569",
    "border": "#D8DFEA",
    "sidebar": "#0F2440",
    "sidebar_text": "#E2E8F0",
    "sidebar_active": "#1D4ED8",
    "disabled_background": "#E2E8F0",
    "disabled_text": "#566173",
    "good": "#166534",
    "good_background": "#E7F6EC",
    "warning": "#92400E",
    "warning_background": "#FEF3E2",
}
# Une couleur fixe par ressource, la même sur toutes les pages.
SERIES = {
    "before": "#64748B",
    "after": "#1D4ED8",
    "limit": "#B91C1C",
    "bess": "#1D4ED8",
    "ev": "#0F9D6E",
    "hvac": "#D97706",
    "pv": "#7C3AED",
    "voltage": "#475569",
}
FONT = '"Segoe UI Variable Text", "Segoe UI", Inter, system-ui, -apple-system, Arial, sans-serif'


def fr(value: float, decimals: int = 0, unit: str = "") -> str:
    """Formate un nombre à la française, avec espaces insécables."""
    text = f"{value:,.{decimals}f}"
    if float(text.replace(",", "")) == 0:
        text = text.lstrip("-")
    text = text.replace(",", " ").replace(".", ",")
    return f"{text} {unit}" if unit else text


def style_figure(figure: go.Figure, height: int, *, legend: bool = True) -> go.Figure:
    """Applique la présentation commune à un graphique."""
    figure.update_layout(
        template="plotly_white",
        height=height,
        paper_bgcolor=UI_COLORS["surface"],
        plot_bgcolor=UI_COLORS["surface"],
        font={"family": FONT, "size": 14, "color": UI_COLORS["text"]},
        showlegend=legend,
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0, "font": {"size": 14}},
        hovermode="x unified",
        hoverlabel={"bgcolor": "#FFFFFF", "font": {"size": 14, "color": UI_COLORS["text"]}},
        margin={"l": 20, "r": 24, "t": 50 if legend else 24, "b": 20},
        separators=", ",
    )
    axis = {
        "gridcolor": "#E8ECF3",
        "linecolor": "#B6C0CF",
        "zeroline": False,
        "tickfont": {"size": 13, "color": UI_COLORS["muted"]},
        "title_font": {"size": 13, "color": UI_COLORS["muted"]},
        "automargin": True,
    }
    figure.update_xaxes(**axis)
    figure.update_yaxes(**axis)
    return figure


def inject_styles() -> None:
    """Injecte la feuille de style de l'application."""
    c = UI_COLORS
    st.markdown(
        f"""
        <style>
        .stApp, .stApp p, .stApp label, .stApp li, .stApp input, .stApp textarea,
        .stApp button, .stApp h1, .stApp h2, .stApp h3, .stApp h4,
        [data-testid="stMarkdownContainer"], [data-testid="stMarkdownContainer"] div,
        [data-testid="stMetricValue"] div, [data-testid="stSlider"] div {{ font-family: {FONT}; }}
        .stApp {{ background: {c["background"]}; color: {c["text"]}; }}
        [data-testid="stHeader"] {{ background: transparent; }}
        [data-testid="stMainBlockContainer"] {{ max-width: 1380px; padding: 2.2rem 2.2rem 4rem; }}
        .stApp p, .stApp li {{ font-size: 1rem; line-height: 1.55; }}
        [data-testid="stCaptionContainer"] p {{ color: {c["muted"]}; font-size: .92rem; }}
        .stApp h2 {{ font-size: 1.7rem; font-weight: 700; letter-spacing: -.02em; padding: 0 0 .2rem; }}
        .stApp h3 {{ font-size: 1.15rem; font-weight: 650; padding: .1rem 0 .3rem; }}

        /* Barre latérale */
        [data-testid="stSidebar"] {{ background: {c["sidebar"]}; }}
        [data-testid="stSidebar"] p, [data-testid="stSidebar"] label {{ color: {c["sidebar_text"]}; }}
        [data-testid="stSidebarCollapseButton"] button {{ color: {c["sidebar_text"]}; }}
        [data-testid="stSidebar"] [role="radiogroup"] {{ gap: .3rem; width: 100%; }}
        [data-testid="stSidebar"] [data-testid="stRadio"] {{ width: 100%; }}
        [data-testid="stSidebar"] [role="radiogroup"] label {{
            width: 100%; margin: 0; padding: .65rem .9rem; border-radius: 9px; cursor: pointer;
        }}
        [data-testid="stSidebar"] [role="radiogroup"] label > div:first-child {{ display: none; }}
        [data-testid="stSidebar"] [role="radiogroup"] label:hover {{ background: #1B3557; }}
        [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {{
            background: {c["sidebar_active"]};
        }}
        [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p {{
            color: #FFFFFF; font-weight: 650;
        }}
        [data-testid="stSidebar"] [role="radiogroup"] label:has(input:focus-visible) {{
            outline: 2px solid #FFFFFF; outline-offset: 2px;
        }}
        .brand {{ color: #FFFFFF; font-size: 1.35rem; font-weight: 700; letter-spacing: -.01em; }}
        .brand-sub {{ color: #B8C7DB; font-size: .9rem; margin: .1rem 0 1.1rem; }}
        .side-box {{ border-top: 1px solid #2A4569; margin-top: 1rem; padding-top: 1rem;
            color: {c["sidebar_text"]}; font-size: .92rem; line-height: 1.75; }}
        .side-box b {{ color: #FFFFFF; }}

        /* Cartes */
        [data-testid="stMetric"] {{
            background: {c["surface"]}; border: 1px solid {c["border"]}; border-radius: 12px;
            padding: 1rem 1.15rem; min-height: 98px; box-shadow: 0 1px 2px rgba(15,36,64,.05);
        }}
        [data-testid="stMetricLabel"] p {{ color: {c["muted"]}; font-size: .95rem; font-weight: 600; }}
        [data-testid="stMetricValue"] {{ color: {c["text"]}; font-size: 1.8rem; font-weight: 700; }}
        [data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"] > .stElementContainer .card-mark),
        [data-testid="stVerticalBlockBorderWrapper"]:has(> div > div > [data-testid="stVerticalBlock"] > .stElementContainer .card-mark),
        [data-testid="stExpander"] details {{
            background: {c["surface"]}; border-color: {c["border"]}; border-radius: 12px;
        }}
        .card-mark {{ font-size: 1.12rem; font-weight: 650; color: {c["text"]}; }}
        .card-sub {{ color: {c["muted"]}; font-size: .95rem; margin-top: .1rem; }}
        .badge {{ display: inline-block; padding: .22rem .7rem; border-radius: 999px; font-size: .86rem;
            font-weight: 600; background: #E3EAFB; color: #1E3A8A; margin: 0 .4rem .3rem 0; }}
        .badge.sim {{ background: {c["warning_background"]}; color: {c["warning"]}; }}
        .callout {{ border-radius: 12px; padding: .95rem 1.2rem; font-size: 1.02rem; line-height: 1.5;
            margin: .4rem 0 .6rem; border-left: 5px solid; }}
        .callout.good {{ background: {c["good_background"]}; border-color: {c["good"]}; color: #14432A; }}
        .callout.warning {{ background: {c["warning_background"]}; border-color: #B45309; color: #5F2A07; }}

        /* Boutons */
        .stButton button, .stDownloadButton button {{
            min-height: 2.75rem; border-radius: 9px; padding: .4rem 1.15rem; font-weight: 600;
            background: {c["surface"]}; color: {c["primary"]}; border: 1px solid #9DB2E6;
        }}
        .stButton button:hover, .stDownloadButton button:hover {{
            background: #EEF3FF; color: {c["primary_hover"]}; border-color: {c["primary"]};
        }}
        .stButton button[kind="primary"] {{
            background: {c["primary"]}; color: #FFFFFF; border-color: {c["primary"]};
        }}
        .stButton button[kind="primary"]:hover {{ background: {c["primary_hover"]}; color: #FFFFFF; }}
        .stButton button:disabled, .stButton button[kind="primary"]:disabled,
        .stDownloadButton button:disabled {{
            background: {c["disabled_background"]}; color: {c["disabled_text"]};
            border-color: {c["border"]}; cursor: not-allowed;
        }}
        .stApp button:focus-visible, .stApp input:focus-visible, .stApp [role="slider"]:focus-visible {{
            outline: 2px solid {c["primary"]}; outline-offset: 2px;
        }}
        .stButton button p, .stDownloadButton button p {{ font-weight: 600; }}
        [data-testid="stTabs"] button p {{ font-size: 1rem; font-weight: 600; }}
        [data-testid="stWidgetLabel"] p {{ font-size: .96rem; font-weight: 600; }}
        [data-testid="stMain"] [data-testid="stNumberInputContainer"],
        [data-testid="stMain"] [data-testid="stTextInputRootElement"],
        [data-testid="stMain"] [data-baseweb="select"] > div {{
            background: #FFFFFF; border: 1px solid #A9B5C7;
        }}
        @media (max-width: 800px) {{
            [data-testid="stMainBlockContainer"] {{ padding: 1.5rem 1rem 3rem; }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def card_title(title: str, subtitle: str = "") -> None:
    """Affiche le titre d'une carte (conteneur avec bordure)."""
    extra = f'<div class="card-sub">{escape(subtitle)}</div>' if subtitle else ""
    st.markdown(f'<div class="card-mark">{escape(title)}</div>{extra}', unsafe_allow_html=True)


def callout(kind: str, title: str, message: str) -> None:
    """Affiche un message de synthèse ; le titre porte le sens, pas la seule couleur."""
    st.markdown(
        f'<div class="callout {kind}"><b>{escape(title)}</b> {escape(message)}</div>',
        unsafe_allow_html=True,
    )
