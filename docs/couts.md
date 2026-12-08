# Coûts du déploiement cloud (TP7, EX-22)

Binôme : `b09` · Région : `eu-north-1` · Date de la mesure : `08/12/2026`

## 1. Mesure

Commande lancée depuis le poste (salle) :

```bash
locust -f loadtest/locustfile.py --headless -u 10 -r 2 -t 2m --host http://$IP:8000 --csv reports/cloud
```

| | VM / Local 1 cœur (S5, 10 usagers) | Fargate 0,5 vCPU (TP7, 10 usagers) |
|---|---|---|
| p95 `/v1/predict` (ms) | 60 | 120 |
| p95 agrégé (ms) | — | 110 |
| Débit `/v1/predict` (req/s) | 8,7 | 8,32 (9,29 agrégé) |
| Erreurs (%) | 0,0 % | 0,0 % |

La latence cloud inclut le trajet réseau salle → région (`eu-north-1`, Stockholm) : le minimum observé sur `/health` est de **43,7 ms** (médiane 48 ms) contre ~6 ms en local, soit **~40 à 45 ms** de latence réseau aller-retour. Le p95 reste largement sous le SLO de 200 ms.

## 2. Hypothèses

| Hypothèse | Valeur | Source |
|---|---|---|
| Tâche Fargate | 0,5 vCPU / 1 Go, x86, 1 tâche | `deploy/ecs/taskdef.json` |
| Heures allumées par mois | 730 h (24/7) | service toujours disponible |
| Requêtes par mois (3 niveaux ci-dessous) | 10 000 / 100 000 / 1 000 000 | S7 · 33 |
| IPv4 publique | ~3,65 $/mois (0,005 $/h × 730 h) | tarifs VPC AWS |
| Stockage ECR / S3 / logs | ~0,15 $/mois (< 1 Go ECR + modèle S3 + logs 7 j) | S7 · 31 |

## 3. Estimation (AWS Pricing Calculator)

Lien public de l'estimation : non généré (`calculator.aws` redirigé) — détail calculé ci-dessous d'après les tarifs publics AWS `eu-north-1` (0,5 vCPU, 1 Go, 730 h/mois).

| Niveau de trafic | Requêtes / mois | Configuration | Coût mensuel |
|---|---|---|---|
| Faible | 10 000 | 1 tâche Fargate 0,5 vCPU / 1 Go (730 h) + IPv4 + stockage | ~21,85 $ |
| Nominal | 100 000 | 1 tâche Fargate 0,5 vCPU / 1 Go (730 h) + IPv4 + stockage | ~21,85 $ |
| Pic | 1 000 000 | 1 tâche Fargate 0,5 vCPU / 1 Go (730 h) + IPv4 + transfert | ~22,00 $ |

Postes fixes, payés même sans trafic :
- **Calcul Fargate (attente)** : ~18,0 $/mois (0,5 vCPU + 1 Go × 730 h).
- **IPv4 publique** : ~3,65 $/mois (0,005 $/h × 730 h).
- **Stockage ECR / S3 / CloudWatch Logs (rétention 7 j)** : ~0,15 $/mois.

## 4. Ce qu'on en conclut

Coût pour 1 000 prédictions au niveau nominal (100 000 req/mois) : **~0,22 $** (contre **~2,19 $** à 10 000 req/mois où le coût fixe domine, et **~0,02 $** à 1 000 000 req/mois). Décision et alternatives : voir [0003-deploiement-cloud.md](adr/0003-deploiement-cloud.md).
