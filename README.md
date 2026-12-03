# iDER AI Orchestrator

Prototype académique réalisé pour le cours **Business Value** (**Digital Grid 2026 — Use case 2 : iDER**), pour illustrer le passage de ressources DER en silos à une orchestration coordonnée selon la boucle **Mesurer → Prévoir → Décider → Agir → Vérifier**.

> **DONNÉES SIMULÉES** — Ce projet ne contient aucune mesure réelle de la STEG, aucun tarif contractuel et aucune donnée client. Les profils, équipements, prix, émissions et résultats sont synthétiques et servent uniquement à une démonstration pédagogique.

## Scénario

Le scénario `peak_19h` représente une pointe résidentielle tunisienne. Le DERMS anticipe la pointe, décale la recharge agrégée des EV, réduit temporairement le HVAC, utilise le BESS si le cas étudié en contient un, et vérifie tension, fréquence et transformateur.

Le scénario de départ, **sans batterie** et avec la climatisation pilotable jusqu'à **120 min**, calcule environ **145 kW** d'écrêtement, **1 090 DT/mois** d'économies, 15 500 DT d'investissement et un temps de retour de **1,2 an**. Avec la batterie de 500 kWh : 231 kW, 1 204 DT/mois, 445 500 DT et 30,8 ans. Ces montants sont simulés à partir du YAML. Le report de CAPEX réseau (81 000 DT) est une hypothèse fixe.

Hypothèses du modèle :

- L'horizon va de 7 h à 7 h. La batterie se recharge (heures solaires d'abord) et revient à son SOC initial de 20 %.
- La recharge EV n'est rattrapée qu'après avoir été reportée.
- Prix batterie de 860 DT/kWh : milieu de 821-900 DT/kWh, estimation pour un BESS de 430 kWh dédouané en Tunisie, hors installation (ProTunisie, juin 2026); pas un devis.
- Le CO₂ net compte la climatisation évitée moins les pertes de batterie; il peut être négatif.

## Installation

Python **3.11 ou supérieur** est requis.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Le stockage local par défaut est SQLite (`ider.db`). La base et ses tables sont créées au premier lancement. L'URL peut être remplacée avec la variable d'environnement `IDER_DATABASE_URL` lorsqu'on utilise directement `create_database`; pour le scénario CLI, elle se trouve dans `config/scenario_peak_19h.yaml`.

## Lancer le scénario

Depuis la racine du projet :

```powershell
python orchestrator.py --scenario peak_19h
```

La CLI affiche les cinq étapes :

1. `load_agents()`
2. `forecast_horizon(24)`
3. `optimize_flexibility()`
4. `dispatch_setpoints()`
5. `verify_and_log()`

Les résultats sont persistés dans SQLite et dans `outputs/` :

- `report.html` — rapport autonome contenant les KPI et les courbes Plotly ;
- `peak_19h_graph.html` — graphique interactif autonome ;
- `peak_19h_timeseries.csv` — série temporelle de l'exécution.

## Entraîner sur les jeux publics

Pour télécharger les sources configurées et entraîner les modèles charge/PV avec une séparation chronologique :

```powershell
python train_models.py
```

Le script télécharge l'archive UCI (environ 20 MB) et la série PVGIS de 2015–2023 pour les coordonnées de Tunis définies dans `config/scenario_peak_19h.yaml`. Aucun jeton payant n'est requis. Il prépare le compteur UCI en puissance moyenne par 15 minutes et la sortie PVGIS en kW/kWp horaires, mesure MAE/RMSE sur les 20 % chronologiquement les plus récents, compare au baseline de persistance, puis réentraîne les artefacts finaux sur l'historique complet après l'évaluation.

- Les archives sources sont gardées dans `data/raw/` (ignoré par Git).
- Les séries nettoyées, modèles sérialisés (`models/*.joblib`), prévisions suivantes et métriques sont enregistrés sous `outputs/training/` et `models/`.
- Options : `python train_models.py --estimators 60 --seed 2026 --validation-fraction 0.2`.
- Le rapport `outputs/training/training_metrics.json` consigne les périodes d'entraînement/test, métriques, unités, géographie, URL et provenance.

Entraînement public exécuté le **26 novembre 2026** avec 40 arbres et seed 2026 :

| Modèle / jeu de test chronologique | Échantillons train/test | MAE modèle | MAE persistance | RMSE modèle | RMSE persistance |
|---|---:|---:|---:|---:|---:|
| UCI, charge d'un foyer français (kW, pas 15 min) | 108 676 / 27 170 | 0,2872 | 0,2902 | 0,4833 | 0,5037 |
| PVGIS, rendement PV estimé à Tunis (kW/kWp, horaire) | 63 091 / 15 773 | 0,0407 | 0,0532 | 0,0747 | 0,0906 |

Ce sont des métriques de validation sur ces sources précises, pas une preuve de performance en Tunisie ou de gain DERMS. Les deux CSV de prévision couvrent les 24 heures suivant la fin de chaque historique (2010 pour UCI, 2023 pour PVGIS), et ne sont **pas** des prévisions en temps réel pour aujourd'hui.

**Interprétation importante :** le modèle UCI décrit un seul foyer français; PVGIS est une production calculée pour une installation de référence à Tunis, pas une mesure de parc PV. Par défaut, le dashboard utilise les prévisionneurs synthétiques. Le choix **Modèles publics entraînés (UCI / PVGIS)** (page Paramètres, onglet Simulation) charge les artefacts préentraînés, met la charge à l'échelle de la charge moyenne configurée du site et la production PV à l'échelle de la puissance installée. Les prévisions publiques sélectionnées alimentent alors l'optimiseur, mais ne sont pas des prévisions STEG et leur transfert géographique et temporel reste limité. Les agents BESS/EV/HVAC restent des contrôleurs déterministes, non entraînés par apprentissage automatique; entraîner des contrôleurs sûrs demanderait des données d'état/action, de confort, de consentement et d'exploitation représentatives.

## Tableau de bord

```powershell
python -m streamlit run dashboard/app.py
```

Ouvrir ensuite `http://localhost:8501`.

Les sept pages partagent le même `ScenarioResult` :

1. **Synthèse** : résultat principal, courbe de charge, contribution de chaque ressource, état du réseau.
2. **Pointe du soir** : cinq courbes détaillées et exports CSV / HTML / PNG.
3. **Pilotage des ressources** : lecture pas à pas de la journée.
4. **Valeur métier** : économies, intérêt de la batterie, partage des gains, sensibilités.
5. **Comparaison** : jusqu'à trois scénarios enregistrés face au scénario actif.
6. **Paramètres** : cas d'étude, hypothèses, Appliquer / Réinitialiser, enregistrement (SQLite).
7. **Journal d'audit** : événements filtrables du dernier calcul.

Cas d'étude disponibles : sans batterie avec climatisation 120 min (départ), batterie 500 kWh, été chaud, forte pénétration EV, sans batterie avec climatisation 45 min.

Le code est réparti entre `dashboard/app.py` (navigation), `views.py` (pages), `figures.py` (graphiques), `state.py` (calculs et état) et `theme.py` (styles).

La source **Synthétique (simulation)** est le défaut. **Modèles publics entraînés (UCI / PVGIS)** charge les artefacts produits par `train_models.py`, normalise la charge UCI à la charge moyenne configurée et multiplie le rendement PVGIS par la capacité PV du site. L'interface signale la limite de transfert : UCI porte sur un foyer français; PVGIS est une estimation, pas une mesure d'installation réelle.

## Tests

```powershell
python -m pytest -q
```

Résultat vérifié dans cet environnement : **48 tests réussis**. Les tests couvrent les profils reproductibles, limites SOC, livraison EV avant départ, confort/durée HVAC, enveloppe PV, tension/fréquence des presets, entraînement et prévisions publiques mises à l'échelle, contraintes LP, reproductibilité/sensibilité des paramètres, partage des revenus, persistance SQLite, changements de KPI via Streamlit `AppTest`, signatures HMAC, ROI et exports PNG.

## Datasets publics pour démarrer l'entraînement

Les liens ci-dessous sont des sources publiques ou des portails officiels consultés le **26 novembre 2026**. Vérifier la licence, les conditions d'utilisation, la version et la citation directement sur chaque page avant toute réutilisation ou redistribution. Ces jeux de données ne sont pas des données STEG, et les données de pays étrangers ne représentent pas automatiquement la Tunisie.

### Par où commencer

1. **Prévision de charge — petit jeu pour démarrer** : [UCI Individual Household Electric Power Consumption](https://archive.ics.uci.edu/dataset/235/individual+household+electric+power+consumption). Environ 2,07 millions de mesures à la minute, pour un seul foyer en France (2006–2010), licence CC BY 4.0. Il contient des valeurs manquantes; vérifier les champs et unités, traiter les manquants puis agréger à 15 minutes. C’est le choix le plus léger pour construire et tester un premier import, pas un profil national.
2. **Prévision PV en Tunisie — météo/production calculée** : [API PVGIS 5.3 (Commission européenne/JRC)](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis/using-pvgis-5/api-non-interactive-service_en). Elle permet de demander des séries temporelles à partir de coordonnées; sélectionner un point tunisien et une base disponible en Afrique (par exemple SARAH3 ou ERA5, selon l’outil). PVGIS fournit des estimations dérivées de bases météo/irradiation, pas les mesures d'une centrale STEG. La page documente paramètres et formats JSON/CSV; respecter les limites de requêtes.
3. **Production PV mesurée — validation hors Tunisie** : [NREL PVDAQ Public Datasets (OEDI)](https://data.openei.org/submissions/4568), DOI [10.25984/1846021](https://doi.org/10.25984/1846021), indiqué comme publiquement accessible sous CC BY 4.0. Séries de sites PV et métadonnées; certains sites ont aussi irradiance, température, vent et précipitations. Choisir les installations avec métadonnées compatibles et citer le jeu.
4. **Recharge EV** : [ACN-Data (Caltech)](https://ev.caltech.edu/dataset). Sessions de recharge, heures de connexion/déconnexion, énergie livrée et, selon l’accès, séries de courant. L’API demande une inscription et un jeton. Vérifier les conditions d’utilisation avant de conserver ou partager les données; surveiller particulièrement les fuseaux horaires et la pagination de l’API.
5. **Charges de bâtiments/HVAC** : [Building Data Genome Project 2 (BDG2)](https://github.com/buds-lab/building-data-genome-project-2). Compteurs horaires de 3 053 équipements dans 1 636 bâtiments (2016–2017), incluant électricité, chauffage et refroidissement. La licence du dépôt est CC BY-SA 4.0 : attribution et partage à l’identique pour les adaptations selon les termes applicables. Utile pour prévoir des charges de bâtiments; ne fournit pas à lui seul les consignes HVAC, températures intérieures et réponses de confort nécessaires à entraîner un contrôleur de flexibilité sûr.

### Sources complémentaires et contexte tunisien

- [London Smart Meter Energy Consumption](https://data.london.gov.uk/dataset/smartmeter-energy-consumption-data-in-london-households-vqm0d) : mesures de 5 567 foyers à la demi-heure (2011–2014), avec données de tarifs horaires pour une partie des clients; l’archive complète est d’environ 765 MB compressée et 167 millions de lignes décompressées. Licence indiquée : CC BY 4.0. Commencer par un échantillon ou les fichiers partitionnés, plutôt que charger le ZIP complet en mémoire.
- [Open Power System Data — Time series](https://data.open-power-system-data.org/time_series/) : charge, production solaire/éolienne et prix agrégés pour 32 pays européens, avec fichiers au quart d’heure, à la demi-heure et à l’heure. La version consultée couvre des données jusqu’à mi-2020; c’est un jeu historique de référence, **pas** de la télémétrie tunisienne ni des mesures locales de tension.
- [Catalogue national tunisien des données ouvertes — recherche STEG](https://catalog.data.gov.tn/fr/dataset?q=STEG) et [recherche énergie](https://catalog.data.gov.tn/fr/dataset?q=energie) : le catalogue consulté propose notamment des informations de réseau des districts/agences et des séries de production mensuelle par origine. Ces éléments peuvent contextualiser ou calibrer des agrégats, mais ne remplacent pas des profils de compteurs à 15 minutes. Demander à l’encadrant ou à l’opérateur un accès autorisé si des données détaillées STEG sont indispensables.

### Quels agents entraînent réellement un modèle ?

Dans la version actuelle, l'apprentissage automatique concerne surtout la **prévision de charge et de PV**. Les agents **BESS, EV et HVAC** appliquent des règles/contraintes explicites et l’optimiseur LP choisit leurs consignes; ils ne sont pas des agents ML à entraîner. Conserver cette approche déterministe pour la sécurité tant qu’on ne dispose pas de données de contrôle appropriées. Un futur apprentissage de contrôle exigerait au minimum des historiques synchronisés d'état, consigne, puissance réelle, SOC/énergie livrée, météo et, pour le HVAC, température intérieure/confort et consentement.

Les mesures de tension/fréquence du modèle de réseau sont également simulées. Les jeux de consommation cités ne contiennent pas de mesures de départ électrique tunisien; ne pas les présenter comme un entraînement de réseau local.

### Préparation avant entraînement

1. Télécharger un échantillon vers un répertoire local non versionné (ne pas committer de gros fichiers, données personnelles ou jetons d'API).
2. Garder avec les fichiers une fiche de provenance : URL, date/version, licence, citation, zone géographique, fuseau horaire, résolution et unités.
3. Normaliser les timestamps en UTC en conservant le fuseau d’origine; dédupliquer, détecter les trous et valeurs aberrantes, puis convertir les puissances/énergies sans confondre kW, kWh et kWh par intervalle.
4. Aligner les séries à 15 minutes. Pour une puissance moyenne, agréger par moyenne pondérée de durée; pour une énergie d'intervalle, sommer les valeurs correspondantes.
5. Faire des séparations entraînement/validation/test **chronologiques** (pas un mélange aléatoire de points adjacents) et comparer au baseline de persistance.
6. Documenter les limites de transfert géographique : climat, habitudes, calendrier, tarifs et parc d'équipements tunisiens peuvent différer sensiblement.

**Important :** `train_models.py` ingère UCI et PVGIS, entraîne les deux modèles publics, enregistre les métriques et produit les artefacts sous `models/` et `outputs/training/`. Ces données n'alimentent pas le scénario par défaut; l'optimiseur ne consomme les prévisions publiques que si cette source est choisie dans le dashboard. Les prévisionneurs synthétiques restent disponibles pour comparer une simulation contrôlée et reproductible.

## Architecture

Le détail des composants, tables et flux est dans [docs/architecture.md](docs/architecture.md).

| Couche | Démonstration |
|---|---|
| Équipements | PV, BESS, flotte EV, HVAC et mesures réseau simulées |
| Communication | Bus en mémoire avec topics `der/{type}/{id}/state` et `.../setpoint` |
| Cloud / Edge | Agent maître DERMS, couche SQLAlchemy/SQLite, stockage des états et KPI |
| Analytique & IA | Gradient Boosting, baseline persistance, LP SciPy, z-score robuste (Isolation Forest codé mais non utilisé par le DERMS) |
| Marchés & opérateurs | Contexte STEG/agrégateur/prosumers illustré par le scénario et les KPI économiques synthétiques |

## Ce qui est simulé et limites

- Les profils de 30 jours d'apprentissage et 7 jours d'évaluation sont générés avec des fonctions synthétiques, un seed fixe et un pas de 15 minutes. Le modèle prévoit un horizon de 24 h.
- Le réseau est un modèle agrégé et simplifié; il ne résout pas un flux de puissance AC, les protections ni la topologie réelle d'un départ.
- Les agents PV, BESS, EV et HVAC sont des agrégats. La planification LP équilibre l'énergie EV reportée sur l'horizon; le modèle de véhicule individuel vérifie aussi la faisabilité de livraison avant départ.
- Le rendement, les coûts en DT, les émissions, la prime de pointe et le CAPEX évité sont des hypothèses modifiables dans `config/scenario_peak_19h.yaml`.
- HMAC fournit une authentification/intégrité de démonstration. La clé est éphémère si `IDER_HMAC_KEY` n'est pas défini; ce mécanisme n'est pas une gestion de secrets ni un contrôle d'accès de production.
- Le bus n'est pas un broker distribué; SQLite, l'horloge simulée et l'interface Streamlit ne constituent pas une plateforme opérationnelle.
- La source de prévision change ce que voit l'optimiseur, ainsi que le PV et la climatisation qui en dérivent; la charge « réelle » des foyers reste synthétique. Sa graine est aussi celle du premier jour d'entraînement, donc ce n'est pas un test indépendant. La production PV utilisée est la prévision elle-même.
- Avec la prévision publique, le cas de départ passe de 145 à 94 kW d'écrêtement.
- Sans batterie, la marge est faible (99,6 % de la limite du transformateur). La limite est respectée sur les 11 graines testées, mais le LP ne l'impose pas comme contrainte.
- Le confort intérieur n'est pas modélisé et le rebond HVAC est sous-estimé (un seul pas de 15 min).
- Le retour est calculé sur 12 mois identiques, sans actualisation, coûts annuels, équipements de pilotage, ni vieillissement de la batterie.

## Évolutions possibles

- Broker MQTT réel avec certificats, ACL, QoS et reprise sur incident.
- Intégration de protocoles **IEEE 2030.5**, **OpenADR** et **IEC 61850**.
- Adaptateur de persistance vers **PostgreSQL** ou **Firebase** derrière la couche `ider/db.py`.
- Flux de mesures terrain validées, modèle réseau détaillé, gestion des consentements EV/HVAC et secrets rotatifs.
- Optimisation multi-départs, contraintes de confort individualisées, tarifs horaires réels validés et coûts de vieillissement BESS.
