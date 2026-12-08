# ADR 0003 : Choix du déploiement cloud de l'API (ECS Fargate)

- Statut : Accepté (TP7, EX-22)
- Date : 2026-12-08

## Contexte

L'API `velov-availability` doit être portée sur AWS pour servir le modèle `champion` exporté sur S3 (`s3://velov-models-b09/models/v1`), avec un budget étudiant limité, une équipe de deux personnes sans équipe plateforme dédiée, et le même conteneur Docker que celui validé depuis S2.

## Options considérées

1. **AWS ECS Fargate (retenu)** : exécution directe de l'image Docker existante (`0,5 vCPU / 1 Go`), sans gestion de serveur ni de patchs OS, facturée à la seconde (~21,85 $/mois en continu).
2. **AWS Lambda (écarté)** : facturation à la requête (0 $ au repos), mais impose d'adapter l'entrée FastAPI (adaptateur Mangum) et subit des démarrages à froid (*cold starts*) lors du chargement de `scikit-learn` et `pandas` depuis S3, ce qui menace le SLO de latence p95 <= 200 ms.
3. **Batch horaire précalculé (écarté)** : une tâche planifiée toutes les heures pour les ~400 stations (~3 $/mois), moins chère que Fargate, mais introduit jusqu'à 1 heure de retard sur les features courantes (température, pluie, disponibilité instantanée) et ne répond pas au besoin d'API temps réel du projet.

## Décision

Nous retenons **AWS ECS Fargate** (1 tâche `0,5 vCPU / 1 Go` en `eu-north-1`) avec le modèle lu sur S3 au démarrage via `MODEL_URI` et les rôles IAM séparés (`executionRoleArn` pour ECR/logs et `taskRoleArn` limité en lecture à `s3://velov-models-b09/models/*`).

## Conséquences

- **Positives** : aucune réécriture de l'API, pas de serveur EC2 à maintenir, p95 mesuré à 120 ms depuis la salle (sous le SLO de 200 ms), arrêt immédiat possible (`--desired-count 0`) pour couper la facturation calcul et IPv4.
- **Négatives** : coût fixe d'environ 21,7 $/mois si la tâche reste allumée 24/7 à faible trafic (à 10 000 req/mois, on paie surtout l'attente).
- **Ce qui ferait changer d'avis** :
  - Si le trafic réel restait très faible (< 10 000 req/mois) et qu'une latence de 1 h était acceptable : passer au **batch horaire précalculé**.
  - Si le trafic devenait sporadique avec tolérance au *cold start* : passer sur **AWS Lambda**.
