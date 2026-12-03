"""Agent de charges HVAC pilotables avec durée et rebond limités."""

from __future__ import annotations

import json

from ..models import DERState, Setpoint
from .base_agent import DERAgent


class HVACAgent(DERAgent):
    """Réduit temporairement la consommation sans dépasser les limites configurées."""

    device_type = "hvac"

    def apply_constraints(self, setpoint: Setpoint, **kwargs: object) -> DERState:
        dt_minutes = float(kwargs.get("dt_minutes", 15.0))
        baseline_kw = float(kwargs.get("baseline_kw", self._device().p_max_kw))
        if dt_minutes <= 0 or baseline_kw < 0:
            raise ValueError("dt_minutes doit être positif et baseline_kw non négatif")
        device = self._device()
        params = json.loads(device.params_json)
        max_reduction = float(params.get("max_reduction_fraction", 0.18))
        max_duration = float(params.get("max_duration_minutes", 45.0))
        rebound = float(params.get("rebound_fraction", 0.05))
        if not 0 <= max_reduction <= 1 or max_duration < 0 or rebound < 0:
            raise ValueError("Paramètres HVAC invalides")

        previous = self.read_state()
        curtailed_minutes = 0.0
        if previous is not None and previous.status.startswith("curtailed:"):
            curtailed_minutes = float(previous.status.partition(":")[2])
        request_kw = max(0.0, min(setpoint.p_kw, baseline_kw, device.p_max_kw))
        if curtailed_minutes >= max_duration:
            actual_kw = min(device.p_max_kw, baseline_kw * (1.0 + rebound))
            status = "rebound"
        else:
            minimum_kw = baseline_kw * (1.0 - max_reduction)
            actual_kw = max(minimum_kw, request_kw)
            curtailed = actual_kw < baseline_kw
            if curtailed:
                curtailed_minutes = min(max_duration, curtailed_minutes + dt_minutes)
            else:
                curtailed_minutes = 0.0
            status = f"curtailed:{curtailed_minutes:g}" if curtailed else "normal"
        state = DERState(
            device_id=self.device_id,
            device_type=self.device_type,
            ts=setpoint.ts,
            p_kw=actual_kw,
            status=status,
        )
        return self.publish_state(state)
