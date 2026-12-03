"""Agent de production photovoltaïque."""

from __future__ import annotations

import json

from ..models import DERState, Setpoint
from .base_agent import DERAgent


class PVAgent(DERAgent):
    """Limite la production à la puissance PV disponible."""

    device_type = "pv"

    def apply_constraints(self, setpoint: Setpoint, **kwargs: object) -> DERState:
        irradiance = float(kwargs.get("irradiance_pu", 1.0))
        if not 0.0 <= irradiance <= 1.5:
            raise ValueError("L'irradiance doit être comprise entre 0 et 1,5 pu")
        device = self._device()
        params = json.loads(device.params_json)
        nameplate_kw = float(params.get("nameplate_kw", device.p_max_kw))
        available_kw = max(0.0, nameplate_kw * irradiance)
        requested_generation_kw = max(0.0, -setpoint.p_kw)
        generation_kw = min(requested_generation_kw, available_kw, device.p_max_kw)
        state = DERState(
            device_id=self.device_id,
            device_type=self.device_type,
            ts=setpoint.ts,
            p_kw=-generation_kw,
            status="producing" if generation_kw else "standby",
        )
        return self.publish_state(state)
