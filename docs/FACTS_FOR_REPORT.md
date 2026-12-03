# Dossier de faits — iDER AI Orchestrator

> **DONNÉES SIMULÉES** — Ce dossier décrit le code et les sorties locales observés le 2 décembre 2026. Aucune valeur présentée comme résultat du scénario n'est une mesure STEG ou une donnée client.

## 1. Identité du projet

| Élément | Fait vérifié | Source |
|---|---|---|
| Nom | iDER AI Orchestrator | `README.md`, `dashboard/app.py` |
| Contexte | Digital Grid 2026, Use case 2 — intégration des ressources énergétiques décentralisées (iDER) | `README.md` |
| Objectif démontré | Coordonner prévision, BESS, recharge EV et réduction HVAC autour d'une pointe résidentielle tunisienne, suivant Mesurer → Prévoir → Décider → Agir → Vérifier | `README.md`, `ider/agents/master_derms.py` |
| Pays / contexte opérateur | Tunisie, contexte pédagogique STEG/DSO; aucune intégration STEG | `config/scenario_peak_19h.yaml`, `README.md` |
| Version Python déclarée | Python 3.11 ou supérieur | `README.md` |
| Version Python observée | Python 3.13.5, 64-bit AMD64 | interpréteur `.venv`, `sys.version` |
| Système observé | Windows 11 Pro, build 10.0.26200, AMD64 | `platform.platform()` |
| Date d'extraction | 2026-12-02 | horloge système |
| Devise | DT, hypothèse de scénario | `config/scenario_peak_19h.yaml` |
| Versions épinglées | numpy 2.1.3; pandas 2.2.3; scikit-learn 1.5.2; joblib 1.4.2; scipy 1.14.1; SQLAlchemy 2.0.36; PyYAML 6.0.2; streamlit 1.40.2; plotly 5.24.1; Pillow 11.3.0; pytest 8.3.3 | `requirements.txt` |
| Versions réellement installées | Toutes celles ci-dessus correspondent sauf joblib : **1.6.0 installé** contre 1.4.2 épinglé. Matplotlib 3.11.2 a été installé dans `.venv` pour générer les figures; il n'est pas dans `requirements.txt`. | métadonnées de `.venv`, `requirements.txt` |

## 2. Arborescence et taille du code

Inventaire Python à la date d'extraction, hors environnements virtuels, données brutes, caches et bytecode : **31 fichiers, 5 191 lignes**, dont **23 fichiers de production / 4 284 lignes** et **8 fichiers de tests / 907 lignes**. Les lignes sont comptées avec `splitlines()` sur les fichiers présents. L'arborescence ci-dessous liste les **75 fichiers non exclus**; `data/raw/` est omis comme demandé.

```text
.
├── .gitignore
├── .streamlit/
│   └── config.toml
├── config/
│   └── scenario_peak_19h.yaml
├── data/
│   └── raw/  [omis]
├── dashboard/
│   ├── __init__.py
│   └── app.py
├── docs/
│   ├── FACTS_FOR_REPORT.md
│   ├── architecture.md
│   └── guide_technique.tex
├── ider/
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── base_agent.py
│   │   ├── bess_agent.py
│   │   ├── ev_agent.py
│   │   ├── hvac_agent.py
│   │   ├── master_derms.py
│   │   └── pv_agent.py
│   ├── simulation/
│   │   ├── __init__.py
│   │   ├── grid.py
│   │   └── profiles.py
│   ├── __init__.py
│   ├── bus.py
│   ├── business.py
│   ├── data_pipeline.py
│   ├── db.py
│   ├── forecasting.py
│   ├── models.py
│   ├── optimizer.py
│   └── security.py
├── ider.db
├── models/
│   ├── load_forecaster_uci.joblib
│   └── pv_forecaster_pvgis_tunis.joblib
├── outputs/
│   ├── figures/  [INDEX.md, 17 figures analytiques, 6 captures]
│   ├── peak_19h_graph.html
│   ├── peak_19h_timeseries.csv
│   ├── report.html
│   ├── facts.json
│   └── training/
│       ├── load_next_24h_15min.csv
│       ├── pv_next_24h_hourly.csv
│       ├── pvgis_tunis_pv_hourly.csv
│       ├── training_metrics.json
│       └── uci_load_15min.csv
├── tests/
│   ├── test_analytics.py
│   ├── test_business_cli.py
│   ├── test_dashboard.py
│   ├── test_data_pipeline.py
│   ├── test_foundation.py
│   ├── test_scenario_engine.py
│   ├── test_security_derms.py
│   └── test_simulation_agents.py
├── README.md
├── orchestrator.py
├── requirements.txt
└── train_models.py
```

| Fichier Python | Lignes | Rôle observé |
|---|---:|---|
| `dashboard/__init__.py` | 1 | Marque le package du dashboard. |
| `dashboard/app.py` | 1 282 | Sidebar, cache, exports et six pages Streamlit dynamiques. |
| `ider/__init__.py` | 3 | Initialise le package iDER. |
| `ider/agents/__init__.py` | 8 | Expose les classes du package agents. |
| `ider/agents/base_agent.py` | 67 | Contrat commun d'accès DB et d'application des consignes. |
| `ider/agents/bess_agent.py` | 55 | Contraint puissance, SOC et rendement du BESS. |
| `ider/agents/ev_agent.py` | 87 | Applique les consignes EV et calcule une planification individuelle. |
| `ider/agents/hvac_agent.py` | 53 | Applique les limites de réduction, durée et rebond HVAC. |
| `ider/agents/master_derms.py` | 411 | Charge agents, prévoit, optimise, dispatche et vérifie. |
| `ider/agents/pv_agent.py` | 33 | Limite la production PV selon irradiance et puissance nominale. |
| `ider/bus.py` | 40 | Bus FIFO en mémoire avec abonnements exacts aux topics. |
| `ider/business.py` | 127 | Calcule les KPI financiers et la répartition contractuelle simulée. |
| `ider/data_pipeline.py` | 465 | Charge, nettoie, entraîne et évalue les jeux publics UCI/PVGIS. |
| `ider/db.py` | 167 | Modèles SQLAlchemy, création SQLite et opérations d'état/consigne. |
| `ider/forecasting.py` | 432 | Prévision synthétique/publique, métriques et détection d'anomalies. |
| `ider/models.py` | 40 | Dataclasses `DERState`, `Setpoint` et `GridState`. |
| `ider/optimizer.py` | 179 | Optimisation linéaire du peak shaving. |
| `ider/security.py` | 72 | Signature HMAC des consignes et journal d'audit DB. |
| `ider/simulation/__init__.py` | 1 | Initialise le package simulation. |
| `ider/simulation/grid.py` | 48 | Calcule tension, fréquence et charge transformateur simplifiées. |
| `ider/simulation/profiles.py` | 56 | Génère les profils synthétiques journaliers reproductibles. |
| `orchestrator.py` | 567 | Définit `ScenarioParams`, `ScenarioResult`, `run_scenario` et la CLI. |
| `train_models.py` | 90 | Interface de commande du pipeline d'entraînement public. |
| `tests/test_analytics.py` | 105 | Prévision, baseline, source publique, optimisation et anomalie. |
| `tests/test_business_cli.py` | 42 | KPI économiques et chargement du scénario CLI. |
| `tests/test_dashboard.py` | 281 | Thème, sidebar, persistance, pages, interactions et exports dashboard. |
| `tests/test_data_pipeline.py` | 102 | Préparation des sources et sauvegarde des modèles/rapports. |
| `tests/test_foundation.py` | 53 | Configuration, modèles et opérations SQLite de base. |
| `tests/test_scenario_engine.py` | 146 | Résultat mémoire, reproductibilité, validation et sensibilités physiques. |
| `tests/test_security_derms.py` | 50 | Signature, dispatch DERMS et audit. |
| `tests/test_simulation_agents.py` | 128 | Profils, BESS, échéances EV, HVAC, PV et indicateurs réseau. |

Le dossier n'est pas un dépôt Git détecté (`.git` absent) : auteurs, commits et périodes de contribution **NON DISPONIBLE**.

## 3. Architecture réelle

### Couches implémentées

| Couche | Modules / symboles exacts | Implémentation observée | Seulement décrit / absent |
|---|---|---|---|
| 1. Équipements | `generate_daily_profiles`; `DistributionGrid.measure`; `DERAgent`, `PVAgent`, `BESSAgent`, `EVAgent`, `HVACAgent`; `DERState`, `Setpoint`, `GridState` | Profils et équipements agrégés simulés; états et contraintes stockés/lus via SQLite. | Aucun compteur ou appareil terrain. Le programme EV agrégé de l'optimiseur ne garantit pas les départs de véhicules individuels du scénario entier. |
| 2. Communication | `MessageBus.publish`, `subscribe`, `receive`; `MasterDERMS.dispatch_setpoints` | Files FIFO en mémoire; le maître publie et reçoit les consignes sur le topic `setpoint`, après signature. | Pas de broker MQTT, QoS, TLS, réseau ni persistance de messages. Le topic `state` est une convention de nommage mais aucun publish de mesure sur ce topic n'est effectué par `DERAgent.publish_state`. |
| 3. Cloud / Edge | `MasterDERMS`; `create_database`, modèles SQLAlchemy dans `ider/db.py` | SQLite local par défaut; même abstraction SQLAlchemy pour l'accès DB; moteur Python mémoire pour le dashboard. | Pas de cloud distant, API, réplication, identité opérateur ni adaptateur Firebase/PostgreSQL effectivement implémenté. |
| 4. Analytique & IA | `ForecastEngine`, `PublicForecastEngine`, `optimize_peak_shaving`, `detect_anomalies`, `detect_zscore_anomalies` | Gradient Boosting, baseline persistance, LP SciPy/HiGHS et détection statistique. Les prévisions publiques sont optionnelles et alimentent le DERMS/optimiseur quand choisies. | Pas de réseau neuronal, apprentissage par renforcement, modèle de flux AC ni validation sur données STEG. |
| 5. Marchés & opérateurs | `calculate_business_kpis`, `calculate_business_model_revenue` | Modèles de coûts et partage des gains configurables dans le YAML; contexte STEG/agrégateur/prosumer illustratif. | Aucun acteur connecté, contrat ou prix observé; aucune place de marché réelle. |

### Tables et colonnes ORM

Les colonnes ci-dessous sont celles déclarées par `ider/db.py` (les clés primaires sont signalées).

| Table | Colonnes exactes | Classe |
|---|---|---|
| `devices` | `id` (PK), `type`, `site`, `p_max_kw`, `capacity_kwh`, `params_json` | `Device` |
| `states` | `id` (PK), `ts`, `device_id`, `p_kw`, `soc`, `status` | `StateRecord` |
| `forecasts` | `id` (PK), `ts`, `horizon`, `kind`, `value`, `mae` | `ForecastRecord` |
| `setpoints` | `id` (PK), `ts`, `device_id`, `p_kw`, `reason`, `signature` | `SetpointRecord` |
| `grid_metrics` | `id` (PK), `ts`, `voltage_pu`, `freq_hz`, `transformer_load_pct`, `total_kw` | `GridMetric` |
| `events` | `id` (PK), `ts`, `level`, `message` | `EventRecord` |
| `kpis` | `id` (PK), `run_id`, `name`, `value` | `KPIRecord` |
| `saved_scenarios` | `id` (PK), `name`, `params_json`, `created_at` | `SavedScenario` |

Opérations DB notables : `create_database`, `get_session`, `save_state`, `save_setpoint`, `latest_state`. Les colonnes `id` auto-incrémentées existent dans les tables historisées; elles n'étaient pas explicitement listées dans le schéma souhaité initial.

### Topics et boucle effective

La convention de topic documentée est `der/{type}/{id}/state` et `der/{type}/{id}/setpoint`. Le maître publie puis reçoit les consignes `setpoint` pour `pv`, `bess`, `ev`, `hvac`. En revanche, `DERAgent.publish_state` persiste dans SQLite et ne publie pas sur `state`; ce topic est défini comme convention mais n'est pas utilisé pour les mesures dans le flux exécuté.

| Étape logique | Fonctions réellement appelées | Effet observé |
|---|---|---|
| Mesurer | `run_scenario`; `MasterDERMS.load_agents`; `DERAgent.read_state`; `MasterDERMS.verify_and_log` | Prépare les appareils; collecte états et mesures réseau simulées. `DistributionGrid.measure` existe mais n'est pas appelé par le flux maître actuel. |
| Prévoir | `MasterDERMS.forecast_horizon(24)`; `get_trained_forecast_engine` ou `PublicForecastEngine.forecast_horizon` | Prévisions 24 h; défaut synthétique. |
| Décider | `MasterDERMS.optimize_flexibility`; `optimize_peak_shaving` | Optimise les consignes de flexibilité sur l'horizon. |
| Agir | `MasterDERMS.dispatch_setpoints`; `SetpointSigner.sign/verify`; `MessageBus.publish/receive`; `apply_constraints` | Authentifie et applique chaque pas. |
| Vérifier | `MasterDERMS.verify_and_log`; `detect_zscore_anomalies`; `AuditLogger.log` | Compare mesure/prévision, contrôle seuils et ajoute les événements. |

La CLI présente cinq appels conceptuels; le moteur traite 96 pas de 15 minutes en une exécution, plutôt qu'une boucle réseau temps réel continue.

## 4. Paramètres du scénario

### Paramètres YAML complets

Toutes les valeurs sont des hypothèses simulées. Les unités sans dimension ou les valeurs de choix sont précisées dans le rôle.

| Chemin YAML | Valeur | Unité | Rôle |
|---|---:|---|---|
| `scenario.name` | `peak_19h` | identifiant | Scénario sélectionné. |
| `scenario.description` | Scénario synthétique de pointe résidentielle à 19 h en Tunisie | texte | Description. |
| `scenario.timezone` | `Africa/Tunis` | fuseau | Fuseau de présentation du scénario. |
| `scenario.random_seed` | 2026 | entier | Reproductibilité. |
| `scenario.step_minutes` | 15 | min | Pas de simulation. |
| `scenario.simulation_days` | 30 | jours | Nombre indiqué pour l'entraînement synthétique. |
| `scenario.households` | 200 | foyers | Taille de référence du quartier. |
| `scenario.peak_hour` | 19 | heure | Heure de la pointe prévue. |
| `scenario.season` | `summer` | choix | Saison par défaut. |
| `scenario.outdoor_temperature_c` | 30 | °C | Température extérieure par défaut. |
| `scenario.currency` | `DT` | devise | Unité monétaire des KPI. |
| `scenario.data_label` | `DONNÉES SIMULÉES` | texte | Étiquette des sorties. |
| `database.url` | `sqlite:///ider.db` | URL | Stockage persistant CLI par défaut. |
| `simulation.reference_households` | 200 | foyers | Échelle de référence pour dimensionner charge et HVAC. |
| `simulation.base_load_kw` | 600 | kW | Charge résidentielle de base agrégée. |
| `simulation.evening_peak_kw` | 400 | kW | Surcroît de demande de pointe. |
| `simulation.pv_capacity_kw` | 400 | kW | Puissance photovoltaïque totale. |
| `simulation.cloud_factor_min` | 0.78 | pu | Borne inférieure du facteur nuageux aléatoire. |
| `simulation.hvac_controllable_share` | 0.20 | fraction | Part de charge assignée au HVAC pilotable. |
| `simulation.hvac_weather_multiplier` | 1.0 | multiplicateur | Facteur météo nominal inséré dans la config du run. |
| `simulation.hvac_weather_model.summer_reference_temperature_c` | 30 | °C | Référence HVAC été. |
| `simulation.hvac_weather_model.summer_load_change_per_c` | 0.025 | fraction/°C | Variation de charge HVAC par degré au-dessus/au-dessous de la référence été. |
| `simulation.hvac_weather_model.winter_reference_temperature_c` | 18 | °C | Référence HVAC hiver. |
| `simulation.hvac_weather_model.winter_load_change_per_c` | 0.02 | fraction/°C | Variation de charge HVAC par degré en hiver. |
| `simulation.hvac_weather_model.minimum_load_multiplier` | 0.5 | multiplicateur | Plancher du facteur météo HVAC. |
| `simulation.hvac_weather_model.maximum_load_multiplier` | 1.5 | multiplicateur | Plafond du facteur météo HVAC. |
| `grid.nominal_voltage_pu` | 1.0 | pu | Tension nominale simulée. |
| `grid.voltage_min_pu` / `grid.voltage_max_pu` | 0.95 / 1.05 | pu | Seuils surveillés. |
| `grid.nominal_frequency_hz` | 50.0 | Hz | Fréquence nominale. |
| `grid.frequency_min_hz` / `grid.frequency_max_hz` | 49.8 / 50.2 | Hz | Seuils surveillés. |
| `grid.transformer_capacity_kva` | 1250 | kVA | Puissance apparente nominale. |
| `grid.power_factor` | 0.95 | pu | Facteur de puissance utilisé pour charge apparente. |
| `grid.reference_load_kw` | 500 | kW | Point de référence tension/fréquence. |
| `devices.pv.count` | 40 | unités | Nombre de PV agrégés. |
| `devices.pv.p_max_kw_each` | 10 | kW/unité | Puissance nominale d'une unité PV. |
| `devices.bess.count` | 1 | unités | Nombre de BESS agrégés. |
| `devices.bess.p_max_kw` | 250 | kW | Puissance BESS maximale. |
| `devices.bess.capacity_kwh` | 500 | kWh | Capacité BESS. |
| `devices.bess.soc_min` / `soc_max` | 0.10 / 0.90 | fraction | Bornes de SOC. |
| `devices.bess.initial_soc` | 0.80 | fraction | SOC initial. |
| `devices.bess.round_trip_efficiency` | 0.90 | fraction | Rendement aller-retour. |
| `devices.ev.count` | 100 | véhicules | Flotte EV agrégée. |
| `devices.ev.charger_p_max_kw_each` | 7.4 | kW/véhicule | Puissance maximale de recharge unitaire. |
| `devices.ev.energy_required_kwh_each` | 12 | kWh/véhicule | Besoin utilisé par le planificateur individuel. |
| `devices.ev.arrival_hour_mean` / `departure_hour_mean` | 18 / 7 | heure | Moyennes d'arrivée et de départ des véhicules. |
| `devices.hvac.count` | 50 | unités | Appareils HVAC agrégés. |
| `devices.hvac.p_max_kw_each` | 8 | kW/unité | Puissance nominale HVAC unitaire. |
| `devices.hvac.controllable_share` | 0.20 | fraction | Part pilotable nominale. |
| `devices.hvac.max_reduction_fraction` | 0.18 | fraction | Réduction maximale configurée. |
| `devices.hvac.max_duration_minutes` | 45 | min | Durée maximale d'effacement. |
| `devices.hvac.rebound_fraction` | 0.05 | fraction | Rebond après réduction prolongée. |
| `forecast.source` | `synthetic` | choix | Source active par défaut; autre valeur admise : `public`. |
| `forecast.train_days` / `test_days` | 30 / 7 | jours | Historique synthétique train/test. |
| `forecast.model` | `GradientBoostingRegressor` | algorithme | Type de prévision synthétique. |
| `forecast.estimators` | 80 | arbres | Nombre d'estimateurs synthétiques. |
| `forecast.anomaly_contamination` | 0.02 | fraction | Contamination du détecteur Isolation Forest indépendant. |
| `training_data.pvgis_latitude` / `longitude` | 36.8065 / 10.1815 | degrés | Coordonnées de la série PVGIS. |
| `training_data.pvgis_start_year` / `end_year` | 2015 / 2023 | années | Période PVGIS configurée. |
| `optimizer.bess_cost_weight` | 0.001 | poids | Pénalité LP d'utilisation BESS. |
| `optimizer.ev_shift_cost_weight` | 0.01 | poids | Pénalité LP de déplacement EV. |
| `optimizer.hvac_reduction_cost_weight` | 0.02 | poids | Pénalité LP de réduction HVAC. |
| `optimizer.max_peak_shaving_kw` | 250 | kW | Borne du retrait net par pas. |
| `business.energy_tariff_dt_per_kwh` | 0.32 | DT/kWh | Hypothèse tarifaire énergie. |
| `business.monthly_peak_premium_dt_per_kw` | 2.87 | DT/kW/mois | Prime de pointe hypothétique. |
| `business.peak_plant_avoided_dt_per_kwh` | 0.18 | DT/kWh | Coût évité supposé de centrale de pointe. |
| `business.peak_event_hours_per_day` | 0.25 | h/jour | Durée d'événement appliquée au calcul de pointe. |
| `business.bess_capex_dt_per_kwh` | 45 | DT/kWh | CAPEX BESS simulé. |
| `business.software_capex_dt` | 8000 | DT | CAPEX logiciel simulé. |
| `business.integration_capex_dt` | 7500 | DT | CAPEX intégration simulé. |
| `business.avoided_grid_capex_dt` | 450000 | DT | Référence de CAPEX réseau supposée. |
| `business.avoided_grid_capex_fraction` | 0.18 | fraction | Fraction de CAPEX réseau définie comme évitée. |
| `business.grid_emissions_kg_per_kwh` | 0.55 | kg/kWh | Facteur d'émissions hypothétique. |
| `business.days_per_month` | 30 | jours | Convention de calcul mensuel. |
| `business.business_models["Abonnement SaaS"]` | 10 %; 150 DT/mois; 0 DT/kW | part; fixe; variable | Part agrégateur, frais mensuels et paiement de pointe. |
| `business.business_models["Gagnant-gagnant"]` | 30 %; 0 DT/mois; 0 DT/kW | part; fixe; variable | Paramètres de partage. |
| `business.business_models["Pay-per-use"]` | 10 %; 0 DT/mois; 0.5 DT/kW | part; fixe; variable | Paramètres de partage. |
| `business.business_models["Contrat d'efficacité"]` | 40 %; 0 DT/mois; 0 DT/kW | part; fixe; variable | Paramètres de partage. |

Presets du YAML : « Quartier résidentiel Tunis (200 foyers) » reprend les valeurs de base; « Été chaud (forte clim) » règle été, 40 °C, 30 % HVAC pilotable et 20 % de réduction HVAC; « Forte pénétration EV » règle 250 EV à 7.4 kW; « Sans batterie » met puissance et capacité BESS à zéro.

### Paramètres modifiables dans la sidebar

Le dashboard expose les plages Streamlit suivantes; les valeurs par défaut viennent de `ScenarioParams.from_config(config/scenario_peak_19h.yaml)`.

| Section / libellé UI | Champ | Plage et pas | Défaut |
|---|---|---|---:|
| Réseau — Nombre de foyers | `households` | 1–10 000, pas 10 | 200 |
| Réseau — Transformateur (kVA) | `transformer_capacity_kva` | 1–100 000, pas 50 | 1 250 |
| Réseau — Surcroît de demande au pic (kW) | `peak_demand_kw` | 0–10 000, pas 25 | 400 |
| Réseau — Heure du pic | `peak_hour` | 0–23, pas 1 | 19 |
| PV — Puissance photovoltaïque (kWp) | `pv_capacity_kwp` | 0–20 000, pas 10 | 400 |
| Batterie BESS — Puissance (kW) | `bess_power_kw` | 0–20 000, pas 10 | 250 |
| Batterie BESS — Capacité (kWh) | `bess_capacity_kwh` | 0–100 000, pas 50 | 500 |
| Batterie BESS — SOC minimum / maximum / initial | `bess_soc_min/max/initial` | 0–1, pas 0.01 | 0.10 / 0.90 / 0.80 |
| Batterie BESS — Rendement aller-retour | `bess_round_trip_efficiency` | 0.01–1, pas 0.01 | 0.90 |
| Véhicules électriques — Nombre d'EV | `ev_count` | 0–10 000, pas 10 | 100 |
| Véhicules électriques — Puissance de recharge par EV (kW) | `ev_charger_power_kw` | 0–100, pas 0.1 | 7.4 |
| HVAC et météo — Part HVAC pilotable | `hvac_controllable_share` | 0–1, pas 0.01 | 0.20 |
| HVAC et météo — Réduction HVAC maximale | `hvac_max_reduction_fraction` | 0–1, pas 0.01 | 0.18 |
| HVAC et météo — Température extérieure (°C) | `outdoor_temperature_c` | −50–60, pas 1 | 30 |
| Économie — Tarif énergie (DT/kWh) | `energy_tariff_dt_per_kwh` | 0–10, pas 0.01 | 0.32 |
| Économie — Prime de pointe (DT/kW/mois) | `monthly_peak_premium_dt_per_kw` | 0–1 000, pas 0.1 | 2.87 |
| Économie — Coût centrale évité (DT/kWh) | `peak_plant_avoided_dt_per_kwh` | 0–10, pas 0.01 | 0.18 |
| Économie — CAPEX BESS (DT/kWh) | `bess_capex_dt_per_kwh` | 0–10 000, pas 1 | 45 |
| Économie — CAPEX logiciel (DT) | `software_capex_dt` | 0–100 000 000, pas 1 000 | 8 000 |
| Économie — CAPEX intégration (DT) | `integration_capex_dt` | 0–100 000 000, pas 1 000 | 7 500 |
| Économie — Facteur CO₂ (kg/kWh) | `grid_emissions_kg_per_kwh` | 0–10, pas 0.01 | 0.55 |
| Scénario — Saison | `season` | `summer` ou `winter` | `summer` |
| Scénario — Seed aléatoire | `seed` | 0–2 147 483 647, pas 1 | 2026 |
| Scénario — Source de prévision | `forecast_source` | `synthetic` ou `public` | `synthetic` |

Paramètres YAML non exposés directement dans la sidebar : fuseau, pas, jours et coefficients de profils; facteur de puissance, bornes nominales et sensibilités réseau; nombres d'équipements PV/HVAC; besoins individuels et horaires EV; durée/rebond HVAC; poids LP et limite d'écrêtement; coûts CAPEX réseau, fraction de CAPEX évitée, durée d'événement et jours/mois; paramètres d'entraînement (jours, estimateurs); coordonnées et paramètres techniques PVGIS; modèles économiques. Certaines valeurs sont utilisées en interne et d'autres ne sont pas modifiables par l'interface.

## 5. Modèles et algorithmes

### Prévision

- **Défaut synthétique** : deux `GradientBoostingRegressor` séparés, un pour la charge et un pour le PV. Variables d'entrée : sin/cos de l'heure, sin/cos du jour de semaine, retard charge d'un pas et retard PV d'un pas. Hyperparamètres observés : 80 estimateurs par défaut, profondeur 2, taux d'apprentissage 0.05, perte Huber, `random_state=seed`. Génération synthétique : 30 jours d'entraînement et 7 jours d'évaluation par défaut, pas de 15 minutes; horizon utilisé : 24 h / 96 pas. Cache LRU par paramètres du modèle.
- **Métriques synthétiques du run mémoire YAML** : charge MAE/RMSE 10.1027/13.0017 kW, persistance 15.0369/19.0134 kW; PV MAE/RMSE 7.7205/14.6886 kW, persistance 12.7741/21.9450 kW. Ces métriques proviennent de l'appel `run_scenario` exécuté pour cette extraction; les séries d'apprentissage restent synthétiques.
- **Modèle public** : Gradient Boosting charge UCI à 15 minutes et PVGIS à l'heure; l'entrée du modèle inclut les variables calendaires et retards `lag_1`, `lag_day`, sin/cos annuels. La série charge est mise à l'échelle par la charge moyenne UCI vers la charge configurée du site; PVGIS en kW/kWp est multiplié par la puissance PV du site.
- **Entraînement public réellement exécuté** : 40 estimateurs, seed 2026, split chronologique 80/20. MAE/RMSE et persistance sont en section 8.
- Le pipeline public enregistre les modèles finaux après évaluation sur la totalité des séries; il n'enregistre pas un estimateur restreint au train dans l'artifact final.

### Optimiseur LP

`ider/optimizer.py::optimize_peak_shaving` appelle `scipy.optimize.linprog(method="highs")`. Variables continues par pas \(t\) : décharge batterie \(b_t\ge0\), baisse de recharge EV \(d_t\ge0\), recharge EV de rattrapage \(u_t\ge0\), baisse HVAC \(h_t\ge0\), et pic \(P\).

Soit \(N_t=L_t-PV_t+EV_t+HVAC_t\), pas \(\Delta t\), poids configurés \(c_b,c_e,c_h\). La fonction objectif réellement codée est :

\[
\min\ P+\Delta t\sum_t[c_b b_t+c_e(d_t+u_t)+c_h h_t]
\]

Contraintes effectivement codées :

\[
N_t-b_t-d_t+u_t-h_t\le P,\qquad
b_t+d_t-u_t+h_t\le K_{\max}
\]
\[
\Delta t\sum_t \frac{b_t}{\sqrt{\eta_{rt}}}
\le \max(0,(SOC-SOC_{\min})E_{\mathrm{BESS}})
\]
\[
\Delta t\sum_t d_t=\Delta t\sum_t u_t
\]
\[
\Delta t\sum_t h_t\le
\Big(\sum_t HVAC_t\Big)\Delta t\,r_{HVAC}
\frac{\min(T_{\max},T_{\mathrm{horizon}})}{T_{\mathrm{horizon}}}
\]

Bornes codées : \(b_t\in[0,P_{\mathrm{BESS,max}}]\); \(d_t\in[0,EV_t]\); \(u_t\in[0,EV^{flex}_t]\); \(h_t\in[0,HVAC_t r_{HVAC}]\); \(P\ge0\). `K_max` vaut 250 kW par défaut. La formulation est continue (LP), pas MILP. Les contraintes portent sur l'énergie EV agrégée; les départs individuels n'y apparaissent pas.

### Agents et conventions physiques

Convention `p_kw`: injection PV et décharge BESS négatives; consommation/charge BESS, EV et HVAC positives.

| Agent | Règles observées |
|---|---|
| PV | \(P_{PV}=-\min(P_{consigne}, P_{nominal}, P_{nominal}\times irradiance_{pu})\); entrée irradiance bornée à 0–1.5 pu. Dans `run_scenario`, la valeur simulée mesurée par l'agent est dérivée directement de la consigne PV issue de la prévision. |
| BESS | Puissance bornée par \(P_{max}\), SOC borné à `[soc_min,soc_max]`. Rendement unidirectionnel \(\sqrt{\eta_{rt}}\). Décharge : \(SOC_{t+1}=SOC_t+P_t\Delta t/(\sqrt{\eta_{rt}}E)\), avec \(P_t<0\). Capacité zéro force la puissance effective à zéro. |
| EV | Agent agrégé borne la consigne entre 0 et puissance flotte. Planificateur individuel : répartit `remaining_kwh` dans le temps restant, sous puissance chargeur et énergie à livrer au pas; énergie livrée plafonnée au besoin. Cette garantie individuelle est testée séparément, pas mesurée dans les KPI du run agrégé. |
| HVAC | Puissance minimum \(P_{base}(1-r_{max})\), durée d'effacement plafonnée; après la durée, puissance permise jusqu'à \(P_{base}(1+rebound)\), plafonnée à la puissance nominale. Paramètres YAML par défaut : réduction 18 %, durée 45 min, rebond 5 %. |

### Réseau, anomalie, sécurité et valeur

- Réseau agrégé : \(S_{kVA}=|P_{kW}|/PF\); taux transformateur \(=100S_{kVA}/capacité_{kVA}\); \(V=V_{nom}- (P-P_{ref})\times0.000025\) pu/kW; \(f=f_{nom}-(P-P_{ref})\times0.00008\) Hz. C'est un proxy linéaire, pas un calcul de flux de puissance.
- La fonction indépendante `detect_anomalies` utilise Isolation Forest, 100 arbres, contamination 0.02 et seed 2026. Le maître utilise à chaque mesure `detect_zscore_anomalies` : z-score basé sur MAD, seuil 3.5; si MAD nul, écart-type classique. Les seuils de sécurité sont 0.95–1.05 pu, 49.8–50.2 Hz, et taux transformateur <100 %.
- Signature : HMAC-SHA256 de la sérialisation canonique de `device_id`, `p_kw`, `reason`, `ts` ISO. La vérification utilise `hmac.compare_digest`. `IDER_HMAC_KEY` fournit une clé d'environnement; sinon une clé aléatoire de démonstration est créée. Il n'y a pas de coffre de secrets/rotation.
- Formules métier réelles : écrêtement \(=\max(0, pic_{avant}-pic_{après})\). Économie énergie mensuelle \(=kWh_{HVAC économisés/jour}\times jours/mois\times tarif\). Économie prime \(=kW_{écrêtés}\times prime\). Économie centrale \(=kW_{écrêtés}\times durée\_événement\times jours/mois\times coût\_évité\). Économie mensuelle = somme de ces trois termes. CAPEX total \(=kWh_{BESS}\times taux_{BESS}+CAPEX_{logiciel}+CAPEX_{intégration}\). ROI \(=CAPEX/(12\times économie mensuelle)\), infini si gains nuls. CAPEX réseau évité \(=CAPEX_{réseau}\times fraction\) configurée. CO₂ annuel \(=kW_{écrêtés}\times h_{événement/jour}\times jours/mois\times facteur_{kg/kWh}\times12/1000\). Le report réseau et le facteur CO₂ sont des hypothèses, pas des résultats mesurés.
- Partage business réellement codé : revenu mensuel agrégateur \(=\min(économies,\ économies\times part + frais\_fixes + kW_{écrêtés}\times paiement\_par\_kW)\); revenu prosumer = reste des économies simulées.

## 6. Résultats de référence — exécution CLI persistée

Commande exécutée : `python orchestrator.py --scenario peak_19h`; rapport et série écrits dans `outputs/`. Faits principaux issus du résumé CLI et du CSV de série; seed 2026, paramètres de base YAML. Le CSV a été écrit le 2 décembre 2026 à 10:14:46 (+01:00), mais ses timestamps simulés vont du **8 décembre 2026 à 08:00 au 9 décembre à 07:45**. Cette différence est un état persistant antérieur, documenté en section 11.

| KPI | Valeur observée/calculée | Source |
|---|---:|---|
| Pic avant iDER | 1 327.76 kW à 19:30 | `outputs/peak_19h_timeseries.csv`, maximum `peak_before_kw` |
| Pic après iDER | 1 096.70 kW à 18:00 | CSV, maximum `peak_after_kw` |
| Puissance écrêtée | 231.06 kW | commande CLI; `BusinessKPIs.peak_shaved_kw` |
| Économie mensuelle | 1 154.91 DT/mois | commande CLI et formule business |
| Dont énergie HVAC | 179.83 DT/mois | CSV, 18.73 kWh économisés sur la journée × 30 jours × 0.32 DT/kWh |
| Dont prime de pointe | 663.15 DT/mois | 231.06 kW × 2.87 DT/kW/mois |
| Dont centrale de pointe évitée | 311.93 DT/mois | 231.06 kW × 0.25 h/j × 30 j × 0.18 DT/kWh |
| Gains annualisés calculés | 13 858.96 DT/an | économie mensuelle CLI × 12 |
| CAPEX total simulé | 38 000 DT | YAML et `calculate_business_kpis` |
| ROI | 2.74 ans | commande CLI et formule business |
| CAPEX réseau reporté | 81 000 DT, soit 18.00 % de 450 000 DT | YAML et `calculate_business_kpis` |
| CO₂ évité | 11.44 t/an | calcul du code à partir des hypothèses YAML |
| Heure de pointe avant / après | 19:30 / 18:00 | CSV, index des maxima |
| Énergie EV déplacée (baisse en période contrainte, compensée hors pointe) | 371.74 kWh | CSV, somme des baisses positives de `ev_baseline_kw - ev_kw` × 0.25 h |
| Énergie EV totale baseline / dispatch | 720.19 / 720.19 kWh | CSV; énergie agrégée journalière |
| Énergie déchargée BESS | 332.04 kWh | CSV, somme de `-bess_kw` × 0.25 h |
| SOC minimal / maximal atteint | 10.00 % / 80.00 % | CSV, `bess_soc` |
| Réduction HVAC maximale | 34.28 kW | CSV, max(`hvac_baseline_kw - hvac_kw`) |
| Énergie HVAC économisée sur l'horizon | 18.73 kWh | CSV, somme de la réduction × 0.25 h |
| Tension minimale / maximale | 0.9851 / 1.0030 pu | CSV, `voltage_pu` |
| Fréquence minimale / maximale | 49.9523 / 50.0095 Hz | CSV, `freq_hz` |
| Charge transformateur maximale avant / après | 111.81 % / 92.35 % | calcul pic / (`1250 kVA × 0.95`) et CSV `transformer_load_pct` après |
| Énergie EV individuellement garantie avant chaque départ dans ce run | **NON DISPONIBLE** | La boucle principale optimise une flotte agrégée; le test du planificateur individuel ne constitue pas un KPI de ce run. |

Les valeurs numériques du résumé sont arrondies à deux décimales; les agrégats non arrondis sont dans le CSV. Ces résultats correspondent à la sortie persistée CLI; le balayage mémoire indépendant utilise le même YAML mais a mesuré 1 155.20 DT/mois. Ne pas fusionner ces deux sorties comme si elles étaient un même run.

## 7. Études de sensibilité — runs en mémoire

Les sensibilités ci-dessous proviennent de nouveaux appels `run_scenario` non persistants, variation d'un seul champ à la fois, autres paramètres YAML conservés, seed 2026. Chaque cellule garde deux décimales. Source des runs : génération effective par `run_scenario`; copie structurée prévue dans `outputs/facts.json`. Les graphiques correspondants figurent dans `outputs/figures/`.

| Variable modifiée | Valeur | Pic après (kW) | Écrêtement (kW) | Économie (DT/mois) | ROI (ans) |
|---|---:|---:|---:|---:|---:|
| BESS capacité (kWh) | 0 | 1 199.37 | 128.39 | 688.02 | 1.88 |
|  | 250 | 1 130.33 | 197.43 | 1 013.29 | 2.20 |
|  | 500 | 1 096.70 | 231.06 | 1 155.20 | 2.74 |
|  | 750 | 1 096.70 | 231.06 | 1 155.20 | 3.55 |
|  | 1 000 | 1 096.70 | 231.06 | 1 155.20 | 4.36 |
| BESS puissance (kW) | 0 | 1 199.37 | 128.39 | 688.02 | 4.60 |
|  | 125 | 1 096.70 | 231.06 | 1 155.20 | 2.74 |
|  | 250 | 1 096.70 | 231.06 | 1 155.20 | 2.74 |
|  | 375 | 1 096.70 | 231.06 | 1 155.20 | 2.74 |
|  | 500 | 1 096.70 | 231.06 | 1 155.20 | 2.74 |
| Nombre d'EV | 0 | 1 077.28 | 117.42 | 675.62 | 4.69 |
|  | 50 | 1 077.28 | 183.88 | 956.10 | 3.31 |
|  | 100 | 1 096.70 | 231.06 | 1 155.20 | 2.74 |
|  | 200 | 1 229.90 | 231.06 | 1 155.20 | 2.74 |
| Tarif (DT/kWh) | 0.00 | 1 096.70 | 231.06 | 975.08 | 3.25 |
|  | 0.16 | 1 096.70 | 231.06 | 1 065.14 | 2.97 |
|  | 0.32 | 1 096.70 | 231.06 | 1 155.20 | 2.74 |
|  | 0.48 | 1 096.70 | 231.06 | 1 245.26 | 2.54 |
|  | 0.64 | 1 096.70 | 231.06 | 1 335.32 | 2.37 |
| Prime pointe (DT/kW/mois) | 0.00 | 1 096.70 | 231.06 | 492.05 | 6.44 |
|  | 1.435 | 1 096.70 | 231.06 | 823.63 | 3.84 |
|  | 2.87 | 1 096.70 | 231.06 | 1 155.20 | 2.74 |
|  | 4.305 | 1 096.70 | 231.06 | 1 486.78 | 2.13 |
|  | 5.74 | 1 096.70 | 231.06 | 1 818.35 | 1.74 |
| Part HVAC pilotable | 0.00 | 903.52 | 231.06 | 975.08 | 3.25 |
|  | 0.05 | 951.82 | 231.06 | 1 020.11 | 3.10 |
|  | 0.10 | 1 000.11 | 231.06 | 1 065.14 | 2.97 |
|  | 0.20 | 1 096.70 | 231.06 | 1 155.20 | 2.74 |
|  | 0.30 | 1 193.29 | 231.06 | 1 245.26 | 2.54 |
|  | 0.40 | 1 289.88 | 231.06 | 1 335.32 | 2.37 |
| Température été (°C) | 20 | 1 048.40 | 231.06 | 1 110.17 | 2.85 |
|  | 30 | 1 096.70 | 231.06 | 1 155.20 | 2.74 |
|  | 35 | 1 120.85 | 231.06 | 1 177.72 | 2.69 |
|  | 40 | 1 144.99 | 231.06 | 1 200.23 | 2.64 |
|  | 50 | 1 193.29 | 231.06 | 1 245.26 | 2.54 |
| Saison (°C inchangée à 30) | `summer` | 1 096.70 | 231.06 | 1 155.20 | 2.74 |
|  | `winter` | 1 050.34 | 231.06 | 1 111.97 | 2.85 |

### Anomalies à vérifier

- **BESS puissance nulle** : le paramètre de capacité reste à 500 kWh; le modèle économique inclut donc toujours un CAPEX BESS de 22 500 DT alors que la puissance est nulle. Le ROI 4.60 ans ne représente pas un système batterie utilisable.
- **BESS au-delà de 500 kWh** : l'écrêtement et l'économie plafonnent ici à 231.06 kW / 1 155.20 DT/mois, alors que le CAPEX et le ROI augmentent; le ROI atteint 4.36 ans à 1 000 kWh.
- **EV nombreux** : à 200 EV, pic après iDER 1 229.90 kW dépasse la limite active transformateur de 1 187.50 kW. Le contrôleur contraint l'écrêtement à 250 kW par pas, pas à une garantie de non-dépassement du transformateur.
- **HVAC pilotable croissant** : le profil HVAC de base croît simultanément avec la part pilotable; au-delà de 20 %, le pic augmente au lieu de diminuer, même si l'écrêtement calculé reste au plafond LP.
- **Température très élevée** : à 50 °C, le pic après atteint 1 193.29 kW, soit au-dessus de la limite active de 1 187.50 kW.
- **Prime de pointe** : les ROI listés sont dérivés du même CAPEX BESS 38 000 DT et de l'économie issue des scénarios; la mécanique du calcul rend naturellement le ROI décroissant avec l'économie.
- Les sensibilités ne sont pas les résultats CLI persistés : notamment 1 155.20 DT/mois en mémoire contre 1 154.91 DT/mois CLI.

## 8. Entraînement sur jeux publics

### UCI Household Electric Power Consumption

- URL exacte : https://archive.ics.uci.edu/dataset/235/individual+household+electric+power+consumption
- Citation indiquée : UCI DOI 10.24432/C58K54; licence dans le rapport : CC BY 4.0, à revérifier à la source.
- Géographie/période/résolution : un foyer à Sceaux, France; décembre 2006 à novembre 2010; mesures à la minute.
- Données brutes présentes localement : 2 075 259 enregistrements; 25 979 valeurs actives manquantes (`?`) selon le comptage antérieur du fichier brut; le pipeline traite les dates/puissances invalides comme absentes.
- Nettoyage réellement appliqué : parse du temps, puissance numérique, regroupement par quart d'heure; bins avec moins de 12 observations sur 15 exclus. Série nettoyée `outputs/training/uci_load_15min.csv` : **136 615** pas valides; après reconstitution de la grille régulière et création des retards `lag_1` / `lag_day`, **135 846** échantillons supervisés.
- Split chronologique : train 108 676; test 27 170. Test du 3 février 2010 18:30 au 26 novembre 2010 20:45.
- Modèle, 40 arbres, seed 2026, validation 0.2 : MAE 0.2872269 kW/foyer, RMSE 0.4832666; persistance MAE 0.2902444, RMSE 0.5037112.

### PVGIS Tunis

- API de données : https://re.jrc.ec.europa.eu/api/v5_3/seriescalc ; documentation : https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis/using-pvgis-5/api-non-interactive-service_en
- Paramètres du rapport : Tunis 36.8065° N, 10.1815° E; période 2015–2023; PVGIS-SARAH3 et ERA5; modèle de référence 1 kWp c-Si, pertes système 14 %, orientation/plan fixe déclarés dans le JSON source.
- Licence d'utilisation/reproduction exacte : **NON DISPONIBLE dans `training_metrics.json`**; vérifier les conditions PVGIS à la source.
- 78 888 heures brutes lues, zéro timestamp ou puissance invalide selon contrôle local; série horaire normalisée 78 888 valeurs kW/kWp. Les 78 864 échantillons supervisés correspondent à l'exclusion des 24 premières valeurs requises pour le lag quotidien.
- Split chronologique : train 63 091; test 15 773. Test du 14 mars 2022 19:00 au 31 décembre 2023 23:00.
- Modèle 40 arbres, seed 2026 : MAE 0.0406702 kW/kWp, RMSE 0.0746710; persistance MAE 0.0532174, RMSE 0.0906037.

Date du rapport d'entraînement : `2026-12-02T09:03:02Z`, fichier `outputs/training/training_metrics.json`. Modèles `models/load_forecaster_uci.joblib` et `models/pv_forecaster_pvgis_tunis.joblib`; séries nettoyées et prévisions 24 h dans `outputs/training/`. Ces données sont étrangères/calculées et ne prouvent pas la performance prédictive en Tunisie. Les modèles publics sont branchés au DERMS et à l'optimiseur seulement si `forecast_source="public"`; le défaut est synthétique. Les contrôleurs BESS/EV/HVAC ne sont pas des modèles entraînés.

## 9. Tests

Résultat final de la suite : **33 réussis, 0 échec**, pytest affiche **96.90 s** et le temps mural mesuré est **100.42 s**. Les fichiers contiennent 33 fonctions `test_*`; le README mentionne encore 32 et doit être corrigé lors d'une demande de mise à jour documentaire.

| Fichier de tests | Vérifications principales |
|---|---|
| `tests/test_analytics.py` | Prévisions synthétiques/publiques et comparaison à la persistance, contraintes de l'optimiseur, rejet d'entrées invalides, Isolation Forest. |
| `tests/test_business_cli.py` | Cohérence du ROI/CAPEX évité depuis les entrées et présence de la config CLI. |
| `tests/test_dashboard.py` | Contraste, presets, sauvegarde SQLite, partage business, sensibilités, mise à jour AppTest, filtrage des séries, reconfiguration des courbes et export PNG. |
| `tests/test_data_pipeline.py` | Unités/préparation des séries, entraînement public et artifacts sauvegardés. |
| `tests/test_foundation.py` | Chargement YAML, dataclasses, SQLite et opérations CRUD. |
| `tests/test_scenario_engine.py` | Exécution mémoire sans effet externe, seed, paramètres et sensibilités physiques, plages réseau des presets, validation. |
| `tests/test_security_derms.py` | Signature HMAC, modification de consigne, dispatch maître, mesure et audit. |
| `tests/test_simulation_agents.py` | Profils 24 h reproductibles, limites SOC, énergie EV avant départ dans l'agent individuel, limites/durée HVAC, PV et réseau. |

Couverture pytest-cov : **NON DISPONIBLE** (aucun rapport de couverture produit).

## 10. Dashboard

Navigation exacte, affichée dans la sidebar : « 1 · Vue d'ensemble du réseau », « 2 · Agents DER en temps réel », « 3 · Scénario de pointe 19 h », « 4 · Business », « 5 · Comparaison de scénarios », « 6 · Journal et audit ». Chaque page montre la mention DONNÉES SIMULÉES et le résumé des foyers, PV, BESS, EV, heure de pic et source de prévision actifs.

| Page / contrôle visible | Effet réel dans le code | État de vérification |
|---|---|---|
| Sidebar commune — Preset de cas d'étude | `params_for_preset` charge les valeurs YAML et met à jour les champs. | **OK** — test des quatre presets. |
| Sidebar — Appliquer | valide `ScenarioParams`, appelle `run_cached_scenario` → `run_scenario`, remplace le résultat global de session. | **OK** — `AppTest` vérifie qu'un tarif changé modifie le KPI affiché. |
| Sidebar — Réinitialiser | restaure les paramètres YAML et recalcule/charge le résultat correspondant. | **OK** — réinitialisation couverte par test AppTest. |
| Sidebar — Enregistrer ce scénario | nom + paramètres JSON dans `saved_scenarios` SQLite; le nom doit être unique. | **OK** — aller-retour SQLite testé; sauvegarde à travers le navigateur non constatée lors de la capture. |
| Sidebar — Comparer avec les scénarios enregistrés | recalcule en mémoire chaque scénario sélectionné puis stocke les résultats comparatifs en session. | **Partiel** — code et helper présents; page capturée sans scénario sauvegardé, donc aucune courbe comparative visible à ce moment. |
| Sidebar — Exporter CSV / Exporter HTML / Exporter PNG | exporte la série active ou la figure Plotly courante; le PNG est préparé avant téléchargement. | **OK/partiel** — test PNG; CSV et HTML sont présents dans le code, téléchargement navigateur non exercé ici. |
| Vue d'ensemble du réseau | KPI, tension, fréquence, taux du transformateur, puissance et courbe via le résultat courant. | **OK** — page ouverte/capture; AppTest et rendu. |
| Agents DER en temps réel — Lecture/Pause, Étape suivante, Curseur de simulation | fait défiler les 96 pas; met à jour PV/BESS/SOC/EV/HVAC et la position de la courbe. | **OK code/rendu** — page capturée; test dédié du défilement navigateur non disponible. |
| Scénario de pointe 19 h — Courbes de charge | radio « Comparer les deux / Sans iDER / Avec iDER » filtre réellement les séries; CSV/HTML/PNG exportables. | **OK** — test vérifie que le sélecteur masque/affiche la vraie série. |
| Business — Modèle économique | recalcule les revenus agrégateur/prosumer selon les parts/frais du modèle YAML; ne modifie pas les séries physiques. | **OK** — test de répartition présent. |
| Business — Calculer les sensibilités (8 points par paramètre) | relance `run_scenario` pour capacité BESS, nombre EV et tarif, puis trace écrêtement, économies, ROI. | **OK code/test** — test de sweep; calcul déclenché à la demande. |
| Business — Qualité de prévision | montre MAE/RMSE du modèle et de la persistance; signale la limite de transfert en source publique. | **OK** — page visible. |
| Comparaison de scénarios | tableau de KPI et charges après iDER superposées, avec ligne de limite du transformateur. | **Partiel** — page ouverte; vide tant qu'aucun résultat enregistré n'est choisi. |
| Journal et audit — Filtrer par niveau | filtre les événements du résultat courant par niveau. | **OK page/contrôle** — page capturée; interaction de filtrage non testée séparément. |

Thème observé dans `.streamlit/config.toml` : fond sombre (`#0E1117`), surface `#1B2433`, texte `#F5F7FA`, accent `#1E6FD9`. CSS des boutons, états désactivés et focus est dans `dashboard/app.py`; un test calcule les contrastes des états déclarés.

Captures disponibles dans `outputs/figures/shot_*.png` : 731×575 pixels, sans métadonnées DPI; elles montrent des vues viewport partielles et ne sont pas des captures haute résolution destinées à l'impression. Le port 8501 était inaccessible pendant l'inspection précédente; Streamlit a été ouvert sur 8502. Une capture comparaison montre l'état sans scénario sauvegardé.

Exports du dashboard courant : CSV, HTML autonome Plotly, PNG préparé depuis la figure. Le CLI génère également `outputs/report.html`, `outputs/peak_19h_graph.html` et `outputs/peak_19h_timeseries.csv`.

## 11. Limites et honnêteté scientifique

- Charge, nuages, arrivée EV, puissance PV appliquée, états BESS/EV/HVAC, tension, fréquence, événements et résultat sont simulés. Les valeurs tarifaires, émissions et coûts sont des hypothèses YAML, pas des données STEG.
- Le réseau est un calcul agrégé linéaire. Il ne modélise ni topologie, ni flux AC, ni pertes détaillées, ni protections, ni déséquilibres phases.
- Les agents sont agrégés, sauf le planificateur EV individuel testé isolément. L'optimiseur LP contraint un bilan EV agrégé; il ne simule pas chaque véhicule connecté/départ dans le scénario maître.
- La production PV `pv_kw` de la série principale est générée en appliquant la consigne issue de la prévision PV. Le tracé « prévu vs simulé » ne constitue donc pas une validation indépendante.
- Les scénarios de démonstration ont été calibrés dans le YAML pour donner un ordre de grandeur de 230 kW écrêtés et environ 1 150 DT/mois; le CAPEX évité à 18 % est défini directement comme hypothèse (`avoided_grid_capex_fraction`), et non estimé par une étude réseau.
- **État persistant** : le CSV CLI a été créé le 2 décembre mais porte une fenêtre simulée du 8 au 9 décembre. `MasterDERMS.forecast_horizon` peut positionner le départ après le dernier timestamp BESS SQLite; le run persisté dépend de l'historique DB. Le run en mémoire est isolé en SQLite mémoire.
- Les séries CLI et mémoire donnent respectivement 1 154.91 et 1 155.20 DT/mois. Elles doivent rester différenciées dans rapport/présentation.
- La ligne « charge transformateur avant » atteint 111.81 % avec les hypothèses par défaut; la vérification sécurité se fait sur les états dispatchés après action, et les sweeps montrent aussi des cas après action au-dessus de 100 %. Le scénario ne garantit donc pas la capacité réseau pour tous les paramètres.
- La sensibilité « HVAC pilotable » change aussi la consommation de base associée; son effet croissant peut accroître le pic après iDER.
- Le modèle tarifaire utilise une énergie HVAC économisée déclarée par la simulation, un événement de pointe de 0.25 h/jour, et un CAPEX évité fixe de 18 %. Ce ne sont pas des factures ou coûts réellement évités.
- Le rapport `training_metrics.json` documente UCI CC BY 4.0; le statut de licence PVGIS n'y est pas explicitement renseigné (**NON DISPONIBLE**). Vérifier les conditions et citations à la source.
- Le README déclare 32 tests, alors que l'inventaire des fonctions et l'exécution actuelle en trouvent 33. Cette documentation est incohérente et devrait être mise à jour.
- Le README indique un entraînement public exécuté le 26 novembre 2026, tandis que le `training_metrics.json` présent a pour horodatage 2 décembre 2026; les métriques et résultats ci-dessus citent le fichier présent.
- `requirements.txt` épingle joblib 1.4.2 mais `.venv` contient 1.6.0. Les figures Matplotlib n'ajoutent pas de dépendance de projet; matplotlib n'est pas dans les exigences.

## 12. Instructions de reproduction — Windows PowerShell

Depuis le dossier projet :

```powershell
cd "C:\Users\21627\Desktop\Projet business value"
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pytest -q
python orchestrator.py --scenario peak_19h
python train_models.py --estimators 40 --seed 2026 --validation-fraction 0.2
python -m streamlit run dashboard/app.py
```

Puis ouvrir `http://localhost:8501`. Durées observées lors des exécutions consignées : tests **96.90 s** (100.42 s murales); CLI environ **42.75 s**; entraînement public demandé environ **62.54 s**. Les temps d'installation des dépendances et d'ouverture initiale Streamlit sont **NON DISPONIBLE**. Sur l'environnement d'extraction, 8501 refusait la connexion lors d'une inspection précédente; un serveur a servi sur 8502. Les étapes CLI génèrent les rapports sous `outputs/`.

La commande `python train_models.py ...` a besoin d'accès Internet pour télécharger les données si les fichiers bruts n'existent pas; elle ne demande pas de clé payante.

## 13. Équipe et contributions

**NON DISPONIBLE** — aucun dépôt Git (`.git`) n'est présent à la racine observée. Aucune contribution individuelle ne peut être attribuée sur preuve.

## Fichiers de faits et figures

Les données structurées sont dans `outputs/facts.json`. L'index décrit chaque graphique et les paramètres associés dans `outputs/figures/INDEX.md`. Figures analytiques : PNG 220 dpi, fond blanc, dimensions 13.33×7.5 pouces. Captures du dashboard : vues viewport PNG 731×575 pixels, résolution DPI non disponible.
