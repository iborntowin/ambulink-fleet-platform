#!/bin/sh
# Sauvegarde logique quotidienne (pg_dump format custom, compressé).
# Variables PG* fournies par docker-compose. Rotation : BACKUP_KEEP_DAYS jours.
set -eu

DIR=/backups
FILE="$DIR/ambulink_$(date -u +%Y%m%dT%H%M%SZ).dump"

pg_dump --format=custom --file="$FILE.tmp"
# Vérifie que l'archive est lisible avant de la valider
pg_restore --list "$FILE.tmp" > /dev/null
mv "$FILE.tmp" "$FILE"
echo "backup ok: $FILE ($(du -h "$FILE" | cut -f1))"

# Rotation
find "$DIR" -name 'ambulink_*.dump' -mtime +"${BACKUP_KEEP_DAYS:-7}" -exec rm -f {} +
