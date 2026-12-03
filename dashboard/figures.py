"""Graphiques et exports du tableau de bord."""

from __future__ import annotations

from io import BytesIO
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from PIL import Image, ImageDraw, ImageFont
from plotly.subplots import make_subplots

from dashboard.theme import SERIES, UI_COLORS, fr, style_figure
from ider.business import BusinessKPIs, calculate_business_model_revenue


def _limit_line(figure: go.Figure, limit_kw: float, **position: int) -> None:
    """Trace la limite active du transformateur."""
    figure.add_hline(
        y=limit_kw,
        line={"color": SERIES["limit"], "width": 2, "dash": "dot"},
        annotation_text=f"Limite du transformateur {fr(limit_kw, 0, 'kW')}",
        annotation_position="top left",
        annotation_font={"size": 14, "color": SERIES["limit"]},
        **position,
    )


def load_figure(frame: pd.DataFrame, limit_kw: float) -> go.Figure:
    """Courbe principale : charge sans et avec iDER face à la limite."""
    figure = go.Figure()
    figure.add_scatter(
        x=frame["ts"], y=frame["peak_before_kw"], name="Sans iDER", mode="lines",
        line={"color": SERIES["before"], "width": 2, "dash": "dash"},
        hovertemplate="%{y:,.0f} kW",
    )
    figure.add_scatter(
        x=frame["ts"], y=frame["peak_after_kw"], name="Avec iDER", mode="lines",
        line={"color": SERIES["after"], "width": 3}, hovertemplate="%{y:,.0f} kW",
    )
    _limit_line(figure, limit_kw)
    figure.update_yaxes(title_text="Puissance (kW)", rangemode="tozero")
    figure.update_xaxes(tickformat="%H h", hoverformat="%H:%M")
    return style_figure(figure, 430)


def peak_contributions(frame: pd.DataFrame) -> tuple[pd.Timestamp, dict[str, float]]:
    """Mesure la contribution de chaque ressource au pas du pic initial."""
    row = frame.loc[frame["peak_before_kw"].idxmax()]
    return row["ts"], {
        "bess": -float(row["bess_kw"]),
        "ev": float(row["ev_baseline_kw"] - row["ev_kw"]),
        "hvac": float(row["hvac_baseline_kw"] - row["hvac_kw"]),
    }


def contribution_figure(contributions: dict[str, float]) -> go.Figure:
    """Barres des réductions par ressource."""
    names = {"bess": "Batterie", "ev": "EV", "hvac": "Clim."}
    keys = list(contributions)
    figure = go.Figure(
        go.Bar(
            x=[names[key] for key in keys],
            y=[contributions[key] for key in keys],
            marker_color=[SERIES[key] for key in keys],
            width=0.5,
            text=[fr(contributions[key], 0, "kW") for key in keys],
            textposition="outside",
            textfont={"size": 15, "color": UI_COLORS["text"]},
            cliponaxis=False,
            constraintext="none",
            hovertemplate="%{x} : %{y:,.1f} kW<extra></extra>",
        )
    )
    figure.update_yaxes(title_text="Réduction (kW)", rangemode="tozero")
    figure.update_xaxes(tickangle=0)
    style_figure(figure, 430, legend=False)
    return figure.update_layout(hovermode="closest")


def timeseries_figure(
    frame: pd.DataFrame,
    highlighted: str | None = None,
    transformer_limit_kw: float | None = None,
) -> go.Figure:
    """Construit les cinq graphiques du scénario et filtre le mode choisi."""
    figure = make_subplots(
        rows=5, cols=1, shared_xaxes=True, vertical_spacing=0.055,
        row_heights=[0.34, 0.165, 0.165, 0.165, 0.165],
        subplot_titles=(
            "Charge totale (kW)",
            "Niveau de charge de la batterie (SOC)",
            "Recharge des véhicules électriques (kW)",
            "Climatisation pilotable (kW)",
            "Tension du réseau (pu)",
        ),
    )
    figure.update_annotations(font_size=15)
    if highlighted in (None, "Comparer les deux", "Sans iDER"):
        figure.add_scatter(
            x=frame["ts"], y=frame["peak_before_kw"], name="Sans iDER",
            line={"color": SERIES["before"], "width": 2, "dash": "dash"}, row=1, col=1,
        )
    if highlighted in (None, "Comparer les deux", "Avec iDER"):
        figure.add_scatter(
            x=frame["ts"], y=frame["peak_after_kw"], name="Avec iDER",
            line={"color": SERIES["after"], "width": 3}, row=1, col=1,
        )
    if transformer_limit_kw is not None:
        _limit_line(figure, transformer_limit_kw, row=1, col=1)
    for row, column, label, color in (
        (2, "bess_soc", "SOC BESS", "bess"),
        (3, "ev_kw", "Puissance EV (kW)", "ev"),
        (4, "hvac_kw", "Puissance HVAC (kW)", "hvac"),
        (5, "voltage_pu", "Tension (pu)", "voltage"),
    ):
        figure.add_scatter(
            x=frame["ts"], y=frame[column], name=label, showlegend=False,
            line={"color": SERIES[color], "width": 2}, row=row, col=1,
        )
    style_figure(figure, 1150)
    figure.update_layout(margin={"t": 90}, legend={"y": 1.035})
    figure.update_yaxes(range=[0, 1], tickformat=".0%", row=2, col=1)
    figure.update_yaxes(range=[0.94, 1.06], row=5, col=1)
    figure.update_xaxes(tickformat="%H h", hoverformat="%H:%M")
    return figure


def resources_figure(frame: pd.DataFrame, step: int) -> go.Figure:
    """Puissance de chaque ressource avec le pas sélectionné."""
    figure = go.Figure()
    for column, label, color in (
        ("bess_kw", "Batterie", "bess"),
        ("ev_kw", "EV", "ev"),
        ("hvac_kw", "Climatisation", "hvac"),
        ("pv_kw", "Production PV", "pv"),
    ):
        figure.add_scatter(
            x=frame["ts"], y=frame[column], name=label, mode="lines",
            line={"color": SERIES[color], "width": 2}, hovertemplate="%{y:,.0f} kW",
        )
    figure.add_vline(x=frame["ts"].iloc[step], line={"color": UI_COLORS["text"], "width": 2})
    figure.add_hline(y=0, line={"color": "#94A3B8", "width": 1})
    figure.update_yaxes(title_text="Puissance (kW)")
    figure.update_xaxes(tickformat="%H h", hoverformat="%H:%M")
    return style_figure(figure, 400)


def gains_figure(kpis: BusinessKPIs, days_per_month: float, tariff: float) -> go.Figure:
    """Décompose l'économie mensuelle, pertes de batterie comprises."""
    losses = -kpis.battery_loss_kwh_per_day * days_per_month * tariff
    values = [
        kpis.monthly_peak_savings_dt,
        kpis.monthly_peak_plant_savings_dt,
        kpis.monthly_energy_savings_dt - losses,
        losses,
        kpis.monthly_savings_dt,
    ]
    figure = go.Figure(
        go.Waterfall(
            x=["Prime de<br>pointe", "Centrale<br>évitée", "Énergie<br>climatisation",
               "Pertes<br>batterie", "Total"],
            y=values,
            measure=["relative"] * 4 + ["total"],
            text=[fr(value) for value in values],
            textposition="outside",
            textfont={"size": 14, "color": UI_COLORS["text"]},
            cliponaxis=False,
            increasing={"marker": {"color": "#0F9D6E"}},
            decreasing={"marker": {"color": "#B91C1C"}},
            totals={"marker": {"color": "#1D4ED8"}},
            connector={"line": {"color": "#B6C0CF", "width": 1}},
            hovertemplate="%{x} : %{text} DT/mois<extra></extra>",
        )
    )
    figure.update_yaxes(title_text="DT par mois", rangemode="tozero")
    style_figure(figure, 430, legend=False)
    return figure.update_layout(hovermode="closest", margin={"t": 40})


def sharing_figure(kpis: BusinessKPIs, models: dict[str, Any]) -> go.Figure:
    """Compare le partage des gains entre les modèles économiques."""
    shares = [
        calculate_business_model_revenue(
            monthly_savings_dt=kpis.monthly_savings_dt,
            peak_shaved_kw=kpis.peak_shaved_kw,
            config=model,
        )
        for model in models.values()
    ]
    figure = go.Figure()
    for label, attribute, color in (
        ("Agrégateur", "aggregator_monthly_revenue_dt", "#1D4ED8"),
        ("Prosumer", "prosumer_monthly_revenue_dt", "#0B7A55"),
    ):
        values = [getattr(share, attribute) for share in shares]
        figure.add_bar(
            y=list(models), x=values, name=label, orientation="h", width=0.55,
            marker={"color": color, "line": {"color": "#FFFFFF", "width": 2}},
            text=[fr(value, 0, "DT") for value in values], textposition="inside",
            insidetextanchor="middle", textfont={"color": "#FFFFFF", "size": 14},
            textangle=0, hovertemplate="%{y} : %{x:,.0f} DT/mois",
        )
    figure.update_layout(barmode="relative")
    figure.update_yaxes(autorange="reversed")
    figure.update_xaxes(title_text="DT par mois")
    style_figure(figure, 320)
    return figure.update_layout(hovermode="closest")


def sensitivity_figure(data: pd.DataFrame, parameter: str, metric: str, label: str) -> go.Figure:
    """Courbe d'un indicateur en fonction d'un paramètre."""
    values = data[metric].replace([np.inf, -np.inf], np.nan)
    figure = go.Figure(
        go.Scatter(
            x=data[parameter], y=values, mode="lines+markers",
            line={"color": SERIES["after"], "width": 2}, marker={"size": 9},
            hovertemplate="%{y:,.1f}<extra></extra>",
        )
    )
    figure.update_xaxes(title_text=label)
    figure.update_yaxes(rangemode="tozero")
    return style_figure(figure, 300, legend=False)


def comparison_figure(frames: dict[str, pd.DataFrame], limit_kw: float) -> go.Figure:
    """Superpose la charge finale de quatre scénarios au maximum."""
    figure = go.Figure()
    for (name, frame), color in zip(
        frames.items(), ("#1D4ED8", "#0F9D6E", "#D97706", "#7C3AED")
    ):
        figure.add_scatter(
            x=frame["ts"], y=frame["peak_after_kw"], name=name, mode="lines",
            line={"color": color, "width": 2}, hovertemplate="%{y:,.0f} kW",
        )
    _limit_line(figure, limit_kw)
    figure.update_yaxes(title_text="Puissance (kW)", rangemode="tozero")
    figure.update_xaxes(tickformat="%H h", hoverformat="%H:%M")
    return style_figure(figure, 430)


def timeseries_png(frame: pd.DataFrame, width: int = 1400, height: int = 1800) -> bytes:
    """Rend les cinq séries en PNG sans navigateur ni service externe."""
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=24)
    left, right = 95, width - 35
    chart_height = (height - 150) // 5
    series = (
        (
            "Charge (kW) : sans iDER (gris) / avec iDER (bleu)",
            (("peak_before_kw", SERIES["before"]), ("peak_after_kw", SERIES["after"])),
        ),
        ("SOC de la batterie", (("bess_soc", SERIES["bess"]),)),
        ("Recharge EV (kW)", (("ev_kw", SERIES["ev"]),)),
        ("Climatisation (kW)", (("hvac_kw", SERIES["hvac"]),)),
        ("Tension (pu)", (("voltage_pu", SERIES["voltage"]),)),
    )
    sample_indexes = np.linspace(0, len(frame) - 1, min(len(frame), 500), dtype=int)
    for chart_index, (title, columns) in enumerate(series):
        top = 60 + chart_index * chart_height
        plot_top = top + 36
        bottom = top + chart_height - 50
        draw.text((left, top), title, fill=(15, 23, 42), font=font)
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
        else:
            padding = (high - low) * 0.08
        low, high = low - padding, high + padding
        draw.rectangle((left, plot_top, right, bottom), outline=(190, 190, 190), width=1)
        for fraction in np.linspace(0, 1, 5):
            y = bottom - fraction * (bottom - plot_top)
            draw.line((left, y, right, y), fill=(230, 230, 230), width=1)
            tick = low + fraction * (high - low)
            label = f"{tick:.2f}" if high < 10 else f"{tick:.0f}"
            draw.text((left - 8, y), label, fill=(71, 85, 105), font=font, anchor="rm")
        for column, color in columns:
            line_values = frame[column].to_numpy(dtype=float)[sample_indexes]
            points = [
                (
                    int(left + index * (right - left) / max(1, len(line_values) - 1)),
                    int(bottom - (value - low) * (bottom - plot_top) / (high - low)),
                )
                for index, value in enumerate(line_values)
            ]
            if len(points) > 1:
                draw.line(points, fill=color, width=3)
    for index in np.linspace(0, len(frame) - 1, min(9, len(frame)), dtype=int):
        x = left + index * (right - left) / max(1, len(frame) - 1)
        moment = pd.Timestamp(frame["ts"].iloc[index])
        draw.text((x, height - 90), f"{moment:%H:%M}", fill=(71, 85, 105), font=font, anchor="ma")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
