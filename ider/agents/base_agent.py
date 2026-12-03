"""Comportements partagés par les agents d'équipements DER."""

from __future__ import annotations

from abc import ABC, abstractmethod
from sqlalchemy.orm import Session, sessionmaker

from ..db import Device, latest_state, save_setpoint, save_state
from ..models import DERState, Setpoint


class DERAgent(ABC):
    """Agent connecté à la DB; son état persistant est la source de vérité."""

    device_type = "der"

    def __init__(self, device_id: str, session_factory: sessionmaker[Session]) -> None:
        self.device_id = device_id
        self.session_factory = session_factory

    def _device(self) -> Device:
        """Relit les caractéristiques du dispositif depuis la DB."""
        with self.session_factory() as session:
            device = session.get(Device, self.device_id)
            if device is None:
                raise LookupError(f"Équipement DER introuvable: {self.device_id}")
            return device

    def read_state(self) -> DERState | None:
        """Relit l'état le plus récent dans la DB."""
        with self.session_factory() as session:
            record = latest_state(session, self.device_id)
            if record is None:
                return None
            device = session.get(Device, self.device_id)
            if device is None:
                raise LookupError(f"Équipement DER introuvable: {self.device_id}")
            return DERState(
                device_id=record.device_id,
                device_type=device.type,
                ts=record.ts,
                p_kw=record.p_kw,
                soc=record.soc,
                status=record.status,
            )

    def publish_state(self, state: DERState) -> DERState:
        """Persiste l'état observé de l'équipement."""
        if state.device_id != self.device_id or state.device_type != self.device_type:
            raise ValueError("L'état publié ne correspond pas à cet agent")
        with self.session_factory() as session:
            save_state(session, state)
            session.commit()
        return state

    def receive_setpoint(self, setpoint: Setpoint) -> Setpoint:
        """Enregistre la consigne reçue dans la base de données."""
        if setpoint.device_id != self.device_id:
            raise ValueError("La consigne vise un autre équipement")
        with self.session_factory() as session:
            save_setpoint(session, setpoint)
            session.commit()
        return setpoint

    @abstractmethod
    def apply_constraints(self, setpoint: Setpoint, **kwargs: object) -> DERState:
        """Applique les contraintes physiques puis publie l'état résultant."""
