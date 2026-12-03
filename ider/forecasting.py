"""Prévision synthétique de la charge et du photovoltaïque."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, IsolationForest
from sklearn.metrics import mean_absolute_error, mean_squared_error

from .data_pipeline import recursive_forecast
from .simulation.profiles import generate_daily_profiles


def detect_anomalies(
    measurements: list[float] | np.ndarray,
    contamination: float = 0.02,
    seed: int = 2026,
) -> np.ndarray:
    """Repère les mesures atypiques par Isolation Forest."""
    values = np.asarray(measurements, dtype=float)
    if values.ndim != 1 or not np.isfinite(values).all():
        raise ValueError("Les mesures doivent former un vecteur fini")
    if not 0 < contamination <= 0.5:
        raise ValueError("contamination doit être dans ]0, 0.5]")
    if values.size < 3 or np.all(values == values[0]):
        return np.zeros(values.size, dtype=bool)
    detector = IsolationForest(
        contamination=contamination,
        random_state=seed,
        n_estimators=100,
    )
    labels = detector.fit_predict(values.reshape(-1, 1))
    return labels == -1


def detect_zscore_anomalies(
    measurements: list[float] | np.ndarray,
    threshold: float = 3.5,
) -> np.ndarray:
    """Repère rapidement les valeurs atypiques avec un z-score robuste."""
    values = np.asarray(measurements, dtype=float)
    if values.ndim != 1 or not np.isfinite(values).all():
        raise ValueError("Les mesures doivent former un vecteur fini")
    if threshold <= 0 or not np.isfinite(threshold):
        raise ValueError("threshold doit être un nombre positif et fini")
    if values.size < 3 or np.all(values == values[0]):
        return np.zeros(values.size, dtype=bool)

    median = float(np.median(values))
    median_absolute_deviation = float(np.median(np.abs(values - median)))
    if median_absolute_deviation > 0:
        scores = 0.6745 * np.abs(values - median) / median_absolute_deviation
    else:
        standard_deviation = float(np.std(values))
        if standard_deviation == 0:
            return np.zeros(values.size, dtype=bool)
        scores = np.abs(values - float(np.mean(values))) / standard_deviation
    return scores > threshold


@dataclass(frozen=True, slots=True)
class ForecastMetrics:
    """Métriques des modèles et du baseline de persistance."""

    load_mae_kw: float
    load_rmse_kw: float
    load_persistence_mae_kw: float
    load_persistence_rmse_kw: float
    pv_mae_kw: float
    pv_rmse_kw: float
    pv_persistence_mae_kw: float
    pv_persistence_rmse_kw: float


@lru_cache(maxsize=2)
def _load_public_forecast_assets(
    project_root: str,
) -> tuple[
    GradientBoostingRegressor,
    GradientBoostingRegressor,
    pd.Series,
    pd.Series,
    dict[str, Any],
]:
    """Charge une seule fois les modèles publics, séries de référence et métriques."""
    root = Path(project_root)
    paths = (
        root / "models" / "load_forecaster_uci.joblib",
        root / "models" / "pv_forecaster_pvgis_tunis.joblib",
        root / "outputs" / "training" / "uci_load_15min.csv",
        root / "outputs" / "training" / "pvgis_tunis_pv_hourly.csv",
        root / "outputs" / "training" / "training_metrics.json",
    )
    missing = [path for path in paths if not path.is_file()]
    if missing:
        missing_list = ", ".join(str(path) for path in missing)
        raise FileNotFoundError(
            "Artefacts publics manquants: "
            f"{missing_list}. Exécutez python train_models.py pour les préparer."
        )

    load_model = joblib.load(paths[0])
    pv_model = joblib.load(paths[1])
    load_history_frame = pd.read_csv(paths[2], index_col=0, parse_dates=True)
    pv_history_frame = pd.read_csv(paths[3], index_col=0, parse_dates=True)
    with paths[4].open(encoding="utf-8") as metrics_file:
        report = json.load(metrics_file)
    if "load_kw" not in load_history_frame or "pv_kw_per_kwp" not in pv_history_frame:
        raise ValueError("Les séries publiques entraînées ont un format inattendu")
    if "load_model" not in report or "pv_model" not in report:
        raise ValueError("Le rapport public ne contient pas les métriques attendues")
    return (
        load_model,
        pv_model,
        load_history_frame["load_kw"].dropna().astype(float),
        pv_history_frame["pv_kw_per_kwp"].dropna().astype(float),
        report,
    )


class PublicForecastEngine:
    """Applique les modèles UCI/PVGIS préentraînés à l'échelle du site simulé."""

    def __init__(
        self,
        *,
        project_root: Path,
        site_base_load_kw: float,
        pv_capacity_kw: float,
    ) -> None:
        if site_base_load_kw <= 0 or pv_capacity_kw < 0:
            raise ValueError("L'échelle du site doit avoir une charge positive et un PV non négatif")
        (
            self._load_model,
            self._pv_model,
            self._load_history,
            self._pv_history,
            report,
        ) = _load_public_forecast_assets(str(project_root.resolve()))
        load_reference_mean = float(self._load_history.mean())
        if not np.isfinite(load_reference_mean) or load_reference_mean <= 0:
            raise ValueError("La série UCI de référence n'a pas de moyenne exploitable")
        self._load_scale = site_base_load_kw / load_reference_mean
        self._pv_capacity_kw = pv_capacity_kw
        load_report = report["load_model"]
        pv_report = report["pv_model"]
        self.metrics = ForecastMetrics(
            load_mae_kw=float(load_report["mae"]) * self._load_scale,
            load_rmse_kw=float(load_report["rmse"]) * self._load_scale,
            load_persistence_mae_kw=float(load_report["persistence_mae"])
            * self._load_scale,
            load_persistence_rmse_kw=float(load_report["persistence_rmse"])
            * self._load_scale,
            pv_mae_kw=float(pv_report["mae"]) * pv_capacity_kw,
            pv_rmse_kw=float(pv_report["rmse"]) * pv_capacity_kw,
            pv_persistence_mae_kw=float(pv_report["persistence_mae"])
            * pv_capacity_kw,
            pv_persistence_rmse_kw=float(pv_report["persistence_rmse"])
            * pv_capacity_kw,
        )

    def forecast_horizon(
        self,
        horizon_hours: int = 24,
        start_time: datetime | None = None,
        step_minutes: int = 15,
    ) -> pd.DataFrame:
        """Prévoit puis normalise charge et PV sur l'horizon demandé."""
        if horizon_hours <= 0 or step_minutes <= 0 or 60 % step_minutes != 0:
            raise ValueError("L'horizon et le pas de prévision sont invalides")
        start = pd.Timestamp(start_time or datetime(2026, 1, 1))
        step_delta = pd.Timedelta(minutes=step_minutes)
        load_history = self._load_history.copy()
        load_history.index = load_history.index + (
            start - step_delta - load_history.index[-1]
        )
        load_prediction = recursive_forecast(
            self._load_model,
            load_history,
            frequency=f"{step_minutes}min",
            periods_per_day=1440 // step_minutes,
            horizon_hours=horizon_hours,
        )

        start_hour = start.floor("h")
        pv_history = self._pv_history.copy()
        pv_history.index = pv_history.index + (
            start_hour - pd.Timedelta(hours=1) - pv_history.index[-1]
        )
        pv_hourly = recursive_forecast(
            self._pv_model,
            pv_history,
            frequency="1h",
            periods_per_day=24,
            horizon_hours=horizon_hours,
        )
        timestamps = pd.date_range(
            start=start,
            periods=horizon_hours * 60 // step_minutes,
            freq=step_delta,
        )
        pv_values = (
            pv_hourly.reindex(timestamps, method="ffill")
            .fillna(0.0)
            .to_numpy(dtype=float)
            * self._pv_capacity_kw
        )
        load_values = load_prediction.to_numpy(dtype=float) * self._load_scale
        hour_of_day = timestamps.hour.to_numpy() + timestamps.minute.to_numpy() / 60.0
        solar_envelope = np.maximum(0.0, np.sin(np.pi * (hour_of_day - 6.0) / 12.0))
        pv_values = np.minimum(pv_values, self._pv_capacity_kw * solar_envelope)
        return pd.DataFrame(
            {
                "ts": timestamps,
                "load_forecast_kw": np.maximum(load_values, 0.0),
                "pv_forecast_kw": np.clip(pv_values, 0.0, self._pv_capacity_kw),
                "net_load_forecast_kw": np.maximum(load_values, 0.0)
                - np.clip(pv_values, 0.0, self._pv_capacity_kw),
            }
        )


class ForecastEngine:
    """Entraîne des modèles de démonstration et prévoit le prochain horizon."""

    def __init__(
        self,
        seed: int = 2026,
        train_days: int = 30,
        test_days: int = 7,
        step_minutes: int = 15,
        base_load_kw: float = 600.0,
        evening_peak_kw: float = 400.0,
        pv_capacity_kw: float = 400.0,
        estimators: int = 80,
        peak_hour: float = 19.0,
    ) -> None:
        if train_days < 1 or test_days < 1:
            raise ValueError("train_days et test_days doivent être positifs")
        if step_minutes <= 0 or 1440 % step_minutes != 0:
            raise ValueError("step_minutes doit diviser 1440")
        if estimators < 1:
            raise ValueError("estimators doit être positif")
        self.seed = seed
        self.train_days = train_days
        self.test_days = test_days
        self.step_minutes = step_minutes
        self.base_load_kw = base_load_kw
        self.evening_peak_kw = evening_peak_kw
        self.pv_capacity_kw = pv_capacity_kw
        self.estimators = estimators
        if not 0 <= peak_hour < 24:
            raise ValueError("peak_hour doit être compris entre 0 et 24")
        self.peak_hour = peak_hour
        self.metrics: ForecastMetrics | None = None
        self._load_model: GradientBoostingRegressor | None = None
        self._pv_model: GradientBoostingRegressor | None = None
        self._history: pd.DataFrame | None = None
        self._latest_load_kw = 0.0
        self._latest_pv_kw = 0.0
        self._latest_timestamp = None

    @staticmethod
    def _add_features(frame: pd.DataFrame) -> pd.DataFrame:
        """Ajoute les variables cycliques et les retards de 15 minutes."""
        features = pd.DataFrame(index=frame.index)
        hour = frame["hour"].to_numpy()
        day_index = frame["day_index"].to_numpy()
        features["hour_sin"] = np.sin(2.0 * np.pi * hour / 24.0)
        features["hour_cos"] = np.cos(2.0 * np.pi * hour / 24.0)
        features["weekday_sin"] = np.sin(2.0 * np.pi * day_index / 7.0)
        features["weekday_cos"] = np.cos(2.0 * np.pi * day_index / 7.0)
        features["load_lag_kw"] = frame["base_load_kw"].shift(1)
        features["pv_lag_kw"] = frame["pv_available_kw"].shift(1)
        return features

    def train(self) -> ForecastMetrics:
        """Entraîne les modèles sur 30 jours par défaut et évalue sur 7 jours."""
        profiles: list[pd.DataFrame] = []
        periods_per_day = 1440 // self.step_minutes
        for day_index in range(self.train_days + self.test_days):
            daily = generate_daily_profiles(
                seed=self.seed + day_index,
                step_minutes=self.step_minutes,
                base_load_kw=self.base_load_kw,
                evening_peak_kw=self.evening_peak_kw,
                pv_capacity_kw=self.pv_capacity_kw,
                peak_hour=self.peak_hour,
            )
            daily["day_index"] = day_index
            daily["ts"] = pd.Timestamp("2026-01-01") + pd.to_timedelta(
                day_index * 1440 + np.arange(periods_per_day) * self.step_minutes,
                unit="minutes",
            )
            profiles.append(daily)
        history = pd.concat(profiles, ignore_index=True)
        features = self._add_features(history)
        features["load_lag_kw"] = features["load_lag_kw"].fillna(
            float(history.iloc[0]["base_load_kw"])
        )
        features["pv_lag_kw"] = features["pv_lag_kw"].fillna(
            float(history.iloc[0]["pv_available_kw"])
        )
        split_index = self.train_days * periods_per_day
        train_x, test_x = features.iloc[:split_index], features.iloc[split_index:]
        train = history.iloc[:split_index]
        test = history.iloc[split_index:]

        model_options = {
            "n_estimators": self.estimators,
            "max_depth": 2,
            "learning_rate": 0.05,
            "loss": "huber",
            "random_state": self.seed,
        }
        self._load_model = GradientBoostingRegressor(**model_options)
        self._pv_model = GradientBoostingRegressor(**model_options)
        self._load_model.fit(train_x, train["base_load_kw"])
        self._pv_model.fit(train_x, train["pv_available_kw"])

        load_prediction = self._load_model.predict(test_x)
        pv_prediction = np.maximum(0.0, self._pv_model.predict(test_x))
        load_persistence = test_x["load_lag_kw"].to_numpy()
        pv_persistence = test_x["pv_lag_kw"].to_numpy()
        load_actual = test["base_load_kw"].to_numpy()
        pv_actual = test["pv_available_kw"].to_numpy()
        self.metrics = ForecastMetrics(
            load_mae_kw=float(mean_absolute_error(load_actual, load_prediction)),
            load_rmse_kw=float(np.sqrt(mean_squared_error(load_actual, load_prediction))),
            load_persistence_mae_kw=float(mean_absolute_error(load_actual, load_persistence)),
            load_persistence_rmse_kw=float(np.sqrt(mean_squared_error(load_actual, load_persistence))),
            pv_mae_kw=float(mean_absolute_error(pv_actual, pv_prediction)),
            pv_rmse_kw=float(np.sqrt(mean_squared_error(pv_actual, pv_prediction))),
            pv_persistence_mae_kw=float(mean_absolute_error(pv_actual, pv_persistence)),
            pv_persistence_rmse_kw=float(np.sqrt(mean_squared_error(pv_actual, pv_persistence))),
        )
        self._history = history
        self._latest_load_kw = float(history.iloc[-1]["base_load_kw"])
        self._latest_pv_kw = float(history.iloc[-1]["pv_available_kw"])
        self._latest_timestamp = pd.Timestamp(history.iloc[-1]["ts"]).to_pydatetime()
        return self.metrics

    def forecast_horizon(
        self,
        horizon_hours: int = 24,
        start_time: datetime | None = None,
    ) -> pd.DataFrame:
        """Prévoit charge et PV par pas pour l'horizon demandé."""
        if self._load_model is None or self._pv_model is None or self._latest_timestamp is None:
            raise RuntimeError("Les modèles doivent être entraînés avant la prévision")
        if horizon_hours <= 0:
            raise ValueError("horizon_hours doit être positif")

        steps = horizon_hours * 60 // self.step_minutes
        if steps < 1 or steps * self.step_minutes != horizon_hours * 60:
            raise ValueError("L'horizon doit être un multiple du pas de simulation")
        last_load, last_pv = self._latest_load_kw, self._latest_pv_kw
        timestamps: list[object] = []
        predicted_load: list[float] = []
        predicted_pv: list[float] = []
        start = start_time or self._latest_timestamp + timedelta(minutes=self.step_minutes)
        for step in range(steps):
            ts = start + timedelta(minutes=step * self.step_minutes)
            hour = ts.hour + ts.minute / 60.0
            day_index = self.train_days + self.test_days + step // (1440 // self.step_minutes)
            features = pd.DataFrame(
                [
                    {
                        "hour_sin": np.sin(2.0 * np.pi * hour / 24.0),
                        "hour_cos": np.cos(2.0 * np.pi * hour / 24.0),
                        "weekday_sin": np.sin(2.0 * np.pi * day_index / 7.0),
                        "weekday_cos": np.cos(2.0 * np.pi * day_index / 7.0),
                        "load_lag_kw": last_load,
                        "pv_lag_kw": last_pv,
                    }
                ]
            )
            load_kw = max(0.0, float(self._load_model.predict(features)[0]))
            solar_envelope = max(0.0, float(np.sin(np.pi * (hour - 6.0) / 12.0)))
            pv_kw = min(
                self.pv_capacity_kw * solar_envelope,
                max(0.0, float(self._pv_model.predict(features)[0])),
            )
            timestamps.append(ts)
            predicted_load.append(load_kw)
            predicted_pv.append(pv_kw)
            last_load, last_pv = load_kw, pv_kw

        return pd.DataFrame(
            {
                "ts": timestamps,
                "load_forecast_kw": predicted_load,
                "pv_forecast_kw": predicted_pv,
                "net_load_forecast_kw": np.asarray(predicted_load) - np.asarray(predicted_pv),
            }
        )


@lru_cache(maxsize=32)
def get_trained_forecast_engine(
    seed: int,
    train_days: int,
    test_days: int,
    step_minutes: int,
    base_load_kw: float,
    evening_peak_kw: float,
    pv_capacity_kw: float,
    estimators: int,
    peak_hour: float,
) -> ForecastEngine:
    """Réutilise un modèle synthétique entraîné pour une configuration de prévision."""
    engine = ForecastEngine(
        seed=seed,
        train_days=train_days,
        test_days=test_days,
        step_minutes=step_minutes,
        base_load_kw=base_load_kw,
        evening_peak_kw=evening_peak_kw,
        pv_capacity_kw=pv_capacity_kw,
        estimators=estimators,
        peak_hour=peak_hour,
    )
    engine.train()
    return engine
