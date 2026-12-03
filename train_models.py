"""Télécharge des données publiques puis entraîne les prévisionnistes de démonstration."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys
from typing import Any

import yaml

from ider.data_pipeline import download_public_datasets, train_public_models

PROJECT_ROOT = Path(__file__).resolve().parent
LOGGER = logging.getLogger("ider.train_models")


def load_training_config() -> dict[str, Any]:
    """Charge les coordonnées et paramètres d'entraînement du scénario."""
    config_path = PROJECT_ROOT / "config" / "scenario_peak_19h.yaml"
    with config_path.open(encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file)
    if not isinstance(config, dict):
        raise ValueError(f"Configuration invalide: {config_path}")
    return config


def main() -> None:
    """Télécharge UCI/PVGIS, entraîne les modèles et affiche les métriques holdout."""
    for output in (sys.stdout, sys.stderr):
        if hasattr(output, "reconfigure"):
            output.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Entraîner charge/PV sur jeux publics UCI et PVGIS."
    )
    parser.add_argument("--estimators", type=int, default=60)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--validation-fraction", type=float, default=0.2)
    parser.add_argument("--raw-dir", type=Path, default=PROJECT_ROOT / "data" / "raw")
    parser.add_argument("--artifact-dir", type=Path, default=PROJECT_ROOT / "models")
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=PROJECT_ROOT / "outputs" / "training",
    )
    arguments = parser.parse_args()
    if arguments.estimators < 1:
        parser.error("--estimators doit être positif")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    config = load_training_config()
    dataset_config = config["training_data"]
    LOGGER.info("Téléchargement des sources publiques UCI et PVGIS.")
    uci_zip, pvgis_json = download_public_datasets(
        arguments.raw_dir,
        latitude=float(dataset_config["pvgis_latitude"]),
        longitude=float(dataset_config["pvgis_longitude"]),
        start_year=int(dataset_config["pvgis_start_year"]),
        end_year=int(dataset_config["pvgis_end_year"]),
    )
    LOGGER.info("Préparation des séries et entraînement chronologique.")
    report = train_public_models(
        uci_zip=uci_zip,
        pvgis_json=pvgis_json,
        artifact_dir=arguments.artifact_dir,
        report_dir=arguments.report_dir,
        estimators=arguments.estimators,
        seed=arguments.seed,
        validation_fraction=arguments.validation_fraction,
    )
    for model_key in ("load_model", "pv_model"):
        metrics = report[model_key]
        print(
            f"{metrics['model_name']}\n"
            f"  jeu entraînement/test: {metrics['samples_train']}/{metrics['samples_test']}\n"
            f"  test MAE/RMSE: {metrics['mae']:.4f}/{metrics['rmse']:.4f} "
            f"{metrics['target_unit']}\n"
            f"  persistance MAE/RMSE: {metrics['persistence_mae']:.4f}/"
            f"{metrics['persistence_rmse']:.4f} {metrics['target_unit']}"
        )
    print(f"\nRapport: {arguments.report_dir / 'training_metrics.json'}")
    print(f"Modèles sauvegardés: {arguments.artifact_dir}")


if __name__ == "__main__":
    main()
