#!/bin/sh
# Restauration d'une sauvegarde dans une base JETABLE (test de restauration).
# Usage : ./scripts/restore.sh <nom_du_fichier.dump>
# Ne touche jamais à la base de production : crée "ambulink_restore_test".
set -eu

FILE="${1:?Usage: $0 <fichier.dump>}"

docker compose --profile backup run --rm --no-deps -T --entrypoint /bin/sh backup -c "
  set -e
  dropdb  --if-exists ambulink_restore_test
  createdb ambulink_restore_test
  pg_restore --no-owner -d ambulink_restore_test /backups/$FILE
  psql -d ambulink_restore_test -tAc \"SELECT 'ambulances restaurees: ' || count(*) FROM ambulances\"
"
