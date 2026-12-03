"""Téléchargement, préparation et entraînement sur des séries publiques."""

from __future__ import annotations

import json
import math
import shutil
import zipfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error

UCI_URL = (
    "https://archive.ics.uci.edu/static/public/235/"
    "individual+household+electric+power+consumption.zip"
)
PVGIS_URL = "https://re.jrc.ec.europa.eu/api/v5_3/seriescalc"
UCI_MEMBER = "household_power_consumption.txt"


@dataclass(frozen=True, slots=True)
class TrainingResult:
    """Résumé d'une validation chronologique d'un modèle de prévision."""

    model_name: str
    target_unit: str
    frequency: str
    samples_total: int
    samples_train: int
    samples_test: int
    final_model_samples: int
    train_start: str
    train_end: str
    test_start: str
    test_end: str
    mae: float
    rmse: float
    persistence_mae: float
    persistence_rmse: float


def _download(url: str, destination: Path, timeout_seconds: int = 120) -> Path:
    """Télécharge un fichier vers un temporaire puis le renomme atomiquement."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size > 0:
        return destination
    temporary = destination.with_suffix(destination.suffix + ".part")
    request = Request(url, headers={"User-Agent": "iDER-AI-Orchestrator/1.0"})
    try:
        with urlopen(request, timeout=timeout_seconds) as response, temporary.open("wb") as file:
            shutil.copyfileobj(response, file)
        if temporary.stat().st_size == 0:
            raise ValueError(f"Téléchargement vide: {url}")
        temporary.replace(destination)
    except (OSError, URLError, TimeoutError, ValueError) as error:
        if temporary.exists():
            temporary.unlink()
        raise RuntimeError(f"Échec du téléchargement {url}: {error}") from error
    return destination


def download_public_datasets(
    raw_dir: Path,
    *,
    latitude: float,
    longitude: float,
    start_year: int,
    end_year: int,
) -> tuple[Path, Path]:
    """Télécharge UCI et une série solaire PVGIS pour le point configuré."""
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("Coordonnées latitude/longitude invalides")
    if start_year < 2005 or end_year < start_year:
        raise ValueError("Période PVGIS invalide")

    uci_path = _download(UCI_URL, raw_dir / "uci_household_power.zip")
    pvgis_parameters = urlencode(
        {
            "lat": latitude,
            "lon": longitude,
            "startyear": start_year,
            "endyear": end_year,
            "outputformat": "json",
            "pvcalculation": 1,
            "peakpower": 1,
            "loss": 14,
        }
    )
    pvgis_url = f"{PVGIS_URL}?{pvgis_parameters}"
    pvgis_filename = (
        f"pvgis_{latitude:.4f}_{longitude:.4f}_{start_year}_{end_year}.json"
    )
    pvgis_path = _download(pvgis_url, raw_dir / pvgis_filename)
    try:
        with pvgis_path.open(encoding="utf-8") as file:
            payload = json.load(file)
        if not payload.get("outputs", {}).get("hourly"):
            raise ValueError("La réponse PVGIS ne contient pas de série horaire")
    except (OSError, json.JSONDecodeError, ValueError) as error:
        raise RuntimeError(f"Réponse PVGIS invalide dans {pvgis_path}: {error}") from error
    return uci_path, pvgis_path


def load_uci_household_power(zip_path: Path, minimum_samples_per_bin: int = 12) -> pd.Series:
    """Lit les mesures UCI et calcule une puissance moyenne par quart d'heure."""
    if not 1 <= minimum_samples_per_bin <= 15:
        raise ValueError("minimum_samples_per_bin doit être compris entre 1 et 15")
    partial_groups: list[pd.DataFrame] = []
    try:
        with zipfile.ZipFile(zip_path) as archive:
            if archive.testzip() is not None:
                raise ValueError(f"Archive UCI corrompue: {zip_path}")
            if UCI_MEMBER not in archive.namelist():
                raise ValueError(f"Fichier {UCI_MEMBER} absent de l'archive UCI")
            with archive.open(UCI_MEMBER) as source:
                for chunk in pd.read_csv(
                    source,
                    sep=";",
                    usecols=["Date", "Time", "Global_active_power"],
                    na_values=["?"],
                    chunksize=250_000,
                ):
                    timestamps = pd.to_datetime(
                        chunk["Date"].astype(str).str.strip()
                        + " "
                        + chunk["Time"].astype(str).str.strip(),
                        format="%d/%m/%Y %H:%M:%S",
                        errors="coerce",
                    )
                    values = pd.to_numeric(chunk["Global_active_power"], errors="coerce")
                    valid = timestamps.notna() & values.notna() & np.isfinite(values)
                    if not valid.any():
                        continue
                    frame = pd.DataFrame(
                        {
                            "timestamp": timestamps.loc[valid].dt.floor("15min"),
                            "power_kw": values.loc[valid].astype(float),
                        }
                    )
                    grouped = frame.groupby("timestamp")["power_kw"].agg(["sum", "count"])
                    partial_groups.append(grouped)
    except (OSError, zipfile.BadZipFile, KeyError, ValueError) as error:
        raise ValueError(f"Impossible de lire le jeu UCI {zip_path}: {error}") from error

    if not partial_groups:
        raise ValueError("Le jeu UCI ne contient aucune mesure exploitable")
    totals = pd.concat(partial_groups).groupby(level=0)[["sum", "count"]].sum()
    series = (totals["sum"] / totals["count"]).where(
        totals["count"] >= minimum_samples_per_bin
    )
    series.name = "load_kw"
    series.index.name = "timestamp"
    series = series.sort_index()
    series = series.loc[series.notna()]
    if series.size < 1000:
        raise ValueError("Trop peu de quarts d'heure UCI valides après nettoyage")
    return series


def load_pvgis_pv_series(json_path: Path) -> pd.Series:
    """Lit la puissance PVGIS et la normalise en kW par kWp installé."""
    try:
        with json_path.open(encoding="utf-8") as file:
            payload = json.load(file)
        hourly = payload["outputs"]["hourly"]
        rows = pd.DataFrame(hourly)
        if "time" not in rows or "P" not in rows:
            raise ValueError("Les champs PVGIS requis 'time' et 'P' sont absents")
        timestamps = pd.to_datetime(
            rows["time"].astype(str),
            format="%Y%m%d:%H%M",
            errors="coerce",
        )
        power_w = pd.to_numeric(rows["P"], errors="coerce")
        valid = timestamps.notna() & power_w.notna() & np.isfinite(power_w)
        frame = pd.DataFrame(
            {
                "timestamp": timestamps.loc[valid].dt.floor("h"),
                "pv_kw_per_kwp": power_w.loc[valid].astype(float) / 1000.0,
            }
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Impossible de lire la série PVGIS {json_path}: {error}") from error

    if frame.empty:
        raise ValueError("La série PVGIS ne contient aucune mesure exploitable")
    series = frame.groupby("timestamp")["pv_kw_per_kwp"].mean().sort_index()
    series.name = "pv_kw_per_kwp"
    series.index.name = "timestamp"
    if series.min() < 0 or series.max() > 2:
        raise ValueError("La puissance PVGIS normalisée est hors plage attendue")
    if series.size < 1000:
        raise ValueError("Trop peu de valeurs horaires PVGIS")
    return series


def _make_supervised(
    series: pd.Series,
    periods_per_day: int,
    frequency: str,
) -> tuple[pd.DataFrame, pd.Series]:
    """Construit des variables temporelles et retards sans franchir les trous."""
    if periods_per_day < 1:
        raise ValueError("periods_per_day doit être positif")
    expected_index = pd.date_range(
        start=series.index.min(),
        end=series.index.max(),
        freq=frequency,
    )
    regular = series.reindex(expected_index).astype(float)
    hour = regular.index.hour + regular.index.minute / 60.0
    day_of_year = regular.index.dayofyear.to_numpy(dtype=float)
    weekday = regular.index.dayofweek.to_numpy(dtype=float)
    features = pd.DataFrame(
        {
            "hour_sin": np.sin(2.0 * np.pi * hour / 24.0),
            "hour_cos": np.cos(2.0 * np.pi * hour / 24.0),
            "weekday_sin": np.sin(2.0 * np.pi * weekday / 7.0),
            "weekday_cos": np.cos(2.0 * np.pi * weekday / 7.0),
            "year_sin": np.sin(2.0 * np.pi * day_of_year / 365.25),
            "year_cos": np.cos(2.0 * np.pi * day_of_year / 365.25),
            "lag_1": regular.shift(1),
            "lag_day": regular.shift(periods_per_day),
        },
        index=regular.index,
    )
    target = regular.rename("target")
    valid_rows = target.notna() & features.notna().all(axis=1)
    return features.loc[valid_rows], target.loc[valid_rows]


def _feature_row(
    timestamp: pd.Timestamp,
    previous_value: float,
    previous_day_value: float,
) -> pd.DataFrame:
    """Construit les variables d'un pas de prévision récursif."""
    hour = timestamp.hour + timestamp.minute / 60.0
    day_of_year = timestamp.dayofyear
    weekday = timestamp.dayofweek
    return pd.DataFrame(
        [
            {
                "hour_sin": math.sin(2.0 * math.pi * hour / 24.0),
                "hour_cos": math.cos(2.0 * math.pi * hour / 24.0),
                "weekday_sin": math.sin(2.0 * math.pi * weekday / 7.0),
                "weekday_cos": math.cos(2.0 * math.pi * weekday / 7.0),
                "year_sin": math.sin(2.0 * math.pi * day_of_year / 365.25),
                "year_cos": math.cos(2.0 * math.pi * day_of_year / 365.25),
                "lag_1": previous_value,
                "lag_day": previous_day_value,
            }
        ],
        columns=[
            "hour_sin",
            "hour_cos",
            "weekday_sin",
            "weekday_cos",
            "year_sin",
            "year_cos",
            "lag_1",
            "lag_day",
        ],
    )


def _train_one(
    series: pd.Series,
    *,
    model_name: str,
    target_unit: str,
    frequency: str,
    periods_per_day: int,
    validation_fraction: float,
    estimators: int,
    seed: int,
) -> tuple[GradientBoostingRegressor, TrainingResult]:
    """Entraîne un modèle sur le début de la série et évalue la fin."""
    if not 0.05 <= validation_fraction <= 0.5:
        raise ValueError("validation_fraction doit être compris entre 0,05 et 0,5")
    if estimators < 1:
        raise ValueError("estimators doit être positif")
    features, target = _make_supervised(series, periods_per_day, frequency)
    split = int(len(features) * (1.0 - validation_fraction))
    if split < 500 or len(features) - split < 100:
        raise ValueError(f"Pas assez d'échantillons pour entraîner et valider {model_name}")

    train_x, test_x = features.iloc[:split], features.iloc[split:]
    train_y, test_y = target.iloc[:split], target.iloc[split:]
    model = GradientBoostingRegressor(
        n_estimators=estimators,
        max_depth=2,
        learning_rate=0.05,
        loss="huber",
        random_state=seed,
    )
    model.fit(train_x, train_y)
    prediction = np.maximum(0.0, model.predict(test_x))
    persistence = test_x["lag_1"].to_numpy()
    result = TrainingResult(
        model_name=model_name,
        target_unit=target_unit,
        frequency=frequency,
        samples_total=len(features),
        samples_train=len(train_x),
        samples_test=len(test_x),
        final_model_samples=len(features),
        train_start=train_x.index[0].isoformat(),
        train_end=train_x.index[-1].isoformat(),
        test_start=test_x.index[0].isoformat(),
        test_end=test_x.index[-1].isoformat(),
        mae=float(mean_absolute_error(test_y, prediction)),
        rmse=float(np.sqrt(mean_squared_error(test_y, prediction))),
        persistence_mae=float(mean_absolute_error(test_y, persistence)),
        persistence_rmse=float(np.sqrt(mean_squared_error(test_y, persistence))),
    )
    model.fit(features, target)
    return model, result


def recursive_forecast(
    model: GradientBoostingRegressor,
    history: pd.Series,
    *,
    frequency: str,
    periods_per_day: int,
    horizon_hours: int = 24,
) -> pd.Series:
    """Prévoit récursivement la série après le dernier échantillon observé."""
    if horizon_hours <= 0:
        raise ValueError("horizon_hours doit être positif")
    frequency_delta = pd.Timedelta(frequency)
    steps_per_hour = pd.Timedelta(hours=1) / frequency_delta
    if not float(steps_per_hour).is_integer():
        raise ValueError("La fréquence doit être compatible avec une heure")
    count = int(horizon_hours * steps_per_hour)
    regular = history.sort_index().asfreq(frequency)
    if regular.empty or regular.iloc[-1:].isna().any():
        raise ValueError("La série doit finir sur une mesure observée")
    future_index = pd.date_range(
        start=regular.index[-1] + frequency_delta,
        periods=count,
        freq=frequency,
    )
    predictions: list[float] = []
    for timestamp in future_index:
        previous_timestamp = timestamp - frequency_delta
        previous_day_timestamp = timestamp - periods_per_day * frequency_delta
        previous = regular.get(previous_timestamp, np.nan)
        previous_day = regular.get(previous_day_timestamp, np.nan)
        if pd.isna(previous) or pd.isna(previous_day):
            raise ValueError(f"Historique insuffisant pour prévoir à {timestamp}")
        feature = _feature_row(timestamp, float(previous), float(previous_day))
        value = max(0.0, float(model.predict(feature)[0]))
        regular.loc[timestamp] = value
        predictions.append(value)
    return pd.Series(predictions, index=future_index, name="forecast")


def train_public_models(
    *,
    uci_zip: Path,
    pvgis_json: Path,
    artifact_dir: Path,
    report_dir: Path,
    estimators: int = 60,
    seed: int = 2026,
    validation_fraction: float = 0.2,
) -> dict[str, Any]:
    """Prépare les deux sources, évalue les modèles et sauvegarde les artefacts."""
    load_series = load_uci_household_power(uci_zip)
    pv_series = load_pvgis_pv_series(pvgis_json)
    load_model, load_result = _train_one(
        load_series,
        model_name="GradientBoostingRegressor — UCI household load",
        target_unit="kW (un foyer)",
        frequency="15min",
        periods_per_day=96,
        validation_fraction=validation_fraction,
        estimators=estimators,
        seed=seed,
    )
    pv_model, pv_result = _train_one(
        pv_series,
        model_name="GradientBoostingRegressor — PVGIS Tunis PV yield",
        target_unit="kW/kWp (estimé PVGIS)",
        frequency="1h",
        periods_per_day=24,
        validation_fraction=validation_fraction,
        estimators=estimators,
        seed=seed,
    )

    artifact_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(load_model, artifact_dir / "load_forecaster_uci.joblib")
    joblib.dump(pv_model, artifact_dir / "pv_forecaster_pvgis_tunis.joblib")
    load_series.to_frame().to_csv(report_dir / "uci_load_15min.csv")
    pv_series.to_frame().to_csv(report_dir / "pvgis_tunis_pv_hourly.csv")
    load_forecast = recursive_forecast(
        load_model,
        load_series,
        frequency="15min",
        periods_per_day=96,
    )
    pv_forecast = recursive_forecast(
        pv_model,
        pv_series,
        frequency="1h",
        periods_per_day=24,
    )
    load_forecast.to_frame("load_forecast_kw").to_csv(
        report_dir / "load_next_24h_15min.csv"
    )
    pv_forecast.to_frame("pv_forecast_kw_per_kwp").to_csv(
        report_dir / "pv_next_24h_hourly.csv"
    )

    with pvgis_json.open(encoding="utf-8") as file:
        pvgis_metadata = json.load(file).get("inputs", {})
    report: dict[str, Any] = {
        "label": "DONNÉES PUBLIQUES — provenance distincte, hors données STEG",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "seed": seed,
        "validation_fraction": validation_fraction,
        "estimators": estimators,
        "load_model": asdict(load_result),
        "pv_model": asdict(pv_result),
        "sources": {
            "load": {
                "url": "https://archive.ics.uci.edu/dataset/235/individual+household+electric+power+consumption",
                "citation": "UCI DOI 10.24432/C58K54",
                "license": "CC BY 4.0 — vérifier les conditions à la source",
                "geography": "Un foyer à Sceaux, France",
                "raw_archive": str(uci_zip),
                "processing": "Puissance active moyenne agrégée à 15 minutes; bins avec moins de 12/15 valeurs écartés.",
            },
            "pv": {
                "url": "https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis/using-pvgis-5/api-non-interactive-service_en",
                "source": "PVGIS 5.3, sortie P horaire convertie de W vers kW/kWp",
                "inputs": pvgis_metadata,
                "raw_json": str(pvgis_json),
                "processing": "Série horaire calculée pour un système PV de référence de 1 kWp; pas une mesure de centrale.",
            },
        },
        "artifacts": {
            "load_model": str(artifact_dir / "load_forecaster_uci.joblib"),
            "pv_model": str(artifact_dir / "pv_forecaster_pvgis_tunis.joblib"),
            "load_forecast_24h": str(report_dir / "load_next_24h_15min.csv"),
            "pv_forecast_24h": str(report_dir / "pv_next_24h_hourly.csv"),
        },
    }
    report_path = report_dir / "training_metrics.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report
