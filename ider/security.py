"""Authentification simplifiée des consignes et journal d'audit."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from .db import EventRecord
from .models import Setpoint


class SetpointSigner:
    """Signe et vérifie les consignes avec HMAC-SHA256."""

    def __init__(self, secret: bytes) -> None:
        if len(secret) < 16:
            raise ValueError("La clé HMAC doit contenir au moins 16 octets")
        self._secret = secret

    @classmethod
    def for_demo(cls) -> SetpointSigner:
        """Charge une clé d'environnement ou crée une clé éphémère de démonstration."""
        configured_key = os.getenv("IDER_HMAC_KEY")
        if configured_key:
            return cls(configured_key.encode("utf-8"))
        return cls(secrets.token_bytes(32))

    @staticmethod
    def _payload(setpoint: Setpoint) -> bytes:
        """Sérialise les champs protégés de façon canonique."""
        payload = {
            "device_id": setpoint.device_id,
            "p_kw": setpoint.p_kw,
            "reason": setpoint.reason,
            "ts": setpoint.ts.isoformat(),
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

    def sign(self, setpoint: Setpoint) -> Setpoint:
        """Renvoie une copie de la consigne portant sa signature."""
        signature = hmac.new(self._secret, self._payload(setpoint), hashlib.sha256).hexdigest()
        return Setpoint(
            device_id=setpoint.device_id,
            ts=setpoint.ts,
            p_kw=setpoint.p_kw,
            reason=setpoint.reason,
            signature=signature,
        )

    def verify(self, setpoint: Setpoint) -> bool:
        """Vérifie la signature sans comparaison sensible au temps."""
        expected = hmac.new(self._secret, self._payload(setpoint), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, setpoint.signature)


class AuditLogger:
    """Écrit chaque événement dans la table ``events``."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self.session_factory = session_factory

    def log(self, ts: datetime, level: str, message: str) -> None:
        """Persiste un événement d'exploitation ou de sécurité."""
        with self.session_factory() as session:
            session.add(EventRecord(ts=ts, level=level.upper(), message=message))
            session.commit()
