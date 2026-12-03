"""Agent de stockage par batterie avec limites de SOC et rendement."""

from __future__ import annotations

import json

from ..models import DERState, Setpoint
from .base_agent import DERAgent


class BESSAgent(DERAgent):
    """Applique limites de puissance, de SOC et rendement aller-retour."""

    device_type = "bess"

    def apply_constraints(self, setpoint: Setpoint, **kwargs: object) -> DERState:
        dt_hours = float(kwargs.get("dt_hours", 0.25))
        if dt_hours <= 0:
            raise ValueError("dt_hours doit être positif")
        device = self._device()
        params = json.loads(device.params_json)
        soc_min = float(params.get("soc_min", 0.10))
        soc_max = float(params.get("soc_max", 0.90))
        initial_soc = float(params.get("initial_soc", 0.50))
        round_trip_efficiency = float(params.get("round_trip_efficiency", 0.90))
        if not 0 <= soc_min < soc_max <= 1:
            raise ValueError("Les bornes de SOC doivent être ordonnées dans [0, 1]")
        if not 0 < round_trip_efficiency <= 1:
            raise ValueError("Le rendement aller-retour doit être dans ]0, 1]")

        previous = self.read_state()
        soc = previous.soc if previous is not None and previous.soc is not None else initial_soc
        efficiency = round_trip_efficiency**0.5
        requested_kw = max(-device.p_max_kw, min(device.p_max_kw, setpoint.p_kw))
        if device.capacity_kwh == 0:
            actual_kw = 0.0
            next_soc = soc
        elif requested_kw >= 0:
            max_charge_kw = (soc_max - soc) * device.capacity_kwh / (efficiency * dt_hours)
            actual_kw = min(requested_kw, max(0.0, max_charge_kw))
            next_soc = soc + actual_kw * dt_hours * efficiency / device.capacity_kwh
        else:
            max_discharge_kw = (soc - soc_min) * device.capacity_kwh * efficiency / dt_hours
            actual_kw = -min(-requested_kw, max(0.0, max_discharge_kw))
            next_soc = soc + actual_kw * dt_hours / (efficiency * device.capacity_kwh)

        state = DERState(
            device_id=self.device_id,
            device_type=self.device_type,
            ts=setpoint.ts,
            p_kw=actual_kw,
            soc=min(soc_max, max(soc_min, next_soc)),
            status="charging" if actual_kw > 0 else "discharging" if actual_kw < 0 else "idle",
        )
        return self.publish_state(state)
