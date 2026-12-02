# Plan de déploiement — plateforme cloud-native pour 500+ ambulances

**Hypothèses de dimensionnement** : 500 ambulances × 1 position / 5 s ≈ **100 écritures/s** (≈ 8,6 M lignes/jour, ≈ 2 Go/jour avec index), lectures dispatch ≈ 10× moins. Service d'urgence : la **disponibilité prime sur le coût** (objectif 99,9 %). Données fictives dans ce test ; en réel, ce sont des données de santé → chiffrement et hébergement conforme.

## 1. Environnements

| | Dev | Staging | Production |
|---|---|---|---|
| Où | Poste local, `docker compose up` | 1 VM ou petit cluster, mêmes images | Kubernetes managé, 3 zones/nœuds |
| API | 1 instance | 2 instances | 3+ instances, stateless |
| Base | Postgres en conteneur | Postgres en conteneur + volume | Postgres managé **HA** (primaire + réplique synchrone) |
| Données | Seed fictif | Copie anonymisée | Réelles |
| Secrets | `.env` local | Secret manager | Secret manager + rotation |

Mêmes images Docker partout (build une fois, déploiement par tag immuable) ; seule la configuration change (12-factor). CI/CD : tests → build → scan d'image → staging automatique → production sur validation, avec **rollback** vers le tag précédent en une commande. Les migrations de schéma sont versionnées (rétro-compatibles : on déploie le code, puis on migre).

## 2. Mise à l'échelle

- **API (stateless)** : autoscaling horizontal (HPA) sur CPU/requêtes, min 3 réplicas répartis sur plusieurs nœuds, sondes `/health` (liveness) et `/ready` (readiness) pour retirer une instance défaillante du load balancer.
- **Base** : goulot réel. (1) Pool de connexions + **PgBouncer** pour absorber de nombreuses instances d'API ; (2) table `positions` **partitionnée par jour** : purge/archivage d'une journée instantané, index petits ; (3) lectures « dernière position » servies par la réplique ; (4) rétention : 30 jours en base, puis archivage objet (Parquet) pour l'historique.
- **Évolution** : au-delà de ~5 000 véhicules, passer l'ingestion derrière une file (NATS/Kafka) pour lisser les pics et découpler l'écriture ; l'architecture actuelle n'a pas besoin de cette complexité à 500.
- **Résilience terrain** : le client embarqué met les positions en tampon hors-ligne et les rejoue (écritures idempotentes sur `(ambulance_id, recorded_at)`).

## 3. Supervision

- **Métriques** : Prometheus (API `/metrics`, postgres-exporter, nœuds) + tableaux Grafana. **Logs** JSON centralisés (Loki), **traces** OpenTelemetry sur les appels lents.
- **Alertes** (voir `monitoring/alerts.yml`), priorisées par impact : *ambulances actives sans position > 2 min* (alerte métier, critique), taux d'erreurs 5xx > 2 %, latence p95 > 500 ms, base injoignable, retard de réplication, disque > 80 %.
- Astreinte avec escalade ; chaque alerte critique renvoie à un runbook. SLO : 99,9 % de disponibilité de l'API, p95 < 500 ms.

## 4. Sauvegardes et reprise

- **Quotidien** : `pg_dump` vérifié (`scripts/backup.sh`) ; **en continu** : archivage WAL → récupération à un instant précis (**RPO ≤ 5 min**, **RTO ≤ 30 min**).
- Règle **3-2-1** : 3 copies, 2 supports, 1 hors site/région ; copies **chiffrées**, accès restreint, rétention 7 j quotidiennes + 4 hebdomadaires + 3 mensuelles.
- **Un backup non testé n'existe pas** : restauration automatique mensuelle dans une base jetable (`scripts/restore.sh`) avec contrôle de cohérence, et exercice de bascule (failover) chaque trimestre.
- Infrastructure reproductible (Terraform + manifests versionnés) : reconstruire l'environnement ne dépend d'aucune action manuelle.
