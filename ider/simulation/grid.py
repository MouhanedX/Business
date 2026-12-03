"""Modèle électrique simplifié pour le transformateur de distribution."""

from __future__ import annotations

from datetime import datetime

from ..models import GridState


class DistributionGrid:
    """Calcule des indicateurs de réseau à partir de la puissance agrégée."""

    def __init__(
        self,
        transformer_capacity_kva: float,
        power_factor: float = 0.95,
        nominal_voltage_pu: float = 1.0,
        nominal_frequency_hz: float = 50.0,
        voltage_sensitivity_per_kw: float = 0.000025,
        frequency_sensitivity_per_kw: float = 0.00008,
        reference_load_kw: float = 500.0,
    ) -> None:
        if transformer_capacity_kva <= 0:
            raise ValueError("La capacité du transformateur doit être positive")
        if not 0 < power_factor <= 1:
            raise ValueError("Le facteur de puissance doit être dans ]0, 1]")
        self.transformer_capacity_kva = transformer_capacity_kva
        self.power_factor = power_factor
        self.nominal_voltage_pu = nominal_voltage_pu
        self.nominal_frequency_hz = nominal_frequency_hz
        self.voltage_sensitivity_per_kw = voltage_sensitivity_per_kw
        self.frequency_sensitivity_per_kw = frequency_sensitivity_per_kw
        self.reference_load_kw = reference_load_kw

    def measure(self, ts: datetime, total_kw: float) -> GridState:
        """Retourne tension, fréquence et taux de charge synthétiques."""
        apparent_power_kva = abs(total_kw) / self.power_factor
        loading_pct = apparent_power_kva / self.transformer_capacity_kva * 100.0
        deviation_kw = total_kw - self.reference_load_kw
        return GridState(
            ts=ts,
            voltage_pu=self.nominal_voltage_pu
            - deviation_kw * self.voltage_sensitivity_per_kw,
            freq_hz=self.nominal_frequency_hz
            - deviation_kw * self.frequency_sensitivity_per_kw,
            transformer_load_pct=loading_pct,
            total_kw=total_kw,
        )
