# AmbuLink — Test PFE ING-06

**Candidat : Nassim Maaoui** · Sujet : plateforme cloud-native pour 500+ ambulances.
Livrables : un `docker-compose.yml` (API + base de données) et un **plan de déploiement d'une page** → [`docs/PLAN_DEPLOIEMENT.md`](docs/PLAN_DEPLOIEMENT.md).

> Toutes les données sont **fictives** (500 ambulances `AMB-001` … `AMB-500`, générées par `db/init.sql`).

## Architecture

```
 client ──► API FastAPI (stateless, N réplicas) ──► PostgreSQL 16 (positions partitionnées par jour)
              │ /health /ready /metrics                  ▲
              ▼                                          │ pg_dump quotidien (profil backup)
          Prometheus (profil monitoring) ◄── postgres-exporter
```

Choix principaux du Compose : base sur un réseau `internal` (jamais exposée), l'API ne démarre qu'après `service_healthy` de la base, conteneur API non-root / `read_only` / `cap_drop: ALL`, limites CPU/mémoire, logs rotatifs, secrets via `.env` (obligatoire, sans valeur par défaut pour le mot de passe).

## Lancer

```bash
cp .env.example .env
docker compose up -d --build                       # API + base
docker compose --profile backup --profile monitoring up -d   # + sauvegardes + supervision
```

## Essayer l'API

```bash
curl localhost:8000/ready
curl "localhost:8000/ambulances?limit=3"
curl -X POST localhost:8000/ambulances/AMB-001/positions \
     -H 'Content-Type: application/json' \
     -d '{"lat":36.8065,"lon":10.1815,"speed_kmh":62,"status":"en_route"}'
curl localhost:8000/ambulances/AMB-001/positions/latest
curl localhost:8000/metrics | grep ambulink
```

Documentation interactive : <http://localhost:8000/docs>.

## Sauvegarde / restauration

```bash
docker compose --profile backup up -d backup       # 1er dump immédiat, puis toutes les 24 h
docker compose exec backup ls /backups
./scripts/restore.sh ambulink_YYYYMMDDTHHMMSSZ.dump   # restaure dans une base jetable
```

## Arborescence

```
docker-compose.yml        services : db, api, backup*, prometheus*, postgres-exporter*   (* = profils)
api/                      Dockerfile + app.py (API fictive)
db/init.sql               schéma + 500 ambulances fictives
scripts/                  backup.sh, restore.sh
monitoring/               prometheus.yml, alerts.yml
docs/PLAN_DEPLOIEMENT.md  plan d'une page
```
