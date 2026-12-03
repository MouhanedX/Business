# Architecture — iDER AI Orchestrator

> Tous les équipements, mesures, participants et résultats décrits ici sont des **DONNÉES SIMULÉES**. Le projet est un prototype pédagogique, pas un DERMS raccordé au réseau STEG.

## Boucle d'orchestration

À chaque pas de 15 minutes, le DERMS applique le processus suivant :

1. **Mesurer** — profils synthétiques, dernier état équipement et calcul réseau agrégé.
2. **Prévoir** — source synthétique par défaut (modèles entraînés/cachés sur données synthétiques), ou modèles publics UCI/PVGIS préentraînés sélectionnés dans l'interface; l'horizon est de 24 h.
3. **Décider** — LP de peak shaving sous contraintes de puissance, énergie BESS, énergie EV équilibrée et réduction HVAC.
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
- La fonction `detect_anomalies` utilise Isolation Forest sur les mesures agrégées; les seuils opérationnels de tension, fréquence et transformateur sont contrôlés séparément.
- `ider/optimizer.py` utilise `scipy.optimize.linprog` (HiGHS). Les variables BESS sont bornées en puissance et en énergie disponible; la baisse EV est compensée par une hausse d'énergie décalée; HVAC respecte ses limites de réduction et son budget énergétique de durée. Une limite maximale de réduction agrégée est configurable.

La prévision synthétique est entraînée une fois par configuration de modèle et réutilisée en cache. Le pipeline public est lancé séparément avec `python train_models.py`; dashboard et CLI choisissent la source par paramètre, et ni l'un ni l'autre n'est un modèle de production validé sur l'historique d'un opérateur.

### 5. Marchés & opérateurs

Le scénario nomme explicitement le contexte tunisien **STEG / DSO**, l'agrégateur et les prosumers, mais ne simule pas de marché de gros ou d'ordres contractuels. `ider/business.py` chiffre, à partir de la configuration et de la simulation, les économies d'énergie/pointe, le coût de centrale évité, CAPEX, ROI, report de CAPEX réseau et CO₂ évité. Des hypothèses YAML définissent aussi le partage des gains et les frais des quatre modèles économiques affichés.

L'analyse de sensibilité relance réellement `run_scenario` pour huit valeurs de capacité BESS, de nombre d'EV et de tarif. Ses résultats sont cachés par paramètres et affichent écrêtement, économies mensuelles et ROI. Le modèle économique choisi recalcule la part mensuelle de l'agrégateur et du prosumer à partir des hypothèses YAML, sans altérer les flux physiques.

## Dashboard dynamique

`dashboard/app.py` appelle directement `run_scenario(params)` et conserve un seul résultat actif en `st.session_state`; il ne lit pas les exports historiques pour alimenter les pages. Le cache Streamlit indexe le résultat par paramètres.

- La sidebar regroupe Réseau, PV, BESS, EV, HVAC/météo, Économie et Scénario. Les presets YAML sont Quartier résidentiel Tunis (200 foyers), Été chaud (forte clim), Forte pénétration EV et Sans batterie.
- **Appliquer** valide et recalcule; **Réinitialiser** remet les défauts YAML; **Enregistrer** conserve nom et paramètres en session/SQLite; **Comparer** recalcule plusieurs scénarios sélectionnés; trois contrôles téléchargent le CSV, HTML et PNG du résultat actif.
- Vue d'ensemble et scénario 19 h utilisent les KPI/courbes de ce résultat et tracent la limite de puissance active du transformateur. Agents DER offre curseur, Lecture/Pause temporisée et avancement pas à pas. Business affiche KPI, sources et MAE/RMSE, modèles de partage et sensibilités. Comparaison superpose les scénarios sauvegardés. Journal filtre les événements du calcul actif.
- Le thème Streamlit est défini dans `.streamlit/config.toml`; unités, état de chargement, erreur de validation et mention **DONNÉES SIMULÉES** sont visibles dans l'interface.

## Sécurité et mode dégradé

`ider/security.py` signe le contenu canonique des consignes avec HMAC-SHA256 et utilise une comparaison résistante aux différences de temps. Définir `IDER_HMAC_KEY` fournit une clé de démonstration; sans elle, une clé aléatoire valable pour le processus est créée. En production, utiliser un gestionnaire de secrets, des identités par équipement, rotation, ACL et journal inviolable.

Les erreurs connues de prévision sont journalisées et signalées au DERMS; les dépassements des seuils réseau et les anomalies de mesure sont inscrits en événements. Cette démo n'offre pas de repli automatique de sûreté certifié.

## Configuration et résultats

Les hypothèses du scénario (seed, équipements, limites, facteurs économiques, modèles de partage et réseau) sont dans `config/scenario_peak_19h.yaml`. `ScenarioParams` surcharge ces défauts pour un run en mémoire; `run_scenario(..., persist=False)` n'écrit pas de rapports. CLI et dashboard appellent le même moteur; la CLI demande la persistance et génère les exports sous `outputs/`. Toute sortie économique et toute mesure du rapport sont marquées **DONNÉES SIMULÉES**.

Le rapport HTML autonome et le graphique Plotly sont écrits dans `outputs/`, avec le CSV de la série temporelle. Le dashboard télécharge ses fichiers depuis le résultat courant; le journal de page vient des événements de ce même calcul.

## Limites d'un passage en production

Il faudrait notamment valider les profils, les tarifs et les facteurs carbone avec des sources autorisées; remplacer le réseau équivalent par un modèle électrique qualifié; traiter pertes, protections, disponibilité, vieillissement batterie et consentement de flexibilité; puis tester cybersécurité, reprise, latence et sécurité fonctionnelle.

Pistes d'évolution : MQTT réel, IEEE 2030.5, OpenADR, IEC 61850, PostgreSQL/Firebase, déploiement edge résilient et intégration API DSO avec contrôle d'accès.
