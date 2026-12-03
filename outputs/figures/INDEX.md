# Index des figures et captures

Toutes les figures analytiques sont des PNG sur fond blanc, 13.33 × 7.5 pouces, 220 dpi, avec titres/unités et mention **DONNÉES SIMULÉES**. Les panneaux de validation UCI/PVGIS sont des données publiques externes au scénario STEG simulé et sont explicitement nommés comme tels.

Paramètres de référence des figures de scénario : `peak_19h`, seed 2026, 200 foyers, pointe 19 h, base 600 kW + surcroît 400 kW, PV 400 kW, transformateur 1 250 kVA / facteur de puissance 0.95, BESS 250 kW / 500 kWh / SOC initial 80 % / bornes 10–90 % / rendement aller-retour 90 %, 100 EV × 7.4 kW, HVAC pilotable 20 %, saison été à 30 °C.

| Fichier | Ce qu'il montre | Paramètres et provenance |
|---|---|---|
| `fig_load_before_after.png` | Charge simulée sans/avec iDER sur la journée, pics annotés et limite active du transformateur. | Référence YAML; séries CLI dans `outputs/peak_19h_timeseries.csv`; limite = 1 250 × 0.95 = 1 187.5 kW. |
| `fig_flex_stack.png` | BESS, baisse EV et HVAC qui composent le retrait de 250 kW sur le pas de pointe avant (19:30). | Même run CLI; BESS 138.47 kW, EV 111.53 kW, HVAC 0.00 kW à ce pas. |
| `fig_bess_soc.png` | SOC BESS et bornes configurées 10 % / 90 %. | Même run CLI; l'état observé va de 10 % à 80 %. |
| `fig_ev_hvac.png` | Profils EV baseline/dispatch et HVAC référence/puissance appliquée. | Même run CLI; pas de 15 minutes; énergie EV agrégée conservée par l'optimiseur. |
| `fig_grid_metrics.png` | Tension, fréquence et charge du transformateur avec seuils de sécurité. | Même run CLI; plages 0.95–1.05 pu, 49.8–50.2 Hz, charge <100 %. |
| `fig_pv_forecast.png` | Prévision PV et production appliquée par l'agent; panneau de test PVGIS face au modèle et à la persistance. | Haut : scénario YAML. Bas : derniers 72 h du test PVGIS (2022–2023), série estimée à Tunis pour 1 kWp; les deux séries PV du scénario ne sont pas indépendantes. |
| `fig_load_forecast.png` | Charge simulée et prévision synthétique; échantillon de test UCI avec modèle et persistance. | Haut : scénario YAML. Bas : 72 h du test chronologique UCI, un foyer à Sceaux en France. |
| `fig_kpi_summary.png` | Tableau des pics, écrêtement, économie, CAPEX/ROI, report réseau et CO₂. | KPI de la sortie CLI persistée (économie 1 154.91 DT/mois); l'indicateur CAPEX évité repose sur l'hypothèse YAML de 18 %. |
| `fig_architecture.png` | Cinq couches du prototype et boucle Mesurer → Prévoir → Décider → Agir → Vérifier. | Schéma à partir des modules présents; le bus est local en mémoire, SQLite local et équipements simulés. |
| `fig_sensitivity_bess_capacity.png` | Pic après, écrêtement, économies et ROI selon capacité BESS. | `run_scenario` mémoire; capacité 0, 250, 500, 750, 1 000 kWh, autres paramètres YAML. |
| `fig_sensitivity_bess_power.png` | Même indicateurs selon puissance BESS. | `run_scenario` mémoire; puissance 0, 125, 250, 375, 500 kW, capacité maintenue à 500 kWh. |
| `fig_sensitivity_ev_count.png` | Même indicateurs selon nombre de véhicules. | `run_scenario` mémoire; 0, 50, 100, 200 EV. |
| `fig_sensitivity_energy_tariff.png` | Même indicateurs selon tarif d'énergie. | `run_scenario` mémoire; 0, 0.16, 0.32, 0.48, 0.64 DT/kWh. |
| `fig_sensitivity_peak_premium.png` | Même indicateurs selon prime de pointe. | `run_scenario` mémoire; 0, 1.435, 2.87, 4.305, 5.74 DT/kW/mois. |
| `fig_sensitivity_hvac_share.png` | Même indicateurs selon la part HVAC pilotable. | `run_scenario` mémoire; 0, 0.05, 0.10, 0.20, 0.30, 0.40. |
| `fig_sensitivity_temperature.png` | Même indicateurs selon température extérieure estivale. | `run_scenario` mémoire; 20, 30, 35, 40, 50 °C. |
| `fig_sensitivity_season.png` | Comparaison des saisons à paramètres YAML, température 30 °C inchangée. | `run_scenario` mémoire; `summer` et `winter`. |
| `shot_overview.png` | Capture viewport de Vue d'ensemble du réseau. | Page Streamlit ouverte durant l'inspection; 731×575 px, DPI non fourni. |
| `shot_agents.png` | Capture viewport de la page Agents DER. | Page Streamlit ouverte durant l'inspection; 731×575 px, DPI non fourni. |
| `shot_scenario.png` | Capture viewport du scénario 19 h et de ses contrôles/export. | Page Streamlit ouverte durant l'inspection; 731×575 px, DPI non fourni. |
| `shot_business.png` | Capture viewport de Business et de ses KPI. | Page Streamlit ouverte durant l'inspection; 731×575 px, DPI non fourni. |
| `shot_comparison.png` | Capture viewport de Comparaison. | Aucun scénario enregistré dans la session de capture; l'état vide est attendu. |
| `shot_journal.png` | Capture viewport du journal d'événements. | Page Streamlit ouverte durant l'inspection; 731×575 px, DPI non fourni. |

Les captures `shot_*.png` documentent une fenêtre partielle et ne couvrent pas toute la hauteur des pages. La capture de chaque état désactivé/hover n'est pas incluse ici. Les PNG analytiques répondent à la résolution de 200 dpi minimum demandée; les captures d'interface gardent leur résolution viewport.
