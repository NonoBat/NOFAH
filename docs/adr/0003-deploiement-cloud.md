# ADR — Déploiement cloud de l'API Vélo'v

- Statut : accepté
- Date : 08/12/2026
- Périmètre : TP7, service de prédiction Vélo'v

## Contexte

Le service expose une API HTTP synchrone FastAPI (`/v1/predict`, `/health` et `/ready`).
Il doit garder le processus et le modèle chargés pour répondre aux requêtes, et son image doit
rester exécutable localement et dans le cloud. Le modèle versionné est lu dans S3 au démarrage.
Pour le TP, le besoin est un service exploitable avec les outils ECS et sans administrer une VM.

Le test Locust cloud de deux minutes (10 usagers, montée à 2 usagers/s) a mesuré 9,14 req/s,
un p95 de 120 ms et 0 échec sur 1 068 requêtes. Il s'agit d'un premier point de mesure, pas d'une
validation de capacité pour des pointes de production. Les mesures et hypothèses de coût détaillées
sont dans [docs/couts.md](../couts.md).

## Décision

Déployer l'image de l'API comme service Amazon ECS sur AWS Fargate, avec une tâche Linux/x86 de
0,5 vCPU et 1 Go de mémoire, conformément à [deploy/ecs/taskdef.json](../../deploy/ecs/taskdef.json).
Le contrôle de santé du conteneur utilise `/ready`. Le modèle est lu depuis S3 par le rôle de tâche.
Le service du TP utilise une tâche et une IPv4 publique ; il ne configure ni ALB ni autoscaling.

## Options examinées

| Option | Avantages | Motif du rejet ou du choix |
|---|---|---|
| **ECS Fargate — retenu** | Exécute directement l'image existante ; processus persistant et contrôle `/ready` ; pas de VM à maintenir ; ressources CPU/mémoire et nombre de tâches explicites. | Adapté au service HTTP synchrone et à l'objectif pédagogique. Coût facturé pendant toute la durée de vie de la tâche, même sans requêtes ; ce coût est chiffré dans `docs/couts.md`. |
| **AWS Lambda — écarté pour ce TP** | Mise à l'échelle à zéro et facturation liée aux invocations et à leur durée ; intéressant pour un trafic rare ou irrégulier. | Nécessite d'adapter l'entrée HTTP et le cycle de vie de l'application. Le chargement du modèle depuis S3 peut augmenter la latence à froid ; cette option n'a pas été mesurée avec le SLO de 200 ms. Elle pourrait être préférable si le trafic est intermittent et si le p95 à froid ainsi que le coût complet (Lambda + entrée HTTP) sont validés. |
| **AWS Batch — écarté** | Adapté aux traitements planifiés ou aux lots importants, avec files de travaux et ressources à la demande. | Le besoin présent est une réponse HTTP immédiate à chaque prédiction. Batch est asynchrone et ne remplace pas directement l'API ; il conviendrait si le produit évoluait vers des prédictions hors ligne dont le délai de traitement est acceptable. |

## Conséquences

- L'image et les endpoints restent les mêmes qu'en local ; le déploiement s'intègre à ECS et au
  registre d'images ECR. Le rôle de tâche limite l'accès S3 au modèle.
- Fargate est facturé à l'heure par vCPU et mémoire. Une tâche toujours démarrée entraîne donc un
  coût fixe même au repos ; une tâche arrêtée n'est plus disponible. L'estimation nominale du TP
  est de 24,24 $/mois pour une tâche continue, hors taxes, transfert sortant et services optionnels.
- Une IPv4 publique est facturée par tâche. L'API du TP est accessible directement sur le port 8000 ;
  cette exposition n'est pas une configuration de production. Un déploiement public de production
  devrait ajouter TLS, un point d'entrée contrôlé, la journalisation/retention, ainsi que des règles
  de sécurité adaptées et une nouvelle estimation des coûts.
- Le dimensionnement d'une seule tâche n'offre pas de capacité de montée en charge ni de haute
  disponibilité. Le test Locust court ne suffit pas à prouver la capacité en pointe.

## Conditions de réexamen

Réévaluer la décision si le service devient rarement utilisé et que Lambda, avec son intégration
HTTP, respecte le p95 de 200 ms malgré les démarrages à froid à un coût total inférieur ; si les
consommateurs acceptent un traitement asynchrone, auquel cas Batch devient pertinent ; ou si les
mesures à la charge cible dépassent le SLO (p95 de 200 ms ou taux d'erreurs de 1 %). Dans ce dernier
cas, mesurer et chiffrer d'abord l'ajout de tâches, d'autoscaling et d'un répartiteur avant de
modifier l'architecture.
