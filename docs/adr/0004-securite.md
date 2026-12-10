# ADR 0004 : Sécurisation de l'API et gestion des secrets (TP8)

- Statut : Accepté (TP8, EX-23 à EX-25)
- Date : 2026-12-10

## Contexte

L'API `velov-availability` est exposée sur la VM (via Nginx HTTPS) et sur AWS ECS Fargate. Ses routes de prédiction (`/v1/predict`, `/v1/predict/batch`) doivent refuser les appels non authentifiés tout en gardant `/health` et `/ready` ouverts pour les sondes d'exploitation. La clé d'API ne doit jamais apparaître dans le dépôt Git, ni dans l'image Docker, ni en clair dans la définition de tâche ECS.

## Options considérées

1. **Authentification de l'API** :
   - **Clé d'API dans l'en-tête `X-API-Key` (retenu)** : simple à vérifier en temps constant (`secrets.compare_digest`), adaptée à une API appelée par des services applicatifs identifiés.
   - **OAuth2 / JWT ou mTLS (écartés)** : complexité opérationnelle (serveur d'autorisation, gestion d'une PKI client) disproportionnée pour le besoin actuel.
2. **Stockage du secret sur AWS** :
   - **AWS Secrets Manager (retenu)** : chiffrement KMS, contrôle d'accès IAM fin par ARN pour le rôle d'exécution (`executionRoleArn`), et support natif de la rotation.
   - **SSM Parameter Store (écarté)** : moins adapté à la rotation automatisée et au cycle de vie dédié aux secrets.

## Décision

- Protection des routes métier (`/v1/predict`, `/v1/predict/batch`) par la dépendance FastAPI `require_key` (`src/velov/api/security.py`).
- Sur la VM : clé injectée via `.env` (hors Git).
- Sur AWS Fargate : clé stockée dans Secrets Manager (`velov/b09/api-key`) et injectée au démarrage via `"secrets"` dans `deploy/ecs/taskdef.json`.
- Bucket S3 `velov-models-b09` verrouillé : accès public bloqué, versionnement activé, accès HTTP non chiffré refusé (`deploy/s3/bucket-policy.json`).

## Conséquences

- **Positives** : aucun secret dans Git (`gitleaks` au vert en CI) ni dans l'image (`docker history` propre) ; `/v1/predict` renvoie `401` sans clé ou avec une mauvaise clé.
- **Ce qui ferait changer d'avis** : l'arrivée d'utilisateurs finaux humains ou d'un client mobile (où une clé partagée dans l'application serait extractible) imposerait de passer à **OAuth2 / OIDC**.
