"""Couche d'accès aux données, configurée par défaut sur SQLite."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .models import DERState, Setpoint


class Base(DeclarativeBase):
    """Base déclarative des tables persistées."""


class Device(Base):
    """Caractéristiques statiques d'un équipement DER."""

    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    type: Mapped[str] = mapped_column(String(30), index=True)
    site: Mapped[str] = mapped_column(String(100))
    p_max_kw: Mapped[float] = mapped_column(Float)
    capacity_kwh: Mapped[float] = mapped_column(Float, default=0.0)
    params_json: Mapped[str] = mapped_column(String, default="{}")


class StateRecord(Base):
    """État mesuré d'un équipement à un instant donné."""

    __tablename__ = "states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    device_id: Mapped[str] = mapped_column(String(100), index=True)
    p_kw: Mapped[float] = mapped_column(Float)
    soc: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="available")


class ForecastRecord(Base):
    """Valeur d'une prévision et de son horizon."""

    __tablename__ = "forecasts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    horizon: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    value: Mapped[float] = mapped_column(Float)
    mae: Mapped[float | None] = mapped_column(Float, nullable=True)


class SetpointRecord(Base):
    """Consigne appliquée ou envoyée à un équipement."""

    __tablename__ = "setpoints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    device_id: Mapped[str] = mapped_column(String(100), index=True)
    p_kw: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(String(255))
    signature: Mapped[str] = mapped_column(String(128), default="")


class GridMetric(Base):
    """Mesures synthétiques agrégées du réseau."""

    __tablename__ = "grid_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    voltage_pu: Mapped[float] = mapped_column(Float)
    freq_hz: Mapped[float] = mapped_column(Float)
    transformer_load_pct: Mapped[float] = mapped_column(Float)
    total_kw: Mapped[float] = mapped_column(Float)


class EventRecord(Base):
    """Événement applicatif ou d'audit."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    level: Mapped[str] = mapped_column(String(20), index=True)
    message: Mapped[str] = mapped_column(String(500))


class KPIRecord(Base):
    """Indicateur calculé pendant une exécution de simulation."""

    __tablename__ = "kpis"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(100), index=True)
    name: Mapped[str] = mapped_column(String(100), index=True)
    value: Mapped[float] = mapped_column(Float)


class SavedScenario(Base):
    """Paramètres nommés d'un scénario sauvegardé depuis le dashboard."""

    __tablename__ = "saved_scenarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    params_json: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


def create_database(url: str | None = None) -> sessionmaker[Session]:
    """Crée le schéma et renvoie une fabrique de sessions."""
    database_url = url or os.getenv("IDER_DATABASE_URL", "sqlite:///ider.db")
    engine = create_engine(database_url, future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_session(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Fournit une session avec fermeture garantie."""
    with factory() as session:
        yield session


def save_state(session: Session, state: DERState) -> StateRecord:
    """Persiste un état DER et renvoie son enregistrement ORM."""
    record = StateRecord(
        ts=state.ts,
        device_id=state.device_id,
        p_kw=state.p_kw,
        soc=state.soc,
        status=state.status,
    )
    session.add(record)
    session.flush()
    return record


def save_setpoint(session: Session, setpoint: Setpoint) -> SetpointRecord:
    """Persiste une consigne destinée à un équipement."""
    record = SetpointRecord(
        ts=setpoint.ts,
        device_id=setpoint.device_id,
        p_kw=setpoint.p_kw,
        reason=setpoint.reason,
        signature=setpoint.signature,
    )
    session.add(record)
    session.flush()
    return record


def latest_state(session: Session, device_id: str) -> StateRecord | None:
    """Lit l'état le plus récent d'un équipement."""
    statement = (
        select(StateRecord)
        .where(StateRecord.device_id == device_id)
        .order_by(StateRecord.ts.desc(), StateRecord.id.desc())
        .limit(1)
    )
    return session.scalar(statement)
