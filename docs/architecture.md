# Architecture — iDER AI Orchestrator

> Tous les équipements, mesures, participants et résultats décrits ici sont des **DONNÉES SIMULÉES**. Le projet est un prototype pédagogique, pas un DERMS raccordé au réseau STEG.

## Boucle d'orchestration

À chaque pas de 15 minutes, le DERMS applique le processus suivant :

1. **Mesurer** — profils synthétiques, dernier état équipement et calcul réseau agrégé.
2. **Prévoir** — source synthétique par défaut (modèles entraînés/cachés sur données synthétiques), ou modèles publics UCI/PVGIS préentraînés sélectionnés dans l'interface; l'horizon est de 24 h.
3. **Décider** — LP de peak shaving sous contraintes de puissance, énergie BESS (charge, décharge, SOC final égal ou supérieur au SOC initial), rattrapage EV après report et réduction HVAC. L'horizon va de 7 h à 7 h.
4. **Agir** — consignes HMAC publiées sur le bus puis appliquées par les agents.
5. **Vérifier** — mesure du résultat, contrôle des seuils réseau et journalisation de l'écart et des anomalies.

La CLI présente ces étapes en cinq appels. Le dashboard lance le même scénario.

## Couches

### 1. Équipements

`ider/simulation/profiles.py` produit 96 points par jour pour la charge résidentielle, l'irradiance, la production PV et les arrivées synthétiques d'EV. `ider/simulation/grid.py` traduit la puissance agrégée en tension, fréquence et taux de charge du transformateur.

Les classes d'agents dans `ider/agents/` représentent des ressources agrégées :

- **PV** : génération limitée par l'irradiance et la puissance nominale.
- **BESS** : puissance bornée, SOC configurable (10–90 % par défaut), rendement aller-retour et état lu depuis SQLite.
- **EV** : puissance de flotte bornée; le planificateur individuel calcule la recharge selon le temps restant et l'énergie encore à livrer.
- **HVAC** : réduction bornée par le confort, durée maximale et rebond léger après effacement.

Convention de signe des puissances `DERState.p_kw` : PV et décharge BESS négatifs (injection), charge BESS, EV et HVAC positifs (consommation).

### 2. Communication

`ider/bus.py` fournit un bus local en mémoire, avec files FIFO par topic et abonnements exacts. La convention de nommage est :

```text
der/{type}/{id}/state
der/{type}/{id}/setpoint
```

Les consignes émises sont signées et vérifiées avant d'être remises à l'agent. Le transport et le bus ne sont pas persistants ni distribués.

### 3. Cloud / Edge

`ider/agents/master_derms.py` orchestre la boucle. `ider/db.py` isole l'accès SQLAlchemy et fournit SQLite par défaut; l'URL est configurable pour préparer un adaptateur de persistance différent.

| Table | Rôle |
|---|---|
| `devices` | Type, site, puissance, capacité et paramètres JSON |
| `states` | Historique des états et SOC |
| `forecasts` | Valeurs prévues par pas/horizon, type et MAE |
| `setpoints` | Commandes reçues, justification et signature |
| `grid_metrics` | Tension, fréquence, charge transformateur et puissance |
| `events` | Événements opérationnels, réseau et audit |
| `kpis` | Indicateurs par exécution |
| `saved_scenarios` | Noms uniques et paramètres JSON des scénarios sauvegardés depuis le dashboard |

Les API distantes, gestion d'identités et réplication cloud ne sont pas implémentées.

### 4. Analytique & IA

- `ider/forecasting.py` entraîne séparément deux `GradientBoostingRegressor` pour la charge et la production PV à partir de profils synthétiques; le cache évite de réentraîner un modèle identique à chaque variation de paramètres.
- L'évaluation est réalisée sur 7 jours distincts et expose MAE/RMSE pour le modèle et une persistance à un pas.
- `train_models.py` et `ider/data_pipeline.py` constituent un pipeline séparé d'entraînement sur sources publiques : import UCI à la minute, agrégation puissance à 15 minutes et PVGIS horaire à Tunis. Ils effectuent une séparation chronologique train/test, comparent MAE/RMSE à la persistance, sérialisent les modèles avec joblib et exportent une prévision de 24 h après la fin de chaque série.
- Le passage sur jeux publics a été exécuté. Le rapport, les données préparées, les prévisions et les artefacts sont sous `outputs/training/` et `models/`; les URL, licences, unités et périodes sont dans `outputs/training/training_metrics.json`.
- Le choix de source **Modèles publics entraînés (UCI / PVGIS)** charge les artefacts joblib mis en cache et transmet leurs prévisions à l'optimiseur. La charge UCI (un foyer français) est normalisée à la charge moyenne configurée du site; le rendement PVGIS (kW/kWp) est multiplié par la puissance PV installée. Les métriques sont mises à l'échelle de la même façon. Cette adaptation n'efface pas la limite de transfert géographique; les modèles ne constituent pas une prévision STEG.
- L'enveloppe solaire empêche une production PV prévue pendant la nuit.
- Le DERMS utilise `detect_zscore_anomalies` (z-score robuste); `detect_anomalies` (Isolation Forest) existe mais n'est appelée que par les tests; les seuils opérationnels de tension, fréquence et transformateur sont contrôlés séparément.
- `ider/optimizer.py` utilise `scipy.optimize.linprog` (HiGHS). Le BESS se charge (heures solaires d'abord) et se décharge entre ses bornes de SOC, puis revient au moins à son SOC initial. Le rattrapage EV ne précède jamais le report et un terme de lissage limite le nouveau pic. Le HVAC respecte sa réduction maximale et un budget de durée (120 min par défaut). La réduction agrégée est plafonnée; la limite du transformateur est vérifiée mais n'est pas une contrainte du LP.

La prévision synthétique est entraînée une fois par configuration de modèle et réutilisée en cache. Le pipeline public est lancé séparément avec `python train_models.py`; dashboard et CLI choisissent la source par paramètre, et ni l'un ni l'autre n'est un modèle de production validé sur l'historique d'un opérateur.

### 5. Marchés & opérateurs

Le scénario nomme explicitement le contexte tunisien **STEG / DSO**, l'agrégateur et les prosumers, mais ne simule pas de marché de gros ou d'ordres contractuels. `ider/business.py` chiffre, à partir de la configuration et de la simulation, les économies d'énergie/pointe, le coût de centrale évité, CAPEX, temps de retour et CO₂ évité net (climatisation évitée moins pertes de batterie). Le report de CAPEX réseau est une hypothèse fixe. Des hypothèses YAML définissent aussi le partage des gains et les frais des quatre modèles économiques affichés.

L'analyse de sensibilité relance réellement `run_scenario` pour huit valeurs de capacité et de prix de batterie, de prime de pointe et de nombre d'EV. Le partage des gains est affiché pour les quatre modèles économiques, sans altérer les flux physiques.

## Dashboard dynamique

`dashboard/app.py` gère la navigation, `views.py` les pages, `figures.py` les graphiques, `state.py` les calculs en cache et l'état partagé, `theme.py` les styles. Toutes les pages lisent un seul `ScenarioResult`, conservé en `st.session_state`.

- Sept pages : Synthèse, Pointe du soir, Pilotage des ressources, Valeur métier, Comparaison, Paramètres, Journal d'audit.
- La page Paramètres regroupe les hypothèses par onglet. Cas d'étude : sans batterie avec climatisation 120 min (départ), batterie 500 kWh, été chaud, forte pénétration EV, sans batterie avec climatisation 45 min.
- **Appliquer** valide et recalcule; **Réinitialiser** restaure le cas de départ; **Enregistrer** écrit dans SQLite. La page Comparaison recalcule jusqu'à trois scénarios enregistrés.
- Valeur métier compare le projet avec et sans batterie et calcule le prix de batterie qui la rembourserait sur sa durée de vie.
- La mention **DONNÉES SIMULÉES** est visible sur chaque page.

Captures actuelles : `outputs/figures/`.

## Sécurité et mode dégradé

`ider/security.py` signe le contenu canonique des consignes avec HMAC-SHA256 et utilise une comparaison résistante aux différences de temps. Définir `IDER_HMAC_KEY` fournit une clé de démonstration; sans elle, une clé aléatoire valable pour le processus est créée. En production, utiliser un gestionnaire de secrets, des identités par équipement, rotation, ACL et journal inviolable.

Les erreurs connues de prévision sont journalisées et signalées au DERMS; les dépassements des seuils réseau et les anomalies de mesure sont inscrits en événements. Cette démo n'offre pas de repli automatique de sûreté certifié.

## Configuration et résultats

Les hypothèses du scénario (seed, équipements, limites, facteurs économiques, modèles de partage et réseau) sont dans `config/scenario_peak_19h.yaml`. `ScenarioParams` surcharge ces défauts pour un run en mémoire; `run_scenario(..., persist=False)` n'écrit pas de rapports. CLI et dashboard appellent le même moteur; la CLI demande la persistance et génère les exports sous `outputs/`. Toute sortie économique et toute mesure du rapport sont marquées **DONNÉES SIMULÉES**.

Le rapport HTML autonome et le graphique Plotly sont écrits dans `outputs/`, avec le CSV de la série temporelle. Le dashboard télécharge ses fichiers depuis le résultat courant; le journal de page vient des événements de ce même calcul.

## Limites d'un passage en production

Il faudrait notamment valider les profils, les tarifs et les facteurs carbone avec des sources autorisées; remplacer le réseau équivalent par un modèle électrique qualifié; traiter pertes, protections, disponibilité, vieillissement batterie et consentement de flexibilité; puis tester cybersécurité, reprise, latence et sécurité fonctionnelle.

Pistes d'évolution : MQTT réel, IEEE 2030.5, OpenADR, IEC 61850, PostgreSQL/Firebase, déploiement edge résilient et intégration API DSO avec contrôle d'accès.
