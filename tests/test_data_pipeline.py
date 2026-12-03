"""Tests de préparation des données et de persistance des modèles publics."""

import json
import zipfile
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ider.data_pipeline import (
    UCI_MEMBER,
    load_pvgis_pv_series,
    load_uci_household_power,
    train_public_models,
)


def _write_uci_archive(path: Path, records: int = 16_000) -> None:
    """Crée une petite archive de test au format exact du dépôt UCI."""
    timestamps = pd.date_range("2010-01-01", periods=records, freq="min")
    frame = pd.DataFrame(
        {
            "Date": timestamps.strftime("%d/%m/%Y"),
            "Time": timestamps.strftime("%H:%M:%S"),
            "Global_active_power": (1.0 + np.sin(np.arange(records) / 100.0)).round(3),
        }
    )
    csv_text = (
        "Date;Time;Global_active_power\n"
        + frame.to_csv(index=False, sep=";", header=False, lineterminator="\n")
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(UCI_MEMBER, csv_text)


def _write_pvgis_json(path: Path, periods: int = 24 * 100) -> None:
    """Crée une série horaire simplifiée avec la forme de réponse PVGIS."""
    start = pd.Timestamp("2020-01-01 00:09")
    hourly = []
    for timestamp in pd.date_range(start, periods=periods, freq="h"):
        hour = timestamp.hour
        power_w = max(0.0, 700.0 * np.sin(np.pi * (hour - 6) / 12))
        hourly.append({"time": timestamp.strftime("%Y%m%d:%H%M"), "P": power_w})
    path.write_text(
        json.dumps({"inputs": {}, "outputs": {"hourly": hourly}}),
        encoding="utf-8",
    )


def test_public_sources_are_prepared_with_declared_units(tmp_path: Path) -> None:
    """Les formats UCI/PVGIS sont normalisés aux fréquences et unités documentées."""
    uci_zip = tmp_path / "uci.zip"
    pvgis_file = tmp_path / "pvgis.json"
    _write_uci_archive(uci_zip)
    _write_pvgis_json(pvgis_file)

    load_series = load_uci_household_power(uci_zip)
    pv_series = load_pvgis_pv_series(pvgis_file)

    assert load_series.index.freq is None
    assert load_series.index.to_series().diff().dropna().eq(pd.Timedelta(minutes=15)).all()
    assert pv_series.index.to_series().diff().dropna().eq(pd.Timedelta(hours=1)).all()
    assert 0.0 <= pv_series.max() <= 0.7


def test_public_training_saves_models_metrics_and_forecasts(tmp_path: Path) -> None:
    """L'entraînement produit deux artefacts évalués et des prévisions exportables."""
    uci_zip = tmp_path / "uci.zip"
    pvgis_file = tmp_path / "pvgis.json"
    _write_uci_archive(uci_zip, records=16_000)
    _write_pvgis_json(pvgis_file, periods=24 * 100)

    report = train_public_models(
        uci_zip=uci_zip,
        pvgis_json=pvgis_file,
        artifact_dir=tmp_path / "models",
        report_dir=tmp_path / "reports",
        estimators=3,
    )

    assert report["load_model"]["samples_train"] > 500
    assert report["pv_model"]["samples_test"] > 100
    assert (
        report["load_model"]["final_model_samples"]
        == report["load_model"]["samples_total"]
    )
    assert (
        report["pv_model"]["final_model_samples"]
        == report["pv_model"]["samples_total"]
    )
    assert (tmp_path / "models" / "load_forecaster_uci.joblib").is_file()
    assert (tmp_path / "models" / "pv_forecaster_pvgis_tunis.joblib").is_file()
    load_model = joblib.load(tmp_path / "models" / "load_forecaster_uci.joblib")
    pv_model = joblib.load(tmp_path / "models" / "pv_forecaster_pvgis_tunis.joblib")
    assert load_model.n_features_in_ == 8
    assert pv_model.n_features_in_ == 8
    assert (tmp_path / "reports" / "training_metrics.json").is_file()
    assert len(pd.read_csv(tmp_path / "reports" / "load_next_24h_15min.csv")) == 96
    assert len(pd.read_csv(tmp_path / "reports" / "pv_next_24h_hourly.csv")) == 24
    assert report["load_model"]["mae"] >= 0
    assert report["pv_model"]["rmse"] >= 0
