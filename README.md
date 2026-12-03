# iDER AI Orchestrator

Démonstrateur universitaire **Digital Grid 2026 — Use case 2 : iDER**, pour illustrer le passage de ressources DER en silos à une orchestration coordonnée selon la boucle **Mesurer → Prévoir → Décider → Agir → Vérifier**.

> **DONNÉES SIMULÉES** — Ce projet ne contient aucune mesure réelle de la STEG, aucun tarif contractuel et aucune donnée client. Les profils, équipements, prix, émissions et résultats sont synthétiques et servent uniquement à une démonstration pédagogique.

## Scénario

Le scénario `peak_19h` représente une pointe résidentielle tunisienne. Le DERMS anticipe la pointe, décharge le BESS dans ses limites de SOC, décale la recharge agrégée des EV, réduit temporairement le HVAC et vérifie tension, fréquence et transformateur.

Une exécution locale de référence a calculé environ **231 kW** d'écrêtement, **1 155 DT/mois** d'économies, un **ROI de 2,74 ans** et un report de CAPEX réseau de **81 000 DT (18 %)**. Ces montants sont calculés à partir de la simulation et des paramètres YAML; ils ne sont pas des données ou promesses réelles.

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

**Interprétation importante :** le modèle UCI décrit un seul foyer français; PVGIS est une production calculée pour une installation de référence à Tunis, pas une mesure de parc PV. Par défaut, le dashboard utilise les prévisionneurs synthétiques. Le choix **Modèles publics entraînés (UCI / PVGIS)** dans la section Scénario charge les artefacts préentraînés, met la charge à l'échelle de la charge moyenne configurée du site et la production PV à l'échelle de la puissance installée. Les prévisions publiques sélectionnées alimentent alors l'optimiseur, mais ne sont pas des prévisions STEG et leur transfert géographique et temporel reste limité. Les agents BESS/EV/HVAC restent des contrôleurs déterministes, non entraînés par apprentissage automatique; entraîner des contrôleurs sûrs demanderait des données d'état/action, de confort, de consentement et d'exploitation représentatives.

## Tableau de bord

```powershell
python -m streamlit run dashboard/app.py
```

Ouvrir ensuite `http://localhost:8501`.

Les six pages partagent le même `ScenarioResult` calculé en mémoire. Tous les contrôles de configuration sont dans la sidebar (sections repliables), les pages ne chargent plus les séries CSV historiques comme source active.

### Paramètres et presets

| Section | Paramètres modifiables |
|---|---|
| Réseau | Nombre de foyers, capacité apparente du transformateur (kVA), surcroît de demande au pic (kW), heure du pic |
| PV | Puissance installée (kWp) |
| Batterie BESS | Puissance (kW), capacité (kWh), SOC minimum/maximum/initial, rendement aller-retour |
| Véhicules électriques | Nombre d'EV, puissance de recharge par véhicule |
| HVAC et météo | Part pilotable, réduction maximale, température extérieure |
| Économie | Tarif énergie, prime de pointe, coût de centrale évité, CAPEX BESS/logiciel/intégration, facteur CO₂ |
| Scénario | Saison, seed aléatoire, source de prévision |

Les valeurs initiales et hypothèses sont dans `config/scenario_peak_19h.yaml`. Les presets remplissent la sidebar : **Quartier résidentiel Tunis (200 foyers)** reprend les valeurs YAML; **Été chaud (forte clim)** passe à 40 °C avec plus de HVAC pilotable; **Forte pénétration EV** porte la flotte à 250; **Sans batterie** fixe la puissance et la capacité BESS à zéro. Ce sont des cas de démonstration simulés, pas des mesures de terrain.

**Appliquer** valide les valeurs, exécute `run_scenario` et met à jour le résultat partagé. **Réinitialiser** restaure les valeurs YAML et recalcule. **Enregistrer ce scénario** conserve le nom et les paramètres en session et dans la table SQLite `saved_scenarios`. La sélection multiple **Comparer avec les scénarios enregistrés** recalcule les scénarios sauvegardés et les rend disponibles dans la page Comparaison. Les boutons communs **Exporter CSV / HTML / PNG** téléchargent le résultat actuellement appliqué. Un cache de paramètres évite de répéter les mêmes calculs.

### Pages et actions

1. **Vue d'ensemble du réseau** — KPI du scénario actif, tension, fréquence, taux du transformateur et courbes; la limite active du transformateur est affichée sur la courbe.
2. **Agents DER en temps réel** — sélection d'un pas de 15 minutes; **Lecture / Pause** avance automatiquement chaque seconde, **Étape suivante** avance d'un pas. Les puissances PV/BESS/EV/HVAC et le SOC sont actualisés sur le pas sélectionné.
3. **Scénario de pointe 19 h** — le sélecteur **Comparer les deux / Sans iDER / Avec iDER** masque réellement la série de charge non sélectionnée. SOC, EV, HVAC, tension et limite transformateur restent visibles; exports de la page en CSV/HTML/PNG.
4. **Business** — KPI du résultat actif, sélecteur de modèle économique et partage calculé entre agrégateur/prosumer. **Calculer les sensibilités** lance huit scénarios par axe (capacité BESS, nombre d'EV, tarif); chaque point relance le moteur et trace l'écrêtement, l'économie mensuelle et le ROI. Le calcul est mis en cache et s'exécute à la demande car il lance plusieurs simulations.
5. **Comparaison de scénarios** — tableau de KPI et courbes des scénarios sauvegardés sélectionnés, superposées au scénario actif.
6. **Journal et audit** — événements émis par le dernier calcul, filtrables par niveau.

Les modèles de partage (**Abonnement SaaS**, **Gagnant-gagnant**, **Pay-per-use**, **Contrat d'efficacité**) et leurs parts/frais/primes sont des hypothèses dans la section `business.business_models` du YAML. Par défaut : 10 % + 150 DT/mois pour SaaS, 30 % pour gagnant-gagnant, 10 % + 0,5 DT/kW écrêté pour pay-per-use et 40 % pour le contrat d'efficacité. Le revenu agrégateur est plafonné aux économies simulées; le reliquat revient au prosumer. Ce sont des paramètres pédagogiques, pas des offres commerciales. La page Business montre aussi MAE/RMSE des prévisionneurs et du baseline de persistance.

Les huit points de sensibilité couvrent 0 à 2 fois la capacité BESS courante, 0 à 2 fois le nombre d'EV courant (avec un minimum d'échelle) et 0 à 2 fois le tarif courant (avec un plancher d'affichage), puis relancent chaque cas via `run_scenario`. Ces plages sont des balayages de démonstration, pas des recommandations d'investissement.

La source **Synthétique (simulation)** est le défaut. **Modèles publics entraînés (UCI / PVGIS)** charge les artefacts produits par `train_models.py`, normalise la charge UCI à la charge moyenne configurée et multiplie le rendement PVGIS par la capacité PV du site. L'interface signale la limite de transfert : UCI porte sur un foyer français; PVGIS est une estimation, pas une mesure d'installation réelle.

### Captures décrites

- **Vue d'ensemble** : quatre tuiles d'écrêtement/économie, tension, fréquence et charge du transformateur, puis les courbes de charge.
- **Agents temps réel** : un pas de 15 minutes avec puissances PV/BESS/EV/HVAC, SOC et boutons Lecture/Pause.
- **Scénario 19 h** : la courbe de charge visible suit le mode choisi; SOC BESS, puissance EV, HVAC et tension restent affichés.
- **Business** : économies mensuelles, ROI, report de CAPEX, émissions et partage de gains; sensibilités multi-paramètres affichées en courbes.
- **Comparaison** : KPI et charge après iDER de plusieurs scénarios sauvegardés sur un même graphique.
- **Journal** : horodatage, niveau et message des événements du dernier calcul.

## Tests

```powershell
python -m pytest -q
```

Résultat vérifié dans cet environnement : **32 tests réussis**. Les tests couvrent les profils reproductibles, limites SOC, livraison EV avant départ, confort/durée HVAC, enveloppe PV, tension/fréquence des presets, entraînement et prévisions publiques mises à l'échelle, contraintes LP, reproductibilité/sensibilité des paramètres, partage des revenus, persistance SQLite, changements de KPI via Streamlit `AppTest`, signatures HMAC, ROI et exports PNG.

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
| Analytique & IA | Gradient Boosting, baseline persistance, LP SciPy, Isolation Forest |
| Marchés & opérateurs | Contexte STEG/agrégateur/prosumers illustré par le scénario et les KPI économiques synthétiques |

## Ce qui est simulé et limites

- Les profils de 30 jours d'apprentissage et 7 jours d'évaluation sont générés avec des fonctions synthétiques, un seed fixe et un pas de 15 minutes. Le modèle prévoit un horizon de 24 h.
- Le réseau est un modèle agrégé et simplifié; il ne résout pas un flux de puissance AC, les protections ni la topologie réelle d'un départ.
- Les agents PV, BESS, EV et HVAC sont des agrégats. La planification LP équilibre l'énergie EV reportée sur l'horizon; le modèle de véhicule individuel vérifie aussi la faisabilité de livraison avant départ.
- Le rendement, les coûts en DT, les émissions, la prime de pointe et le CAPEX évité sont des hypothèses modifiables dans `config/scenario_peak_19h.yaml`.
- HMAC fournit une authentification/intégrité de démonstration. La clé est éphémère si `IDER_HMAC_KEY` n'est pas défini; ce mécanisme n'est pas une gestion de secrets ni un contrôle d'accès de production.
- Le bus n'est pas un broker distribué; SQLite, l'horloge simulée et l'interface Streamlit ne constituent pas une plateforme opérationnelle.

## Évolutions possibles

- Broker MQTT réel avec certificats, ACL, QoS et reprise sur incident.
- Intégration de protocoles **IEEE 2030.5**, **OpenADR** et **IEC 61850**.
- Adaptateur de persistance vers **PostgreSQL** ou **Firebase** derrière la couche `ider/db.py`.
- Flux de mesures terrain validées, modèle réseau détaillé, gestion des consentements EV/HVAC et secrets rotatifs.
- Optimisation multi-départs, contraintes de confort individualisées, tarifs horaires réels validés et coûts de vieillissement BESS.
#   i d e r - a i - o r c h e s t r a t o r  
 #   i d e r - a i - o r c h e s t r a t o r  
 