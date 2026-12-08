# Coûts du déploiement cloud (TP7, EX-22)

Binôme : `b09` · Région : `eu-north-1` (Stockholm) · Date : 08/12/2026.

Montants en USD, hors taxes, crédits gratuits et remises.

## 1. Mesure Locust

Commande exécutée depuis le poste vers la tâche Fargate :

```bash
locust -f loadtest/locustfile.py --headless -u 10 -r 2 -t 2m \
  --host "http://${IP}:8000" --csv reports/cloud
```

Locust 2.47.0 · 10 usagers · montée en charge à 2 usagers/s · durée 2 min.
Les chiffres ci-dessous viennent de `reports/cloud_stats.csv` (le fichier `cloud.csv` est vide).

| Mesure | VM S5 (référence disponible) | Fargate (ce test) |
|---|---:|---:|
| p95 | S5 : inférieur au SLO de 200 ms jusqu'à environ 41 req/s | 120 ms |
| Débit | Environ 41 req/s sous le SLO | 9,14 req/s |
| Échecs | Non retrouvé dans les rapports S5 archivés | 0 / 1 068 (0 %) |

La référence VM provient d'un autre protocole (ADR moteur d'inférence, paliers de 30 s) :
ce n'est pas une comparaison à charge égale. Le p95 cloud et le débit cloud sont ceux du run
de deux minutes ; les 958 appels de prédiction et 110 appels `/health` ont tous réussi.

## 2. Hypothèses de coûts

Tarifs publics relevés le 08/12/2026 pour `eu-north-1`, Linux/x86, sans remise :

| Poste nommé | Hypothèse et tarif unitaire |
|---|---|
| **Calcul AWS Fargate** | 1 tâche `0,5 vCPU / 1 Go` : 0,5 × 0,0445 $ + 1 × 0,0049 $ = **0,02715 $/tâche-heure**. La configuration est celle de `deploy/ecs/taskdef.json`. |
| **Adresse IPv4 publique** | 1 adresse par tâche, **0,005 $/heure/adresse**, y compris lorsque la tâche est inactive mais existe encore. |
| **Stockage de l'image Amazon ECR** | **2 Go × 0,10 $/Go-mois = 0,20 $/mois** (taille estimée, à remplacer par la taille réellement stockée). |
| **Stockage du modèle Amazon S3** | L'export local fait environ 0,7 Mo ; à **0,023 $/Go-mois**, cela représente moins de 0,001 $/mois. Les autres versions présentes dans le bucket ne sont pas incluses. |
| **Ingestion des journaux Amazon CloudWatch** | **0,54 $/Go** ; hypothèse de 1 Ko de journaux par prédiction, soit environ 0,1 / 1 / 10 Go pour les trois volumes ci-dessous. |
| **Stockage des journaux CloudWatch** | **0,028 $/Go-mois**, avec une rétention supposée de 30 jours et le même volume que l'ingestion du mois. La rétention doit être configurée dans CloudWatch ; sans expiration, le stockage s'accumule. |

La tâche consomme 20 Go de stockage éphémère inclus dans le tarif Fargate ; aucun supplément n'est
modélisé. Le service n'a pas d'ALB ni de NAT Gateway dans la configuration du TP : ces postes sont
donc exclus, et non réputés gratuits s'ils sont ajoutés plus tard. Le transfert Internet sortant,
les requêtes S3, les autres modèles et les taxes ne sont pas chiffrés.

## 3. Estimation mensuelle

Lien vers [AWS Pricing Calculator](https://calculator.aws/#/). Pour reproduire l'estimation :
sélectionner `eu-north-1`, Linux/x86, Fargate `0,5 vCPU + 1 Go`, puis entrer les heures et quantités
ci-dessous. Ajouter séparément IPv4 publique, stockage ECR/S3 et CloudWatch Logs. Les scénarios sont
des hypothèses de planification, pas une facture AWS ni une configuration d'autoscaling existante.

| Niveau | Prédictions/mois | Tâches Fargate | Heures par tâche/mois | Journaux ingérés / stockés |
|---|---:|---:|---:|---:|
| Faible | 100 000 | 1 | 240 (8 h/jour, service indisponible hors plage) | 0,1 Go |
| Nominal | 1 000 000 | 1 | 730 (service continu) | 1 Go |
| Pic | 10 000 000 | 1 | 730 (service continu, sans capacité supplémentaire) | 10 Go |

| Poste mensuel | Faible | Nominal | Pic |
|---|---:|---:|---:|
| Fargate | 6,52 $ | 19,82 $ | 19,82 $ |
| IPv4 publique | 1,20 $ | 3,65 $ | 3,65 $ |
| Image ECR (2 Go) | 0,20 $ | 0,20 $ | 0,20 $ |
| Modèle S3 (export actuel) | < 0,001 $ | < 0,001 $ | < 0,001 $ |
| Ingestion CloudWatch | 0,05 $ | 0,54 $ | 5,40 $ |
| Stockage CloudWatch (30 jours) | < 0,01 $ | 0,03 $ | 0,28 $ |
| **Total estimé / mois** | **7,97 $** | **24,24 $** | **29,35 $** |

Le niveau pic garde volontairement une seule tâche, comme le déploiement décrit dans le dépôt :
ce montant ne garantit pas la capacité à absorber des pointes. Ajouter des tâches augmenterait le
calcul et les IPv4 ; un répartiteur et l'autoscaling nécessiteraient une nouvelle estimation.

Au niveau nominal, l'ordre de grandeur est **0,024 $ pour 1 000 prédictions** (24,24 $ / 1 000 000
prédictions × 1 000). Le calcul reste presque indépendant du trafic tant qu'une tâche Fargate reste
allumée en continu ; arrêter la tâche réduit la facture mais rend l'API indisponible.

### Sources des tarifs

- [AWS Fargate](https://aws.amazon.com/fargate/pricing/) et [catalogue officiel ECS, eu-north-1](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonECS/20261125150250/eu-north-1/index.json)
- [IPv4 publique (VPC)](https://aws.amazon.com/vpc/pricing/) — catalogue officiel VPC : `EUN1-PublicIPv4:InUseAddress`, 0,005 $/h.
- [CloudWatch](https://aws.amazon.com/cloudwatch/pricing/) — catalogue officiel : ingestion `EUN1-DataProcessing-Bytes`, stockage `EUN1-TimedStorage-ByteHrs`.
- [ECR](https://aws.amazon.com/ecr/pricing/) et [S3](https://aws.amazon.com/s3/pricing/) — stockage standard.

## 4. Conclusion

Le test cloud satisfait le seuil p95 de 200 ms pour cette charge modeste, mais ne valide pas à lui
seul la capacité en pointe. Le coût nominal est dominé par la tâche Fargate et son IPv4 publique,
facturées même si le nombre de requêtes baisse. La décision d'architecture et les conditions de
réexamen sont dans [l'ADR de déploiement cloud](adr/0003-deploiement-cloud.md).
