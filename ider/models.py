"""Modèles de données partagés entre les couches de la plateforme."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class DERState:
    """État observé d'une ressource énergétique décentralisée."""

    device_id: str
    device_type: str
    ts: datetime
    p_kw: float
    soc: float | None = None
    status: str = "available"


@dataclass(frozen=True, slots=True)
class Setpoint:
    """Consigne de puissance destinée à un équipement."""

    device_id: str
    ts: datetime
    p_kw: float
    reason: str
    signature: str = ""


@dataclass(frozen=True, slots=True)
class GridState:
    """Mesure synthétique de l'état électrique du réseau."""

    ts: datetime
    voltage_pu: float
    freq_hz: float
    transformer_load_pct: float
    total_kw: float
