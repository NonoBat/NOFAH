# Model card : velov-availability

## 1. Identité
- Nom / version : `velov-availability` v0.1.0
- Date d'entraînement : 2026-10-29
- Responsables : Binôme groupe 9
- Emplacement de l'artefact : `models/model.joblib` (+ `models/metadata.json`), suivi dans le registre MLflow (alias `champion`)

## 2. Usage prévu
- Ce que le modèle prédit : le nombre de vélos disponibles à H+1 pour une station Vélo'v donnée.
- Utilisateurs et décisions alimentées : API de consultation (`POST /v1/predict` et `/v1/predict/batch`) pour anticiper les stations vides ou pleines.
- Usages hors périmètre : prédictions au-delà de l'horizon H+1 ou hors du réseau de stations connues sans réentraînement.

## 3. Données
- Source, période couverte, volume : historique horaire de 20 stations (`data/velov_history.csv` / table gold `velov.duckdb`), 36 460 lignes d'entraînement et 6 720 lignes de test.
- Découpage entraînement / test : découpage temporel (14 derniers jours en test) pour éviter toute fuite du futur vers le passé (EX-11).
- Limites connues : données simulées en phase initiale, sensibles aux changements brusques d'usage d'une station (travaux, déménagement de bureaux).

## 4. Performance
| Métrique | Modèle | Baseline (persistance) | Seuil d'acceptation |
|---|---|---|---|
| MAE (vélos) | 1.345 | 1.879 | < persistance (ratio 0.72) |

- Performance en heures de pointe : MAE de 1.445 vélos.

## 5. Contrat d'entrée / sortie
- Champs d'entrée : `station_id` (int), `timestamp` (ISO 8601 avec fuseau, normalisé UTC), `capacity` (int > 0), `bikes_available` (int borné `[0, capacity]`), `temperature` (float), `is_raining` (bool).
- Sortie : `predicted_bikes` (float borné dans `[0, capacity]`), `target_timestamp` (UTC), `model_version`.
- Comportement sur entrée inconnue : `OneHotEncoder(handle_unknown="ignore")` gère une station inconnue sans erreur 500 ; toute entrée hors contrat renvoie 422 (EX-01).

## 6. Risques et limites
- Dérive attendue : saisonnalité météo (température) et modification structurelle des habitudes d'une station.
- Données personnelles : non, uniquement des comptages agrégés par station et des données météo.

## 7. Exploitation
- Latence cible : p95 <= 200 ms sous 42 req/s (1 worker).
- Fréquence de réentraînement prévue : hebdomadaire ou sur dégradation du ratio MAE >= 0.90.
- Lien vers le runbook : [runbook.md](runbook.md)

## 8. Monitoring (S6 - EX-21)

### Résultats des semaines rejouées

| Semaine rejouée | Colonnes en dérive (score > 0.1) | MAE modèle | MAE persistance | Ratio |
|---|---|---|---|---|
| Normale | `temperature` (0.394) | 1.309 | 1.821 | 0.72 |
| Froid (-15 °C) | `temperature` (4.460) | 1.420 | 1.821 | 0.78 |
| Déménagement | `temperature` (0.394), `bikes_available` (0.252), `occupancy_rate` (0.301), `predicted_bikes` (0.264) | 1.580 | 1.821 | 0.87 |

### Analyse

1. **Colonnes en dérive** :
   - En semaine normale, seule `temperature` dérive légèrement (0.394) par effet saisonnier ; les prédictions restent stables (< 0.05).
   - En scénario froid, `temperature` dérive fortement (4.460), mais les sorties bougent peu car le modèle s'appuie surtout sur l'état courant et les variables calendaires.
   - En scénario déménagement, `bikes_available`, `occupancy_rate` et `predicted_bikes` dérivent ensemble suite au changement de profil des stations de bureaux.

2. **Ratio à la persistance vs entraînement** :
   - Le ratio passe de 0.72 à l'entraînement (1.345 / 1.879) à 0.72 en semaine normale, 0.78 en grand froid et 0.87 en déménagement.

3. **Segments qui décrochent** :
   - En scénario déménagement, la moyenne globale (0.87) cache des stations où le modèle devient moins bon que la persistance (stations 14 et 17 avec un ratio > 1.0).

4. **Décision de réentraînement et seuil retenu** :
   - Seuil d'alerte retenu : ratio global >= 0.90 ou décrochage répété de stations (ratio > 1.0).
   - Pas de réentraînement sur les semaines normale et froid (dérive d'entrée sans impact majeur sur l'erreur). Réentraînement nécessaire sur le scénario déménagement (`velov.retrain` puis `velov.promote`).
