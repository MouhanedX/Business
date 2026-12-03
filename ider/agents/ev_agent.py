"""Agent de flotte de véhicules électriques et planification des échéances."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..models import DERState, Setpoint
from .base_agent import DERAgent


@dataclass(slots=True)
class EVVehicle:
    """Besoin énergétique et fenêtre de raccordement d'un véhicule."""

    vehicle_id: str
    arrival: datetime
    departure: datetime
    required_kwh: float
    charger_p_max_kw: float
    delivered_kwh: float = 0.0

    @property
    def remaining_kwh(self) -> float:
        """Énergie non encore livrée."""
        return max(0.0, self.required_kwh - self.delivered_kwh)


class EVAgent(DERAgent):
    """Borne/flotte EV avec puissance plafonnée et recharge avant départ."""

    device_type = "ev"

    def apply_constraints(self, setpoint: Setpoint, **kwargs: object) -> DERState:
        device = self._device()
        connected_vehicles = int(kwargs.get("connected_vehicles", 1))
        if connected_vehicles < 0:
            raise ValueError("connected_vehicles ne peut pas être négatif")
        requested_kw = max(0.0, setpoint.p_kw)
        fleet_limit_kw = float(kwargs.get("fleet_limit_kw", device.p_max_kw))
        actual_kw = min(requested_kw, fleet_limit_kw, device.p_max_kw)
        state = DERState(
            device_id=self.device_id,
            device_type=self.device_type,
            ts=setpoint.ts,
            p_kw=actual_kw if connected_vehicles else 0.0,
            status="charging" if connected_vehicles and actual_kw else "waiting",
        )
        return self.publish_state(state)

    @staticmethod
    def schedule_fleet_step(
        vehicles: list[EVVehicle],
        now: datetime,
        step_hours: float,
    ) -> dict[str, float]:
        """Calcule une puissance par EV garantissant le besoin à l'heure de départ."""
        if step_hours <= 0:
            raise ValueError("step_hours doit être positif")
        schedule: dict[str, float] = {}
        for vehicle in vehicles:
            if vehicle.arrival <= now < vehicle.departure and vehicle.remaining_kwh > 0:
                time_left = max(
                    step_hours,
                    (vehicle.departure - now).total_seconds() / 3600.0,
                )
                required_kw = vehicle.remaining_kwh / time_left
                schedule[vehicle.vehicle_id] = min(
                    vehicle.charger_p_max_kw,
                    required_kw,
                    vehicle.remaining_kwh / step_hours,
                )
            else:
                schedule[vehicle.vehicle_id] = 0.0
        return schedule

    @staticmethod
    def deliver_step(vehicles: list[EVVehicle], schedule_kw: dict[str, float], step_hours: float) -> None:
        """Met à jour l'énergie livrée selon une étape de simulation."""
        if step_hours <= 0:
            raise ValueError("step_hours doit être positif")
        for vehicle in vehicles:
            power_kw = max(0.0, schedule_kw.get(vehicle.vehicle_id, 0.0))
            vehicle.delivered_kwh = min(
                vehicle.required_kwh,
                vehicle.delivered_kwh + power_kw * step_hours,
            )
